"""Experimental, not routed: version-one layout geometry and synthetic preview.

All persisted geometry uses tenths of a millimetre. A dedicated final graphics
sheet is the only supported render surface in this prototype: no drawing over
existing accounting content. The renderer-specific page scales are pinned.
"""
from io import BytesIO
import hashlib
import json
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from .finance import Reject

# x,y,w,h: printable seller-only area on final sheet. Title and footer excluded.
GEOMETRIES = {
    "invoice": ("invoice-layout-v1", (2100, 2970), (595.32, 841.92), (120, 1800, 1730, 750)),
    "act-copy": ("act-copy-layout-v1", (2100, 2970), A4, (120, 1400, 880, 1100)),
    "upd2-copy": ("upd2-copy-layout-v1", (2970, 2100), landscape(A4), (120, 1000, 1300, 800)),
}
DEFAULTS = {
    "invoice": {"signature": {"x":720,"y":2020,"w":480,"h":140}, "stamp":{"x":1300,"y":1950,"w":420,"h":420}},
    "act-copy": {"signature":{"x":180,"y":2200,"w":480,"h":140}, "stamp":{"x":180,"y":1500,"w":420,"h":420}},
    "upd2-copy": {"signature":{"x":180,"y":1480,"w":480,"h":140}, "stamp":{"x":800,"y":1100,"w":420,"h":420}},
}
KINDS = ("signature", "stamp")
TITLE = {"invoice":"Счёт", "act-copy":"Акт", "upd2-copy":"УПД-2"}

def geometry(form):
    if type(form) is not str or form not in GEOMETRIES:
        raise Reject("invalid_print_layout_form")
    return GEOMETRIES[form]

def _intersects(a,b):
    return not (a[0]+a[2]<=b[0] or b[0]+b[2]<=a[0] or a[1]+a[3]<=b[1] or b[1]+b[3]<=a[1])

def canonical(form, payload):
    """Reject implicit coalescing, bool/float and off-sheet/overlap geometry."""
    _, _, _, (rx,ry,rw,rh) = geometry(form)
    if type(payload) is not dict or set(payload) != set(KINDS):
        raise Reject("invalid_print_layout")
    result = {}
    boxes = []
    for kind in KINDS:
        rect = payload[kind]
        if type(rect) is not dict or set(rect) != {"x","y","w","h"} or any(type(v) is not int for v in rect.values()):
            raise Reject("invalid_print_layout")
        x,y,w,h = (rect[k] for k in ("x","y","w","h"))
        if min(w,h)<50 or x<rx or y<ry or x+w>rx+rw or y+h>ry+rh:
            raise Reject("print_layout_outside_region")
        boxes.append((x,y,w,h))
        result[kind] = {"x":x,"y":y,"w":w,"h":h}
    if _intersects(*boxes):
        raise Reject("print_layout_overlap")
    return result

def default_layout(form):
    geometry(form)
    return canonical(form, DEFAULTS[form])

