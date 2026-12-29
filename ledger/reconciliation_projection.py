"""Pure, source-only reconciliation prototype. No ORM writes, no PDF or financial posting.
All money is integer kopecks, signed balance is receivable (+)/advance (-).
"""
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from hashlib import sha256
import json

@dataclass(frozen=True)
class Opening:
    org: str
    party: str
    date: date # balance immediately before this date
    balance: int
    evidence: str # validated owner approval and opening evidence identifier/version

@dataclass(frozen=True)
class Coverage:
    org: str
    source: str # "realization", "legacy", or "bank:<account-id>"
    start: date
    end: date
    evidence: str # immutable reviewed coverage record, not mere file upload

@dataclass(frozen=True)
class Realization:
    id: str
    org: str
    party: str
    date: date # actual event date, not printed date
    value: int
    confirmation: str # immutable human confirmation and paper digest
    invoice: str|None=None
    contract: str=""
    reference: str=""
    legacy: str|None=None

@dataclass(frozen=True)
class Operation:
    id: str
    org: str
    account: str
    date: date
    direction: str
    value: int

@dataclass(frozen=True)
class Allocation:
    id: str
    operation: str
    org: str
    party: str|None
    kind: str # pay/refund/excluded; explicit reviewed exclusion
    value: int
    confirmation: str
    contract: str=""
    legacy: str|None=None
    refund_against: str|None=None

@dataclass(frozen=True)
class Legacy:
    id: str
    org: str
    party: str
    date: date
    kind: str
    value: int
    contract: str=""
    reference: str=""
    invoice: str|None=None
    # alternate explicit non-bank/manual legacy evidence; excludes counterpart of mapped row
    reviewed_standalone: str|None=None

SIGN={"sale":1,"pay":-1,"refund":1,"debit":1,"credit":-1,"back":-1}
MAX=999999999999
MAX_SUM=10**15
def valid_value(v): return type(v) is int and 0<v<=MAX
def valid_balance(v): return type(v) is int and abs(v)<=MAX_SUM
def identity(s): return isinstance(s,str) and bool(s.strip())

