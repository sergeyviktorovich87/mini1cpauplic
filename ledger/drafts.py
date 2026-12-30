from django.views.decorators.http import require_http_methods,require_GET
from .models import Invoice,InvoiceDraft,OrganizationProfile
from .finance import Reject,mutation,uuid,validate_invoice,create_invoice,amount_paid,memo_text
from .records import snapshot_response,page_param

INVOICE_KEYS={"party","number","date","due","vat","contract","lines"}
def save_draft(org,data):
    if type(data["invoice"])!=dict or not INVOICE_KEYS<=set(data["invoice"])<=INVOICE_KEYS|{"note","print_assets","contract_id"}:raise Reject("invalid_invoice")
    dr=None
    if data["draft"] is not None:
        dr=InvoiceDraft.objects.filter(organization=org,id=uuid(data["draft"])).first()
        if not dr:raise Reject("not_found",404)
        if dr.issued_invoice_id:raise Reject("already_issued",409)
    historical_change=bool(dr and dr.data.get("vat")=="20" and data["invoice"]["vat"]!="20")
    if historical_change and data.get("confirm_historical_vat_change") is not True:raise Reject("historical_vat_confirmation_required",409)
    if "confirm_historical_vat_change" in data and (not historical_change or data["confirm_historical_vat_change"] is not True):raise Reject("invalid_historical_vat_confirmation")
    p,number,d,due,vat,contract,lines,total,vat_total=validate_invoice(org,data["invoice"],dr.id if dr else None)
    if not OrganizationProfile.objects.filter(organization=org).exists():raise Reject("seller_profile_required",409)
    clean={"party":str(p.id),"number":number,"date":d.isoformat(),"due":due.isoformat(),"vat":vat,"contract":contract,"lines":[{k:l[k] for k in ("name","unit","qty","price","kind","code") if k in l} for l in lines]}
    from .stamp_assets import resolve
    selection=data["invoice"].get("print_assets",dr.data.get("print_assets",{}) if dr else {})
    if selection or "print_assets" in data["invoice"]:
        clean["print_assets"]={kind:str(a.id) for kind,a in resolve(org,selection).items()}
    if "note" in data["invoice"]:clean["note"]=memo_text(data["invoice"]["note"])
    elif dr and "note" in dr.data:clean["note"]=dr.data["note"]
    if dr:
        dr.party=p;dr.data=clean;dr.save(update_fields=["party","data"])
    else:dr=InvoiceDraft.objects.create(organization=org,party=p,data=clean)
    return {"id":str(dr.id),"total":total,"vat_total":vat_total,"status":"draft"}
def issue_draft(org,data):
    # An edited draft is validated, saved and issued inside the same mutation.
    # Neither a conflict nor a failed print preflight may commit just the edit.
    if "invoice" in data:
        if data["draft"] is None:raise Reject("invalid_id")
        save_draft(org,data)
    elif "confirm_historical_vat_change" in data:
        raise Reject("invalid_historical_vat_confirmation")
    dr=InvoiceDraft.objects.filter(organization=org,id=uuid(data["draft"])).first()
    if not dr:raise Reject("not_found",404)
    if dr.issued_invoice_id:raise Reject("already_issued",409)
    # Layout confirmation is transient; do not make a stale design implicit
    # when reopening or issuing a previously saved draft.
    data_to_issue=dr.data|({"print_layout":data["print_layout"]} if "print_layout" in data else {})
    result=create_invoice(org,data_to_issue,exclude_draft=dr.id)
    dr.issued_invoice_id=result["id"];dr.save(update_fields=["issued_invoice"])
    return result
@require_http_methods(["GET","POST"])
def drafts(request,org_id):
    if request.method=="POST":return mutation(request,org_id,"draft",["draft","invoice"],save_draft,optional=("confirm_historical_vat_change",))
    def read(org):
        from .dashboard import drafts_read
        return drafts_read(request,org)
    return snapshot_response(request,org_id,read)
def discard_draft(org,data):
    dr=InvoiceDraft.objects.filter(organization=org,id=uuid(data["draft"])).first()
    if not dr:raise Reject("not_found",404)
    if dr.issued_invoice_id:raise Reject("already_issued",409)
    ident=str(dr.id)
    dr.delete()
    return {"id":ident,"status":"discarded"}

@require_http_methods(["POST"])
def discard(request,org_id):
    from django.db import transaction,OperationalError
    from .counterparty_lookup import fresh_session
    from .lookup_common import LookupError
    from .views import reply
    # SQLite's configured IMMEDIATE transaction serializes revocation and this
    # destructive operation, including idempotent replay. Re-read the session
    # inside that lock rather than trusting middleware's cached authentication.
    try:
        with transaction.atomic():
            fresh_session(request)
            if request.headers.get("X-Mini-Actor")!=str(request.user.pk):return reply({"error":"account_changed"},401)
            return mutation(request,org_id,"draft-discard",["draft"],discard_draft)
    except LookupError as e:return reply({"error":e.code},e.status)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)

@require_http_methods(["POST"])
def issue(request,org_id):
    return mutation(request,org_id,"issue",["draft"],issue_draft,optional=("invoice","confirm_historical_vat_change","print_layout"))
@require_GET
def detail(request,org_id,invoice_id):
    def read(org):
        i=Invoice.objects.filter(organization=org,id=invoice_id).select_related("snapshot").first()
        if not i:raise Reject("not_found",404)
        if not hasattr(i,"snapshot"):raise Reject("legacy_snapshot_missing",409)
        paid=amount_paid(i,"pay");sold=amount_paid(i,"sale")
        return {"id":str(i.id),"number":i.number,"date":i.date.isoformat(),"payment_due":i.due.isoformat(),"party":str(i.party_id),"seller":i.snapshot.seller,"buyer":i.snapshot.buyer,"demo":i.snapshot.demo,"contract":i.contract,"vat":i.vat,"total":i.total,"vat_total":i.vat_total,"paid":paid,"sold":sold,"due":i.total-paid,"status":i.status,"lines":[dict({k:getattr(l,k) for k in ("name","unit","qty","price","total")},**({"kind":l.classification.kind,"code":l.classification.code} if hasattr(l,"classification") else {})) for l in i.lines.select_related("classification").order_by("position")],"payment_qr_available":False,"note":i.memo.note if hasattr(i,"memo") else ""}
    return snapshot_response(request,org_id,read)
