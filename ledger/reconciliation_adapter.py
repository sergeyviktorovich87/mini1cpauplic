"""SOURCE-ONLY, internal read adapter for reviewed reconciliation evidence.
No route, no persistence, no financial posting. ReviewBundle is NOT a client
input schema: only a future durable/authenticated review service may supply it.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date,timedelta
from django.db import transaction
from . import models as M
from .bank import projection,current_account,account_identity_conflict
from .bank_parser import digest,MAX_TOTAL,MAX_ROWS,account_ok
from .permissions import member_org,access
from .reconciliation_projection import Opening,Coverage,Realization,Operation,Allocation,Legacy,project,identity

MAX_SOURCES=25000
MAX_IMPORTS=128
MAX_IMPORT_ITEMS=100000
MAX_DAYS=3660
ONE=timedelta(days=1)
class ReviewBlocked(Exception):
    def __init__(self,code):self.code=code

def require(ok,code):
    if not ok:raise ReviewBlocked(code)

def bounded(q,limit=MAX_SOURCES):
    rows=list(q[:limit+1]);require(len(rows)<=limit,'reconciliation_limit');return rows

def iso(d):return d.isoformat()
def sid(x):return str(x) if x is not None else None

def checked_day(v):
    try:
        d=date.fromisoformat(v)
        if d.isoformat()!=v:raise ValueError
        return d
    except (ValueError,TypeError):raise ReviewBlocked('realization_event_date_unknown') from None

@dataclass(frozen=True)
class RealizationReview:
    document_id:str
    disposition:str # actual / not_actual; never inferred from status
    evidence:str
    legacy_id:str|None=None

@dataclass(frozen=True)
class LegacyReview:
    movement_id:str
    evidence:str # explicit documented non-bank standalone disposition

@dataclass(frozen=True)
class ReviewBundle:
    # Opaque proof from future durable approval service; not accepted from UI.
    source_digest:str
    actor_id:str
    opening:Opening
    account_inventory_evidence:str
    realization_evidence:str
    legacy_evidence:str
    bank_evidence:tuple # tuples(account_id, explicit continuity review reference)
    realization_reviews:tuple # RealizationReview
    allocated:tuple # Allocation, all operation amounts explicitly reviewed
    standalone:tuple # LegacyReview; all other movements must be linked exactly

@dataclass(frozen=True)
class Inventory:
    org_id:str
    party_id:str
    actor_id:str
    baseline:date
    start:date
    end:date
    accounts:tuple
    operations:tuple
    realizations:tuple # (id, actual prepared row fields), internal only
    legacy:tuple
    source_digest:str
    source_revision:int


def verify_batch(account,batch,items):
    require(batch.account_id==account.id and type(batch.count) is int and 0<=batch.count<=MAX_ROWS,'bank_evidence_conflict')
    require(len(items)==batch.count and [x.ordinal for x in items]==list(range(1,batch.count+1)),'bank_evidence_conflict')
    require(0<=batch.opening<=MAX_TOTAL and 0<=batch.closing<=MAX_TOTAL and 0<=batch.incoming<=MAX_TOTAL and 0<=batch.outgoing<=MAX_TOTAL,'bank_evidence_conflict')
    require(batch.start<=batch.end and (batch.end-batch.start).days<=MAX_DAYS,'bank_evidence_conflict')
    rows=[];slots=defaultdict(set);dates=defaultdict(int);incoming=outgoing=0
    for item in items:
        op=item.operation
        require(op.account_id==account.id and batch.start<=op.date<=batch.end and 0<op.amount<=999999999999 and op.direction in ('in','out'),'bank_evidence_conflict')
        p,r=op.payer,op.receiver
        require(type(p) is dict and type(r) is dict,'bank_evidence_conflict')
        require((p.get('account')==account.account)!=(r.get('account')==account.account),'bank_evidence_conflict')
        require((op.direction=='out')==(p.get('account')==account.account),'bank_evidence_conflict')
        require(type(op.fingerprint) is str and len(op.fingerprint)==64 and all(c in '0123456789abcdef' for c in op.fingerprint),'bank_evidence_conflict')
        require(op.occurrence>0 and op.occurrence not in slots[op.fingerprint],'bank_evidence_conflict')
        slots[op.fingerprint].add(op.occurrence)
        if op.direction=='in': incoming+=op.amount;dates[op.date]+=op.amount
        else:outgoing+=op.amount;dates[op.date]-=op.amount
        rows.append((op.date,str(op.pk)))
    require(all(v==set(range(1,len(v)+1)) for v in slots.values()),'bank_evidence_conflict')
    require((incoming,outgoing,batch.opening+incoming-outgoing)==(batch.incoming,batch.outgoing,batch.closing),'bank_evidence_conflict')
    running=batch.opening
    for d in sorted(dates):
        running+=dates[d];require(0<=running<=MAX_TOTAL,'bank_evidence_conflict')
    expected=digest([account.account,iso(batch.start),iso(batch.end),batch.opening,batch.closing,batch.incoming,batch.outgoing,sorted((k,len(v)) for k,v in slots.items())])
    require(expected==batch.content_hash,'bank_evidence_conflict')
    return rows,dates


def bank_source(org,baseline,end):
    accounts=bounded(M.BankAccount.objects.filter(organization=org).order_by('id'),64)
    current=current_account(org)
    # An unimported current settlement account is itself an outstanding coverage gap.
    if current:
        require(not any(account_identity_conflict(a,current) for a in accounts),'bank_account_identity_conflict')
        require(current['acc'] in {a.account for a in accounts},'bank_coverage_gap')
    else:
        # No verified profile/account source: cannot establish account inventory.
        # Cash-only/no-bank declaration needs a separate reviewed workflow.
        raise ReviewBlocked('bank_account_inventory_unknown')
    facts=[];operations=[];items_total=0
    for account in accounts:
        require(account_ok(account.account),'bank_evidence_conflict')
        batches=bounded(M.BankStatementImport.objects.filter(account=account,start__lte=end,end__gte=baseline).order_by('start','end','id'),MAX_IMPORTS)
        require(bool(batches),'bank_coverage_gap')
        verified=[];union=set();cursor=baseline;metadata=[]
        for b in batches:
            items_total+=b.count;require(items_total<=MAX_IMPORT_ITEMS,'reconciliation_limit')
            items=bounded(M.BankStatementItem.objects.filter(import_record=b).select_related('operation').order_by('ordinal'),MAX_ROWS)
            rows,dates=verify_batch(account,b,items)
            for previous,prevrows,prevdates in verified:
                lo=max(previous.start,b.start);hi=min(previous.end,b.end)
                boundary=lambda batch,changes,pt:batch.opening+sum(v for d,v in changes.items() if d<pt)
                if lo<=hi:
                    require(Counter((d,i) for d,i in rows if lo<=d<=hi)==Counter((d,i) for d,i in prevrows if lo<=d<=hi),'bank_overlap_conflict')
                    require(boundary(b,dates,lo)==boundary(previous,prevdates,lo) and boundary(b,dates,hi+ONE)==boundary(previous,prevdates,hi+ONE),'bank_overlap_conflict')
                elif previous.end+ONE==b.start:require(previous.closing==b.opening,'bank_overlap_conflict')
            verified.append((b,rows,dates));union.update(i for d,i in rows if baseline<=d<=end)
            if cursor<=end and b.start<=cursor:cursor=max(cursor,b.end+ONE)
            metadata.append([str(b.pk),iso(b.start),iso(b.end),b.opening,b.closing,b.incoming,b.outgoing,b.file_hash,b.content_hash,[(iso(d),i) for d,i in rows]])
        require(cursor>end,'bank_coverage_gap')
        ops=bounded(M.BankOperation.objects.filter(account=account,date__range=(baseline,end)).order_by('id'))
        require(len(operations)+len(ops)<=MAX_SOURCES,'reconciliation_limit')
        require({str(o.pk) for o in ops}==union,'bank_evidence_conflict')
        operations.extend(Operation(str(o.pk),str(org.pk),str(account.pk),o.date,o.direction,o.amount) for o in ops)
        facts.append([str(account.pk),account.account,account.bic,account.bank,metadata,[[str(o.pk),o.occurrence,projection(o)] for o in ops]])
    return tuple(str(a.pk) for a in accounts),tuple(operations),facts


def _collect(actor,org_id,party_id,baseline,start,end):
    require(type(baseline) is date and type(start) is date and type(end) is date and 1900<=baseline.year<=end.year<=2199 and baseline<=start<=end and (end-baseline).days<=MAX_DAYS,'invalid_period')
    org=member_org(actor,org_id)
    require(org is not None and access(actor,org,('owner','editor')),'not_found')
    party=M.Party.objects.filter(organization=org,id=party_id).first()
    require(party is not None,'not_found')
    orgid=str(org.pk);partyid=str(party.pk)
    accounts,ops,banks=bank_source(org,baseline,end)
    docs=[];doc_facts=[]
    for r in bounded(M.RealizationDocument.objects.filter(organization=org).select_related('invoice','party').order_by('id')):
        require(r.party.organization_id==org.pk and (r.invoice_id is None or (r.invoice.organization_id==org.pk and r.invoice.party_id==r.party_id)),'source_scope_mismatch')
        require(type(r.data) is dict and r.data.get('party')==str(r.party_id) and r.data.get('invoice')==sid(r.invoice_id) and r.data.get('kind')==r.kind and r.data.get('date')==iso(r.date),'realization_unreviewed')
        event=checked_day(r.data.get('event_date'))
        # Include every document potentially relevant by printed OR actual date.
        if not (baseline<=r.date<=end or baseline<=event<=end):continue
        fact=dict(id=str(r.pk),party=str(r.party_id),invoice=sid(r.invoice_id),kind=r.kind,status=r.status,number=r.number,date=iso(r.date),event=iso(event),year=r.year,data=r.data)
        doc_facts.append(fact);docs.append((fact['id'],event,r.status,r.data.get('total'),r.data.get('demo'),str(r.party_id),sid(r.invoice_id),r.data.get('contract',''),f'{r.kind} {r.number}' if r.number else r.kind))
    legacy=[];legacy_facts=[]
    for m in bounded(M.Movement.objects.filter(party__organization=org,date__range=(baseline,end)).select_related('invoice').order_by('id')):
        require(m.invoice_id is None or (m.invoice.organization_id==org.pk and m.invoice.party_id==m.party_id),'source_scope_mismatch')
        row=Legacy(str(m.pk),orgid,str(m.party_id),m.date,m.kind,m.value,m.contract,m.reference,sid(m.invoice_id));legacy.append(row)
        legacy_facts.append([row.id,row.party,iso(row.date),row.kind,row.value,row.contract,row.reference,row.invoice])
    party_facts=bounded(M.Party.objects.filter(organization=org).order_by("id").values_list("id","name","archived"))
    details_facts=bounded(M.PartyDetails.objects.filter(party__organization=org).order_by("party_id").values_list("party_id","data"))
    profile=M.OrganizationProfile.objects.filter(organization=org).first()
    source_digest=digest([orgid,org.name,partyid,str(actor.pk),iso(baseline),iso(start),iso(end),banks,doc_facts,legacy_facts,[[str(i),n,a] for i,n,a in party_facts],[[str(i),d] for i,d in details_facts],profile.data,profile.demo])
    return Inventory(orgid,partyid,str(actor.pk),baseline,start,end,accounts,ops,tuple(docs),tuple(legacy),source_digest,org.revision)


@transaction.atomic
def collect(actor,org_id,party_id,baseline,start,end):
    """Internal scoped inventory scan for a future approval service. Not an API response."""
    return _collect(actor,org_id,party_id,baseline,start,end)

def unique(rows,key):
    out={}
    for r in rows:
        value=key(r);require(value not in out,'duplicate_review');out[value]=r
    return out

def blocked(code):
    return dict(ready=False,blockers=[dict(code=code,source_ids=[])],start=None,debit=None,credit=None,end=None,count=0,rows=[],snapshot_digest=None)

@transaction.atomic
def preview_reviewed(actor,org_id,party_id,start,end,review):
    """Internal preview ONLY. Never expose until persistent approval workflow exists."""
    try:
        require(type(review) is ReviewBundle and type(review.opening) is Opening and review.actor_id==str(actor.pk),'review_required')
        inv=_collect(actor,org_id,party_id,review.opening.date,start,end)
        require(review.source_digest==inv.source_digest,'review_stale')
        require(all(identity(x) for x in (review.account_inventory_evidence,review.realization_evidence,review.legacy_evidence)),'review_required')
        bank=unique(review.bank_evidence,lambda x:x[0]);require(set(bank)==set(inv.accounts) and all(identity(x[1]) for x in bank.values()),'bank_review_required')
        cover=[Coverage(inv.org_id,k,inv.baseline,end,v) for k,v in [('account-inventory',review.account_inventory_evidence),('realization',review.realization_evidence),('legacy',review.legacy_evidence),*[(f'bank:{a}',v[1]) for a,v in bank.items()]]]
        rr=unique(review.realization_reviews,lambda x:x.document_id);require(set(rr)=={x[0] for x in inv.realizations},'realization_unreviewed')
        actual=[]
        for rid,event,status,value,demo,p,invoice,contract,reference in inv.realizations:
            approved=rr[rid];require(identity(approved.evidence) and approved.disposition in ('actual','not_actual'),'realization_unreviewed')
            if approved.disposition=='not_actual':require(approved.legacy_id is None,'invalid_review');continue
            require(status=='prepared' and demo is False and inv.baseline<=event<=end and type(value) is int and 0<value<=999999999999,'realization_unconfirmed')
            actual.append(Realization(rid,inv.org_id,p,event,value,approved.evidence,invoice,contract,reference,approved.legacy_id))
        sr=unique(review.standalone,lambda x:x.movement_id);require(set(sr)<={x.id for x in inv.legacy} and all(identity(x.evidence) for x in sr.values()),'legacy_unreviewed')
        legacy=tuple(Legacy(m.id,m.org,m.party,m.date,m.kind,m.value,m.contract,m.reference,m.invoice,sr[m.id].evidence if m.id in sr else None) for m in inv.legacy)
        # Even excluded/unmatched rows are not lost. No client-supplied party can
        # cross scope; archived legal counterparties may remain in history.
        party_ids={x.party for x in review.allocated if x.party is not None}
        require(set(str(x) for x in M.Party.objects.filter(organization_id=inv.org_id,id__in=party_ids).values_list('pk',flat=True))==party_ids,'source_scope_mismatch')
        result=project(org=inv.org_id,party=inv.party_id,start=start,end=end,opening=review.opening,accounts=inv.accounts,coverage=cover,realizations=actual,operations=inv.operations,allocations=review.allocated,legacy=legacy)
        if result['ready']:
            # Include selection/exclusion review evidence and exact DB inventory
            # in the snapshot identity; even excluded review changes invalidate it.
            result['snapshot_digest']=digest([inv.source_digest,result['snapshot_digest'],sorted((x.document_id,x.disposition,x.evidence,x.legacy_id) for x in rr.values())])
        return result
    except ReviewBlocked as e:return blocked(e.code)
