"""Approved paper-layout proposal for future document versions only.
No ledger operations, no electronic signature, no inferred recipient data.
Tax-exclusive columns remain empty if only aggregate gross VAT is frozen.
"""
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, KeepTogether, Spacer
from .pdf import statement_para, fmt_date, money, qty, plural, REG, BOLD
from .finance import SIGN, MAX_AGGREGATE, Reject

def amount_words_v2(n):
    """Exact nonnegative minor units, including trillions; legacy helper unchanged."""
    if type(n) is not int or not 0<=n<=MAX_AGGREGATE:
        raise Reject("invalid_print_amount",409)
    units=["","один","два","три","четыре","пять","шесть","семь","восемь","девять","десять","одиннадцать","двенадцать","тринадцать","четырнадцать","пятнадцать","шестнадцать","семнадцать","восемнадцать","девятнадцать"]
    tens=["","","двадцать","тридцать","сорок","пятьдесят","шестьдесят","семьдесят","восемьдесят","девяносто"]
    hundreds=["","сто","двести","триста","четыреста","пятьсот","шестьсот","семьсот","восемьсот","девятьсот"]
    groups=[(),("тысяча","тысячи","тысяч"),("миллион","миллиона","миллионов"),("миллиард","миллиарда","миллиардов"),("триллион","триллиона","триллионов")]
    rub,kop=divmod(n,100);out=[]
    for i in range(len(groups)-1,-1,-1):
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

def p(v,size=8,bold=False,right=False):
    a=statement_para(v,size,bold,right=right)
    a.style.textColor=colors.black
    a.style.leading=size*1.18
    return a

