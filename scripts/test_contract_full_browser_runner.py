"""Run actual Chromium/WebKit on a fresh synthetic SQLite HTTPS fixture."""
import argparse, http.cookiejar, json, os, ssl, sqlite3, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("--browser",choices=["chromium","webkit"],default="chromium")
p.add_argument("--proof",type=Path,required=True)
p.add_argument("--fixture-only",action="store_true")
a=p.parse_args()
root=Path(__file__).resolve().parents[1]
proof=a.proof.resolve();proof.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix="mini1c-contract-full-") as tmp:
    work=Path(tmp);cert=work/"cert.pem";key=work/"key.pem";db=work/"db.sqlite3";log=work/"fixture.log"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    env=os.environ.copy()
    env.update(MINI_SECRET_KEY="synthetic-key-for-http-proof-0123456789-abcdefghijk-lmnop",MINI_HOST="localhost",MINI_DB=str(db),MINI_PRODUCTION="0",MINI_WORKSPACES_ENABLED="0",MINI_BROWSER=a.browser,MINI_CONTRACT_SCREEN_DIR=str(proof))
    with log.open("wb") as out:
        proc=subprocess.Popen([sys.executable,str(root/"scripts/test_contract_full_fixture.py"),str(cert),str(key)],env=env,stdout=out,stderr=subprocess.STDOUT)
        try:
            for i in range(120):
                if "CONTRACT_FULL_UI_READY" in log.read_text():break
                if proc.poll() is not None:raise RuntimeError("fixture exited: "+log.read_text())
                time.sleep(.25)
            else:raise RuntimeError("fixture did not start: "+log.read_text())
            jar=http.cookiejar.CookieJar()
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))),urllib.request.HTTPCookieProcessor(jar))
            origin="https://localhost:18443"
            def call(path,payload=None,actor=None):
                headers={"Accept":"application/json"}
                if actor:headers["X-Mini-Actor"]=actor
                if payload is not None:
                    headers.update(Origin=origin,**{"Content-Type":"application/json","X-CSRFToken":next(c.value for c in jar if c.name=="csrftoken")})
                    payload=json.dumps(payload).encode()
                with opener.open(urllib.request.Request(origin+path,data=payload,headers=headers),timeout=10) as r:
                    assert r.headers.get("Cache-Control")=="private, no-store"
                    return json.load(r)
            assert call("/api/v1/session")=={"authenticated":False}
            assert call("/api/v1/login",{"username":"a","password":"test-demo-password-A1"})=={"authenticated":True}
            s=call("/api/v1/session");actor=s["actor"];assert len(s["organizations"])==1
            base="/api/v1/orgs/"+s["organizations"][0]["id"]
            buyers=call(base+"/buyers?page=1",actor=actor)["rows"]
            assert {x["name"] for x in buyers}=={"ДЕМО УК","Другой контрагент"}
            for buyer in buyers:
                rows=call(base+"/parties/"+buyer["id"]+"/contracts?active=1&page=1",actor=actor)["rows"]
                assert [x["number"] for x in rows]==(["88"] if buyer["name"]=="Другой контрагент" else [])
            print("CONTRACT_FULL_FIXTURE_HTTPS_OK",flush=True)
            if not a.fixture_only:
                subprocess.run(["node",str(root/"scripts/test_contract_full_browser.cjs")],env=env,check=True)
            with sqlite3.connect(db) as c:
                contracts=c.execute("SELECT p.name,c.number,c.name,c.archived,c.preferred FROM ledger_partycontract c JOIN ledger_party p ON p.id=c.party_id ORDER BY c.number").fetchall()
                expected=[("Другой контрагент","88","Другой договор",0,1),("Чужой контрагент","99","Чужой договор",0,1)]
                if not a.fixture_only:
                    expected=[("ДЕМО УК","12","Обслуживание",0,1),("ДЕМО УК","27","Монтаж",1,0)]+expected
                    inv=c.execute("SELECT number,contract,total,status FROM ledger_invoice").fetchall()
                    assert inv==[(95,"№ 27 от 15.12.2026 · Монтаж",4067830,"issued")],inv
                    draft=c.execute("SELECT data,issued_invoice_id FROM ledger_invoicedraft").fetchall()
                    assert len(draft)==1 and draft[0][1] is not None
                    d=json.loads(draft[0][0]);assert d["contract"]==inv[0][1] and "contract_id" not in d and d["number"]==95
                    assert c.execute("SELECT COUNT(*) FROM ledger_movement").fetchone()==(0,)
                    assert c.execute("SELECT COUNT(*) FROM ledger_operation").fetchone()==(7,)
                assert contracts==expected,contracts
                assert c.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
                assert c.execute("PRAGMA foreign_key_check").fetchall()==[]
            print("CONTRACT_FULL_FIXTURE_DB_OK" if a.fixture_only else "CONTRACT_FULL_BROWSER_DB_OK",flush=True)
        finally:
            proc.terminate();proc.wait(timeout=10)
            (proof/f"fixture-{a.browser}.log").write_text(log.read_text())
