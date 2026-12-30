"""Partial server-native finance API. No real payment QR, import, or editing."""
from datetime import date
from uuid import UUID
import hashlib,json
from django.db import transaction, OperationalError
from django.db.models import Sum, Q, Max
from django.views.decorators.http import require_http_methods, require_GET
from django.utils import timezone
from .models import Organization, Party, Operation, Invoice, InvoiceLine, Movement, InvoiceSnapshot, InvoiceMemo, InvoiceDraft, InvoicePrintMeta
from .views import body, reply
from .permissions import access,member_org

MAX=999999999999
MAX_AGGREGATE=2**53-2
VAT={"none","0","5","7","10","22"}
# An invoice for payment may describe a pre-2026 realization even when
# issued later. Accept explicit historical VAT only for invoicing; do not
# change profile defaults, imports, or event-date controls for primary docs.
INVOICE_VAT=VAT|{"20"}
SIGN={"sale":1,"pay":-1,"debit":1,"credit":-1,"refund":1,"back":-1}
class Reject(Exception):
    def __init__(self,error,status=400):
        self.error=error;self.status=status

def integer(x,min_,max_):
    if type(x)!=int or not min_<=x<=max_:raise Reject("invalid_integer")
    return x
def string(x,max_,empty=False):
    if type(x)!=str or len(x)>max_ or (not x.strip() and not empty) or any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in x):raise Reject("invalid_text")
    return x.strip()
def memo_text(v):
    if type(v)!=str or len(v)>500 or any((ord(c)<32 and c not in "\r\n\t") or 0xd800<=ord(c)<=0xdfff for c in v):raise Reject("invalid_note")
    return v
def day(x):
    if type(x)!=str or len(x)!=10:raise Reject("invalid_date")
    try:r=date.fromisoformat(x)
    except ValueError:raise Reject("invalid_date")
    if r.isoformat()!=x:raise Reject("invalid_date")
    return r
def uuid(x):
    if type(x)!=str:raise Reject("invalid_id")
    try:return UUID(x)
    except ValueError:raise Reject("invalid_id")
def member(request,org_id):
    return member_org(request.user,org_id)
def total_for(line):
    if type(line)!=dict or set(line)!={"name","unit","qty","price"}:raise Reject("invalid_line")
    n=string(line["name"],240);u=string(line["unit"],40)
    qty=integer(line["qty"],1,999999999); price=integer(line["price"],0,MAX)
    total=(qty*price+500)//1000
    integer(total,0,MAX)
    return dict(name=n,unit=u,qty=qty,price=price,total=total)
def amount_paid(i,kind):
    return sum(i.movement_set.filter(kind=kind).values_list("value",flat=True))
def validate_invoice(org,data,exclude_draft=None):
    p=Party.objects.filter(organization=org,id=uuid(data["party"]),archived=False).first()
    if not p:raise Reject("not_found",404)
    d=day(data["date"]);due=day(data["due"])
    if data["number"] is None or type(data["number"]) is int:
        max_issued=Invoice.objects.filter(organization=org,year=d.year).aggregate(n=Max("number",default=0))["n"]
        draft_q=InvoiceDraft.objects.filter(organization=org,issued_invoice__isnull=True,data__date__startswith=f"{d.year:04d}-")
        if exclude_draft:draft_q=draft_q.exclude(id=exclude_draft)
        reserved=list(draft_q.values_list("data__number",flat=True))
        from .numbering import next_number
        number=next_number(org,"invoice",d.year,max([max_issued,*reserved]),data["number"])
    else:raise Reject("invalid_integer")
    if due<d:raise Reject("invalid_due")
    if Invoice.objects.filter(organization=org,year=d.year,number=number).exists():raise Reject("duplicate_number",409)
    reserved=InvoiceDraft.objects.filter(organization=org,issued_invoice__isnull=True,data__number=number,data__date__startswith=f"{d.year:04d}-")
    if exclude_draft:reserved=reserved.exclude(id=exclude_draft)
    if reserved.exists():raise Reject("duplicate_number",409)
    if "note" in data:memo_text(data["note"])
    vat=data["vat"]
    if type(vat)!=str or vat not in INVOICE_VAT:raise Reject("invalid_vat")
    from .contracts import resolve_invoice_contract
    contract=resolve_invoice_contract(org,p,data)
    if type(data["lines"])!=list or not 1<=len(data["lines"])<=100:raise Reject("invalid_lines")
    lines=[]
    for l in data["lines"]:
        if type(l)!=dict or not {"name","unit","qty","price"}<=set(l)<={"name","unit","qty","price","kind","catalog_id","code"}:raise Reject("invalid_line")
        line=total_for({k:l[k] for k in ("name","unit","qty","price")})
        kind=l.get("kind")
        if kind is not None and kind not in ("goods","service"):raise Reject("invalid_line_kind")
        code=string(l.get("code",""),30,True)
        if code and kind is None:raise Reject("invalid_line_kind")
        if "catalog_id" in l:
            from .models import CatalogItem
            item=CatalogItem.objects.filter(id=uuid(l["catalog_id"]),organization=org,archived=False).first()
            if not item or (item.name,item.unit,item.kind,item.code)!=(line["name"],line["unit"],kind,code):raise Reject("catalog_classification_conflict",409)
        if kind is not None:line.update(kind=kind,code=code)
        lines.append(line)
    total=integer(sum(l["total"] for l in lines),1,MAX)
    r=0 if vat=="none" else int(vat)
    # Exact half-up of gross-included VAT, no float.
    vat_total=(2*total*r+(100+r))//(2*(100+r))
    return p,number,d,due,vat,contract,lines,total,vat_total
