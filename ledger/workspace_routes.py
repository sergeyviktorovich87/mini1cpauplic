"""Account management routes: no financial records or cross-workspace grants.

All permission checks and mutations occur inside one transaction. Explicit actor
binding prevents a stale page from acting after the browser switched accounts.
Invite tokens are high-entropy capabilities, exchanged only in JSON POST bodies.
"""
from datetime import timedelta
import hashlib
import hmac
import re
import secrets
import unicodedata
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.contrib.auth import get_user_model, login, SESSION_KEY, BACKEND_SESSION_KEY, HASH_SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from django.utils.crypto import constant_time_compare
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError, OperationalError
from django.db.models import Count
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from .models import Organization, Membership, Workspace, WorkspaceMembership, Passkey, LoginWindow
from .workspace_invite_model import WorkspaceInvite, WorkspaceOrganizationOperation
from .permissions import effective_workspace_memberships, platform_admin, workspace_owner
from .finance import Reject, string, uuid
from .views import body, reply

MAX_GRANTS = 100
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}\Z")
TOKEN_TTL = timedelta(hours=24)
# Endpoint-specific 15-minute budgets. Global checked first bounds row growth
# even across rotating client IPs; per-token only for ever-issued capabilities.
INVITE_RATE_LIMITS = {"preview": (300,60,30), "accept": (120,20,8)}
INVITE_WINDOW = timedelta(minutes=15)

def rate_key(action, scope, value):
    message=("mini1c.workspace.invite.rate.v1:"+action+":"+scope+":"+value).encode("utf-8")
    return hmac.new(settings.SECRET_KEY.encode(),message,hashlib.sha256).hexdigest()

def invite_slot(request, action, token):
    """Commit this budget independently, even if subsequent acceptance rolls back."""
    now=timezone.now()
    global_limit,ip_limit,token_limit=INVITE_RATE_LIMITS[action]
    def bucket(scope,value):
        key=rate_key(action,scope,value)
        row,_=LoginWindow.objects.get_or_create(fingerprint=key,defaults={"window_start":now,"attempts":0})
        return row
    def increment(row):
        row.attempts+=1;row.save(update_fields=["attempts"])
    with transaction.atomic():
        LoginWindow.objects.filter(window_start__lte=now-INVITE_WINDOW).delete()
        # Check global capacity before allocating any new IP bucket. A client
        # already blocked by its individual IP cap cannot drain the global cap.
        global_row=bucket("global","all")
        if global_row.attempts>=global_limit:return False
        ip=getattr(request,"mini_client_ip",None) or "local"
        ip_row=bucket("ip",str(ip))
        if ip_row.attempts>=ip_limit:return False
        increment(global_row);increment(ip_row)
        if type(token)==str and TOKEN_RE.fullmatch(token):
            digest=token_digest(token)
            # Never allocate rows for arbitrary unknown or malformed capabilities.
            if WorkspaceInvite.objects.filter(digest=digest).exists():
                token_row=bucket("token",digest)
                if token_row.attempts>=token_limit:return False
                increment(token_row)
        return True

def preflight_public_invite(request,action):
    try:
        data=body(request,["token"],[] if action=="preview" else ["username","password","workspace_name"])
    except (ValueError,TypeError,UnicodeError):
        data=None
    if not invite_slot(request,action,data.get("token") if data else None):
        raise Reject("invite_throttled",429)
    if data is None:raise Reject("invalid_input")
    request.workspace_invitation_data=data
    if action=="accept":
        # Fast reject invalid/expired/revoked or unauthorized capability before expensive hashing.
        i=get_invite(data["token"])
        acceptance_scope(i,data)
        if not request.user.is_authenticated:
            request.workspace_invitation_candidate=prepare_registration(data)


def fresh_actor(request):
    """Check current server session, including revocation, under the write lock."""
    previous=request.user
    key=request.session.session_key
    if not key:
        raise Reject("authentication_required",401)
    fresh=SessionStore(session_key=key).load()
    if fresh.get(SESSION_KEY)!=str(previous.pk) or fresh.get(BACKEND_SESSION_KEY)!="django.contrib.auth.backends.ModelBackend":
        raise Reject("authentication_required",401)
    user=get_user_model().objects.filter(pk=previous.pk,is_active=True).first()
    digest=fresh.get(HASH_SESSION_KEY)
    if not user or not isinstance(digest,str) or not constant_time_compare(digest,user.get_session_auth_hash()):
        raise Reject("authentication_required",401)
    marker=fresh.get("mini_passkey_id")
    if marker!=request.session.get("mini_passkey_id"):
        raise Reject("authentication_required",401)
    if marker is not None:
        try:
            valid=Passkey.objects.filter(id=UUID(marker),account__user=user,revoked=False).exists()
        except (ValueError,TypeError,AttributeError):
            valid=False
        if not valid:
            raise Reject("passkey_revoked",401)
    request.user=user

