import os,json,hashlib,base64,cbor2
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes
from django.test import TestCase,Client
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from .tests import setup_org
from .models import Passkey,PasskeyChallenge,PasskeyAccount
def b64(b):return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def dec(s):return base64.urlsafe_b64decode(s+"="*((-len(s))%4))
class Token:
 def __init__(self):
    self.private=ec.generate_private_key(ec.SECP256R1());self.id=os.urandom(32)
    pub=self.private.public_key().public_numbers()
    self.cose=cbor2.dumps({1:2,3:-7,-1:1,-2:pub.x.to_bytes(32,"big"),-3:pub.y.to_bytes(32,"big")})
 def client(self,kind,challenge,origin="https://testserver"):
    return json.dumps({"type":kind,"challenge":challenge,"origin":origin,"crossOrigin":False},separators=(",",":")).encode()
 def registration(self,o,origin="https://testserver",rp="testserver",flags=0x45):
    c=self.client("webauthn.create",o["challenge"],origin)
    auth=hashlib.sha256(rp.encode()).digest()+bytes([flags])+(0).to_bytes(4,"big")+bytes(16)+len(self.id).to_bytes(2,"big")+self.id+self.cose
    att=cbor2.dumps({"fmt":"none","attStmt":{},"authData":auth})
    return {"id":b64(self.id),"rawId":b64(self.id),"type":"public-key","response":{"clientDataJSON":b64(c),"attestationObject":b64(att)}}
 def assertion(self,o,handle,origin="https://testserver",rp="testserver",flags=0x05,count=1):
    c=self.client("webauthn.get",o["challenge"],origin)
    a=hashlib.sha256(rp.encode()).digest()+bytes([flags])+count.to_bytes(4,"big")
    sig=self.private.sign(a+hashlib.sha256(c).digest(),ec.ECDSA(hashes.SHA256()))
    return {"id":b64(self.id),"rawId":b64(self.id),"type":"public-key","response":{"clientDataJSON":b64(c),"authenticatorData":b64(a),"signature":b64(sig),"userHandle":b64(handle)}}
class PasskeyTests(TestCase):
 def setUp(self):
    self.a,self.b,self.oa,self.ob=setup_org()
    self.c=Client(enforce_csrf_checks=True);self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
 def post(self,c,path,d):
    return c.post("/api/v1/passkeys/"+path,d,content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
 def regstart(self):
    r=self.post(self.c,"register/start",{"password":"test-demo-password-A1"});self.assertEqual(r.status_code,200);return r.json()
 def enroll(self,t=None):
    t=t or Token();r=self.regstart()
    d={"request_id":r["request_id"],"credential":t.registration(r["publicKey"]),"label":"Test phone"}
    result=self.post(self.c,"register/finish",d);self.assertEqual(result.status_code,201,result.content)
    self.assertEqual(self.post(self.c,"register/finish",d).status_code,403)
    return t,Passkey.objects.get(id=result.json()["id"])
 def anon(self):
    c=Client(enforce_csrf_checks=True);c.get("/api/v1/session",secure=True);return c
 def start(self,c):
    r=self.post(c,"auth/start",{});self.assertEqual(r.status_code,200);return r.json()
 def finish(self,c,start,t,key,**kw):
    d={"request_id":start["request_id"],"credential":t.assertion(start["publicKey"],key.account.handle.bytes,**kw)};return self.post(c,"auth/finish",d)
 def test_cryptographic_enroll_login_and_revoke(self):
    t,k=self.enroll()
    c=self.anon();start=self.start(c);r=self.finish(c,start,t,k);self.assertEqual(r.status_code,200,r.content)
    self.assertEqual(c.get("/api/v1/session",secure=True).json()["organizations"][0]["id"],str(self.oa.id))
    k.refresh_from_db();self.assertEqual(k.sign_count,1)
    self.assertEqual(self.post(self.c,"revoke",{"key":str(k.id),"password":"test-demo-password-A1"}).status_code,200)
    self.assertEqual(c.get("/api/v1/session",secure=True).status_code,401)
    c=self.anon();start=self.start(c);self.assertEqual(self.finish(c,start,t,k,count=2).status_code,403)
 def test_challenge_bound_consumed_origin_rp_uv_expiry(self):
    t,k=self.enroll();c=self.anon();other=self.anon()
    s=self.start(c);self.start(other)
    self.assertEqual(self.finish(other,s,t,k).status_code,403)
    self.assertEqual(self.finish(c,s,t,k,origin="https://evil.invalid").status_code,403)
    self.assertEqual(self.finish(c,s,t,k).status_code,403)
    for kwargs in ({"rp":"evil.invalid"},{"flags":1}):
        s=self.start(c);self.assertEqual(self.finish(c,s,t,k,**kwargs).status_code,403)
    s=self.start(c);PasskeyChallenge.objects.filter(id=s["request_id"]).update(expires_at=timezone.now()-timedelta(seconds=1))
    self.assertEqual(self.finish(c,s,t,k).status_code,403)
    self.assertFalse(c.get("/api/v1/session",secure=True).json()["authenticated"])
 def test_signup_needs_password_and_uv(self):
    self.assertEqual(self.post(self.c,"register/start",{"password":"wrong"}).status_code,403)
    self.assertEqual(self.post(self.anon(),"register/start",{"password":"test-demo-password-A1"}).status_code,403)
    s=self.regstart();t=Token();d={"request_id":s["request_id"],"credential":t.registration(s["publicKey"],flags=0x41),"label":"test"}
    self.assertEqual(self.post(self.c,"register/finish",d).status_code,403)
    self.assertEqual(Passkey.objects.count(),0)
 def test_other_user_cannot_revoke(self):
    t,k=self.enroll();other=Client(enforce_csrf_checks=True);other.force_login(self.b);other.get("/api/v1/session",secure=True)
    self.assertEqual(self.post(other,"revoke",{"key":str(k.id),"password":"test-demo-password-B2"}).status_code,403)
    k.refresh_from_db();self.assertFalse(k.revoked)
 def test_malformed_consumes_challenge(self):
    t,k=self.enroll();c=self.anon();s=self.start(c)
    self.assertEqual(self.post(c,"auth/finish",{"request_id":s["request_id"],"credential":None}).status_code,403)
    self.assertFalse(PasskeyChallenge.objects.filter(id=s["request_id"]).exists())
    self.assertEqual(self.finish(c,s,t,k).status_code,403)
 def test_wrong_signature_handle_counter_and_password_fallback(self):
    t,k=self.enroll()
    c=self.anon();s=self.start(c)
    wrong=Token();wrong.id=t.id
    self.assertEqual(self.finish(c,s,wrong,k).status_code,403)
    s=self.start(c);bad=t.assertion(s["publicKey"],os.urandom(16))
    self.assertEqual(self.post(c,"auth/finish",{"request_id":s["request_id"],"credential":bad}).status_code,403)
    s=self.start(c);self.assertEqual(self.finish(c,s,t,k,count=7).status_code,200)
    c=self.anon();s=self.start(c);self.assertEqual(self.finish(c,s,t,k,count=7).status_code,403)
    self.assertEqual(self.post(self.c,"revoke",{"key":str(k.id),"password":"test-demo-password-A1"}).status_code,200)
    fallback=self.anon()
    r=fallback.post("/api/v1/login",{"username":"a","password":"test-demo-password-A1"},content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=fallback.cookies["csrftoken"].value)
    self.assertEqual(r.status_code,200)
