"""Strict, selected-organization browser backup import. Preview does not write."""
from uuid import UUID
from collections import defaultdict
import hashlib,json,re
from django.db import transaction
from django.utils import timezone
from django.core import signing
from .models import (Organization,OrganizationProfile,Party,PartyDetails,CatalogItem,Invoice,
    InvoiceLine,InvoiceSnapshot,InvoiceMemo,InvoiceDraft,Movement,Operation,LegacyImport,LegacyIdentity)
from .finance import Reject,integer,string,day,total_for,memo_text,MAX,MAX_AGGREGATE,VAT,SIGN
from .records import seller,buyer,BUYER_KEYS
from .permissions import access

MAX_BYTES=5*1024*1024
def obj(x,required,optional=()):
    if type(x)!=dict or not set(required)<=set(x)<=set(required)|set(optional):raise Reject("invalid_backup_shape")
    return x
def old_id(v):
    if type(v)!=str or not re.fullmatch(r"[a-f0-9]{32}",v):raise Reject("invalid_legacy_id")
    return v
def boolean(v):
    if type(v)!=bool:raise Reject("invalid_boolean")
    return v
def read_backup(raw):
    if type(raw)!=bytes or not 1<=len(raw)<=MAX_BYTES:raise Reject("backup_size_limit")
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise Reject("duplicate_json_key")
            d[k]=v
        return d
    def invalid(_):raise Reject("invalid_json_number")
    try:
        v=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=invalid)
    except (ValueError,TypeError,UnicodeError,RecursionError):raise Reject("invalid_json")
    obj(v,["version","rev","current","orgs"])
    if type(v["version"])!=int or v["version"]!=1:raise Reject("unsupported_backup_version")
    integer(v["rev"],0,MAX_AGGREGATE);old_id(v["current"])
    return v
def rows(v):
    if type(v)!=list or len(v)>5000:raise Reject("backup_row_limit")
    seen=set()
    for x in v:
        if type(x)!=dict:raise Reject("invalid_backup_shape")
        i=old_id(x.get("id"))
        if i in seen:raise Reject("duplicate_legacy_id")
        seen.add(i)
    return v
def unchanged(original,clean):
    if any(type(original[k])==str and original[k]!=v for k,v in clean.items() if k in original):raise Reject("legacy_whitespace_requires_review")
    return clean
def exact_text(x,max_,empty=False):
    v=string(x,max_,empty)
    if x!=v:raise Reject("legacy_whitespace_requires_review")
    return v
def person(x,demo):
    obj(x,BUYER_KEYS|{"id","color"},["archived"])
    d=unchanged(x,buyer({k:x[k] for k in BUYER_KEYS},demo))
    return d,integer(x["color"],0,5),boolean(x.get("archived",False))
def item(x):
    obj(x,["id","name","unit","price","code","type"],["archived"])
    if x["type"] not in ("Товар","Услуга"):raise Reject("invalid_item")
    return {"name":exact_text(x["name"],190),"unit":exact_text(x["unit"],12),"price":integer(x["price"],0,MAX),"code":exact_text(x["code"],30,True),"kind":"goods" if x["type"]=="Товар" else "service","archived":boolean(x.get("archived",False))}
