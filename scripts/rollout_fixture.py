#!/usr/bin/env python3
"""Synthetic HTTPS business records and exact DB readback for disposable CI."""
import hashlib, json, os, sqlite3, subprocess, sys, uuid
from pathlib import Path
mode, host, wd=sys.argv[1:]
work=Path(wd)
base=Path("/opt/mini1c")
jar=work/"cookies.txt"
def cookie(name):
    for line in jar.read_text().splitlines():
        bits=line.split("\t")
        if len(bits)==7 and bits[5]==name:return bits[6]
    raise AssertionError(f"missing cookie {name}")
def call(path, body=None, actor=None, status=200):
    args=["curl","--silent","--show-error","--max-time","15","--resolve",f"{host}:443:127.0.0.1","--noproxy","*","-b",str(jar),"-c",str(jar),"-H","Accept: application/json","-w","\n%{http_code}"]
    if actor is not None:args+=["-H",f"X-Mini-Actor: {actor}"]
    if body is not None:
        args+=["-H","Content-Type: application/json","-H",f"Origin: https://{host}","-H",f"X-CSRFToken: {cookie('csrftoken')}","-H",f"Idempotency-Key: {uuid.uuid4()}","--data",json.dumps(body)]
    out=subprocess.check_output([*args,f"https://{host}{path}"])
    raw,code=out.rsplit(b"\n",1)
    assert int(code)==status,(path,code,raw[:200])
    return json.loads(raw)
def login(user="a",password="test-demo-password-A1"):
    # Synthetic rollout: use real, separate authenticated sessions across
    # restart/rollback/activation rather than repeatedly exercising the login
    # throttle. Reusing the original session is itself an acceptance check.
    global jar
    assert user in ("a","b","synthetic-c")
    jar=work/f"cookies-{user}.txt"
    if jar.exists():
        s=call("/api/v1/session")
        assert s["authenticated"],"fixture session must survive deployment"
        assert s["actor"]==(work/f"actor-{user}.txt").read_text()
    else:
        jar.touch(mode=0o600)
        assert not call("/api/v1/session")["authenticated"]
        call("/api/v1/login",{"username":user,"password":password})
        s=call("/api/v1/session")
        assert s["authenticated"]
        (work/f"actor-{user}.txt").write_text(s["actor"])
    if (work/"active-workspaces").exists():
        expected="A" if user=="a" else "B"
        return s["actor"],next(o["id"] for o in s["organizations"] if o["name"]==expected)
    assert len(s["organizations"])==1
    return s["actor"],s["organizations"][0]["id"]
def seed():
    actor,org=login()
    root=f"/api/v1/orgs/{org}"
    buyer=call(root+"/buyers",{"party":None,"details":{"name":"Synthetic buyer","inn":"","kpp":"","address":"","phone":"","email":"","contract":""},"expected_revision":0},actor,201)
    draft=call(root+"/drafts",{"draft":None,"invoice":{"party":buyer["id"],"number":1,"date":"2026-12-22","due":"2026-12-29","vat":"none","contract":"","lines":[{"name":"Test service","unit":"pc","qty":1000,"price":123456}]},"expected_revision":1},actor,201)
    invoice=call(root+"/drafts/issue",{"draft":draft["id"],"expected_revision":2},actor,201)
    call(root+"/movements",{"party":buyer["id"],"invoice":invoice["id"],"kind":"pay","date":"2026-12-22","value":30000,"contract":"","reference":"synthetic-rollout","expected_revision":3},actor,201)
    hist=call(root+"/drafts",{"draft":None,"invoice":{"party":buyer["id"],"number":91,"date":"2025-12-22","due":"2026-01-30","vat":"20","contract":"","lines":[{"name":"Historical synthetic","unit":"pc","qty":1000,"price":12000}]},"expected_revision":4},actor,201)
    assert hist["vat_total"]==2000
    d=dict(party=buyer["id"],invoice=None,kind="act",date="2026-12-22",event_date="2026-12-21",number=None,contract="",vat="none",lines=[dict(name="Synthetic act",unit="usl",qty=230,price=395000,kind="service")],seller_position="Director",seller_name="Seller",buyer_position="Director",buyer_name="Buyer")
    doc=call(root+"/realizations",{"draft":None,"document":d,"expected_revision":5},actor,201)
    prepared=call(root+"/realizations/prepare",{"draft":doc["id"],"expected_revision":6},actor,201)
    (work/"fixture.json").write_text(json.dumps({"org":org,"invoice":invoice["id"],"paper_document":prepared["id"]}))
    check_api()
