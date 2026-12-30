"""Disposable synthetic loopback HTTPS fixture."""
import os, ssl, sys, hashlib, base64
from pathlib import Path
from wsgiref.simple_server import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
app=get_wsgi_application()
from django.core.management import call_command
from ledger.tests import setup_org
from ledger.models import Party,PartyDetails,OrganizationProfile,PrintAsset,PartyContract
from ledger.test_stamp_assets import number,acct,png
call_command("migrate",verbosity=0)
a,b,oa,ob=setup_org()
for org in (oa,ob):
    pr=OrganizationProfile.objects.get(organization=org)
    bic="123456789"
    pr.demo=False;pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True))
    pr.save()
party=Party.objects.create(organization=oa,name="Покупатель")
PartyDetails.objects.create(party=party,data={k:"" for k in ("name","inn","kpp","address","phone","email","contract")})
PartyContract.objects.create(party=party,number="12",date="2026-12-01",name="Синтетическое обслуживание",preferred=True)
for kind,color in (("stamp","red"),("signature","blue")):
    data=base64.b64decode(png(color));PrintAsset.objects.create(organization=oa,kind=kind,digest=hashlib.sha256(data).hexdigest(),png=data)
def secure_app(environ,start_response):
    environ["wsgi.url_scheme"]="https"
    return app(environ,start_response)
server=make_server("127.0.0.1",18443,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
print("CONSTRUCTOR_FULL_UI_READY",flush=True)
server.serve_forever()