def parse_plan(raw,source):
    v=read_backup(raw);source=old_id(source)
    orgs=rows(v["orgs"])
    if v["current"] not in {x["id"] for x in orgs}:raise Reject("invalid_current_organization")
    o=next((x for x in orgs if x["id"]==source),None)
    if not o:raise Reject("source_not_found",404)
    obj(o,["id","demo","profile","people","goods","docs","moves"])
    demo=boolean(o["demo"]);prof=unchanged(o["profile"],seller(o["profile"],demo))
    people={};seen=set()
    for x in rows(o["people"]):
        d,color,archived=person(x,demo)
        key=(d["inn"],d["kpp"])
        if d["inn"] and key in seen:raise Reject("duplicate_buyer")
        seen.add(key);people[x["id"]]={"details":d,"color":color,"archived":archived}
    goods={};codes=set()
    for x in rows(o["goods"]):
        d=item(x)
        if d["code"] and d["code"] in codes:raise Reject("duplicate_code")
        codes.add(d["code"]);goods[x["id"]]=d
    docs={};numbers=set();issued_total=0;all_total=0;count=defaultdict(int)
    for x in rows(o["docs"]):
        obj(x,["id","no","date","due","party","contract","note","seller","buyer","demo","status","vat","lines"])
        pid=old_id(x["party"])
        if pid not in people or boolean(x["demo"])!=demo:raise Reject("invalid_invoice_scope")
        d=day(x["date"]);due=day(x["due"]);number=integer(x["no"],1,99999999)
        if due<d:raise Reject("invalid_due")
        key=(d.year,number)
        if key in numbers:raise Reject("duplicate_invoice_number")
        numbers.add(key)
        status=x["status"];vat=x["vat"]
        if type(status)!=str or status not in ("draft","issued","void") or type(vat)!=str or vat not in VAT:raise Reject("invalid_invoice_state")
        if type(x["lines"])!=list or not 1<=len(x["lines"])<=100:raise Reject("invalid_lines")
        lines=[];extra=[]
        for l in x["lines"]:
            obj(l,["name","unit","qty","price"],["id","code","type","archived"])
            lines.append(unchanged(l,total_for({k:l[k] for k in ("name","unit","qty","price")})))
            meta={}
            if "id" in l:meta["id"]=old_id(l["id"])
            if "code" in l:meta["code"]=exact_text(l["code"],30,True)
            if "type" in l:
                if l["type"] not in ("Товар","Услуга"):raise Reject("invalid_item")
                meta["type"]=l["type"]
            if "archived" in l:meta["archived"]=boolean(l["archived"])
            extra.append(meta)
        p_snapshot,c_snapshot,a_snapshot=person(x["buyer"],demo)
        if x["buyer"]["id"]!=pid:raise Reject("invalid_buyer_snapshot")
        s_snapshot=unchanged(x["seller"],seller(x["seller"],demo))
        total=integer(sum(l["total"] for l in lines),1,MAX)
        rate=0 if vat=="none" else int(vat);vt=(2*total*rate+(100+rate))//(2*(100+rate))
        all_total+=total
        if all_total>MAX_AGGREGATE:raise Reject("aggregate_limit")
        if status=="issued":issued_total+=total
        count[status]+=1
        docs[x["id"]]={"party":pid,"number":number,"date":d,"due":due,"contract":exact_text(x["contract"],180,True),"note":memo_text(x["note"]),
            "seller":s_snapshot,"buyer":p_snapshot,"buyer_color":c_snapshot,"buyer_archived":a_snapshot,"status":status,"vat":vat,"lines":lines,"line_extra":extra,"total":total,"vat_total":vt}
    moves={};dupes=set();linked=defaultdict(int);balance=defaultdict(int);all_moves=0;paid=0
    for x in rows(o["moves"]):
        obj(x,["id","party","invoice","kind","date","value","ref","contract"])
        pid=old_id(x["party"]);kind=x["kind"];d=day(x["date"])
        if pid not in people or type(kind)!=str or kind not in SIGN:raise Reject("invalid_movement_scope")
        if d>timezone.localdate():raise Reject("future_movement")
        value=integer(x["value"],1,MAX);ref=exact_text(x["ref"],180);contract=exact_text(x["contract"],180,True)
        iid=x["invoice"]
        if iid!="":
            iid=old_id(iid);i=docs.get(iid)
            if not i or i["status"]!="issued" or i["party"]!=pid or i["contract"]!=contract or kind not in ("sale","pay"):raise Reject("invalid_movement_link")
            linked[iid,kind]+=value
            if linked[iid,kind]>i["total"]:raise Reject("invoice_limit")
            if kind=="pay":paid+=value
        dedup=(pid,iid,kind,d,value,ref)
        if dedup in dupes:raise Reject("duplicate_movement")
        dupes.add(dedup);all_moves+=value
        if all_moves>MAX_AGGREGATE:raise Reject("aggregate_limit")
        balance[pid]+=SIGN[kind]*value
        moves[x["id"]]={"party":pid,"invoice":iid or None,"kind":kind,"date":d,"value":value,"reference":ref,"contract":contract}
    report={"source_name":prof["name"],"demo":demo,"people":len(people),"catalog":len(goods),"issued":count["issued"],"void":count["void"],"draft":count["draft"],"movements":len(moves),"issued_total":issued_total,"linked_paid":paid,"invoice_due":issued_total-paid,"ledger_balance":sum(balance.values())}
    return {"source":source,"source_revision":v["rev"],"digest":hashlib.sha256(raw).hexdigest(),"demo":demo,"profile":prof,"people":people,"goods":goods,"docs":docs,"moves":moves,"report":report}

def ensure_empty(org):
    if (OrganizationProfile.objects.filter(organization=org).exists() or Party.objects.filter(organization=org).exists() or
        CatalogItem.objects.filter(organization=org).exists() or Invoice.objects.filter(organization=org).exists() or
        InvoiceDraft.objects.filter(organization=org).exists() or Operation.objects.filter(organization=org).exists() or
        LegacyImport.objects.filter(organization=org).exists()):raise Reject("target_not_empty",409)

def confirmation_payload(plan,actor,target,revision):
    return {"version":1,"sha256":plan["digest"],"source":plan["source"],"target":str(target),"revision":revision,"actor":str(actor.id)}
