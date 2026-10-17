"""Independent DEVELOPMENT validation of throwaway test wallets; never prints keys.

Requires eth-keyfile==0.8.1 and eth-keys==0.7.0. The constant test passwords are
intentional; this script is not a production wallet utility. No network is used.
"""
import argparse
import json
from pathlib import Path

from eth_keyfile import decode_keyfile_json
from eth_keys import keys

ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


def verify(root: Path):
    job = json.loads((root / "session/job.json").read_text())
    result = json.loads((root / "session/results.json").read_text())["candidate"]
    seed_store = json.loads((root / "session/seed.keystore.json").read_text())
    wallet_store = json.loads((root / "wallet.json").read_text())
    seed = decode_keyfile_json(seed_store, b"throwaway seed password")
    wallet = decode_keyfile_json(wallet_store, b"throwaway wallet password")
    offset = int(result["offset"], 16)
    assert 0 <= offset < ORDER, "noncanonical offset"
    assert keys.PrivateKey(seed).public_key.to_compressed_bytes().hex() == job["public_key"], "initial public-key mismatch"
    assert int.from_bytes(wallet) == (int.from_bytes(seed) + offset) % ORDER, "private-key reconstruction mismatch"
    address = keys.PrivateKey(wallet).public_key.to_checksum_address()
    assert address[2:].lower() == result["address"], "candidate address mismatch"
    assert address[2:].lower().startswith(job["pattern"]["prefix"]), "prefix mismatch"
    assert address[2:].lower().endswith(job["pattern"]["suffix"]), "suffix mismatch"
    try:
        decode_keyfile_json(wallet_store, b"wrong password")
    except ValueError:
        pass
    else:
        raise AssertionError("incorrect password accepted")
    return {"fixture": root.name, "independent_libraries": ["eth-keyfile 0.8.1", "eth-keys 0.7.0"], "address": address, "verified": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps([verify(root) for root in args.fixtures], indent=2))
