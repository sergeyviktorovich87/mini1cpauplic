"""0024 rollback veto only. This is NOT a schema/rollback authorization.

Caller must independently verify exact migration graph and DDL, backup,
exclusive writer locks, old-image compatibility and the rest of rollback
policy. Old .34 silently strips kind/code in draft edits and cannot issue
typed draft data. Any typed draft or issued classification vetoes rollback.
"""
import json
import sqlite3
import sys
from pathlib import Path


def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("ambiguous draft")
        result[key] = value
    return result


def require_no_invoice_kind_data(connection):
    # Missing classification table, malformed draft data or unreadable DB fails
    # closed; never infer that absent schema/columns means safe rollback.
    if connection.execute(
        "SELECT EXISTS(SELECT 1 FROM ledger_invoicelineclassification)"
    ).fetchone() != (0,):
        raise ValueError("new typed invoice data")
    for (raw,) in connection.execute("SELECT data FROM ledger_invoicedraft"):
        draft = json.loads(raw, object_pairs_hook=unique_pairs)
        if type(draft) is not dict or type(draft.get("lines")) is not list:
            raise ValueError("unknown draft shape")
        for line in draft["lines"]:
            if type(line) is not dict or set(line) != {"name", "unit", "qty", "price"}:
                raise ValueError("new or unknown draft line data")


def main():
    if len(sys.argv) != 2:
        raise ValueError("usage: invoice_kind_data_guard.py DB")
    path = Path(sys.argv[1])
    if not path.is_file() or path.is_symlink():
        raise ValueError("invalid database")
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=4) as c:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        if c.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or c.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("invalid database")
        require_no_invoice_kind_data(c)
    print("MINI_INVOICE_KIND_DATA_ABSENT")  # NOT rollback approval


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, sqlite3.Error):
        print("MINI_INVOICE_KIND_ROLLBACK_VETO", file=sys.stderr)
        sys.exit(1)
