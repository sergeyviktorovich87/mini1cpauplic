"""Synthetic SQLite-only guard regression; no actual business data."""
from pathlib import Path
import sqlite3,tempfile,sys
from workspace_rollback_guard import untouched,PROTECTED
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/"db.sqlite3"; assert not untouched(p)
 with sqlite3.connect(p) as c:
  c.execute("CREATE TABLE ledger_organization(id text)")
  c.execute("INSERT INTO ledger_organization VALUES ('synthetic-org')")
 assert untouched(p)
 with sqlite3.connect(p) as c:
  c.execute("ALTER TABLE ledger_organization ADD COLUMN workspace_id text")
  for t in PROTECTED:c.execute('CREATE TABLE "'+t+'"(id text)')
 assert untouched(p)
 with sqlite3.connect(p) as c:c.execute("UPDATE ledger_organization SET workspace_id='synthetic-ws'")
 assert not untouched(p)
 with sqlite3.connect(p) as c:c.execute("UPDATE ledger_organization SET workspace_id=NULL")
 for t in PROTECTED:
  with sqlite3.connect(p) as c:c.execute('INSERT INTO "'+t+'" VALUES ("synthetic")')
  assert not untouched(p),t
  with sqlite3.connect(p) as c:c.execute('DELETE FROM "'+t+'"')
 assert untouched(p)
 l=Path(d)/"link";l.symlink_to(p)
 assert not untouched(l)
print("PRE_WORKSPACE_ROLLBACK_GUARD_OK legacy and empty additive schema allowed; mapped org/new rows/missing/symlink denied")
