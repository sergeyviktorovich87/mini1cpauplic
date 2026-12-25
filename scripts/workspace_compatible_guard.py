"""Validate workspace mode and fingerprint scope graph without emitting records."""
from pathlib import Path
import hashlib,json,sqlite3,sys
from workspace_rollback_guard import untouched,PROTECTED

def snapshot(path,mode):
    p=Path(path)
    if p.is_symlink() or not p.is_file():raise ValueError("Invalid database")
    if mode not in ("0","1"):raise ValueError("Invalid mode")
    if mode=="0" and not untouched(p):raise ValueError("Mapped database requires enabled workspaces")
    with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True) as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA foreign_key_check").fetchone():raise ValueError("Invalid references")
        if mode=="1":
            if db.execute("SELECT EXISTS(SELECT 1 FROM ledger_organization WHERE workspace_id IS NULL)").fetchone()[0]:raise ValueError("Unmapped organization")
            if not db.execute("SELECT EXISTS(SELECT 1 FROM ledger_platformadministrator)").fetchone()[0]:raise ValueError("Uninitialized workspace platform")
            if db.execute("""SELECT EXISTS(SELECT 1 FROM ledger_workspace w WHERE NOT EXISTS(
                SELECT 1 FROM ledger_workspacemembership m WHERE m.workspace_id=w.id AND m.user_id=w.owner_id AND m.role='owner'))""").fetchone()[0]:
                raise ValueError("Owner scope missing")
        digest=hashlib.sha256()
        for table in PROTECTED+("ledger_organization","ledger_membership"):
            for row in db.execute('SELECT * FROM "'+table+'" ORDER BY 1'):
                digest.update(json.dumps([table,row],ensure_ascii=True,default=repr).encode()+b"\n")
        # Effective permission changes through auth flags must invalidate the graph.
        # Never include password hashes, contact details or session credentials.
        for row in db.execute('SELECT id,is_active,is_staff,is_superuser FROM auth_user ORDER BY id'):
            digest.update(json.dumps(['auth_user_flags',row],ensure_ascii=True).encode()+b'\n')
        return digest.hexdigest()
if __name__=="__main__":
    try:print(snapshot(sys.argv[1],sys.argv[2]))
    except (ValueError,sqlite3.Error,OSError,IndexError):
        print("MINI_WORKSPACE_MODE_OR_SCOPE_UNCONFIRMED",file=sys.stderr);sys.exit(1)
