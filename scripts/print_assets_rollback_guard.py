"""Read-only fail-closed gate before serving code older than print-assets migration.

Necessary, not sufficient, for rollback. Migration rehearsal, backups,
old/new application health, and other feature-specific gates remain mandatory.
"""
import json,sqlite3,sys
from pathlib import Path

TABLES={"ledger_printasset","ledger_invoiceprintassets"}
def safe_to_serve_older_code(db_path):
    p=Path(db_path)
    if not p.is_file() or p.is_symlink():return False
    try:
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=4) as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("BEGIN")
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"ledger_invoice","ledger_invoicedraft","django_migrations"}<=tables:return False
            present=TABLES&tables
            if present and present!=TABLES:return False
            if present:
                if c.execute("SELECT EXISTS(SELECT 1 FROM ledger_invoiceprintassets)").fetchone()[0]:return False
                # Older settings would hide stored images; do not silently undo feature access.
                if c.execute("SELECT EXISTS(SELECT 1 FROM ledger_printasset)").fetchone()[0]:return False
            for (data,) in c.execute("SELECT data FROM ledger_invoicedraft"):
                doc=json.loads(data)
                if type(doc)!=dict:return False
                selection=doc.get("print_assets",{})
                if type(selection)!=dict or selection:return False
            return True
    except (OSError,sqlite3.Error,ValueError,TypeError):return False

if __name__=="__main__":
    if len(sys.argv)!=2 or not safe_to_serve_older_code(sys.argv[1]):
        print("MINI_PRE_PRINT_ASSETS_ROLLBACK_BLOCKED",file=sys.stderr);sys.exit(1)
    print("MINI_PRE_PRINT_ASSETS_ROLLBACK_SAFE")
