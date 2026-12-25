"""End-to-end command on an isolated database, no actual user input."""
import os,subprocess,sys,tempfile,json,sqlite3
from pathlib import Path
root=Path(__file__).resolve().parent.parent
secret="synthetic-test-secret-key-0123456789-abcdefghijk-lmnop"
source_path=root/"fixtures/browser-demo.json"
source=json.loads(source_path.read_text())["orgs"][0]["id"]
with tempfile.TemporaryDirectory() as d:
    d=Path(d);db=d/"test.sqlite";bak=d/"before.sqlite"
    env=os.environ.copy()|{"MINI_SECRET_KEY":secret,"MINI_HOST":"testserver","MINI_DB":str(db)}
    env.pop("MINI_TEST_DB",None)
    def run(*cmd):
        return subprocess.check_output([sys.executable,str(root/"manage.py"),*cmd],cwd=root,env=env,text=True).strip()
    run("migrate","--noinput")
    run("shell","-c","from django.contrib.auth import get_user_model; get_user_model().objects.create_user(username='synthetic',password='test-demo-only-A123')")
    target=run("mini_create_organization","--name","Empty synthetic","--owner","synthetic")
    base=["mini_import","--file",str(source_path),"--source",source,"--target",target,"--owner","synthetic"]
    p=json.loads(run(*base))
    assert p["invoice_due"]==290278
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM ledger_invoice").fetchone()==(0,)
    cmd=base+["--confirm-digest",p["digest"],"--expected-revision",str(p["target_revision"]),"--backup",str(bak)]
    r=json.loads(run(*cmd))
    assert r["invoice_due"]==290278
    assert bak.exists() and bak.stat().st_mode&0o777==0o600
    with sqlite3.connect(bak) as con:
        assert con.execute("SELECT COUNT(*) FROM ledger_invoice").fetchone()==(0,)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM ledger_invoice").fetchone()==(13,)
        assert con.execute("PRAGMA foreign_key_check").fetchall()==[]
    assert json.loads(run(*cmd))==r
    print("MINI command preview, snapshot, atomic import and replay OK")