def seed_paper():
    ids=json.loads((work/"fixture.json").read_text())
    actor,org=login()
    root=f"/api/v1/orgs/{org}"
    # The seed creates the draft/prepare at revisions 5 and 6.
    doc=call(root+"/realizations/paper",{"document":ids["paper_document"],"expected_revision":7},actor,201)
    (work/"expect-paper").touch()
    check_api()

def download_pdf(path,actor):
    args=["curl","--silent","--show-error","--max-time","15","--resolve",f"{host}:443:127.0.0.1","--noproxy","*","-b",str(jar),"-H","Accept: application/pdf","-H",f"X-Mini-Actor: {actor}","-w","\n%{http_code}",f"https://{host}{path}"]
    data,code=subprocess.check_output(args).rsplit(b"\n",1)
    assert code==b"200" and data.startswith(b"%PDF-"),(path,code)
    return hashlib.sha256(data).hexdigest()

def seed_copies():
    # Run only on the already-disposable rollout fixture; both exact images
    # understand 0022. Existing demo paper/invoice snapshots remain untouched.
    assert not (work/"copies.json").exists()
    program="""
import json
from django.db import transaction
from django.utils import timezone
from ledger.models import Organization,OrganizationProfile,Party,PartyDetails,RealizationIllustratedCopy
from ledger.realization import save_draft,reserve_paper,reserve_copy
from ledger.stamp_assets import save
from ledger.test_stamp_assets import acct,number,png
with transaction.atomic():
    assert not RealizationIllustratedCopy.objects.exists()
    org=Organization.objects.get(name="A")
    pr=OrganizationProfile.objects.get(organization=org);bic="123456789"
    pr.demo=False
    pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",address="Адрес поставщика",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True))
    pr.save()
    p=Party.objects.create(organization=org,name="Синтетический покупатель для копии")
    PartyDetails.objects.create(party=p,data=dict(name=p.name,inn=number("987654321",[2,4,10,3,5,9,4,6,8]),kpp="",address="Адрес покупателя",phone="",email="",contract=""))
    now=timezone.localdate().isoformat()
    assets={"stamp":save(org,dict(kind="stamp",mime="image/png",image=png("red",size=(100,100))))["asset"],
            "signature":save(org,dict(kind="signature",mime="image/png",image=png("blue",size=(300,45))))["asset"]}
    for kind in ("act","upd2"):
        d=dict(party=str(p.pk),invoice=None,kind=kind,date=now,event_date=now,number=None,contract="Договор 1",vat="none",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000,kind="service" if kind=="act" else "goods")],seller_position="Директор",seller_name="Иванов И.И.",buyer_position="",buyer_name="")
        if kind=="upd2":d["transfer"]=dict(consignor="Поставщик",consignor_address="Адрес поставщика",consignee="Покупатель",consignee_address="Адрес покупателя",transport="",other_transfer="",received_date=None,other_receipt="",seller_responsible_position="Директор",seller_responsible_name="Иванов И.И.",buyer_responsible_position="",buyer_responsible_name="")
        i=save_draft(org,{"draft":None,"document":d})["id"]
        reserve_paper(org,{"document":i})
        reserve_copy(org,{"document":i,"print_assets":assets})
    # Rotate configured images; historical copies must retain the old images.
    save(org,dict(kind="stamp",mime="image/png",image=png("green",size=(100,100))))
    copies=[dict(id=str(c.paper.document_id),paper=c.paper.digest,copy=c.digest) for c in RealizationIllustratedCopy.objects.select_related("paper").order_by("id")]
    assert len(copies)==2
print(json.dumps(copies))
"""
    out=subprocess.check_output(["docker","compose","exec","-T","app","python","manage.py","shell","-c",program],cwd=base,text=True)
    records=json.loads(out.splitlines()[-1])
    assert len(records)==2
    (work/"copies.json").write_text(json.dumps(records))
    check_api()

