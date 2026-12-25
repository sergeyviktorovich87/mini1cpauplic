"""Server-side WebAuthn. No biometric data stored. Device PIN also permitted by OS."""
import hashlib,hmac,json
from datetime import timedelta
from uuid import UUID
from django.conf import settings
from django.contrib.auth import authenticate,login,logout
from django.db import transaction,IntegrityError,OperationalError
from django.utils import timezone
from django.views.decorators.http import require_http_methods,require_GET
from webauthn import generate_registration_options,generate_authentication_options,verify_registration_response,verify_authentication_response,options_to_json
from webauthn.helpers import parse_authentication_credential_json
from webauthn.helpers.structs import AuthenticatorSelectionCriteria,AuthenticatorAttachment,ResidentKeyRequirement,UserVerificationRequirement,PublicKeyCredentialDescriptor
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from .models import PasskeyAccount,Passkey,PasskeyChallenge,LoginWindow
from .views import body,reply
from .finance import string,Reject
from .throttle import login_slot

ALGS=[COSEAlgorithmIdentifier.ECDSA_SHA_256,COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256,COSEAlgorithmIdentifier.EDDSA]
def digest_session(request,create=False):
    if not request.session.session_key:
        if not create:return None
        request.session.create()
    return hmac.new(settings.SECRET_KEY.encode(),b"passkey-session:"+request.session.session_key.encode(),hashlib.sha256).hexdigest()
def origin():return "https://"+settings.HOST
def secure(request):return request.is_secure() and request.get_host()==settings.HOST
def denied():return reply({"error":"passkey_failed"},403)
def limit(request):
    """Anonymous starts/finishes have a dedicated IP/global budget."""
    ip=getattr(request,"mini_client_ip",None) or "local"
    secret=settings.SECRET_KEY.encode();now=timezone.now()
    with transaction.atomic():
        LoginWindow.objects.filter(window_start__lte=now-timedelta(minutes=15)).delete()
        for name,max_count in (("passkey-ip:"+ip,60),("passkey-global",600)):
            k=hmac.new(secret,name.encode(),hashlib.sha256).hexdigest();r,_=LoginWindow.objects.get_or_create(fingerprint=k,defaults={"window_start":now,"attempts":0})
            if r.attempts>=max_count:return False
            r.attempts+=1;r.save(update_fields=["attempts"])
        return True
def issue_challenge(request,options,purpose,account=None):
    binding=digest_session(request,True)
    with transaction.atomic():
        PasskeyChallenge.objects.filter(expires_at__lte=timezone.now()).delete()
        PasskeyChallenge.objects.filter(session_digest=binding,purpose=purpose).delete()
        challenge=PasskeyChallenge.objects.create(session_digest=binding,account=account,challenge=options.challenge,purpose=purpose,expires_at=timezone.now()+timedelta(seconds=120))
    return reply({"request_id":str(challenge.id),"publicKey":json.loads(options_to_json(options))})
def consume(request,request_id,purpose,account_id=None):
    """Must run inside an IMMEDIATE transaction. A matched challenge is consumed on all validation outcomes."""
    try:cid=UUID(request_id)
    except (ValueError,TypeError,AttributeError):return None
    binding=digest_session(request)
    if not binding:return None
    c=PasskeyChallenge.objects.filter(id=cid,session_digest=binding,purpose=purpose,account_id=account_id).first()
    if not c:return None
    raw=bytes(c.challenge);valid=c.expires_at>timezone.now();c.delete()
    return raw if valid else None
def check_password(request,password):
    if type(password)!=str or not 1<=len(password)<=512:return False
    if not login_slot(request.user.username,getattr(request,"mini_client_ip",None)):return False
    u=authenticate(request,username=request.user.username,password=password)
    return u is not None and u.pk==request.user.pk and u.is_active
@require_http_methods(["POST"])
def register_start(request):
    if not secure(request) or not request.user.is_authenticated:return denied()
    try:
        d=body(request,["password"])
        if not limit(request) or not check_password(request,d["password"]):return denied()
        account,_=PasskeyAccount.objects.get_or_create(user=request.user)
        existing=list(account.passkey_set.filter(revoked=False))
        if len(existing)>=10:return reply({"error":"passkey_limit"},409)
        opts=generate_registration_options(rp_id=settings.HOST,rp_name="Мини 1С",user_name=request.user.username,user_id=account.handle.bytes,user_display_name=request.user.username,authenticator_selection=AuthenticatorSelectionCriteria(authenticator_attachment=AuthenticatorAttachment.PLATFORM,resident_key=ResidentKeyRequirement.REQUIRED,require_resident_key=True,user_verification=UserVerificationRequirement.REQUIRED),exclude_credentials=[PublicKeyCredentialDescriptor(id=bytes(k.credential_id)) for k in existing],supported_pub_key_algs=ALGS)
        return issue_challenge(request,opts,"register",account)
    except (ValueError,TypeError,UnicodeError,Reject):return denied()
    except OperationalError:return reply({"error":"retry"},503)
