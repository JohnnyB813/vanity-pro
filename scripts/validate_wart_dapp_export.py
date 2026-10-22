"""Independently import synthetic Vanity Pro Warthog `.db` fixtures into wart-dapp.

Run with the updated wart-dapp checkout's Python environment and only synthetic
fixtures written by `write_warthog_interop_fixtures`. No network is used.
"""

import argparse
import json
from pathlib import Path
import sys


PASSWORD = "PUBLIC-SYNTHETIC-WARTHOG-PASSWORD"


def validate(dapp_root: Path, fixtures: Path):
    sys.path.insert(0, str(dapp_root.resolve()))
    from db import DB
    from utils import WalletPasswordError, unlock_wallet

    manifest = json.loads((fixtures / "manifest.json").read_text())
    if manifest.get("synthetic") is not True or len(manifest.get("wallets", [])) != 4:
        raise ValueError("Only the four explicit synthetic fixture wallets are accepted")
    for row in manifest["wallets"]:
        folder = fixtures / row["case"]
        content = (folder / "wart-dapp.db").read_bytes()
        core = json.loads((folder / "wallet.json").read_text())
        if core["privateKey"].encode() in content:
            raise ValueError("Plaintext private key appeared in Wart Dapp database")
        db = DB(":memory:")
        try:
            if db.restore_snapshot(content) != 1 or db.restore_snapshot(content) != 0:
                raise ValueError("Wart Dapp import failed to merge exactly one wallet")
            record = db.get_wallet_by_address(row["address"])
            address, key = unlock_wallet(record, PASSWORD)
            if address != core["address"] or key.to_string().hex() != core["privateKey"]:
                raise ValueError("Wart Dapp decrypted a different Warthog wallet")
            try:
                unlock_wallet(record, "incorrect password")
            except WalletPasswordError:
                pass
            else:
                raise ValueError("Wart Dapp accepted the wrong wallet password")
        finally:
            db.con.close()
    print("Four synthetic Wart Dapp database imports and unlocks passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dapp-root", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    args = parser.parse_args()
    validate(args.dapp_root, args.fixtures)


if __name__ == "__main__":
    main()
