"""Synthetic public-format statement tests, with no external bank data."""
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from .models import BankAccount,BankOperation,BankStatementImport,BankStatementItem,Organization,Membership,OrganizationProfile,Movement,Invoice
from .bank_parser import parse, BankError
from .records import account_valid,valid_inn

BIC='012345678'
def make_account(prefix,corr=False):
    return next(prefix+str(i) for i in range(10) if account_valid(BIC,prefix+str(i),corr))
OWN=make_account('4080281000000000000')
OTHER=make_account('4080281000000000001')
CORR=make_account('3010181000000000000',True)
INN=next('123456789'+str(i) for i in range(10) if valid_inn('123456789'+str(i)))
PROFILE=dict(name='Synthetic test seller',inn=INN,kpp='123456789',address='Test',bank='Synthetic bank',bic=BIC,acc=OWN,corr=CORR,vat='none',days=0,sign='')

def file(start='01.01.2026',end='03.01.2026',opening=10000,entries=(('02.01.2026',100,1),('02.01.2026',100,1)),utf=False):
    def money(n):return f'{n//100}.{n%100:02d}'
    incoming=sum(x[1] for x in entries if x[1]>0);outgoing=-sum(x[1] for x in entries if x[1]<0)
    lines=['1CClientBankExchange','ВерсияФормата=1.03','Кодировка='+('UTF-8' if utf else 'Windows'),'СекцияРасчСчет','РасчСчет='+OWN,'ДатаНачала='+start,'ДатаКонца='+end,'НачальныйОстаток='+money(opening),'КонечныйОстаток='+money(opening+incoming-outgoing),'ВсегоПоступило='+money(incoming),'ВсегоСписано='+money(outgoing),'КонецРасчСчет']
    for d,amt,n in entries:
        payer=OWN if amt<0 else OTHER;receiver=OTHER if amt<0 else OWN
        lines+=['СекцияДокумент=Платежное поручение','Номер='+str(n),'Дата='+d,('ДатаСписано=' if amt<0 else 'ДатаПоступило=')+d,'ПлательщикРасчСчет='+payer,'ПолучательРасчСчет='+receiver,'Плательщик1=Плательщик','Получатель1=Получатель','Сумма='+money(abs(amt)),'НазначениеПлатежа=Оплата','КонецДокумента']
    return ('\r\n'.join(lines+['КонецФайла'])+'\r\n').encode('utf-8-sig' if utf else 'cp1251')

