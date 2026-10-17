"""Build-time notice recovery for registry crates omitting workspace licenses.

Uses each published crate's VCS commit, records URL/digest provenance, and never
executes downloaded content. CC0 declarations use the SPDX standard legal text.
Normal packaging is offline and refuses packages without license text.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def recover(package):
    name, version = package['name'], package['version']
    assert re.fullmatch(r'[A-Za-z0-9_.+-]+', name)
    assert re.fullmatch(r'[A-Za-z0-9_.+-]+', version)
    crate = Path(package['manifest_path']).parent
    vcs_path = crate / '.cargo_vcs_info.json'
    vcs = json.loads(vcs_path.read_text()) if vcs_path.exists() else {}
    commit = vcs.get('git', {}).get('sha1')
    expression = package['license']
    if expression == 'CC0-1.0':
        candidates = [('CC0-1.0.txt', 'https://spdx.org/licenses/CC0-1.0.txt')]
    else:
        repo = urlparse(package['repository'])
        assert repo.hostname == 'github.com', repo
        owner, project = repo.path.strip('/').split('/')[:2]
        assert commit and re.fullmatch(r'[0-9a-f]{40}', commit), package
        names = []
        if 'MIT' in expression:
            names += ['LICENSE-MIT', 'LICENSE-MIT.txt']
        if 'Apache-2.0' in expression:
            names += ['LICENSE-APACHE', 'LICENSE-APACHE.txt']
        names += ['LICENSE', 'LICENSE.txt', 'LICENSE.md', 'COPYING', 'license', 'README.md']
        path = Path(vcs.get('path_in_vcs', ''))
        prefixes = [p.as_posix().strip('.') for p in [path, *path.parents]]
        prefixes = list(dict.fromkeys([*prefixes, '']))
        candidates = [(Path(n).name, f'https://raw.githubusercontent.com/{owner}/{project}/{commit}/{prefix+"/" if prefix else ""}{n}')
                      for prefix in prefixes for n in names]
    for filename, url in candidates:
        try:
            with urlopen(Request(url, headers={'User-Agent':'Vanity-Pro-license-packager'}), timeout=15) as response:
                content = response.read(131073)
        except HTTPError as error:
            if error.code == 404:
                continue
            raise
        assert len(content) <= 131072
        source_digest = hashlib.sha256(content).hexdigest()
        if expression == 'CC0-1.0':
            # SPDX adds matching-template delimiters around optional prose.
            # Retain the prose and every legal clause, removing only the markers.
            content = re.sub(r'<<[^>]*>>', '', content.decode('utf-8')).encode('utf-8')
        text = ' '.join(content.decode('utf-8').split())
        recognized = (
            ('MIT' in expression and 'Permission is hereby granted, free of charge' in text)
            or ('Apache-2.0' in expression and 'Apache License' in text and 'Version 2.0' in text)
            or ('CC0-1.0' in expression and 'CC0 1.0 Universal' in text)
            or ('BSL-1.0' in expression and 'Boost Software License' in text)
        )
        if not recognized:
            continue
        destination = ROOT / 'licenses' / 'crates' / f'{name}-{version}'
        destination.mkdir(parents=True, exist_ok=True)
        (destination / filename).write_bytes(content)
        source = {'package':name,'version':version,'declared_license':expression,
                  'repository':package['repository'],'crate_vcs_commit':commit,
                  'url':url,'download_sha256':source_digest,
                  'sha256':hashlib.sha256(content).hexdigest()}
        (destination / 'SOURCE.json').write_text(json.dumps(source,indent=2)+'\n')
        return source
    raise RuntimeError(f'No complete declared license text for {name} {version}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--metadata',type=Path,required=True)
    parser.add_argument('--inventory',type=Path,required=True)
    args = parser.parse_args()
    rows = args.inventory.read_text().splitlines()[1:]
    missing = {(r.split('\t')[0],r.split('\t')[1]) for r in rows if not r.split('\t')[4]}
    packages = [p for p in json.loads(args.metadata.read_text())['packages']
                if (p['name'],p['version']) in missing]
    assert len(packages) == len(missing)
    with ThreadPoolExecutor(max_workers=6) as pool:
        sources = list(pool.map(recover, packages))
    (ROOT / 'licenses' / 'crates' / 'SOURCES.json').write_text(json.dumps(sources,indent=2)+'\n')
    print(f'Recovered complete notices for {len(sources)} packages')


if __name__ == '__main__':
    main()
