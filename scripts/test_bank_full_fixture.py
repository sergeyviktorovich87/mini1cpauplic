"""Synthetic, loopback-only browser fixture. No external records or services."""
import os,sys,ssl
from pathlib import Path
from wsgiref.simple_server import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
from django.core.wsgi import get_wsgi_application
app=get_wsgi_application()
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.test import Client
from django.test.utils import override_settings
from ledger.models import Membership, Organization, OrganizationProfile, Party, PartyDetails, BankAccount, BankOperation
from ledger.test_bank import PROFILE,file,OWN,OTHER
from ledger.records import valid_inn
call_command('migrate',verbosity=0)
org=Organization.objects.create(name='Синтетическая организация')
for role in ('owner','editor','viewer'):
    u=get_user_model().objects.create_user(username=role,password='synthetic-test-password-2026')
    Membership.objects.create(user=u,organization=org,role=role)
    if role=='owner':owner=u
profile=OrganizationProfile.objects.create(organization=org,demo=False,data=dict(PROFILE,acc=OTHER,bank='Синтетический прежний банк'))
party=Party.objects.create(organization=org,name='Синтетический покупатель')
PartyDetails.objects.create(party=party,data=dict(name=party.name,inn=next('987654321'+str(i) for i in range(10) if valid_inn('987654321'+str(i))),kpp='',address='Synthetic',phone='',email='',contract=''))
# Historical account has a real, API-imported, empty statement for the entire
# reconciliation period. Switching active profile is fixture setup only.
with override_settings(ALLOWED_HOSTS=['testserver'],CSRF_TRUSTED_ORIGINS=['https://testserver']):
    c=Client(enforce_csrf_checks=True);c.force_login(owner);c.get('/api/v1/session',secure=True)
    h=dict(HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value,HTTP_X_MINI_ACTOR=str(owner.pk))
    base=f'/api/v1/orgs/{org.pk}/bank/'
    raw=file(end='04.01.2026',opening=20000,entries=()).replace(OWN.encode(),OTHER.encode())
    p=c.post(base+'preview?account='+OTHER,raw,content_type='application/octet-stream',secure=True,**h)
    assert p.status_code==200,p.content
    a=p.json();h.update(HTTP_X_MINI_BANK_PREVIEW=a['preview_token'],HTTP_X_MINI_BANK_REVISION=str(a['revision']))
    q=c.post(base+'commit?account='+OTHER,raw,content_type='application/octet-stream',secure=True,**h)
    assert q.status_code==201,q.content
profile.data=dict(PROFILE,bank='Синтетический текущий банк');profile.save(update_fields=['data'])
assert BankAccount.objects.filter(organization=org,account=OTHER).exists() and BankOperation.objects.count()==0
files=Path(sys.argv[3]);files.mkdir()
(files/'first.txt').write_bytes(file())
(files/'repeat.txt').write_bytes(file(utf=True))
(files/'overlap.txt').write_bytes(file(start='02.01.2026',end='04.01.2026',entries=(('02.01.2026',100,1),('02.01.2026',100,1),('04.01.2026',-100,3))))
(files/'conflict.txt').write_bytes(file(start='02.01.2026',end='04.01.2026',entries=(('02.01.2026',100,1),)))
def secure_app(environ,start_response):
    environ['wsgi.url_scheme']='https'
    return app(environ,start_response)
server=make_server('127.0.0.1',18447,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
print('BANK_FULL_UI_READY',flush=True)
server.serve_forever()
