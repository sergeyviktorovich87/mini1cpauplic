import hashlib,hmac,json,socket
from threading import BoundedSemaphore
from datetime import timedelta
from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler,Request
from urllib.error import HTTPError,URLError
from django.conf import settings
from django.contrib.auth import get_user_model,SESSION_KEY,BACKEND_SESSION_KEY,HASH_SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from django.utils.crypto import constant_time_compare
from uuid import UUID
from django.db import transaction,OperationalError
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .finance import member
from .permissions import access,workspace_owner
from .models import OrganizationProfile,LoginWindow,Passkey
from .views import body,reply
from .lookup_common import LookupError,validate_query,validate_safe
URL='http://mini1c-lookup:8091/lookup'
# One concurrent slow provider call per app worker; other operations retain a thread.
LOOKUP_BUSY=BoundedSemaphore(1)
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kw):return None
def configured():return getattr(settings,'INN_LOOKUP_ENABLED',False) is True
def live(org):return OrganizationProfile.objects.filter(organization=org,demo=False).exists()
def gate(request,org_id,profile=False):
    if not request.user.is_authenticated:raise LookupError('authentication_required',401)
    if request.headers.get('X-Mini-Actor')!=str(request.user.pk):raise LookupError('account_changed',401)
    org=member(request,org_id)
    if not org:raise LookupError('not_found',404)
    if profile:
        if not access(request.user,org,('owner',)) or (settings.WORKSPACES_ENABLED and not workspace_owner(request.user,org.workspace)):raise LookupError('forbidden',403)
    elif not access(request.user,org,('owner','editor')):raise LookupError('forbidden',403)
    return org
def fresh_session(request):
    # The configured backend is Django DB sessions; never rely on request.session's loaded dict.
    key=request.session.session_key
    previous=request.user
    if not key or not previous.is_authenticated:raise LookupError('authentication_required',401)
    fresh=SessionStore(session_key=key).load()
    if fresh.get(SESSION_KEY)!=str(previous.pk) or fresh.get(BACKEND_SESSION_KEY)!='django.contrib.auth.backends.ModelBackend':raise LookupError('authentication_required',401)
    user=get_user_model().objects.filter(pk=previous.pk,is_active=True).first()
    digest=fresh.get(HASH_SESSION_KEY)
    if not user or not isinstance(digest,str) or not constant_time_compare(digest,user.get_session_auth_hash()):raise LookupError('authentication_required',401)
    marker=fresh.get('mini_passkey_id')
    if marker!=request.session.get('mini_passkey_id'):raise LookupError('authentication_required',401)
    if marker is not None:
        try:valid=Passkey.objects.filter(id=UUID(marker),account__user=user,revoked=False).exists()
        except (ValueError,TypeError,AttributeError):valid=False
        if not valid:raise LookupError('passkey_revoked',401)
    request.user=user
def lookup_slot(user):
    now=timezone.now();old=now-timedelta(minutes=15);secret=settings.SECRET_KEY.encode()
    hashes=[(hmac.new(secret,b'inn-lookup:global',hashlib.sha256).hexdigest(),90),(hmac.new(secret,b'inn-lookup:user:'+str(user.pk).encode(),hashlib.sha256).hexdigest(),20)]
    rows=[]
    for key,limit in hashes:
        row,_=LoginWindow.objects.get_or_create(fingerprint=key,defaults={'window_start':now,'attempts':0})
        if row.window_start<=old:row.window_start=now;row.attempts=0
        if row.attempts>=limit:return False
        rows.append(row)
    for row in rows:row.attempts+=1;row.save(update_fields=['window_start','attempts'])
    return True
def provider_lookup(inn,kpp):
    req=Request(URL,data=json.dumps({'inn':inn,'kpp':kpp},ensure_ascii=True).encode(),headers={'Content-Type':'application/json','Accept':'application/json'},method='POST')
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=8) as r:
            if r.status!=200 or r.headers.get_content_type()!='application/json':raise LookupError('lookup_invalid_response',502)
            payload=r.read(65537)
            if len(payload)>65536:raise LookupError('lookup_invalid_response',502)
        result=json.loads(payload)
    except HTTPError as e:
        if e.code==429:raise LookupError('lookup_throttled',429)
        if e.code==502:raise LookupError('lookup_invalid_response',502)
        raise LookupError('lookup_unavailable',503)
    except (URLError,socket.timeout,TimeoutError,OSError):raise LookupError('lookup_unavailable',503)
    except (ValueError,TypeError,UnicodeError) as e:
        if isinstance(e,LookupError):raise
        raise LookupError('lookup_invalid_response',502)
    return validate_safe(result,inn,kpp)
def lookup_allowed(org,profile):
    if not profile:return live(org)
    return not OrganizationProfile.objects.filter(organization=org,demo=True).exists()
def check_profile_inn(org,inn):
    saved=OrganizationProfile.objects.filter(organization=org).first()
    if saved and saved.data.get('inn') and saved.data['inn']!=inn:raise LookupError('profile_inn_mismatch',409)
@require_http_methods(['GET','POST'])
def lookup(request,org_id,profile=False):
    try:
        with transaction.atomic():
            if profile:fresh_session(request)
            org=gate(request,org_id,profile)
            if request.method=='GET':
                active=lookup_allowed(org,profile)
                enabled=configured() and active
                reason='ready' if enabled else 'organization_not_ready' if not active else 'not_configured'
                return reply({'enabled':enabled,'reason':reason,'revision':org.revision})
            if not lookup_allowed(org,profile):raise LookupError('lookup_demo_disabled',403)
            if not configured():raise LookupError('lookup_disabled',503)
            try:d=body(request,['inn'],['kpp']);inn,kpp=validate_query(d['inn'],d.get('kpp',''))
            except LookupError:raise
            except (ValueError,TypeError,KeyError,UnicodeError):raise LookupError('invalid_input')
            if profile:check_profile_inn(org,inn)
            if not lookup_slot(request.user):raise LookupError('lookup_throttled',429)
        if not LOOKUP_BUSY.acquire(blocking=False):raise LookupError("lookup_busy",503)
        try:result=provider_lookup(inn,kpp)
        finally:LOOKUP_BUSY.release()
        with transaction.atomic():
            fresh_session(request)
            org=gate(request,org_id,profile)
            if not lookup_allowed(org,profile) or not configured():raise LookupError('lookup_disabled',503)
            if profile:check_profile_inn(org,inn)
            result['revision']=org.revision
        return reply(result)
    except LookupError as e:
        r=reply({'error':e.code},e.status)
        if e.status==429:r['Retry-After']='900'
        return r
    except OperationalError as e:
        if 'locked' not in str(e).lower():raise
        return reply({'error':'retry'},503)
