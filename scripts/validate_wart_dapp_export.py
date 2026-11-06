"""Independently import synthetic Vanity Pro Warthog `.db` fixtures into wart-dapp.

Run with the updated wart-dapp checkout's Python environment and only synthetic
fixtures written by `write_warthog_interop_fixtures`. No network is used.
"""

import argparse
import base64
import hashlib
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
    if {row["case"] for row in manifest["wallets"]} != {f"case-{i}" for i in range(4)}:
        raise ValueError("Unexpected synthetic fixture cases")
    db = DB(":memory:")
    try:
        for row in manifest["wallets"]:
            folder = fixtures / row["case"]
            core = json.loads((folder / "wallet.json").read_text())
            previous = None
            for filename in ("wart-dapp.db", "wart-dapp-repeat.db"):
                content = (folder / filename).read_bytes()
                if core["privateKey"].encode() in content:
                    raise ValueError("Plaintext private key appeared in Wart Dapp database")
                imported = DB(":memory:")
                try:
                    if imported.restore_snapshot(content) != 1 or imported.restore_snapshot(content) != 0:
                        raise ValueError("Wart Dapp import failed to merge exactly one wallet")
                    record = imported.get_wallet_by_address(row["address"])
                    address, key = unlock_wallet(record, PASSWORD)
                    if (address != core["address"] or key.to_string().hex() != core["privateKey"]
                            or key.get_verifying_key().to_string("compressed").hex() != row["public_key"]):
                        raise ValueError("Wart Dapp decrypted a different Warthog wallet")
                    digest = hashlib.sha256(b"Vanity Pro synthetic import qualification").digest()
                    signature = key.sign_digest_deterministic(digest, hashfunc=hashlib.sha256)
                    if not key.get_verifying_key().verify_digest(signature, digest):
                        raise ValueError("Imported Warthog wallet could not sign")
                    try:
                        unlock_wallet(record, "incorrect password")
                    except WalletPasswordError:
                        pass
                    else:
                        raise ValueError("Wart Dapp accepted the wrong wallet password")
                    token = bytearray(base64.urlsafe_b64decode(record[2]))
                    iv = bytes(token[9:25])
                    token[-1] ^= 1
                    damaged = list(record)
                    damaged[2] = base64.urlsafe_b64encode(token).decode()
                    try:
                        unlock_wallet(damaged, PASSWORD)
                    except WalletPasswordError:
                        pass
                    else:
                        raise ValueError("Wart Dapp accepted a corrupted encrypted key")
                    if previous is not None and (record[3] == previous[0] or iv == previous[1]):
                        raise ValueError("Repeated export reused its salt or IV")
                    previous = record[3], iv
                finally:
                    imported.con.close()
                expected = 1 if filename == "wart-dapp.db" else 0
                original = db.get_wallet_by_address(row["address"])
                if db.restore_snapshot(content) != expected:
                    raise ValueError("Import into an existing database merged the wrong wallet count")
                if original is not None and db.get_wallet_by_address(row["address"]) != original:
                    raise ValueError("Duplicate import replaced an existing wallet")
        if len(db.get_wallets()) != 4:
            raise ValueError("Import did not retain all four wallets")
    finally:
        db.con.close()
    print("Eight synthetic Wart Dapp imports, unlocks, signatures, tamper checks and merges passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dapp-root", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    args = parser.parse_args()
    validate(args.dapp_root, args.fixtures)


if __name__ == "__main__":
    main()
