"""Private server-rendered invoice and statement PDF, no payment QR.
All monetary values rendered from exact server integer amounts.
"""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from datetime import date
from django.http import HttpResponse
from django.db import transaction, OperationalError
from django.views.decorators.http import require_GET
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT,TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether
from .finance import Reject,member,integer,statement_period,statement_snapshot,SIGN,amount_paid
from .models import Invoice,Party,OrganizationProfile,StatementDocument
from .views import reply

FONT=Path(__file__).resolve().parents[1]/"fonts"
REG="MiniSans";BOLD="MiniSansBold"
for name,filename in ((REG,"DejaVuSans.ttf"),(BOLD,"DejaVuSans-Bold.ttf")):
    if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,str(FONT/filename)))
INK=colors.HexColor("#20283c");MUTED=colors.HexColor("#546076");ACCENT=colors.HexColor("#5944c9")
GRAY=colors.HexColor("#e4e6ed");PALE=colors.HexColor("#f5f4fa")
FONT_MAP={name:pdfmetrics.getFont(name).face.charToGlyph for name in (REG,BOLD)}
def money(n):
    sign="−" if n<0 else ""
    n=abs(n)
    return sign+f"{n//100:,}".replace(","," ")+f",{n%100:02d}"
def qty(n):
    return str(n//1000)+(f",{n%1000:03d}".rstrip("0") if n%1000 else "")
def fmt_date(d):
    return date.fromisoformat(d).strftime("%d.%m.%Y") if isinstance(d,str) else d.strftime("%d.%m.%Y")
def para(s,size=9,bold=False,muted=False,right=False,statement_fallback=False):
    s=str(s).replace("\t"," ").replace("\r\n","\n").replace("\r","\n")
    font=BOLD if bold else REG
    markup=escape(s).replace("\n","<br/>")
    # Never silently replace unsupported symbols in accounting documents.
    if any(ord(c) not in FONT_MAP[font] and c!="\n" for c in s):
        if not statement_fallback:raise Reject("unsupported_pdf_character",409)
        # Reuse the embedded classic-invoice fonts for symbols missing in
        # DejaVu, without changing any source text or relying on viewer fonts.
        from itertools import groupby
        from .classic_invoice import NORMAL as ALT_REG,BOLD as ALT_BOLD,GLYPHS
        alt=ALT_BOLD if bold else ALT_REG
        def use_alt(c):
            if c=="\n" or ord(c) in FONT_MAP[font]:return False
            if ord(c) not in GLYPHS[alt]:raise Reject("unsupported_pdf_character",409)
            return True
        parts=[]
        for alternate,group in groupby(s,key=use_alt):
            part=escape("".join(group)).replace("\n","<br/>")
            parts.append(f'<font name="{alt}">{part}</font>' if alternate else part)
        markup="".join(parts)
    style=ParagraphStyle("p",fontName=font,fontSize=size,leading=size*1.35,textColor=MUTED if muted else INK,alignment=TA_RIGHT if right else TA_LEFT,splitLongWords=True)
    return Paragraph(markup,style)
def statement_para(s,size=9,bold=False,muted=False,right=False):
    return para(s,size,bold,muted,right,statement_fallback=True)
def table(rows,widths,header=True):
    t=Table(rows,colWidths=widths,repeatRows=1 if header else 0,hAlign="LEFT",splitByRow=1)
    rules=[("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),7),("BOTTOMPADDING",(0,0),(-1,-1),7),("LINEBELOW",(0,0),(-1,-1),0.35,GRAY)]
    if header:rules.append(("BACKGROUND",(0,0),(-1,0),PALE))
    t.setStyle(TableStyle(rules));return t
def document(story,title,warning):
    buf=BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,topMargin=20*mm,bottomMargin=18*mm,title=title,author="Счёт")
    def footer(canvas,doc):
        canvas.saveState()
        canvas.setStrokeColor(GRAY);canvas.line(16*mm,13*mm,A4[0]-16*mm,13*mm)
        canvas.setFont(REG,8);canvas.setFillColor(MUTED)
        canvas.drawString(16*mm,9*mm,"Счёт  ·  "+title)
        canvas.drawRightString(A4[0]-16*mm,9*mm,str(doc.page))
        if warning:
            canvas.setFont(BOLD,9);canvas.setFillColor(colors.HexColor("#ad332d"))
            canvas.drawCentredString(A4[0]/2,A4[1]-11*mm,warning)
        canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return buf.getvalue()
def person(title,d,bank=False):
    fields=[("ИНН",d.get("inn")),("КПП",d.get("kpp")),("Адрес",d.get("address"))]
    if bank:fields += [("Банк",d.get("bank")),("БИК",d.get("bic")),("р/с",d.get("acc")),("к/с",d.get("corr"))]
    return [para(title,8,muted=True),para(d["name"],12,bold=True)]+[para(k+": "+v,9) for k,v in fields if v]+[Spacer(1,8)]
def invoice_document_v1(d):
    title=f"Счёт № {d['number']}"
    if d["status"]=="void":warning="АННУЛИРОВАН · НЕ ОПЛАЧИВАТЬ"
    elif d["paid"]==d["total"]:warning="ОПЛАЧЕН · НЕ ОПЛАЧИВАТЬ ПОВТОРНО"
    else:warning="ДЕМО · НЕ ДЛЯ ОПЛАТЫ" if d["demo"] else ""
    if d["demo"] and not warning.startswith("ДЕМО"):warning="ДЕМО · "+warning
    story=[para(title,22,bold=True),para("от "+fmt_date(d["date"])+"  ·  Срок оплаты: "+fmt_date(d["due"]),10,muted=True),Spacer(1,15)]
    story+=person("ПОСТАВЩИК / ИСПОЛНИТЕЛЬ",d["seller"],True)+person("ПОКУПАТЕЛЬ / ЗАКАЗЧИК",d["buyer"])
    if d["contract"]:story+=[para("Договор: "+d["contract"]),Spacer(1,8)]
    rows=[[para(v,8,bold=True,right=j>=3) for j,v in enumerate(["№","Наименование","Ед.","Кол-во","Цена, ₽","Сумма, ₽"])]]
    for j,l in enumerate(d["lines"],1):
        rows.append([para(j,8),para(l["name"]),para(l["unit"],8),para(qty(l["qty"]),8,right=True),para(money(l["price"]),8,right=True),para(money(l["total"]),8,right=True)])
    story += [table(rows,[24,164,42,64,92,106]),Spacer(1,12)]
    vat="Без НДС" if d["vat"]=="none" else "В том числе НДС "+d["vat"]+"%: "+money(d["vat_total"])+" ₽"
    totals=[para(vat,10,right=True),para("Сумма счёта: "+money(d["total"])+" ₽",12,bold=True,right=True)]
    if d["paid"]:totals+=[para("Учтено оплат: "+money(d["paid"])+" ₽",10,right=True)]
    totals+=[para("К оплате осталось: "+money(d["total"]-d["paid"])+" ₽",15,bold=True,right=True)]
    if d["status"]=="void":totals=[para("Счёт аннулирован. Оплату не производить.",12,bold=True,right=True)]+totals[0:1]+[para("Сумма аннулированного счёта: "+money(d["total"])+" ₽",10,right=True)]
    story += [KeepTogether(totals)]
    if d["note"]:story+=[Spacer(1,10),para("Комментарий: "+d["note"])]
    story += [Spacer(1,16),para("Подписант: "+(d["seller"].get("sign") or "________________")),para("Документ без электронной подписи. QR для оплаты не сформирован.",8,muted=True)]
    return document(story,title,warning)
# Classic monochrome invoice: bank details above title and compact ruled table.
MONTHS=["января","февраля","марта","апреля","мая","июня","июля","августа","сентября","октября","ноября","декабря"]
def date_words(value):
    d=date.fromisoformat(value) if isinstance(value,str) else value
    return f"{d.day:02d} {MONTHS[d.month-1]} {d.year} г."
def plural(n,forms):return forms[2] if 11<=n%100<=14 else forms[0] if n%10==1 else forms[1] if 2<=n%10<=4 else forms[2]
def amount_words(n):
    units=["","один","два","три","четыре","пять","шесть","семь","восемь","девять","десять","одиннадцать","двенадцать","тринадцать","четырнадцать","пятнадцать","шестнадцать","семнадцать","восемнадцать","девятнадцать"]
    tens=["","","двадцать","тридцать","сорок","пятьдесят","шестьдесят","семьдесят","восемьдесят","девяносто"]
    hundreds=["","сто","двести","триста","четыреста","пятьсот","шестьсот","семьсот","восемьсот","девятьсот"]
    groups=[(),("тысяча","тысячи","тысяч"),("миллион","миллиона","миллионов"),("миллиард","миллиарда","миллиардов")]
    rub,kop=divmod(n,100);out=[]
    for i in range(3,-1,-1):
        v=(rub//(1000**i))%1000
        if not v:continue
        if v//100:out.append(hundreds[v//100])
        rem=v%100
        if rem>=20:out.append(tens[rem//10]);rem%=10
        if rem:out.append(("одна" if rem==1 else "две") if i==1 and rem in (1,2) else units[rem])
        if i:out.append(plural(v,groups[i]))
    if not out:out=["ноль"]
    out += [plural(rub,("рубль","рубля","рублей")),f"{kop:02d}",plural(kop,("копейка","копейки","копеек"))]
    return " ".join(out).capitalize()
def classic_table(rows,widths,spans=(),header=False):
    t=Table(rows,colWidths=widths,repeatRows=1 if header else 0,hAlign="LEFT",splitByRow=1)
    rules=[("GRID",(0,0),(-1,-1),0.55,colors.black),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),4),("RIGHTPADDING",(0,0),(-1,-1),4),("TOPPADDING",(0,0),(-1,-1),3),("BOTTOMPADDING",(0,0),(-1,-1),3)]
    rules.extend(("SPAN",a,b) for a,b in spans);t.setStyle(TableStyle(rules));return t
def blackline():
    from reportlab.platypus import HRFlowable
    return HRFlowable(width=492,thickness=.8,color=colors.black,spaceBefore=5,spaceAfter=5,hAlign="LEFT")
def details_text(d):
    return ", ".join(x for x in [d.get("name"),"ИНН "+d["inn"] if d.get("inn") else "","КПП "+d["kpp"] if d.get("kpp") else "",d.get("address")] if x)
def invoice_document_v2(d):
    title=f"Счёт на оплату № {d['number']} от {date_words(d['date'])}"
    warning="АННУЛИРОВАН · НЕ ОПЛАЧИВАТЬ" if d["status"]=="void" else ("ОПЛАЧЕН · НЕ ОПЛАЧИВАТЬ ПОВТОРНО" if d["paid"]==d["total"] else "")
    if d["demo"]:warning="ДЕМО · "+(warning or "НЕ ДЛЯ ОПЛАТЫ")
    s=d["seller"]
    bank=classic_table([
      [para(s.get("bank","") or "—",9), "", para("БИК",8),para(s.get("bic","") or "—",9)],
      [para("Банк получателя",7), "",para("Сч. №",8),para(s.get("corr","") or "—",9)],
      [para("ИНН   "+(s.get("inn") or "—"),9),para("КПП   "+(s.get("kpp") or "—"),9),para("Сч. №",8),para(s.get("acc","") or "—",9)],
      [para(s["name"],9),"","",""],
      [para("Получатель",7),"","",""]
    ],[154,115,38,185],spans=[((0,0),(1,0)),((0,1),(1,1)),((0,3),(1,3)),((0,4),(1,4)),((2,2),(2,4)),((3,2),(3,4))])
    story=[bank,Spacer(1,13),para(title,14,bold=True),para("Срок оплаты: "+fmt_date(d["due"]),8,muted=True),blackline()]
    parties=Table([[para("Поставщик (Исполнитель):",9),para(details_text(s),9,bold=True)],
      [para("Покупатель (Заказчик):",9),para(details_text(d["buyer"]),9,bold=True)],
      [para("Основание:",9),para(d["contract"] or "—",9,bold=True)]],colWidths=[94,398],hAlign="LEFT")
    parties.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),2),("RIGHTPADDING",(0,0),(-1,-1),4),("TOPPADDING",(0,0),(-1,-1),4),("BOTTOMPADDING",(0,0),(-1,-1),4)]))
    story+=[parties,Spacer(1,5)]
    rows=[[para(v,8,bold=True,right=j>=4) for j,v in enumerate(["№","Товары (работы, услуги)","Кол-во","Ед.","Цена","Сумма"])]]
    for j,l in enumerate(d["lines"],1):
        rows.append([para(j,8),para(l["name"],8),para(qty(l["qty"]),8,right=True),para(l["unit"],8),para(money(l["price"]),8,right=True),para(money(l["total"]),8,right=True)])
    story += [classic_table(rows,[30,170,65,41,90,96],header=True),Spacer(1,7)]
    taxlabel="Без налога (НДС)" if d["vat"]=="none" else "В том числе НДС "+d["vat"]+"%"
    values=[("Итого:",money(d["total"])),(taxlabel+":","—" if d["vat"]=="none" else money(d["vat_total"]))]
    if d["status"]=="void":values.append(("Аннулирован · к оплате:", "0,00"))
    elif d["paid"]:values.extend([("Учтено оплат:",money(d["paid"])),("К оплате осталось:",money(d["total"]-d["paid"]))])
    else:values.append(("Всего к оплате:",money(d["total"])))
    totals=Table([[para(k,9,bold=True,right=True),para(v,9,bold=True,right=True)] for k,v in values],colWidths=[370,122],hAlign="LEFT")
    totals.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),2),("BOTTOMPADDING",(0,0),(-1,-1),2)]))
    story+=[KeepTogether([totals,Spacer(1,6),para(f"Всего наименований {len(d['lines'])}, на сумму {money(d['total'])} руб.",9),para(amount_words(d["total"]),9,bold=True),blackline()])]
    if d["note"]:story+=[para("Комментарий: "+d["note"],8),Spacer(1,6)]
    role="Предприниматель" if s["name"].strip().lower().startswith(("ип ","индивидуальный предприниматель")) else "Руководитель / подписант"
    sign=Table([[para(role,9,bold=True),para(s.get("sign") or "________________",9,right=True)]],colWidths=[150,342],hAlign="LEFT")
    sign.setStyle(TableStyle([("LINEBELOW",(1,0),(1,0),.5,colors.black),("VALIGN",(0,0),(-1,-1),"BOTTOM"),("TOPPADDING",(0,0),(-1,-1),9),("BOTTOMPADDING",(0,0),(-1,-1),3)]))
    story += [sign,Spacer(1,5),para("Экземпляр сформирован из данных документа. Электронная подпись и платёжный QR не сформированы.",7,muted=True)]
    return document(story,f"Счёт № {d['number']}",warning)
