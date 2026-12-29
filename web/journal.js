"use strict";
// This state lives only in this page. Never carry filters into a different organization.
let journalFilters;
const newFilters=()=>({register:"invoices",party:"",from:"",to:"",q:"",missing:false});
function journalState(){
 const scope=[user.actor,user.appearance_scope,org.id,org.role].join("/");
 if(journalFilters?.scope!==scope)journalFilters={scope,...newFilters()};
 return journalFilters
}
function journalParams(params){
 const f=journalState();
 for(const k of ["register","party","from","to","q"])if(f[k])params.set(k,f[k]);
 if(f.register==="invoices"&&f.missing)params.set("missing","1");
}
function journalChange(patch){
 if(!navigationAllowed()||tab!=="home"||subView)return;
 Object.assign(journalState(),patch);page=1;return run(load)
}
function journalAction(){
 if(!orgProfileReady||journalState().register==="invoices")return newInvoiceAction();
 if(!canWrite())return null;
 const kind=journalState().register;
 return pageAction(kind==="act"?"Новый акт":"Новый УПД",()=>run(()=>realForm(kind)))
}
function journalBuyer(pick=null,selected=journalState().party,{includeArchived=false}={}){
 if(!navigationAllowed())return;
 const scope=realScope();
 const input=el("input",{type:"search",placeholder:"Начните вводить название","aria-label":"Поиск контрагента",maxlength:150});
 const list=el("div",{class:"jr-buyers"}),status=text("");
 let dialog,timer,seq=0;
 function choose(buyer){
  if(!currentDocumentScope(scope)||!dialog.open||!navigationAllowed())return;
  dialog.close();
  if(pick)pick(buyer);else journalChange({party:buyer?.id||""})
 }
 const all=pick?null:button("Все контрагенты",()=>choose(null));
 dialog=modal("Контрагент",el("div",{class:"jr-picker"},input,all,status,list));
 async function search(pg){
  const n=++seq,term=input.value.trim();
  status.textContent="Поиск…";list.replaceChildren();
  try{
   const data=await readDocumentData(scope,"buyers?"+new URLSearchParams({page:String(pg),q:term}),currentDocumentScope);
   if(!data||!dialog.open||n!==seq||term!==input.value.trim())return;
   const rows=data.rows.filter(p=>!pick||includeArchived||!p.archived);
   status.textContent=rows.length?"":data.count&&pick?"Нет действующих на этой странице":"Нет совпадений";
   for(const p of rows)list.append(el("button",{type:"button",class:"record-row",click:()=>choose(p)},
    el("div",{},el("b",{},p.name),p.details?.inn?text("ИНН "+p.details.inn):null,p.archived?text("Архив"):null),icon(p.id===selected?"check":"right")));
   if(data.count>100)list.append(el("div",{class:"mini-pager"},pg>1?button("Назад",()=>search(pg-1)):null,pg*100<data.count?button("Ещё",()=>search(pg+1)):null))
  }catch{if(dialog.open&&n===seq)status.textContent="Не удалось загрузить список. Повторите поиск."}
 }
 input.addEventListener("input",()=>{clearTimeout(timer);seq++;list.replaceChildren();timer=setTimeout(()=>search(1),230)});
 dialog.addEventListener("close",()=>{clearTimeout(timer);seq++});input.focus();search(1)
}
function journalPeriod(){
 if(!navigationAllowed())return;
 const f=journalState(),start=el("input",{type:"date",value:f.from}),end=el("input",{type:"date",value:f.to}),warning=text("");
 let dialog;
 function set(from,to){
  if(from&&to&&from>to){warning.textContent="Начало периода позже окончания.";return}
  dialog.close();journalChange({from,to})
 }
 const today=dateNow(),first=today.slice(0,8)+"01";
 dialog=modal("Период",el("div",{class:"jr-picker"},
  el("div",{class:"jr-range"},button("Весь период",()=>set("","")),button("С начала месяца",()=>set(first,today))),
  field("С",start),field("По",end),warning,button("Применить",()=>set(start.value,end.value),true)))
}
function journalToolbar(data){
 const f=journalState(),draft=el("button",{type:"button",class:"jr-drafts",click:()=>{
  if(!navigationAllowed())return;query="";month="";invoiceFilter("drafts","all")
 }},"Черновики",data.drafts_count?el("span",{},String(data.drafts_count)):null);
 const tabs=el("div",{class:"jr-tabs",role:"group","aria-label":"Журнал документов"},
  [["invoices","Счета"],["act","Акты"],["upd2","УПД"]].map(([key,title])=>el("button",{type:"button","aria-pressed":String(key===f.register),click:()=>journalChange({register:key})},title)),draft);
 const search=el("input",{type:"search",maxlength:150,value:f.q,placeholder:"Поиск по номеру или сумме","aria-label":"Номер, сумма или название"});
 const find=()=>journalChange({q:search.value.trim()});
 search.addEventListener("search",()=>{if(!search.value&&f.q)find()});
 const findForm=el("form",{class:"jr-find",submit:e=>{e.preventDefault();find()}},icoButton("Найти","search",find),search,
  f.q?icoButton("Сбросить поиск","close",()=>journalChange({q:""})):null);
 const period=(f.from||f.to)?[f.from?shortDate(f.from):"…",f.to?shortDate(f.to):"…"].join(" – "):"Весь период";
 const dropdown=(label,value,clear,fn,k)=>el("div",{class:"jr-filter"+(clear?" active":"")},
  el("button",{type:"button","aria-label":label,title:value,click:fn},k?icon(k):null,el("span",{},value),icon("down")),
  clear?icoButton("Сбросить фильтр «"+label+"»","close",clear):null);
 const filters=el("div",{class:"jr-filters"},findForm,
  dropdown("Контрагент",data.party_name||"Контрагент",f.party?()=>journalChange({party:""}):null,()=>journalBuyer()),
  dropdown("Период",period,(f.from||f.to)?()=>journalChange({from:"",to:""}):null,journalPeriod,"calendar"));
 const chips=f.register==="invoices"?el("div",{class:"jr-chips",role:"group","aria-label":"Связанные документы"},
  el("button",{type:"button","aria-pressed":String(!f.missing),click:()=>journalChange({missing:false})},"Все счета"),
  el("button",{type:"button","aria-pressed":String(f.missing),click:()=>journalChange({missing:true})},"Без акта или УПД",el("span",{},String(data.missing_count)))):null;
 return el("div",{class:"jr-toolbar"},tabs,filters,chips)
}
function journalLink(text,tone,fn,k="doc"){
 return el("button",{type:"button",class:"jr-link "+tone,click:()=>{if(navigationAllowed())fn()}},icon(k),el("span",{},text))
}
function journalRow(r,invoices){
 const issue=invoices&&r.status==="issued",draft=r.status==="draft";
 const title=(invoices?"Счёт":realLabels[r.kind])+(r.number?" № "+r.number:" · без номера");
 const openRow=()=>{if(navigationAllowed())run(()=>invoices?invoiceDetail(r.id):realDetail(r.id))};
 const label=compactDate(r.date)+(r.date.slice(0,4)!==dateNow().slice(0,4)?" "+r.date.slice(0,4):"");
 const leading=el("button",{type:"button",class:"jr-main","aria-label":"Открыть "+title.toLowerCase(),click:openRow},
  el("span",{class:"jr-number",title:shortDate(r.date)},el("b",{},r.number?"№ "+r.number:"Без №"),el("small",{},label)),
  el("span",{class:"jr-buyer"},el("b",{},r.buyer),el("small",{title:r.title},r.title),draft?chip("Черновик","amber"):null),
  el("b",{class:"jr-sum"},displayMoney(r.total)));
 const canCreate=issue&&canWrite()&&orgProfileReady;
 const goReal=id=>run(()=>realDetail(id));
 let linked;
 if(invoices){
  if(r.links.length>1)linked=journalLink("Документы ("+r.links.length+")","",()=>actionMenu(title,r.links.map(l=>[linkLabel(l),()=>goReal(l.id)])));
  else if(r.links.length){
   const l=r.links[0];linked=journalLink(linkLabel(l),l.status==="draft"?"draft":l.kind,()=>goReal(l.id))
  }else if(canCreate)linked=journalLink("Оформить","create",()=>realFromInvoice(r.id),"plus");
 }else if(r.invoice)linked=journalLink("Счёт № "+r.invoice.number,"",()=>run(()=>invoiceDetail(r.invoice.id)));
 function linkLabel(l){return l.status==="draft"?(l.kind==="act"?"Черновик акта":"Черновик УПД"):realLabels[l.kind]+" № "+l.number}
 function more(){
  const actions=[["Открыть",openRow,"doc"]];
  if(invoices){
   actions.push(...invoiceFileActions(r.id,r.number,snapshot.revision));
   if(canCreate&&!r.links.length)actions.push(["Создать на основании",()=>realFromInvoice(r.id),"plus"]);
   if(canWrite()&&orgProfileReady)actions.push(["Повторить счёт",()=>run(()=>repeatInvoice(r.id)),"draft"])
  }else{
   if(r.invoice)actions.push(["Открыть счёт № "+r.invoice.number,()=>run(()=>invoiceDetail(r.invoice.id)),"doc"]);
   if(!draft)actions.push(["Скачать PDF проекта",()=>run(()=>downloadPDF("realizations/"+r.id+"/preview",snapshot.revision,"realization-preview-"+r.number+".pdf")),"doc"]);
   if(draft&&org.role==="owner")actions.push(["Удалить черновик",()=>realDiscard({id:r.id,status:r.status,number:r.number,party_name:r.buyer,data:r},realScope()),"trash",true])
  }
  actionMenu(title,actions)
 }
 return el("div",{class:"jr-row"},leading,el("div",{class:"jr-related"},r.status==="void"?chip("Аннулирован","neutral"):null,linked??(r.status==="void"?null:el("span",{},"—"))),icoButton("Действия · "+title,"dots",more))
}
async function repeatInvoice(id){
 const scope=realScope(),inv=await realFetch(scope,"invoices/"+id);
 if(!inv||inv.id!==id||!canWrite())return;
 // Never copy the issue date, original number, payment state, signatures or seals.
 await invoiceForm(null,{party:inv.party,contract:inv.contract,vat:inv.vat,lines:inv.lines,note:inv.note||""})
}
function renderJournal(content,data){
 const invoices=data.register==="invoices";
 const head=header("Главная","",journalAction());head.classList.add("jr-header");
 const grid=el("section",{class:"jr-list","aria-label":"Документы"},
  el("div",{class:"jr-head"},el("div",{},el("span",{},(invoices?"Счёт":realLabels[data.register])+" ↓"),el("span",{},"Контрагент"),el("span",{},"Сумма")),el("span",{},invoices?"Акт / УПД":"Счёт")),
  data.rows.length?data.rows.map(r=>journalRow(r,invoices)):el("div",{class:"mini-empty"},icon("doc"),
   el("b",{},"Документы не найдены"),page>1||journalState().q||journalState().party||journalState().from||journalState().to||invoices&&journalState().missing?
    linkButton("Сбросить фильтры",()=>journalChange({...newFilters(),register:data.register})):null));
 content.replaceChildren(...[head,readinessWarning(),journalToolbar(data),grid,data.count>50||page>1?renderPager(data):null].filter(Boolean));
 syncShell()
}

