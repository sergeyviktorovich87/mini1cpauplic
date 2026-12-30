"""Saved structured reconciliation documents. Explicit edit overwrites the same record.
Ledger movements, posted invoices, and signed originals are not edited here.
"""
from django.db.models import Max
from django.views.decorators.http import require_http_methods,require_GET
from .finance import Reject,integer,day,string,uuid,mutation,statement_snapshot
from .records import snapshot_response,page_param
from .models import StatementDocument,Party,OrganizationProfile
def save(org,d):
    p=Party.objects.filter(id=uuid(d["party"]),organization=org).first()
    if not p:raise Reject("not_found",404)
    pr=OrganizationProfile.objects.filter(organization=org).first()
    if not pr:raise Reject("seller_profile_required",409)
    f,t,document_date=day(d["from"]),day(d["to"]),day(d["date"])
    if t<f:raise Reject("invalid_period")
    contract=string(d["contract"],180,True)
    rec=None
    if d["document"] is not None:
        rec=StatementDocument.objects.filter(organization=org,id=uuid(d["document"])).first()
        if not rec:raise Reject("not_found",404)
    seq=StatementDocument.objects.filter(organization=org,year=document_date.year)
    if rec:seq=seq.exclude(id=rec.id)
    from .numbering import next_number
    n=next_number(org,"statement",document_date.year,seq.aggregate(n=Max("number",default=0))["n"],d["number"])
    if seq.filter(number=n).exists():raise Reject("duplicate_number",409)
    data=statement_snapshot(org,p,f,t,contract,export=True)
    data.pop("revision");data.pop("page")
    data.update(seller=org.name,buyer=p.name,from_=f.isoformat(),to=t.isoformat(),contract=contract,demo=pr.demo)
    data["from"]=data.pop("from_")
    # Validate exactly the saved snapshot before replacing an existing act.
    from .pdf import statement_document
    template=rec.template if rec else "statement-v2"
    if template=="statement-v2":
        from .print_forms_2026 import statement_document_v2
        statement_document_v2(data|{"number":n,"document_date":document_date.isoformat()})
    elif template=="statement-v1":statement_document(data|{"number":n,"document_date":document_date.isoformat()})
    else:raise Reject("unsupported_template",409)
    values={"party":p,"number":n,"date":document_date,"year":document_date.year,"data":data,"template":template}
    if rec:
        for k,v in values.items():setattr(rec,k,v)
        rec.save(update_fields=list(values))
    else:rec=StatementDocument.objects.create(organization=org,**values)
    # No old versions or historic document payloads in operation receipts.
    return {"id":str(rec.id),"number":n}
@require_http_methods(["GET","POST"])
def documents(request,org_id):
    if request.method=="POST":return mutation(request,org_id,"statement_document",["document","party","number","date","from","to","contract"],save)
    def read(org):
        page=page_param(request);q=StatementDocument.objects.filter(organization=org).order_by("-date","-number","id")
        return {"count":q.count(),"page":page,"rows":[{"id":str(x.id),"number":x.number,"date":x.date.isoformat(),"buyer":x.data["buyer"],"from":x.data["from"],"to":x.data["to"],"end":x.data["end"]} for x in q[(page-1)*50:page*50]]}
    return snapshot_response(request,org_id,read)
@require_GET
def detail(request,org_id,doc_id):
    def read(org):
        rec=StatementDocument.objects.filter(organization=org,id=doc_id).first()
        if not rec:raise Reject("not_found",404)
        return {"id":str(rec.id),"party":str(rec.party_id),"number":rec.number,"date":rec.date.isoformat(),"data":rec.data,"template":rec.template}
    return snapshot_response(request,org_id,read)