def invoice_render_values(org,data,exclude_draft=None):
    from .records import read_snapshot
    p,number,d,due,vat,contract,lines,total,vat_total=validate_invoice(org,data,exclude_draft)
    seller,buyer,demo=read_snapshot(org,p)
    from .stamp_assets import resolve,pdf_assets
    print_assets=resolve(org,data.get("print_assets",{}))
    doc=dict(number=number,template="invoice-v3",date=d,due=due,status="issued",demo=demo,seller=seller,buyer=buyer,contract=contract,vat=vat,total=total,vat_total=vat_total,paid=0,lines=[{k:v for k,v in l.items() if k not in ("kind","code")} for l in lines],note=data.get("note",""),print_assets=pdf_assets(print_assets))
    return p,lines,print_assets,doc

def create_invoice(org,data,exclude_draft=None):
    p,lines,print_assets,doc=invoice_render_values(org,data,exclude_draft)
    number,d,due,vat,contract,total,vat_total,seller,buyer,demo=(doc[k] for k in ("number","date","due","vat","contract","total","vat_total","seller","buyer","demo"))
    if Invoice.objects.filter(organization=org).aggregate(n=Sum("total",default=0))["n"]+total>MAX_AGGREGATE:raise Reject("aggregate_limit",409)
    # Do not commit an issued document the exact print renderer cannot handle.
    # The enclosing mutation transaction also rolls back the numbering reservation.
    from .pdf import invoice_document,statement_movement_reference
    layout=None;extra_page=False
    if "print_layout" in data:
        if not print_assets or demo:raise Reject("invalid_print_assets")
        from .print_layout_render import confirm_choice,render_invoice,INVOICE_RENDERER
        layout,extra_page=confirm_choice(org,"invoice",doc,print_assets,data["print_layout"])
        render_invoice(doc,layout.payload,extra_page)
    else:invoice_document(doc)
    # An issued contract is copied verbatim into later payment/sale rows.
    # Check its future print-bound text while the invoice is still editable.
    statement_movement_reference("",contract)
    i=Invoice.objects.create(organization=org,party=p,buyer_name=p.name,number=number,year=d.year,date=d,due=due,vat=vat,contract=contract,total=total,vat_total=vat_total)
    from .models import InvoiceLineClassification
    objects=InvoiceLine.objects.bulk_create([InvoiceLine(invoice=i,position=j,**{k:v for k,v in l.items() if k not in ("kind","code")}) for j,l in enumerate(lines,1)])
    InvoiceLineClassification.objects.bulk_create([InvoiceLineClassification(line=o,kind=l["kind"],code=l["code"]) for o,l in zip(objects,lines) if "kind" in l])
    if print_assets:
        from .models import InvoicePrintAssets
        saved_assets=InvoicePrintAssets.objects.create(invoice=i,**print_assets)
        if layout is not None:
            from .models import InvoiceLayoutSnapshot
            InvoiceLayoutSnapshot.objects.create(assets=saved_assets,layout=layout,extra_page=extra_page,renderer=INVOICE_RENDERER)
    InvoiceSnapshot.objects.create(invoice=i,seller=seller,buyer=buyer,demo=demo)
    InvoicePrintMeta.objects.create(invoice=i,template=INVOICE_RENDERER if layout is not None else "invoice-v3")
    if data.get("note"):InvoiceMemo.objects.create(invoice=i,note=memo_text(data["note"]))
    return {"id":str(i.id),"total":total,"vat_total":vat_total,"status":"issued","paid":0,"due":total}
