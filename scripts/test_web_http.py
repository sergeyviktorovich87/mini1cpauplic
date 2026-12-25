"""Actual HTTPS requests against isolated WSGI fixture; cert trust limited to fixture."""
import os,ssl,json,subprocess,sys,tempfile,urllib.request,urllib.error,http.cookiejar,uuid
from pathlib import Path
base=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(dir=base/"data") as tmp:
 t=Path(tmp);cert=t/"cert.pem";key=t/"key.pem"
 subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-keyout",str(key),"-out",str(cert),"-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost"],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 env=dict(os.environ,MINI_SECRET_KEY="synthetic-test-secret-key-0123456789-abcdefghijk-lmnop",MINI_HOST="localhost",MINI_DB=str(t/"test.sqlite3"))
 proc=subprocess.Popen([sys.executable,str(base/"scripts/test_web_fixture.py"),str(cert),str(key)],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  assert proc.stdout.readline().strip()=="TEST_READY"
  jar=http.cookiejar.CookieJar()
  opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))),urllib.request.HTTPCookieProcessor(jar))
  origin="https://localhost:18443"
  def call(path,body=None,operation=None,actor=None):
   headers={"Accept":"application/json"}
   if actor:headers["X-Mini-Actor"]=actor
   if body is not None:
    headers.update({"Origin":origin,"Content-Type":"application/json","X-CSRFToken":next(c.value for c in jar if c.name=="csrftoken")})
   if operation:headers["Idempotency-Key"]=operation
   req=urllib.request.Request(origin+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
   try:r=opener.open(req,timeout=5)
   except urllib.error.HTTPError as e:r=e
   with r:
    assert r.headers.get("Cache-Control")=="private, no-store"
    raw=r.read()
    return r.status,json.loads(raw) if r.headers.get_content_type()=="application/json" else raw
  assert call("/")[0]==200
  assert call("/server-ui.js")[0]==200
  assert call("/api/v1/session")[1]=={"authenticated":False}
  assert call("/api/v1/login",{"username":"a","password":"test-demo-password-A1"})[0]==200
  session=call("/api/v1/session")[1];assert len(session["organizations"])==1
  actor=session["actor"];route="/api/v1/orgs/"+session["organizations"][0]["id"]
  def post(path,data,rev,key=None):return call(route+path,dict(data,expected_revision=rev),key or str(uuid.uuid4()),actor)
  status,buyer=post("/buyers",{"party":None,"details":{"name":"Test","inn":"","kpp":"","address":"","phone":"","email":"","contract":""}},0);assert status==201
  status,draft=post("/drafts",{"draft":None,"invoice":{"party":buyer["id"],"number":1,"date":"2026-12-22","due":"2026-12-29","vat":"none","contract":"","lines":[{"name":"Test service","unit":"pc","qty":1000,"price":123456}]}},1);assert status==201
  status,invoice=post("/drafts/issue",{"draft":draft["id"]},2);assert status==201
  payload={"party":buyer["id"],"invoice":invoice["id"],"kind":"pay","date":"2026-12-22","value":30000,"contract":"","reference":"demo-payment"}
  k=str(uuid.uuid4());first=post("/movements",payload,3,k);again=post("/movements",payload,3,k);assert first[0]==201 and again==(200,first[1])
  detail=call(route+"/invoices/"+invoice["id"],actor=actor)[1];assert (detail["paid"],detail["due"],detail["payment_qr_available"])==(30000,93456,False)
  summary=call(route+"/summary?month=2026-12",actor=actor)[1]
  assert (summary["total"],summary["paid"],summary["due"],summary["drafts_count"])==(123456,30000,93456,0)
  assert summary["rows"][0]["id"]==invoice["id"] and summary["revision"]==4
  filtered=call(route+"/invoices?month=2026-12&q=TEST&status=open",actor=actor)[1]
  assert filtered["count"]==1 and filtered["rows"][0]["id"]==invoice["id"]
  assert call(route+"/invoices?month=2026-12&status=paid",actor=actor)[1]["count"]==0
  assert call(route+"/parties/"+buyer["id"]+"/statement?from=2026-01-01&to=2026-12-22",actor=actor)[1]["count"]==1
  status,pdf=call(route+"/invoices/"+invoice["id"]+"/pdf?revision=4",actor=actor);assert status==200 and pdf.startswith(b"%PDF-")
  status,pdf=call(route+"/parties/"+buyer["id"]+"/statement/pdf?from=2026-01-01&to=2026-12-22&revision=4",actor=actor);assert status==200 and pdf.startswith(b"%PDF-")
  assert call("/api/v1/logout",{},actor=actor)[0]==200
  assert call(route+"/invoices")[0]==401
  print("HTTPS_OK: shell/auth/CSRF, buyer/draft/issue, replay/payment, statement/logout")
 finally:
  proc.terminate();proc.communicate(timeout=10)
