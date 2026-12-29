"""Read-only organization dashboard and filtered lists."""
from calendar import monthrange
from datetime import date
import re
from django.db import connection
from django.db.models import Q,F,Sum,Func,CharField,TextField
from django.db.models.functions import Cast
from django.views.decorators.http import require_GET
from django.utils import timezone
from .finance import Reject,string,total_for,MAX_AGGREGATE
from .records import snapshot_response,page_param
from .models import Invoice,InvoiceDraft,OrganizationProfile

def month_param(request,required=False):
    value=request.GET.get('month')
    if value is None and not required:return None
    if value is None or not re.fullmatch(r'[0-9]{4}-[0-9]{2}',value):raise Reject('invalid_month')
    try:
        y,m=map(int,value.split('-'));start=date(y,m,1);end=date(y,m,monthrange(y,m)[1])
    except ValueError:raise Reject('invalid_month')
    return value,start,end

def profile_flags(org):
    demo=OrganizationProfile.objects.filter(organization=org).values_list('demo',flat=True).first()
    return {'demo':True if demo is None else demo,'profile_ready':demo is not None}

def folded_field(field):
    # SQLite LIKE/LOWER are ASCII-only; casefold both operands before escaped ORM contains.
    connection.ensure_connection()
    connection.connection.create_function('mini_casefold',1,lambda s:s.casefold() if isinstance(s,str) else None,deterministic=True)
    return Func(F(field),function='mini_casefold',output_field=CharField())

def search(q,request,buyer,number):
    query=string(request.GET.get('q',''),180,True)
    if not query:return q
    return q.annotate(search_buyer=folded_field(buyer),search_number=Cast(F(number),TextField())).filter(Q(search_buyer__contains=query.casefold())|Q(search_number__contains=query))

def invoices_base(org,month):
    q=Invoice.objects.filter(organization=org)
    if month:q=q.filter(date__gte=month[1],date__lte=month[2])
    return q

def enriched(q):
    return q.annotate(paid=Sum('movement__value',filter=Q(movement__kind='pay'),default=0),sold=Sum('movement__value',filter=Q(movement__kind='sale'),default=0))

def row(i):
    return {'id':str(i.id),'number':i.number,'date':i.date.isoformat(),'payment_due':i.due.isoformat(),'buyer':i.buyer_name,'total':i.total,'vat_total':i.vat_total,'status':i.status,'paid':i.paid,'sold':i.sold,'due':i.total-i.paid}

def invoices_read(request,org):
    month=month_param(request);page=page_param(request);status=request.GET.get('status','all')
    if status not in ('all','open','paid','overdue','void'):raise Reject('invalid_status')
    q=enriched(search(invoices_base(org,month),request,'buyer_name','number'))
    if status=='void':q=q.filter(status='void')
    elif status in ('open','overdue','paid'):
        q=q.exclude(status='void')
        q=q.filter(paid__gte=F('total')) if status=='paid' else q.filter(paid__lt=F('total'))
        if status=='overdue':q=q.filter(due__lt=timezone.localdate())
    count=q.count();rows=q.order_by('-date','-number','id')[(page-1)*50:page*50]
    return {'revision':org.revision,'count':count,'rows':[row(i) for i in rows],**profile_flags(org)}

def drafts_base(org,month):
    q=InvoiceDraft.objects.filter(organization=org,issued_invoice__isnull=True)
    if month:q=q.filter(data__date__startswith=month[0]+'-')
    return q

def draft_line_total(line):
    # Drafts persist immutable catalog classification alongside the arithmetic
    # fields. Keep total_for's strict monetary contract and reject unexpected
    # persisted metadata; do not re-read mutable catalog records.
    fields={"name","unit","qty","price"}
    if type(line)!=dict or set(line) not in (fields,fields|{"kind","code"}):raise Reject("invalid_line")
    if "kind" in line:
        if line["kind"] not in ("goods","service"):raise Reject("invalid_line_kind")
        string(line["code"],30,True)
    return total_for({k:line[k] for k in fields})["total"]

def drafts_read(request,org):
    page=page_param(request);month=month_param(request)
    q=search(drafts_base(org,month),request,'party__name','data__number')
    count=q.count();rows=q.select_related('party').order_by('id')[(page-1)*50:page*50]
    return {'count':count,'page':page,**profile_flags(org),'rows':[{'id':i.id,'data':i.data,'buyer':i.party.name,'total':sum(draft_line_total(l) for l in i.data['lines'])} for i in rows]}

@require_GET
def summary(request,org_id):
    def read(org):
        if 'register' in request.GET:
            from .register import documents
            return documents(request, org)
        month=month_param(request,True)
        q=enriched(invoices_base(org,month).exclude(status='void'))
        total=q.aggregate(gross=Sum('total',default=0),received=Sum('paid',default=0))
        late=q.filter(due__lt=timezone.localdate(),paid__lt=F('total'))
        overdue=late.aggregate(gross=Sum('total',default=0),received=Sum('paid',default=0))
        if total['gross']>MAX_AGGREGATE or not 0<=total['received']<=total['gross'] or not 0<=overdue['received']<=overdue['gross']<=total['gross']:raise Reject('aggregate_limit',409)
        return {**profile_flags(org),'total':total['gross'],'paid':total['received'],'due':total['gross']-total['received'],'overdue':overdue['gross']-overdue['received'],'overdue_count':late.count(),'drafts_count':drafts_base(org,month).count(),'rows':[row(i) for i in q.order_by('-date','-number','id')[:3]]}
    return snapshot_response(request,org_id,read,fresh_issue=("register" in request.GET and bool(request.headers.get("X-Mini-Issue-Key"))))
