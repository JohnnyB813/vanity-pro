"""Package the exact approved source inventory; never traverse live workspace trees."""
import hashlib
import json
from pathlib import Path
import re
import zipfile
from package_inventory import ROOT, selected_files, write_archive, require


def build(root=ROOT, destination=None):
    files = selected_files('source', root)
    version = re.search(r'^version = "([^"]+)"', files['Cargo.toml'].decode(), re.M)[1]
    name = f'vanity-pro-{version}-source'
    base = Path(destination) if destination else root / 'artifacts/releases'
    base.mkdir(parents=True, exist_ok=True)
    archive = base / (name + '.zip')
    write_archive(archive, name, files)
    with zipfile.ZipFile(archive) as output:
        require(output.testzip() is None, 'Source ZIP CRC mismatch')
        require(set(output.namelist()) == {f'{name}/{n}' for n in files}, 'Source ZIP inventory mismatch')
        for relative, payload in files.items():
            require(output.read(f'{name}/{relative}') == payload, f'Source ZIP byte mismatch: {relative}')
    inventory = {n: hashlib.sha256(b).hexdigest() for n, b in sorted(files.items())}
    (base / (name + '.inventory.json')).write_text(json.dumps(inventory, indent=2) + '\n', encoding='utf-8')
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (base / (name + '.zip.sha256')).write_text(f'{digest}  {archive.name}\n', encoding='ascii')
    return {'archive': str(archive), 'sha256': digest, 'source_files': len(files), 'inventory_verified': True}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path)
    print(json.dumps(build(destination=parser.parse_args().output_dir)))
