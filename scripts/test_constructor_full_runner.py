"""Run actual browser on isolated disposable synthetic HTTPS fixture; verify DB."""
import argparse, json, os, sqlite3, ssl, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("--browser",choices=["chromium","webkit"],default="chromium")
p.add_argument("--proof",type=Path,required=True)
p.add_argument("--fixture-only",action="store_true")
a=p.parse_args()
root=Path(__file__).resolve().parents[1]
proof=a.proof.resolve();proof.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix="mini1c-constructor-") as tmp:
    work=Path(tmp);cert=work/"cert.pem";key=work/"key.pem";db=work/"db.sqlite3";log=work/"fixture.log"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    env=os.environ.copy();env.update(MINI_SECRET_KEY="synthetic-key-for-layout-test-0123456789-abcdefghijk-lmnop",MINI_HOST="localhost",MINI_DB=str(db),MINI_PRODUCTION="0",MINI_WORKSPACES_ENABLED="0",MINI_BROWSER=a.browser,MINI_LAYOUT_SCREEN_DIR=str(proof))
    with log.open("wb") as out:
        proc=subprocess.Popen([sys.executable,str(root/"scripts/test_constructor_full_fixture.py"),str(cert),str(key)],env=env,stdout=out,stderr=subprocess.STDOUT)
        try:
            for i in range(120):
                if "CONSTRUCTOR_FULL_UI_READY" in log.read_text():break
                if proc.poll() is not None:raise RuntimeError("fixture exited: "+log.read_text())
                time.sleep(.25)
            else:raise RuntimeError("fixture did not start")
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))))
            with opener.open("https://localhost:18443/api/v1/session",timeout=10) as r:
                assert r.status==200 and json.load(r)=={"authenticated":False}
            print("CONSTRUCTOR_FULL_FIXTURE_HTTPS_OK",flush=True)
            if not a.fixture_only:subprocess.run(["node",str(root/"scripts/test_constructor_full_browser.cjs")],env=env,check=True)
            with sqlite3.connect(db) as c:
                assert c.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
                assert c.execute("PRAGMA foreign_key_check").fetchall()==[]
                assert c.execute("SELECT COUNT(*) FROM ledger_printasset").fetchone()==(2,)
                assert c.execute("SELECT number,name,preferred,archived FROM ledger_partycontract").fetchall()==[("12","Синтетическое обслуживание",1,0)]
                if not a.fixture_only:
                    assert c.execute("SELECT number,total,status,contract FROM ledger_invoice").fetchall()==[(95,395000,"issued","№ 12 от 01.12.2026 · Синтетическое обслуживание")]
                    assert c.execute("SELECT form,active FROM ledger_printlayoutversion ORDER BY form").fetchall()==[("act-copy",1),("invoice",1),("upd2-copy",1)]
                    assert c.execute("SELECT COUNT(*) FROM ledger_invoicelayoutsnapshot").fetchone()==(1,)
                    assert c.execute("SELECT template FROM ledger_invoiceprintmeta").fetchall()==[("invoice-v4-custom",)]
                    assert c.execute("SELECT COUNT(*) FROM ledger_movement").fetchone()==(0,)
                    assert c.execute("SELECT COUNT(*) FROM ledger_operation").fetchone()==(4,)
                else:
                    assert c.execute("SELECT COUNT(*) FROM ledger_invoice").fetchone()==(0,)
                    assert c.execute("SELECT COUNT(*) FROM ledger_printlayoutversion").fetchone()==(0,)
            print("CONSTRUCTOR_FULL_FIXTURE_DB_OK" if a.fixture_only else "CONSTRUCTOR_FULL_BROWSER_DB_OK",flush=True)
        finally:
            proc.terminate();proc.wait(timeout=10)
