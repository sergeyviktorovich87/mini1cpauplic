"""Reviewed-for-geometry custom paper-primary project, not tax invoice or EDI."""
from io import BytesIO
from reportlab.lib.pagesizes import A4,landscape
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate,Spacer,KeepTogether,Paragraph,Table,TableStyle
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_RIGHT,TA_LEFT
from .pdf import statement_para,fmt_date,qty,money,amount_words,REG,BOLD

def p(v,size=8,bold=False,right=False):
    a=statement_para(v,size,bold,right=right)
    a.style.textColor=colors.black
    return a

def table(rows,widths,header=False):
    t=Table(rows,colWidths=widths,repeatRows=1 if header else 0,hAlign="LEFT",splitByRow=1)
    t.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.5,colors.black),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),4),("RIGHTPADDING",(0,0),(-1,-1),4),("TOPPADDING",(0,0),(-1,-1),3),("BOTTOMPADDING",(0,0),(-1,-1),3)]))
    return t

def render(story,title,wide,demo):
    pagesize=landscape(A4) if wide else A4
    buf=BytesIO();doc=SimpleDocTemplate(buf,pagesize=pagesize,leftMargin=12*mm,rightMargin=12*mm,topMargin=15*mm,bottomMargin=15*mm,title=title,author="Мини-1С")
    def footer(canvas,doc):
        canvas.saveState()
        canvas.setFont(BOLD,8);canvas.setFillColor(colors.black)
        canvas.drawCentredString(pagesize[0]/2,pagesize[1]-8*mm,("ДЕМО · " if demo else "")+"ПРОЕКТ · НЕ ПОДПИСАН")
        canvas.setFont(REG,7);canvas.drawString(12*mm,7*mm,title);canvas.drawRightString(pagesize[0]-12*mm,7*mm,str(doc.page))
        canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return buf.getvalue()

def identity(d):
    return "; ".join([d["name"]]+[label+": "+d[k] for k,label in (("inn","ИНН"),("kpp","КПП")) if d.get(k)]+([d["address"]] if d.get("address") else []))
def vat_note(d):
    return "Без НДС" if d["vat"]=="none" else "В том числе НДС "+d["vat"]+"%: "+money(d["vat_total"])+" руб."
def signature(label,position,name):
    return p(label+": "+position+" / __________________ / "+name,8)
def print_v2(d):
    wide=d["kind"]=="upd2";title=("Универсальный передаточный документ" if wide else "Акт выполненных работ (оказанных услуг)")+" № "+str(d["number"])
    story=[p(title,14,True)]
    if wide:story += [p("Статус: 2 — первичный передаточный документ. Не счёт-фактура.",10,True)]
    story += [p("Дата составления: "+fmt_date(d["date"])),p("Дата передачи / выполнения: "+fmt_date(d["event_date"])),Spacer(1,5),p(("Продавец" if wide else "Исполнитель")+": "+identity(d["seller"]),9),p(("Покупатель" if wide else "Заказчик")+": "+identity(d["buyer"]),9)]
    if wide:
        tr=d["transfer"]
        story += [p("Грузоотправитель: "+tr["consignor"]+"; "+tr["consignor_address"]),p("Грузополучатель: "+tr["consignee"]+"; "+tr["consignee_address"]),p("Валюта: российский рубль, 643")]
    if d.get("template")=="realization-preview-v3":
        if d.get("period_from") and d.get("period_to"):story.append(p("Период работ / услуг: "+fmt_date(d["period_from"])+" — "+fmt_date(d["period_to"])))
        if d.get("location"):story.append(p("Объект / адрес: "+d["location"]))
        if d.get("seller_authority"):story.append(p("Основание полномочий передающей стороны: "+d["seller_authority"]))
        if d.get("buyer_authority"):story.append(p("Основание полномочий принимающей стороны: "+d["buyer_authority"]))
    if d["invoice_reference"]:story.append(p("Счёт № "+str(d["invoice_reference"]["number"])+" от "+fmt_date(d["invoice_reference"]["date"])))
    if not wide:story.append(p("Основание: "+(d["contract"] or "—")))
    price_head="Цена, руб." if d["vat"]=="none" else "Цена с НДС, руб."
    sum_head="Стоимость, руб." if d["vat"]=="none" else "Стоимость с НДС, руб."
    heads=["№","Код позиции","Наименование товара / работы / услуги","Код ед.","Единица","Кол-во",price_head,sum_head] if wide else ["№","Наименование работы / услуги","Единица","Кол-во",price_head,sum_head]
    widths=[25,58,208,45,57,61,125,155] if wide else [25,172,54,60,92,110]
    rows=[[p(x,8,True) for x in heads]]
    for n,l in enumerate(d["lines"],1):
        nums=[p(qty(l["qty"]),8,right=True),p(money(l["price"]),8,right=True),p(money(l["total"]),8,right=True)]
        if wide:row=[p(n),p(l.get("code") or "—"),p(l["name"]),p(l.get("unit_code") or "—"),p(l["unit"])]+nums
        else:row=[p(n),p(l["name"]),p(l["unit"])]+nums
        rows.append(row)
    story += [Spacer(1,5),table(rows,widths,True),Spacer(1,6),p("Всего: "+money(d["total"])+" руб.",11,True,True),p(vat_note(d),9,right=True),p("Всего прописью: "+amount_words(d["total"]),9)]
    if wide:
        story += [Spacer(1,6),p("Основание передачи / приёмки [8]: "+d["contract"]),p("Сведения о транспортировке и грузе [9]: "+(tr["transport"] or "—"))]
        story += [KeepTogether([signature("Передал [10]",d["seller_position"],d["seller_name"]),p("Дата передачи [11]: "+fmt_date(d["event_date"])),p("Иные сведения о передаче [12]: "+(tr["other_transfer"] or "—")),signature("Ответственный за оформление [13]",tr["seller_responsible_position"],tr["seller_responsible_name"]),p("Составитель со стороны продавца [14]: "+d["seller"]["name"])]),Spacer(1,8)]
        story += [KeepTogether([signature("Получил / принял [15]",d["buyer_position"],d["buyer_name"]),p("Дата получения / приёмки [16]: "+(fmt_date(tr["received_date"]) if tr["received_date"] else "________________ (заполняет получатель)")),p("Иные сведения о приёмке [17]: "+(tr["other_receipt"] or "—")),signature("Ответственный за оформление [18]",tr["buyer_responsible_position"],tr["buyer_responsible_name"]),p("Составитель со стороны покупателя [19]: "+d["buyer"]["name"])])]
    else:
        story += [Spacer(1,8),KeepTogether([signature("Работы сдал",d["seller_position"],d["seller_name"]),signature("Работы принял",d["buyer_position"],d["buyer_name"])])]
    story += [Spacer(1,5),p("Проект для проверки и подписания сторонами. Электронных подписей нет. Не счёт-фактура.",8)]
    return render(story,title,wide,d["demo"])
