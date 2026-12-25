import os,sqlite3,tempfile
from pathlib import Path
from backup import snapshot
with tempfile.TemporaryDirectory() as td:
    src=Path(td)/"test.sqlite"
    dst=Path(td)/"backup.sqlite"
    restore=Path(td)/"restored.sqlite"
    live=sqlite3.connect(src)
    live.execute("PRAGMA journal_mode=WAL")
    live.execute("CREATE TABLE demo (amount integer)")
    live.execute("INSERT INTO demo VALUES (6800000)")
    live.commit()
    assert src.with_name(src.name+"-wal").exists()
    snapshot(src,dst)
    assert os.stat(dst).st_mode & 0o777==0o600
    try:snapshot(src,dst);raise AssertionError("overwrite allowed")
    except FileExistsError:pass
    live.execute("INSERT INTO demo VALUES (1)");live.commit()
    snapshot(dst,restore)
    with sqlite3.connect(restore) as result:
        assert result.execute("SELECT amount FROM demo").fetchall()==[(6800000,)]
    live.close()
print("MINI WAL backup and isolated restore OK")
