"""Draft-release contracts with synthetic assets and mocked GitHub responses."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import release_draft as draft


class DraftReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / 'assets'
        self.directory.mkdir()
        self.tag = 'v' + draft.version()
        self.repo = 'example/project'
        self.commit = 'a' * 40
        for target in draft.VARIANTS:
            name = f'vanity-pro-{draft.version()}-{target}-x64.zip'
            payload = ('synthetic ' + target).encode()
            (self.directory / name).write_bytes(payload)
            (self.directory / (name + '.sha256')).write_text(
                hashlib.sha256(payload).hexdigest() + '  ' + name + '\n', encoding='ascii')
        self.verifier = patch.object(draft.verify_release, 'verify', side_effect=self.report)
        self.verifier.start()
        self.addCleanup(self.verifier.stop)

    def report(self, path):
        target = path.name.removeprefix(f'vanity-pro-{draft.version()}-').removesuffix('-x64.zip')
        platform, variant = draft.VARIANTS[target]
        return {'platform': platform, 'variant': variant}

    def release(self, published=False):
        return {'draft': not published, 'tag_name': self.tag, 'html_url': 'https://example.test/draft',
                'assets': [{'name': p.name, 'state': 'uploaded', 'size': p.stat().st_size,
                            'digest': 'sha256:' + draft.digest(p)} for p in self.directory.iterdir()]}

    def test_tag_must_match_source_version(self):
        draft.validate_tag(self.tag)
        for tag in [None, 'main', 'v99.99.99', self.tag + '-wrong', self.tag + ';echo bad']:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                draft.validate_tag(tag)

    def test_missing_extra_or_changed_bytes_stop_before_github(self):
        for mutation in ['missing', 'extra', 'changed']:
            with self.subTest(mutation=mutation), patch.object(draft, 'api') as api:
                path = self.directory / next(p.name for p in self.directory.glob('*.zip'))
                original = path.read_bytes()
                if mutation == 'missing':
                    path.unlink()
                elif mutation == 'extra':
                    (self.directory / 'unexpected.txt').write_text('synthetic')
                else:
                    path.write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    draft.publish_draft(self.repo, self.tag, self.commit, self.directory)
                api.assert_not_called()
                path.write_bytes(original)
                (self.directory / 'unexpected.txt').unlink(missing_ok=True)

    def test_wrong_package_identity_is_rejected(self):
        with patch.object(draft.verify_release, 'verify', return_value={'platform': 'linux', 'variant': 'cli'}):
            with self.assertRaisesRegex(ValueError, 'identity'):
                draft.verify_assets(self.directory)

    def test_remote_tag_must_still_point_to_tested_commit(self):
        with patch.object(draft, 'api', return_value={'object': {'type': 'commit', 'sha': 'b' * 40}}), \
                patch.object(draft, 'gh') as gh:
            with self.assertRaisesRegex(ValueError, 'tested commit'):
                draft.publish_draft(self.repo, self.tag, self.commit, self.directory)
            gh.assert_not_called()

    def test_annotated_tag_is_resolved_to_its_commit(self):
        with patch.object(draft, 'api', side_effect=[
            {'object': {'type': 'tag', 'sha': 'b' * 40}},
            {'object': {'type': 'commit', 'sha': self.commit}},
        ]) as api:
            draft.verify_remote_tag(self.repo, self.tag, self.commit)
            self.assertEqual(api.call_args_list[1].args[0], f'repos/{self.repo}/git/tags/' + 'b' * 40)

    def test_published_release_is_never_changed(self):
        with patch.object(draft, 'api', side_effect=[
            {'object': {'type': 'commit', 'sha': self.commit}}, [self.release(published=True)]
        ]), patch.object(draft, 'gh') as gh:
            with self.assertRaisesRegex(ValueError, 'Published releases'):
                draft.publish_draft(self.repo, self.tag, self.commit, self.directory)
            gh.assert_not_called()

    def test_new_release_is_a_draft_with_complete_verified_assets(self):
        with patch.object(draft, 'api', side_effect=[
            {'object': {'type': 'commit', 'sha': self.commit}}, [], [self.release()]
        ]), patch.object(draft, 'gh') as gh:
            result = draft.publish_draft(self.repo, self.tag, self.commit, self.directory)
            args = gh.call_args.args
            self.assertEqual(args[:3], ('release', 'create', self.tag))
            self.assertIn('--draft', args)
            self.assertIn('--verify-tag', args)
            self.assertTrue(result['draft'])
            self.assertEqual(len(result['assets']), 6)

    def test_retry_updates_only_the_existing_draft(self):
        with patch.object(draft, 'api', side_effect=[
            {'object': {'type': 'commit', 'sha': self.commit}}, [self.release()], [self.release()]
        ]), patch.object(draft, 'gh') as gh:
            draft.publish_draft(self.repo, self.tag, self.commit, self.directory)
            self.assertEqual([c.args[:2] for c in gh.call_args_list],
                             [('release', 'upload'), ('release', 'edit')])
            self.assertIn('--clobber', gh.call_args_list[0].args)

    def test_remote_digest_mismatch_fails_verification(self):
        release = self.release()
        release['assets'][0]['digest'] = 'sha256:' + '0' * 64
        with patch.object(draft, 'api', side_effect=[
            {'object': {'type': 'commit', 'sha': self.commit}}, [], [release]
        ]), patch.object(draft, 'gh'):
            with self.assertRaisesRegex(ValueError, 'Uploaded asset bytes'):
                draft.publish_draft(self.repo, self.tag, self.commit, self.directory)

    def test_draft_lookup_includes_older_pages(self):
        release = self.release()
        with patch.object(draft, 'api', side_effect=[
            [{'tag_name': 'unrelated'}] * 100, [release]
        ]) as api:
            self.assertEqual(draft.find_release(self.repo, self.tag), release)
            self.assertTrue(api.call_args.args[0].endswith('page=2'))

    def test_duplicate_releases_are_rejected(self):
        with patch.object(draft, 'api', return_value=[self.release(), self.release()]):
            with self.assertRaisesRegex(ValueError, 'Multiple releases'):
                draft.find_release(self.repo, self.tag)

    def test_api_errors_never_mean_no_existing_release(self):
        for status in ['404', '403']:
            response = subprocess.CompletedProcess([], 1, json.dumps({'status': status}), 'API failed')
            with self.subTest(status=status), patch.object(draft.subprocess, 'run', return_value=response):
                with self.assertRaises(RuntimeError):
                    draft.find_release(self.repo, self.tag)


if __name__ == '__main__':
    unittest.main()
