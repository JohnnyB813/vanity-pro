"""Exact, source-controlled packaging inventories. No directory-tree inclusion."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def release_variant(platform, variant=None):
    require(isinstance(platform, str) and platform in ('windows', 'linux'), 'Unknown package platform')
    variant = variant or ('desktop' if platform == 'windows' else 'cli')
    require(isinstance(variant, str) and (platform, variant) in {('windows', 'desktop'), ('windows', 'cli'), ('linux', 'cli')},
            'Unsupported package variant')
    return variant


def package_record(platform, variant=None):
    return {'schema': 1, 'platform': platform, 'variant': release_variant(platform, variant)}


def parse_package(payload):
    data = json.loads(payload)
    require(isinstance(data, dict) and set(data) == {'schema', 'platform', 'variant'} and type(data.get('schema')) is int and data.get('schema') == 1,
            'Invalid package identity')
    require(data == package_record(data.get('platform'), data.get('variant')), 'Invalid package identity')
    return data


def package_binaries(platform, variant=None):
    variant = release_variant(platform, variant)
    if platform == 'windows':
        return {'VanityPro.exe'} if variant == 'desktop' else {'vanity.exe'}
    return {'vanity'}


def relative_name(name):
    require(isinstance(name, str) and name and '\\' not in name and ':' not in name,
            f'Invalid inventory path: {name!r}')
    path = PurePosixPath(name)
    require(not path.is_absolute() and all(p not in ('', '.', '..') for p in name.split('/')),
            f'Unsafe inventory path: {name!r}')
    for part in path.parts:
        base = part.split('.')[0].upper()
        require(not part.endswith(('.', ' ')) and not any(ord(c) < 32 for c in part)
                and base not in {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'}
                and not re.fullmatch(r'(COM|LPT)[1-9¹²³]', base), f'Unsafe Windows path component: {name!r}')
    return name


def safe_read(root, name):
    """Open components without following links; read through the pinned file handle."""
    parts = relative_name(name).split('/')
    root = Path(os.path.abspath(root))
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes as w
        import msvcrt
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        drive_type = kernel.GetDriveTypeW
        drive_type.argtypes = [w.LPCWSTR]
        require(drive_type(root.anchor) in (2, 3, 6), 'Packaging root must be on a local disk')
        create = kernel.CreateFileW
        create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
        create.restype = w.HANDLE
        close = kernel.CloseHandle
        close.argtypes = [w.HANDLE]
        class Info(ctypes.Structure):
            _fields_ = [('attributes', w.DWORD), ('creation', w.FILETIME),
                        ('access', w.FILETIME), ('write', w.FILETIME),
                        ('volume', w.DWORD), ('high', w.DWORD), ('low', w.DWORD),
                        ('links', w.DWORD), ('index_high', w.DWORD), ('index_low', w.DWORD)]
        inspect = kernel.GetFileInformationByHandle
        inspect.argtypes = [w.HANDLE, ctypes.POINTER(Info)]
        handles = []
        try:
            require(root.drive and not str(root).startswith('\\\\'), 'Packaging root must be a local drive path')
            current = Path(root.anchor)
            components = list(root.parts[1:]) + parts
            for index, part in enumerate([''] + components):
                if part:
                    current /= part
                leaf = index == len(components)
                handle = create(str(current), 0x80000000 if leaf else 0x81,
                                1, None, 3, 0x00200000 | 0x02000000, None)
                if handle == w.HANDLE(-1).value:
                    raise ctypes.WinError(ctypes.get_last_error())
                handles.append(handle)
                info = Info()
                if not inspect(handle, ctypes.byref(info)):
                    raise ctypes.WinError(ctypes.get_last_error())
                require(not info.attributes & 0x400, f'Reparse point in inventory: {name}')
                require(bool(info.attributes & 0x10) != leaf, f'Invalid inventory file type: {name}')
            fd = msvcrt.open_osfhandle(handles.pop(), os.O_RDONLY | os.O_BINARY)
            with os.fdopen(fd, 'rb') as file:
                return file.read()
        finally:
            for handle in reversed(handles):
                close(handle)
    descriptors = []
    try:
        # Walk the root itself as well as inventory components, without resolving links.
        fd = os.open(root.anchor, os.O_RDONLY | os.O_DIRECTORY)
        descriptors.append(fd)
        for part in list(root.parts[1:]) + parts[:-1]:
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            descriptors.append(fd)
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        with os.fdopen(fd, 'rb') as file:
            require(stat.S_ISREG(os.fstat(file.fileno()).st_mode), f'Not a regular file: {name}')
            return file.read()
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def manifest(kind, root=ROOT):
    require(kind in ('source', 'release'), 'Unknown manifest kind')
    return parse_manifest(safe_read(root, f'packaging/{kind}-files.json'))


def parse_manifest(payload):
    data = json.loads(payload)
    require(isinstance(data, dict) and set(data) == {'schema','files'}
            and data.get('schema') == 1 and isinstance(data.get('files'), list), 'Unsupported manifest')
    seen = set()
    for entry in data['files']:
        require(isinstance(entry, dict) and 'path' in entry
                and set(entry) <= {'path','kind','sha256'}, 'Unexpected manifest entry fields')
        name = relative_name(entry['path'])
        require(name.casefold() not in seen, f'Duplicate manifest entry: {name}')
        seen.add(name.casefold())
        require(not name.startswith(('docs/reports/', '.tools/', 'target/', 'artifacts/'))
                and not re.fullmatch(r'goal(?:v\d+)?\.md', name, re.I), f'Excluded input: {name}')
        require(entry.get('kind', 'file') in ('file', 'public-fixture'), 'Invalid manifest entry kind')
        if entry.get('kind') == 'public-fixture':
            require(re.fullmatch('[0-9a-f]{64}', entry.get('sha256', '')), f'Fixture must be pinned: {name}')
        else:
            require('sha256' not in entry, 'Only public fixtures have pinned hashes')
    return data['files']


def validate_payload(name, data, entry=None):
    if name == 'PACKAGE.json':
        parse_package(data)
        return
    if name in ('packaging/source-files.json', 'packaging/release-files.json'):
        parse_manifest(data)  # Validate these bytes, including the inactive policy.
        return
    if entry and entry.get('kind') == 'public-fixture':
        require(hashlib.sha256(data).hexdigest() == entry['sha256'], f'Public fixture changed: {name}')
        return
    try:
        text = data.decode('utf-8').strip()
    except UnicodeDecodeError:
        return
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        value = text
    def sensitive(value):
        if isinstance(value, dict):
            keys = {key.lower().replace('-', '_') for key in value}
            if keys & {'ciphertext', 'private_key', 'privatekey', 'secret_key', 'wif', 'xprv', 'seed'}:
                return True
            if str(value.get('format', '')).startswith('vanity-pro-') and 'metadata' in value:
                return True
            return any(sensitive(v) for v in value.values())
        if isinstance(value, list):
            if len(value) in (32, 64) and all(type(v) is int and 0 <= v <= 255 for v in value):
                return True
            return any(sensitive(v) for v in value)
        if isinstance(value, str):
            import base64
            try:
                if len(base64.b64decode(value, validate=True)) in (32, 64):
                    return True
            except ValueError:
                pass
            return bool(re.fullmatch(r'(?:0x)?[0-9a-fA-F]{64}|00[0-9a-fA-F]{64}|S[A-Z2-7]{55}|[5KL][1-9A-HJ-NP-Za-km-z]{50,51}|xprv[1-9A-HJ-NP-Za-km-z]+', value.strip()))
        return False
    # Numeric-only hex exports can also parse as JSON integers; inspect raw text.
    require(not sensitive(text) and not sensitive(value), f'Recovery material is not a packaging input: {name}')


def selected_files(kind, root=ROOT):
    result = {}
    for entry in manifest(kind, root):
        name = entry['path']
        data = safe_read(root, name)
        validate_payload(name, data, entry)
        result[name] = data
    return result


def write_archive(archive, prefix, files, executables=()):
    require(len(files) == len({n.casefold() for n in files}), 'Case-colliding output paths')
    for name in files:
        relative_name(name)
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as output:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(f'{prefix}/{name}')
            info.create_system = 3
            info.external_attr = (0o100755 if name in executables else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            output.writestr(info, data)


def dependency_notices(data, root=ROOT, platform='windows', variant=None):
    """Return notice paths after binding each package/version to the bundled lockfile."""
    import tomllib
    lock = tomllib.loads(safe_read(root, 'Cargo.lock').decode())
    packages = {(p['name'], p['version']) for p in lock['package']}
    variant = release_variant(platform, variant)
    policy_name = 'windows-cli' if (platform, variant) == ('windows', 'cli') else platform
    policy = json.loads(safe_read(root, f'packaging/dependencies-{policy_name}.json'))
    require(policy.get('schema') == 1 and policy.get('lock_sha256') == hashlib.sha256(safe_read(root, 'Cargo.lock')).hexdigest(), 'Dependency policy is stale for Cargo.lock')
    expected = {(p['name'], p['version']): p['files'] for p in policy['packages']}
    require(len(expected) == len(policy['packages']), 'Duplicate dependency policy package')
    rows = data.decode().splitlines()
    require(rows and rows[0].startswith('package\tversion\t'), 'Missing dependency inventory header')
    notices, seen = {}, set()
    for row in rows[1:]:
        fields = row.split('\t')
        require(len(fields) == 5, 'Malformed dependency inventory')
        name, version = fields[:2]
        require((name, version) in packages and (name, version) in expected and (name, version) not in seen, 'Unknown or duplicate dependency')
        seen.add((name, version))
        paths = fields[4].split(',')
        require(paths and all(paths), 'Dependency lacks notices')
        require(set(paths) == set(expected[(name, version)]), 'Dependency notice inventory differs from trusted policy')
        for path in paths:
            relative_name(path)
            require(path.startswith(f'{name}-{version}/'), 'Notice path belongs to another dependency')
            require('licenses/' + path not in notices, 'Duplicate dependency notice')
            notices['licenses/' + path] = expected[(name, version)][path]
    require(seen == set(expected) and seen, 'Missing dependency packages')
    return notices
