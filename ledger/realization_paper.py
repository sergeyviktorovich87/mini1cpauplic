"""Immutable paper-print template; unsigned, not a tax invoice or EDI."""
from io import BytesIO
import hashlib,json
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.lib.pagesizes import A4,landscape
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate,Spacer,KeepTogether,Table,TableStyle,Image,PageBreak
from .realization_print import p,table,identity,vat_note
from .pdf import fmt_date,qty,money,amount_words,REG,BOLD
from .finance import Reject,MAX,day,integer,string,total_for,uuid
from .records import seller,buyer
from .realization import KEYS,META_KEYS,TRANSFER_KEYS,realization_vat,transfer_data
from django.utils import timezone

TEMPLATE="realization-paper-v1"
COPY_TEMPLATE="realization-copy-v1"
UPD_TEMPLATE="realization-paper-v2"
UPD_COPY_TEMPLATE="realization-copy-v2"
ACT_2026="realization-paper-v3"
UPD_2026="realization-paper-v4"
NEW_TEMPLATES={ACT_2026:"act",UPD_2026:"upd2"}
COPY_TEMPLATES={TEMPLATE:COPY_TEMPLATE,UPD_TEMPLATE:UPD_COPY_TEMPLATE,ACT_2026:"realization-copy-v5",UPD_2026:"realization-copy-v6"}
DISCLAIMER="Печать на бумаге для собственноручной подписи. Электронных подписей нет. Экземпляр не подтверждает принятие до подписания."

def new_paper_template(kind):
    return UPD_2026 if kind=="upd2" else ACT_2026

def section(rows,widths):
    t=Table(rows,colWidths=widths,hAlign="LEFT",splitByRow=1)
    t.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),5),("RIGHTPADDING",(0,0),(-1,-1),5),("TOPPADDING",(0,0),(-1,-1),3),("BOTTOMPADDING",(0,0),(-1,-1),3),("BOX",(0,0),(-1,-1),.6,colors.black),("INNERGRID",(0,0),(-1,-1),.35,colors.black)]))
    return t

def exact_text(value,limit,empty=False):
    # No invisible normalization of a frozen snapshot. Unknown optional fields are
    # represented by exactly the empty string, never whitespace or arbitrary types.
    normalized=string(value,limit,empty)
    if value!=normalized:raise Reject("paper_snapshot_text_not_canonical")
    return normalized

