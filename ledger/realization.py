"""Private, unsigned realization preparation. No VAT invoice, EDI or ledger posting."""
from django.db.models import Max
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from django.utils import timezone
from .models import RealizationDocument,Party,Invoice
from .finance import Reject,mutation,uuid,string,day,total_for,integer,VAT,MAX
from .records import snapshot_response,read_snapshot,page_param,valid_inn
from .pdf import statement_para,fmt_date,money,qty,document,classic_table,Spacer,KeepTogether

KEYS={"party","invoice","kind","date","event_date","number","contract","vat","lines","seller_position","seller_name","buyer_position","buyer_name"}
META_KEYS={"period_from","period_to","location","seller_authority","buyer_authority"}
TRANSFER_KEYS={"consignor","consignor_address","consignee","consignee_address","transport","other_transfer","received_date","other_receipt","seller_responsible_position","seller_responsible_name","buyer_responsible_position","buyer_responsible_name"}
def transfer_data(value,event):
    if type(value)!=dict or set(value)!=TRANSFER_KEYS:raise Reject("invalid_transfer_details")
    result={k:string(value[k],190,True) for k in TRANSFER_KEYS-{"received_date"}}
    rd=value["received_date"]
    if rd is not None:
        received=day(rd)
        if received<event or received>timezone.localdate():raise Reject("invalid_receipt_date")
        result["received_date"]=received.isoformat()
    else:result["received_date"]=None
    return result

def realization_vat(vat,event):
    # This isolated scope supports ordinary 2025 and 2026+ transactions, not earlier rates/corrections.
    if event.year<2025:raise Reject("historical_vat_not_supported")
    choices=(VAT-{"22"})|{"20"} if event.year==2025 else VAT
    if type(vat)!=str or vat not in choices:raise Reject("invalid_vat_date")
    return vat

def validate(org,d):
    if type(d)!=dict or not KEYS<=set(d)<=KEYS|{"transfer"}|META_KEYS:raise Reject("invalid_realization")
    p=Party.objects.filter(organization=org,id=uuid(d["party"]),archived=False).first()
    if not p:raise Reject("not_found",404)
    kind=d["kind"]
    if kind not in ("act","upd2"):raise Reject("invalid_kind")
    issued_date,event=day(d["date"]),day(d["event_date"])
    if event>issued_date or issued_date>timezone.localdate():raise Reject("invalid_date")
    number=None if d["number"] is None else integer(d["number"],1,99999999)
    contract=string(d["contract"],180,True)
    vat=realization_vat(d["vat"],event)
    if type(d["lines"])!=list or not 1<=len(d["lines"])<=100:raise Reject("invalid_lines")
    lines=[]
    for l in d["lines"]:
        if type(l)!=dict or not {"name","unit","qty","price","kind"}<=set(l)<={"name","unit","qty","price","kind","code","unit_code"}:raise Reject("invalid_line")
        lk=l["kind"]
        if lk not in ("goods","service") or kind=="act" and lk!="service":raise Reject("invalid_line_kind")
        code=string(l.get("code",""),30,True);unit_code=string(l.get("unit_code",""),4,True)
        if unit_code and (not unit_code.isascii() or not unit_code.isdigit() or len(unit_code) not in (3,4)):raise Reject("invalid_unit_code")
        lines.append(dict(total_for({k:l[k] for k in ("name","unit","qty","price")}),kind=lk,code=code,unit_code=unit_code))
    if kind=="upd2" and not any(l["kind"]=="goods" for l in lines):raise Reject("goods_required")
    total=integer(sum(l["total"] for l in lines),1,MAX)
    r=0 if vat=="none" else int(vat)
    vat_total=(2*total*r+(100+r))//(2*(100+r))
    i=None
    if d["invoice"] is not None:
        i=Invoice.objects.filter(organization=org,party=p,id=uuid(d["invoice"]),status="issued").first()
        if not i:raise Reject("not_found",404)
        if not hasattr(i,"snapshot"):raise Reject("invoice_party_identity_mismatch",409)
        # Only exact full-invoice source linking in this phase; never infer or split.
        fields=("name","unit","qty","price","total")
        if i.contract!=contract or i.vat!=vat or [dict((k,l[k]) for k in fields) for l in lines]!=list(i.lines.order_by("position").values(*fields)):raise Reject("invoice_mismatch",409)
        for source,line in zip(i.lines.select_related("classification").order_by("position"),lines):
            if hasattr(source,"classification") and source.classification.kind!=line["kind"]:raise Reject("invoice_line_kind_mismatch",409)
    signers={k:string(d[k],90,True) for k in ("seller_position","seller_name","buyer_position","buyer_name")}
    clean=dict(party=str(p.id),invoice=str(i.id) if i else None,invoice_reference={"number":i.number,"date":i.date.isoformat()} if i else None,kind=kind,date=issued_date.isoformat(),event_date=event.isoformat(),number=number,contract=contract,vat=vat,lines=lines,total=total,vat_total=vat_total,**signers)
    if "transfer" in d:
        if kind!="upd2":raise Reject("invalid_transfer_details")
        clean["transfer"]=transfer_data(d["transfer"],event)
    period_from=d.get("period_from");period_to=d.get("period_to")
    if (period_from is None)!=(period_to is None):raise Reject("invalid_period")
    if period_from is not None:
        start,end=day(period_from),day(period_to)
        if start>end or end>event:raise Reject("invalid_period")
    meta=dict(period_from=period_from,period_to=period_to,location=string(d.get("location",""),190,True),seller_authority=string(d.get("seller_authority",""),190,True),buyer_authority=string(d.get("buyer_authority",""),190,True))
    if any(v not in (None,"") for v in meta.values()):clean.update(meta)
    return p,i,issued_date,clean