def add_movement(org,data):
    p=Party.objects.filter(id=uuid(data["party"]),organization=org).first()
    if not p:raise Reject("not_found",404)
    kind=data["kind"]
    if type(kind)!=str or kind not in SIGN:raise Reject("invalid_kind")
    d=day(data["date"])
    if d>timezone.localdate():raise Reject("future_movement")
    value=integer(data["value"],1,MAX);ref=string(data["reference"],180)
    contract=string(data["contract"],180,True);i=None
    if data["invoice"] is not None:
        i=Invoice.objects.filter(organization=org,party=p,id=uuid(data["invoice"])).first()
        if not i:raise Reject("not_found",404)
        if i.status!="issued" or kind not in ("sale","pay"):raise Reject("invalid_link")
        if not hasattr(i,"snapshot"):raise Reject("legacy_snapshot_missing",409)
        if contract!=i.contract:raise Reject("contract_mismatch")
        if value>i.total-amount_paid(i,kind):raise Reject("invoice_limit",409)
    if Movement.objects.filter(party=p,invoice=i,kind=kind,date=d,value=value,reference=ref).exists():raise Reject("duplicate_movement",409)
    if Movement.objects.filter(party__organization=org).aggregate(n=Sum("value",default=0))["n"]+value>MAX_AGGREGATE:raise Reject("aggregate_limit",409)
    # Posted movements cannot be edited. Check newly entered print-bound
    # text with the reconciliation renderer. A linked invoice's matched
    # contract is immutable prior data; never block its legitimate payment
    # merely because a legacy contract cannot yet be rendered.
    from .pdf import statement_movement_reference
    statement_movement_reference(ref,contract if i is None else "")
    m=Movement.objects.create(party=p,invoice=i,kind=kind,date=d,value=value,contract=contract,reference=ref)
    return {"id":str(m.id),"value":value}
def void_invoice(org,data):
    i=Invoice.objects.filter(organization=org,id=uuid(data["invoice"])).first()
    if not i:raise Reject("not_found",404)
    if i.status!="issued" or i.movement_set.exists():raise Reject("cannot_void",409)
    i.status="void";i.save(update_fields=["status"])
    return {"id":str(i.id),"status":"void"}

def fresh_issue_actor(request):
    """Re-read DB session and actor while the IMMEDIATE write/read lock is held."""
    from .counterparty_lookup import fresh_session
    from .lookup_common import LookupError
    try: fresh_session(request)
    except LookupError as e: raise Reject(e.code,e.status) from None
    # Keep existing API compatibility for clients without the optional header.
    # If supplied, it must agree with the freshly verified session identity.
    actor=request.headers.get("X-Mini-Actor")
    if actor is not None and actor!=str(request.user.pk):raise Reject("account_changed",401)