def guard(*methods, public=False, invite_action=None):
    """No actor means no authenticated mutation, even when middleware is bypassed."""
    def decorate(fn):
        @require_http_methods(methods)
        @ensure_csrf_cookie
        @wraps(fn)
        def view(request, *args, **kwargs):
            if not getattr(settings, "WORKSPACES_ENABLED", False):
                return reply({"error": "workspace_disabled"}, 503)
            try:
                # Not inside the action transaction: failed operations still consume budget,
                # and the expensive new-user PBKDF2 never holds the global SQLite writer.
                if invite_action:
                    preflight_public_invite(request,invite_action)
                with transaction.atomic():
                    if request.user.is_authenticated:
                        actor = request.headers.get("X-Mini-Actor")
                        if actor is not None and actor != str(request.user.pk):
                            raise Reject("account_changed", 401)
                        if request.method == "POST" and actor != str(request.user.pk):
                            raise Reject("account_changed", 401)
                        # Re-read identity and session under the same DB transaction as the action.
                        fresh_actor(request)
                    elif not public:
                        raise Reject("authentication_required", 401)
                    return fn(request, *args, **kwargs)
            except Reject as e:
                r=reply({"error": e.error}, e.status)
                if e.status==429:r["Retry-After"]="900"
                return r
            except (TypeError, ValueError, UnicodeError):
                return reply({"error": "invalid_input"}, 400)
            except IntegrityError:
                return reply({"error": "workspace_conflict"}, 409)
            except OperationalError as e:
                if "locked" not in str(e).lower():
                    raise
                return reply({"error": "database_busy"}, 503)
        return view
    return decorate

def platform(user):
    return platform_admin(user)

def require_platform(request):
    if not platform(request.user):
        raise Reject("not_found", 404)

def owner(workspace, user):
    return workspace_owner(user, workspace)

def own_workspace(request, workspace_id):
    w = Workspace.objects.filter(pk=workspace_id, active=True, owner=request.user).first()
    if not w or not owner(w, request.user):
        raise Reject("not_found", 404)
    return w

def valid_grants(workspace, values, allow_empty=False):
    if type(values) != list or not (0 if allow_empty else 1) <= len(values) <= MAX_GRANTS:
        raise Reject("invalid_grants")
    grant_map = {}
    for value in values:
        if type(value) != dict or set(value) != {"org_id", "role"}:
            raise Reject("invalid_grants")
        org_id = uuid(value["org_id"])
        role = value["role"]
        if type(role) != str or role not in ("editor", "viewer") or org_id in grant_map:
            raise Reject("invalid_grants")
        grant_map[org_id] = role
    found = set(Organization.objects.filter(workspace=workspace, pk__in=grant_map).values_list("pk", flat=True))
    if found != set(grant_map):
        raise Reject("invalid_grants")
    return [{"org_id": str(k), "role": v} for k, v in sorted(grant_map.items(), key=lambda p: str(p[0]))]

def member_data(member):
    # Return only grants belonging to the selected workspace, even if unrelated legacy grants exist.
    grants = Membership.objects.filter(organization__workspace=member.workspace, user=member.user).order_by("organization_id")
    return {"user_id": member.user_id, "username": member.user.get_username(),
            "role": member.role, "active": member.active, "revision": member.revision,
            "grants": [{"org_id": str(g.organization_id), "role": g.role} for g in grants]}

def put_grants(workspace, user, grants):
    Membership.objects.filter(organization__workspace=workspace, user=user).delete()
    Membership.objects.bulk_create([Membership(organization_id=g["org_id"], user=user, role=g["role"]) for g in grants])

