"""Private bank evidence API. Raw binary data is parsed transiently, never stored."""
from collections import Counter
from datetime import timedelta
import hashlib
from django.core import signing
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Sum,Q
from django.views.decorators.http import require_GET,require_POST
from .bank_parser import parse,check,BankError,LIMIT,MAX_ROWS,MAX_TOTAL,account_ok
from .finance import Reject,fresh_issue_actor,day
from .permissions import member_org,access,effective_memberships,effective_workspace_memberships
from .records import seller
from .models import BankAccount,BankOperation,BankStatementImport,BankStatementItem,OrganizationProfile
from .views import reply

SALT='mini1c-bank-preview-v1'
WRITE_ROLES=('owner','editor')
ONE=timedelta(days=1)

def protect(request,org_id,write=False):
    if not request.user.is_authenticated:raise BankError('authentication_required',401)
    fresh_issue_actor(request)
    org=member_org(request.user,org_id)
    if not org:raise BankError('not_found',404)
    if write and not access(request.user,org,WRITE_ROLES):raise BankError('permission_denied',403)
    if write and request.headers.get('X-Mini-Actor')!=str(request.user.pk):raise BankError('account_changed',401)
    return org

def current_account(org):
    p=OrganizationProfile.objects.filter(organization=org,demo=False).first()
    if not p:return None
    try:d=seller(p.data,False)
    except Reject:return None
    return d if account_ok(d['acc']) else None

def account_param(request):
    v=request.GET.get('account','')
    check(account_ok(v) and len(request.GET.getlist('account'))==1,'bank_account_required',400)
    return v

def own_profile(org,number):
    p=current_account(org)
    check(p and p['acc']==number,'bank_unsupported_account',409)
    return p

def account_identity_conflict(account,profile):
    # The number alone is not a bank identity: different BICs can share the
    # last three digits and pass the same settlement account checksum.
    return bool(account and profile and account.account==profile['acc'] and account.bic!=profile['bic'])

def stored_account(org,profile):
    account=BankAccount.objects.filter(organization=org,account=profile['acc']).first()
    check(not account_identity_conflict(account,profile),'bank_account_identity_conflict',409)
    return account

def read_payload(request):
    check(request.content_type=='application/octet-stream' and request.headers.get('Content-Encoding','identity')=='identity','bank_invalid_format',415)
    value=request.META.get('CONTENT_LENGTH','')
    check(value.isascii() and value.isdigit() and len(value)<=8,'bank_limit',413)
    size=int(value);check(0<size<=LIMIT,'bank_limit',413)
    data=request.read(size+1)
    check(len(data)==size,'bank_invalid_format')
    return data

def result_error(exc):
    if isinstance(exc,BankError):return reply({'error':exc.code},exc.status)
    if isinstance(exc,Reject):return reply({'error':exc.error},exc.status)
    if isinstance(exc,IntegrityError):return reply({'error':'bank_evidence_conflict'},409)
    if isinstance(exc,OperationalError) and 'locked' in str(exc).lower():return reply({'error':'retry'},503)
    raise exc

def signed_value(row):
    return row['amount']*(1 if row['direction']=='in' else -1)

def projection(x):
    return dict(date=x.date.isoformat(),document_date=x.document_date.isoformat(),direction=x.direction,amount=x.amount,number=x.number,doc_type=x.doc_type,payer=x.payer,receiver=x.receiver,purpose=x.purpose,fingerprint=x.fingerprint)

def serial(row,identifier=None,new=False):
    party=row['payer'] if row['direction']=='in' else row['receiver']
    return dict(id=str(identifier) if identifier else None,date=row['date'],document_date=row['document_date'],direction=row['direction'],amount=row['amount'],number=row['number'],type=row['doc_type'],party_name=party['name'],party_inn=party['inn'],party_kpp=party['kpp'],purpose=row['purpose'],review_status='unmatched' if new else 'unknown')

def boundary(opening,rows,point):
    return opening+sum(signed_value(r) for r in rows if r['date']<point.isoformat())

def dayset(rows,lo,hi):
    return Counter((r['date'],r['fingerprint']) for r in rows if lo.isoformat()<=r['date']<=hi.isoformat())

def old_rows(batch):
    check(batch.count<=MAX_ROWS,'bank_limit',413)
    qs=BankOperation.objects.filter(bankstatementitem__import_record=batch,account=batch.account).order_by('bankstatementitem__ordinal').values_list('date','direction','amount','fingerprint')[:MAX_ROWS+1]
    rows=[dict(date=d.isoformat(),direction=direction,amount=amount,fingerprint=fingerprint) for d,direction,amount,fingerprint in qs.iterator(chunk_size=1000)]
    check(len(rows)==batch.count,'bank_evidence_conflict',409)
    return rows

