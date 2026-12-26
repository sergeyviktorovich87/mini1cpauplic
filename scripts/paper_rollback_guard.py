"""Read-only paper compatibility probe for rollback to a version lacking 0021.
Call only alongside the exact preceding schema and backup checks. No repair,
reversal, or restoration of data. Do not ignore committed WAL rows.
"""
import sqlite3,sys,json
from historical_vat_rollback_guard import EXPECTED,REQUIRED,DOC_TABLES,WORKSPACE_TABLES,TRIGGERS as PRIOR_TRIGGERS,OLD_VAT,unique_object
from pathlib import Path

NEW="0021_realization_paper"
TABLE="ledger_realizationpaper"
TRIGGERS={"mini_realization_paper_insert","mini_realization_paper_update","mini_realization_paper_delete"}

def inspect_state(path, same_schema=False, registry_applied=False):
    p=Path(path)
    if not p.is_file() or p.is_symlink():return "unknown"
    try:
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=4) as c:
            c.execute("PRAGMA query_only=ON");c.execute("BEGIN")
            m=c.execute("SELECT COUNT(*) FROM django_migrations WHERE app='ledger' AND name=?",(NEW,)).fetchone()[0]
            table=c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone()[0]
            t={row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")} & TRIGGERS
            schema={n for n, in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            trigs={n for n, in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            if not (REQUIRED|DOC_TABLES|WORKSPACE_TABLES)<=schema or not PRIOR_TRIGGERS<=trigs:return "unknown"
            migrations=[x[0] for x in c.execute("SELECT name FROM django_migrations WHERE app='ledger'")]
            expected=EXPECTED|({NEW} if m==1 else set())|({"0022_party_registry_details"} if registry_applied else set())
            if set(migrations)!=expected or len(migrations)!=len(expected):return "unknown"
            if (m,table,t) not in ((0,0,set()),(1,1,TRIGGERS)):return "unknown"
            if c.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or c.execute("PRAGMA foreign_key_check").fetchone():return "unknown"
            for (raw,) in c.execute("SELECT data FROM ledger_invoicedraft WHERE issued_invoice_id IS NULL"):
                d=json.loads(raw,object_pairs_hook=unique_object)
                if type(d)!=dict or type(d.get("vat")) is not str or d["vat"] not in OLD_VAT|{"20"}:return "unknown"
            if same_schema:return "safe" if m==1 else "unknown"
            if not m:return "safe"
            return "protected" if c.execute("SELECT EXISTS(SELECT 1 FROM ledger_realizationpaper)").fetchone()[0] else "safe"
    except (OSError,sqlite3.Error,ValueError,TypeError):return "unknown"

if __name__=="__main__":
    same_schema=len(sys.argv)==3 and sys.argv[2]=="--same-schema"
    state=inspect_state(sys.argv[1],same_schema=same_schema) if len(sys.argv)==2 or same_schema else "unknown"
    print("MINI_PAPER_ROLLBACK_"+state.upper())
    sys.exit(0 if state=="safe" else 3 if state=="protected" else 1)
