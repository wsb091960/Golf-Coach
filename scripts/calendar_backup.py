"""Create an exclusive SQLite online backup and validate it before a release."""
import argparse
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3


def backup(source: Path, target: Path):
    source = source.resolve(strict=True)
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(target)) as dst:
            if not src.execute("SELECT 1 FROM sqlite_master WHERE name='students'").fetchone():
                raise RuntimeError("Wrong database")
            src.backup(dst, pages=256)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("Integrity check failed")
            if dst.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Foreign key check failed")
        with target.open("rb") as f:
            os.fsync(f.fileno())
            return hashlib.file_digest(f, "sha256").hexdigest()
    except Exception:
        target.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    print("Verified SQLite backup SHA256", backup(args.source,args.target))
