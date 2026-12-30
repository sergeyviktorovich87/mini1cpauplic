"""Pending 1C source rows are private, never ordinary catalog items until promotion."""
from collections import Counter, defaultdict

from django.db import IntegrityError, connection
from django.views.decorators.http import require_http_methods, require_POST

from .catalog_import_parser import canonical_source_uuid
from .finance import Reject, MAX, integer, string, uuid, mutation
from .models import CatalogItem, CatalogSourceEntry
from .records import page_param, save_item, snapshot_response
from .views import reply

MAX_EXISTING=10000


def check(value,error,status=400):
    if not value:raise Reject(error,status)


def source_data(entry):
    return {'name':entry.source_name,'unit':entry.source_unit,'article':entry.source_article,'source_uuid':str(entry.source_uuid)}


def comparison(data):
    return (data['name'].strip().casefold(),data['unit'].strip().casefold(),data['article'].strip().casefold())


def plan_pending(org,opts,header,rows):
    key=opts['source_key']
    by_uuid={};ambig_names=set();ambig_articles=set();linked_here=set()
    count=0
    for entry in CatalogSourceEntry.objects.filter(organization=org).select_related('catalog_item').order_by('id')[:MAX_EXISTING+1]:
        count+=1;check(count<=MAX_EXISTING,'import_existing_limit',413)
        if entry.source_key==key:
            by_uuid[str(entry.source_uuid)]=entry
            if entry.catalog_item_id:linked_here.add(entry.catalog_item_id)
        else:
            # A different namespace may denote a different desktop database;
            # never merge automatically with an existing pending or completed row.
            for d in (source_data(entry),{'name':entry.name,'unit':entry.unit,'article':entry.code}):
                k=comparison(d);ambig_names.add(k)
                if k[2]:ambig_articles.add(k[2])
    count=0
    for item in CatalogItem.objects.filter(organization=org).order_by('id')[:MAX_EXISTING+1]:
        count+=1;check(count<=MAX_EXISTING,'import_existing_limit',413)
        if item.id in linked_here:continue
        k=comparison({'name':item.name,'unit':item.unit,'article':item.code});ambig_names.add(k)
        if k[2]:ambig_articles.add(k[2])
    same_names=Counter(r['data']['name'].casefold() for r in rows if r.get('data'))
    prior_names=defaultdict(set)
    for u,e in by_uuid.items():
        prior_names[e.source_name.casefold()].add(u)
    result=[]
    for row in rows:
        item=dict(row)
        if row['status']=='ready_pending':
            d=row['data'];u=d['source_uuid'];existing=by_uuid.get(u)
            if same_names[d['name'].casefold()]>1 or prior_names[d['name'].casefold()]-{u}:item['duplicate_name']=True
            if existing:
                item['status']='archived_conflict' if existing.archived or (existing.catalog_item_id and existing.catalog_item.archived) else 'unchanged_skip' if source_data(existing)==d else 'existing_conflict'
            else:
                k=comparison(d)
                if k in ambig_names or (k[2] and k[2] in ambig_articles):
                    # No inferred match or overwrite. A caller changing this
                    # explicit policy must make and confirm a new preview.
                    if opts['ambiguous_policy']=='create':item['ambiguous_existing']=True
                    else:item['status']='ambiguous_existing'
        result.append(item)
    counts=dict(sorted(Counter(r['status'] for r in result).items()))
    return {'header':header,'source_key':opts['source_key'],'ambiguous_policy':opts['ambiguous_policy'],
            'rows':result,'counts':counts,'new_count':counts.get('ready_pending',0),
            'skip_review_count':sum(n for status,n in counts.items() if status not in ('ready_pending','unchanged_skip'))}