def require_snapshot(d, *, activated=False):
    # Strictly demo-only and not routed; old prepared templates always rejected.
    if type(d)!=dict or d.get("template") not in COPY_TEMPLATES or d.get("kind") not in ("act","upd2") or (d["template"]==UPD_TEMPLATE and d["kind"]!="upd2") or (d["template"] in NEW_TEMPLATES and NEW_TEMPLATES[d["template"]]!=d["kind"]) or type(d.get("demo"))!=bool:raise Reject("unsupported_paper_template",409)
    if not d["demo"] and not activated:raise Reject("paper_print_not_activated",409)
    required=KEYS|{"invoice_reference","seller","buyer","demo","template","total","vat_total"}
    if not required<=set(d)<=required|META_KEYS|{"transfer"}:raise Reject("invalid_paper_snapshot")
    uuid(d["party"])
    if d["invoice"] is not None:uuid(d["invoice"])
    ref=d["invoice_reference"]
    if (ref is None)!=(d["invoice"] is None):raise Reject("paper_invoice_reference_invalid")
    if ref is not None:
        if type(ref)!=dict or set(ref)!={"number","date"}:raise Reject("paper_invoice_reference_invalid")
        integer(ref["number"],1,99999999);day(ref["date"])
    planned,event=day(d["date"]),day(d["event_date"])
    if not event<=planned<=timezone.localdate():raise Reject("invalid_date")
    integer(d["number"],1,99999999)
    vat=realization_vat(d["vat"],event)
    exact_text(d.get("contract"),180,d["kind"]=="act")
    for key,limit in (("seller_name",90),("seller_position",90)):
        exact_text(d.get(key),limit)
    for key,limit in (("seller_authority",190),("buyer_name",90),("buyer_position",90),("buyer_authority",190),("location",190)):
        exact_text(d.get(key,""),limit,True)
    # Full seller/buyer canonical snapshots; prevent empty organizations or real
    # banking details hiding inside a demo seller. Only synthetic identifiers used.
    for record,clean in ((d["seller"],seller(d["seller"],d["demo"])),(d["buyer"],buyer(d["buyer"],d["demo"]))):
        if record!=clean or not clean["name"] or (not clean["address"] and not (d["demo"] and activated)):raise Reject("paper_party_details_required")
        if d["demo"] and any(clean.get(k) and set(clean[k])!={"0"} for k in ("inn","kpp")):raise Reject("paper_demo_identifiers_required")
    if not d["demo"] and not d["buyer"]["inn"]:raise Reject("paper_party_details_required")
    start,end=d.get("period_from"),d.get("period_to")
    if (start is None)!=(end is None):raise Reject("invalid_period")
    if start is not None and not day(start)<=day(end)<=event:raise Reject("invalid_period")
    lines=d["lines"]
    if type(lines)!=list or not 1<=len(lines)<=100:raise Reject("invalid_lines")
    for line in lines:
        if type(line)!=dict or not {"name","unit","qty","price","total","kind"}<=set(line)<={"name","unit","qty","price","total","kind","code","unit_code"}:raise Reject("invalid_line")
        kind=line["kind"]
        if kind not in ("goods","service") or d["kind"]=="act" and kind!="service":raise Reject("invalid_line_kind")
        exact_text(line["name"],240);exact_text(line["unit"],40);exact_text(line.get("code",""),30,True);code=exact_text(line.get("unit_code",""),4,True)
        if code and (not code.isascii() or not code.isdigit() or len(code) not in (3,4)):raise Reject("invalid_unit_code")
        clean=total_for({k:line[k] for k in ("name","unit","qty","price")})
        if integer(line["total"],0,MAX)!=clean["total"]:raise Reject("paper_line_total_invalid")
    total=integer(d["total"],1,MAX)
    if sum(l["total"] for l in lines)!=total:raise Reject("paper_total_invalid")
    # Guard the frozen gross-rate aggregate exactly, not invent any tax status or
    # per-row VAT allocation. This matches realization.validate; no ledger call.
    rate=0 if vat=="none" else int(vat)
    if integer(d["vat_total"],0,total)!=(2*total*rate+(100+rate))//(2*(100+rate)):raise Reject("paper_vat_total_invalid")
    if d["kind"]=="upd2":
        if not any(l["kind"]=="goods" for l in lines):raise Reject("goods_required")
        tr=d.get("transfer")
        clean=transfer_data(tr,event)
        if tr!=clean:raise Reject("paper_transfer_not_canonical")
        for key in ("consignor","consignor_address","consignee","consignee_address","seller_responsible_name","seller_responsible_position"):
            exact_text(tr[key],190)
        # Recipient-side facts may be presently unknown. Blank fields are manual
        # fill-in space; never substitute the seller, director, or delivery date.
        for key in ("buyer_responsible_name","buyer_responsible_position"):exact_text(tr[key],190,True)
    elif "transfer" in d:raise Reject("invalid_transfer_details")

def signer_text(position,name):
    return [p("Должность: "+(position or "___________________"),9),p("ФИО: "+(name or "___________________"),9)]

def sign_block(label,position,name,authority,extra=None):
    a=[p(label,10,True),*signer_text(position,name),p("Полномочия: "+(authority or "___________________"),8),Spacer(1,7),p("Подпись: ________________________",9),p("Дата подписи: ___________________",9)]
    return a+(extra or [])

class NumberedCanvas(pdfcanvas.Canvas):
    """Fixed pagination, each page is identified; no signature/authentication claim."""
    def __init__(self,*args,**kwargs):
        kwargs["invariant"]=1
        super().__init__(*args,**kwargs);self._paper_pages=[]
    def showPage(self):
        self._paper_pages.append(dict(self.__dict__));self._startPage()
    def save(self):
        n=len(self._paper_pages)
        for state in self._paper_pages:
            self.__dict__.update(state);self.saveState();self.setFont(REG,7);self.drawRightString(self._pagesize[0]-12*mm,7*mm,f"Страница {self._pageNumber} из {n}");self.restoreState();super().showPage()
        super().save()

def illustrated_seller_assets(images):
    # These are deliberately separated from all handwritten signature slots.
    result=[Spacer(1,5),p("Графические изображения продавца (не подпись)",8,True)]
    for kind,label,maxw,maxh in (("stamp","Изображение печати",65,65),("signature","Изображение подписи",100,35)):
        if kind in images:
            im=Image(BytesIO(images[kind]))
            scale=min(maxw/im.imageWidth,maxh/im.imageHeight)
            im.drawWidth=im.imageWidth*scale;im.drawHeight=im.imageHeight*scale;im.hAlign="LEFT"
            result.extend([p(label,8),im])
    return result

