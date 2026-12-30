"""Private organization/party/catalog records. Checksums only, not bank verification."""
import re
from django.db import transaction, OperationalError
from django.views.decorators.http import require_http_methods, require_GET
from .models import InvoiceDraft,OrganizationProfile,PartyDetails,Party,CatalogItem,Invoice,Movement,InvoiceSnapshot
from .finance import Reject, integer, string, uuid, VAT, MAX, member, mutation
from .views import reply

SELLER_KEYS={"name","inn","kpp","address","bank","bic","acc","corr","vat","days","sign"}
BUYER_KEYS={"name","inn","kpp","address","phone","email","contract"}

def valid_inn(v):
    if not re.fullmatch(r"[0-9]{10}|[0-9]{12}",v) or not any(c!="0" for c in v):return False
    def match(weights):
        return sum(k*int(v[j]) for j,k in enumerate(weights))%11%10==int(v[len(weights)])
    return match([2,4,10,3,5,9,4,6,8]) if len(v)==10 else match([7,2,4,10,3,5,9,4,6,8]) and match([3,7,2,4,10,3,5,9,4,6,8])
def account_valid(bic,acc,corr=False):
    if not re.fullmatch(r"[0-9]{20}",acc) or not any(c!="0" for c in acc):return False
    prefix="0"+bic[4:6] if corr else bic[-3:]
    return sum(int(c)*[7,1,3][j%3] for j,c in enumerate(prefix+acc))%10==0
def seller(data,demo):
    if type(data)!=dict or set(data)!=SELLER_KEYS or type(demo)!=bool:raise Reject("invalid_profile")
    r={k:string(data[k],size,empty) for k,size,empty in [
        ("name",150,False),("inn",12,demo),("kpp",9,True),("address",190,True),("bank",110,demo),
        ("bic",9,demo),("acc",20,demo),("corr",20,demo),("sign",90,True)]}
    if any(c in r["name"]+r["bank"] for c in "|="):raise Reject("invalid_profile")
    if type(data["vat"])!=str or data["vat"] not in VAT:raise Reject("invalid_vat")
    r["vat"]=data["vat"];r["days"]=integer(data["days"],0,365)
    if not demo:
        if not valid_inn(r["inn"]):raise Reject("invalid_inn")
        if (len(r["inn"])==10 or r["kpp"]) and not re.fullmatch(r"[0-9]{9}",r["kpp"]):raise Reject("invalid_kpp")
        if not re.fullmatch(r"[0-9]{9}",r["bic"]) or r["bic"]=="000000000":raise Reject("invalid_bic")
        if not account_valid(r["bic"],r["acc"]):raise Reject("invalid_account")
        if not account_valid(r["bic"],r["corr"],True):raise Reject("invalid_corr_account")
    else:
        # Demo cannot store or emit actual bank details.
        if any(r[k] and set(r[k])!={"0"} for k in ("inn","kpp","bic","acc","corr")):raise Reject("demo_bank_fields_must_be_empty")
    return r
def buyer(data,demo):
    if type(data)!=dict or set(data)!=BUYER_KEYS:raise Reject("invalid_buyer")
    r={k:string(data[k],size,empty) for k,size,empty in [
        ("name",150,False),("inn",12,True),("kpp",9,True),("address",190,True),("phone",50,True),("email",120,True),("contract",130,True)]}
    if r["inn"] and (not re.fullmatch(r"[0-9]{10}|[0-9]{12}",r["inn"]) or (not demo and not valid_inn(r["inn"]))):raise Reject("invalid_inn")
    if r["kpp"] and not re.fullmatch(r"[0-9]{9}",r["kpp"]):raise Reject("invalid_kpp")
    return r
REALIZATION_DEFAULT_KEYS={"seller_position":90,"seller_name":90,"seller_authority":190}
def realization_defaults(profile):
    return {k:getattr(profile,"realization_"+k,"") if profile else "" for k in REALIZATION_DEFAULT_KEYS}
