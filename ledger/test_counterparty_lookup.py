import json,socket
from unittest.mock import patch
from urllib.error import HTTPError
from django.test import TestCase,Client,override_settings
from django.contrib.sessions.backends.db import SessionStore
from .tests import setup_org
from .models import OrganizationProfile,Membership,Operation,Party,PartyDetails,LoginWindow,PasskeyAccount,Passkey
from .lookup_common import decode_provider,validate_query,LookupError,validate_safe
from .counterparty_lookup import provider_lookup,LOOKUP_BUSY
INN='1234567894' # checksum-valid synthetic string, NEVER queried on network
KPP1='123456789';KPP2='123456780'
OGRN='123456789012'+str(int('123456789012')%11%10)
def record(kpp=KPP1,inn=INN,status='ACTIVE',branch='MAIN'):
    return {'value':'ignored','data':{'type':'LEGAL','inn':inn,'kpp':kpp,'name':{'short_with_opf':'ООО ТЕСТ','full_with_opf':'Общество с ограниченной ответственностью ТЕСТ'},'state':{'status':status},'branch_type':branch,'address':{'value':'Учебная улица'},'management':{'name':'Синтетический Руководитель','post':'Директор'},'ogrn':OGRN,'phone':'not returned'}}
def result(*items):return {'suggestions':list(items)}
def safe(expanded=False):return decode_provider(result(record(),record(KPP2,branch='BRANCH')),INN,'',expanded=expanded)
class LookupParsingTests(TestCase):
    def test_parser(self):
        rows=safe()['found'];self.assertEqual(len(rows),2);self.assertEqual(set(rows[0]),{'name','inn','kpp','address','status','branch'});self.assertEqual(rows[1]['branch'],'BRANCH');self.assertEqual(decode_provider(result(),INN,'')['found'],[])
        self.assertEqual(decode_provider(result(record(status='LIQUIDATED')),INN,'')['found'][0]['status'],'LIQUIDATED')
        for raw,kpp in [(result(record(inn='0000000000')),''),(result(record()),KPP2),(result(record(status='NEW_UNKNOWN')),''),(result(record(status=[])),''),(result({}),'')]:
            with self.assertRaises(LookupError):decode_provider(raw,INN,kpp)
        for v,k in [('1234567890',''),('0000000000',''),(INN,'not-kpp'),('123456789047',KPP1)]:
            with self.assertRaises(LookupError):validate_query(v,k)
    def test_private_address_omitted_for_entrepreneur(self):
        prefix='1234567890';a=sum(k*int(prefix[j]) for j,k in enumerate([7,2,4,10,3,5,9,4,6,8]))%11%10;prefix+=str(a);b=sum(k*int(prefix[j]) for j,k in enumerate([3,7,2,4,10,3,5,9,4,6,8]))%11%10;inn=prefix+str(b)
        row=record(kpp='',inn=inn);row['data']['type']='INDIVIDUAL';row['data']['address']={'value':'Синтетический частный адрес'};row['data']['fio']={'surname':'Условный','name':'Предприниматель','patronymic':None}
        self.assertEqual(decode_provider(result(row),inn,'')['found'][0]['address'],'')
        expanded=decode_provider(result(row),inn,'',expanded=True)['found'][0]
        self.assertEqual(expanded['address'],'');self.assertEqual(expanded['registry']['management_name'],'');self.assertEqual(expanded['registry']['entrepreneur_name'],'Условный Предприниматель')
    def test_expanded_registry_and_legacy_compatibility(self):
        row=safe(True)['found'][0]
        self.assertEqual(row['registry']['management_name'],'Синтетический Руководитель')
        self.assertEqual(row['registry']['management_post'],'Директор')
        self.assertEqual(row['registry']['ogrn'],OGRN)
        self.assertTrue(row['registry']['full_name'].startswith('Общество'))
        self.assertNotIn('phone',row)
        self.assertNotIn('registry',safe()['found'][0])
        missing=record();missing['data']['management']=None;missing['data']['ogrn']='bad'
        extra=decode_provider(result(missing),INN,'',expanded=True)['found'][0]['registry']
        self.assertEqual(extra['management_name'],'');self.assertEqual(extra['ogrn'],'')
        invalid=safe(True);invalid['found'][0]['registry']['private_phone']='sensitive'
        with self.assertRaises(LookupError):validate_safe(invalid,INN,'')
    @patch('ledger.counterparty_lookup.build_opener')
    def test_v2_404_falls_back_legacy_only(self,op):
        opener=op.return_value
        context=opener.open.return_value
        r=context.__enter__.return_value;r.status=200;r.headers.get_content_type.return_value='application/json';r.read.return_value=json.dumps(safe()).encode()
        opener.open.side_effect=[HTTPError('http://mini1c-lookup:8091/lookup/v2',404,'old',None,None),context]
        self.assertEqual(provider_lookup(INN,''),safe())
        self.assertEqual([x.args[0].full_url for x in opener.open.call_args_list],['http://mini1c-lookup:8091/lookup/v2','http://mini1c-lookup:8091/lookup'])
    @patch('ledger.counterparty_lookup.build_opener')
    def test_transport(self,op):
        response=op.return_value.open.return_value.__enter__.return_value
        response.status=200;response.headers.get_content_type.return_value='application/json';response.read.return_value=json.dumps(safe()).encode()
        self.assertEqual(provider_lookup(INN,''),safe());request=op.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url,'http://mini1c-lookup:8091/lookup/v2');self.assertEqual(json.loads(request.data),{'inn':INN,'kpp':''});self.assertIsNone(request.get_header('Authorization'))
        response.read.return_value=b'{}'
        with self.assertRaises(LookupError):provider_lookup(INN,'')
        op.return_value.open.side_effect=socket.timeout()
        with self.assertRaises(LookupError) as e:provider_lookup(INN,'')
        self.assertEqual(e.exception.status,503)
        op.return_value.open.side_effect=HTTPError('http://mini1c-lookup:8091/lookup',429,'rate',None,None)
        with self.assertRaises(LookupError) as e:provider_lookup(INN,'')
        self.assertEqual(e.exception.status,429)