def table(rows,widths,repeat=0,grid=True,shade=True,spans=()):
    t=Table(rows,colWidths=widths,repeatRows=repeat,hAlign="LEFT",splitByRow=1)
    rules=[("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),3),("RIGHTPADDING",(0,0),(-1,-1),3),("TOPPADDING",(0,0),(-1,-1),3),("BOTTOMPADDING",(0,0),(-1,-1),3)]
    if grid:rules.append(("GRID",(0,0),(-1,-1),.4,colors.black))
    if repeat and shade:rules.append(("BACKGROUND",(0,0),(-1,repeat-1),colors.HexColor("#eeeeee")))
    for a,b in spans:rules.append(("SPAN",a,b))
    t.setStyle(TableStyle(rules));return t

def party(label,rec):
    return [p(label+": "+rec["name"],9,True),p("Адрес: "+(rec.get("address") or "—"),8),p("ИНН/КПП: "+(rec.get("inn") or "—")+" / "+(rec.get("kpp") or "—"),8)]

def signature(title,pos,name,authority):
    return [p(title,9,True),p("Должность: "+(pos or "___________________")),p("ФИО: "+(name or "___________________")),p("Полномочия: "+(authority or "___________________")),Spacer(1,5),p("Подпись: ________________________")]

def paper_story(d, width, illustrations=None, custom=None):
    """Reuse the established immutable paper renderer's page/graphics machinery."""
    from .realization_paper import illustrated_seller_assets, DISCLAIMER
    wide=d["kind"]=="upd2"
    title=("УПД" if wide else "Акт")+" № "+str(d["number"])
    story=[p(title,14,True),p("Дата составления (по факту подписания): ____________________",9),p("Дата события / передачи: "+fmt_date(d["event_date"]),9),Spacer(1,5)]
    if wide:
        tr=d["transfer"]
        # Status 2 is a primary document, not a VAT invoice.
        story += [p("Универсальный передаточный документ. Статус: 2 — не счёт-фактура.",10,True),
                  table([[party("Продавец (2–2б)",d["seller"]),party("Покупатель (6–6б)",d["buyer"])],
                         [[p("Грузоотправитель (3): "+tr["consignor"]+"; "+tr["consignor_address"]),p("Грузополучатель (4): "+tr["consignee"]+"; "+tr["consignee_address"])],
                          [p("Валюта (7): российский рубль, 643"),p("Идентификатор госконтракта (8): —")]],
                         [[p("Исправление (1а): —"),p("Платежно-расчетный документ (5): —")],
                          [p("Документ об отгрузке (5а): "+title),p("Авансовый счёт-фактура (5б): —")]]],[width/2,width/2],grid=False)]
    else:
        seller=party("Исполнитель",d["seller"])
        # Only frozen seller carries payment requisites. Buyer snapshot has no
        # bank details, and the renderer must not consult today's master record.
        bank=d["seller"]
        for label,key in (("Банк","bank"),("БИК","bic"),("Р/с","acc"),("К/с","corr")):
            if bank.get(key):seller.append(p(label+": "+bank[key]))
        story += [table([[seller],[party("Заказчик",d["buyer"])]],[width],grid=False),p("Основание: "+(d["contract"] or "—"),9)]
    if d.get("period_from") and d.get("period_to"):story.append(p("Период: "+fmt_date(d["period_from"])+" — "+fmt_date(d["period_to"]),8))
    if d.get("location"):story.append(p("Объект / адрес: "+d["location"],8))
    if d.get("invoice_reference"):story.append(p("Счёт № "+str(d["invoice_reference"]["number"])+" от "+fmt_date(d["invoice_reference"]["date"]),8))
    story.append(Spacer(1,5))
    gross=d["vat"]!="none"
    if wide:
        heads=["Код товара / работ, услуг","№","Наименование товара, работы, услуги","Код вида товара","Код ед.","Ед.","Кол-во","Цена за ед."+(" с НДС" if gross else ""),"Стоимость без налога","Акциз","Ставка налога","Сумма налога","Стоимость с налогом","Код\nстр.","Страна","Рег. № ДТ / партии"]
        widths0=[46,24,142,36,29,30,44,55,59,35,39,45,63,34,41,46]
        widths=[width*x/sum(widths0) for x in widths0]
        rows=[[p(x,7,True) for x in heads],[p(x,7,True) for x in ("А","1","1а","1б","2","2а","3","4","5","6","7","8","9","10","10а","11")]]
        for i,l in enumerate(d["lines"],1):
            cells=[l.get("code") or "—",i,l["name"],"—",l.get("unit_code") or "—",l["unit"],qty(l["qty"]),money(l["price"]),("—" if gross else money(l["total"])),"—",d["vat"]+"%" if gross else "Без НДС","—",money(l["total"]),"—","—","—"]
            rows.append([p(x,7.5,right=j in (6,7,8,11,12)) for j,x in enumerate(cells)])
        rows.append([p(x,7.5,True,right=j in (8,11,12)) for j,x in enumerate(("", "", "Всего к оплате", "", "", "", "", "", money(d["total"]-d["vat_total"]), "", "Х",money(d["vat_total"]) if gross else "—",money(d["total"]),"","",""))])
        story.append(table(rows,widths,2))
        if gross:story.append(p("Цена и стоимость в строках включают НДС. Разбивка на сумму без налога и НДС по отдельным строкам не сохранена.",8))
    else:
        heads=["№","Наименование работ, услуг","Кол-во","Ед.","Цена"+(" с НДС" if gross else "")+", руб.","Сумма, руб."]
        widths=[23,218,49,40,87,93]
        rows=[[p(x,8,True) for x in heads]]
        for i,l in enumerate(d["lines"],1):
            rows.append([p(x,8,right=j in (2,4,5)) for j,x in enumerate((i,l["name"],qty(l["qty"]),l["unit"],money(l["price"]),money(l["total"])))])
        story.append(table(rows,widths,1))
    story += [Spacer(1,4)]
    if not wide:story.append(p("Всего: "+money(d["total"])+" руб.",11,True,True))
    story += [p("В том числе НДС "+d["vat"]+"%: "+money(d["vat_total"])+" руб." if gross else "Без НДС",9,right=True),p("Сумма прописью: "+amount_words_v2(d["total"]),9),Spacer(1,5)]
    l=signature("Товар передал / услуги сдал [10]" if wide else "ИСПОЛНИТЕЛЬ",d["seller_position"],d["seller_name"],d.get("seller_authority",""))
    r=signature("Товар получил / услуги принял [15]" if wide else "ЗАКАЗЧИК",d["buyer_position"],d["buyer_name"],d.get("buyer_authority",""))
    if wide:
        story += [p("Руководитель организации: ______________________   Главный бухгалтер: ______________________",8),
                  p("ИП / уполномоченное лицо: ______________________   Реквизиты регистрации ИП: ______________________",8),Spacer(1,4),
                  p("Основание передачи / приёмки [8]: "+d["contract"]),p("Сведения о перевозке и грузе [9]: "+(tr["transport"] or "—"))]
        l += [p("Дата передачи [11]: "+fmt_date(d["event_date"])),p("Иные сведения о передаче [12]: "+(tr["other_transfer"] or "—"))]+signature("Ответственный за оформление [13]",tr["seller_responsible_position"],tr["seller_responsible_name"],"")+[p("Составитель [14]: "+d["seller"]["name"])]
        r += [p("Дата получения / приёмки [16]: "+(fmt_date(tr["received_date"]) if tr["received_date"] else "___________________")),p("Иные сведения о приёмке [17]: "+(tr["other_receipt"] or "___________________"))]+signature("Ответственный за оформление [18]",tr["buyer_responsible_position"],tr["buyer_responsible_name"],"")+[p("Составитель [19]: "+d["buyer"]["name"])]
    else:
        story += [p("Работы и услуги предъявлены к приёмке. Объём, качество и сроки выполнения подтверждаются подписями сторон.",9),p("Сведения о приёмке / замечания: ______________________________________________",9)]
    l += [Spacer(1,10),p("М.П.",8)];r += [Spacer(1,10),p("М.П.",8)]
    if illustrations is not None and custom is None:l+=illustrated_seller_assets(illustrations)
    # Row height is bounded by validated field lengths; avoid attaching the
    # entire document and its long table to one unbreakable flowable.
    story += [Spacer(1,4),KeepTogether([table([[l,r]],[width/2,width/2],grid=False)])]
    return story

def statement_story(d,width):
    """Ordinary statement only; recipient half remains blank for independent reconciliation."""
    from .pdf import KIND
    title="Акт сверки взаиморасчётов"+(f" № {d['number']}" if d.get("number") is not None else "")
    story=[p(title,14,True),p(("От "+fmt_date(d["document_date"])+" · " if d.get("document_date") else "")+"За период "+fmt_date(d["from"])+" — "+fmt_date(d["to"]),10),p("Между "+d["seller"]+" и "+d["buyer"],10),p("Договор: "+(d["contract"] or "По всем договорам"),9),Spacer(1,8)]
    widths=[width/2*x for x in (.14,.50,.18,.18)]*2
    rows=[[p("По данным "+d["seller"],9,True),"","","",p("По данным "+d["buyer"],9,True),"","",""]]
    rows.append([p(x,8,True) for x in ("Дата","Документ","Дебет","Кредит")*2])
    def balance(label,value):return [p(""),p(label,8,True),p(money(value) if value>0 else "",8,right=True),p(money(-value) if value<0 else "",8,right=True),p(""),p(label,8,True),p(""),p("")]
    rows.append(balance("Сальдо начальное",d["start"]))
    for m in d["rows"]:
        desc=KIND[m["kind"]]+" · "+m["reference"]+("\nДоговор: "+m["contract"] if m["contract"] else "")
        rows.append([p(fmt_date(m["date"]),8),p(desc,8),p(money(m["value"]) if SIGN[m["kind"]]>0 else "",8,right=True),p(money(m["value"]) if SIGN[m["kind"]]<0 else "",8,right=True)]+[p("") for _ in range(4)])
    rows.append([p(""),p("Обороты за период",8,True),p(money(d["debit"]),8,True,True),p(money(d["credit"]),8,True,True),p(""),p("Обороты за период",8,True),p(""),p("")])
    rows.append(balance("Сальдо конечное",d["end"]))
    story += [table(rows,widths,2,spans=(((0,0),(3,0)),((4,0),(7,0)))),Spacer(1,10)]
    end=d["end"]
    debt=("Задолженность "+d["buyer"]+" в пользу "+d["seller"] if end>0 else "Задолженность "+d["seller"]+" в пользу "+d["buyer"] if end<0 else "Задолженность отсутствует")
    left=[p("По данным "+d["seller"]+" на "+fmt_date(d["to"]),9,True),p(debt+(":" if end else "."),9)]+([p(money(abs(end))+" руб.",10,True),p(amount_words_v2(abs(end)),9)] if end else [])
    right=[p("По данным "+d["buyer"]+": ______________________",9),p("______________________________________________")]
    story += [KeepTogether([table([[left,right],[[Spacer(1,12),p("От организации: ______________________"),p("Должность / подпись / ФИО"),Spacer(1,15),p("М.П.")],[Spacer(1,12),p("От контрагента: ______________________"),p("Должность / подпись / ФИО"),Spacer(1,15),p("М.П.")]]],[width/2,width/2],grid=False)]),p("Проект акта. Действительность подтверждается сторонами.",8)]
    return story

def statement_document_v2(d):
    from .realization_paper import NumberedCanvas
    buf=BytesIO();pagesize=landscape(A4);width=760
    doc=SimpleDocTemplate(buf,pagesize=pagesize,leftMargin=12*mm,rightMargin=12*mm,topMargin=15*mm,bottomMargin=15*mm,title="Акт сверки взаиморасчётов",author="Мини-1С")
    def footer(canvas,document):
        canvas.saveState();canvas.setFont(BOLD,8);canvas.drawCentredString(pagesize[0]/2,pagesize[1]-8*mm,"ДЕМО · НЕ ДЛЯ УЧЁТА" if d["demo"] else "ПРОЕКТ · НЕ ПОДПИСАН")
        canvas.setFont(REG,7);canvas.drawString(12*mm,7*mm,"Акт сверки"+(f" № {d['number']}" if d.get("number") is not None else ""));canvas.restoreState()
    doc.build(statement_story(d,width),onFirstPage=footer,onLaterPages=footer,canvasmaker=NumberedCanvas)
    return buf.getvalue()
