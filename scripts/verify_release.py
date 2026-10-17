"""Inspect release bytes without executing code. Internal hashes do not authenticate publishers."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import struct
import zipfile
from package_inventory import (ROOT, manifest, relative_name, require, validate_payload, dependency_notices,
                               parse_package, package_binaries)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pe(data):
    require(len(data) >= 64 and data[:2] == b'MZ', 'Invalid DOS executable header')
    offset = struct.unpack_from('<I', data, 0x3c)[0]
    require(offset + 24 <= len(data) and data[offset:offset+4] == b'PE\0\0', 'Invalid PE signature')
    require(struct.unpack_from('<H', data, offset+4)[0] == 0x8664, 'Expected PE x64')
    count = struct.unpack_from('<H', data, offset+6)[0]
    optional = offset + 24
    optional_size = struct.unpack_from('<H', data, offset+20)[0]
    sections = optional + optional_size
    require(1 <= count <= 96 and optional_size >= 128 and sections + 40 * count <= len(data), 'Invalid PE header bounds')
    require(struct.unpack_from('<H', data, optional)[0] == 0x20b, 'Expected PE32+')

    def rva(value):
        for index in range(count):
            row = sections + 40 * index
            size, address, raw_size, raw = struct.unpack_from('<IIII', data, row+8)
            if address <= value < address + max(size, raw_size):
                mapped = raw + value - address
                require(value - address < raw_size and mapped < len(data), 'PE RVA exceeds file data')
                return mapped
        raise ValueError('Unmapped PE RVA')

    imports = []
    imports_rva = struct.unpack_from('<I', data, optional+120)[0]
    if imports_rva:
        table = rva(imports_rva)
        while True:
            require(table + 20 <= len(data), 'Invalid PE import table')
            if not any(data[table:table+20]):
                break
            name = rva(struct.unpack_from('<I', data, table+12)[0])
            end = data.find(b'\0', name)
            require(end >= name, 'Invalid PE import name')
            imports.append(data[name:end].decode('ascii'))
            table += 20
    require(not any('vcruntime' in name.lower() or 'msvcp' in name.lower() or 'ucrtbase' in name.lower()
                    or 'api-ms-win-crt' in name.lower() for name in imports), 'Dynamic C runtime import')
    return {'subsystem': struct.unpack_from('<H', data, optional+68)[0],
            'imports': imports, 'static_c_runtime_check': True, 'machine': 'x86_64'}


def verify(archive, root=ROOT):
    policy = {entry['path']: entry for entry in manifest('release', root)}
    with zipfile.ZipFile(archive) as package:
        members = package.infolist()
        require(members and len(members) == len({item.filename.casefold() for item in members}), 'Empty or duplicate ZIP inventory')
        for info in members:
            relative_name(info.filename)
            require(not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16), 'Unsafe ZIP member type')
        require(package.testzip() is None, 'ZIP CRC mismatch')
        roots = {name.split('/')[0] for name in package.namelist()}
        require(len(roots) == 1, 'ZIP must have one root')
        prefix = roots.pop() + '/'
        names = {name[len(prefix):] for name in package.namelist()}
        require({'SHA256SUMS', 'DEPENDENCIES.tsv', 'PACKAGE.json'} <= names, 'Missing release inventory or package identity')
        sums = package.read(prefix+'SHA256SUMS').decode().splitlines()
        checked = set()
        for row in sums:
            expected, name = row.split('  ', 1)
            relative_name(name)
            require(re.fullmatch('[0-9a-f]{64}', expected) and name not in checked, 'Invalid or duplicate checksum')
            require(name in names and digest(package.read(prefix+name)) == expected, f'Checksum mismatch: {name}')
            checked.add(name)
        require(checked == names - {'SHA256SUMS'}, 'Checksums do not cover the exact inventory')
        identity = parse_package(package.read(prefix+'PACKAGE.json'))
        platform, variant = identity['platform'], identity['variant']
        binaries = package_binaries(platform, variant)
        generated = binaries | {'SHA256SUMS', 'DEPENDENCIES.tsv', 'PACKAGE.json'}
        require(not set(policy) & generated, 'Release policy overlaps generated package files')
        notices = dependency_notices(package.read(prefix+'DEPENDENCIES.tsv'), root, platform, variant)
        require(names == set(policy) | binaries | set(notices) | {'SHA256SUMS', 'DEPENDENCIES.tsv', 'PACKAGE.json'},
                'Unexpected or missing release files for package variant')
        for name in names - binaries - {'SHA256SUMS'}:
            payload = package.read(prefix+name)
            validate_payload(name, payload, policy.get(name))
            if name in notices:
                require(payload and digest(payload) == notices[name], f'Notice differs from trusted policy: {name}')
        report = {'archive_sha256': digest(Path(archive).read_bytes()), 'zip_crc_ok': True,
                  'platform': platform, 'variant': variant, 'inventory_files': len(sums),
                  'all_internal_sha256_ok': True,
                  'license_packages': len(package.read(prefix+'DEPENDENCIES.tsv').decode().splitlines())-1,
                  'all_dependency_notices_present': True, 'approved_inventory': True,
                  'runtime_checks_performed': False, 'publisher_authenticated': False}
        if platform == 'windows':
            executable = next(iter(binaries))
            report['executables'] = {executable: pe(package.read(prefix+executable))}
            require(report['executables'][executable]['subsystem'] == (2 if variant == 'desktop' else 3),
                    'Executable subsystem differs from package variant')
        else:
            data = package.read(prefix+'vanity')
            require(len(data) >= 20 and data[:4] == b'\x7fELF' and data[4] == 2
                    and struct.unpack_from('<H', data, 18)[0] == 62, 'Expected ELF x64')
            require((package.getinfo(prefix+'vanity').external_attr >> 16) & 0o777 == 0o755, 'Expected executable mode')
            report['elf_x64'] = True
            report['unix_executable_mode'] = '0755'
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    archive = parser.parse_args().archive
    report = verify(archive)
    archive.with_suffix('.checks.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