def layout_digest(form,payload):
    g=geometry(form)
    raw=json.dumps({"form":form,"geometry":g[0],"rectangles":canonical(form,payload)},sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
    return hashlib.sha256(raw).hexdigest()

def placement(form,payload,kind,imgsize):
    """Return x,y,width,height in PDF points, with centred aspect preservation."""
    _, (pw,ph), (W,H), _=geometry(form)
    data=canonical(form,payload)
    if kind not in KINDS or len(imgsize)!=2 or any(type(v) is not int or v<=0 for v in imgsize):
        raise Reject("invalid_print_image")
    r=data[kind]; x=r["x"]*W/pw; y=r["y"]*H/ph; bw=r["w"]*W/pw; bh=r["h"]*H/ph
    scale=min(bw/imgsize[0],bh/imgsize[1])
    w,h=imgsize[0]*scale,imgsize[1]*scale
    return (x+(bw-w)/2,H-y-bh+(bh-h)/2,w,h)

def sample_png(kind):
    wh=(240,240) if kind=="stamp" else (384,112)
    im=Image.new("RGBA",wh,(255,255,255,0)); d=ImageDraw.Draw(im)
    if kind=="stamp":
        d.ellipse((6,6,234,234),outline="#40669a",width=6)
        d.ellipse((24,24,216,216),outline="#40669a",width=4)
        d.line((60,180,180,60),fill="#40669a",width=5)
    else:
        d.line((15,95,85,15,145,92,205,20,280,95,369,15),fill="#40669a",width=5)
    out=BytesIO(); im.save(out,format="PNG");return out.getvalue()

def preview_pdf(form,payload):
    """Explicit synthetic, one-sheet view; no database, numbering or actual assets."""
    from .pdf import REG,BOLD
    _, (pw,ph), (W,H), (rx,ry,rw,rh)=geometry(form)
    data=canonical(form,payload); out=BytesIO()
    c=Canvas(out,pagesize=(W,H),invariant=1)
    c.setTitle("Образец конструктора"); c.setFont(BOLD,14)
    c.drawString(34,H-36,TITLE[form]+" · образец расположения")
    c.setFont(REG,10);c.drawString(34,H-55,"ОБРАЗЕЦ · НЕ ДЛЯ ОПЛАТЫ · НЕ ПОДПИСАН")
    c.setFont(REG,9);c.drawString(34,H-74,"Отдельный графический лист; обязательные поля документа не изменяются.")
    c.setStrokeColorRGB(.5,.6,.7); c.setDash(4,3)
    c.rect(rx*W/pw,H-(ry+rh)*H/ph,rw*W/pw,rh*H/ph,stroke=1,fill=0)
    c.setDash()
    for kind in KINDS:
        r=data[kind]
        reader=ImageReader(BytesIO(sample_png(kind)))
        c.drawImage(reader,*placement(form,data,kind,reader.getSize()),mask="auto")
        c.setStrokeColorRGB(.18,.36,.65)
        c.rect(r["x"]*W/pw,H-(r["y"]+r["h"])*H/ph,r["w"]*W/pw,r["h"]*H/ph,stroke=1,fill=0)
    c.setFont(REG,9); c.drawString(34,24,"Графические образцы, не электронные подписи.")
    c.showPage();c.save();return out.getvalue()

def activate_version(org, actor, form, payload):
    """Prototype service, not an API. Future route must also bind fresh session,
    revision and idempotency in its existing mutation transaction."""
    from django.db import transaction
    from .permissions import access
    from .stamp_assets import live_profile
    from .stamp_models import PrintLayoutVersion
    data=canonical(form,payload); digest=layout_digest(form,data); version=geometry(form)[0]
    with transaction.atomic():
        if not access(actor,org,("owner",)):
            raise Reject("forbidden",403)
        live_profile(org)
        versions=PrintLayoutVersion.objects.filter(organization=org,form=form)
        old=versions.filter(digest=digest).first()
        if old is not None and (old.geometry!=version or old.payload!=data):
            raise Reject("print_layout_state_invalid",409)
        if old is None:
            # One slot is reserved for the canonical reset version until saved.
            reset_digest=layout_digest(form,default_layout(form))
            limit=200 if digest==reset_digest or versions.filter(digest=reset_digest).exists() else 199
            if versions.count()>=limit:raise Reject("print_layout_version_limit",409)
        versions.filter(active=True).exclude(id=old.id if old else None).update(active=False)
        if old is not None:
            if not old.active:
                old.active=True;old.save(update_fields=["active"])
            return old
        return versions.create(organization=org,form=form,created_by=actor,geometry=version,payload=data,digest=digest,active=True)

def reset_version(org,actor,form):
    return activate_version(org,actor,form,default_layout(form))

def graphic_top(form,payload,images):
    """Top of all chosen graphics in PDF points from the top of the page."""
    _,(_,ph),(_,H),_=geometry(form);data=canonical(form,payload)
    if type(images) is not dict or not images or set(images)-set(KINDS):raise Reject("invalid_print_assets")
    return min(data[k]["y"]*H/ph for k in images)

def needs_extra_page(form,payload,images,body_top_bottom):
    """Measured bottom of the last-page mandatory content, top-down in points.
    Require 8pt clearance. Unknown/invalid layout never guesses."""
    import math
    _,_,(_,H),_=geometry(form)
    if not isinstance(body_top_bottom,(int,float)) or not math.isfinite(body_top_bottom) or not 0<=body_top_bottom<=H:
        raise Reject("print_layout_body_geometry",409)
    return graphic_top(form,payload,images)<body_top_bottom+8

def draw_graphics(c,form,payload,images):
    """Draw only inside validated reserved rectangle, no clipping/stretching."""
    data=canonical(form,payload)
    graphic_top(form,data,images)
    for k in KINDS:
        if k not in images:continue
        reader=ImageReader(BytesIO(images[k]))
        c.drawImage(reader,*placement(form,data,k,reader.getSize()),mask="auto")
