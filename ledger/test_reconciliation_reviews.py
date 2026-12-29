"""Synthetic ordinary API evidence import, confirmation and frozen calculation proof."""
from uuid import uuid4
from django.db import IntegrityError,connection,transaction
from django.test import override_settings
from . import models as M
from .test_reconciliation_adapter import ReconciliationAdapterTests,D

@override_settings(WORKSPACES_ENABLED=False)
class ReviewPersistenceTests(ReconciliationAdapterTests):
    def request(self,path,payload=None,key=None):
        if payload is None:return self.c.get(self.base+'/bank/reconciliation/'+path,secure=True,HTTP_X_MINI_ACTOR=str(self.u.pk))
        data=dict(expected_revision=M.Organization.objects.get(pk=self.o.pk).revision)|payload
        return self.c.post(self.base+'/bank/reconciliation/'+path,data,content_type='application/json',secure=True,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),**self.headers())
    def payload(self):
        p=self.request(f'inventory?party={self.p.pk}&baseline=2026-01-01&from=2026-01-01&to=2026-01-04')
        self.assertEqual(p.status_code,200,p.content);self.assertEqual(len(p.json()['operations']),3)
        r=self.review();self.assertEqual(r.source_digest,p.json()['source_digest'])
        allocation_ids={x.id:str(uuid4()) for x in r.allocated}
        return {'party':str(self.p.pk),'baseline':'2026-01-01','from':'2026-01-01','to':'2026-01-04','source_digest':r.source_digest,'opening_balance':r.opening.balance,'opening_evidence':r.opening.evidence,'account_inventory_evidence':r.account_inventory_evidence,'realization_evidence':r.realization_evidence,'legacy_evidence':r.legacy_evidence,'bank_evidence':[dict(account=a,evidence=e) for a,e in r.bank_evidence],'realization_reviews':[dict(document=x.document_id,disposition=x.disposition,evidence=x.evidence,legacy=x.legacy_id) for x in r.realization_reviews],'allocated':[dict(id=allocation_ids[x.id],operation=x.operation,party=x.party,kind=x.kind,value=x.value,evidence=x.confirmation,contract=x.contract,legacy=x.legacy,refund_against=allocation_ids[x.refund_against] if x.refund_against else None) for x in r.allocated],'standalone':[dict(movement=x.movement_id,evidence=x.evidence) for x in r.standalone]}
    def confirm(self):
        x=self.request('review',self.payload());self.assertEqual(x.status_code,201,x.content);return x.json()
    def save(self,r):
        x=self.request('snapshot',dict(review=r['id'],snapshot_digest=r['snapshot_digest']));self.assertEqual(x.status_code,201,x.content);return x.json()
    def test_persistent_snapshot_and_idempotency_no_posting(self):
        from reportlab import rl_config
        from unittest.mock import patch
        old_id=self.post('/statement-documents',dict(document=None,party=str(self.p.pk),number=None,date='2026-01-04',**{'from':'2026-01-01','to':'2026-01-04'},contract='Contract'))['id']
        old_doc=M.StatementDocument.objects.get(pk=old_id).data
        def old_pdf():
            with patch.object(rl_config,'invariant',1):
                x=self.c.get(self.base+'/statement-documents/'+old_id+'/pdf',{'revision':M.Organization.objects.get(pk=self.o.pk).revision},secure=True,HTTP_X_MINI_ACTOR=str(self.u.pk));self.assertEqual(x.status_code,200,x.content[:100]);return x.content
        original_pdf=old_pdf()
        counts=(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count())
        p=self.payload();p['expected_revision']=M.Organization.objects.get(pk=self.o.pk).revision;key=uuid4();r=self.request('review',p,key);self.assertEqual(r.status_code,201,r.content);r=r.json()
        replay=self.request('review',p,key);self.assertEqual(replay.status_code,200);self.assertEqual(replay.json(),r)
        rr=self.request('review/'+r['id']);self.assertEqual(rr.status_code,200,rr.content);self.assertEqual(rr.json()['evidence']['source_digest'],p['source_digest']);self.assertFalse(rr.json()['stale'])
        s=dict(review=r['id'],snapshot_digest=r['snapshot_digest'],expected_revision=M.Organization.objects.get(pk=self.o.pk).revision);key2=uuid4();saved=self.request('snapshot',s,key2);self.assertEqual(saved.status_code,201,saved.content);saved=saved.json()
        again=self.request('snapshot',s,key2);self.assertEqual(again.status_code,200);self.assertEqual(again.json(),saved)
        self.assertEqual(self.request('snapshot',dict(review=r['id'],snapshot_digest=r['snapshot_digest'])).status_code,409)
        detail=self.request('snapshot/'+saved['id']);self.assertEqual(detail.status_code,200,detail.content);d=detail.json()['data'];self.assertEqual((d['start'],d['debit'],d['credit'],d['end'],d['count']),(500,10100,200,10400,4))
        self.assertEqual(counts,(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count()))
        self.post('/movements',dict(party=str(self.p.pk),invoice=None,kind='debit',date='2026-01-03',value=200,contract='Contract',reference='Later real movement'))
        self.assertEqual(self.request('snapshot/'+saved['id']).json(),detail.json());self.assertEqual(M.StatementDocument.objects.get(pk=old_id).data,old_doc);self.assertEqual(old_pdf(),original_pdf)
        self.assertEqual(M.BankReconciliationReview.objects.count(),1);self.assertEqual(M.BankReconciliationSnapshot.objects.count(),1)
    def test_unresolved_confirmation_no_saved_records(self):
        payload=self.payload();payload['allocated']=payload['allocated'][:-1];r=self.request('review',payload);self.assertEqual(r.status_code,409,r.content);self.assertEqual(r.json()['error'],'unresolved_bank_operation');self.assertEqual(M.BankReconciliationReview.objects.count(),0)
    def test_stale_review_on_revision(self):
        r=self.confirm();self.post('/movements',dict(party=str(self.p.pk),invoice=None,kind='debit',date='2026-01-03',value=200,contract='Contract',reference='New ordinary movement'));res=self.request('snapshot',dict(review=r['id'],snapshot_digest=r['snapshot_digest']));self.assertEqual((res.status_code,res.json()['error']),(409,'review_stale'));self.assertFalse(M.BankReconciliationSnapshot.objects.exists())
    def test_stale_review_without_revision_bump(self):
        r=self.confirm();M.Movement.objects.create(party=self.p,kind='debit',date=D(3),value=200,contract='Contract',reference='New direct evidence')
        self.assertTrue(self.request('review/'+r['id']).json()['stale'])
        res=self.request('snapshot',dict(review=r['id'],snapshot_digest=r['snapshot_digest']));self.assertEqual((res.status_code,res.json()['error']),(409,'review_stale'));self.assertFalse(M.BankReconciliationSnapshot.objects.exists())
    def test_actor_scope_and_revocation(self):
        r=self.confirm();saved=self.save(r)
        other=M.Organization.objects.create(name='Other');M.Membership.objects.create(user=self.u,organization=other,role='owner')
        x=self.c.get(f'/api/v1/orgs/{other.pk}/bank/reconciliation/snapshot/{saved["id"]}',secure=True,HTTP_X_MINI_ACTOR=str(self.u.pk));self.assertEqual(x.status_code,404)
        self.assertEqual(self.c.get(self.base+'/bank/reconciliation/snapshot/'+saved['id'],secure=True).status_code,401)
        M.Membership.objects.filter(user=self.u,organization=self.o).update(role='viewer');self.assertEqual(self.request('snapshot/'+saved['id']).status_code,403)
    def test_database_guards_immutable_even_replace(self):
        r=self.confirm();saved=self.save(r);rr=M.BankReconciliationReview.objects.get(pk=r['id']);ss=M.BankReconciliationSnapshot.objects.get(pk=saved['id'])
        for model in (M.BankReconciliationReview,M.BankReconciliationSnapshot):
            with self.assertRaises(IntegrityError),transaction.atomic():model.objects.all().delete()
            with self.assertRaises(IntegrityError),transaction.atomic():model.objects.all().update(created_at=rr.created_at)
            table=model._meta.db_table
            with self.assertRaises(IntegrityError),transaction.atomic():connection.cursor().execute(f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}')
        self.assertEqual(M.BankReconciliationSnapshot.objects.get(pk=ss.pk).data,ss.data)

    def test_conflicting_confirmed_disposition_cannot_be_reassigned(self):
        payload=self.payload();first=self.request('review',payload);self.assertEqual(first.status_code,201,first.content)
        # Same two genuine receipts, same total; one operation's evidence changed.
        changed=dict(payload,allocated=[dict(x) for x in payload['allocated']]);changed['allocated'][1]['evidence']='Different review evidence'
        self.assertEqual(M.BankReconciliationReview.objects.count(),1)
        reply=self.request('review',changed);self.assertEqual((reply.status_code,reply.json()['error']),(409,'review_disposition_conflict'))
        # Confirm identical immutable decisions at current source with fresh key:
        # new calculation revision is valid, but no altered allocation occurs.
        again=self.request('review',payload);self.assertEqual(again.status_code,201,again.content)
        self.assertEqual(M.BankReconciliationReview.objects.count(),2)

    def test_confirmed_receipt_cannot_be_reallocated_to_second_buyer(self):
        payload=self.payload();first=self.request('review',payload);self.assertEqual(first.status_code,201,first.content)
        other=M.Party.objects.create(organization=self.o,name='Second buyer')
        scan=self.request(f'inventory?party={other.pk}&baseline=2026-01-01&from=2026-01-01&to=2026-01-04');self.assertEqual(scan.status_code,200,scan.content)
        changed=dict(payload,party=str(other.pk),source_digest=scan.json()['source_digest'],allocated=[dict(x) for x in payload['allocated']]);changed['allocated'][1]['party']=str(other.pk)
        reply=self.request('review',changed);self.assertEqual((reply.status_code,reply.json()['error']),(409,'review_disposition_conflict'))
        self.assertEqual(M.BankReconciliationReview.objects.count(),1)

    def test_canonical_opening_rejects_rebased_history(self):
        p=self.payload()
        first=self.request('review',p);self.assertEqual(first.status_code,201,first.content)
        saved=self.save(first.json())
        frozen=self.request('snapshot/'+saved['id']).json()
        counts=(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count())
        scan=self.request(f'inventory?party={self.p.pk}&baseline=2026-01-02&from=2026-01-02&to=2026-01-04')
        self.assertEqual(scan.status_code,200,scan.content)
        rebased=dict(p,baseline='2026-01-02',**{'from':'2026-01-02'},source_digest=scan.json()['source_digest'],opening_balance=999)
        result=self.request('review',rebased)
        assert (result.status_code,result.json().get('error'))==(409,'review_disposition_conflict'), (result.status_code,result.content)
        # Even the same opening amount may not adopt another baseline.
        rebased['opening_balance']=p['opening_balance']
        self.assertEqual(self.request('review',rebased).status_code,409)
        self.assertEqual(M.BankReconciliationReview.objects.count(),1)
        self.assertEqual(self.request('snapshot/'+saved['id']).json(),frozen)
        self.assertEqual(counts,(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count()))

    def test_fixed_baseline_rolls_forward_and_other_party_independent(self):
        p=self.payload()
        first=self.request('review',p);self.assertEqual(first.status_code,201,first.content)
        original=self.save(first.json())
        counts=(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count())
        scan=self.request(f'inventory?party={self.p.pk}&baseline=2026-01-01&from=2026-01-03&to=2026-01-04')
        self.assertEqual(scan.status_code,200,scan.content)
        later=self.request('review',dict(p,**{'from':'2026-01-03'},source_digest=scan.json()['source_digest']))
        self.assertEqual(later.status_code,201,later.content)
        saved=self.save(later.json())
        d=self.request('snapshot/'+saved['id']).json()['data']
        self.assertEqual((d['start'],d['debit'],d['credit'],d['end'],d['count']),(10300,100,0,10400,1))
        self.assertEqual(self.request('snapshot/'+original['id']).json()['data']['end'],10400)
        other=M.Party.objects.create(organization=self.o,name='Another buyer')
        scan=self.request(f'inventory?party={other.pk}&baseline=2026-01-02&from=2026-01-02&to=2026-01-04')
        self.assertEqual(scan.status_code,200,scan.content)
        unrelated=self.request('review',dict(p,party=str(other.pk),baseline='2026-01-02',**{'from':'2026-01-02'},source_digest=scan.json()['source_digest'],opening_balance=999))
        self.assertEqual(unrelated.status_code,201,unrelated.content)
        d2=self.request('snapshot/'+self.save(unrelated.json())['id']).json()['data']
        self.assertEqual((d2['start'],d2['debit'],d2['credit'],d2['end'],d2['count']),(999,0,0,999,0))
        self.assertEqual(counts,(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count()))