def compare(account,p):
    if account is None:return None,0
    exact=BankStatementImport.objects.filter(account=account,content_hash=p.content_hash).first()
    if exact:return exact,len(p.rows)
    overlap=BankStatementImport.objects.filter(account=account,start__lte=p.end+ONE,end__gte=p.start-ONE).order_by('start','id')
    check(overlap.count()<=128,'bank_limit',413)
    prior_count=0
    for old in overlap:
        prior_count+=old.count
        check(prior_count<=100000,'bank_limit',413)
        prior=old_rows(old)
        lo=max(p.start,old.start);hi=min(p.end,old.end)
        if lo<=hi:
            check(dayset(p.rows,lo,hi)==dayset(prior,lo,hi),'bank_overlap_conflict',409)
            check(boundary(p.opening,p.rows,lo)==boundary(old.opening,prior,lo) and boundary(p.opening,p.rows,hi+ONE)==boundary(old.opening,prior,hi+ONE),'bank_overlap_conflict',409)
        elif old.end+ONE==p.start:
            check(old.closing==p.opening,'bank_overlap_conflict',409)
        elif p.end+ONE==old.start:
            check(p.closing==old.opening,'bank_overlap_conflict',409)
    present_q=BankOperation.objects.filter(account=account,date__range=(p.start,p.end)).values_list('fingerprint',flat=True)[:MAX_ROWS+1]
    present=Counter(present_q.iterator(chunk_size=1000))
    check(sum(present.values())<=MAX_ROWS,'bank_limit',413)
    desired=Counter(x['fingerprint'] for x in p.rows)
    check(all(present[k]<=v for k,v in desired.items()) and all(k in desired for k in present),'bank_overlap_conflict',409)
    return None,sum(present.values())

def token_data(request,org,p):
    membership=effective_memberships(request.user).filter(organization_id=org.pk).values('id','role').first()
    check(membership and membership['role'] in WRITE_ROLES,'permission_denied',403)
    workspace=None
    if org.workspace_id is not None:
        w=effective_workspace_memberships(request.user).filter(workspace_id=org.workspace_id).values('id','role','revision','workspace__revision','workspace__owner_id').first()
        check(w,'permission_denied',403)
        workspace=dict(id=str(org.workspace_id),membership_id=w['id'],role=w['role'],membership_revision=w['revision'],workspace_revision=w['workspace__revision'],owner_id=str(w['workspace__owner_id']))
    return dict(owner_inn=p.owner_inn,owner_bic=p.owner_bic,actor=str(request.user.pk),session=hashlib.sha256(request.session.session_key.encode()).hexdigest(),org=str(org.id),membership_id=membership['id'],role=membership['role'],workspace=workspace,account=p.account,digest=p.file_hash,content=p.content_hash,revision=org.revision)

def preview_json(request,org,p,exact,existing,account):
    return dict(revision=org.revision,account=p.account,digest=p.file_hash,start=p.start.isoformat(),end=p.end.isoformat(),opening=p.opening,closing=p.closing,incoming=p.incoming,outgoing=p.outgoing,count=len(p.rows),new_count=len(p.rows)-existing,existing_count=existing,already_imported=bool(exact),operations=[serial(r,new=not existing) for r in p.rows[:20]],preview_token=signing.dumps(token_data(request,org,p),salt=SALT))

def preparse(request,org_id):
    with transaction.atomic():
        org=protect(request,org_id,True);num=account_param(request);profile=own_profile(org,num)
    return parse(read_payload(request),num,profile['inn'],profile['bic'])

@require_POST
def preview(request,org_id):
    try:
        p=preparse(request,org_id)
        with transaction.atomic():
            org=protect(request,org_id,True);profile=own_profile(org,p.account)
            check((profile['inn'],profile['bic'])==(p.owner_inn,p.owner_bic),'stale_revision',409)
            account=stored_account(org,profile)
            exact,existing=compare(account,p)
            return reply(preview_json(request,org,p,exact,existing,account))
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)