@guard("GET")
def workspaces(request):
    members = effective_workspace_memberships(request.user).select_related("workspace")
    return reply({"workspaces": [
        {"id": str(m.workspace_id), "name": m.workspace.name, "active": True,
         "role": "owner" if m.role == "owner" and m.workspace.owner_id == request.user.pk else "member",
         "can_manage": m.role == "owner" and m.workspace.owner_id == request.user.pk, "revision":m.workspace.revision}
        for m in members.order_by("workspace__name", "workspace_id")
    ], "platform_admin": platform(request.user)})

def request_key(request):
    raw = request.headers.get("Idempotency-Key")
    if type(raw) != str:
        raise Reject("idempotency_key_required")
    try:
        key = UUID(raw)
    except ValueError:
        raise Reject("invalid_idempotency_key")
    if key.version != 4 or str(key) != raw:
        raise Reject("invalid_idempotency_key")
    return key

@guard("POST")
def create_organization(request, workspace_id):
    w = own_workspace(request, workspace_id)
    key = request_key(request)
    name = unicodedata.normalize("NFC", string(body(request, ["name"])["name"], 150))
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()
    prior = WorkspaceOrganizationOperation.objects.filter(workspace=w,key=key).select_related("organization").first()
    if prior:
        if prior.actor_id != request.user.pk or not hmac.compare_digest(prior.request_hash,digest):
            raise Reject("idempotency_conflict",409)
        org = prior.organization
        if org.workspace_id != w.pk or not Membership.objects.filter(organization=org,user=request.user,role="owner").exists():
            raise Reject("workspace_conflict",409)
        return reply({"id":str(org.id),"name":org.name,"existing":True})
    # Duplicate-name retry is safe and cannot reveal data outside the owner's workspace.
    existing = [o for o in Organization.objects.filter(workspace=w)
                if unicodedata.normalize("NFC", o.name).casefold() == name.casefold()]
    if existing:
        if len(existing) != 1 or not Membership.objects.filter(organization=existing[0], user=request.user, role="owner").exists():
            raise Reject("workspace_conflict", 409)
        org=existing[0]
    else:
        org=Organization.objects.create(workspace=w,name=name)
        Membership.objects.create(organization=org,user=request.user,role="owner")
    WorkspaceOrganizationOperation.objects.create(workspace=w,actor=request.user,organization=org,key=key,request_hash=digest)
    return reply({"id":str(org.pk),"name":org.name,"existing":bool(existing)},200 if existing else 201)

@guard("GET")
def members(request, workspace_id):
    w = own_workspace(request, workspace_id)
    return reply({
        "members": [member_data(m) for m in WorkspaceMembership.objects.filter(workspace=w).select_related("user").order_by("user_id")],
        "organizations": [{"id": str(o.pk), "name": o.name} for o in Organization.objects.filter(workspace=w).order_by("name", "id")],
    })

@guard("POST")
def update_member(request, workspace_id, user_id):
    w = own_workspace(request, workspace_id)
    m = WorkspaceMembership.objects.filter(workspace=w, user_id=user_id, role="member").select_related("user").first()
    if not m or m.user_id == w.owner_id:
        raise Reject("not_found", 404)
    data = body(request, ["active", "grants", "expected_revision"])
    if type(data["active"]) != bool or type(data["expected_revision"]) != int or data["expected_revision"]<0:
        raise Reject("invalid_input")
    if data["expected_revision"]!=m.revision:
        raise Reject("revision_conflict",409)
    grants = valid_grants(w, data["grants"], allow_empty=True)
    put_grants(w, m.user, grants)
    m.active = data["active"];m.revision+=1
    m.save(update_fields=["active","revision"])
    return reply(member_data(m))

def token_digest(token):
    if type(token) != str or not TOKEN_RE.fullmatch(token):
        raise Reject("invite_invalid", 404)
    return hmac.new(settings.SECRET_KEY.encode(), b"mini1c.workspace.invite.v1\0" + token.encode("ascii"), hashlib.sha256).hexdigest()

def active_invites(q):
    return q.filter(expires_at__gt=timezone.now(), consumed_at__isnull=True, revoked_at__isnull=True)

