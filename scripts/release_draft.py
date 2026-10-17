"""Verify a complete binary release and upload it to an unpublished GitHub draft."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib

from package_inventory import ROOT, require
import verify_release


VARIANTS = {
    'windows': ('windows', 'desktop'),
    'windows-cli': ('windows', 'cli'),
    'linux': ('linux', 'cli'),
}


def version():
    return tomllib.loads((ROOT / 'Cargo.toml').read_text(encoding='utf-8'))['package']['version']


def validate_tag(tag):
    require(tag == 'v' + version(), f'Release tag must match Cargo.toml: v{version()}')


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def verify_assets(directory):
    directory = Path(directory)
    archives = {f'vanity-pro-{version()}-{target}-x64.zip': identity
                for target, identity in VARIANTS.items()}
    expected = set(archives) | {name + '.sha256' for name in archives}
    require(directory.is_dir() and {p.name for p in directory.iterdir()} == expected,
            'Release must contain exactly three binary ZIPs and their SHA256 sidecars')
    paths = [directory / name for name in sorted(expected)]
    require(all(p.is_file() and not p.is_symlink() for p in paths), 'Invalid release asset type')
    hashes = {p.name: digest(p) for p in paths}
    for name, identity in archives.items():
        rows = (directory / (name + '.sha256')).read_text(encoding='ascii').splitlines()
        require(rows == [f'{hashes[name]}  {name}'], f'Invalid archive checksum: {name}')
        report = verify_release.verify(directory / name)
        require((report['platform'], report['variant']) == identity,
                f'Archive identity differs from filename: {name}')
    return paths, hashes


def gh(*args):
    result = subprocess.run(['gh', *map(str, args)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'GitHub CLI failed')
    return result.stdout


def api(endpoint):
    return json.loads(gh('api', endpoint))


def find_release(repo, tag):
    # The by-tag endpoint only finds published releases. List releases to include drafts.
    matches = []
    page = 1
    while True:
        releases = api(f'repos/{repo}/releases?per_page=100&page={page}')
        matches.extend(release for release in releases if release['tag_name'] == tag)
        require(len(matches) <= 1, 'Multiple releases use this tag; review them before retrying')
        if len(releases) < 100:
            return matches[0] if matches else None
        page += 1


def verify_remote_tag(repo, tag, commit):
    target = api(f'repos/{repo}/git/ref/tags/{tag}')['object']
    for _ in range(10):
        if target['type'] == 'commit':
            require(target['sha'] == commit, 'Remote release tag differs from the tested commit')
            return
        require(target['type'] == 'tag', 'Release tag does not point to a commit')
        target = api(f'repos/{repo}/git/tags/{target["sha"]}')['object']
    raise ValueError('Release tag nesting exceeds the supported limit')


def notes(repo, commit):
    current = version()
    return f'''Download the ZIP for your platform, extract all files, and follow `START-HERE.md`.
No Rust, Python, or CUDA Toolkit installation is required to run the application.

| Download | Application |
|---|---|
| `vanity-pro-{current}-windows-x64.zip` | Windows x64 desktop: open `VanityPro.exe` |
| `vanity-pro-{current}-windows-cli-x64.zip` | Windows x64 CLI: run `vanity.exe --help` |
| `vanity-pro-{current}-linux-x64.zip` | Linux x64 CLI: run `./vanity --help` |

Each ZIP includes documentation, license notices, and internal checksums. Its `.sha256`
sidecar checks the downloaded archive. GPU searches need a compatible vendor OpenCL
driver; CPU searches do not require OpenCL. The Linux CLI is built on Ubuntu 24.04;
see `docs/BUILD.md` for compatibility details.

Built from [{commit[:12]}](https://github.com/{repo}/commit/{commit}).
'''


def publish_draft(repo, tag, commit, directory):
    validate_tag(tag)
    require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo or ''), 'Invalid repository')
    require(re.fullmatch(r'[0-9a-f]{40}', commit or ''), 'Expected the full tested commit SHA')
    paths, hashes = verify_assets(directory)
    verify_remote_tag(repo, tag, commit)
    existing = find_release(repo, tag)
    require(existing is None or existing['draft'], 'Published releases cannot be replaced')
    if existing:
        require({a['name'] for a in existing['assets']} <= set(hashes),
                'Existing draft contains unrecognized assets; review it before retrying')
    notes_file = Path(directory).parent / 'release-notes.md'
    notes_file.write_text(notes(repo, commit), encoding='utf-8')
    if existing is None:
        gh('release', 'create', tag, *paths, '--repo', repo, '--draft', '--verify-tag',
           '--target', commit, '--title', f'Vanity Pro {version()}', '--notes-file', notes_file)
    else:
        gh('release', 'upload', tag, *paths, '--repo', repo, '--clobber')
        gh('release', 'edit', tag, '--repo', repo, '--title', f'Vanity Pro {version()}',
           '--notes-file', notes_file)
    release = find_release(repo, tag)
    require(release is not None and release['draft'], 'Expected an unpublished draft')
    assets = {a['name']: a for a in release['assets']}
    require(len(assets) == len(release['assets']) and set(assets) == set(hashes),
            'Uploaded release asset inventory differs from verified inputs')
    for path in paths:
        asset = assets[path.name]
        require(asset['state'] == 'uploaded' and asset['size'] == path.stat().st_size
                and asset.get('digest') == 'sha256:' + hashes[path.name],
                f'Uploaded asset bytes differ from verified input: {path.name}')
    return {'url': release['html_url'], 'tag': tag, 'draft': True, 'assets': hashes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', default=os.environ.get('RELEASE_TAG'))
    parser.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY'))
    parser.add_argument('--commit', default=os.environ.get('GITHUB_SHA'))
    parser.add_argument('--assets', type=Path, default=ROOT / 'artifacts/releases')
    parser.add_argument('--check-tag', action='store_true')
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    validate_tag(args.tag)
    if args.check_tag:
        print(json.dumps({'tag': args.tag, 'version': version(), 'valid': True}))
    elif args.verify_only:
        _, hashes = verify_assets(args.assets)
        print(json.dumps({'tag': args.tag, 'assets': hashes, 'verified': True}))
    else:
        head = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
        require(head == args.commit, 'Checkout differs from the tested release commit')
        print(json.dumps(publish_draft(args.repo, args.tag, args.commit, args.assets)))


if __name__ == '__main__':
    main()
