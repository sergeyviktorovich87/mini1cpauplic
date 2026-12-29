"""Source-only review endpoints on provisional bank branch. No postings, no PDF.
Explicit human attestation of reviewed records; not external evidence validation.
One immutable approved review, then separate structured snapshot confirmation.
"""
import re
from django.db import IntegrityError,OperationalError,transaction
from django.views.decorators.http import require_GET,require_POST
from . import models as M
from .bank import protect,result_error,BankError
from .finance import Reject,mutation,day,uuid,integer,string
from .bank_parser import digest
from .reconciliation_adapter import collect,preview_reviewed,ReviewBundle,RealizationReview,LegacyReview,ReviewBlocked
from .reconciliation_projection import Opening,Allocation
from .views import reply

MAX_REVIEWS=1500
MAX_TEXT=180
MAX_BAL=10**15

def need(ok,code='invalid_review',status=400):
    if not ok:raise Reject(code,status)
def shape(value,keys):need(type(value) is dict and set(value)==set(keys));return value
def array(value):need(type(value) is list and len(value)<=MAX_REVIEWS,'reconciliation_limit',413);return value
def uid(value):return str(uuid(value))
def opt(value):return None if value is None else uid(value)
def text(value,empty=False):return string(value,MAX_TEXT,empty)
def hexdigest(value):need(type(value) is str and re.fullmatch('[a-f0-9]{64}',value) is not None);return value

REVIEW_KEYS=['party','baseline','from','to','source_digest','opening_balance','opening_evidence','account_inventory_evidence','realization_evidence','legacy_evidence','bank_evidence','realization_reviews','allocated','standalone']

def normalize(org,actor,payload):
    d={k:payload[k] for k in REVIEW_KEYS}
    party=uid(d['party']);baseline,start,end=map(day,(d['baseline'],d['from'],d['to']))
    need(baseline<=start<=end,'invalid_period')
    opening=integer(d['opening_balance'],-MAX_BAL,MAX_BAL)
    normalized=dict(party=party,baseline=baseline.isoformat(),**{'from':start.isoformat(),'to':end.isoformat()},source_digest=hexdigest(d['source_digest']),opening_balance=opening,opening_evidence=text(d['opening_evidence']),account_inventory_evidence=text(d['account_inventory_evidence']),realization_evidence=text(d['realization_evidence']),legacy_evidence=text(d['legacy_evidence']))
    bank=[];rr=[];allocated=[];sr=[]
    for x in array(d['bank_evidence']):
        x=shape(x,('account','evidence'));bank.append(dict(account=uid(x['account']),evidence=text(x['evidence'])))
    for x in array(d['realization_reviews']):
        x=shape(x,('document','disposition','evidence','legacy'));need(x['disposition'] in ('actual','not_actual'));rr.append(dict(document=uid(x['document']),disposition=x['disposition'],evidence=text(x['evidence']),legacy=opt(x['legacy'])))
    for x in array(d['allocated']):
        x=shape(x,('id','operation','party','kind','value','evidence','contract','legacy','refund_against'));need(x['kind'] in ('pay','refund','excluded'));allocated.append(dict(id=uid(x['id']),operation=uid(x['operation']),party=opt(x['party']),kind=x['kind'],value=integer(x['value'],1,999999999999),evidence=text(x['evidence']),contract=text(x['contract'],True),legacy=opt(x['legacy']),refund_against=opt(x['refund_against'])))
    for x in array(d['standalone']):
        x=shape(x,('movement','evidence'));sr.append(dict(movement=uid(x['movement']),evidence=text(x['evidence'])))
    normalized.update(bank_evidence=bank,realization_reviews=rr,allocated=allocated,standalone=sr)
    orgid=str(org.pk)
    review=ReviewBundle(normalized['source_digest'],str(actor.pk),Opening(orgid,party,baseline,opening,normalized['opening_evidence']),normalized['account_inventory_evidence'],normalized['realization_evidence'],normalized['legacy_evidence'],tuple((x['account'],x['evidence']) for x in bank),tuple(RealizationReview(x['document'],x['disposition'],x['evidence'],x['legacy']) for x in rr),tuple(Allocation(x['id'],x['operation'],orgid,x['party'],x['kind'],x['value'],x['evidence'],x['contract'],x['legacy'],x['refund_against']) for x in allocated),tuple(LegacyReview(x['movement'],x['evidence']) for x in sr))
    return normalized,review,start,end

