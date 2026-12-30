"""Owner-only draft layout settings and synthetic preview.

Not connected to issuance. No real images, invoice data or document numbers.
"""
import json
from django.views.decorators.http import require_http_methods, require_GET
from .finance import Reject, mutation
from .models import PrintLayoutVersion
from .permissions import access
from .records import snapshot_response
from .stamp_assets import live_profile
from .print_layout import GEOMETRIES, canonical, default_layout, layout_digest, geometry, activate_version, preview_pdf
from .pdf import protected

def owner(request,org):
    if not access(request.user,org,("owner",)):raise Reject("forbidden",403)
    live_profile(org)

def read_state(request,org):
    owner(request,org)
    active={v.form:v for v in PrintLayoutVersion.objects.filter(organization=org,active=True)}
    forms={}
    for form,(version,page,points,region) in GEOMETRIES.items():
        v=active.get(form)
        if v:
            data=canonical(form,v.payload)
            if v.geometry!=version or layout_digest(form,data)!=v.digest:raise Reject("print_layout_state_invalid",409)
        else:data=default_layout(form)
        forms[form]={"geometry":version,"page":page,"region":region,"default":default_layout(form),
                     "payload":data,"layout":str(v.id) if v else None}
    return {"forms":forms,"issuance_enabled":True}

@require_http_methods(["GET","POST"])
def layouts(request,org_id):
    if request.method=="GET":
        return snapshot_response(request,org_id,lambda org:read_state(request,org),fresh_issue=True)
    def save(org,data):
        owner(request,org)
        v=activate_version(org,request.user,data["form"],data["payload"])
        return {"form":v.form,"layout":str(v.pk),"digest":v.digest,"issuance_enabled":True}
    return mutation(request,org_id,"print-layouts",["form","payload"],save,roles=("owner",))

def strict_json(value):
    def pairs(xs):
        result={}
        for k,v in xs:
            if k in result:raise ValueError("duplicate key")
            result[k]=v
        return result
    if len(value)>512:raise Reject("invalid_print_layout")
    try:return json.loads(value,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
    except (ValueError,TypeError,RecursionError):raise Reject("invalid_print_layout") from None

@require_GET
def preview(request,org_id):
    def snap(org):
        owner(request,org)
        if set(request.GET)!={"form","payload","revision"} or any(len(request.GET.getlist(k))!=1 for k in request.GET):
            raise Reject("invalid_print_layout")
        form=request.GET["form"]
        return {"form":form,"payload":canonical(form,strict_json(request.GET["payload"]))}
    return protected(request,org_id,snap,lambda s:preview_pdf(s["form"],s["payload"]),lambda s:"layout-sample-"+s["form"]+".pdf",roles=("owner",))

@require_http_methods(["POST"])
def document_preflight(request,org_id):
    from django.db import transaction,OperationalError
    from .finance import body, integer, member, fresh_issue_actor, uuid, invoice_render_values
    from .views import reply
    from .models import InvoiceDraft,RealizationPaper,RealizationIllustratedCopy
    from .print_layout_render import resolve_layout,preview_choice
    from .stamp_assets import resolve
    from .realization import paper_snapshot
    from .realization_paper import print_paper_specimen
    from .drafts import INVOICE_KEYS
    import hashlib
    if not request.user.is_authenticated:return reply({"error":"authentication_required"},401)
    try:
        data=body(request,["expected_revision","form","layout"],optional=("invoice","draft","document","print_assets"))
        expected=integer(data["expected_revision"],0,2**63-2)
        with transaction.atomic():
            fresh_issue_actor(request)
            org=member(request,org_id)
            if not org:raise Reject("not_found",404)
            if not access(request.user,org,("owner","editor")):raise Reject("forbidden",403)
            live_profile(org)
            if expected!=org.revision:raise Reject("revision_conflict",409)
            form=data["form"]
            layout=resolve_layout(org,form,data["layout"])
            if form=="invoice":
                if set(data)-{"expected_revision","form","layout","invoice","draft"} or "invoice" not in data:raise Reject("invalid_print_layout")
                invoice=data["invoice"]
                if type(invoice)!=dict or not INVOICE_KEYS<=set(invoice)<=INVOICE_KEYS|{"note","print_assets","contract_id"}:raise Reject("invalid_invoice")
                draft=None
                if data.get("draft") is not None:
                    draft=InvoiceDraft.objects.filter(organization=org,id=uuid(data["draft"]),issued_invoice__isnull=True).first()
                    if not draft:raise Reject("not_found",404)
                _,_,assets,doc=invoice_render_values(org,invoice,draft.pk if draft else None)
                if doc["demo"] or not assets:raise Reject("invalid_print_assets")
            else:
                if set(data)!={"expected_revision","form","layout","document","print_assets"}:raise Reject("invalid_print_layout")
                paper=RealizationPaper.objects.filter(document_id=uuid(data["document"]),document__organization=org,document__status="prepared").select_related("document").first()
                if not paper:raise Reject("not_found",404)
                if RealizationIllustratedCopy.objects.filter(paper=paper).exists():raise Reject("copy_already_reserved",409)
                from django.utils import timezone
                if paper.document.year!=timezone.localdate().year:raise Reject("paper_number_year_review_required",409)
                doc=paper_snapshot(paper.document,paper.template)
                if doc["demo"] or form!=("upd2-copy" if doc["kind"]=="upd2" else "act-copy"):raise Reject("invalid_print_layout")
                if hashlib.sha256(print_paper_specimen(doc,activated=True)).hexdigest()!=paper.digest:raise Reject("paper_reproducibility_failed",409)
                assets=resolve(org,data["print_assets"])
                if not assets:raise Reject("invalid_print_assets")
            result=preview_choice(form,doc,assets,layout)
            # validate_invoice may reserve a transient number via next_number.
            # Nothing in this preview may commit to the ledger.
            transaction.set_rollback(True)
        return reply(result|{"revision":expected})
    except Reject as e:return reply({"error":e.error},e.status)
    except (ValueError,TypeError,KeyError,UnicodeError,RecursionError):return reply({"error":"invalid_input"},400)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)

@require_GET
def available(request,org_id):
    def read(org):
        if not access(request.user,org,("owner","editor")):raise Reject("forbidden",403)
        live_profile(org)
        result={}
        for v in PrintLayoutVersion.objects.filter(organization=org,active=True):
            if v.geometry!=geometry(v.form)[0] or v.digest!=layout_digest(v.form,v.payload):
                raise Reject("print_layout_state_invalid",409)
            result[v.form]=str(v.pk)
        return {"active_layouts":result}
    return snapshot_response(request,org_id,read,fresh_issue=True)
