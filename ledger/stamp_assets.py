"""Private normalized print images; these are not electronic signatures."""
import base64,binascii,hashlib
from io import BytesIO
from PIL import Image,ImageOps,UnidentifiedImageError
from django.views.decorators.http import require_http_methods
from .finance import Reject,mutation,uuid
from .models import PrintAsset,OrganizationProfile
from .records import snapshot_response

KINDS=("stamp","signature")
MAX_SOURCE=80*1024 # JSON base64 fits the 128 KiB request bound.
MAX_NORMALIZED=256*1024
MAX_PIXELS=4_000_000
MAX_VERSIONS=200

def normalize(mime,encoded):
    if mime not in ("image/png","image/jpeg") or type(encoded)!=str or len(encoded)>((MAX_SOURCE+2)//3)*4:
        raise Reject("invalid_print_image")
    try:
        raw=base64.b64decode(encoded,validate=True)
        if not raw or len(raw)>MAX_SOURCE:raise Reject("invalid_print_image")
        with Image.open(BytesIO(raw),formats=["PNG","JPEG"]) as image:
            if image.format!=("PNG" if mime=="image/png" else "JPEG") or image.width*image.height>MAX_PIXELS or getattr(image,"n_frames",1)!=1:raise Reject("invalid_print_image")
            image.verify()
        with Image.open(BytesIO(raw),formats=["PNG","JPEG"]) as image:
            image=ImageOps.exif_transpose(image).convert("RGBA")
            image.thumbnail((600,600),Image.Resampling.LANCZOS)
            clean=Image.new("RGBA",image.size)
            clean.paste(image)
            output=BytesIO();clean.save(output,format="PNG",optimize=True)
    except (ValueError,TypeError,binascii.Error,OSError,UnidentifiedImageError,Image.DecompressionBombError):
        raise Reject("invalid_print_image")
    data=output.getvalue()
    if len(data)>MAX_NORMALIZED:raise Reject("print_image_too_large")
    return data

def live_profile(org):
    if not OrganizationProfile.objects.filter(organization=org,demo=False).exists():
        raise Reject("print_images_require_live_profile",409)

def save(org,data):
    kind=data["kind"]
    if kind not in KINDS:raise Reject("invalid_print_image")
    live_profile(org)
    if data["image"] is None:
        if data["mime"] is not None:raise Reject("invalid_print_image")
        PrintAsset.objects.filter(organization=org,kind=kind,active=True).update(active=False)
        return {"kind":kind,"asset":None}
    png=normalize(data["mime"],data["image"])
    digest=hashlib.sha256(png).hexdigest()
    prior=PrintAsset.objects.filter(organization=org,kind=kind,digest=digest).first()
    if not prior and PrintAsset.objects.filter(organization=org).count()>=MAX_VERSIONS:
        raise Reject("print_image_version_limit",409)
    PrintAsset.objects.filter(organization=org,kind=kind,active=True).exclude(id=prior.id if prior else None).update(active=False)
    if prior:
        if not prior.active:
            prior.active=True;prior.save(update_fields=["active"])
        asset=prior
    else:
        asset=PrintAsset.objects.create(organization=org,kind=kind,digest=digest,png=png)
    return {"kind":kind,"asset":str(asset.id)}

@require_http_methods(["GET","POST"])
def assets(request,org_id):
    if request.method=="POST":
        return mutation(request,org_id,"print-assets",["kind","mime","image"],save,roles=("owner",))
    return snapshot_response(request,org_id,lambda org:{"assets":{a.kind:str(a.id) for a in PrintAsset.objects.filter(organization=org,active=True).only("kind","id")}})

def resolve(org,selection):
    if type(selection)!=dict or set(selection)-set(KINDS):raise Reject("invalid_print_assets")
    if not selection:return {}
    live_profile(org)
    result={}
    for kind,ref in selection.items():
        asset=PrintAsset.objects.filter(organization=org,kind=kind,id=uuid(ref),active=True).first()
        if not asset:raise Reject("print_asset_not_available",409)
        result[kind]=asset
    return result

def pdf_assets(assets):
    return {kind:bytes(a.png) for kind,a in assets.items()}