def serialize(r):
    return dict(id=str(r.id),party_name=r.data.get("buyer",{}).get("name") if r.status=="prepared" else r.party.name,status=r.status,number=r.number,data=r.data,created_at=r.created_at.isoformat(),finalized_at=r.finalized_at.isoformat() if r.finalized_at else None)

def clean_input(d):
    return {k:d[k] for k in KEYS-{"lines"}}|{k:d[k] for k in META_KEYS if k in d}|({"transfer":d["transfer"]} if "transfer" in d else {})|{"lines":[{k:l[k] for k in ("name","unit","qty","price","kind","code","unit_code") if k in l} for l in d["lines"]]}

def save_draft(org,data):
    r=None
    if data["draft"] is not None:
        r=RealizationDocument.objects.filter(organization=org,id=uuid(data["draft"])).first()
        if not r:raise Reject("not_found",404)
        if r.status!="draft":raise Reject("already_prepared",409)
    p,i,d,clean=validate(org,data["document"])
    # The supported linkage is a full invoice, not multiple partial deliveries.
    # Allow editing an already linked legacy draft, but never create another
    # link, including after a lost response/reload or when relinking a draft.
    if i and (not r or r.invoice_id!=i.pk) and RealizationDocument.objects.filter(organization=org,invoice=i).exists():
        raise Reject("invoice_already_linked",409)
    values=dict(party=p,invoice=i,date=d,year=d.year,kind=clean["kind"],data=clean)
    if r:
        for k,v in values.items():setattr(r,k,v)
        r.save(update_fields=list(values))
    else:r=RealizationDocument.objects.create(organization=org,**values)
    return serialize(r)

def require_link_identity(invoice,seller,buyer,demo):
    """Compare only immutable party identities, never live master data at paper reservation."""
    if invoice is None:return
    snap=getattr(invoice,"snapshot",None)
    def reject():raise Reject("invoice_party_identity_mismatch",409)
    if snap is None or type(demo)!=bool or type(getattr(snap,"demo",None))!=bool or snap.demo!=demo:reject()
    def identity(record,is_seller):
        if type(record)!=dict:reject()
        name,inn=record.get("name"),record.get("inn")
        try:
            if string(name,150)!=name or string(inn,12,True)!=inn:reject()
        except Reject:reject()
        if demo and is_seller:
            if inn and set(inn)!={"0"}:reject()
        elif demo:
            if inn and (len(inn) not in (10,12) or not inn.isascii() or not inn.isdigit()):reject()
        elif (inn and not valid_inn(inn)) or (is_seller and not inn):reject()
        return name,inn
    for original,current,is_seller in ((getattr(snap,"seller",None),seller,True),(getattr(snap,"buyer",None),buyer,False)):
        old_name,old_inn=identity(original,is_seller)
        new_name,new_inn=identity(current,is_seller)
        # A known tax identity is authoritative. Otherwise require the exact
        # original name before an unknown INN may be filled; never infer identity.
        if (old_inn and old_inn!=new_inn) or (not old_inn and old_name!=new_name):reject()