def calculate(org,actor,d):
    normalized,review,start,end=normalize(org,actor,d)
    result=preview_reviewed(actor,org.pk,normalized['party'],start,end,review)
    if not result['ready']:
        # Don't return actual balances or hidden source identifiers on blocked scopes.
        raise Reject(result['blockers'][0]['code'],409)
    return normalized,result

def dispositions(normalized):
    """Stable reviewed decisions across overlapping counterparty calculations.
    No cross-review reclassification until an explicit correction workflow.
    Stable allocation UUIDs must be reused for previously confirmed operations.
    """
    decisions={};by_op={}
    def put(key,value):
        need(key not in decisions or decisions[key]==value,'review_disposition_conflict',409)
        decisions[key]=value
    for a in normalized['allocated']:
        by_op.setdefault(a['operation'],[]).append(a)
        put(('allocation',a['id']),a)
        if a['legacy']:put(('legacy',a['legacy']),['bank',a['operation'],a['id']])
    for key,rows in by_op.items():put(('bank',key),sorted(rows,key=lambda a:a['id']))
    for row in normalized['realization_reviews']:
        put(('realization',row['document']),row)
        if row['legacy']:put(('legacy',row['legacy']),['realization',row['document']])
    for row in normalized['standalone']:put(('legacy',row['movement']),['standalone',row['evidence']])
    # The first confirmed baseline is canonical for this organization/party.
    # Later periods advance 'from', not the opening anchor. A correction or
    # historical rebasing needs an explicit workflow, not another review.
    put(('opening',normalized['party']),[normalized['baseline'],normalized['opening_balance'],normalized['opening_evidence']])
    return decisions

def require_consistent(org,normalized):
    proposed=dispositions(normalized)
    history=list(M.BankReconciliationReview.objects.filter(organization=org).order_by('id').values_list('evidence',flat=True)[:201])
    # Prototype bound, fail closed. Indexed normalized relational evidence
    # must replace this bounded scan before broad production use.
    need(len(history)<=200,'review_history_limit',409)
    for prior in history:
        try:existing=dispositions(prior)
        except (KeyError,TypeError,AttributeError):raise Reject('review_history_invalid',409) from None
        need(all(existing[k]==proposed[k] for k in existing.keys() & proposed.keys()),'review_disposition_conflict',409)

def authorized_mutation(request,org_id,route,keys,action):
    try:
        with transaction.atomic():
            protect(request,org_id,True) # fresh DB session, explicit actor, owner/editor
            return mutation(request,org_id,route,keys,lambda org,d:action(org,request.user,d))
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)

@require_GET
def inventory(request,org_id):
    try:
        with transaction.atomic():
            org=protect(request,org_id,True)
            need(set(request.GET)=={'party','baseline','from','to'} and all(len(request.GET.getlist(k))==1 for k in request.GET))
            party=uid(request.GET['party']);baseline,start,end=map(day,(request.GET['baseline'],request.GET['from'],request.GET['to']))
            inv=collect(request.user,org.pk,party,baseline,start,end)
            # Bounded initial review workflow: no incomplete inventory silently shown.
            need(len(inv.operations)+len(inv.realizations)+len(inv.legacy)<=MAX_REVIEWS,'reconciliation_limit',413)
            from .bank import projection
            operations={str(o.pk):o for o in M.BankOperation.objects.filter(account__organization=org,id__in=[o.id for o in inv.operations])}
            return reply(dict(source_digest=inv.source_digest,revision=org.revision,party=inv.party_id,baseline=inv.baseline.isoformat(),**{'from':start.isoformat(),'to':end.isoformat()},accounts=[dict(id=str(a.pk),account=a.account,bank=a.bank) for a in M.BankAccount.objects.filter(organization=org,id__in=inv.accounts).order_by('id')],operations=[dict(id=o.id,account=o.account,**projection(operations[o.id])) for o in inv.operations],realizations=[dict(id=i,event_date=d.isoformat(),status=s,total=v,demo=demo,party=p,invoice=b,contract=c,reference=r) for i,d,s,v,demo,p,b,c,r in inv.realizations],legacy=[dict(id=m.id,party=m.party,date=m.date.isoformat(),kind=m.kind,value=m.value,contract=m.contract,reference=m.reference,invoice=m.invoice) for m in inv.legacy]))
    except ReviewBlocked as e:return reply({'error':e.code},409)
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)