def check_api():
    ids=json.loads((work/"fixture.json").read_text())
    actor,org=login();assert org==ids["org"]
    route=f"/api/v1/orgs/{org}/invoices/{ids['invoice']}"
    data=call(route,actor=actor)
    assert (data["paid"],data["due"])==(30000,93456)
    if (work/"expect-paper").exists():
        paper=call(f"/api/v1/orgs/{org}/realizations/{ids['paper_document']}",actor=actor)
        assert paper["paper_ready"] is True
    if (work/"copies.json").exists():
        for row in json.loads((work/"copies.json").read_text()):
            path=f"/api/v1/orgs/{org}/realizations/{row['id']}"
            detail=call(path,actor=actor)
            assert detail["paper_ready"] and detail["copy_ready"]
            for kind in ("paper","copy"):
                assert download_pdf(path+"/"+kind+"?revision="+str(detail["revision"]),actor)==row[kind]
    actor,other=login("b","test-demo-password-B2")
    assert other!=org
    call(route,actor=actor,status=404)
    if (work/"copies.json").exists():
        for row in json.loads((work/"copies.json").read_text()):
            call(f"/api/v1/orgs/{org}/realizations/{row['id']}",actor=actor,status=404)
    if (work/"active-workspaces").exists():
        real=(work/"real-id").read_text()
        call(f"/api/v1/orgs/{real}/profile",actor=actor,status=404)
        actor,_=login("synthetic-c","test-demo-password-C3")
        call(route,actor=actor,status=404)
        call(f"/api/v1/orgs/{real}/profile",actor=actor,status=404)
        actor,_=login()
        call(f"/api/v1/orgs/{real}/profile",actor=actor)
def snapshot(path):
    uri=f"file:{path}?mode=ro"
    with sqlite3.connect(uri,uri=True) as db:
        assert db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall()==[]
        queries={
          "org":"SELECT id,name,revision FROM ledger_organization ORDER BY id",
          "owners":"SELECT organization_id,user_id,role FROM ledger_membership ORDER BY organization_id,user_id",
          "buyers":"SELECT id,organization_id,name,archived FROM ledger_party ORDER BY id",
          "invoice":"SELECT id,organization_id,party_id,number,total,vat_total,status FROM ledger_invoice ORDER BY id",
          "lines":"SELECT invoice_id,position,name,qty,price,total FROM ledger_invoiceline ORDER BY invoice_id,position",
          "movements":"SELECT id,party_id,invoice_id,kind,value,reference FROM ledger_movement ORDER BY id",
          "drafts":"SELECT id,organization_id,data,issued_invoice_id FROM ledger_invoicedraft ORDER BY id",
          "realizations":"SELECT id,organization_id,status,number,data FROM ledger_realizationdocument ORDER BY id",
        }
        if (work/"expect-paper").exists():
            queries["paper"]="SELECT * FROM ledger_realizationpaper ORDER BY document_id"
        if (work/"copies.json").exists():
            queries["illustrated"]="SELECT * FROM ledger_realizationillustratedcopy ORDER BY id"
            # Capture immutable image bytes without serializing large BLOBs.
            queries["print_assets"]="SELECT id,organization_id,kind,digest,hex(png),active,created_at FROM ledger_printasset ORDER BY id"
        financial={key:db.execute(sql).fetchall() for key,sql in queries.items()}
        if "paper" in financial:assert len(financial["paper"])==(3 if (work/"copies.json").exists() else 1)
        if (work/"active-workspaces").exists():
            for table in ("ledger_workspace","ledger_workspacemembership","ledger_platformadministrator","ledger_workspaceinvite","ledger_workspaceorganizationoperation"):
                financial[table]=db.execute("SELECT * FROM "+table+" ORDER BY 1").fetchall()
            financial["organization_scope"]=db.execute("SELECT id,workspace_id FROM ledger_organization ORDER BY id").fetchall()
        assert len(financial["org"])==(3 if (work/"active-workspaces").exists() else 2) and len(financial["invoice"])==1 and len(financial["movements"])==1
        assert financial["invoice"][0][4]==123456 and financial["movements"][0][4]==30000
        # JSON normalize the tuples so reference exact comparison remains stable.
        migrations=db.execute("SELECT app,name FROM django_migrations ORDER BY app,name").fetchall()
        return json.loads(json.dumps({"financial":financial,"migrations":migrations}))