def prepare(org,data, *, for_paper=False):
    r=RealizationDocument.objects.filter(organization=org,id=uuid(data["draft"])).first()
    if not r:raise Reject("not_found",404)
    if r.status!="draft":raise Reject("already_prepared",409)
    p,i,d,clean=validate(org,clean_input(r.data))
    required_signers=("seller_position","seller_name") if for_paper else ("seller_position","seller_name","buyer_position","buyer_name")
    if any(not clean[k] for k in required_signers):raise Reject("signers_required")
    seller,buyer,demo=read_snapshot(org,p)
    require_link_identity(i,seller,buyer,demo)
    if not demo and (not seller["address"] or not buyer["address"] or not buyer["inn"]):raise Reject("party_details_required")
    issued=RealizationDocument.objects.filter(organization=org,kind=r.kind,year=d.year,status="prepared")
    if i and RealizationDocument.objects.filter(invoice=i,status="prepared").exists():raise Reject("invoice_already_linked",409)
    high=issued.aggregate(n=Max("number",default=0))["n"]
    n=clean["number"] if clean["number"] is not None else high+1
    if n>99999999:raise Reject("number_range_exhausted",409)
    if issued.filter(number=n).exists():raise Reject("duplicate_number",409)
    if clean["kind"]=="upd2":
        if not clean["contract"]:raise Reject("transfer_basis_required")
        tr=clean.get("transfer")
        required_transfer=("consignor","consignor_address","consignee","consignee_address","seller_responsible_position","seller_responsible_name")
        if not for_paper:required_transfer+=("buyer_responsible_position","buyer_responsible_name")
        if not tr or any(not tr[k] for k in required_transfer):raise Reject("transfer_details_required")
    clean.update(number=n,seller=seller,buyer=buyer,demo=demo,template="realization-preview-v3" if any(k in clean for k in META_KEYS) else "realization-preview-v2")
    # Rendering before transaction commits catches unsupported glyphs.
    print_preview(clean)
    r.number=n;r.status="prepared";r.data=clean;r.finalized_at=timezone.now()
    r.save(update_fields=["number","status","data","finalized_at"])
    return serialize(r)

def print_preview_v1(d):
    p=statement_para
    title=("Акт выполненных работ (оказанных услуг)" if d["kind"]=="act" else "УПД · статус 2 · проект формы")
    title+=f" № {d['number']}"
    story=[p(title,15,True),p("Дата составления: "+fmt_date(d["date"])),p("Дата хозяйственной операции: "+fmt_date(d["event_date"])),Spacer(1,8)]
    for label,party in (("Исполнитель / поставщик",d["seller"]),("Заказчик / покупатель",d["buyer"])):
        story.append(p(label+": "+party["name"],10,True))
        story.append(p(" · ".join(f"{k.upper()}: {party[k]}" for k in ("inn","kpp") if party.get(k))+" · "+party.get("address","")))
    if d["contract"]:story.append(p("Основание: "+d["contract"]))
    if d["invoice_reference"]:story.append(p("Счёт № "+str(d["invoice_reference"]["number"])+" от "+fmt_date(d["invoice_reference"]["date"])))
    heads=["№","Наименование","Ед.","Количество","Цена, руб.","Сумма, руб."]
    rows=[[p(x,8,True) for x in heads]]
    for n,l in enumerate(d["lines"],1):
        rows.append([p(n,8),p(l["name"],8),p(l["unit"],8),p(qty(l["qty"]),8,right=True),p(money(l["price"]),8,right=True),p(money(l["total"]),8,right=True)])
    story += [Spacer(1,9),classic_table(rows,[25,183,45,65,84,86],header=True),Spacer(1,10)]
    story += [p("Итого: "+money(d["total"])+" руб.",11,True,right=True),p("Без НДС" if d["vat"]=="none" else "В том числе НДС "+d["vat"]+"%: "+money(d["vat_total"])+" руб.",9,right=True)]
    signs=[p("Подписи сторон (заполняются при подписании)",10,True)]
    for label,prefix in (("Передал / исполнитель","seller"),("Принял / заказчик","buyer")):
        signs.append(p(label+": "+d[prefix+"_position"]+"  "+d[prefix+"_name"]+"  __________________"))
    story += [Spacer(1,12),KeepTogether(signs),p("Не является счётом-фактурой. Электронные подписи и ЭДО отсутствуют.",8)]
    return document(story,title,"ДЕМО · ПРОЕКТ · НЕ ПОДПИСАН" if d["demo"] else "ПРОЕКТ · НЕ ПОДПИСАН")