@override_settings(WORKSPACES_ENABLED=False)
class BankTests(TestCase):
    def setUp(self):
        self.u=get_user_model().objects.create_user(username='synthetic',password='synthetic password')
        self.o=Organization.objects.create(name='Synthetic A')
        Membership.objects.create(user=self.u,organization=self.o,role='owner')
        OrganizationProfile.objects.create(organization=self.o,demo=False,data=PROFILE)
        self.c=Client(enforce_csrf_checks=True);self.c.force_login(self.u);self.c.get('/api/v1/session',secure=True)
        self.csrf=self.c.cookies['csrftoken'].value
        self.base=f'/api/v1/orgs/{self.o.id}/bank'
    def post(self,which,data,preview=None):
        hdr=dict(HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=self.csrf,HTTP_X_MINI_ACTOR=str(self.u.pk))
        if preview:hdr.update(HTTP_X_MINI_BANK_PREVIEW=preview['preview_token'],HTTP_X_MINI_BANK_REVISION=str(preview['revision']))
        return self.c.post(self.base+'/'+which+'?account='+OWN,data,content_type='application/octet-stream',secure=True,**hdr)
    def import_file(self,data):
        r=self.post('preview',data);self.assertEqual(r.status_code,200,r.content)
        r=self.post('commit',data,r.json());self.assertEqual(r.status_code,201,r.content);return r.json()
    def test_preview_commit_retry_duplicate_and_journal(self):
        raw=file();pv=self.post('preview',raw);self.assertEqual(pv.status_code,200,pv.content)
        p=pv.json();self.assertEqual(p['new_count'],2);self.assertEqual(BankOperation.objects.count(),0)
        r=self.post('commit',raw,p);self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(BankOperation.objects.count(),2);self.assertEqual(Movement.objects.count(),0);self.assertEqual(Invoice.objects.count(),0)
        self.assertEqual(set(BankOperation.objects.values_list('occurrence',flat=True)),{1,2})
        self.assertEqual(BankStatementItem.objects.count(),2)
        r=self.post('commit',raw,p);self.assertEqual(r.status_code,200,r.content);self.assertTrue(r.json()['already_imported'])
        q=self.c.get(self.base+'/journal?account='+OWN+'&from=2026-01-02&to=2026-01-03',secure=True)
        self.assertEqual(q.status_code,200,q.content)
        j=q.json();self.assertEqual((j['total'],j['opening'],j['closing'],j['incoming'],j['outgoing'],j['coverage_complete']),(2,10000,10200,200,0,True))
    def test_encoding_exact_repeat(self):
        self.import_file(file())
        r=self.post('preview',file(utf=True));self.assertEqual(r.status_code,200,r.content)
        self.assertTrue(r.json()['already_imported'])
        self.assertEqual(self.post('commit',file(utf=True),r.json()).status_code,200)
        self.assertEqual(BankStatementImport.objects.count(),1)
    def test_overlap_identical_multi_and_new(self):
        self.import_file(file())
        raw=file(start='02.01.2026',end='04.01.2026',entries=(('02.01.2026',100,1),('02.01.2026',100,1),('04.01.2026',-100,3)))
        r=self.import_file(raw);self.assertEqual((r['existing_count'],r['new_count']),(2,1))
        self.assertEqual(BankOperation.objects.count(),3)
        self.assertEqual(BankStatementItem.objects.count(),5)
    def test_overlap_and_adjacent_balance_conflict(self):
        self.import_file(file())
        for raw in [file(start='02.01.2026',end='04.01.2026',entries=(('02.01.2026',100,1),)),file(start='04.01.2026',end='05.01.2026',opening=10100,entries=())]:
            r=self.post('preview',raw);self.assertEqual(r.status_code,409,r.content);self.assertEqual(r.json()['error'],'bank_overlap_conflict')
        self.assertEqual(BankOperation.objects.count(),2)
    def test_malformed_data(self):
        d=file().decode('cp1251')
        for s in (d.replace('ДатаПоступило=02.01.2026\r\n',''),d.replace('КонечныйОстаток=102.00','КонечныйОстаток=103.00'),d.replace('Сумма=1.00','Сумма=1.001'),d.replace('ДатаПоступило=02.01.2026','ДатаПоступило=04.01.2026')):
            with self.assertRaises(BankError):parse(s.encode('cp1251'),OWN)
    def test_large_valid_binary(self):
        raw=file(entries=tuple(('02.01.2026',1,n) for n in range(1500)))
        self.assertGreater(len(raw),131072)
        p=self.post('preview',raw);self.assertEqual(p.status_code,200,p.content)
        self.assertEqual(p.json()['count'],1500)
        r=self.post('commit',raw,p.json());self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(BankOperation.objects.count(),1500)
    def test_documented_missing_kpp_marker_preserves_evidence(self):
        # Entirely synthetic substitute, no bank export bytes in fixture.
        entries=(('02.01.2026',100,1),('02.01.2026',100,1),('03.01.2026',-50,2))
        plain=file(entries=entries)
        body=plain.decode('cp1251').replace('Плательщик1=Плательщик','ПлательщикКПП=0\r\nПлательщик1=Плательщик').replace('Получатель1=Получатель','ПолучательКПП=0\r\nПолучатель1=Получатель')
        raw=body.encode('cp1251')
        p=parse(raw,OWN)
        self.assertEqual(len(p.rows),3)
        self.assertEqual((p.opening,p.incoming,p.outgoing,p.closing),(10000,200,50,10150))
        self.assertTrue(all(r['payer']['kpp']=='' and r['receiver']['kpp']=='' for r in p.rows))
        # Raw normalized-source fingerprint still distinguishes a changed file
        # marker: do not auto-collapse contradictory representations in overlap.
        self.assertNotEqual(p.content_hash,parse(plain,OWN).content_hash)
        first=self.import_file(raw);self.assertEqual(first['new_count'],3)
        self.assertEqual(BankOperation.objects.count(),3)
        self.assertEqual(BankStatementItem.objects.count(),3)
        self.assertEqual(Movement.objects.count(),0);self.assertEqual(Invoice.objects.count(),0)
        q=self.c.get(self.base+'/journal?account='+OWN+'&from=2026-01-01&to=2026-01-03',secure=True)
        self.assertEqual(q.status_code,200,q.content)
        self.assertEqual(q.json()['total'],3)
        self.assertTrue(all(x['review_status']=='unmatched' for x in q.json()['operations']))
        pv=self.post('preview',raw);self.assertEqual(pv.status_code,200,pv.content)
        self.assertTrue(pv.json()['already_imported'])
        # Different marker representation requires review rather than silently
        # rewriting or collapsing the existing evidence.
        changed=self.post('preview',plain);self.assertEqual(changed.status_code,409,changed.content)
        self.assertEqual(changed.json()['error'],'bank_overlap_conflict')
    def test_kpp_marker_does_not_weaken_other_checks(self):
        body=file().decode('cp1251')
        def with_field(field,value):
            return body.replace('Плательщик1=Плательщик',field+'='+value+'\r\nПлательщик1=Плательщик').encode('cp1251')
        for field,value in [('ПлательщикКПП','00'),('ПлательщикКПП','123'),('ПлательщикКПП','0 '),('ПлательщикКПП','A12345678'),('ПлательщикИНН','0'),('ПлательщикБИК','0')]:
            with self.assertRaises(BankError):parse(with_field(field,value),OWN)
        good=with_field('ПлательщикКПП','0').decode('cp1251')
        for s in (good.replace('ПолучательРасчСчет='+OWN,'ПолучательРасчСчет='+OTHER),good.replace('КонечныйОстаток=102.00','КонечныйОстаток=103.00'),good.replace('ДатаПоступило=02.01.2026\r\n','')):
            with self.assertRaises(BankError):parse(s.encode('cp1251'),OWN)

    def change_bic(self,bic):
        self.assertTrue(account_valid(bic,OWN))
        self.assertTrue(account_valid(bic,CORR,True))
        OrganizationProfile.objects.filter(organization=self.o).update(data=PROFILE|{'bic':bic,'bank':'Synthetic changed bank'})
        self.o.refresh_from_db();self.o.revision+=1;self.o.save(update_fields=['revision'])

    def test_same_number_changed_bic_fails_closed_but_history_readable(self):
        old=file();self.import_file(old)
        self.change_bic('112345678')
        new=file(start='04.01.2026',end='05.01.2026',opening=10200,entries=(('04.01.2026',101,2),))
        new=new.decode('cp1251').replace('Получатель1=Получатель','ПолучательБИК=112345678\r\nПолучатель1=Получатель').encode('cp1251')
        for raw in (new,old):
            p=self.post('preview',raw);self.assertEqual(p.status_code,409,p.content);self.assertEqual(p.json()['error'],'bank_account_identity_conflict')
        result=self.c.get(self.base+'/accounts',secure=True).json()['accounts']
        self.assertEqual(len(result),1)
        self.assertEqual((result[0]['bic'],result[0]['bank'],result[0]['active'],result[0]['identity_conflict']),(BIC,PROFILE['bank'],False,True))
        q=self.c.get(self.base+'/journal?account='+OWN+'&from=2026-01-01&to=2026-01-03',secure=True)
        self.assertEqual(q.status_code,200,q.content)
        self.assertEqual((q.json()['total'],q.json()['closing'],q.json()['coverage_complete']),(2,10200,True))
        self.assertEqual(BankStatementImport.objects.count(),1)
        # Another organization with the same account number may independently import.
        other=Organization.objects.create(name='Synthetic B')
        Membership.objects.create(user=self.u,organization=other,role='owner')
        OrganizationProfile.objects.create(organization=other,demo=False,data=PROFILE|{'bic':'112345678'})
        self.base=f'/api/v1/orgs/{other.id}/bank'
        self.import_file(new)
        self.assertEqual(BankAccount.objects.get(organization=other).bic,'112345678')
        self.assertEqual(BankAccount.objects.get(organization=self.o).bic,BIC)

    def test_commit_cannot_replay_exact_tokens_across_changed_bank_identity(self):
        raw=file()
        # A preview under the new BIC before saving any evidence is legitimate.
        self.change_bic('112345678')
        p=self.post('preview',raw);self.assertEqual(p.status_code,200,p.content)
        alternate=p.json()
        self.change_bic(BIC);self.import_file(raw)
        self.change_bic('112345678')
        # Same bytes, same actor/session and current profile BIC, but an older
        # identity now owns the exact evidence. Never take the exact retry shortcut.
        r=self.post('commit',raw,alternate)
        self.assertEqual(r.status_code,409,r.content)
        self.assertEqual(r.json()['error'],'bank_account_identity_conflict')
        self.assertEqual(BankStatementImport.objects.count(),1)
        self.assertEqual(BankOperation.objects.count(),2)
        self.change_bic(BIC)
        p=self.post('preview',raw);self.assertEqual(p.status_code,200,p.content)
        self.assertTrue(p.json()['already_imported'])
        self.assertEqual(self.post('commit',raw,p.json()).status_code,200)
