"use strict";
// Separate realization view, integrated via tab=realizations and shared guarded API operations.
const realLabels={act:"Акт",upd2:"УПД"};
const realType=d=>d.kind==="act"?"Услуги":d.lines.some(l=>l.kind==="service")?"Товары / услуги":"Товары";
function realScope(){return {tab,actor:user?.actor,appearanceScope:user?.appearance_scope,id:org?.id,role:org?.role,revision:snapshot?.revision}}
function currentDocumentScope(s){return !!s.actor&&user?.actor===s.actor&&user?.appearance_scope===s.appearanceScope&&org?.id===s.id&&org?.role===s.role&&snapshot?.revision===s.revision&&org?.revision===s.revision&&s.tab===tab&&!document.hidden&&!app.hidden&&!foregroundCheck&&!foregroundGate}
function realCurrent(s){return (tab==="realizations"||tab==="home")&&currentDocumentScope(s)}
function realHide(){snapshot=null;closeDialogs();resetEditor();shellKey="";app.replaceChildren(panel(text("Доступ или данные изменились. Обновите список."),button("Обновить список",()=>run(load)),button("Выбрать организацию",()=>run(async()=>{if(await session())chooseOrg()}))))}
function realFetch(s,path){return readDocumentData(s,path,realCurrent)}
async function readDocumentData(s,path,current){
 if(!current(s))return null;
 let result;
 try{result=await api("orgs/"+s.id+"/"+path,"GET",null,null,s.actor)}
 catch(e){if(current(s)&&[403,404].includes(e.status)){realHide()}throw e}
 if(!current(s)||!await session())return null;
 if(!current(s)||result.revision!==s.revision){if(!document.hidden&&!foregroundCheck&&!foregroundGate)realHide();return null}
 return result
}
async function realWrite(s,path,data){
 if(!realCurrent(s)||!canWrite())return;
 if(!await session())return;
 if(!realCurrent(s)||!canWrite()){if(!document.hidden)realHide();return}
 try{await write(path,data,s.revision)}catch(e){if([403,404].includes(e.status))realHide();throw e}
}
function realTitle(r){return (realLabels[r.data.kind]||"Документ")+(r.number!==null&&r.number!==undefined?" № "+r.number:r.data.number?" № "+r.data.number:" · без номера")}
function realBadge(r){return chip(r.status==="prepared"?"Подготовлен":"Черновик",r.status==="prepared"?"wait":"neutral")}
function renderRealizations(content,data){
 const action=canWrite()&&orgProfileReady===true?primary("Новый документ",()=>realNew()):null;
 const tabs=el("div",{class:"real-tabs",role:"group","aria-label":"Вид реализации"},[["all","Все"],["upd2","УПД"],["act","Акты"]].map(([value,label])=>el("button",{type:"button",class:statusFilter===value?"on":"","aria-pressed":String(statusFilter===value),click:()=>{if(!navigationAllowed())return;statusFilter=value;page=1;run(load)}},label)));
 const scope=realScope();
 const rows=data.rows.map(r=>{
  const row=el("button",{type:"button",class:"real-row","aria-label":"Открыть "+realTitle(r),click:()=>{if(navigationAllowed())run(()=>realDetail(r.id))}},icon("doc"),
   el("div",{class:"real-row-name"},el("b",{},realTitle(r)),el("span",{},(r.party_name||"Без названия")+" · "+realType(r.data))),
   el("div",{class:"real-row-meta"},el("span",{},shortDate(r.data.date)),realBadge(r)),el("b",{class:"mini-amount real-row-amount"},displayMoney(r.data.total)),icon("right"));
  return r.status==="draft"&&org.role==="owner"?el("div",{class:"real-row-shell"},row,el("button",{type:"button",class:"mini-icon","aria-label":"Удалить "+realTitle(r),title:"Удалить черновик",click:()=>realDiscard(r,scope)},realTrashIcon())):row;
 });
 content.replaceChildren(...[header("Реализация",documentCount(data.count),action),readinessWarning(),tabs,el("section",{class:"real-list"},rows.length?rows:el("div",{class:"mini-empty"},icon("doc"),el("b",{},"Нет документов"),text(canWrite()?"Создайте первый документ.":"Нет данных по этому виду."))),renderPager(data)].filter(Boolean))
}
function realTrashIcon(){
 if(!document.createElementNS)return el("span",{"aria-hidden":"true"},"×");
 const svg=document.createElementNS("http://www.w3.org/2000/svg","svg"),p=document.createElementNS("http://www.w3.org/2000/svg","path");
 for(const [k,v] of Object.entries({viewBox:"0 0 24 24",width:"20",height:"20",fill:"none",stroke:"currentColor","stroke-width":"1.8","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true",focusable:"false"}))svg.setAttribute(k,v);
 p.setAttribute("d","M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7");svg.append(p);return svg
}
function realDiscard(r,scope){
 if(!navigationAllowed()||!realCurrent(scope)||org.role!=="owner"||r.status!=="draft")return;
 if(!window.confirm("Удалить черновик «"+realTitle(r)+"» · "+(r.party_name||"Без названия")+" · "+r.data.date+(r.number==null&&!r.data.number?" · ID "+r.id.slice(0,8):"")+"? Подготовленные документы и финансовые операции не затрагиваются."))return;
 return run(()=>realWrite(scope,"realizations/discard",{draft:r.id}))
}
async function realFromInvoice(id){
 if(!navigationAllowed()||!canWrite()||orgProfileReady!==true)return;
 const origin=realScope();
 if(tab!=="home")await goto("realizations");
 const s=realScope();
 if(!navigationAllowed()||!realCurrent(s)||!canWrite()||orgProfileReady!==true||s.actor!==origin.actor||s.appearanceScope!==origin.appearanceScope||s.id!==origin.id||s.role!==origin.role)return;
 let launch=null,existingChoices=null;
 await run(async()=>{
  const existing=await realFetch(s,"realizations?invoice="+encodeURIComponent(id));
  if(!existing)return;
  if(existing.count===1&&existing.rows.length===1){await realDetail(existing.rows[0].id);return}
  if(existing.count!==0||existing.rows.length!==0){
   if(existing.count===existing.rows.length&&existing.rows.length>1)existingChoices=existing.rows;
   else alert("Со счётом связано несколько документов. Выберите нужный в разделе Реализация.");
   return
  }
  const inv=await realFetch(s,"invoices/"+encodeURIComponent(id));
  if(!inv)return;
  if(inv.id!==id||inv.status!=="issued"){alert("Счёт больше не актуален.");return}
  launch={s,inv};
 });
 if(!navigationAllowed()||!realCurrent(s))return;
 if(launch)realNew(launch);
 else if(existingChoices){
  // Legacy duplicates require an explicit choice, never create another.
  const prefixes=existingChoices.map(r=>r.id.slice(0,8));
  actionMenu("Документы по счёту",existingChoices.map(r=>{
   const prefix=r.id.slice(0,8),idLabel=prefixes.filter(p=>p===prefix).length>1?r.id:prefix;
   return [realTitle(r)+" · "+shortDate(r.data.date)+" · "+(r.status==="prepared"?"Подготовлен":"Черновик")+" · ID "+idLabel,()=>{if(navigationAllowed()&&realCurrent(s))run(()=>realDetail(r.id))},"doc"]
  }));
 }
}
const confirmInvoiceAct=()=>window.confirm("Подтвердите: все позиции счёта — выполненные работы или услуги. Если это не так, выберите УПД или оформите отдельный документ.");
function realNew(source=null){
 if(!navigationAllowed()||!canWrite()||orgProfileReady!==true||source&&!realCurrent(source.s))return;
 let dialog;const choices=[["upd2","УПД","Продажа товара · статус 2"],["act","Акт выполненных работ","Оказание услуг"]];
 dialog=modal(source?"Создать на основании":"Новый документ",el("div",{class:"real-choices"},choices.map(([kind,name,desc])=>el("button",{class:"real-choice",type:"button",click:()=>{
  if(!navigationAllowed()||source&&!realCurrent(source.s))return;
  if(source&&kind==="act"&&source.inv.lines.some(l=>l.kind==="goods")){alert("В счёте есть товары. Выберите УПД.");return;}
  if(source&&kind==="act"&&!confirmInvoiceAct())return;
  dialog.close();
  run(async()=>{
   if(source){
    if(!await session())return;
    if(!realCurrent(source.s)||!canWrite()){if(!document.hidden&&!foregroundCheck&&!foregroundGate)realHide();return}
   }
   await realForm(kind,source?realInvoicePrefill(kind,source.inv):null)
  })
 }},icon("doc"),el("div",{},el("b",{},name),text(desc)),icon("right")))));
 dialog.classList.add("real-new-dialog");
}
function realInvoicePrefill(kind,inv){
 return {status:"draft",party_name:inv.buyer.name,data:{...realDocDefaults(kind),party:inv.party,invoice:inv.id,invoice_reference:{number:inv.number,date:inv.date},contract:inv.contract,vat:inv.vat,lines:inv.lines.map(l=>({...l,kind:kind==="act"?"service":(l.kind||"")}))}}
}
function realField(label,name,value="",type="text",required=false,maxlength=null){
 if(maxlength===null&&["qty","price","number"].includes(name))maxlength=name==="number"?8:16;
 const i=el("input",{type,name,value:value??"",required,maxlength:maxlength??null});
 if(type==="text"&&["qty","price","number"].includes(name))i.setAttribute("inputmode",name==="number"?"numeric":"decimal");
 return field(label,i)
}
function realRead(form,name){return form.querySelector("[name='"+name+"']")?.value||""}
function realTransferDefaults(){return {consignor:"",consignor_address:"",consignee:"",consignee_address:"",transport:"",other_transfer:"",received_date:null,other_receipt:"",seller_responsible_position:"",seller_responsible_name:"",buyer_responsible_position:"",buyer_responsible_name:""}}
function realDocDefaults(kind){return {kind,party:null,invoice:null,number:null,date:dateNow(),event_date:dateNow(),period_from:null,period_to:null,location:"",contract:"",vat:"none",lines:[],seller_position:"",seller_name:"",buyer_position:"",buyer_name:"",seller_authority:"",buyer_authority:"",...(kind==="upd2"?{transfer:realTransferDefaults()}: {})}}
const realTransferLabels={consignor:"Грузоотправитель",consignor_address:"Адрес грузоотправителя",consignee:"Грузополучатель",consignee_address:"Адрес грузополучателя",transport:"Перевозка / груз",other_transfer:"Иные сведения о передаче",received_date:"Дата приёмки (если известна)",other_receipt:"Иные сведения о приёмке",seller_responsible_position:"Должность ответственного продавца",seller_responsible_name:"Ответственный продавца",buyer_responsible_position:"Должность ответственного покупателя",buyer_responsible_name:"Ответственный покупателя"};
function realCopyChoice(s,id,assets,kind){
 if(!navigationAllowed()||!realCurrent(s)||!canWrite())return;
 const choice=invoicePrintCheckbox(assets,{});
 let dialog;
 const create=button("Подготовить копию",()=>{
  if(!dialog.open||!navigationAllowed()||!realCurrent(s)||!canWrite())return;
  const selected=choice.selection.snapshot();
  if(!Object.keys(selected).length){alert("Включите печать и подпись.");return}
  dialog.close();
  run(async()=>{const plan=await confirmLayoutForIssue(s,kind==="upd2"?"upd2-copy":"act-copy",selected,{document:id,print_assets:selected},realCurrent);if(plan===null)return;await realWrite(s,"realizations/copy",{document:id,print_assets:selected,...plan})})
 },true);
 dialog=modal("Графическая копия",el("div",{},text("Изображения только продавца. Это неподписанная копия, не электронная подпись и не подтверждение приёмки. Оригинальная форма для ручной подписи останется неизменной."),choice.element,create));
}
function realPrepareSignerError(error,paper){
 if(error?.code!=="signers_required")return false;
 alert(paper?"Заполните ФИО и должность сдающего в черновике (Редактировать → Подписанты).":"Заполните ФИО и должность сдающего и принимающего в черновике (Редактировать → Подписанты).");return true;
}
function realDetailRow(label,value){return row(el("span",{},label),el("span",{},value))}
async function realDetail(id){
 const s=realScope(),r=await realFetch(s,"realizations/"+encodeURIComponent(id));if(!r)return;
 const d=r.data,prepared=r.status==="prepared";
 const lineRows=d.lines.map(l=>row(el("div",{},el("b",{},l.name),text(decimal(l.qty,3)+" "+l.unit+" × "+displayMoney(l.price)),l.kind==="goods"?text("Товар"):text("Услуга")),el("b",{class:"mini-amount"},displayMoney(l.total))));
 const details=panel(el("div",{class:"hero-top"},realBadge(r),chip(d.kind==="upd2"?"УПД-2 · первичный":"Акт работ")),el("strong",{class:"summary-amount"},displayMoney(d.total)),text("Проект · не подписан. Не создаёт оплат или проводок."),realDetailRow("Контрагент",r.party_name||"—"),realDetailRow("Дата документа",shortDate(d.date)),realDetailRow("Дата передачи / работ",shortDate(d.event_date)),d.period_from?realDetailRow("Период",shortDate(d.period_from)+" — "+shortDate(d.period_to)):null,d.location?realDetailRow("Адрес / объект",d.location):null,d.contract?realDetailRow("Основание",d.contract):null,d.invoice_reference?realDetailRow("Связан счёт","№ "+d.invoice_reference.number+" от "+shortDate(d.invoice_reference.date)):null,realDetailRow("НДС",d.vat==="none"?"Без НДС":d.vat+"% · "+displayMoney(d.vat_total)),realDetailRow("Передал / сдал",(d.seller_position+" "+d.seller_name).trim()||"—"),d.seller_authority?realDetailRow("Полномочия сдающей стороны",d.seller_authority):null,realDetailRow("Принял",(d.buyer_position+" "+d.buyer_name).trim()||"—"),d.buyer_authority?realDetailRow("Полномочия принимающей стороны",d.buyer_authority):null);
 const actions=el("div",{class:"real-actions"},
  prepared&&r.paper_ready&&canWrite()?button("Скачать форму для подписи",()=>run(()=>downloadPDF("realizations/"+id+"/paper",r.revision,"realization-paper-"+d.kind+"-"+d.date.slice(0,4)+"-"+r.number+".pdf")),true):canWrite()?button("Подготовить печатную форму",()=>{if(navigationAllowed()&&window.confirm("Зафиксировать форму для ручной подписи? Это не подписанный документ и не подтверждение приёмки. Если изменится год составления, проверьте нумерацию до подписания."))run(async()=>{try{await realWrite(s,"realizations/paper",{document:id})}catch(e){if(realPrepareSignerError(e,true))return;if(e.code==="paper_number_year_review_required"){alert("Год номера отличается от текущего. Проверьте нумерацию и дату составления перед печатью.");return}if(e.code==="paper_party_details_required"){alert("Для печатной формы нужны полные реквизиты сторон в подготовленном документе.");return}throw e}})},true):null,
  prepared&&r.paper_ready&&canWrite()?(r.copy_ready?button("Скачать копию с изображениями",()=>run(()=>downloadPDF("realizations/"+id+"/copy",r.revision,"realization-copy-"+d.kind+"-"+r.number+".pdf")),true):Object.keys(r.copy_assets||{}).length?button("Копия с изображениями",()=>realCopyChoice(s,id,r.copy_assets,d.kind)):null):null,
  prepared?button("Скачать PDF проекта",()=>run(()=>downloadPDF("realizations/"+id+"/preview",r.revision,"realization-preview-"+r.number+".pdf")),true):canWrite()?button("Подготовить документ",()=>{if(!navigationAllowed())return;if(window.confirm("Зафиксировать проект? После этого исходные данные изменять нельзя. Документ останется неподписанным."))run(async()=>{try{await realWrite(s,"realizations/prepare",{draft:id})}catch(e){if(!realPrepareSignerError(e,false))throw e}})},true):null,
  !prepared&&canWrite()?button("Редактировать",()=>{if(navigationAllowed())run(()=>realForm(d.kind,r))}):null,
  !prepared&&org.role==="owner"?button("Удалить черновик",()=>realDiscard(r,s)):null);
 open(realTitle(r),el("div",{class:"detail-stack real-details"},details,panel(el("h2",{},"Позиции"),lineRows),actions),d.kind==="upd2"?"Первичный документ, не счёт-фактура":"Оказание услуг",null,false)
}
// Explicit choice of transfer role. Fetch only the exact organization/party, never infer receipt or signers.
async function realPrefillTransfer(s,formNode,side,buyerId,currentBuyer,changed){
 const seller=side==="consignor";if(!seller&&side!=="consignee")return;
 const current=()=>realCurrent(s)&&canWrite()&&formNode.isConnected&&app.contains(formNode)&&(seller||currentBuyer()===buyerId);
 if(!current())return;if(!seller&&!buyerId){alert("Сначала выберите покупателя.");return}
 const target=[side,side+"_address"].map(k=>formNode.querySelector("[name='"+k+"']"));if(target.some(x=>!x))return;
 const before=target.map(x=>x.value),unchanged=()=>current()&&target.every((x,j)=>x.value===before[j]);
 const response=await readDocumentData(s,seller?"profile":"buyers?"+new URLSearchParams({selected:buyerId}),()=>unchanged());
 if(!response||!unchanged())return;
 const item=seller?response.profile:Array.isArray(response.rows)&&response.rows.length===1&&response.rows[0].id===buyerId&&!response.rows[0].archived?response.rows[0]:null;
 const name=seller?item?.name:item?.details?.name||item?.name,address=seller?item?.address:item?.details?.address;
 const safe=v=>typeof v==="string"&&v.trim()&&[...v].length<=190&&!/[\u0000-\u001f\u007f]/.test(v)?v.trim():"";
 const proposed=[safe(name),safe(address)];if(!proposed[0]){alert("Реквизиты стороны не заполнены. Укажите данные вручную.");return}
 if(!window.confirm("Подставить реквизиты "+(seller?"продавца":"покупателя")+"?\n"+proposed[0]+(proposed[1]?"\n"+proposed[1]:"\nАдрес не указан; существующее значение не изменится.")+"\nПодтвердите, что эта сторона действительно является "+(seller?"грузоотправителем":"грузополучателем")+"."))return;
 if(!unchanged()||!await session()||!unchanged())return;
 for(let j=0;j<target.length;j++)if(proposed[j])target[j].value=proposed[j];changed();alert("Реквизиты подставлены. Проверьте перед сохранением.");
}
async function realDraftSignerData(s,kind,record=null){
 const d=record?.data||realDocDefaults(kind),keys=["seller_position","seller_name","seller_authority"];
 // A persisted record or explicit signer choice is never modified by defaults.
 if(record?.id||keys.some(k=>d[k]))return d;
 const profile=await realFetch(s,"profile");
 if(!profile||!realCurrent(s)||!canWrite()||orgProfileReady!==true)return null;
 const defaults=profile.realization_defaults;
 if(!defaults||typeof defaults!=="object"||typeof defaults.seller_position!=="string"||typeof defaults.seller_name!=="string"||typeof defaults.seller_authority!=="string"||!defaults.seller_position||!defaults.seller_name)return d;
 return {...d,...Object.fromEntries(keys.map(k=>[k,defaults[k]]))}
}
async function realForm(kind,record=null){
 if(!canWrite()||orgProfileReady!==true)return;
 if(!["act","upd2"].includes(kind)||record&&(record.status!=="draft"||record.data?.kind!==kind))return;
 const s=realScope(),d=await realDraftSignerData(s,kind,record);
 if(!d||!realCurrent(s)||!canWrite()||orgProfileReady!==true)return;
 let buyer=d.party?{id:d.party,name:record?.party_name||""}:null,linked=d.invoice?{id:d.invoice,...d.invoice_reference}:null,dirty=!!record&&!record.id;
 const formNode=el("form",{class:"real-form",submit:e=>{e.preventDefault();if(!navigationAllowed())return;run(async()=>{const payload=collect();await realWrite(s,"realizations",{draft:record?.id||null,document:payload})})}});
 const buyerLabel=el("span",{},buyer?.name||"Выбрать контрагента"),invoiceLabel=el("p",{class:"real-invoice-label"},""),amount=el("b",{class:"mini-amount"},"0 ₽"),rows=el("div",{class:"real-line-list"});
 const changed=()=>{dirty=true;recalc()};
 const buyerButton=button("Выбрать контрагента",()=>{if(navigationAllowed()&&!linked)realLookup(s,"buyers",item=>{buyer={id:item.id,name:item.name};buyerLabel.textContent=item.name;changed()})});
 const invoiceButton=button("Из счёта",()=>{if(!navigationAllowed())return;if(rows.children.length&&!window.confirm("Заменить текущие позиции и контрагента данными выбранного счёта?"))return;realLookup(s,"invoices",item=>run(()=>applyInvoice(item)))});
 const detach=button("Отвязать счёт",()=>{if(!navigationAllowed()||!linked)return;linked=null;syncLinked();changed()});
 const vatOptions=[["none","Без НДС"],["0","0%"],["5","5%"],["7","7%"],["10","10%"],["20","20% (2025)"],["22","22% (2026)"]];
 const pick=button("Из номенклатуры",()=>{if(navigationAllowed()&&!linked)realLookup(s,"catalog",item=>{if(rows.children.length>=100){alert("Не более 100 позиций");return}addLine(item);changed()},kind)});
 const add=button("Добавить строку",()=>{if(navigationAllowed()&&!linked&&rows.children.length<100){addLine({kind:kind==="act"?"service":"goods",name:"",unit:"шт",qty:1000,price:0});changed()}});
 function recalc(){
  try{const values=[...rows.children].map(c=>lineTotal(realRead(c,"qty"),realRead(c,"price")));const total=values.reduce((acc,x)=>acc+x,0);amount.textContent=total>999999999999?"Сумма превышает предел":displayMoney(total)}catch{amount.textContent="—"}
 }
 function addLine(l){
  const node=el("section",{class:"real-line"},el("div",{class:"real-line-label"},el("b",{},"Позиция"),icoButton("Удалить строку","close",()=>{if(navigationAllowed()&&!linked){node.remove();changed()}})));
  const liFields=el("div",{class:"real-line-fields"},
   realField("Наименование","name",l.name,"text",true,240),
   realField("Единица","unit",l.unit,"text",true,40),
   realField("Количество","qty",decimal(l.qty,3),"text",true),
   realField("Цена, ₽","price",decimal(l.price,2),"text",true),
   kind==="upd2"?field("Вид",choice("kind",[["","Выберите"],["goods","Товар"],["service","Услуга"]],l.kind||"")):null,
   kind==="upd2"?realField("Код позиции","code",l.code||"","text",false,30):null,
   kind==="upd2"?realField("Код единицы","unit_code",l.unit_code||"","text",false,4):null);
  node.append(liFields);rows.append(node);
  if(linked)setLineLock(node,true)
 }
 function setLineLock(node,lock){for(const k of ["name","unit","qty","price"]){const ctrl=node.querySelector("[name='"+k+"']");ctrl.readOnly=lock}node.querySelector(".real-line-label button").hidden=lock}
 function syncLinked(){
  const lock=!!linked;buyerButton.disabled=lock;invoiceButton.hidden=lock;detach.hidden=!lock;pick.hidden=lock;add.hidden=lock;
  const contractCtrl=formNode.querySelector("[name=contract]"),vatCtrl=formNode.querySelector("[name=vat]");contractCtrl.readOnly=lock;vatCtrl.disabled=lock;
  for(const node of rows.children)setLineLock(node,lock);
  invoiceLabel.textContent=lock?"Связан полный счёт № "+linked.number+" от "+shortDate(linked.date)+". Строки, контрагент и НДС берутся из счёта. Уточните вид только для неизвестных позиций.":"Без привязки к счёту."
 }
 async function applyInvoice(item){
  if(!realCurrent(s))return;
  const inv=await realFetch(s,"invoices/"+encodeURIComponent(item.id));if(!inv||inv.status!=="issued")return;
  if(kind==="act"&&inv.lines.some(l=>l.kind==="goods")){alert("В счёте есть товары. Выберите УПД.");return;}
  if(kind==="act"&&!confirmInvoiceAct())return;
  linked={id:inv.id,number:inv.number,date:inv.date};buyer={id:inv.party,name:inv.buyer.name};buyerLabel.textContent=buyer.name;
  formNode.querySelector("[name=contract]").value=inv.contract;formNode.querySelector("[name=vat]").value=inv.vat;
  rows.replaceChildren();for(const line of inv.lines)addLine({...line,kind:kind==="act"?"service":(line.kind||"")});syncLinked();changed()
 }
 function collect(){
  const read=k=>realRead(formNode,k),doc={party:buyer?.id||null,invoice:linked?.id||null,kind,number:documentNumber(read("number")),date:read("date"),event_date:read("event_date"),period_from:read("period_from")||null,period_to:read("period_to")||null,location:read("location"),contract:read("contract"),vat:read("vat"),seller_position:read("seller_position"),seller_name:read("seller_name"),buyer_position:read("buyer_position"),buyer_name:read("buyer_name"),seller_authority:read("seller_authority"),buyer_authority:read("buyer_authority"),lines:[]};
  if(!doc.party)throw Error("Выберите контрагента");
  if(!doc.vat)throw Error("Выберите ставку НДС");
  let total=0;
  for(const n of rows.children){
   const f=k=>realRead(n,k),lk=kind==="act"?"service":f("kind");
   if(!["goods","service"].includes(lk))throw Error("Укажите вид каждой позиции");
   total+=lineTotal(f("qty"),f("price"));
   doc.lines.push({name:f("name").trim(),unit:f("unit").trim(),qty:minor(f("qty"),3),price:minor(f("price"),2),kind:lk,code:f("code"),unit_code:f("unit_code")})
  }
  if(!doc.lines.length)throw Error("Добавьте позицию");
  if(total<1||total>999999999999)throw Error("Сумма документа вне допустимого диапазона");
  if(kind==="upd2")doc.transfer=Object.fromEntries(Object.keys(realTransferLabels).map(k=>[k,k==="received_date"?(read(k)||null):read(k)]));
  return doc
 }
 const meta=el("section",{class:"panel real-form-panel"},el("h2",{},"Документ"),el("div",{class:"real-form-grid"},
  realField("Номер (пусто — автоматически)","number",d.number??""),
  realField("Дата составления","date",d.date,"date",true),realField("Дата фактической передачи / работ","event_date",d.event_date,"date",true),field("НДС",choice("vat",vatOptions,d.vat)),
  el("div",{class:"real-buyer-field"},el("b",{},"Контрагент"),buyerLabel,buyerButton),el("div",{class:"real-invoice-field"},invoiceLabel,invoiceButton,detach),
  realField("Основание / договор","contract",d.contract||"","text",false,180),
  realField("Адрес / объект","location",d.location||"","text",false,190),realField("Период с","period_from",d.period_from,"date"),realField("Период по","period_to",d.period_to,"date")));
 const sign=el("section",{class:"panel real-form-panel"},el("h2",{},"Подписанты"),text("Укажите фактические данные. Неизвестные данные принимающей стороны можно оставить пустыми для заполнения на бумаге."),el("div",{class:"real-form-grid"},[["seller_position","Должность сдающего",90],["seller_name","ФИО сдающего",90],["seller_authority","Основание полномочий сдающего",190],["buyer_position","Должность принимающего",90],["buyer_name","ФИО принимающего",90],["buyer_authority","Основание полномочий принимающего",190]].map(([k,label,m])=>realField(label,k,d[k]||"","text",false,m))));
 const transfer=kind==="upd2"?el("section",{class:"panel real-form-panel"},el("h2",{},"Передача товара"),text("Если грузоотправитель — продавец, а грузополучатель — покупатель, подставьте их реквизиты. Дату приёмки и ответственных укажите отдельно."),el("div",{class:"real-form-choices"},button("Грузоотправитель — продавец",()=>{if(navigationAllowed())run(()=>realPrefillTransfer(s,formNode,"consignor",null,()=>buyer?.id,changed))}),button("Грузополучатель — покупатель",()=>{if(navigationAllowed())run(()=>realPrefillTransfer(s,formNode,"consignee",buyer?.id,()=>buyer?.id,changed))})),el("div",{class:"real-form-grid"},Object.entries(realTransferLabels).map(([k,label])=>realField(label,k,d.transfer?.[k]||"",k==="received_date"?"date":"text",false,190)))):null;
 formNode.append(...[meta,el("section",{class:"panel real-form-panel"},el("h2",{},"Позиции"),el("div",{class:"real-form-choices"},pick,add),rows,el("div",{class:"real-form-total"},el("span",{},"Итого"),amount)),transfer,sign,el("div",{class:"real-actions"},el("button",{type:"submit",class:"btn primary"},"Сохранить черновик"))].filter(Boolean));
 if(!realCurrent(s))return;
 open(record?.id?realTitle(record):kind==="act"?"Новый акт":"Новый УПД-2",formNode,kind==="act"?"Работы и услуги":"Первичный передаточный документ, не счёт-фактура",null,false);
 for(const l of d.lines)addLine(l);syncLinked();recalc();formNode.addEventListener("input",changed);formNode.addEventListener("change",changed);activeDirty=()=>dirty;
}
function realLookup(scope,type,choose,kind=null,restored=null){
 if(!navigationAllowed()||!realCurrent(scope))return;
 let dialog,pg=restored?.page||1,query=restored?.query||"",period=restored?.period||"",generation=0,requestedQuery=query,requestedMonth=period;
 const qtyValues=new Map(restored?.qtyValues||[]);
 const search=el("input",{type:"search",value:query,placeholder:type==="invoices"?"Номер или покупатель":"Название или код","aria-label":"Поиск",maxlength:150});
 const monthInput=type==="invoices"?el("input",{type:"month",value:period,"aria-label":"Месяц счёта (пусто — все месяцы)"}):null;
 const status=el("p",{role:"status"}),results=el("div",{class:"real-picker-results"}),pager=el("div",{class:"mini-pager"});
 async function fetchPage(p,q,wantedMonth=monthInput?.value||""){
  if(!dialog?.open||!realCurrent(scope))return;
  const stamp=++generation;requestedQuery=q;requestedMonth=wantedMonth;results.replaceChildren();pager.replaceChildren();status.textContent="Поиск…";
  const params=new URLSearchParams({page:String(p),q});
  if(type==="catalog"){params.set("active","1");if(kind==="act")params.set("kind","service")}
  if(type==="invoices"){params.set("status","all");if(wantedMonth)params.set("month",wantedMonth)}
  const data=await realFetch(scope,type+"?"+params);if(!data||!dialog.open||stamp!==generation||search.value.trim()!==q||(monthInput&&monthInput.value!==wantedMonth))return;
  pg=p;query=q;period=wantedMonth;const candidates=data.rows.filter(r=>type==="invoices"?r.status==="issued":!r.archived);
  status.textContent=candidates.length?"Найдено: "+data.count:"Нет подходящих записей.";
  results.replaceChildren(...candidates.map(r=>{
   const title=type==="invoices"?"Счёт № "+r.number+" · "+r.buyer:r.name,desc=type==="catalog"?displayMoney(r.price)+" / "+r.unit:type==="invoices"?shortDate(r.date)+" · "+displayMoney(r.total):r.details?.inn||"";
   const info=el("div",{},el("b",{},title),text(desc));
   if(type==="catalog"){
    const qInput=el("input",{type:"text",inputmode:"decimal",class:"real-picker-qty",maxlength:16,value:qtyValues.has(r.id)?qtyValues.get(r.id):"1","aria-label":"Количество "+r.name});
    qInput.addEventListener("input",()=>qtyValues.set(r.id,qInput.value));
    const pick=button("Добавить",()=>{if(!navigationAllowed()||!realCurrent(scope))return;let qty;try{qty=minor(qInput.value,3);lineTotal(qInput.value,decimal(r.price,2))}catch(e){alert(e.message);return}dialog.close();choose({...r,qty,unit_code:""})});
    return el("div",{class:"real-picker-row"},info,qInput,pick)
   }
   return el("button",{type:"button",class:"record-row",click:()=>{if(!navigationAllowed()||!realCurrent(scope))return;dialog.close();choose(r)}},info,icon("right"))
  }));
  const size=type==="invoices"?50:100;
  if(data.count>size||p>1)pager.replaceChildren(el("button",{type:"button",class:"btn soft","aria-label":"Предыдущая страница",disabled:p<=1,click:()=>run(()=>fetchPage(p-1,q))},"‹"),text("Страница "+p),el("button",{type:"button",class:"btn soft","aria-label":"Следующая страница",disabled:p*size>=data.count,click:()=>run(()=>fetchPage(p+1,q))},"›"))
 }
 const find=button("Найти",()=>run(()=>fetchPage(1,search.value.trim())));
 const invalidate=()=>{if(search.value.trim()===requestedQuery&&(!monthInput||monthInput.value===requestedMonth))return;generation++;results.replaceChildren();pager.replaceChildren();status.textContent="Нажмите «Найти»."};
 search.addEventListener("input",invalidate);monthInput?.addEventListener("input",invalidate);monthInput?.addEventListener("change",invalidate);
 search.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();find.click()}});
 dialog=modal(type==="catalog"?"Подбор номенклатуры":type==="buyers"?"Контрагент":"Выбор полного счёта",el("div",{class:"real-picker"},el("div",{class:"searchbar"},search,find),monthInput?field("Месяц счёта (пусто — все месяцы)",monthInput):null,status,results,pager));
 trackInvoiceModal(dialog,()=>{if(!dialog.open)return null;const state={query:search.value.trim(),page:search.value.trim()===query&&(!monthInput||monthInput.value===period)?pg:1,period:monthInput?.value||"",qtyValues:[...qtyValues]};return ()=>{if(!realCurrent(scope))return false;realLookup(scope,type,choose,kind,state);return true}});
 run(()=>fetchPage(pg,query))
}
