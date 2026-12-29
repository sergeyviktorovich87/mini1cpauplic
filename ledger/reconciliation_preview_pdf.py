"""Frozen reconciliation calculation print preview, not a numbered legal act."""
from datetime import date
import re
from io import BytesIO
from django.db import IntegrityError,OperationalError,transaction
from django.views.decorators.http import require_GET
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate,Spacer,KeepTogether
from reportlab.platypus.doctemplate import LayoutError
from .bank import protect,BankError,result_error
from .finance import Reject
from .models import BankReconciliationSnapshot
from .bank_parser import digest
from .pdf import statement_para as p,table,money,fmt_date,REG,BOLD,GRAY,MUTED,attachment
from .reconciliation_projection import SIGN,valid_balance

TITLE='Предварительный расчёт сверки'
NOTICE='НЕ АКТ · НЕ ПОДПИСАН'
KINDS={'sale':'Реализация','pay':'Оплата','refund':'Возврат оплаты','debit':'Дебет','credit':'Кредит','back':'Корректировка кредита'}
def require(condition):
    if not condition:raise Reject('snapshot_integrity_failed',409)

def validate(d):
    require(type(d) is dict and d.get('version')=='bank-reconciliation-data-v1' and d.get('status')=='calculation_saved')
    try:
        baseline,start,end=(date.fromisoformat(d[k]) for k in ('baseline','from','to'))
        require(baseline<=start<=end)
        require(all(type(d[k]) is str and d[k] for k in ('seller','buyer')))
        require(all(valid_balance(d[k]) for k in ('start','debit','credit','end')))
        rows=d['rows']
        require(type(rows) is list and type(d['count']) is int and len(rows)==d['count'])
        # Render only the bounded projection. A larger authenticated frozen
        # calculation is not itself corruption and must never be truncated.
        if len(rows)>1000:raise Reject('preview_layout_limit',409)
        seen=set();totals={1:0,-1:0}
        for row in rows:
            require(type(row) is dict and set(row)=={'id','date','kind','value','contract','reference'})
            require(all(type(row[k]) is str for k in ('id','date','kind','contract','reference')))
            require(row['id'] not in seen and row['id'].partition(':')[0] in ('bank','realization','legacy') and row['id'].partition(':')[2])
            seen.add(row['id'])
            require(start<=date.fromisoformat(row['date'])<=end and row['kind'] in SIGN and valid_balance(row['value']) and row['value']>0)
            totals[SIGN[row['kind']]]+=row['value']
        require(totals[1]==d['debit'] and totals[-1]==d['credit'] and d['start']+d['debit']-d['credit']==d['end'])
    except (ValueError,TypeError,KeyError,AttributeError):raise Reject('snapshot_integrity_failed',409) from None

def reference_label(row):
    # Only canonical internal references for actual supported realization types.
    # User-entered legacy references and unknown forms stay byte-for-byte unchanged.
    if row['id'].startswith('bank:'):return 'Банковская операция'
    ref=row['reference']
    if not row['id'].startswith('realization:'):return ref
    match=re.fullmatch(r'(act|upd2)(?: ([1-9][0-9]{0,7}))?',ref)
    if not match:return ref
    title={'act':'Акт','upd2':'УПД'}[match[1]]
    return title+(' № '+match[2] if match[2] else '')

