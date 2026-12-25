"""Synthetic previous schema -> finance schema -> isolated restoration."""
import os,subprocess,sys,tempfile,sqlite3
from pathlib import Path
from backup import snapshot
root=Path(__file__).resolve().parent.parent
secret="synthetic-test-secret-key-0123456789-abcdefghijk-lmnop"
with tempfile.TemporaryDirectory() as d:
    d=Path(d); db=d/"old.sqlite";bak=d/"old-backup.sqlite";restored=d/"recovered.sqlite"
    def run(*cmd, target=db):
        env=os.environ.copy()|{"MINI_SECRET_KEY":secret,"MINI_HOST":"testserver","MINI_DB":str(target)}
        env.pop("MINI_TEST_DB",None)
        subprocess.run([sys.executable,str(root/"manage.py"),*cmd],cwd=root,env=env,check=True,stdout=subprocess.DEVNULL)
    run("migrate","ledger","0004")
    run("migrate","sessions")
    run("migrate","auth")
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO ledger_organization(id,name,revision) VALUES(?,?,?)",("a"*32,"Demo",7))
        con.execute("INSERT INTO ledger_party(id,organization_id,name,archived) VALUES(?,?,?,?)",("b"*32,"a"*32,"Party",0))
        con.execute("INSERT INTO auth_user(password,is_superuser,username,first_name,last_name,email,is_staff,is_active,date_joined) VALUES(?,?,?,?,?,?,?,?,?)",("!synthetic",0,"old","","","",0,1,"2026-12-22"))
        uid=con.execute("SELECT id FROM auth_user WHERE username='old'").fetchone()[0]
        con.execute("INSERT INTO ledger_membership(organization_id,user_id) VALUES(?,?)",("a"*32,uid))
        con.commit()
    snapshot(db,bak)
    run("migrate")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name,revision FROM ledger_organization").fetchall()==[("Demo",7)]
        assert con.execute("SELECT name FROM ledger_party").fetchall()==[("Party",)]
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ledger_invoicesnapshot'").fetchall()==[("ledger_invoicesnapshot",)]
        assert con.execute("SELECT role FROM ledger_membership").fetchall()==[("viewer",)]
        triggers={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
        assert {"invoice_scope_insert","movement_scope_insert","draft_scope_insert","snapshot_no_update","issued_invoice_no_rewrite","movement_no_update"}<=triggers
        assert con.execute("PRAGMA foreign_key_check").fetchall()==[]
    snapshot(bak,restored)
    with sqlite3.connect(restored) as con:
        assert con.execute("SELECT name FROM ledger_party").fetchall()==[("Party",)]
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ledger_invoicesnapshot'").fetchall()==[]
        # Real restoration must clear sessions before taking traffic.
        con.execute("DELETE FROM django_session");con.commit()
    print("MINI synthetic upgrade and isolated previous-schema restore OK")