def invoice_document(d):
    if d.get("template")=="invoice-v1":return invoice_document_v1(d)
    if d.get("template")=="invoice-v2":return invoice_document_v2(d)
    if d.get("template")=="invoice-v4-custom":
        from .print_layout_render import render_invoice
        if not d.get("layout"):raise Reject("print_layout_state_invalid",409)
        return render_invoice(d,d["layout"]["payload"],d["layout"]["extra_page"])
    if d.get("template") not in (None,"invoice-v3"):raise Reject("unsupported_template",409)
    from .classic_invoice import invoice
    return invoice(d,money,qty,date_words,amount_words,fmt_date)

KIND={"sale":"Реализация","pay":"Оплата","debit":"Дебет","credit":"Кредит","refund":"Возврат","back":"Возврат"}
def statement_movement_reference(reference,contract):
    """The exact print-bound movement text used in reconciliation acts."""
    return statement_para(reference+("\nДоговор: "+contract if contract else ""),8)
def statement_document(d):
    title="Акт сверки взаиморасчётов"+(f" № {d['number']}" if d.get("number") is not None else "")
    story=[statement_para(title,20,bold=True),statement_para(("От "+fmt_date(d["document_date"])+" · " if d.get("document_date") else "")+"За период "+fmt_date(d["from"])+" — "+fmt_date(d["to"]),10,muted=True),Spacer(1,12),statement_para(d["seller"],13,bold=True),statement_para("Контрагент: "+d["buyer"],11)]
    if d["contract"]:story.append(statement_para("Договор: "+d["contract"]))
    else:story.append(statement_para("По всем договорам",9,muted=True))
    story += [Spacer(1,10),statement_para("Сальдо на начало: "+money(d["start"])+" ₽",11,bold=True)]
    rows=[[statement_para(v,8,bold=True,right=j>=3) for j,v in enumerate(["Дата","Документ / договор","Операция","Дебет, ₽","Кредит, ₽"])]]
    for m in d["rows"]:
        rows.append([statement_para(fmt_date(m["date"]),8),statement_movement_reference(m["reference"],m["contract"]),statement_para(KIND[m["kind"]],8),statement_para(money(m["value"]) if SIGN[m["kind"]]>0 else "—",8,right=True),statement_para(money(m["value"]) if SIGN[m["kind"]]<0 else "—",8,right=True)])
    story += [Spacer(1,10),table(rows,[66,160,78,94,94]),Spacer(1,10),KeepTogether([statement_para("Дебет: "+money(d["debit"])+" ₽",10,right=True),statement_para("Кредит: "+money(d["credit"])+" ₽",10,right=True),statement_para("Сальдо на конец: "+money(d["end"])+" ₽",14,bold=True,right=True)])]
    story += [Spacer(1,10),statement_para("Положительное сальдо: задолженность контрагента. Отрицательное: задолженность организации.",8,muted=True),Spacer(1,15),statement_para("От организации: ______________________"),Spacer(1,10),statement_para("От контрагента: ______________________"),statement_para("Проект акта. Действительность подтверждается сторонами.",8,muted=True)]
    return document(story,title,"ДЕМО · НЕ ДЛЯ ОПЛАТЫ" if d["demo"] else "")
