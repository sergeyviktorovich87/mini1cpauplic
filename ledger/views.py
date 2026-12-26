import hashlib, json
from uuid import UUID
from django.contrib.auth import authenticate, login, logout
from django.conf import settings
from django.db import transaction, OperationalError
from django.http import JsonResponse
from django.utils.crypto import salted_hmac
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods
from .models import Organization, Membership, Party, Operation
from .throttle import login_slot
from .permissions import access,member_org,effective_memberships,effective_workspace_memberships,platform_admin

def reply(data,status=200):
    response=JsonResponse(data,status=status)
    response["Cache-Control"]="private, no-store"
    response["Content-Length"]=str(len(response.content))
    return response

def body(request,keys,optional=()):
    if request.content_type != "application/json": raise ValueError()
    def unique(pairs):
        out={}
        for key,value in pairs:
            if key in out: raise ValueError()
            out[key]=value
        return out
    data=json.loads(request.body.decode("utf-8"),object_pairs_hook=unique)
    if type(data) != dict or not set(keys)<=set(data)<=set(keys)|set(optional): raise ValueError()
    return data

@ensure_csrf_cookie
@require_http_methods(["GET"])
def session(request):
    if not request.user.is_authenticated: return reply({"authenticated":False})
    # Non-authorizing local appearance partition, changes if a new DB/user reuses a numeric ID.
    appearance_scope=salted_hmac("mini1c.appearance.v1",f"{request.user.pk}:{request.user.date_joined.isoformat()}",algorithm="sha256").hexdigest()
    from .updates import update_admin
    workspaces=effective_workspace_memberships(request.user).select_related('workspace')
    return reply({'authenticated':True,'actor':str(request.user.pk),'appearance_scope':appearance_scope,'workspaces_enabled':settings.WORKSPACES_ENABLED,'platform_admin':platform_admin(request.user),'update_admin':update_admin(request.user),'workspaces':[{'id':str(m.workspace_id),'name':m.workspace.name,'role':m.role,'active':True,'can_manage':m.role=='owner' and m.workspace.owner_id==request.user.pk,'revision':m.workspace.revision} for m in workspaces],'organizations':[{'id':str(m.organization_id),'name':m.organization.name,'revision':m.organization.revision,'role':m.role,'workspace_id':str(m.organization.workspace_id) if m.organization.workspace_id else None} for m in effective_memberships(request.user).select_related('organization')]})

@require_http_methods(["POST"])
def sign_in(request):
    try:
        data=body(request,["username","password"])
        if any(type(data[k])!=str or len(data[k])>512 for k in data): raise ValueError()
        for value in data.values(): value.encode("utf-8")
    except (ValueError,TypeError,UnicodeError): return reply({"error":"invalid_input"},400)
    try:
        if not login_slot(data["username"],request.mini_client_ip):
            result=reply({"error":"login_throttled"},429)
            result["Retry-After"]="900"
            return result
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)
    user=authenticate(request,username=data["username"],password=data["password"])
    if user is None:return reply({"error":"invalid_credentials"},403)
    login(request,user)
    request.session.pop("mini_passkey_id",None)
    return reply({"authenticated":True})

@require_http_methods(["POST"])
def sign_out(request):
    logout(request)
    return reply({"authenticated":False})

@require_http_methods(["GET","POST"])
def parties(request,org_id):
    if not request.user.is_authenticated:return reply({"error":"authentication_required"},401)
    if request.method=="GET":
        # Snapshot read under transaction, so revision matches returned rows.
        try:
            with transaction.atomic():
                org=member_org(request.user,org_id)
                if not org:return reply({"error":"not_found"},404)
                return reply({"revision":org.revision,"parties":list(Party.objects.filter(organization=org,archived=False).order_by("id").values("id","name"))})
        except OperationalError as e:
            if "locked" not in str(e).lower():raise
            return reply({"error":"retry"},503)
    try:
        data=body(request,["expected_revision","name"])
        if type(data["expected_revision"]) is not int or not 0<=data["expected_revision"]<2**63-1:raise ValueError()
        if type(data["name"]) is not str:raise ValueError()
        name=data["name"].strip()
        if not 1<=len(name)<=180 or any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in name):raise ValueError()
        data["name"].encode("utf-8")
        key=UUID(request.headers["Idempotency-Key"])
        if key.version!=4:raise ValueError()
    except (ValueError,TypeError,UnicodeError,KeyError):return reply({"error":"invalid_input"},400)
    digest=hashlib.sha256(json.dumps(["POST","parties",str(org_id),data],sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
    try:
        with transaction.atomic():
            org=member_org(request.user,org_id)
            if not org:return reply({"error":"not_found"},404)
            if not access(request.user,org,["owner","editor"]):return reply({"error":"forbidden"},403)
            prior=Operation.objects.filter(organization=org,key=key).first()
            if prior:
                if prior.actor_id!=request.user.id or prior.request_hash!=digest:return reply({"error":"idempotency_conflict"},409)
                return reply(prior.result,200)
            if org.revision!=data["expected_revision"]:return reply({"error":"revision_conflict","revision":org.revision},409)
            party=Party.objects.create(organization=org,name=name)
            org.revision+=1; org.save(update_fields=["revision"])
            result={"id":str(party.id),"name":party.name,"revision":org.revision}
            Operation.objects.create(organization=org,key=key,actor=request.user,request_hash=digest,result=result)
            return reply(result,201)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)


@require_http_methods(["GET"])
def health(request):
    from django.db import connection
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1 FROM ledger_organization LIMIT 1");c.fetchone()
            c.execute("SELECT 1 FROM django_migrations WHERE app=%s AND name=%s",["ledger","0015_passkeyaccount_passkey_passkeychallenge"])
            if c.fetchone() is None:return reply({"status":"unavailable"},503)
            c.execute("SELECT 1 FROM django_migrations WHERE app=%s AND name=%s",["ledger","0022_party_registry_details"])
            if c.fetchone() is None:return reply({"status":"unavailable"},503)
    except Exception:return reply({"status":"unavailable"},503)
    return reply({"status":"ok","service":"Mini1C","version":"0.1.1-alpha21"})
