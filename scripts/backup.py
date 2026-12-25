"""Private SQLite snapshot, no overwrite. Never restore into live path here."""
import sqlite3, os, sys, tempfile
from pathlib import Path
from contextlib import closing

def snapshot(source,target):
    source=Path(source).resolve(strict=True)
    target=Path(target).absolute()
    if not source.is_file() or source==target.resolve():
        raise ValueError("invalid paths")
    fd,temp=tempfile.mkstemp(prefix=".mini-backup-",suffix=".part",dir=target.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as src:
            with closing(sqlite3.connect(temp)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                    raise RuntimeError("integrity check failed")
                if dst.execute("PRAGMA foreign_key_check").fetchall():
                    raise RuntimeError("foreign key check failed")
                dst.execute("PRAGMA journal_mode=DELETE")
        with open(temp,"rb") as f:os.fsync(f.fileno())
        # Publish only a complete verified snapshot. Existing target is untouched.
        os.link(temp,target)
        fd=os.open(target.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        Path(temp).unlink(missing_ok=True)
if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit("backup.py SOURCE NEW_TARGET")
    snapshot(sys.argv[1],sys.argv[2])
    print("MINI_BACKUP_VERIFIED")