def print_paper_specimen(d, *, activated=False, illustrations=None, custom=None, plan=None):
    require_snapshot(d,activated=activated)
    if illustrations is not None and (d["demo"] or not illustrations or set(illustrations)-{"stamp","signature"}):raise Reject("invalid_print_assets")
    wide=d["kind"]=="upd2";footer_notice=d["template"] in (UPD_TEMPLATE,UPD_2026);pagesize=landscape(A4) if wide else A4; width=760 if wide else 510
    title=("УНИВЕРСАЛЬНЫЙ ПЕРЕДАТОЧНЫЙ ДОКУМЕНТ" if wide else "АКТ ВЫПОЛНЕННЫХ РАБОТ (ОКАЗАННЫХ УСЛУГ)")+" № "+str(d["number"])
    story=[p(title,13 if wide else 12,True)]
    if wide:story += [p("Статус: 2 | Передаточный документ. Не счёт-фактура.",10,True)]
    story += [p("Дата составления (по факту подписания): ____________________",9,True),p("Дата события / передачи: "+fmt_date(d["event_date"]),9),Spacer(1,7)]
    left="Продавец" if wide else "Исполнитель";right="Покупатель" if wide else "Заказчик"
    story.append(section([[[p(left,9,True),p(identity(d["seller"]),9)],[p(right,9,True),p(identity(d["buyer"]),9)]]],[width/2,width/2]))
    if wide:
        tr=d["transfer"]
        story.append(section([[[p("Грузоотправитель (3)",8,True),p(tr["consignor"]+"; "+tr["consignor_address"])],[p("Грузополучатель (4)",8,True),p(tr["consignee"]+"; "+tr["consignee_address"])]]],[width/2,width/2]))
    story += [Spacer(1,6),p("Основание"+(" [8]" if wide else "")+": "+(d["contract"] or "—"),9)]
    if d.get("period_from") and d.get("period_to"):story.append(p("Период: "+fmt_date(d["period_from"])+" — "+fmt_date(d["period_to"]),9))
    if d.get("location"):story.append(p("Объект / адрес: "+d["location"],9))
    if d.get("invoice_reference"):story.append(p("Счёт № "+str(d["invoice_reference"]["number"])+" от "+fmt_date(d["invoice_reference"]["date"]),8))
    story += [p("Валюта: российский рубль, 643",8),Spacer(1,6)]
    gross=" с НДС" if d["vat"]!="none" else ""
    heads=["№","Код позиции","Наименование товара, работы или услуги","Код ед.","Ед.","Кол-во","Цена"+gross+", руб.","Стоимость"+gross+", руб."] if wide else ["№","Наименование работ / услуг","Ед.","Кол-во","Цена"+gross+", руб.","Стоимость"+gross+", руб."]
    widths=[25,58,214,44,55,61,126,177] if wide else [25,172,54,60,92,107]
    rows=[[p(x,8,True) for x in heads]]
    for i,l in enumerate(d["lines"],1):
        cells=[p(i),p(l.get("code") or "—"),p(l["name"]),p(l.get("unit_code") or "—"),p(l["unit"])] if wide else [p(i),p(l["name"]),p(l["unit"])]
        rows.append(cells+[p(qty(l["qty"]),8,right=True),p(money(l["price"]),8,right=True),p(money(l["total"]),8,right=True)])
    story += [table(rows,widths,True),Spacer(1,6),p("Всего: "+money(d["total"])+" руб.",11,True,True),p(vat_note(d),9,right=True),p("Сумма прописью: "+amount_words(d["total"]),9),Spacer(1,7)]
    if wide:
        story += [p("Сведения о перевозке и грузе [9]: "+(tr["transport"] or "—"),8),p("Дополнительные сведения о передаче [12]: "+(tr["other_transfer"] or "—"),8)]
        l=sign_block("Передал [10]",d["seller_position"],d["seller_name"],d["seller_authority"],[p("Дата передачи [11]: "+fmt_date(d["event_date"]),8),p("Ответственный за оформление [13]:",8,True),*signer_text(tr["seller_responsible_position"],tr["seller_responsible_name"]),p("Подпись: ________________________",8),p("Составитель [14]: "+d["seller"]["name"],8)])
        r=sign_block("Получил / принял [15]",d["buyer_position"],d["buyer_name"],d["buyer_authority"],[p("Дата получения [16]: "+(fmt_date(tr["received_date"]) if tr["received_date"] else "___________________"),8),p("Сведения о приёмке [17]: "+(tr["other_receipt"] or "___________________"),8),p("Ответственный за оформление [18]:",8,True),*signer_text(tr["buyer_responsible_position"],tr["buyer_responsible_name"]),p("Подпись: ________________________",8),p("Составитель [19]: "+d["buyer"]["name"],8)])
    else:
        story += [p("Сведения о приёмке / замечания: ______________________________________________",9),p("_________________________________________________________________________",9)]
        l=sign_block("Исполнитель — сдал работы",d["seller_position"],d["seller_name"],d["seller_authority"])
        r=sign_block("Заказчик — принял работы",d["buyer_position"],d["buyer_name"],d["buyer_authority"])
    if illustrations is not None and custom is None:l+=illustrated_seller_assets(illustrations)
    story += [Spacer(1,6),KeepTogether([section([[l,r]],[width/2,width/2])])]
    if not footer_notice:story += [Spacer(1,5),p(DISCLAIMER,8)]
    if d["template"] in NEW_TEMPLATES:
        from .print_forms_2026 import paper_story
        story=paper_story(d,width,illustrations,custom)
        if not footer_notice:story += [Spacer(1,5),p(DISCLAIMER,8)]
    # Custom copy only: measure ordinary occupied floor first using the exact
    # story/renderer, then render the validated graphics on the final sheet.
    # No production route invokes this experimental branch yet.
    form="upd2-copy" if wide else "act-copy"
    floors={}
    maker=NumberedCanvas
    cls=SimpleDocTemplate
    if custom is not None:
        from .print_layout import canonical,needs_extra_page,draw_graphics,graphic_top
        if not illustrations:raise Reject("invalid_print_assets")
        data=canonical(form,custom["payload"])
        class MeasuredDocument(SimpleDocTemplate):
            def afterFlowable(self,flowable):
                if not isinstance(flowable,PageBreak):
                    floors[self.page]=min(floors.get(self.page,pagesize[1]),self.frame._y)
        cls=MeasuredDocument
        if plan is None:
            extra=custom["extra_page"]
            if type(extra)!=bool:raise Reject("print_layout_preflight_required",409)
            if extra:story += [PageBreak(),p("Отдельный графический лист · изображения продавца, не подпись",9,True)]
            class LayoutCanvas(NumberedCanvas):
                def save(self):
                    n=len(self._paper_pages)
                    if n not in floors:raise Reject("print_layout_body_geometry",409)
                    if needs_extra_page(form,data,illustrations,pagesize[1]-floors[n]):
                        raise Reject("print_layout_preflight_required",409)
                    for i,state in enumerate(self._paper_pages,1):
                        self.__dict__.update(state);self.saveState()
                        self.setFont(REG,8)
                        if i==n:
                            self.drawString(12*mm,pagesize[1]-graphic_top(form,data,illustrations)+2,"Графические изображения продавца (не подпись)")
                            draw_graphics(self,form,data,illustrations)
                        self.setFont(REG,7);self.drawRightString(self._pagesize[0]-12*mm,7*mm,f"Страница {self._pageNumber} из {n}")
                        self.restoreState();pdfcanvas.Canvas.showPage(self)
                    pdfcanvas.Canvas.save(self)
            maker=LayoutCanvas
    buf=BytesIO();doc=cls(buf,pagesize=pagesize,leftMargin=12*mm,rightMargin=12*mm,topMargin=15*mm,bottomMargin=15*mm,title=title,author="Мини-1С")
    fingerprint=hashlib.sha256(json.dumps(d,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()[:12].upper()
    if illustrations is not None:
        fingerprint=hashlib.sha256((fingerprint+COPY_TEMPLATES[d["template"]]+"".join(k+hashlib.sha256(v).hexdigest() for k,v in sorted(illustrations.items()))).encode()).hexdigest()[:12].upper()
    if custom is not None:
        from .print_layout import layout_digest
        fingerprint=hashlib.sha256((fingerprint+layout_digest(form,custom["payload"])+str(custom.get("extra_page"))).encode()).hexdigest()[:12].upper()
    short_title=("УПД-2" if wide else "Акт работ")+" № "+str(d["number"])
    def footer(canvas,doc):
        canvas.saveState();canvas.setFont(BOLD,8);canvas.drawCentredString(pagesize[0]/2,pagesize[1]-8*mm,"КОПИЯ С ИЗОБРАЖЕНИЯМИ • НЕ ПОДПИСАНА" if illustrations is not None else "ДЕМО • НЕ ДЛЯ УЧЁТА" if d["demo"] else "НЕ ПОДПИСАН • ДЛЯ СОБСТВЕННОРУЧНОЙ ПОДПИСИ")
        if footer_notice:
            # Body ends at 15 mm (plus frame padding); notice baseline at 11 mm,
            # existing ID/page number at 7 mm. No table or signature is shrunk.
            canvas.setFont(REG,8);canvas.drawString(12*mm,11*mm,DISCLAIMER)
        canvas.setFont(REG,7);canvas.drawString(12*mm,7*mm,short_title+" · ID формы: "+fingerprint+" · плановая дата: "+fmt_date(d["date"]));canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer,canvasmaker=maker)
    if custom is not None and plan is not None:
        if not floors or max(floors)!=doc.page:raise Reject("print_layout_body_geometry",409)
        plan.update(extra_required=needs_extra_page(form,data,illustrations,pagesize[1]-floors[doc.page]),pages=doc.page)
    return buf.getvalue()
