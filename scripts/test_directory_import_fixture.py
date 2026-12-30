"""Synthetic local HTTPS fixture only; no source workbook or financial data."""
import os, ssl, sys
from pathlib import Path
from wsgiref.simple_server import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
from django.core.wsgi import get_wsgi_application
app=get_wsgi_application()
from django.core.management import call_command
from django.contrib.auth import get_user_model
from ledger.tests import setup_org
from ledger.models import Membership,CatalogItem
from ledger.test_catalog_source import sample,csv_bytes,xlsx_bytes
from ledger.test_catalog_import_xls import xls_bytes
from uuid import UUID
call_command('migrate',verbosity=0)
a,b,oa,ob=setup_org()
for username,password,role in [('viewer','test-demo-password-V3','viewer'),('editor','test-demo-password-E4','editor')]:
    user=get_user_model().objects.create_user(username=username,password=password)
    Membership.objects.create(user=user,organization=oa,role=role)
CatalogItem.objects.create(organization=oa,name='Синтетический исходный товар',unit='шт',price=100,kind='goods',code='SYNTH-BASE')
path=Path(sys.argv[3]);rows=sample()
(path/'synthetic.xls').write_bytes(xls_bytes(rows,style='sst',split=True))
(path/'synthetic.xlsx').write_bytes(xlsx_bytes(rows));(path/'synthetic.csv').write_bytes(csv_bytes(rows))
(path/'synthetic-duplicates.xls').write_bytes(xls_bytes([rows[0],rows[0],['Синтетическая дополнительная',str(UUID(int=76)),'','шт']],style='sst'))
def secure_app(environ,start_response):
    environ['wsgi.url_scheme']='https';return app(environ,start_response)
server=make_server('127.0.0.1',0,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2]);server.socket=ctx.wrap_socket(server.socket,server_side=True)
print('DIRECTORY_IMPORT_FIXTURE_READY',server.server_port,flush=True)
server.serve_forever()
