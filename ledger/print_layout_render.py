"""Experimental actual rendering; not wired into document issue or download APIs."""
from .finance import Reject
from .print_layout import canonical
from .classic_invoice import invoice
from .pdf import money,qty,date_words,amount_words,fmt_date

def inspect_invoice(d,payload):
    # The current invoice renderer dynamically incorporates payments. Plan for
    # both the unpaid and partially paid layouts to avoid painting over future
    # payment totals; void bypasses graphics in the render.
    data=canonical("invoice",payload)
    states=[dict(d,status="issued",paid=0),dict(d,status="issued",paid=1 if d["total"]>1 else d["total"]),dict(d,status="issued",paid=d["total"])]
    plans=[]
    for state in states:
        plan={}
        invoice(state,money,qty,date_words,amount_words,fmt_date,custom={"payload":data},plan=plan)
        plans.append(plan)
    return {"extra_page":any(x["extra_required"] for x in plans),"pages_by_payment_state":[x["pages"] for x in plans]}

def render_invoice(d,payload,extra_page):
    return invoice(d,money,qty,date_words,amount_words,fmt_date,custom={"payload":canonical("invoice",payload),"extra_page":extra_page})

def inspect_copy(d,images,payload):
    from .realization_paper import print_paper_specimen
    form="upd2-copy" if d["kind"]=="upd2" else "act-copy"
    data=canonical(form,payload)
    plan={}
    print_paper_specimen(d,activated=True,illustrations=images,custom={"payload":data},plan=plan)
    return {"extra_page":plan["extra_required"],"pages":plan["pages"]}

def render_copy(d,images,payload,extra_page):
    from .realization_paper import print_paper_specimen
    form="upd2-copy" if d["kind"]=="upd2" else "act-copy"
    return print_paper_specimen(d,activated=True,illustrations=images,custom={"payload":canonical(form,payload),"extra_page":extra_page})

# Explicit choice: preview digest includes complete normalized document and asset
# digests, no secret token. Recompute at issuance under existing mutation lock.
INVOICE_RENDERER="invoice-v4-custom"
COPY_RENDERERS={"act-copy":"realization-copy-v3-custom","upd2-copy":"realization-copy-v4-custom"}

def resolve_layout(org,form,layout_id):
    from .finance import uuid
    from .stamp_models import PrintLayoutVersion
    from .print_layout import geometry,layout_digest
    v=PrintLayoutVersion.objects.filter(organization=org,form=form,id=uuid(layout_id),active=True).first()
    if not v:raise Reject("print_layout_not_available",409)
    if v.geometry!=geometry(form)[0] or v.digest!=layout_digest(form,v.payload):
        raise Reject("print_layout_state_invalid",409)
    return v

def frozen_layout(v,org,form):
    from .print_layout import geometry,layout_digest
    if v.organization_id!=org.id or v.form!=form or v.geometry!=geometry(form)[0] or v.digest!=layout_digest(form,v.payload):
        raise Reject("print_layout_state_invalid",409)
    return canonical(form,v.payload)

def preview_choice(form,doc,assets,layout):
    import json,hashlib
    from .stamp_assets import pdf_assets
    clean={k:v for k,v in doc.items() if k!="print_assets"}
    imgs=pdf_assets(assets)
    plan=inspect_invoice(doc|{"print_assets":imgs},layout.payload) if form=="invoice" else inspect_copy(doc,imgs,layout.payload)
    binding={"form":form,"layout":str(layout.id),"geometry":layout.geometry,"layout_digest":layout.digest,"assets":{k:[str(v.id),v.digest] for k,v in assets.items()},"document":clean,"plan":plan}
    token=hashlib.sha256(json.dumps(binding,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=str).encode()).hexdigest()
    return {"layout":str(layout.id),"token":token,**plan}

def confirm_choice(org,form,doc,assets,selection):
    if type(selection)!=dict or set(selection)!={"layout","token","extra_page"} or type(selection.get("extra_page"))!=bool or type(selection.get("token"))!=str:
        raise Reject("invalid_print_layout")
    layout=resolve_layout(org,form,selection["layout"])
    plan=preview_choice(form,doc,assets,layout)
    if plan["token"]!=selection["token"] or plan["extra_page"]!=selection["extra_page"]:
        raise Reject("print_layout_preflight_required",409)
    return layout,plan["extra_page"]
