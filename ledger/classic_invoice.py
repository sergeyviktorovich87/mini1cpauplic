"""A4 print geometry measured from the owner's example. Recreate layout, never copy its party data."""
from io import BytesIO
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from .finance import Reject
NORMAL="MiniArialLike";BOLD="MiniArialLikeBold"
for name,filename in ((NORMAL,"LiberationSans-Regular.ttf"),(BOLD,"LiberationSans-Bold.ttf")):
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name,str(Path(__file__).resolve().parents[1]/"fonts"/filename)))
GLYPHS={k:pdfmetrics.getFont(k).face.charToGlyph for k in (NORMAL,BOLD)}
W,H=595.32,841.92
def string(s):
    return str(s).replace("\r\n","\n").replace("\r","\n").replace("\t"," ")
def check(s,font):
    if any(ord(x) not in GLYPHS[font] and x!="\n" for x in s):raise Reject("unsupported_pdf_character",409)
def width(s,font,size):return pdfmetrics.stringWidth(s,font,size)
def wrap(s,font,size,max_width):
    s=string(s);check(s,font)
    rows=[]
    for part in s.split("\n"):
        line=""
        for word in part.split():
            if line and width(line+" "+word,font,size)>max_width:
                rows.append(line);line=""
            while width(word,font,size)>max_width:
                k=1
                while k<len(word) and width(word[:k+1],font,size)<=max_width:k+=1
                rows.append(word[:k]);word=word[k:]
            line=(line+" "+word).strip()
        rows.append(line)
    return rows or [""]
class Sheet:
    def __init__(self,title,warning):
        self.b=BytesIO();self.c=canvas.Canvas(self.b,pagesize=(W,H));self.title=title;self.warning=warning;self.page=0
        self.c.setTitle(title);self.c.setAuthor("Счёт")
        self.add()
    def text(self,x,y,s,size=9,font=NORMAL,align="left",limit=None,color=colors.black):
        s=string(s);check(s,font)
        if "\n" in s:raise Reject("invalid_pdf_line",409)
        if limit and width(s,font,size)>limit:
            size=max(5.5,size*limit/width(s,font,size))
            if width(s,font,size)>limit+.01:raise Reject("pdf_field_too_wide",409)
        self.c.setFont(font,size);self.c.setFillColor(color)
        fn={"left":self.c.drawString,"right":self.c.drawRightString,"center":self.c.drawCentredString}[align]
        fn(x,H-y,s)
    def line(self,x,y,x2,y2,lw=.75):
        self.c.setStrokeColor(colors.black);self.c.setLineWidth(lw)
        self.c.line(x,H-y,x2,H-y2)
    def box(self,x,y,w,h,lw=.75):
        self.c.setStrokeColor(colors.black);self.c.setLineWidth(lw);self.c.rect(x,H-y-h,w,h,stroke=1,fill=0)
    def add(self):
        if self.page:self.c.showPage()
        self.page+=1
        if self.warning:self.text(W/2,31,self.warning,9,BOLD,"center",510,colors.HexColor("#a62d27"))
        if self.page>1:self.text(34,43,self.title+" · лист "+str(self.page),9,BOLD,limit=482)
    def lines(self,x,y,lines,size,font,leading):
        for j,s in enumerate(lines):self.text(x,y+j*leading,s,size,font)
    def out(self):
        self.c.save();return self.b.getvalue()
def details_text(d):
    return ", ".join(x for x in [d.get("name"),"ИНН "+d["inn"] if d.get("inn") else "","КПП "+d["kpp"] if d.get("kpp") else "",d.get("address")] if x)