def check(path, expect_all_new=False):
    saved=json.loads((work/"before.json").read_text())
    now=snapshot(path)
    assert now["financial"]==saved["financial"],"financial record changed"
    previous={tuple(x) for x in saved["migrations"]}
    current={tuple(x) for x in now["migrations"]}
    assert previous<=current,"migration lost after upgrade/rollback"
    if (work/"copies.json").exists():
        target=(work/"new"/"mini1c"/"deploy"/"update-pilot.sh").read_text().split("\ntarget=",1)[1].splitlines()[0]
        if target=="0.1.1-alpha34":
            assert current-previous <= {("ledger","0023_upd_footer_template")}, "unexpected changed migration graph"
        elif target=="0.1.1-alpha35":
            assert current-previous <= {("ledger","0024_invoice_line_classification"),("ledger","0025_realization_signer_defaults")}, "unexpected changed migration graph"
        else:
            assert previous==current,"same-schema update changed migration graph"
    if expect_all_new:
        source=work/"new"/"mini1c"/"ledger"/"migrations"
        expected={p.stem for p in source.glob("*.py") if p.stem!="__init__"}
        assert {n for a,n in current if a=="ledger"}==expected,"new migration set mismatch"
    return now
if mode=="seed":
    seed()
elif mode=="seed-paper":
    seed_paper()
elif mode=="seed-copies":
    seed_copies()
elif mode=="create-real":
    actor,_=login()
    session=call("/api/v1/session")
    ws=next(w for w in session["workspaces"] if w["name"]=="Synthetic real")
    org=call(f"/api/v1/workspaces/{ws['id']}/organizations",{"name":"Real organization"},actor,201)
    (work/"real-id").write_text(org["id"])
elif mode=="snapshot":
    check_api()
    (work/"before.json").write_text(json.dumps(snapshot(base/"state"/"mini.sqlite3")))
elif mode=="check":
    check_api()
    target_running=(base/".env").read_text().split("MINI_IMAGE=mini1c:",1)[1].splitlines()[0]
    new_version_line=(work/"new"/"mini1c"/"deploy"/"update-pilot.sh").read_text().split("\ntarget=",1)[1].splitlines()[0]
    check(base/"state"/"mini.sqlite3",target_running==new_version_line)
elif mode in ("protected-db","protected"):
    if mode=="protected":check_api()
    saved=json.loads((work/"before.json").read_text())
    path=base/"state"/"mini.sqlite3"
    now=snapshot(path)
    # The single new realization mutation legitimately increments org A revision.
    for current,prior in zip(now["financial"]["org"],saved["financial"]["org"]):
        assert current[:2]==prior[:2] and current[2]==prior[2]+(1 if current[1]=="A" else 0)
        current[2]=prior[2]
    assert now["financial"]==saved["financial"]
    with sqlite3.connect(f"file:{path}?mode=ro",uri=True) as db:
        rows=db.execute("SELECT document_id,template,digest FROM ledger_realizationpaper").fetchall()
        assert len(rows)==1 and rows[0][1]=="realization-paper-v1" and len(rows[0][2])==64
    if mode=="protected":
        ids=json.loads((work/"fixture.json").read_text());actor,org=login()
        doc=call(f"/api/v1/orgs/{org}/realizations/{ids['paper_document']}",actor=actor)
        assert doc["paper_ready"] is True
elif mode=="backups":
    paths=list((base/"backups").glob("db-*/before.sqlite3"))
    assert len(paths)>=2,"both attempted updates must retain backups"
    for p in paths: check(p)
else:
    raise SystemExit("unknown rollout fixture step")
print("MINI_ROLLOUT_FIXTURE_"+mode.upper()+"_OK")