def require_revision(request,org):
    try:v=integer(int(request.GET.get("revision","")),0,2**63-2)
    except (ValueError,TypeError):raise Reject("invalid_revision")
    if v!=org.revision:raise Reject("revision_conflict",409)
def attachment(data,name):
    r=HttpResponse(data,content_type="application/pdf")
    r["Content-Disposition"]=f'attachment; filename="{name}"'
    r["Cache-Control"]="private, no-store";r["Content-Length"]=str(len(data))
    return r
def protected(request,org_id,snapshot,render,filename, *, roles=None):
    from .permissions import access
    if not request.user.is_authenticated:return reply({"error":"authentication_required"},401)
    try:
        with transaction.atomic():
            org=member(request,org_id)
            if not org:raise Reject("not_found",404)
            if roles is not None and not access(request.user,org,roles):raise Reject("forbidden",403)
            require_revision(request,org)
            d=snapshot(org)
        data=render(d)
        # Revalidate identity, grant and revision after rendering outside the transaction.
        from .counterparty_lookup import fresh_session
        from .lookup_common import LookupError
        with transaction.atomic():
            try:fresh_session(request)
            except LookupError as e:return reply({"error":e.code},e.status)
            org=member(request,org_id)
            if not org:raise Reject("not_found",404)
            if roles is not None and not access(request.user,org,roles):raise Reject("forbidden",403)
            require_revision(request,org)
            return attachment(data,filename(d))
    except Reject as e:return reply({"error":e.error},e.status)
    except OperationalError as e:
        if "locked" not in str(e).lower():raise
        return reply({"error":"retry"},503)