def append_pending(org,opts,rows):
    # Caller rechecked signed plan and source hash in same write transaction.
    check(connection.vendor=='sqlite' and connection.in_atomic_block and connection.settings_dict.get('OPTIONS',{}).get('transaction_mode')=='IMMEDIATE','import_write_lock_required',503)
    check(type(rows) is list and 1<=len(rows)<=1000,'import_nothing_to_create',409)
    for row in rows:
        CatalogSourceEntry.objects.create(organization=org,source_key=opts['source_key'],source_uuid=canonical_source_uuid(row['source_uuid']),
            source_name=row['name'],source_unit=row['unit'],source_article=row['article'],name=row['name'],unit=row['unit'],code=row['article'])


def serialize(entry):
    return {'id':str(entry.id),'source_key':entry.source_key,**source_data(entry),'details':{
        'name':entry.name,'unit':entry.unit,'code':entry.code,'price':entry.pending_price,'kind':entry.pending_kind},
        'catalog_item':str(entry.catalog_item_id) if entry.catalog_item_id else None,'archived':entry.archived,
        'missing':([field for field,value in (('kind',entry.pending_kind),('price',entry.pending_price)) if value is None] if entry.catalog_item_id is None else [])}


def lookup(org,value):
    entry=CatalogSourceEntry.objects.filter(organization=org,id=uuid(value)).first()
    if not entry:raise Reject('not_found',404)
    if entry.catalog_item_id:raise Reject('catalog_source_completed',409)
    return entry


def edit_pending(org,data):
    entry=lookup(org,data['entry'])
    check(not entry.archived,'catalog_source_archived',409)
    d=data['details'];check(type(d) is dict and set(d)=={'name','unit','code','price','kind'},'invalid_item')
    check(type(data['complete']) is bool,'invalid_complete')
    clean={'name':string(d['name'],190),'unit':string(d['unit'],12),'code':string(d['code'],30,True),
           'price':None if d['price'] is None else integer(d['price'],0,MAX),'kind':d['kind']}
    check(clean['kind'] is None or type(clean['kind']) is str and clean['kind'] in ('goods','service'),'invalid_item')
    if data['complete']:
        check(clean['price'] is not None and clean['kind'] is not None,'catalog_source_incomplete',409)
        created=save_item(org,{'item':None,'details':clean})
        entry.catalog_item_id=uuid(created['id'])
    entry.name=clean['name'];entry.unit=clean['unit'];entry.code=clean['code'];entry.pending_price=clean['price'];entry.pending_kind=clean['kind']
    entry.save(update_fields=['name','unit','code','pending_price','pending_kind','catalog_item'])
    return serialize(entry)


def archive_pending(org,data):
    entry=lookup(org,data['entry']);check(type(data['archived']) is bool,'invalid_archive_state')
    entry.archived=data['archived'];entry.save(update_fields=['archived'])
    return serialize(entry)


@require_http_methods(['GET','POST'])
def pending(request,org_id):
    if request.method=='POST':
        try:return mutation(request,org_id,'catalog-source-pending',['entry','details','complete'],edit_pending)
        except IntegrityError:return reply({'error':'catalog_source_conflict'},409)
    def read(org):
        qs=CatalogSourceEntry.objects.filter(organization=org)
        state=request.GET.get('state','pending')
        check(state in ('pending','archived','completed'),'invalid_archive_state')
        pending=qs.filter(catalog_item__isnull=True,archived=False).count()
        if state=='completed':qs=qs.filter(catalog_item__isnull=False)
        else:qs=qs.filter(catalog_item__isnull=True,archived=state=='archived')
        qs=qs.order_by('name','id');page=page_param(request)
        return {'count':qs.count(),'pending_count':pending,'page':page,'rows':[serialize(e) for e in qs[(page-1)*100:page*100]]}
    return snapshot_response(request,org_id,read,fresh_issue=True)


@require_POST
def archive(request,org_id):
    try:return mutation(request,org_id,'catalog-source-archive',['entry','archived'],archive_pending)
    except IntegrityError:return reply({'error':'catalog_source_conflict'},409)