@require_POST
def commit(request,org_id):
    try:
        p=preparse(request,org_id)
        try:
            token=signing.loads(request.headers.get('X-Mini-Bank-Preview',''),salt=SALT,max_age=900)
        except signing.SignatureExpired:raise BankError('bank_preview_expired',409) from None
        except signing.BadSignature:raise BankError('bank_preview_mismatch',409) from None
        supplied=request.headers.get('X-Mini-Bank-Revision','')
        check(supplied.isascii() and supplied.isdigit() and len(supplied)<=19 and int(supplied)==token.get('revision'),'bank_preview_mismatch',409)
        with transaction.atomic():
            org=protect(request,org_id,True);profile=own_profile(org,p.account)
            check((profile['inn'],profile['bic'])==(p.owner_inn,p.owner_bic),'stale_revision',409)
            expected=token_data(request,org,p)
            revision=expected.pop('revision')
            given=dict(token); oldrev=given.pop('revision',None)
            check(given==expected,'bank_preview_mismatch',409)
            account=stored_account(org,profile)
            exact,existing=compare(account,p)
            if exact:
                return reply(dict(revision=org.revision,import_id=str(exact.id),count=len(p.rows),new_count=0,existing_count=len(p.rows),already_imported=True))
            check(oldrev==revision,'stale_revision',409)
            if account is None:account=BankAccount.objects.create(organization=org,account=p.account,bic=profile['bic'],bank=profile['bank'])
            batch=BankStatementImport.objects.create(account=account,actor=request.user,start=p.start,end=p.end,opening=p.opening,closing=p.closing,incoming=p.incoming,outgoing=p.outgoing,file_hash=p.file_hash,content_hash=p.content_hash,count=len(p.rows))
            prior_q=BankOperation.objects.filter(account=account,date__range=(p.start,p.end)).values_list('fingerprint','occurrence','id')[:MAX_ROWS+1]
            old={(f,n):identifier for f,n,identifier in prior_q.iterator(chunk_size=1000)}
            check(len(old)<=MAX_ROWS,'bank_limit',413)
            slots=Counter();new=[];items=[]
            for ordinal,row in enumerate(p.rows,1):
                f=row['fingerprint'];slots[f]+=1;n=slots[f]
                identifier=old.get((f,n))
                if identifier is None:
                    operation=BankOperation(account=account,occurrence=n,**row)
                    identifier=operation.id
                    new.append(operation)
                items.append(BankStatementItem(import_record=batch,operation_id=identifier,ordinal=ordinal))
            BankOperation.objects.bulk_create(new,batch_size=200)
            BankStatementItem.objects.bulk_create(items,batch_size=500)
            org.revision+=1;org.save(update_fields=['revision'])
            return reply(dict(revision=org.revision,import_id=str(batch.id),count=len(p.rows),new_count=len(new),existing_count=existing,already_imported=False),201)
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)

@require_GET
def accounts(request,org_id):
    try:
        with transaction.atomic():
            org=protect(request,org_id)
            own=current_account(org)
            can_write=access(request.user,org,WRITE_ROLES)
            found=list(BankAccount.objects.filter(organization=org).order_by('account'))
            rows=[dict(id=str(x.id),account=x.account,bic=x.bic,bank=x.bank,active=bool(can_write and own and own['acc']==x.account and not account_identity_conflict(x,own)),identity_conflict=account_identity_conflict(x,own)) for x in found]
            if own and not any(x.account==own['acc'] for x in found):
                rows.append(dict(id=None,account=own['acc'],bic=own['bic'],bank=own['bank'],active=can_write))
            return reply(dict(revision=org.revision,accounts=rows))
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)

def int_param(request,name,min_,max_,default):
    t=request.GET.get(name,str(default))
    check(t.isascii() and t.isdigit() and len(t)<=10 and min_<=int(t)<=max_)
    return int(t)

def summarize(batch):
    return dict(id=str(batch.id),start=batch.start.isoformat(),end=batch.end.isoformat(),opening=batch.opening,closing=batch.closing,incoming=batch.incoming,outgoing=batch.outgoing,count=batch.count)

@require_GET
def journal(request,org_id):
    try:
        start,end=day(request.GET.get('from','')),day(request.GET.get('to',''))
        check(1900<=start.year<=end.year<=2199 and start<=end and (end-start).days<=3660,'bank_limit',413)
        limit=int_param(request,'limit',1,200,100);offset=int_param(request,'offset',0,10000000,0)
        with transaction.atomic():
            org=protect(request,org_id);num=account_param(request)
            a=BankAccount.objects.filter(organization=org,account=num).first()
            own=current_account(org)
            check(a or (own and own['acc']==num),'not_found',404)
            qs=BankOperation.objects.filter(account=a,date__range=(start,end)) if a else BankOperation.objects.none()
            imports=list(BankStatementImport.objects.filter(account=a,start__lte=end,end__gte=start).order_by('start','id')[:129]) if a else []
            check(len(imports)<=128,'bank_limit',413)
            first=next((x for x in imports if x.start<=start<=x.end),None)
            last=next((x for x in imports if x.start<=end<=x.end),None)
            opening=boundary(first.opening,old_rows(first),start) if first else None
            closing=boundary(last.opening,old_rows(last),end+ONE) if last else None
            cursor=start
            for b in imports:
                if b.start>cursor:break
                cursor=max(cursor,b.end+ONE)
            total=qs.count()
            check(total<=250000,'bank_limit',413)
            totals=qs.aggregate(incoming=Sum('amount',filter=Q(direction='in'),default=0),outgoing=Sum('amount',filter=Q(direction='out'),default=0))
            check(all(0<=v<=MAX_TOTAL for v in totals.values()),'bank_limit',413)
            operations=[serial(projection(x),x.id,new=True) for x in qs.order_by('-date','id')[offset:offset+limit]]
            return reply(dict(revision=org.revision,account=num,imports=[summarize(x) for x in imports],operations=operations,total=total,**totals,opening=opening,closing=closing,coverage_complete=cursor>end,has_more=offset+limit<total))
    except (BankError,Reject,IntegrityError,OperationalError) as e:return result_error(e)