def render(d):
    validate(d)
    story=[p(TITLE,20,bold=True),p('За период '+fmt_date(d['from'])+' — '+fmt_date(d['to']),10,muted=True),Spacer(1,12),
           p('Организация: '+d['seller'],12,bold=True),p('Контрагент: '+d['buyer'],11),
           p('По всем договорам. База начального остатка: '+fmt_date(d['baseline']),9,muted=True),
           Spacer(1,10),p('Сальдо на начало: '+money(d['start'])+' ₽',11,bold=True)]
    headers=['Дата','Источник / договор','Операция','Дебет, ₽','Кредит, ₽']
    rows=[[p(v,8,bold=True,right=j>=3) for j,v in enumerate(headers)]]
    for i,r in enumerate(d['rows'],1):
        # Bank row reference is an opaque internal operation UUID in the frozen
        # prototype. Do not present it as a payment document number.
        ref=reference_label(r)
        source=f'{i}. '+ref+('\nДоговор: '+r['contract'] if r['contract'] else '')
        rows.append([p(fmt_date(r['date']),8),p(source,8),p(KINDS[r['kind']],8),
                     p(money(r['value']) if SIGN[r['kind']]>0 else '—',8,right=True),
                     p(money(r['value']) if SIGN[r['kind']]<0 else '—',8,right=True)])
    if not d['rows']:rows.append([p('—',8),p('Нет операций за период',8),p('—',8),p('—',8),p('—',8)])
    story += [Spacer(1,10),table(rows,[66,158,78,94,94]),Spacer(1,10),
              KeepTogether([p('Дебет: '+money(d['debit'])+' ₽',10,right=True),p('Кредит: '+money(d['credit'])+' ₽',10,right=True),p('Сальдо на конец: '+money(d['end'])+' ₽',14,bold=True,right=True)])]
    story += [Spacer(1,10),p('Положительное сальдо: задолженность контрагента. Отрицательное: задолженность организации.',8,muted=True),
              p('Только предварительный расчёт из сохранённых данных. Не является актом сверки, не подписан сторонами и не создаёт проводок.',8,muted=True)]
    buf=BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,topMargin=20*mm,bottomMargin=18*mm,title=TITLE,author='Счёт',invariant=1)
    def footer(canvas,doc):
        canvas.saveState()
        canvas.setFont(BOLD,9);canvas.setFillColor(MUTED)
        canvas.drawCentredString(A4[0]/2,A4[1]-11*mm,NOTICE)
        canvas.setStrokeColor(GRAY);canvas.line(16*mm,13*mm,A4[0]-16*mm,13*mm)
        canvas.setFont(REG,8);canvas.drawString(16*mm,9*mm,'Счёт · '+TITLE)
        canvas.drawRightString(A4[0]-16*mm,9*mm,str(doc.page));canvas.restoreState()
    try:doc.build(story,onFirstPage=footer,onLaterPages=footer)
    except LayoutError:raise Reject('preview_layout_limit',409) from None
    return buf.getvalue()

def locate(org,snapshot_id):
    r=BankReconciliationSnapshot.objects.filter(review__organization=org,id=snapshot_id).select_related('review','review__party').first()
    if r is None:raise Reject('not_found',404)
    d=r.data
    require(type(d) is dict and digest(d)==r.data_digest and r.digest==r.review.preview_digest==d.get('snapshot_digest') and d.get('source_digest')==r.review.source_digest)
    require(d.get('organization')==str(org.pk) and d.get('party')==str(r.review.party_id) and r.review.party.organization_id==org.pk)
    require(d.get('baseline')==r.review.baseline.isoformat() and d.get('from')==r.review.start.isoformat() and d.get('to')==r.review.end.isoformat())
    return r

@require_GET
def preview_pdf(request,org_id,snapshot_id):
    try:
        with transaction.atomic():
            org=protect(request,org_id,True)
            if request.GET:raise Reject('invalid_query',400)
            r=locate(org,snapshot_id);data=r.data;fingerprint=r.data_digest
        blob=render(data)
        # Revalidate live actor and scope after potentially expensive rendering.
        # Frozen snapshots do not depend on unrelated current org revision.
        with transaction.atomic():
            org=protect(request,org_id,True)
            require(locate(org,snapshot_id).data_digest==fingerprint)
            return attachment(blob,'reconciliation-preview-'+str(snapshot_id)+'.pdf')
    except (Reject,BankError,IntegrityError,OperationalError) as e:return result_error(e)