def validate_realization_defaults(data):
    if type(data)!=dict or set(data)!=set(REALIZATION_DEFAULT_KEYS):raise Reject("invalid_realization_defaults")
    clean={k:string(data[k],limit,True) for k,limit in REALIZATION_DEFAULT_KEYS.items()}
    if any(clean.values()) and not (clean["seller_position"] and clean["seller_name"]):raise Reject("invalid_realization_defaults")
    return {"realization_"+k:v for k,v in clean.items()}
def profile_action(org,data):
    r=seller(data["profile"],data["demo"])
    defaults=validate_realization_defaults(data["realization_defaults"]) if "realization_defaults" in data else {}
    existing=OrganizationProfile.objects.filter(organization=org).first()
    if existing and existing.demo!=data["demo"]:raise Reject("separate_demo_organization_required",409)
    if not existing and not data["demo"] and (Invoice.objects.filter(organization=org).exists() or InvoiceDraft.objects.filter(organization=org).exists() or Movement.objects.filter(party__organization=org).exists()):raise Reject("legacy_financial_data_requires_review",409)
    profile,_=OrganizationProfile.objects.update_or_create(organization=org,defaults={"data":r,"demo":data["demo"],**defaults})
    org.name=r["name"];org.save(update_fields=["name"])
    return {"profile":profile.data,"demo":profile.demo,"realization_defaults":realization_defaults(profile)}
def _insert_new_buyer(org,r):
    """Persistence only; caller validates fields, org scope and duplicate key
    under the application's IMMEDIATE transaction before invoking this helper."""
    p=Party.objects.create(organization=org,name=r["name"])
    PartyDetails.objects.create(party=p,data=r)
    return {"id":str(p.id),"name":p.name,"details":r,"archived":p.archived}

def save_buyer(org,data):
    existing_profile=OrganizationProfile.objects.filter(organization=org).first()
    r=buyer(data["details"],bool(existing_profile and existing_profile.demo))
    p=None
    if data["party"] is not None:
        p=Party.objects.filter(organization=org,id=uuid(data["party"])).first()
        if not p:raise Reject("not_found",404)
    if r["inn"]:
        q=PartyDetails.objects.filter(party__organization=org,data__inn=r["inn"],data__kpp=r["kpp"])
        if p:q=q.exclude(party=p)
        if q.exists():raise Reject("duplicate_buyer",409)
    if p:
        p.name=r["name"];p.save(update_fields=["name"])
        PartyDetails.objects.update_or_create(party=p,defaults={"data":r})
        return {"id":str(p.id),"name":p.name,"details":r,"archived":p.archived}
    return _insert_new_buyer(org,r)
def save_item(org,data):
    item=None
    if data["item"] is not None:
        item=CatalogItem.objects.filter(id=uuid(data["item"]),organization=org).first()
        if not item:raise Reject("not_found",404)
    d=data["details"]
    if type(d)!=dict or set(d)!={"name","unit","price","code","kind"}:raise Reject("invalid_item")
    r={"name":string(d["name"],190),"unit":string(d["unit"],12),"price":integer(d["price"],0,MAX),"code":string(d["code"],30,True),"kind":string(d["kind"],8)}
    if r["kind"] not in ("goods","service"):raise Reject("invalid_item")
    if r["code"]:
        q=CatalogItem.objects.filter(organization=org,code=r["code"])
        if item:q=q.exclude(id=item.id)
        if q.exists():raise Reject("duplicate_code",409)
    if item:
        for k,v in r.items():setattr(item,k,v)
        item.save(update_fields=list(r))
    else:item=CatalogItem.objects.create(organization=org,**r)
    return {"id":str(item.id),**r,"archived":item.archived}
def read_snapshot(org,party):
    profile=OrganizationProfile.objects.filter(organization=org).first()
    if not profile:raise Reject("seller_profile_required",409)
    p=PartyDetails.objects.filter(party=party).first()
    # An unfilled counterparty may be used for demo only.
    if not p and not profile.demo:raise Reject("buyer_details_required",409)
    b=p.data if p else {k:"" for k in BUYER_KEYS}
    b=dict(b,name=party.name)
    return seller(profile.data,profile.demo),buyer(b,profile.demo),profile.demo