@override_settings(INN_LOOKUP_ENABLED=True)
class LookupAPITests(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org();self.c=Client(enforce_csrf_checks=True);self.c.force_login(self.a)
        self.c.get('/api/v1/session',secure=True);self.token=self.c.cookies['csrftoken'].value
        self.url=f'/api/v1/orgs/{self.oa.id}/counterparty-lookup';self.other=f'/api/v1/orgs/{self.ob.id}/counterparty-lookup';self.headers={'HTTP_X_MINI_ACTOR':str(self.a.pk)}
    def live(self):OrganizationProfile.objects.filter(organization=self.oa).update(demo=False)
    def post(self,d=None,url=None):return self.c.post(url or self.url,d or {'inn':INN},content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=self.token,**self.headers)
    @patch('ledger.counterparty_lookup.provider_lookup',return_value=safe())
    def test_gates_and_no_save(self,p):
        self.assertEqual(self.c.get(self.url,secure=True,**self.headers).json()['reason'],'organization_not_ready');self.assertFalse(self.c.get(self.url,secure=True,**self.headers).json()['enabled']);self.assertEqual(self.post().status_code,403);p.assert_not_called();self.live()
        with override_settings(INN_LOOKUP_ENABLED=False):
            self.assertEqual(self.c.get(self.url,secure=True,**self.headers).json()['reason'],'not_configured');self.assertFalse(self.c.get(self.url,secure=True,**self.headers).json()['enabled']);self.assertEqual(self.post().status_code,503);p.assert_not_called()
        self.assertEqual(self.c.get(self.url,secure=True,**self.headers).json()['reason'],'ready');self.assertTrue(self.c.get(self.url,secure=True,**self.headers).json()['enabled']);p.assert_not_called()
        self.assertEqual(self.post(url=self.other).status_code,404);self.assertEqual(self.c.post(self.url,{'inn':INN},content_type='application/json',secure=True,**self.headers).status_code,403)
        self.assertEqual(self.post({'inn':'0000000000'}).status_code,400);self.assertEqual(self.post({'inn':INN,'phone':'extra'}).status_code,400);p.assert_not_called()
        self.assertEqual(self.c.get(self.url,secure=True).status_code,401);self.assertEqual(Client().get(self.url,secure=True).status_code,401)
        r=self.post();self.assertEqual(r.status_code,200);self.assertEqual(r.json()['found'],safe()['found']);p.assert_called_once_with(INN,'')
        self.oa.refresh_from_db();self.assertEqual(self.oa.revision,0);self.assertEqual(Party.objects.count(),0);self.assertEqual(PartyDetails.objects.count(),0);self.assertEqual(Operation.objects.count(),0)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role='viewer');self.assertEqual(self.post().status_code,403);self.assertEqual(self.c.get(self.url,secure=True,**self.headers).status_code,403)
    @patch('ledger.counterparty_lookup.provider_lookup',return_value={'found':[],'limited':False})
    def test_rate_and_revoke(self,p):
        self.live()
        for i in range(20):self.assertEqual(self.post().status_code,200)
        r=self.post();self.assertEqual(r.status_code,429);self.assertEqual(r['Retry-After'],'900');self.assertEqual(p.call_count,20)
        LoginWindow.objects.all().delete()
        def revoke(*args):Membership.objects.filter(user=self.a,organization=self.oa).update(role='viewer');return safe()
        p.side_effect=revoke;self.assertEqual(self.post().status_code,403)
    @patch('ledger.counterparty_lookup.provider_lookup',side_effect=LookupError('lookup_unavailable',503))
    def test_unavailable_no_token_or_proxy(self,p):
        self.live();r=self.post();self.assertEqual(r.status_code,503);self.assertEqual(r.json()['error'],'lookup_unavailable');self.assertEqual(Party.objects.count(),0)

    @patch('ledger.counterparty_lookup.provider_lookup',return_value={'found':[],'limited':False})
    def test_slow_provider_cannot_consume_all_worker_threads(self,p):
        self.live();self.assertTrue(LOOKUP_BUSY.acquire(blocking=False))
        try:
            r=self.post();self.assertEqual((r.status_code,r.json()['error']),(503,'lookup_busy'));p.assert_not_called()
        finally:LOOKUP_BUSY.release()
        self.assertEqual(self.post().status_code,200);p.assert_called_once()

    @patch('ledger.counterparty_lookup.provider_lookup')
    def test_logout_during_provider(self,p):
        self.live();key=self.c.session.session_key
        def revoke(*args):SessionStore(session_key=key).delete();return safe()
        p.side_effect=revoke;r=self.post();self.assertEqual((r.status_code,r.json()['error']),(401,'authentication_required'));self.assertNotIn('found',r.json())
    @patch('ledger.counterparty_lookup.provider_lookup')
    def test_password_change_during_provider(self,p):
        self.live()
        def revoke(*args):
            self.a.set_password('new-synthetic-long-password');self.a.save(update_fields=['password']);return safe()
        p.side_effect=revoke;r=self.post();self.assertEqual((r.status_code,r.json()['error']),(401,'authentication_required'));self.assertNotIn('found',r.json())
    @patch('ledger.counterparty_lookup.provider_lookup')
    def test_passkey_revoke_during_provider(self,p):
        self.live();account=PasskeyAccount.objects.create(user=self.a)
        key=Passkey.objects.create(account=account,credential_id=b'synth-id',public_key=b'synth-key',label='Test')
        session=self.c.session;session['mini_passkey_id']=str(key.id);session.save()
        p.return_value=safe();self.assertEqual(self.post().status_code,200)
        def revoke(*args):Passkey.objects.filter(pk=key.id).update(revoked=True);return safe()
        p.side_effect=revoke;r=self.post();self.assertEqual((r.status_code,r.json()['error']),(401,'passkey_revoked'));self.assertNotIn('found',r.json())