def print_preview(d):
    # Prepared v1 remains reproducible; new documents use the exact new template.
    if d.get("template") in ("realization-preview-v2","realization-preview-v3"):
        from .realization_print import print_v2
        return print_v2(d)
    if d.get("template")=="realization-preview-v1":return print_preview_v1(d)
    raise Reject("unsupported_template",409)

@require_http_methods(["GET","POST"])
def documents(request,org_id):
    if request.method=="POST":return mutation(request,org_id,"realization-draft",["draft","document"],save_draft)
    def read(org):
        page=page_param(request);kind=request.GET.get("kind","all")
        if kind not in ("all","act","upd2"):raise Reject("invalid_kind")
        q=RealizationDocument.objects.filter(organization=org).select_related("party").order_by("-date","-created_at","id")
        if kind!="all":q=q.filter(kind=kind)
        if "invoice" in request.GET:
            link=uuid(request.GET["invoice"])
            if not Invoice.objects.filter(organization=org,pk=link).exists():raise Reject("not_found",404)
            q=q.filter(invoice_id=link)
        from .dashboard import profile_flags
        return {"rows":[serialize(x) for x in q[(page-1)*100:page*100]],"page":page,"count":q.count(),**profile_flags(org)}
    return snapshot_response(request,org_id,read)

def discard_draft(org,data):
    r=RealizationDocument.objects.filter(organization=org,id=uuid(data["draft"])).first()
    if not r:raise Reject("not_found",404)
    if r.status!="draft":raise Reject("already_prepared",409)
    ident=str(r.id);r.delete()
    return {"id":ident,"status":"discarded"}

@require_POST
def discard(request,org_id):
    from django.db import transaction,OperationalError
    from .counterparty_lookup import fresh_session
    from .lookup_common import LookupError
    from .views import reply
    # Serialize destructive operation and committed session revocation, including replay.
    try:
        with transaction.atomic():
            fresh_session(request)
            if request.headers.get("X-Mini-Actor")!=str(request.user.pk):return reply({"error":"account_changed"},401)
            return mutation(request,org_id,"realization-discard",["draft"],discard_draft,roles=("owner",))
    except LookupError as e:return reply({"error":e.code},e.status)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)

@require_POST
def finalize(request,org_id):
    return mutation(request,org_id,"realization-prepare",["draft"],prepare)

@require_GET
def detail(request,org_id,doc_id):
    def read(org):
        r=RealizationDocument.objects.filter(organization=org,id=doc_id).first()
        if not r:raise Reject("not_found",404)
        from .models import RealizationPaper,RealizationIllustratedCopy
        from .permissions import access
        from .records import active_print_assets
        paper=RealizationPaper.objects.filter(document=r).first()
        out=dict(serialize(r),paper_ready=paper is not None)
        if paper and access(request.user,org,("owner","editor")):
            out["copy_ready"]=RealizationIllustratedCopy.objects.filter(paper=paper).exists()
            if not out["copy_ready"] and r.data.get("demo") is False and r.year==timezone.localdate().year:
                out["copy_assets"]=active_print_assets(org)
        return out
    return snapshot_response(request,org_id,read,fresh_issue=True)

