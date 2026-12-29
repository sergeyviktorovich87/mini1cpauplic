"""Synthetic ordinary API bank import + reviewed read-adapter proof only."""
from dataclasses import replace
from datetime import date
from uuid import uuid4
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from . import models as M
from .test_bank import PROFILE,OWN,file
from .records import valid_inn
from .reconciliation_adapter import collect,preview_reviewed,ReviewBundle,RealizationReview,LegacyReview,ReviewBlocked
from .reconciliation_projection import Opening,Allocation
D=lambda n:date(2026,1,n)

@override_settings(WORKSPACES_ENABLED=False)
class ReconciliationAdapterTests(TestCase):
    def setUp(self):
        self.u=get_user_model().objects.create_user(username='synthetic-reconcile',password='synthetic password')
        self.o=M.Organization.objects.create(name='Synthetic test seller');M.Membership.objects.create(user=self.u,organization=self.o,role='owner')
        M.OrganizationProfile.objects.create(organization=self.o,demo=False,data=PROFILE)
        self.p=M.Party.objects.create(organization=self.o,name='Synthetic customer')
        M.PartyDetails.objects.create(party=self.p,data=dict(name=self.p.name,inn=next('987654321'+str(i) for i in range(10) if valid_inn('987654321'+str(i))),kpp='',address='Synthetic',phone='',email='',contract=''))
        self.c=Client(enforce_csrf_checks=True);self.c.force_login(self.u);self.c.get('/api/v1/session',secure=True)
        self.base=f'/api/v1/orgs/{self.o.pk}';self.csrf=self.c.cookies['csrftoken'].value
        self.import_file(file())
        self.import_file(file(start='02.01.2026',end='04.01.2026',entries=(('02.01.2026',100,1),('02.01.2026',100,1),('04.01.2026',-100,3))))
        self.invoice=self.post('/invoices',dict(party=str(self.p.pk),number=None,date='2026-01-02',due='2026-01-03',vat='none',contract='Contract',lines=[dict(name='Synthetic service',unit='шт',qty=1000,price=10000)]))['id']
        # A second issued invoice is intentionally not an actual realization.
        self.post('/invoices',dict(party=str(self.p.pk),number=None,date='2026-01-02',due='2026-01-03',vat='none',contract='Contract',lines=[dict(name='Unperformed invoice',unit='шт',qty=1000,price=9900)]))
        doc=dict(party=str(self.p.pk),invoice=self.invoice,kind='act',date='2026-01-03',event_date='2026-01-02',number=None,contract='Contract',vat='none',lines=[dict(name='Synthetic service',unit='шт',qty=1000,price=10000,kind='service')],seller_position='Director',seller_name='Seller',buyer_position='Director',buyer_name='Buyer')
        self.actual=self.post('/realizations',dict(draft=None,document=doc))['id'];self.post('/realizations/prepare',dict(draft=self.actual))
        self.draft=self.post('/realizations',dict(draft=None,document=doc|dict(invoice=None)))['id']
        self.legacy_sale=self.post('/movements',dict(party=str(self.p.pk),invoice=self.invoice,kind='sale',date='2026-01-02',value=10000,contract='Contract',reference='Synthetic confirmed legacy sale'))['id']
        self.legacy_pay=self.post('/movements',dict(party=str(self.p.pk),invoice=self.invoice,kind='pay',date='2026-01-02',value=100,contract='Contract',reference='Synthetic confirmed matched receipt'))['id']
    def headers(self):return dict(HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=self.csrf,HTTP_X_MINI_ACTOR=str(self.u.pk))
    def post(self,path,data):
        revision=M.Organization.objects.get(pk=self.o.pk).revision
        r=self.c.post(self.base+path,data|dict(expected_revision=revision),content_type='application/json',secure=True,HTTP_IDEMPOTENCY_KEY=str(uuid4()),**self.headers());self.assertEqual(r.status_code,201,r.content);return r.json()
    def import_file(self,data):
        h=self.headers();pv=self.c.post(self.base+'/bank/preview?account='+OWN,data,content_type='application/octet-stream',secure=True,**h);self.assertEqual(pv.status_code,200,pv.content)
        p=pv.json();h.update(HTTP_X_MINI_BANK_PREVIEW=p['preview_token'],HTTP_X_MINI_BANK_REVISION=str(p['revision']));r=self.c.post(self.base+'/bank/commit?account='+OWN,data,content_type='application/octet-stream',secure=True,**h);self.assertEqual(r.status_code,201,r.content)
    def scan(self):return collect(self.u,self.o.pk,self.p.pk,D(1),D(1),D(4))
    def review(self):
        inv=self.scan();inc=[o for o in inv.operations if o.direction=='in'];out=next(o for o in inv.operations if o.direction=='out');self.assertEqual(len(inc),2)
        p=str(self.p.pk);org=str(self.o.pk)
        allocations=(Allocation('one',inc[0].id,org,p,'pay',100,'receipt-one','Contract',self.legacy_pay),Allocation('two',inc[1].id,org,p,'pay',100,'receipt-two','Contract'),Allocation('refund',out.id,org,p,'refund',100,'refund-proof','Contract',refund_against='one'))
        return ReviewBundle(inv.source_digest,str(self.u.pk),Opening(org,p,D(1),500,'reviewed-opening'), 'inventory-review','actual-review','legacy-review',tuple((a,'bank-continuity-review') for a in inv.accounts),(RealizationReview(self.actual,'actual','actual-confirmation',self.legacy_sale),RealizationReview(self.draft,'not_actual','draft-reviewed')),allocations,())
    def preview(self,r):return preview_reviewed(self.u,self.o.pk,self.p.pk,D(1),D(4),r)
    def fail(self,r,code):
        self.assertFalse(r['ready']);self.assertIsNone(r['start']);self.assertIsNone(r['end']);self.assertEqual(r['rows'],[]);self.assertIn(code,[b['code'] for b in r['blockers']])
    def test_exact_overlap_distinct_receipts_legacy_no_duplicate_and_no_writes(self):
        r=self.review();before=(M.Movement.objects.count(),M.Operation.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.Organization.objects.get(pk=self.o.pk).revision)
        result=self.preview(r);self.assertTrue(result['ready'],result);self.assertEqual((result['start'],result['debit'],result['credit'],result['end'],result['count']),(500,10100,200,10400,4))
        self.assertEqual(self.preview(r),result);self.assertEqual(len({x['id'] for x in result['rows']}),4)
        self.assertEqual(before,(M.Movement.objects.count(),M.Operation.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.Organization.objects.get(pk=self.o.pk).revision))
    def test_unmatched_and_unsigned_exclusion(self):
        r=self.review();self.fail(self.preview(replace(r,allocated=r.allocated[:-1])),'unresolved_bank_operation')
        self.fail(self.preview(replace(r,realization_reviews=r.realization_reviews[:1])),'realization_unreviewed')
        self.fail(self.preview(replace(r,realization_reviews=(r.realization_reviews[0],RealizationReview(self.draft,'actual','wrong')))),'realization_unconfirmed')
    def test_foreign_party_and_revocation(self):
        r=self.review();foreign=M.Party.objects.create(organization=M.Organization.objects.create(name='Other'),name='Other buyer')
        self.fail(self.preview(replace(r,allocated=(replace(r.allocated[0],party=str(foreign.pk)),*r.allocated[1:]))),'source_scope_mismatch')
        M.Membership.objects.filter(user=self.u,organization=self.o).delete();self.fail(self.preview(r),'not_found')
    def test_review_stale_after_ordinary_new_bank_and_legacy_evidence(self):
        r=self.review();M.Movement.objects.create(party=self.p,kind='debit',date=D(3),value=200,contract='Contract',reference='New evidence');self.fail(self.preview(r),'review_stale')
        r=self.review();self.fail(self.preview(r),'legacy_unreviewed')
    def test_gaps_and_orphan_evidence(self):
        r=self.review();a=M.BankAccount.objects.get(organization=self.o);o=M.BankOperation.objects.filter(account=a,direction='in').first()
        M.BankOperation.objects.create(account=a,date=D(3),document_date=D(3),direction='in',amount=100,number='orphan',doc_type=o.doc_type,payer=o.payer,receiver=o.receiver,purpose='orphan',fingerprint='f'*64,occurrence=1)
        self.fail(self.preview(r),'bank_evidence_conflict')
        with self.assertRaises(ReviewBlocked) as e:collect(self.u,self.o.pk,self.p.pk,D(1),D(1),D(5))
        self.assertEqual(e.exception.code,'bank_coverage_gap')
    def test_evidence_digest_changes_even_reviewed_exclusion(self):
        r=self.review();a=self.preview(r);b=self.preview(replace(r,realization_reviews=(r.realization_reviews[0],RealizationReview(self.draft,'not_actual','new explicit review'))));self.assertTrue(a['ready'] and b['ready']);self.assertEqual(a['end'],b['end']);self.assertNotEqual(a['snapshot_digest'],b['snapshot_digest'])
    def test_opening_and_bank_reviews_required(self):
        r=self.review();self.fail(self.preview(replace(r,bank_evidence=())),'bank_review_required');self.fail(self.preview(replace(r,opening=replace(r.opening,evidence=''))),'opening_unconfirmed')

    def test_current_bic_conflict_stops_new_reconciliation(self):
        r=self.review()
        self.assertTrue(self.preview(r)['ready'])
        M.OrganizationProfile.objects.filter(organization=self.o).update(data=PROFILE|{'bic':'112345678','bank':'Synthetic changed bank'})
        with self.assertRaises(ReviewBlocked) as e:
            self.scan()
        self.assertEqual(e.exception.code,'bank_account_identity_conflict')
        self.fail(self.preview(r),'bank_account_identity_conflict')
        self.assertEqual(M.BankAccount.objects.get(organization=self.o).bic,PROFILE['bic'])
        self.assertEqual(M.BankOperation.objects.count(),3)
        M.OrganizationProfile.objects.filter(organization=self.o).update(data=PROFILE)
        self.assertTrue(self.preview(r)['ready'])
