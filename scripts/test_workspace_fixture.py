"""Loopback-only HTTPS fixture for real workspace browser acceptance. Synthetic DB only."""
import os,sys,ssl
from pathlib import Path
from wsgiref.simple_server import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
assert os.environ.get("MINI_WORKSPACES_ENABLED")=="1"
assert os.environ.get("MINI_PRODUCTION")=="0" and os.environ.get("MINI_HOST")=="localhost"
db=Path(os.environ["MINI_DB"])
assert db.is_absolute() and not db.exists(), "Use a fresh disposable SQLite file"
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
app=get_wsgi_application()
from django.core.management import call_command
from django.contrib.auth import get_user_model
from ledger.models import Workspace,WorkspaceMembership,Organization,Membership,PlatformAdministrator
call_command("migrate",verbosity=0)
U=get_user_model()
a=U.objects.create_user(username="owner-a",password="synthetic-A1-strong")
b=U.objects.create_user(username="accountant",password="synthetic-B1-strong")
c=U.objects.create_user(username="owner-c",password="synthetic-C1-strong")
p=U.objects.create_user(username="platform",password="synthetic-P1-strong")
wa=Workspace.objects.create(id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",name="Account A",owner=a)
wc=Workspace.objects.create(id="cccccccc-cccc-4ccc-8ccc-cccccccccccc",name="Account C",owner=c)
WorkspaceMembership.objects.bulk_create([WorkspaceMembership(workspace=wa,user=a,role="owner"),WorkspaceMembership(workspace=wa,user=b,role="member"),WorkspaceMembership(workspace=wc,user=c,role="owner"),WorkspaceMembership(workspace=wc,user=b,role="member")])
oa=Organization.objects.create(id="10101010-1010-4010-8010-101010101010",name="A",workspace=wa)
oa2=Organization.objects.create(id="20202020-2020-4020-8020-202020202020",name="A2",workspace=wa)
oc=Organization.objects.create(id="30303030-3030-4030-8030-303030303030",name="C",workspace=wc)
Membership.objects.bulk_create([Membership(organization=oa,user=a,role="owner"),Membership(organization=oa2,user=a,role="owner"),Membership(organization=oc,user=c,role="owner"),Membership(organization=oa,user=b,role="editor"),Membership(organization=oc,user=b,role="viewer")])
PlatformAdministrator.objects.create(user=p)
def secure_app(environ,start_response):
    environ["wsgi.url_scheme"]="https"
    return app(environ,start_response)
server=make_server("127.0.0.1",18443,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
print("TEST_READY",flush=True)
server.serve_forever()