@require_GET
def invoice(request,org_id,invoice_id):
    def snap(org):
        i=Invoice.objects.filter(organization=org,id=invoice_id).select_related("snapshot").first()
        if not i:raise Reject("not_found",404)
        if not hasattr(i,"snapshot"):raise Reject("legacy_snapshot_missing",409)
        from .stamp_assets import pdf_assets
        a=i.print_assets if hasattr(i,"print_assets") else None
        images=pdf_assets({k:getattr(a,k) for k in ("stamp","signature") if a and getattr(a,k)})
        template=i.print_meta.template if hasattr(i,"print_meta") else "invoice-v3"
        frozen=None
        if template=="invoice-v4-custom":
            from .print_layout_render import frozen_layout,INVOICE_RENDERER
            if a is None or not hasattr(a,"layout_snapshot") or a.layout_snapshot.renderer!=INVOICE_RENDERER:raise Reject("print_layout_state_invalid",409)
            f=a.layout_snapshot
            frozen={"payload":frozen_layout(f.layout,org,"invoice"),"extra_page":f.extra_page}
        elif a is not None and hasattr(a,"layout_snapshot"):raise Reject("print_layout_state_invalid",409)
        return {"layout":frozen,"print_assets":images,"number":i.number,"template":template,"date":i.date,"due":i.due,"status":i.status,"demo":i.snapshot.demo,"seller":i.snapshot.seller,"buyer":i.snapshot.buyer,"contract":i.contract,"vat":i.vat,"total":i.total,"vat_total":i.vat_total,"paid":amount_paid(i,"pay"),"lines":list(i.lines.order_by("position").values("name","unit","qty","price","total")),"note":i.memo.note if hasattr(i,"memo") else ""}
    return protected(request,org_id,snap,invoice_document,lambda d:f"invoice-{d['date'].year}-{d['number']}.pdf")
