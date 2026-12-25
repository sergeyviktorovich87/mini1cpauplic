"""Fail closed before starting any code without workspace access checks."""
import sqlite3,sys
from pathlib import Path

PROTECTED=("ledger_workspace","ledger_workspacemembership","ledger_platformadministrator","ledger_workspaceinvite","ledger_workspaceorganizationoperation")
def untouched(db_path):
    p=Path(db_path)
    if not p.is_file() or p.is_symlink():return False
    try:
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=4) as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("BEGIN")
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "ledger_organization" not in tables:return False
            cols={r[1] for r in c.execute("PRAGMA table_info(ledger_organization)")}
            if "workspace_id" in cols and c.execute("SELECT EXISTS(SELECT 1 FROM ledger_organization WHERE workspace_id IS NOT NULL)").fetchone()[0]:return False
            for table in PROTECTED:
                if table in tables and c.execute('SELECT EXISTS(SELECT 1 FROM "'+table+'")').fetchone()[0]:return False
            return True
    except (OSError,sqlite3.Error,ValueError):return False
if __name__=="__main__":
    if len(sys.argv)!=2 or not untouched(sys.argv[1]):
        print("MINI_PRE_WORKSPACE_ROLLBACK_BLOCKED",file=sys.stderr);sys.exit(1)
    print("MINI_PRE_WORKSPACE_ROLLBACK_SAFE")