@require_POST
def confirm_review(request,org_id):
    def save(org,actor,d):
        normalized,result=calculate(org,actor,d)
        require_consistent(org,normalized)
        rec=M.BankReconciliationReview.objects.create(organization=org,party_id=normalized['party'],actor=actor,baseline=normalized['baseline'],start=normalized['from'],end=normalized['to'],source_digest=normalized['source_digest'],preview_digest=result['snapshot_digest'],ready_revision=org.revision+1,evidence=normalized)
        return dict(id=str(rec.pk),status='review_confirmed',snapshot_digest=rec.preview_digest)
    return authorized_mutation(request,org_id,'bank_reconciliation_review',REVIEW_KEYS,save)

@require_POST
def save_snapshot(request,org_id):
    def save(org,actor,d):
        rec=M.BankReconciliationReview.objects.filter(organization=org,actor=actor,id=uuid(d['review'])).first()
        need(rec is not None,'not_found',404)
        expected=hexdigest(d['snapshot_digest']);need(expected==rec.preview_digest,'review_stale',409)
        prior=M.BankReconciliationSnapshot.objects.filter(review=rec).first()
        # Replay through standard idempotency key before mutation. New key
        # does not create another snapshot or increment revision again.
        need(prior is None,'snapshot_already_saved',409)
        need(rec.ready_revision==org.revision,'review_stale',409)
        normalized,result=calculate(org,actor,rec.evidence)
        need(normalized==rec.evidence and expected==result['snapshot_digest'] and rec.source_digest==normalized['source_digest'] and rec.baseline==day(normalized['baseline']) and rec.start==day(normalized['from']) and rec.end==day(normalized['to']) and str(rec.party_id)==normalized['party'],'review_stale',409)
        frozen=dict(version='bank-reconciliation-data-v1',status='calculation_saved',organization=str(org.pk),seller=org.name,party=str(rec.party_id),buyer=rec.party.name,baseline=rec.baseline.isoformat(),**{'from':rec.start.isoformat(),'to':rec.end.isoformat()},source_digest=rec.source_digest,snapshot_digest=expected,**{k:result[k] for k in ('start','debit','credit','end','count','rows')})
        out=M.BankReconciliationSnapshot.objects.create(review=rec,digest=expected,data_digest=digest(frozen),data=frozen)
        return dict(id=str(out.pk),review=str(rec.pk),status='calculation_saved',snapshot_digest=out.digest)
    return authorized_mutation(request,org_id,'bank_reconciliation_snapshot',['review','snapshot_digest'],save)

@require_GET
def review_detail(request,org_id,review_id):
    try:
        with transaction.atomic():
            org=protect(request,org_id,True)
            rec=M.BankReconciliationReview.objects.filter(organization=org,actor=request.user,id=review_id).first();need(rec is not None,'not_found',404)
            saved=M.BankReconciliationSnapshot.objects.filter(review=rec).first()
            stale=False
            if saved is None:
                stale=rec.ready_revision!=org.revision
                if not stale:
                    try:
                        normalized,result=calculate(org,request.user,rec.evidence)
                        stale=normalized!=rec.evidence or result['snapshot_digest']!=rec.preview_digest
                    except Reject:stale=True
            return reply(dict(id=str(rec.pk),status='review_confirmed',snapshot_digest=rec.preview_digest,ready_revision=rec.ready_revision,revision=org.revision,stale=stale,snapshot=str(saved.pk) if saved else None,evidence=rec.evidence))
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)

@require_GET
def snapshot_detail(request,org_id,snapshot_id):
    try:
        with transaction.atomic():
            org=protect(request,org_id,True)
            r=M.BankReconciliationSnapshot.objects.filter(review__organization=org,id=snapshot_id).first();need(r is not None,'not_found',404)
            need(type(r.data) is dict and digest(r.data)==r.data_digest and r.digest==r.review.preview_digest==r.data.get('snapshot_digest') and r.data.get('organization')==str(org.pk) and r.data.get('party')==str(r.review.party_id) and r.data.get('status')=='calculation_saved','snapshot_integrity_failed',409)
            return reply(dict(id=str(r.pk),status='calculation_saved',review=str(r.review_id),data=r.data,snapshot_digest=r.digest))
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)
