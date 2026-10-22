"""Generate the fixed-width, empty Wart Dapp import database used by KeyManager.

The three marker values are replaced in memory with an address and a Fernet
encrypted synthetic or production key. Run this only when the import schema
changes, then review the resulting SQLite schema and integrity check.
"""

from pathlib import Path
from contextlib import closing
import sqlite3
import tempfile


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "src/key_manager/warthog_dapp_template.db"
ADDRESS = "A" * 48
TOKEN = "T" * 184
SALT = "S" * 24


def main():
    temporary_root = ROOT / "target" / "tmp"
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temporary_root) as directory:
        path = Path(directory) / "template.db"
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA page_size=4096")
            db.execute("""CREATE TABLE wallets (
                id INTEGER PRIMARY KEY AUTOINCREMENT, address TEXT, pk TEXT,
                salt TEXT, last_balance TEXT NOT NULL DEFAULT '0')""")
            db.execute("""CREATE TABLE friends (
                id INTEGER PRIMARY KEY AUTOINCREMENT, address TEXT, friend TEXT)""")
            db.execute("""CREATE TABLE data (
                id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, value TEXT)""")
            db.execute("INSERT INTO wallets(address, pk, salt) VALUES (?, ?, ?)",
                       (ADDRESS, TOKEN, SALT))
            db.commit()
            db.execute("VACUUM")
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        payload = path.read_bytes()
    for marker in (ADDRESS, TOKEN, SALT):
        assert payload.count(marker.encode()) == 1
    OUTPUT.write_bytes(payload)
    print(f"Wrote {OUTPUT} ({len(payload)} bytes)")


if __name__ == "__main__":
    main()
