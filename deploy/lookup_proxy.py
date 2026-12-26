"""Optional read-only INN proxy process; not auto-activated."""
import os,json,ssl,time,socket,re,ipaddress
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.request import build_opener,Request,ProxyHandler,HTTPSHandler,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
from lookup_common import LookupError,validate_query,decode_provider
PROVIDER='https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party'
MAX_RESPONSE=524288
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def unique(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise ValueError('duplicate key')
        out[key]=value
    return out
def token_file():
    value=Path('/run/secrets/dadata_token').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[A-Za-z0-9._-]{16,256}',value):raise ValueError('invalid key')
    return value
def provider(inn,kpp,expanded=False):
    try:key=token_file()
    except (OSError,ValueError,UnicodeError):raise LookupError('lookup_unavailable',503)
    payload={'query':inn,'count':10}
    if kpp:payload['kpp']=kpp
    req=Request(PROVIDER,data=json.dumps(payload,ensure_ascii=True).encode(),headers={'Content-Type':'application/json','Accept':'application/json','Authorization':'Token '+key},method='POST')
    try:
        op=build_opener(ProxyHandler({}),HTTPSHandler(context=ssl.create_default_context()),NoRedirect())
        deadline=time.monotonic()+7
        with op.open(req,timeout=4) as r:
            if r.status!=200 or r.headers.get_content_type()!='application/json':raise LookupError('lookup_invalid_response',502)
            result=bytearray()
            while time.monotonic()<deadline:
                chunk=r.read1(8192)
                if not chunk:break
                result.extend(chunk)
                if len(result)>MAX_RESPONSE:raise LookupError('lookup_invalid_response',502)
            else:raise LookupError('lookup_unavailable',503)
        raw=json.loads(result,object_pairs_hook=unique)
        return decode_provider(raw,inn,kpp,expanded=expanded)
    except HTTPError as e:
        if e.code==429:raise LookupError('lookup_throttled',429)
        raise LookupError('lookup_unavailable',503)
    except (URLError,TimeoutError,socket.timeout,OSError):raise LookupError('lookup_unavailable',503)
    except (ValueError,TypeError,UnicodeError) as e:
        if isinstance(e,LookupError):raise
        raise LookupError('lookup_invalid_response',502)
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def log_message(self,*args):pass
    def reply(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_POST(self):
        try:
            if self.path not in ('/lookup','/lookup/v2') or self.client_address[0]!=self.server.app_peer:raise LookupError('not_found',404)
            if self.headers.get('Content-Type')!='application/json' or self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1:raise LookupError('invalid_input')
            n=self.headers['Content-Length']
            if not n.isascii() or not n.isdigit() or len(n)>3 or not 1<=int(n)<=128:raise LookupError('invalid_input')
            raw=self.rfile.read(int(n));d=json.loads(raw,object_pairs_hook=unique)
            if type(d) is not dict or set(d)!={'inn','kpp'}:raise LookupError('invalid_input')
            inn,kpp=validate_query(d['inn'],d['kpp']);self.reply(200,provider(inn,kpp,expanded=True) if self.path=='/lookup/v2' else provider(inn,kpp))
        except LookupError as e:self.reply(e.status,{'error':e.code})
        except (ValueError,TypeError,KeyError,UnicodeError):self.reply(400,{'error':'invalid_input'})
    def setup(self):super().setup();self.connection.settimeout(9)
class QuietServer(HTTPServer):
    def handle_error(self,*args):pass
if __name__=='__main__':
    bind=str(ipaddress.IPv4Address(os.environ['LOOKUP_BIND_IP']));peer=str(ipaddress.IPv4Address(os.environ['LOOKUP_APP_IP']))
    server=QuietServer((bind,8091),Handler);server.app_peer=peer;server.serve_forever()
