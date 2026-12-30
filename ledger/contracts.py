"""Private, party-scoped directory. No accounting or document rewrite."""
from django.views.decorators.http import require_http_methods
from .models import Party,PartyContract
from .finance import Reject,day,mutation,string,uuid
from .records import snapshot_response,page_param

def printable(number,date,name):
    label="б/н" if number.casefold()=="б/н" else "№ "+number
    value=f"{label} от {date.day:02d}.{date.month:02d}.{date.year:04d} · {name}"
    # Fail before saving; the same text must fit the invoice and statement.
    text=string(value,180)
    from .pdf import statement_movement_reference
    statement_movement_reference("",text)
    return text

def as_row(c):
    return {"id":str(c.id),"number":c.number,"date":c.date.isoformat(),"name":c.name,
            "archived":c.archived,"preferred":c.preferred,"text":printable(c.number,c.date,c.name)}

def scoped_party(org,party_id,*,active=False):
    qs=Party.objects.filter(organization=org,id=party_id)
    if active:qs=qs.filter(archived=False)
    p=qs.first()
    if not p:raise Reject("not_found",404)
    return p

def save_contract(org,party_id,payload):
    party=scoped_party(org,party_id,active=True)
    data=payload["details"]
    if type(data)!=dict or set(data)!={"number","date","name","archived","preferred"}:raise Reject("invalid_contract")
    n=string(data["number"],60); d=day(data["date"]); name=string(data["name"],140)
    archived,preferred=data["archived"],data["preferred"]
    if type(archived)!=bool or type(preferred)!=bool or (archived and preferred):raise Reject("invalid_contract")
    printable(n,d,name)
    qs=PartyContract.objects.filter(party=party)
    current=None
    if payload["contract"] is not None:
        current=qs.filter(id=uuid(payload["contract"])).first()
        if not current:raise Reject("not_found",404)
    # Exact canonical display label is unique for this party, including archive.
    # Reject equivalent number spelling/case rather than accidentally duplicate.
    for item in qs.exclude(id=current.pk if current else None).filter(date=d).only("number","name"):
        if (item.number.casefold(),item.name.casefold())==(n.casefold(),name.casefold()):
            raise Reject("duplicate_contract",409)
    # Explicitly selecting a preferred entry transfers the single designation.
    # The existing IMMEDIATE revision-checked mutation serializes the switch.
    if preferred:qs.exclude(id=current.pk if current else None).filter(preferred=True).update(preferred=False)
    values=dict(number=n,date=d,name=name,archived=archived,preferred=preferred)
    if current:
        for k,v in values.items():setattr(current,k,v)
        current.save(update_fields=list(values))
    else:current=qs.create(party=party,**values)
    return as_row(current)

@require_http_methods(["GET","POST"])
def directory(request,org_id,party_id):
    if request.method=="POST":
        return mutation(request,org_id,"party-contract:"+str(party_id),["contract","details"],
                        lambda org,data:save_contract(org,party_id,data),roles=("owner","editor"))
    def read(org):
        party=scoped_party(org,party_id)
        active=request.GET.get("active","")
        if active not in ("","1"):raise Reject("invalid_archive_state")
        qs=PartyContract.objects.filter(party=party)
        if active=="1":
            qs=qs.filter(archived=False) if not party.archived else qs.none()
        qs=qs.order_by("archived","-preferred","-date","number","id")
        page=page_param(request)
        return {"party":str(party.pk),"archived":party.archived,"count":qs.count(),"page":page,
                "rows":[as_row(c) for c in qs[(page-1)*100:page*100]]}
    return snapshot_response(request,org_id,read,fresh_issue=True)

def resolve_invoice_contract(org,party,data):
    # Old/manual/issued drafts intentionally remain independent of live directory.
    text=string(data["contract"],180,True)
    if "contract_id" not in data:return text
    c=PartyContract.objects.filter(id=uuid(data["contract_id"]),party=party,
        party__organization=org,party__archived=False,archived=False).first()
    if not c:raise Reject("not_found",404)
    snapshot=printable(c.number,c.date,c.name)
    if text!=snapshot:raise Reject("contract_selection_conflict",409)
    return snapshot