@require_http_methods(["POST"])
def register_finish(request):
    if not secure(request) or not request.user.is_authenticated:return denied()
    try:
        d=body(request,["request_id","credential","label"])
        if not limit(request):return denied()
        account=PasskeyAccount.objects.filter(user=request.user).first()
        if not account:return denied()
        with transaction.atomic():
            expected=consume(request,d["request_id"],"register",account.pk)
            if not expected:return denied()
            try:label=string(d["label"],80)
            except Reject:return denied()
            if not account.user.is_active:return denied()
            try:
                result=verify_registration_response(credential=d["credential"],expected_challenge=expected,expected_rp_id=settings.HOST,expected_origin=origin(),require_user_presence=True,require_user_verification=True,supported_pub_key_algs=ALGS)
            except Exception:return denied()
            if len(result.credential_id)>1024 or len(result.credential_public_key)>4096 or account.passkey_set.filter(revoked=False).count()>=10:return denied()
            if Passkey.objects.filter(credential_id=result.credential_id).exists():return denied()
            try:
                with transaction.atomic():
                    k=Passkey.objects.create(account=account,credential_id=result.credential_id,public_key=result.credential_public_key,sign_count=result.sign_count,label=label)
            except IntegrityError:return denied()
            return reply({"id":str(k.id),"label":k.label},201)
    except (ValueError,TypeError,UnicodeError,Reject):return denied()
    except OperationalError:return reply({"error":"retry"},503)
@require_http_methods(["POST"])
def auth_start(request):
    if not secure(request) or request.user.is_authenticated:return denied()
    try:
        body(request,[])
        if not limit(request):return denied()
        opts=generate_authentication_options(rp_id=settings.HOST,user_verification=UserVerificationRequirement.REQUIRED)
        return issue_challenge(request,opts,"login")
    except (ValueError,TypeError,UnicodeError):return denied()
    except OperationalError:return reply({"error":"retry"},503)
@require_http_methods(["POST"])
def auth_finish(request):
    if not secure(request) or request.user.is_authenticated:return denied()
    try:
        d=body(request,["request_id","credential"])
        if not limit(request):return denied()
        with transaction.atomic():
            expected=consume(request,d["request_id"],"login")
            if not expected:return denied()
            try:c=parse_authentication_credential_json(d["credential"])
            except Exception:return denied()
            key=Passkey.objects.select_related("account__user").filter(credential_id=c.raw_id,revoked=False,account__user__is_active=True).first()
            if not key or c.response.user_handle!=key.account.handle.bytes:return denied()
            try:verified=verify_authentication_response(credential=c,expected_challenge=expected,expected_rp_id=settings.HOST,expected_origin=origin(),credential_public_key=bytes(key.public_key),credential_current_sign_count=key.sign_count,require_user_verification=True)
            except Exception:return denied()
            key.sign_count=verified.new_sign_count;key.last_used=timezone.now();key.save(update_fields=["sign_count","last_used"])
            login(request,key.account.user,backend="django.contrib.auth.backends.ModelBackend")
            request.session["mini_passkey_id"]=str(key.id)
            return reply({"authenticated":True})
    except (ValueError,TypeError,UnicodeError):return denied()
    except OperationalError:return reply({"error":"retry"},503)
@require_GET
def list_keys(request):
    if not secure(request) or not request.user.is_authenticated:return denied()
    rows=Passkey.objects.filter(account__user=request.user,revoked=False).order_by("created_at")
    return reply({"keys":[{"id":str(k.id),"label":k.label,"created_at":k.created_at.isoformat(),"last_used":k.last_used.isoformat() if k.last_used else None,"current":str(k.id)==request.session.get("mini_passkey_id")} for k in rows]})
@require_http_methods(["POST"])
def revoke(request):
    if not secure(request) or not request.user.is_authenticated:return denied()
    try:
        d=body(request,["key","password"])
        if not limit(request) or not check_password(request,d["password"]):return denied()
        kid=UUID(d["key"])
        with transaction.atomic():
            k=Passkey.objects.filter(id=kid,account__user=request.user,revoked=False).first()
            if not k:return denied()
            k.revoked=True;k.save(update_fields=["revoked"])
            if request.session.get("mini_passkey_id")==str(k.id):logout(request)
            return reply({"revoked":True})
    except (ValueError,TypeError,AttributeError,UnicodeError):return denied()
    except OperationalError:return reply({"error":"retry"},503)