@require_GET
def preview(request,org_id,doc_id):
    from .pdf import protected
    def snap(org):
        r=RealizationDocument.objects.filter(organization=org,id=doc_id,status="prepared").first()
        if not r:raise Reject("not_found",404)
        if r.data.get("template") not in ("realization-preview-v1","realization-preview-v2","realization-preview-v3"):raise Reject("unsupported_template",409)
        return r.data
    return protected(request,org_id,snap,print_preview,lambda d:f"realization-preview-{d['number']}.pdf")

# Prepared project remains byte-for-byte unchanged. The new paper form is a
# separate, explicit reservation referencing the immutable prepared data.
def paper_snapshot(r,template=None):
    from .realization_paper import TEMPLATE,COPY_TEMPLATES
    if template is None:template=TEMPLATE
    if template not in COPY_TEMPLATES:raise Reject("unsupported_template",409)
    if r.data.get("template") not in ("realization-preview-v1","realization-preview-v2","realization-preview-v3"):
        raise Reject("unsupported_template",409)
    d=dict(r.data,template=template)
    for k in ("seller_authority","buyer_authority","location"):
        d.setdefault(k,"")
    return d

def reserve_paper(org,data):
    import hashlib
    from .models import RealizationPaper
    from .realization_paper import print_paper_specimen,new_paper_template
    r=RealizationDocument.objects.filter(organization=org,id=uuid(data["document"])).first()
    if not r:raise Reject("not_found",404)
    if RealizationPaper.objects.filter(document=r).exists():raise Reject("paper_already_reserved",409)
    if r.status=="draft":
        # Explicit paper-only route permits unknown recipient identities. The old
        # project preparation route retains its original stricter validation.
        prepare(org,{"draft":str(r.pk)},for_paper=True)
        r.refresh_from_db()
    if type(r.data)!=dict or r.data.get("invoice")!=(str(r.invoice_id) if r.invoice_id else None):
        raise Reject("invoice_party_identity_mismatch",409)
    # Previously prepared documents keep their frozen identities. This permits
    # a truly valid frozen project even if the source is void or the master
    # has changed again, but blocks new paper from a legacy mismatched project.
    require_link_identity(r.invoice,r.data.get("seller"),r.data.get("buyer"),r.data.get("demo"))
    if not r.data.get("demo") and r.year!=timezone.localdate().year:
        raise Reject("paper_number_year_review_required",409)
    template=new_paper_template(r.kind)
    d=paper_snapshot(r,template)
    pdf=print_paper_specimen(d,activated=True)
    paper=RealizationPaper.objects.create(document=r,template=template,digest=hashlib.sha256(pdf).hexdigest())
    return {"id":str(r.pk),"paper_ready":True,"template":paper.template}

@require_POST
def paper_reserve(request,org_id):
    return mutation(request,org_id,"realization-paper-reserve",["document"],reserve_paper)

@require_GET
def paper_download(request,org_id,doc_id):
    import hashlib
    from .models import RealizationPaper
    from .realization_paper import print_paper_specimen,COPY_TEMPLATES
    from .pdf import protected
    def snap(org):
        p=RealizationPaper.objects.filter(document_id=doc_id,document__organization=org,document__status="prepared").select_related("document").first()
        if not p:raise Reject("not_found",404)
        if p.template not in COPY_TEMPLATES:raise Reject("unsupported_template",409)
        return {"data":paper_snapshot(p.document,p.template),"digest":p.digest}
    def render(s):
        pdf=print_paper_specimen(s["data"],activated=True)
        if hashlib.sha256(pdf).hexdigest()!=s["digest"]:raise Reject("paper_reproducibility_failed",409)
        return pdf
    return protected(request,org_id,snap,render,lambda s:f"realization-paper-{s['data']['kind']}-{day(s['data']['date']).year}-{s['data']['number']}.pdf",roles=("owner","editor"))