@require_GET
def statement_pdf(request,org_id,party_id):
    def snap(org):
        f,t,c=statement_period(request)
        p=Party.objects.filter(organization=org,id=party_id).first()
        if not p:raise Reject("not_found",404)
        pr=OrganizationProfile.objects.filter(organization=org).first()
        if not pr:raise Reject("seller_profile_required",409)
        return statement_snapshot(org,p,f,t,c,export=True)|{"seller":org.name,"buyer":p.name,"from":f,"to":t,"contract":c,"demo":pr.demo}
    from .print_forms_2026 import statement_document_v2
    return protected(request,org_id,snap,statement_document_v2,lambda d:f"statement-{d['from'].isoformat()}-{d['to'].isoformat()}.pdf")

@require_GET
def saved_statement_pdf(request,org_id,statement_id):
    def snap(org):
        doc=StatementDocument.objects.filter(organization=org,id=statement_id).first()
        if not doc:raise Reject("not_found",404)
        if doc.template not in ("statement-v1","statement-v2"):raise Reject("unsupported_template",409)
        return doc.data|{"number":doc.number,"document_date":doc.date.isoformat(),"_print_template":doc.template}
    def render(d):
        if d["_print_template"]=="statement-v2":
            from .print_forms_2026 import statement_document_v2
            return statement_document_v2(d)
        return statement_document(d)
    return protected(request,org_id,snap,render,lambda d:f"statement-{d['document_date'][:4]}-{d['number']}.pdf")