// Browser storage holds an opaque retry token only, never an invoice or a PDF.
// Keep the token until we can confirm the result in this actor's organization.
function issueSlot(){
 return "mini1c:issue:"+(user.appearance_scope||user.actor)+":"+org.id
}
function readIssueKey(){
 try{const id=sessionStorage.getItem(issueSlot());return /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i.test(id)?id:null}catch{return null}
}
function saveIssueKey(key){
 try{sessionStorage.setItem(issueSlot(),key)}catch{/* The pending request still works in memory. */}
}
function forgetIssue(key){
 try{if(readIssueKey()===key)sessionStorage.removeItem(issueSlot())}catch{}
}
function invoiceFileActions(id,number,revision){
 const file=share=>run(()=>downloadPDF("invoices/"+id+"/pdf",revision,"invoice-"+(number||id)+".pdf",share));
 const a=[["Скачать PDF",()=>file(false),"doc"]];
 if(navigator.share&&navigator.canShare)a.push(["Поделиться PDF",()=>file(true),"right"]);
 return a
}
// A response can arrive while the PWA is hidden. In that case the existing
// foreground check revalidates the session, role and revision before display.
function presentReceipt(data){
 const receipt=data.receipt,head=app.querySelector("main.mini-content .mini-header");
 if(!head||data!==snapshot||data.receiptShown||!receipt?.id||!org||org.revision!==data.revision||
    document.hidden||app.hidden||foregroundCheck||foregroundGate||subView)return;
 data.receiptShown=true;
 forgetIssue(readIssueKey());
 if(receipt.status!=="issued"){alert("Ранее выставленный счёт уже аннулирован.");return}
 const number=receipt.number||snapshot.rows?.find(x=>x.id===receipt.id)?.number;
 const n=el("div",{class:"jr-receipt",role:"status"},el("b",{},(number?"Счёт № "+number:"Счёт")+" выставлен · "+displayMoney(receipt.total)),
  invoiceFileActions(receipt.id,number,snapshot.revision).map(([label,fn],i)=>button(label,fn,!i)),
  icoButton("Скрыть сообщение","close",()=>n.remove()));
 head.after(n);
}
