from datetime import date
from unittest.mock import patch
from django.test import TestCase,Client
from .tests import setup_org
from .models import Invoice,InvoiceDraft,Movement,Party,Operation,Membership,OrganizationProfile

class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a,cls.b,cls.oa,cls.ob=setup_org()
        cls.pa=Party.objects.create(organization=cls.oa,name='ООО ЁЛКА')
        cls.pb=Party.objects.create(organization=cls.ob,name='ООО ЁЛКА')
        def inv(org,p,num,total,due=date(2026,1,10),d=date(2026,1,1),status='issued',name=None):
            return Invoice.objects.create(organization=org,party=p,buyer_name=name or p.name,number=num,year=d.year,date=d,due=due,vat='none',total=total,vat_total=0,status=status)
        for n in range(100,220):inv(cls.oa,cls.pa,n,100)
        partial=inv(cls.oa,cls.pa,10,10000,name='Северная Ёлка')
        paid=inv(cls.oa,cls.pa,11,5000,name='Северная Ёлка')
        inv(cls.oa,cls.pa,12,4000,status='void',name='Северная Ёлка')
        inv(cls.oa,cls.pa,13,1500,due=date(2026,2,1),name='Северная Ёлка')
        inv(cls.oa,cls.pa,14,1200,due=date(2026,1,20),name='Северная Ёлка')
        inv(cls.oa,cls.pa,15,2222,due=date(2026,2,10),d=date(2026,2,1))
        inv(cls.ob,cls.pb,10,999999)
        def move(i,kind,v,ref):Movement.objects.create(party=cls.pa,invoice=i,date=date(2026,1,5),kind=kind,value=v,contract='',reference=ref)
        move(partial,'pay',1500,'a');move(partial,'pay',500,'b');move(partial,'sale',10000,'c');move(paid,'pay',5000,'d');move(None,'pay',999999,'unlinked')
        Movement.objects.create(party=cls.pb,date=date(2026,1,5),kind='pay',value=999999,contract='',reference='other')
        for n in range(300,405):
            InvoiceDraft.objects.create(organization=cls.oa,party=cls.pa,data={'party':str(cls.pa.id),'number':n,'date':'2026-01-01','due':'2026-01-10','vat':'none','contract':'','lines':[{'name':'Услуга','unit':'шт','qty':1500,'price':101}]})
        InvoiceDraft.objects.create(organization=cls.ob,party=cls.pb,data={'party':str(cls.pb.id),'number':400,'date':'2026-01-01','due':'2026-01-10','vat':'none','contract':'','lines':[{'name':'Услуга','unit':'шт','qty':1000,'price':10000}]})
    def setUp(self):
        self.c=Client();self.c.force_login(self.a)
        self.base=f'/api/v1/orgs/{self.oa.id}/';self.other=f'/api/v1/orgs/{self.ob.id}/'
    def get(self,path,params=None):
        r=self.c.get(self.base+path,params or {},secure=True);self.assertEqual(r.status_code,200,r.content);return r.json()
    def test_journal_filters_pagination_and_scope(self):
        params = {'register': 'invoices', 'party': str(self.pa.id)}
        result = self.get('summary', params)
        self.assertEqual((result['count'], result['missing_count'], result['drafts_count']), (126, 125, 105))
        self.assertEqual((len(result['rows']), result['rows'][0]['number']), (50, 15))
        self.assertEqual(len(self.get('summary', params | {'page': 3})['rows']), 26)
        january = params | {'from': '2026-01-01', 'to': '2026-01-31', 'q': 'севЕРНая ёлка'}
        self.assertEqual(self.get('summary', january)['count'], 5)
        self.assertEqual(self.get('summary', january | {'missing': 1})['count'], 4)
        for q in ['22,22 ₽', '22.22', '№ 15']:
            rows = self.get('summary', params | {'q': q})['rows']
            self.assertEqual([r['number'] for r in rows], [15])
        self.assertEqual(self.get('summary', params | {'q': '9 999,99 ₽'})['count'], 0)
        self.assertEqual(self.c.get(self.base+'summary', params | {'party': str(self.pb.id)}, secure=True).status_code, 404)
        self.assertEqual(self.c.get(self.other+'summary', params, secure=True).status_code, 404)
        self.assertEqual(Client().get(self.base+'summary', params, secure=True).status_code, 401)
        for bad in [{'register': 'unknown'}, {'from': '2026-02-01', 'to': '2026-01-01'},
                    {'missing': 'yes'}, {'register': 'act', 'missing': 1}, {'page': -1}]:
            self.assertEqual(self.c.get(self.base+'summary', params | bad, secure=True).status_code, 400)
        self.assertFalse(Operation.objects.exists())

    @patch('ledger.dashboard.timezone.localdate',return_value=date(2026,1,20))
    def test_summary_exact_no_writes(self,_):
        rev=self.oa.revision;n=Operation.objects.count();d=self.get('summary',{'month':'2026-01'})
        self.assertEqual((d['total'],d['paid'],d['due'],d['overdue'],d['overdue_count'],d['drafts_count']),(29700,7000,22700,20000,121,105))
        self.assertEqual([x['number'] for x in d['rows']],[219,218,217]);self.assertEqual(d['revision'],rev);self.assertTrue(d['demo']);self.assertTrue(d['profile_ready'])
        self.oa.refresh_from_db();self.assertEqual(self.oa.revision,rev);self.assertEqual(Operation.objects.count(),n)
        empty=self.get('summary',{'month':'2024-12'});self.assertEqual((empty['total'],empty['paid'],empty['due'],empty['overdue'],empty['overdue_count'],empty['drafts_count'],empty['rows']),(0,0,0,0,0,0,[]))
    @patch('ledger.dashboard.timezone.localdate',return_value=date(2026,1,20))
    def test_invoices_filters(self,_):
        p={'month':'2026-01','q':'ёлка'}
        d=self.get('invoices',p|{'page':3});self.assertEqual((d['count'],len(d['rows'])),(125,25))
        self.assertEqual(self.get('invoices',p|{'status':'overdue'})['count'],121)
        self.assertEqual(self.get('invoices',p|{'status':'open'})['count'],123)
        self.assertEqual([r['number'] for r in self.get('invoices',p|{'status':'paid'})['rows']],[11])
        self.assertEqual([r['number'] for r in self.get('invoices',p|{'status':'void'})['rows']],[12])
        self.assertEqual(self.get('invoices',{'q':'сЕвЕрНаЯ ЁЛКА'})['count'],5)
        self.assertIn(10,[r['number'] for r in self.get('invoices',{'q':'10'})['rows']]);self.assertEqual(self.get('invoices',{'q':'%'})['count'],0)
        d=self.get('invoices');self.assertEqual(d['count'],126)
        row=next(r for r in self.get('invoices',{'q':'северная','status':'overdue'})['rows'] if r['number']==10);self.assertEqual((row['total'],row['paid'],row['sold'],row['due']),(10000,2000,10000,8000))
    def test_drafts_and_scope(self):
        d=self.get('drafts',{'month':'2026-01','q':'ёлКа','page':3});self.assertEqual((d['count'],len(d['rows'])),(105,5));self.assertEqual(d['rows'][0]['total'],152);self.assertEqual(d['rows'][0]['buyer'],'ООО ЁЛКА')
        self.assertEqual(self.get('drafts',{'q':'400'})['count'],1)
        self.assertEqual(self.get('buyers',{'q':'ёлКа'})['count'],1)
        Membership.objects.filter(organization=self.oa,user=self.a).update(role='viewer');self.assertEqual(self.get('summary',{'month':'2026-01'})['total'],29700)
        for path in ('summary?month=2026-01','invoices','drafts'):
            self.assertEqual(self.c.get(self.other+path,secure=True).status_code,404)
            self.assertEqual(Client().get(self.base+path,secure=True).status_code,401)
        OrganizationProfile.objects.filter(organization=self.oa).delete()
        for path,params in [('summary',{'month':'2026-01'}),('invoices',{}),('drafts',{})]:
            flags=self.get(path,params);self.assertTrue(flags['demo']);self.assertFalse(flags['profile_ready'])
    def test_invalid_queries(self):
        for path,params in [('summary',{}),('summary',{'month':'2026-13'}),('invoices',{'month':'2026-1'}),('invoices',{'month':'0000-01'}),('invoices',{'status':'bad'}),('invoices',{'q':'x'*181}),('drafts',{'q':'x\ny'}),('drafts',{'page':0})]:
            self.assertEqual(self.c.get(self.base+path,params,secure=True).status_code,400,(path,params))

    @patch('ledger.dashboard.timezone.localdate',return_value=date(2027,1,20))
    def test_december_january_month_boundary_and_collection_scope(self,_):
        def invoice(org,party,num,issued,due,total):
            return Invoice.objects.create(organization=org,party=party,buyer_name=party.name,number=num,year=issued.year,date=issued,due=due,vat='none',total=total,vat_total=0,status='issued')
        dec=invoice(self.oa,self.pa,901,date(2026,12,10),date(2026,12,31),1000000)
        jan=invoice(self.oa,self.pa,902,date(2027,1,3),date(2027,1,31),300000)
        invoice(self.ob,self.pb,903,date(2027,1,3),date(2027,1,10),9999999)
        Movement.objects.create(party=self.pa,invoice=jan,date=date(2027,1,5),kind='pay',value=100000,contract='',reference='synthetic-january-partial')
        rev=self.oa.revision; operations=Operation.objects.count()
        december=self.get('summary',{'month':'2026-12'})
        january=self.get('summary',{'month':'2027-01'})
        self.assertEqual((december['total'],december['paid'],december['due'],december['overdue'],december['overdue_count']),(1000000,0,1000000,1000000,1))
        self.assertEqual((january['total'],january['paid'],january['due'],january['overdue'],january['overdue_count']),(300000,100000,200000,0,0))
        self.assertEqual([x['id'] for x in self.get('invoices',{'month':'2026-12','status':'overdue'})['rows']],[str(dec.id)])
        self.assertEqual([x['id'] for x in self.get('invoices',{'month':'2027-01','status':'open'})['rows']],[str(jan.id)])
        self.assertEqual(self.get('invoices',{'month':'2027-01','status':'overdue'})['count'],0)
        self.oa.refresh_from_db();self.assertEqual(self.oa.revision,rev);self.assertEqual(Operation.objects.count(),operations)