def mutation(request,org_id,route,keys,action,roles=("owner","editor"),optional=()):
    if not request.user.is_authenticated:return reply({"error":"authentication_required"},401)
    try:
        data=body(request,["expected_revision",*keys],optional)
        expected=integer(data["expected_revision"],0,2**63-2)
        key=UUID(request.headers["Idempotency-Key"])
        if key.version!=4:raise Reject("invalid_key")
        digest=hashlib.sha256(json.dumps(["POST",route,str(org_id),data],sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    except Reject as e:return reply({"error":e.error},e.status)
    except (ValueError,TypeError,KeyError,UnicodeError):return reply({"error":"invalid_input"},400)
    try:
        with transaction.atomic():
            if route in ("invoice","issue","realization-copy-reserve","print-layouts","catalog-source-pending","catalog-source-archive") or route.startswith("party-contract:") or (route=="draft" and isinstance(data.get("invoice"),dict) and "contract_id" in data["invoice"]):fresh_issue_actor(request)
            if route in ("catalog-source-pending","catalog-source-archive") and request.headers.get("X-Mini-Actor")!=str(request.user.pk):raise Reject("account_changed",401)
            org=member(request,org_id)
            if not org:return reply({"error":"not_found"},404)
            if not access(request.user,org,roles):return reply({"error":"forbidden"},403)
            prior=Operation.objects.filter(organization=org,key=key).first()
            if prior:
                if prior.actor_id!=request.user.id or prior.request_hash!=digest:return reply({"error":"idempotency_conflict"},409)
                return reply(prior.result)
            if org.revision!=expected:return reply({"error":"revision_conflict","revision":org.revision},409)
            result=action(org,data)
            org.revision+=1;org.save(update_fields=["revision"])
            result["revision"]=org.revision
            Operation.objects.create(organization=org,key=key,actor=request.user,request_hash=digest,result=result)
            return reply(result,201)
    except Reject as e:return reply({"error":e.error},e.status)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)

@require_http_methods(["GET","POST"])
def invoices(request,org_id):
    if request.method=="GET":
        if not request.user.is_authenticated:return reply({"error":"authentication_required"},401)
        try:
            with transaction.atomic():
                org=member(request,org_id)
                if not org:return reply({"error":"not_found"},404)
                from .dashboard import invoices_read
                return reply(invoices_read(request,org))
        except Reject as e:return reply({"error":e.error},e.status)
        except OperationalError as e:
            if "locked" not in str(e).lower():raise
            return reply({"error":"retry"},503)
    return mutation(request,org_id,"invoice",["party","number","date","due","vat","contract","lines"],create_invoice,optional=("note","print_assets","print_layout","contract_id"))
@require_http_methods(["POST"])
def moves(request,org_id):
    return mutation(request,org_id,"movement",["party","invoice","kind","date","value","contract","reference"],add_movement)
@require_http_methods(["POST"])
def void(request,org_id):
    return mutation(request,org_id,"void",["invoice"],void_invoice)
def statement_snapshot(org,p,f,t,contract,page=1,export=False):
    """Same exact calculation for API and PDF; export never truncates silently."""
    m=Movement.objects.filter(party=p,date__lte=t)
    if contract:m=m.filter(contract=contract)
    debit_kinds=[k for k,v in SIGN.items() if v==1];credit_kinds=[k for k,v in SIGN.items() if v==-1]
    totals=m.aggregate(
        opening_debit=Sum("value",filter=Q(date__lt=f,kind__in=debit_kinds),default=0),
        opening_credit=Sum("value",filter=Q(date__lt=f,kind__in=credit_kinds),default=0),
        debit=Sum("value",filter=Q(date__gte=f,kind__in=debit_kinds),default=0),
        credit=Sum("value",filter=Q(date__gte=f,kind__in=credit_kinds),default=0))
    if sum(totals.values())>MAX_AGGREGATE:raise Reject("aggregate_limit",409)
    start=totals["opening_debit"]-totals["opening_credit"];debit,credit=totals["debit"],totals["credit"]
    selected=m.filter(date__gte=f).order_by("date","id");count=selected.count()
    if export and count>1000:raise Reject("statement_export_limit",409)
    rows=[{"id":str(row.id),"date":row.date.isoformat(),"kind":row.kind,"value":row.value,"contract":row.contract,"reference":row.reference} for row in (selected if export else selected[(page-1)*100:page*100])]
    if export and sum(len(r["reference"])+len(r["contract"]) for r in rows)>120000:raise Reject("statement_export_limit",409)
    return {"start":start,"debit":debit,"credit":credit,"end":start+debit-credit,"rows":rows,"page":page,"count":count,"revision":org.revision}

def statement_period(request):
    f=day(request.GET.get("from"));t=day(request.GET.get("to"))
    if t<f:raise Reject("invalid_period")
    return f,t,string(request.GET.get("contract",""),180,True)

@require_GET
def statement(request,org_id,party_id):
    if not request.user.is_authenticated:return reply({"error":"authentication_required"},401)
    try:
        f,t,contract=statement_period(request)
        try:page=integer(int(request.GET.get("page","1")),1,100000)
        except (ValueError,TypeError):raise Reject("invalid_page")
        with transaction.atomic():
            org=member(request,org_id)
            p=Party.objects.filter(id=party_id,organization=org).first() if org else None
            if not p:return reply({"error":"not_found"},404)
            return reply(statement_snapshot(org,p,f,t,contract,page))
    except Reject as e:return reply({"error":e.error},e.status)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)
