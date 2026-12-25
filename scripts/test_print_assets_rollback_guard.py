"""Synthetic SQLite-only guard regression; no actual business data."""
from pathlib import Path
import sqlite3,tempfile
from print_assets_rollback_guard import safe_to_serve_older_code as ok

with tempfile.TemporaryDirectory() as d:
 p=Path(d)/"db.sqlite3"; assert not ok(p)
 with sqlite3.connect(p) as c:
    c.execute("CREATE TABLE ledger_invoice(id text)")
    c.execute("CREATE TABLE ledger_invoicedraft(id text,data text)")
    c.execute("CREATE TABLE django_migrations(id text)")
    c.execute("INSERT INTO ledger_invoicedraft VALUES ('draft','{}')")
 assert ok(p)
 with sqlite3.connect(p) as c:c.execute("CREATE TABLE ledger_printasset(id text)")
 assert not ok(p)
 with sqlite3.connect(p) as c:c.execute("CREATE TABLE ledger_invoiceprintassets(id text)")
 assert ok(p)
 for t in ("ledger_printasset","ledger_invoiceprintassets"):
    with sqlite3.connect(p) as c:c.execute("INSERT INTO "+t+" VALUES ('synthetic')")
    assert not ok(p)
    with sqlite3.connect(p) as c:c.execute("DELETE FROM "+t)
 assert ok(p)
 with sqlite3.connect(p) as c:c.execute("UPDATE ledger_invoicedraft SET data=?",('{"print_assets":{"stamp":"x"}}',))
 assert not ok(p)
 with sqlite3.connect(p) as c:c.execute("UPDATE ledger_invoicedraft SET data=?",('{"print_assets":{}}',))
 assert ok(p)
 with sqlite3.connect(p) as c:c.execute("UPDATE ledger_invoicedraft SET data='invalid-json'")
 assert not ok(p)
 link=Path(d)/"link";link.symlink_to(p);assert not ok(link)
print("PRINT_ASSETS_ROLLBACK_GUARD_OK missing, partial, linked, retained asset, selected draft, corrupt, symlink denied; empty additive schema allowed")
