"""Read-only alpha12 compatibility check for historical-VAT invoice drafts.

This never permits schema reversal or restores data. Caller must independently
verify the exact old image, backup, schema, and stop all state writers before
rollback. An unissued 20% draft cannot safely be served by alpha12.
"""
import json
import sqlite3
import sys
from pathlib import Path
from combined_documents_rollback_guard import ALPHA11, NEW, REQUIRED, DOC_TABLES, TRIGGERS, WORKSPACE_TABLES

OLD_VAT = {"none", "0", "5", "7", "10", "22"}
EXPECTED = ALPHA11 | set(NEW)


def unique_object(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def inspect_state(path):
    p = Path(path)
    if not p.is_file() or p.is_symlink():
        return "unknown"
    try:
        # Do not use immutable=1: it can omit committed WAL transactions.
        with sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=4) as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("BEGIN")
            entities = list(c.execute("SELECT type,name FROM sqlite_master"))
            tables = {n for t,n in entities if t == "table"}
            triggers = {n for t,n in entities if t == "trigger"}
            if not (REQUIRED | DOC_TABLES | WORKSPACE_TABLES) <= tables or not TRIGGERS <= triggers:
                return "unknown"
            migrations = [x[0] for x in c.execute("SELECT name FROM django_migrations WHERE app='ledger'")]
            if set(migrations) != EXPECTED or len(migrations) != len(EXPECTED):
                return "unknown"
            if c.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or c.execute("PRAGMA foreign_key_check").fetchone():
                return "unknown"
            protected = False
            for (raw,) in c.execute("SELECT data FROM ledger_invoicedraft WHERE issued_invoice_id IS NULL"):
                d = json.loads(raw, object_pairs_hook=unique_object)
                if type(d) is not dict or type(d.get("vat")) is not str:
                    return "unknown"
                if d["vat"] == "20":
                    protected = True
                elif d["vat"] not in OLD_VAT:
                    return "unknown"
            return "protected" if protected else "safe"
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return "unknown"


if __name__ == "__main__":
    state = inspect_state(sys.argv[1]) if len(sys.argv) == 2 else "unknown"
    if state == "safe":
        print("MINI_ALPHA12_VAT_ROLLBACK_SAFE")
    else:
        print("MINI_ALPHA12_VAT_ROLLBACK_BLOCKED", file=sys.stderr)
        sys.exit(3 if state == "protected" else 1)