def mint(request, workspace, grants):
    key=request_key(request)
    prior=WorkspaceInvite.objects.filter(invited_by=request.user,request_id=key).first()
    if prior:
        if prior.workspace_id != (workspace.pk if workspace else None) or prior.grants != grants:
            raise Reject("idempotency_conflict",409)
        # A previous response may have been lost. The raw capability is unrecoverable;
        # return only the metadata needed to revoke the still-live invite.
        return reply({"error":"invite_response_lost","invitation_id":str(prior.id)},409)
    now = timezone.now()
    # Limit outstanding invitations and repeated minting; tokens are not stored in logs or outputs except issuance.
    q = WorkspaceInvite.objects.filter(workspace=workspace)
    if active_invites(q).count() >= 50 or q.filter(invited_by=request.user, created_at__gte=now-timedelta(hours=1)).count() >= 20:
        raise Reject("invite_limit", 429)
    token = secrets.token_urlsafe(32)
    invite = WorkspaceInvite.objects.create(workspace=workspace, invited_by=request.user,
                digest=token_digest(token), request_id=key, grants=grants, expires_at=now+TOKEN_TTL)
    return reply({"id": str(invite.id), "token": token, "link": "/#invite="+token,
                  "expires_at": invite.expires_at.isoformat()}, 201)

def invite_data(invite):
    now = timezone.now()
    status = ("used" if invite.consumed_at else "revoked" if invite.revoked_at else
              "expired" if invite.expires_at <= now else "active")
    return {"id": str(invite.id), "created_at": invite.created_at.isoformat(),
            "expires_at": invite.expires_at.isoformat(), "status": status}

def invite_list(q):
    return reply({"invitations": [invite_data(i) for i in q.order_by("-created_at")[:100]]})

def revoke_invite(q, invite_id):
    i = active_invites(q).filter(id=invite_id).first()
    if not i:
        raise Reject("not_found", 404)
    i.revoked_at = timezone.now()
    i.save(update_fields=["revoked_at"])
    return reply(invite_data(i))

@guard("GET", "POST")
def workspace_invites(request, workspace_id):
    w = own_workspace(request, workspace_id)
    if request.method == "GET":
        return invite_list(WorkspaceInvite.objects.filter(workspace=w))
    return mint(request, w, valid_grants(w, body(request, ["grants"])["grants"]))

@guard("POST")
def workspace_invite_revoke(request, workspace_id, invite_id):
    w = own_workspace(request, workspace_id)
    body(request, [])
    return revoke_invite(WorkspaceInvite.objects.filter(workspace=w), invite_id)

@guard("GET", "POST")
def platform_invites(request):
    require_platform(request)
    q = WorkspaceInvite.objects.filter(workspace__isnull=True)
    if request.method == "GET":
        return invite_list(q)
    body(request, [])
    return mint(request, None, [])

@guard("POST")
def platform_invite_revoke(request, invite_id):
    require_platform(request)
    body(request, [])
    return revoke_invite(WorkspaceInvite.objects.filter(workspace__isnull=True), invite_id)

@guard("GET")
def platform_workspaces(request):
    require_platform(request)
    # Technical account metadata only; never serialize organizations, their names, grants or finance.
    ws = list(Workspace.objects.order_by("name", "id"))
    user_counts = dict(WorkspaceMembership.objects.values("workspace_id").annotate(n=Count("pk")).values_list("workspace_id","n"))
    org_counts = dict(Organization.objects.filter(workspace__isnull=False).values("workspace_id").annotate(n=Count("pk")).values_list("workspace_id","n"))
    return reply({"workspaces": [{"id": str(w.id), "name": w.name, "active": w.active,
                 "users": user_counts.get(w.id,0), "organizations": org_counts.get(w.id,0), "revision":w.revision} for w in ws]})

@guard("GET")
def platform_workspace_members(request, workspace_id):
    require_platform(request)
    w = Workspace.objects.filter(pk=workspace_id).first()
    if not w:
        raise Reject("not_found", 404)
    return reply({"members": [
        {"user_id": m.user_id, "username": m.user.get_username(), "role": m.role,
         "active": m.active and m.user.is_active,"revision":m.revision}
        for m in WorkspaceMembership.objects.filter(workspace=w).select_related("user").order_by("user_id")
    ]})

@guard("POST")
def platform_workspace_status(request, workspace_id):
    require_platform(request)
    w = Workspace.objects.filter(pk=workspace_id).first()
    if not w:
        raise Reject("not_found", 404)
    data = body(request, ["active", "expected_revision"])
    if type(data["active"]) != bool or type(data["expected_revision"])!=int or data["expected_revision"]<0:
        raise Reject("invalid_input")
    if data["expected_revision"]!=w.revision:raise Reject("revision_conflict",409)
    w.active = data["active"];w.revision+=1
    w.save(update_fields=["active","revision"])
    if not w.active:
        active_invites(WorkspaceInvite.objects.filter(workspace=w)).update(revoked_at=timezone.now())
    # Disabling a workspace never deletes financial records or other workspaces' sessions.
    return reply({"id": str(w.id), "active": w.active,"revision":w.revision})