def reserve_copy(org,data):
    import hashlib
    from .models import RealizationPaper,RealizationIllustratedCopy
    from .realization_paper import print_paper_specimen,COPY_TEMPLATES
    from .stamp_assets import resolve,pdf_assets
    paper=RealizationPaper.objects.filter(document_id=uuid(data["document"]),document__organization=org,document__status="prepared").select_related("document").first()
    if not paper:raise Reject("not_found",404)
    if paper.template not in COPY_TEMPLATES:raise Reject("unsupported_template",409)
    if RealizationIllustratedCopy.objects.filter(paper=paper).exists():raise Reject("copy_already_reserved",409)
    r=paper.document
    if r.data.get("demo") is not False:raise Reject("print_images_require_live_profile",409)
    if r.year!=timezone.localdate().year:raise Reject("paper_number_year_review_required",409)
    d=paper_snapshot(r,paper.template)
    if hashlib.sha256(print_paper_specimen(d,activated=True)).hexdigest()!=paper.digest:raise Reject("paper_reproducibility_failed",409)
    selected=resolve(org,data["print_assets"])
    if not selected:raise Reject("invalid_print_assets")
    layout=None;extra_page=False
    template=COPY_TEMPLATES[paper.template]
    if "print_layout" in data:
        from .print_layout_render import confirm_choice,render_copy,COPY_RENDERERS
        form="upd2-copy" if d["kind"]=="upd2" else "act-copy"
        layout,extra_page=confirm_choice(org,form,d,selected,data["print_layout"])
        template=COPY_RENDERERS[form]
        pdf=render_copy(d,pdf_assets(selected),layout.payload,extra_page)
    else:pdf=print_paper_specimen(d,activated=True,illustrations=pdf_assets(selected))
    copy=RealizationIllustratedCopy.objects.create(paper=paper,template=template,digest=hashlib.sha256(pdf).hexdigest(),**selected)
    if layout is not None:
        from .models import CopyLayoutSnapshot
        CopyLayoutSnapshot.objects.create(copy=copy,layout=layout,extra_page=extra_page,renderer=template)
    return {"id":str(r.pk),"copy_ready":True,"template":copy.template}

@require_POST
def copy_reserve(request,org_id):
    return mutation(request,org_id,"realization-copy-reserve",["document","print_assets"],reserve_copy,optional=("print_layout",))

@require_GET
def copy_download(request,org_id,doc_id):
    import hashlib
    from .models import RealizationIllustratedCopy
    from .realization_paper import print_paper_specimen,COPY_TEMPLATES
    from .stamp_assets import pdf_assets,KINDS
    from .pdf import protected
    def snap(org):
        c=RealizationIllustratedCopy.objects.filter(paper__document_id=doc_id,paper__document__organization=org,paper__document__status="prepared").select_related("paper__document","stamp","signature").first()
        if not c:raise Reject("not_found",404)
        if c.paper.template not in COPY_TEMPLATES:raise Reject("unsupported_template",409)
        from .print_layout_render import COPY_RENDERERS,frozen_layout
        form="upd2-copy" if c.paper.document.kind=="upd2" else "act-copy"
        frozen=None
        if c.template==COPY_RENDERERS[form]:
            if not hasattr(c,"layout_snapshot") or c.layout_snapshot.renderer!=c.template:raise Reject("print_layout_state_invalid",409)
            f=c.layout_snapshot
            frozen={"payload":frozen_layout(f.layout,org,form),"extra_page":f.extra_page}
        elif c.template!=COPY_TEMPLATES[c.paper.template] or hasattr(c,"layout_snapshot"):raise Reject("unsupported_template",409)
        selected={k:getattr(c,k) for k in KINDS if getattr(c,k)}
        if not selected or any(a.kind!=k or a.organization_id!=org.id for k,a in selected.items()):raise Reject("invalid_print_assets",409)
        return {"data":paper_snapshot(c.paper.document,c.paper.template),"digest":c.digest,"images":pdf_assets(selected),"layout":frozen}
    def render(s):
        if s["layout"]:
            from .print_layout_render import render_copy
            pdf=render_copy(s["data"],s["images"],s["layout"]["payload"],s["layout"]["extra_page"])
        else:pdf=print_paper_specimen(s["data"],activated=True,illustrations=s["images"])
        if hashlib.sha256(pdf).hexdigest()!=s["digest"]:raise Reject("paper_reproducibility_failed",409)
        return pdf
    return protected(request,org_id,snap,render,lambda s:f"realization-copy-{s['data']['kind']}-{day(s['data']['date']).year}-{s['data']['number']}.pdf",roles=("owner","editor"))