def project(*,org,party,start,end,opening,accounts,coverage,realizations,operations,allocations,legacy):
    """Inputs must be complete org-wide source sets for the explicit cutover range;
    callers must enforce permissions/completeness in one database read transaction.
    Returns no definitive money or rows on blockers. No guessing a match by amount.
    """
    blockers=[]
    def block(code,*ids): blockers.append({"code":code,"source_ids":list(map(str,ids))})
    def unique(rows):
        result={}
        for r in rows:
            if not identity(r.id) or r.id in result: block("duplicate_identity",r.id)
            result[r.id]=r
            if r.org!=org: block("scope_mismatch",r.id)
            if not valid_value(r.value): block("invalid_amount",r.id)
        return result
    def blocked():
        return dict(ready=False,blockers=sorted(blockers,key=lambda b:(b["code"],b["source_ids"])),
                    start=None,debit=None,credit=None,end=None,count=0,rows=[],snapshot_digest=None)
    if not identity(org) or not identity(party) or not (type(start) is date and type(end) is date) or start>end:
        block("invalid_scope_or_period");return blocked()
    if opening is None or opening.org!=org or opening.party!=party or not identity(opening.evidence) or not valid_balance(opening.balance) or type(opening.date) is not date or opening.date>start:
        block("opening_unconfirmed");return blocked()
    if not all(identity(a) for a in accounts) or len(set(accounts))!=len(accounts):
        block("invalid_account_inventory")
    baseline=opening.date
    required=["realization","legacy","account-inventory"]+["bank:"+a for a in accounts]
    for c in coverage:
        if c.org!=org or c.source not in required or not identity(c.evidence) or type(c.start) is not date or type(c.end) is not date or c.start>c.end: block("invalid_coverage",c.source)
    if blockers:return blocked()
    for source in required:
        cursor=baseline
        for c in sorted((c for c in coverage if c.org==org and c.source==source and identity(c.evidence)),key=lambda c:c.start):
            if c.end<cursor: continue
            if c.start>cursor: break
            if c.end>=end: cursor=None;break
            cursor=c.end+timedelta(days=1)
        if cursor is not None:block("coverage_gap",source)
    rs=unique(realizations);ops=unique(operations);als=unique(allocations);ls=unique(legacy)
    for record in (*rs.values(),*ops.values(),*ls.values()):
        if type(record.date) is not date:block("invalid_source_date",record.id)
    if blockers:return blocked()
    relevant=lambda d:baseline<=d<=end
    amounts={};mapped=set();rows=[];invoices=set();byop={}
    def match(legacy_id,src,kind,p,date_,value,contract,invoice=None):
        if legacy_id is None:return
        m=ls.get(legacy_id)
        if (m is None or m.id in mapped or m.reviewed_standalone or m.kind!=kind or m.party!=p or
            m.date!=date_ or m.value!=value or m.contract!=contract or (kind=="sale" and m.invoice!=invoice)):
            block("legacy_mapping_mismatch",src,legacy_id)
        else:mapped.add(m.id)
    def row(id_,d,kind,value,p,contract,reference):
        if p==party and relevant(d):
            rows.append(dict(id=id_,date=d.isoformat(),kind=kind,value=value,contract=contract,reference=reference))
    for r in rs.values():
        if not relevant(r.date):continue
        if not identity(r.party) or not identity(r.confirmation):
            block("realization_unconfirmed",r.id);continue
        if r.invoice:
            if r.invoice in invoices:block("duplicate_invoice_realization",r.id)
            invoices.add(r.invoice)
        match(r.legacy,r.id,"sale",r.party,r.date,r.value,r.contract,r.invoice)
        row("realization:"+r.id,r.date,"sale",r.value,r.party,r.contract,r.reference)
    for a in als.values():
        op=ops.get(a.operation)
        if op is None:block("operation_missing",a.id);continue
        if not relevant(op.date):continue
        byop.setdefault(op.id,[]).append(a)
        if not identity(a.confirmation) or a.kind not in ("pay","refund","excluded"):
            block("allocation_unconfirmed",a.id);continue
        if a.kind=="excluded":
            if a.party is not None or a.legacy or a.refund_against:block("invalid_exclusion",a.id)
            continue
        if not identity(a.party) or (a.kind=="pay" and op.direction!="in") or (a.kind=="refund" and op.direction!="out"):
            block("allocation_direction",a.id);continue
        if a.kind=="pay":
            if a.refund_against:block("invalid_refund_reference",a.id)
            amounts[a.id]=a.value
        else:
            previous=als.get(a.refund_against)
            previous_op=ops.get(previous.operation) if previous else None
            if (not previous or previous.kind!="pay" or previous.party!=a.party or previous.contract!=a.contract or
                previous_op is None or previous_op.direction!="in" or previous_op.date>op.date or not relevant(previous_op.date) or
                not identity(previous.confirmation)):
                block("refund_unconfirmed",a.id)
        match(a.legacy,a.id,a.kind,a.party,op.date,a.value,a.contract)
        row("bank:"+a.id,op.date,a.kind,a.value,a.party,a.contract,op.id)
    for a in als.values():
        op=ops.get(a.operation)
        if op and relevant(op.date) and a.kind=="refund" and a.refund_against in amounts:
            amounts[a.refund_against]-=a.value
    for id_,remaining in amounts.items():
        if remaining<0:block("refund_exceeds_payment",id_)
    for op in ops.values():
        if not relevant(op.date):continue
        if op.account not in accounts or op.direction not in ("in","out"):block("invalid_operation",op.id)
        if sum(a.value for a in byop.get(op.id,[]))!=op.value:block("unresolved_bank_operation",op.id)
    for m in ls.values():
        if not relevant(m.date) or m.id in mapped:continue
        # Unmapped legacy movements cannot be ignored or double counted. Only
        # explicit standalone nonbank evidence may enter this projection.
        if not identity(m.reviewed_standalone) or m.kind not in SIGN:
            block("legacy_unreviewed",m.id);continue
        if m.invoice and m.kind=="sale" and m.invoice in invoices:
            block("duplicate_invoice_realization",m.id);continue
        if m.invoice and m.kind=="sale":invoices.add(m.invoice)
        row("legacy:"+m.id,m.date,m.kind,m.value,m.party,m.contract,m.reference)
    if blockers:return blocked()
    rows.sort(key=lambda r:(r["date"],r["id"]))
    earlier=[r for r in rows if r["date"]<start.isoformat()]
    period=[r for r in rows if r["date"]>=start.isoformat()]
    opening_total=opening.balance+sum(SIGN[r["kind"]]*r["value"] for r in earlier)
    debit=sum(r["value"] for r in period if SIGN[r["kind"]]>0)
    credit=sum(r["value"] for r in period if SIGN[r["kind"]]<0)
    closing=opening_total+debit-credit
    if sum(r["value"] for r in rows)+abs(opening.balance)>MAX_SUM or not all(valid_balance(x) for x in (opening_total,debit,credit,closing)):
        block("aggregate_limit");return blocked()
    if len(period)>1000:block("statement_export_limit");return blocked()
    # Freeze all source evidence and all classifications, including exclusions,
    # input order-independent. Caller saves canonical data plus digest, not live query.
    snapshot=dict(version="reconciliation-proof-v1",org=org,party=party,start_date=start.isoformat(),end_date=end.isoformat(),
                  opening=asdict(opening),accounts=sorted(accounts),
                  coverage=[asdict(c) for c in sorted(coverage,key=lambda c:(c.source,c.start,c.end,c.evidence))],
                  sources={name:[asdict(v) for _,v in sorted(source.items())] for name,source in (("realization",rs),("bank",ops),("allocation",als),("legacy",ls))},
                  rows=period,start=opening_total,debit=debit,credit=credit,end=closing)
    digest=sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=lambda v:v.isoformat(),allow_nan=False).encode()).hexdigest()
    return dict(ready=True,blockers=[],start=opening_total,debit=debit,credit=credit,end=closing,count=len(period),rows=period,snapshot_digest=digest)
