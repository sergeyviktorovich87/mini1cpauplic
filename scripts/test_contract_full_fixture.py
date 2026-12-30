"""Disposable synthetic loopback HTTPS fixture for contract UI rehearsal."""
import os, ssl, sys
from pathlib import Path
from wsgiref.simple_server import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
app=get_wsgi_application()
from django.core.management import call_command
from django.contrib.auth import get_user_model
from ledger.tests import setup_org
from ledger.models import Party,PartyContract,CatalogItem,Membership
call_command("migrate",verbosity=0)
a,b,oa,ob=setup_org()
viewer=get_user_model().objects.create_user(username="viewer",password="test-demo-password-V3")
Membership.objects.create(user=viewer,organization=oa,role="viewer")
Party.objects.create(organization=oa,name="ДЕМО УК")
other=Party.objects.create(organization=oa,name="Другой контрагент")
PartyContract.objects.create(party=other,number="88",date="2026-12-01",name="Другой договор",preferred=True)
foreign=Party.objects.create(organization=ob,name="Чужой контрагент")
PartyContract.objects.create(party=foreign,number="99",date="2026-12-01",name="Чужой договор",preferred=True)
CatalogItem.objects.create(organization=oa,name="ТО 4 лифтов",unit="усл",price=4067830,kind="service",code="TO-4")
def secure_app(environ,start_response):
    environ["wsgi.url_scheme"]="https"
    return app(environ,start_response)
server=make_server("127.0.0.1",18443,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
print("CONTRACT_FULL_UI_READY",flush=True)
server.serve_forever()
