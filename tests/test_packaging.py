"""Synthetic security regressions; never use an operator wallet or session."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import warnings
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
PROJECT_VERSION = tomllib.loads((SCRIPTS.parent / 'Cargo.toml').read_text(encoding='utf-8'))['package']['version']
sys.path.insert(0, str(SCRIPTS))
import package_inventory as inventory
import package_source
import package_release
import verify_release


def pe(subsystem):
    data = bytearray(1024)
    data[:2] = b'MZ'
    struct.pack_into('<H', data, 0x84, 0x8664)
    struct.pack_into('<I', data, 0x3c, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<H', data, 0x86, 1)
    struct.pack_into('<H', data, 0x94, 0xf0)
    optional = 0x98
    struct.pack_into('<H', data, optional, 0x20b)
    struct.pack_into('<H', data, optional+68, subsystem)
    struct.pack_into('<I', data, optional+120, 0x1000)
    struct.pack_into('<IIII', data, optional+0xf0+8, 0x1000, 0x1000, 512, 512)
    return bytes(data)


class PackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root/'packaging').mkdir()
        (self.root/'README.md').write_text('Synthetic project documentation')
        (self.root/'Cargo.toml').write_text(f'[package]\nversion = "{PROJECT_VERSION}"\n')
        (self.root/'Cargo.lock').write_text('version = 4\n[[package]]\nname = "example"\nversion = "1.0"\n')
        self.dependency_policy()
        self.entries = [{'path': n} for n in ['README.md', 'Cargo.lock']]
        self.policy('release', self.entries)
        self.policy('source', self.entries + [{'path': 'Cargo.toml'}])

    def policy(self, kind, files):
        (self.root/f'packaging/{kind}-files.json').write_text(json.dumps({'schema': 1, 'files': files}))

    def dependency_policy(self, extra=()):
        packages = [{'name':'example','version':'1.0','files':{'example-1.0/LICENSE': hashlib.sha256(b'Public synthetic license').hexdigest()}}]
        packages.extend(extra)
        data = {'schema':1, 'lock_sha256':hashlib.sha256((self.root/'Cargo.lock').read_bytes()).hexdigest(), 'packages':packages}
        for platform in ['windows','windows-cli','linux']:
            (self.root/f'packaging/dependencies-{platform}.json').write_text(json.dumps(data))

    def release_files(self, platform='windows', variant='desktop'):
        files = inventory.selected_files('release', self.root)
        identity = inventory.package_record(platform, variant)
        if platform == 'windows':
            binary = {'VanityPro.exe': pe(2)} if variant == 'desktop' else {'vanity.exe': pe(3)}
        else:
            payload = bytearray(64)
            payload[:5] = b'\x7fELF\x02'
            struct.pack_into('<H', payload, 18, 62)
            binary = {'vanity': bytes(payload)}
        files.update(binary)
        files.update({'PACKAGE.json': json.dumps(identity).encode(),
                      'DEPENDENCIES.tsv': b'package\tversion\tSPDX license expression\trepository\tlicense files\nexample\t1.0\tMIT\t\texample-1.0/LICENSE\n',
                      'licenses/example-1.0/LICENSE': b'Public synthetic license'})
        return files

    def archive(self, files, name='candidate.zip'):
        files = dict(files)
        files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n' for n,b in sorted(files.items())).encode()
        path = self.root/name
        inventory.write_archive(path, 'candidate', files, {'vanity.exe', 'VanityPro.exe', 'vanity'})
        return path

    def test_desktop_and_cli_variants_have_exact_executable_sets(self):
        for index, (platform, variant, expected) in enumerate([
            ('windows', 'desktop', {'VanityPro.exe'}),
            ('windows', 'cli', {'vanity.exe'}),
            ('linux', 'cli', {'vanity'}),
        ]):
            with self.subTest(platform=platform, variant=variant):
                files = self.release_files(platform, variant)
                self.assertEqual(set(files) & {'VanityPro.exe', 'vanity.exe', 'vanity'}, expected)
                report = verify_release.verify(self.archive(files, f'variant-{index}.zip'), self.root)
                self.assertEqual(report['platform'], platform)
                self.assertEqual(report['variant'], variant)
                self.assertTrue(report['approved_inventory'])

    def test_variant_identity_subsystem_and_extra_program_are_rejected(self):
        desktop = self.release_files()
        cases = [
            {**desktop, 'vanity.exe': pe(3)},
            {name: data for name, data in desktop.items() if name != 'PACKAGE.json'},
            {**desktop, 'VanityPro.exe': pe(3)},
            {**desktop, 'PACKAGE.json': json.dumps({'schema': 1, 'platform': 'windows', 'variant': 'cli'}).encode()},
            {**desktop, 'PACKAGE.json': json.dumps({'schema': 1, 'platform': 'linux', 'variant': 'desktop'}).encode()},
            {**desktop, 'PACKAGE.json': json.dumps({'schema': 1, 'platform': 'windows', 'variant': 'desktop', 'seed': 'invalid'}).encode()},
        ]
        for index, files in enumerate(cases):
            with self.subTest(index=index), self.assertRaises(ValueError):
                verify_release.verify(self.archive(files, f'wrong-variant-{index}.zip'), self.root)
        wrong_machine = bytearray(pe(2))
        struct.pack_into('<H', wrong_machine, 0x84, 0xaa64)
        with self.assertRaisesRegex(ValueError, 'Expected PE x64'):
            verify_release.verify(self.archive({**desktop, 'VanityPro.exe': bytes(wrong_machine)}, 'wrong-machine.zip'), self.root)

    def test_dynamic_c_runtime_import_remains_rejected(self):
        payload = bytearray(pe(2))
        struct.pack_into('<I', payload, 512 + 12, 0x1100)
        imported = b'VCRUNTIME140.dll\0'
        payload[768:768 + len(imported)] = imported
        with self.assertRaisesRegex(ValueError, 'Dynamic C runtime import'):
            verify_release.pe(bytes(payload))

    def test_cli_metadata_excludes_gui_default_features(self):
        synthetic = {'resolve': {'root': 'root', 'nodes': [{'id': 'root', 'deps': []}]},
                     'packages': [{'id': 'root', 'name': 'vanity-pro', 'version': PROJECT_VERSION}]}
        for platform, variant, no_default in [('windows', 'desktop', False), ('windows', 'cli', True), ('linux', 'cli', True)]:
            with self.subTest(platform=platform, variant=variant), patch('package_release.subprocess.check_output', return_value=json.dumps(synthetic).encode()) as call:
                package_release.metadata(platform, variant)
                arguments = call.call_args.args[0]
                self.assertEqual('--no-default-features' in arguments, no_default)
                self.assertIn('--locked', arguments)
                self.assertIn('--offline', arguments)
        with self.assertRaises(ValueError):
            package_release.metadata('linux', 'desktop')

    def test_desktop_builder_needs_no_adjacent_cli(self):
        gui = self.root / 'VanityPro.exe'
        gui.write_bytes(pe(2))
        files = self.release_files()

        def synthetic_licenses(packages, destination):
            for name, data in files.items():
                if name == 'DEPENDENCIES.tsv' or name.startswith('licenses/'):
                    out = destination.parent / name
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(data)

        metadata = {'packages': [{'name': 'vanity-pro', 'version': PROJECT_VERSION}, {'name': 'example', 'version': '1.0'}]}
        with patch('package_release.ROOT', self.root), patch('package_release.metadata', return_value=metadata), patch('package_release.licenses', side_effect=synthetic_licenses):
            report = package_release.build('windows', binary=gui, destination=self.root / 'built')
        self.assertEqual(report['variant'], 'desktop')
        self.assertEqual(set(report['executables']), {'VanityPro.exe'})
        self.assertFalse((self.root / 'vanity.exe').exists())
        self.assertEqual(verify_release.verify(report['archive'], self.root)['variant'], 'desktop')

    def test_windows_cli_uses_its_own_complete_notice_policy(self):
        desktop = self.archive(self.release_files(), 'desktop-policy.zip')
        self.assertTrue(verify_release.verify(desktop, self.root)['approved_inventory'])
        policy_path = self.root / 'packaging/dependencies-windows-cli.json'
        policy = json.loads(policy_path.read_text())
        policy['packages'] = []
        policy_path.write_text(json.dumps(policy))
        with self.assertRaisesRegex(ValueError, 'Unknown or duplicate dependency'):
            verify_release.verify(self.archive(self.release_files('windows', 'cli'), 'cli-policy.zip'), self.root)
        self.assertTrue(verify_release.verify(desktop, self.root)['approved_inventory'])

    def test_unlisted_recovery_files_are_excluded_from_both_inventories(self):
        for folder in ['docs', 'scripts', 'tests', 'docs/reports']:
            path = self.root/folder
            path.mkdir(parents=True, exist_ok=True)
            (path/'renamed-backup.json').write_text('{"private_key":"synthetic"}')
            (path/'native.txt').write_text('11'*32)
        for kind in ['source', 'release']:
            files = inventory.selected_files(kind, self.root)
            self.assertFalse(any('backup' in n or 'native' in n or 'reports' in n for n in files))
        out = self.root/'output'
        report = package_source.build(self.root, out)
        with zipfile.ZipFile(report['archive']) as z:
            self.assertFalse(any('backup' in n or 'native' in n or 'reports' in n for n in z.namelist()))

    def test_selected_recovery_payloads_and_fixture_mutation_fail(self):
        payloads = [b'{"private_key":"synthetic"}', b'{"crypto":{"ciphertext":"synthetic"}}',
                    ('11'*32).encode(), json.dumps([1]*64).encode(),
                    b'S' + b'A'*55, b'A'*86 + b'==']
        for data in payloads:
            (self.root/'README.md').write_bytes(data)
            with self.assertRaises(ValueError):
                inventory.selected_files('release', self.root)
        data = b'{"private_key":"published synthetic vector"}'
        (self.root/'fixture.json').write_bytes(data)
        self.policy('source', [{'path':'fixture.json','kind':'public-fixture','sha256':hashlib.sha256(data).hexdigest()}])
        self.assertIn('fixture.json', inventory.selected_files('source', self.root))
        (self.root/'fixture.json').write_bytes(b'{"private_key":"changed"}')
        with self.assertRaises(ValueError):
            inventory.selected_files('source', self.root)

    def test_unsafe_missing_and_duplicate_manifest_paths_fail(self):
        for names in [['README.md','README.md'], ['../outside'], ['missing'], ['docs/reports/public.json'], ['goalv4.md']]:
            self.policy('source', [{'path': n} for n in names])
            with self.assertRaises((ValueError, OSError)):
                inventory.selected_files('source', self.root)

    def test_policy_filename_does_not_exempt_recovery_payload(self):
        self.policy('source', [{'path':'packaging/release-files.json'}])
        (self.root/'packaging/release-files.json').write_text('{"crypto":{"ciphertext":"synthetic recovery"}}')
        with self.assertRaises(ValueError):
            inventory.selected_files('source', self.root)
        with self.assertRaises(ValueError):
            inventory.validate_payload('packaging/release-files.json', b'{"schema":1,"files":[],"seed":"synthetic"}')

    def test_missing_dependency_rows_cannot_redefine_expected_inventory(self):
        with (self.root/'Cargo.lock').open('a') as file:
            file.write('\n[[package]]\nname = "second"\nversion = "2.0"\n')
        self.dependency_policy([{'name':'second','version':'2.0','files':{'second-2.0/LICENSE':hashlib.sha256(b'license').hexdigest()}}])
        archive = self.archive(self.release_files())
        with self.assertRaisesRegex(ValueError, 'Missing dependency packages'):
            verify_release.verify(archive, self.root)

    def test_approved_name_cannot_escape_through_linked_ancestor(self):
        target = self.root/'target'
        target.mkdir()
        (target/'file.txt').write_text('public')
        link = self.root/'linked'
        if os.name == 'nt':
            subprocess.run(['cmd','/c','mklink','/J',str(link),str(target)], check=True, capture_output=True)
            self.addCleanup(lambda: os.rmdir(link))
        else:
            link.symlink_to(target, target_is_directory=True)
        self.policy('source', [{'path':'linked/file.txt'}])
        with self.assertRaises((ValueError, OSError)):
            inventory.selected_files('source', self.root)

    def test_verifier_never_launches_adjacent_program(self):
        archive = self.archive(self.release_files())
        adjacent = archive.with_suffix('')
        adjacent.mkdir()
        (adjacent/'vanity.exe').write_bytes(b'Invalid executable execution tripwire')
        with patch('subprocess.check_output', side_effect=AssertionError('untrusted execution')):
            report = verify_release.verify(archive, self.root)
        self.assertFalse(report['runtime_checks_performed'])
        self.assertFalse(report['publisher_authenticated'])
        self.assertNotIn('cli_version', report)

    def test_extra_missing_duplicate_and_traversal_archive_members_fail(self):
        files = self.release_files()
        for index, changed in enumerate([{**files, 'docs/private.json':b'{"seed":"secret"}'},
                                         {n:b for n,b in files.items() if not n.startswith('licenses/')} ]):
            archive = self.archive(changed, f'invalid-{index}.zip')
            with self.assertRaises(ValueError):
                verify_release.verify(archive, self.root)
        for index, name in enumerate(['candidate/README.md', 'candidate/../escape']):
            archive = self.archive(files, f'member-{index}.zip')
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                with zipfile.ZipFile(archive, 'a') as z:
                    z.writestr(name, b'extra')
            with self.assertRaises(ValueError):
                verify_release.verify(archive, self.root)

    def test_checksums_fail_even_under_python_optimization(self):
        files = self.release_files()
        files['SHA256SUMS'] = b'0'*64 + b'  README.md\n'
        archive = self.root/'wrong.zip'
        inventory.write_archive(archive, 'candidate', files)
        for optimize in [[], ['-O']]:
            command = [sys.executable, *optimize, '-c',
                       'import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); import verify_release; verify_release.verify(Path(sys.argv[2]),Path(sys.argv[3]))',
                       str(SCRIPTS), str(archive), str(self.root)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Checksum mismatch', result.stderr)


if __name__ == '__main__':
    unittest.main()