def snapshot_response(request,org_id,fn,*,fresh_issue=False):
    if not request.user.is_authenticated:return reply({"error":"authentication_required"},401)
    try:
        with transaction.atomic():
            if fresh_issue:
                from .finance import fresh_issue_actor
                fresh_issue_actor(request)
            org=member(request,org_id)
            if not org:return reply({"error":"not_found"},404)
            return reply(dict(fn(org),revision=org.revision))
    except Reject as e:return reply({"error":e.error},e.status)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)

def active_print_assets(org):
    from .models import PrintAsset
    return {a.kind:str(a.id) for a in PrintAsset.objects.filter(organization=org,active=True).only("kind","id")}

@require_http_methods(["GET","POST"])
def profile(request,org_id):
    if request.method=="POST":return mutation(request,org_id,"profile",["profile","demo"],profile_action,roles=("owner",),optional=("realization_defaults",))
    def read(org):
        p=OrganizationProfile.objects.filter(organization=org).first()
        return {"profile":p.data if p else None,"demo":p.demo if p else None,"print_assets":active_print_assets(org),"realization_defaults":realization_defaults(p)}
    return snapshot_response(request,org_id,read)
@require_http_methods(["GET","POST"])
def buyers(request,org_id):
    if request.method=="POST":return mutation(request,org_id,"buyer",["party","details"],save_buyer)
    def read(org):
        qs=Party.objects.filter(organization=org).order_by("name","id").select_related("partydetails")
        query=string(request.GET.get("q",""),150,True)
        if query:
            from .dashboard import folded_field
            qs=qs.annotate(search_name=folded_field('name')).filter(search_name__contains=query.casefold())
        selected=request.GET.get("selected")
        if selected:qs=qs.filter(id=uuid(selected))
        page=page_param(request)
        return {"count":qs.count(),"page":page,"print_assets":active_print_assets(org),"rows":[{"id":str(p.id),"name":p.name,"details":p.partydetails.data if hasattr(p,"partydetails") else None,"archived":p.archived} for p in qs[(page-1)*100:page*100]]}
    return snapshot_response(request,org_id,read)
def page_param(request):
    try:return integer(int(request.GET.get("page","1")),1,100000)
    except (ValueError,TypeError):raise Reject("invalid_page")
@require_http_methods(["GET","POST"])
def catalog(request,org_id):
    if request.method=="POST":return mutation(request,org_id,"catalog",["item","details"],save_item)
    def read(org):
        qs=CatalogItem.objects.filter(organization=org).order_by("name","id")
        active=request.GET.get("active","")
        if active not in ("","1"):raise Reject("invalid_archive_state")
        if active=="1":qs=qs.filter(archived=False)
        kind=request.GET.get("kind","")
        if kind not in ("","goods","service"):raise Reject("invalid_catalog_kind")
        if kind:qs=qs.filter(kind=kind)
        query=string(request.GET.get("q",""),150,True)
        if query:
            from django.db.models import Q
            from .dashboard import folded_field
            qs=qs.annotate(search_name=folded_field('name'),search_code=folded_field('code')).filter(Q(search_name__contains=query.casefold())|Q(search_code__contains=query.casefold()))
        page=page_param(request)
        return {"count":qs.count(),"page":page,"rows":list(qs[(page-1)*100:page*100].values("id","name","unit","price","code","kind","archived"))}
    return snapshot_response(request,org_id,read)

def archive_record(model,id_field,org,data):
    if type(data["archived"])!=bool:raise Reject("invalid_archive_state")
    item=model.objects.filter(organization=org,id=uuid(data[id_field])).first()
    if not item:raise Reject("not_found",404)
    item.archived=data["archived"];item.save(update_fields=["archived"])
    return {"id":str(item.id),"archived":item.archived}
@require_http_methods(["POST"])
def archive_party(request,org_id):
    return mutation(request,org_id,"buyer_archive",["party","archived"],lambda org,data:archive_record(Party,"party",org,data))
@require_http_methods(["POST"])
def archive_catalog(request,org_id):
    return mutation(request,org_id,"catalog_archive",["item","archived"],lambda org,data:archive_record(CatalogItem,"item",org,data))
