"""Synthetic local HTTPS fixture only; no source workbook or financial data."""
import os, ssl, sys, hashlib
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
class CommitReadAudit:
    # Observe the real parser's WSGI reads without changing the body, providing
    # a byte-level proof even when Playwright omits a Blob from postDataBuffer.
    def __init__(self,stream):self.stream=stream;self.sha=hashlib.sha256();self.size=0
    def _seen(self,data):self.sha.update(data);self.size+=len(data);return data
    def read(self,*args):return self._seen(self.stream.read(*args))
    def readline(self,*args):return self._seen(self.stream.readline(*args))

lost_success_enabled=os.environ.get('MINI_IMPORT_SIMULATE_LOST_SUCCESS')=='1'
lost_success_sent=False

def secure_app(environ,start_response):
    global lost_success_sent
    environ['wsgi.url_scheme']='https'
    if environ.get('REQUEST_METHOD')!='POST' or not environ.get('PATH_INFO','').endswith('/directory-import/commit'):
        return app(environ,start_response)
    observed=CommitReadAudit(environ['wsgi.input']);environ['wsgi.input']=observed
    drop=False
    def record(status,headers,exc_info=None):
        nonlocal drop
        # Observe the real, unchanged Django handler after its commit. Only
        # synthetic body SHA, length and actual HTTP status enter the proof.
        print('DIRECTORY_IMPORT_COMMIT_BYTES',status.split()[0],observed.size,observed.sha.hexdigest(),flush=True)
        if lost_success_enabled and not lost_success_sent and status.split()[0]=='201':
            drop=True
            # Django returns a response iterable and does not use this WSGI
            # write callback. Do not send its original successful receipt.
            return lambda chunk:None
        return start_response(status,headers,exc_info)
    result=app(environ,record)
    if not drop:return result
    # Application has returned after real transaction commit. Corrupt only
    # the first synthetic successful receipt, not the request or database.
    # The native browser sees 201 with an empty JSON body, causing the app's
    # genuine invalid-response/uncertain path. No Playwright Blob forwarding.
    if hasattr(result,'close'):result.close()
    lost_success_sent=True
    print('DIRECTORY_IMPORT_LOST_SUCCESS_SIMULATED',flush=True)
    start_response('201 Created',[('Content-Type','application/json'),('Content-Length','0'),('Cache-Control','private, no-store')])
    return [b'']
server=make_server('127.0.0.1',0,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2]);server.socket=ctx.wrap_socket(server.socket,server_side=True)
print('DIRECTORY_IMPORT_FIXTURE_READY',server.server_port,flush=True)
server.serve_forever()
