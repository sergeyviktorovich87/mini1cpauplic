"""Loopback-only HTTPS browser fixture using synthetic banking data."""
import os,sys,ssl
from pathlib import Path
from wsgiref.simple_server import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
from django.core.wsgi import get_wsgi_application
app=get_wsgi_application()
from django.core.management import call_command
from django.contrib.auth import get_user_model
from ledger.models import Membership,Organization,OrganizationProfile
from ledger.test_bank import PROFILE,file
call_command('migrate',verbosity=0)
u=get_user_model().objects.create_user(username='synthetic',password='synthetic-test-password-2026')
o=Organization.objects.create(name='Синтетическая организация')
Membership.objects.create(user=u,organization=o,role='owner')
OrganizationProfile.objects.create(organization=o,demo=False,data=PROFILE)
Path(sys.argv[3]).write_bytes(file())
def secure_app(environ,start_response):
    environ['wsgi.url_scheme']='https'
    return app(environ,start_response)
server=make_server('127.0.0.1',18447,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
print('BANK_UI_READY',flush=True)
server.serve_forever()