def check_confirmation(raw,source,actor,target,expected_revision,token):
    try:
        actual=signing.loads(token,salt="mini.import.v1",max_age=900)
    except (signing.BadSignature,TypeError,ValueError):raise Reject("digest_mismatch",409)
    plan={"digest":hashlib.sha256(raw).hexdigest(),"source":source}
    if actual!=confirmation_payload(plan,actor,target,expected_revision):raise Reject("digest_mismatch",409)

def check_source(plan):
    if not plan["demo"] and LegacyImport.objects.filter(source_org=UUID(plan["source"]),demo=False).exists():raise Reject("source_import_not_allowed",409)

def preview(raw,source,actor,target):
    plan=parse_plan(raw,source)
    with transaction.atomic():
        org=Organization.objects.filter(id=target).first()
        if not org or not actor.is_active or not access(actor,org,["owner"]):raise Reject("not_found",404)
        ensure_empty(org)
        check_source(plan)
        return dict(plan["report"],target=str(org.id),target_name=org.name,target_revision=org.revision,source=source,raw_sha256=plan["digest"],digest=signing.dumps(confirmation_payload(plan,actor,org.id,org.revision),salt="mini.import.v1"))

def apply(raw,source,actor,target,expected_revision,digest):
    """Internal service for supervised CLI. Caller creates checked backup first."""
    plan=parse_plan(raw,source)
    with transaction.atomic():
        org=Organization.objects.filter(id=target).first()
        if not org or not actor.is_active or not access(actor,org,["owner"]):raise Reject("not_found",404)
        previous=LegacyImport.objects.filter(organization=org).first()
        if previous:
            if previous.actor_id==actor.id and previous.digest==digest and previous.source_org.hex==source and previous.report.get("raw_sha256")==plan["digest"] and previous.report.get("confirmed_revision")==expected_revision:return previous.report
            raise Reject("target_not_empty",409)
        check_confirmation(raw,source,actor,org.id,expected_revision,digest)
        if org.revision!=expected_revision:raise Reject("revision_conflict",409)
        ensure_empty(org)
        check_source(plan)
        # Exact selected source only; all legacy IDs remapped to fresh server UUIDs.
        batch=LegacyImport.objects.create(organization=org,actor=actor,source_org=UUID(source),source_revision=plan["source_revision"],demo=plan["demo"],digest=digest,report={})
        OrganizationProfile.objects.create(organization=org,data=plan["profile"],demo=plan["demo"])
        org.name=plan["profile"]["name"]
        pm={};im={}
        def identity(kind,old,new,extra=None):
            LegacyIdentity.objects.create(batch=batch,kind=kind,source_id=UUID(old),target_id=new,extra=extra or {})
        for old,x in plan["people"].items():
            p=Party.objects.create(organization=org,name=x["details"]["name"],archived=x["archived"])
            PartyDetails.objects.create(party=p,data=x["details"]);pm[old]=p
            identity("party",old,p.id,{"color":x["color"]})
        for old,x in plan["goods"].items():
            g=CatalogItem.objects.create(organization=org,**x);identity("catalog",old,g.id)
        for old,x in plan["docs"].items():
            p=pm[x["party"]]
            meta={"buyer_color":x["buyer_color"],"buyer_archived":x["buyer_archived"],"line_extra":x["line_extra"]}
            if x["status"]=="draft":
                data={"party":str(p.id),"number":x["number"],"date":x["date"].isoformat(),"due":x["due"].isoformat(),"vat":x["vat"],"contract":x["contract"],"note":x["note"],"lines":[{k:l[k] for k in ("name","unit","qty","price")} for l in x["lines"]]}
                dr=InvoiceDraft.objects.create(organization=org,party=p,data=data);identity("draft",old,dr.id,meta)
                continue
            i=Invoice.objects.create(organization=org,party=p,buyer_name=x["buyer"]["name"],number=x["number"],year=x["date"].year,date=x["date"],due=x["due"],contract=x["contract"],vat=x["vat"],total=x["total"],vat_total=x["vat_total"],status=x["status"])
            InvoiceLine.objects.bulk_create([InvoiceLine(invoice=i,position=j,**l) for j,l in enumerate(x["lines"],1)])
            InvoiceSnapshot.objects.create(invoice=i,seller=x["seller"],buyer=x["buyer"],demo=plan["demo"])
            if x["note"]:InvoiceMemo.objects.create(invoice=i,note=x["note"])
            im[old]=i;identity("invoice",old,i.id,meta)
        for old,x in plan["moves"].items():
            m=Movement.objects.create(party=pm[x["party"]],invoice=im.get(x["invoice"]),kind=x["kind"],date=x["date"],value=x["value"],contract=x["contract"],reference=x["reference"]);identity("movement",old,m.id)
        org.revision+=1;org.save(update_fields=["name","revision"])
        result=dict(plan["report"],source=source,raw_sha256=plan["digest"],confirmed_revision=expected_revision,target=str(org.id),revision=org.revision)
        batch.report=result;batch.save(update_fields=["report"])
        return result
