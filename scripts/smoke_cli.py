"""Run trusted, locally built CLI smoke checks. This executes the supplied program."""
import argparse
import json
from pathlib import Path
import subprocess
import tomllib
from package_inventory import ROOT, require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    binary = parser.parse_args().binary.absolute()
    def run(*args):
        return subprocess.check_output([str(binary), *args], text=True)
    version = tomllib.loads((ROOT / 'Cargo.toml').read_text())['package']['version']
    require(run('--version').strip().endswith(version), 'CLI version mismatch')
    profiles = json.loads(run('chains'))
    require(len(profiles) == 21 and len({p['profile']['chain'] for p in profiles}) == 18, 'Chain registry mismatch')
    require(any(p['profile'] == {'chain':'warthog','network':'mainnet','address_type':'account'}
                and p['cpu'] and p['opencl'] for p in profiles), 'Warthog profile missing')
    helptext = run('search', '--help').lower()
    require('hybrid' not in helptext and all(m in helptext for m in ['auto', 'cpu', 'opencl']), 'CLI backend mismatch')
    print(json.dumps({'trusted_cli_smoke_checks': True, 'version': version, 'profiles': len(profiles)}))


if __name__ == '__main__':
    main()