def invoice(d,money,qty,date_words,amount_words,fmt_date,*,custom=None,plan=None):
    raw_title=f"Счет на оплату № {d['number']} от {date_words(d['date'])}"
    warning="АННУЛИРОВАН · НЕ ОПЛАЧИВАТЬ" if d["status"]=="void" else ("ОПЛАЧЕН · НЕ ОПЛАЧИВАТЬ ПОВТОРНО" if d["paid"]==d["total"] else "")
    if d["demo"]:warning="ДЕМО · "+(warning or "НЕ ДЛЯ ОПЛАТЫ")
    a=Sheet(raw_title,warning);s=d["seller"]
    l,xinn,xbank,xnum,r=33.8,181.6,301.6,337.6,520.8
    bank=wrap(s.get("bank") or "—",NORMAL,9,xbank-l-4)
    name=wrap(s["name"],NORMAL,9,xbank-l-4)
    top=50.2;bank_h=max(34.5,12+len(bank)*10.3);middle=top+bank_h;recipient_h=max(45.6,25+len(name)*10.3);bottom=middle+recipient_h
    a.box(l,top,r-l,bottom-top)
    a.line(xbank,top,xbank,bottom);a.line(xnum,top,xnum,bottom)
    a.line(xbank,top+12.9,r,top+12.9);a.line(l,middle,r,middle)
    a.line(l,middle+12.9,xbank,middle+12.9);a.line(xinn,middle,xinn,middle+12.9)
    a.lines(l+1.6,top+9,bank,9,NORMAL,10.3);a.text(l+1.6,middle-3.5,"Банк получателя",8)
    a.text(xbank+1.8,top+10,"БИК",9.8);a.text(xnum+1.6,top+9.5,s.get("bic") or "—",9)
    a.text(xbank+1.8,top+22.9,"Сч. №",9.8);a.text(xnum+1.6,top+22.4,s.get("corr") or "—",9)
    a.text(l+1.6,middle+10.2,"ИНН",9.8);a.text(l+33.2,middle+9.8,s.get("inn") or "—",9,limit=xinn-l-35)
    a.text(xinn+1.8,middle+10.2,"КПП",9.8);a.text(xinn+33,middle+9.8,s.get("kpp") or "—",9,limit=xbank-xinn-35)
    a.text(xbank+1.8,middle+10.2,"Сч. №",9.8);a.text(xnum+1.6,middle+9.8,s.get("acc") or "—",9)
    a.lines(l+1.6,middle+22.4,name,9,NORMAL,10.3);a.text(l+1.6,bottom-3.5,"Получатель",8.3)
    y=bottom+25.8
    a.text(37,y,raw_title,14.3,BOLD,limit=478)
    y+=14;a.line(33.5,y,517.7,y,1.5);y+=16.3
    for label,party,min_rows in [(["Поставщик","(Исполнитель):"],s,2),(["Покупатель","(Заказчик):"],d["buyer"],3)]:
        lines=wrap(details_text(party),BOLD,9.8,414)
        a.lines(35.8,y,label,9.8,NORMAL,11.3);a.lines(102.8,y,lines,9.8,BOLD,11.7)
        y+=max(min_rows,len(lines))*11.7+8.4
    a.text(35.8,y,"Основание:",9.8);basis=wrap(d["contract"] or "—",BOLD,9.8,414)
    a.lines(102.8,y,basis,9.8,BOLD,11.7)
    y+=max(1,len(basis))*11.7-0.7
    cols=[34.2,58.1,303.6,344.3,375.9,440.8,515.9]
    heads=["№","Товары (работы, услуги)","Кол-во","Ед.","Цена","Сумма"]
    def header(y):
        a.box(cols[0],y,cols[-1]-cols[0],12.6,1.5)
        for x in cols[1:-1]:a.line(x,y,x,y+12.6)
        for i,v in enumerate(heads):a.text((cols[i]+cols[i+1])/2,y+9.6,v,9.8,BOLD,"center",cols[i+1]-cols[i]-2)
        return y+12.6
    def new_page():
        a.add();return header(54)
    if y>710:y=new_page()
    else:y=header(y)
    for i,line in enumerate(d["lines"],1):
        descr=wrap(line["name"],NORMAL,8,cols[2]-cols[1]-3)
        unit=wrap(line["unit"],NORMAL,8,cols[4]-cols[3]-3)
        h=max(len(descr),len(unit))*9.25+3
        if y+h>780:y=new_page()
        a.box(cols[0],y,cols[-1]-cols[0],h,1.5 if i==len(d["lines"]) else .75)
        for x in cols[1:-1]:a.line(x,y,x,y+h)
        a.text((cols[0]+cols[1])/2,y+8.3,i,8,align="center",limit=cols[1]-cols[0]-3)
        a.lines(cols[1]+1.5,y+8.3,descr,8,NORMAL,9.25)
        a.text(cols[3]-1.5,y+8.3,qty(line["qty"]),8,align="right",limit=cols[3]-cols[2]-3)
        a.lines(cols[3]+1.5,y+8.3,unit,8,NORMAL,9.25)
        a.text(cols[5]-1.5,y+8.3,money(line["price"]),8,align="right",limit=cols[5]-cols[4]-3)
        a.text(cols[6]-1.5,y+8.3,money(line["total"]),8,align="right",limit=cols[6]-cols[5]-3)
        y+=h
    vals=[("Итого:",money(d["total"])),("Без налога (НДС)" if d["vat"]=="none" else "В том числе НДС "+d["vat"]+"%", "-" if d["vat"]=="none" else money(d["vat_total"]))]
    if d["status"]=="void":vals+=[("Аннулирован · к оплате:","0,00")]
    elif d["paid"]:vals += [("Учтено оплат:",money(d["paid"])),("К оплате осталось:",money(d["total"]-d["paid"]))]
    else:vals +=[("Всего к оплате:",money(d["total"]))]
    words=wrap(amount_words(d["total"]),BOLD,9.8,482)
    note=wrap(d["note"],NORMAL,8,482) if d["note"] else []
    required=13*len(vals)+13*len(words)+30
    if y+required>780:a.add();y=58
    y+=16.4
    for label,v in vals:
        a.text(439.5,y,label,9.8,BOLD,"right",300);a.text(513,y,v,9.8,BOLD,"right",72);y+=13
    a.text(35.8,y,f"Всего наименований {len(d['lines'])}, на сумму {money(d['total'])} руб.",9.8,limit=482);y+=13.1
    a.lines(35.8,y,words,9.8,BOLD,11);y+=11*len(words)+1.2
    a.line(33.5,y,517.7,y,1.5)
    if note:
        y+=13
        for line in note:
            if y+10>780:a.add();y=58
            a.text(35.8,y,line,8);y+=10
    role="Предприниматель" if s["name"].strip().lower().startswith(("ип ","индивидуальный предприниматель")) else "Руководитель / подписант"
    line_start=205 if role!="Предприниматель" else 127.2
    signer=wrap(s.get("sign") or "",NORMAL,8,515.7-line_start-4)
    if y+34+10*len(signer)>780:a.add();y=28
    y+=30
    a.text(35.8,y,role,9.8,BOLD,limit=165)
    for j,line in enumerate(signer):a.text(515.7,y+.6+j*10,line,8,align="right")
    a.line(line_start,y+4+(len(signer)-1)*10,517.7,y+4+(len(signer)-1)*10)
    images=d.get("print_assets",{})
    if custom is not None:
        # New version only; legacy code path below remains unchanged. The
        # chosen page mode must be frozen from an explicit actual preview.
        from .print_layout import canonical,needs_extra_page,draw_graphics
        canonical("invoice",custom["payload"])
        if not images:raise Reject("invalid_print_assets")
        if not d["demo"] and d["status"]!="void":
            floor=y+max(1,len(signer))*10+8
            extra=needs_extra_page("invoice",custom["payload"],images,floor)
            if plan is not None:plan.update(extra_required=extra,pages=a.page)
            else:
                mode=custom["extra_page"]
                if type(mode)!=bool or (extra and not mode):raise Reject("print_layout_preflight_required",409)
                if mode:
                    a.add()
                    a.text(35.8,58,"Отдельный графический лист · изображения, не электронная подпись",8)
                else:
                    # Label in the free strip immediately preceding graphics.
                    from .print_layout import graphic_top
                    a.text(35.8,graphic_top("invoice",custom["payload"],images)-2,"Графические изображения · не электронная подпись",8)
                draw_graphics(a.c,"invoice",custom["payload"],images)
        return a.out()
    if images and d["status"]!="void" and not d["demo"]:
        from reportlab.lib.utils import ImageReader
        if y+len(signer)*10+125>780:a.add();y=58
        else:y+=max(1,len(signer))*10+18
        a.text(35.8,y,"Изображения для печати · не электронная подпись",8)
        for i,k in enumerate(("signature","stamp")):
            if k not in images:continue
            reader=ImageReader(BytesIO(images[k]));w,h=reader.getSize()
            scale=min(205/w,85/h);x=36+i*245
            a.text(x,y+15,"Подпись" if k=="signature" else "Печать",8)
            a.c.drawImage(reader,x,H-(y+20+h*scale),w*scale,h*scale,mask="auto")
    return a.out()
