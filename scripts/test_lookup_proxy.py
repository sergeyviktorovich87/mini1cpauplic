"""Network-free provider mock and loopback HTTP proxy test (no real INN queried)."""
import importlib.util,json,sys,threading,unittest,socket
from pathlib import Path
from unittest.mock import patch
from urllib.request import build_opener,ProxyHandler,Request
from urllib.error import HTTPError
from io import BytesIO
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'ledger'))
spec=importlib.util.spec_from_file_location('lookup_proxy',root/'deploy/lookup_proxy.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
from lookup_common import LookupError
INN='1234567894'
KPP='123456789'
OGRN='123456789012'+str(int('123456789012')%11%10)
KEY='fixture-test-key-never-real'
def actual_response():
    return {'suggestions':[{'value':'ignore','data':{'type':'LEGAL','inn':INN,'kpp':KPP,'name':{'short_with_opf':'ООО Тест','full_with_opf':'Общество Тест'},'state':{'status':'ACTIVE'},'branch_type':'MAIN','address':{'value':'Тестовый адрес'},'phone':'omit','management':{'name':'Условный Руководитель','post':'Директор'},'ogrn':OGRN}}]}
class ProxyTest(unittest.TestCase):
    @patch.object(mod,'token_file',return_value=KEY)
    @patch.object(mod,'build_opener')
    def test_exact_provider_request_and_minimal_output(self,op,key):
        r=op.return_value.open.return_value.__enter__.return_value;r.status=200;r.headers.get_content_type.return_value='application/json';r.read1.side_effect=[json.dumps(actual_response()).encode(),b'']
        out=mod.provider(INN,KPP)
        req=op.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url,mod.PROVIDER)
        self.assertEqual(json.loads(req.data),{'query':INN,'kpp':KPP,'count':10})
        self.assertEqual(req.get_header('Authorization'),'Token '+KEY)
        self.assertEqual(set(out['found'][0]),{'name','address','inn','kpp','status','branch'})
        self.assertNotIn(KEY,json.dumps(out))
    @patch.object(mod,'token_file',return_value=KEY)
    @patch.object(mod,'build_opener')
    def test_expanded_provider(self,op,key):
        r=op.return_value.open.return_value.__enter__.return_value;r.status=200;r.headers.get_content_type.return_value='application/json';r.read1.side_effect=[json.dumps(actual_response()).encode(),b'']
        out=mod.provider(INN,KPP,expanded=True)
        self.assertEqual(out['found'][0]['registry']['management_name'],'Условный Руководитель')
        self.assertEqual(out['found'][0]['registry']['management_post'],'Директор')
        self.assertEqual(out['found'][0]['registry']['ogrn'],OGRN)
        self.assertNotIn(KEY,json.dumps(out));self.assertNotIn('phone',out['found'][0])
    @patch.object(mod,'token_file',side_effect=OSError())
    @patch.object(mod,'build_opener')
    def test_missing_secret(self,op,key):
        with self.assertRaises(LookupError) as e:mod.provider(INN,KPP)
        self.assertEqual(e.exception.status,503);op.assert_not_called()
    @patch.object(mod,'token_file',return_value=KEY)
    @patch.object(mod,'build_opener')
    def test_timeout_and_no_redirect(self,op,key):
        op.return_value.open.side_effect=socket.timeout()
        with self.assertRaises(LookupError) as e:mod.provider(INN,'')
        self.assertEqual(e.exception.status,503)
        self.assertIsNone(mod.NoRedirect().redirect_request(None,None,302,'found',{},'https://other.invalid'))
    def test_loopback_gates(self):
        srv=mod.QuietServer(('127.0.0.1',0),mod.Handler);srv.app_peer='127.0.0.1';t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        p=build_opener(ProxyHandler({}));base=f'http://127.0.0.1:{srv.server_port}'
        def request(path,payload):
            req=Request(base+path,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
            try:r=p.open(req,timeout=2)
            except HTTPError as e:r=e
            with r:return r.status,json.loads(r.read())
        try:
            with patch.object(mod,'provider',return_value={'found':[],'limited':False}) as provider:
                self.assertEqual(request('/lookup',{'inn':INN,'kpp':''}),(200,{'found':[],'limited':False}))
                provider.assert_called_once_with(INN,'')
                self.assertEqual(request('/lookup',{'inn':INN,'kpp':'','amount':100})[0],400)
                self.assertEqual(request('/else',{'inn':INN,'kpp':''})[0],404)
                self.assertEqual(request('/lookup',{'inn':'0000000000','kpp':''})[0],400)
                srv.app_peer='127.0.0.2'
                self.assertEqual(request('/lookup',{'inn':INN,'kpp':''})[0],404)
                self.assertEqual(provider.call_count,1)
                srv.app_peer='127.0.0.1'
                self.assertEqual(request('/lookup/v2',{'inn':INN,'kpp':''}),(200,{'found':[],'limited':False}))
                provider.assert_called_with(INN,'',expanded=True)
        finally:srv.shutdown();srv.server_close();t.join(timeout=3)
if __name__=='__main__':unittest.main()