def get_invite(token):
    i = active_invites(WorkspaceInvite.objects.select_related("workspace","invited_by")).filter(digest=token_digest(token)).first()
    if not i or not i.invited_by.is_active:
        raise Reject("invite_invalid", 404)
    if i.workspace_id:
        if not owner(i.workspace, i.invited_by):
            raise Reject("invite_invalid", 404)
    elif not platform(i.invited_by):
        raise Reject("invite_invalid", 404)
    return i

@guard("POST", public=True, invite_action="preview")
def invitation_preview(request):
    # Deliberately POST, since GET query or URL paths are logged. This read-only operation
    # never consumes the invitation; the public shell GET has no token sent to the server.
    i = get_invite(request.workspace_invitation_data["token"])
    return reply({"kind": "workspace" if i.workspace_id else "owner",
                  "workspace_name": i.workspace.name if i.workspace_id else None,
                  "expires_at": i.expires_at.isoformat()})

def prepare_registration(data):
    """Unbound user with a hashed password; no database mutation here."""
    if "username" not in data or "password" not in data:
        raise Reject("invite_credentials_required")
    User=get_user_model()
    username=string(User.normalize_username(string(data["username"],150)),150)
    password=data["password"]
    if type(password)!=str or not 12<=len(password)<=512 or any(0xd800<=ord(c)<=0xdfff for c in password):
        raise Reject("invalid_password")
    u=User(username=username,is_active=True)
    try:
        # Validate cheaply first; uniform failure for malformed/unavailable username.
        User._meta.get_field("username").run_validators(username)
        validate_password(password,u)
        if User.objects.filter(username__iexact=username).exists():
            raise Reject("invalid_credentials")
        u.set_password(password)
        u.full_clean(validate_unique=False)
    except ValidationError:
        raise Reject("invalid_credentials")
    return u

def accepting_user(request,data):
    if request.user.is_authenticated:
        if "username" in data or "password" in data:
            raise Reject("invalid_input")
        return request.user,False
    u=getattr(request,"workspace_invitation_candidate",None)
    if u is None or u.pk is not None:
        raise Reject("invalid_credentials")
    # Account could have been created while password hashing took place.
    if get_user_model().objects.filter(username__iexact=u.username).exists():
        raise Reject("invalid_credentials")
    u.save(force_insert=True)
    return u,True

def acceptance_scope(i,data):
    if i.workspace_id:
        if "workspace_name" in data:
            raise Reject("invalid_input")
        return valid_grants(i.workspace,i.grants)
    if "workspace_name" not in data:
        raise Reject("invalid_input")
    return unicodedata.normalize("NFC",string(data["workspace_name"],150))

@guard("POST", public=True, invite_action="accept")
def invitation_accept(request):
    data=request.workspace_invitation_data
    # Fresh permission, expiry, grants, and duplicate identity checks under one writer transaction.
    i=get_invite(data["token"])
    scope=acceptance_scope(i,data)
    user, created = accepting_user(request, data)
    if i.workspace_id:
        w = i.workspace
        # The platform administrator may administer but must not join another owner's books.
        if platform(user) and w.owner_id != user.pk:
            raise Reject("not_found", 404)
        if WorkspaceMembership.objects.filter(workspace=w, user=user).exists():
            raise Reject("already_workspace_member", 409)
        WorkspaceMembership.objects.create(workspace=w,user=user,role="member",active=True)
        put_grants(w,user,scope)
    else:
        w = Workspace.objects.create(name=scope,owner=user,active=True)
        WorkspaceMembership.objects.create(workspace=w,user=user,role="owner",active=True)
    consumed=timezone.now()
    if i.expires_at <= consumed:
        raise Reject("invite_invalid",404)
    i.consumed_at = consumed
    i.save(update_fields=["consumed_at"])
    if created:
        login(request,user,backend="django.contrib.auth.backends.ModelBackend")
    return reply({"workspace_id": str(w.id),"authenticated": True},201)
