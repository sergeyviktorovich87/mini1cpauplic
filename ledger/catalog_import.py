"""Owner-only append-only directory import. No stored source file or implicit overwrite."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from uuid import UUID
from django.conf import settings
from django.core import signing
from django.db import IntegrityError, OperationalError, connection, transaction
from django.http import UnreadablePostError
from django.views.decorators.http import require_POST
from .catalog_import_parser import parse, check_options, ParseError, MAX_BYTES, identity, valid_inn, PENDING_KIND
from .finance import Reject, fresh_issue_actor
from .models import CatalogItem, Party, PartyDetails, Operation, OrganizationProfile
from .permissions import member_org, access, workspace_owner, effective_memberships, effective_workspace_memberships
from .records import buyer, _insert_new_buyer, save_item, BUYER_KEYS
from .views import reply

SALT='mini1c-directory-import-v1'
MAX_EXISTING=10000
SKIP_ALLOWED={'ready','unchanged_skip','group_skipped'}

def check(condition,error,status=400):
    if not condition:raise Reject(error,status)

def canon(v):
    return json.dumps(v,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(',',':')).encode('ascii')

def digest(v):return hashlib.sha256(canon(v)).hexdigest()

def protect(request,org_id):
    fresh_issue_actor(request)
    check(request.headers.get('X-Mini-Actor')==str(request.user.pk),'account_changed',401)
    org=member_org(request.user,org_id)
    check(org is not None,'not_found',404)
    check(access(request.user,org,('owner',)),'forbidden',403)
    if settings.WORKSPACES_ENABLED:check(workspace_owner(request.user,org.workspace),'forbidden',403)
    m=effective_memberships(request.user).filter(organization_id=org.pk).values('id','role').first()
    w=effective_workspace_memberships(request.user).filter(workspace_id=org.workspace_id).values('id','role','revision','workspace__revision','workspace__owner_id').first() if org.workspace_id is not None else None
    if w:w['workspace__owner_id']=str(w['workspace__owner_id'])
    scope={'actor':str(request.user.pk),'session':hashlib.sha256(request.session.session_key.encode()).hexdigest(),'org':str(org.pk),'membership':m,'workspace_id':str(org.workspace_id) if org.workspace_id else None,'workspace':w}
    return org,scope

def payload(request):
    check(request.content_type=='application/octet-stream' and request.headers.get('Content-Encoding','identity')=='identity','import_invalid_format',415)
    n=request.META.get('CONTENT_LENGTH','')
    check(n.isascii() and n.isdigit() and len(n)<=8 and 0<int(n)<=MAX_BYTES,'import_file_size',413)
    options=request.headers.get('X-Mini-Import-Options','')
    check(options.isascii() and len(options)<=2048,'import_options')
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError()
            d[k]=v
        return d
    try:opts=check_options(json.loads(options,object_pairs_hook=unique))
    except (ValueError,TypeError,RecursionError):raise Reject('import_options') from None
    try:data=request.read(int(n)+1)
    except (OSError,UnreadablePostError):raise Reject('import_invalid_format') from None
    check(len(data)==int(n),'import_invalid_format')
    header,rows=parse(data,opts)
    return opts,hashlib.sha256(data).hexdigest(),header,rows

def prepared(request,org_id):
    # Gate before touching upload; repeat fresh session/access check after CPU-bound parsing.
    with transaction.atomic():_,scope=protect(request,org_id)
    opts,raw_sha,header,rows=payload(request)
    return scope,opts,raw_sha,header,rows

def plan(org,opts,header,rows):
    kind=opts['kind']
    if kind==PENDING_KIND:
        from .catalog_source import plan_pending
        return plan_pending(org,opts,header,rows)
    by_key=defaultdict(list);missing_names=set();incomplete_inns=set()
    if kind=='catalog':
        q=CatalogItem.objects.filter(organization=org).order_by('id')[:MAX_EXISTING+1]
        count=0
        for x in q:
            count+=1;check(count<=MAX_EXISTING,'import_existing_limit',413)
            if not x.code:
                missing_names.add(x.name.strip().casefold());continue
            v={k:getattr(x,k) for k in ('name','unit','price','code','kind')}
            by_key[identity(kind,v)].append((v,x.archived))
    else:
        q=Party.objects.filter(organization=org).select_related('partydetails').order_by('id')[:MAX_EXISTING+1]
        count=0
        for x in q:
            count+=1;check(count<=MAX_EXISTING,'import_existing_limit',413)
            data=x.partydetails.data if hasattr(x,'partydetails') else None
            if type(data) is not dict or type(data.get('inn')) is not str or type(data.get('kpp')) is not str or not data['inn']:
                missing_names.add(x.name.strip().casefold());continue
            key=identity(kind,data)
            if len(data['inn'])==10 and not data['kpp']:
                incomplete_inns.add(data['inn']);missing_names.add(x.name.strip().casefold())
            v=dict(data)
            if set(v)!=BUYER_KEYS or v.get('name')!=x.name or (len(v['inn'])==12 and v['kpp']):
                # Malformed/incomplete existing record cannot be treated as identical.
                v=None
            by_key[key].append((v,x.archived))
    demo=OrganizationProfile.objects.filter(organization=org,demo=True).exists()
    result=[]
    for r in rows:
        item=dict(r);data=r.get('data')
        if r['status']=='ready':
            if kind=='party':
                try:data=buyer(data,demo)
                except Reject as e:
                    item.update(status='error',error=e.error);result.append(item);continue
                item['data']=data
            same=by_key.get(r['key'],[])
            if data['name'].casefold() in missing_names or (kind=='party' and data['inn'] in incomplete_inns):item['status']='ambiguous_existing'
            elif len(same)>1:item['status']='ambiguous_existing'
            elif same:
                previous,archived=same[0]
                item['status']='archived_conflict' if archived else 'unchanged_skip' if previous==data else 'existing_conflict'
        result.append(item)
    counts=dict(sorted(Counter(r['status'] for r in result).items()))
    skip_review=sum(c for s,c in counts.items() if s not in SKIP_ALLOWED)
    return {'header':header,'rows':result,'counts':counts,'new_count':counts.get('ready',0),'skip_review_count':skip_review}

def append_confirmed_buyers(org,ready):
    """Optimized append of already-rechecked ready rows under the same lock.
    Reuse the common field validator and insert helper of normal save_buyer,
    AND independently check all keys against the current scoped database in
    bounded IN queries. This avoids repeating a full JSON-table scan for each
    row, but does not waive duplicate checks or rely solely on preview state.
    """
    check(connection.vendor=='sqlite' and connection.in_atomic_block and connection.settings_dict.get('OPTIONS',{}).get('transaction_mode')=='IMMEDIATE','import_write_lock_required',503)
    check(type(ready) is list and 1<=len(ready)<=1000,'import_nothing_to_create',409)
    demo=OrganizationProfile.objects.filter(organization=org,demo=True).exists()
    clean=[];keys=set()
    for row in ready:
        d=buyer(row,demo)
        # Do not let an independently invoked helper insert incomplete keys.
        check(d==row and valid_inn(d['inn']) and ((len(d['inn'])==10 and bool(d['kpp'])) or (len(d['inn'])==12 and not d['kpp'])),'import_invalid_identity',409)
        key=(d['inn'],d['kpp']);check(key not in keys,'duplicate_buyer',409)
        keys.add(key);clean.append(d)
    inns=sorted({inn for inn,_ in keys})
    for offset in range(0,len(inns),200):
        # Exact scoped INN candidates, then full KPP key in decoded JSON. Each
        # row uses the same canonical string identity as normal save_buyer.
        candidates=PartyDetails.objects.filter(party__organization=org,data__inn__in=inns[offset:offset+200]).values_list('data',flat=True)
        for existing in candidates.iterator(chunk_size=200):
            check(type(existing) is dict and type(existing.get('inn')) is str and type(existing.get('kpp')) is str,'import_invalid_existing_identity',409)
            # Incomplete/invalid existing branches and legacy IP KPP must
            # not pass even if the helper is invoked without the plan guard.
            ei,ek=existing['inn'],existing['kpp']
            check((len(ei)==10 and re.fullmatch('[0-9]{9}',ek)) or (len(ei)==12 and not ek),'import_invalid_existing_identity',409)
            check((ei,ek) not in keys,'duplicate_buyer',409)
    # No bulk_create: normal shared per-record persistence and model safeguards.
    for d in clean:_insert_new_buyer(org,d)

def confirmation(scope,org,opts,raw_sha,review):
    return {'version':1,'scope':scope,'revision':org.revision,'options_sha256':digest(opts),'source_sha256':raw_sha,'plan_sha256':digest(review),'new_count':review['new_count'],'skip_review_count':review['skip_review_count']}

def error(exc):
    if isinstance(exc,Reject):return reply({'error':exc.error},exc.status)
    if isinstance(exc,ParseError):return reply({'error':str(exc)},400)
    if isinstance(exc,IntegrityError):return reply({'error':'import_conflict'},409)
    if isinstance(exc,OperationalError) and 'locked' in str(exc).lower():return reply({'error':'retry'},503)
    raise exc

@require_POST
def preview(request,org_id):
    try:
        scope,opts,raw_sha,header,rows=prepared(request,org_id)
        with transaction.atomic():
            org,again=protect(request,org_id)
            check(scope==again,'import_access_changed',409)
            review=plan(org,opts,header,rows)
            token=signing.dumps(confirmation(scope,org,opts,raw_sha,review),salt=SALT)
            # Never include existing raw workbook data or persist row-level diagnostics.
            return reply(dict(review,organization=str(org.pk),organization_name=org.name,revision=org.revision,kind=opts['kind'],preview_token=token))
    except (Reject,ParseError,IntegrityError,OperationalError) as e:return error(e)

@require_POST
def commit(request,org_id):
    try:
        scope,opts,raw_sha,header,rows=prepared(request,org_id)
        token=request.headers.get('X-Mini-Import-Preview',''); skip=request.headers.get('X-Mini-Import-Skip-Confirmed','')
        expected=request.headers.get('X-Mini-Expected-Revision',''); count=request.headers.get('X-Mini-Import-New-Count','')
        check(token.isascii() and 1<=len(token)<=4096 and skip in ('yes','no'),'import_confirmation_required')
        check(expected.isascii() and expected.isdigit() and len(expected)<=19 and 0<=int(expected)<2**63-1,'invalid_revision')
        check(count.isascii() and count.isdigit() and len(count)<=4 and 0<int(count)<=1000,'import_nothing_to_create')
        try:key=UUID(request.headers.get('Idempotency-Key',''));check(key.version==4,'invalid_key')
        except (ValueError,TypeError):raise Reject('invalid_key') from None
        expected=int(expected);count=int(count)
        # Request digest binds exact file/options/confirmation and current actor/session/role scope.
        req_hash=digest(['directory-import-v1',scope,opts,raw_sha,token,expected,count,skip])
        with transaction.atomic():
            org,again=protect(request,org_id)
            check(scope==again,'import_access_changed',409)
            prior=Operation.objects.filter(organization=org,key=key).first()
            if prior:
                check(prior.actor_id==request.user.pk and prior.request_hash==req_hash,'idempotency_conflict',409)
                return reply(prior.result)
            try:approved=signing.loads(token,salt=SALT,max_age=900)
            except (signing.BadSignature,TypeError,ValueError):raise Reject('import_preview_invalid',409) from None
            check(org.revision==expected,'revision_conflict',409)
            review=plan(org,opts,header,rows)
            check(approved==confirmation(scope,org,opts,raw_sha,review) and count==review['new_count'],'import_preview_changed',409)
            check(not review['skip_review_count'] or skip=='yes','import_skip_confirmation_required',409)
            check(count>0,'import_nothing_to_create',409)
            # All inserts use existing validators/persistence, never update/archive any row.
            ready_status='ready_pending' if opts['kind']==PENDING_KIND else 'ready'
            ready=[r['data'] for r in review['rows'] if r['status']==ready_status]
            check(len(ready)==count,'import_preview_changed',409)
            if opts['kind']=='party':append_confirmed_buyers(org,ready)
            elif opts['kind']==PENDING_KIND:
                from .catalog_source import append_pending
                append_pending(org,opts,ready)
            else:
                for d in ready:save_item(org,{'item':None,'details':d})
            org.revision+=1;org.save(update_fields=['revision'])
            result={'kind':opts['kind'],'created':count,'counts':review['counts'],'revision':org.revision}
            if opts['kind']==PENDING_KIND:result['source_key']=opts['source_key']
            Operation.objects.create(organization=org,key=key,actor=request.user,request_hash=req_hash,result=result)
            return reply(result,201)
    except (Reject,ParseError,IntegrityError,OperationalError) as e:return error(e)
