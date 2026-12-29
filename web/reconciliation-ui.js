"use strict";
// Source-only prototype: a reviewed calculation is not an issued act or a posting.
const RR_PATH="bank/reconciliation/";
const RR_UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const RR_DAY=/^\d{4}-\d{2}-\d{2}$/;
const RR_DIGEST=/^[a-f0-9]{64}$/;
class ReviewInputError extends Error{}
const rrRequire=(ok,label)=>{if(!ok)throw new ReviewInputError(label)};
function rrMoney(raw,{signed=false,max=999999999999}={}){
 const s=String(raw).trim().replace(",",".");
 rrRequire((signed?/^-?\d+(?:\.\d{1,2})?$/:/^\d+(?:\.\d{1,2})?$/).test(s),"Введите точную сумму в рублях, не более двух знаков после запятой.");
 const negative=s.startsWith("-"),[a,b=""]=(negative?s.slice(1):s).split(".");
 const n=(BigInt(a)*100n+BigInt(b.padEnd(2,"0")))*(negative?-1n:1n);
 rrRequire(n>=BigInt(signed?-max:1)&&n<=BigInt(max),"Сумма вне допустимого диапазона.");
 return Number(n);
}
function rrText(raw,label,optional=false){
 const v=String(raw??"").trim();
 rrRequire((optional||v.length>0)&&v.length<=180&&!/[\x00-\x1f]/.test(v),label+": заполните текст до 180 символов.");
 return v;
}
const rrRef=v=>v||null;
const rrScope=()=>({actor:user?.actor,id:org?.id,role:org?.role,workspace:org?.workspace_id??null});
function rrSame(s,{screen=true}={}){
 return user?.actor===s.actor&&org?.id===s.id&&org?.role===s.role&&(org?.workspace_id??null)===s.workspace&&
  canWrite()&&tab==="bank"&&(!screen||subView)&&!document.hidden&&!foregroundCheck&&!foregroundGate;
}
function rrPriorValid(scope,prior,id){
 return rrSame(scope)&&prior?.status==="review_confirmed"&&prior.id===id&&prior.evidence&&RR_UUID.test(prior.evidence.party);
}
async function rrFresh(scope,revision=null,screen=true){
 if(!await session())return false;
 if(!rrSame(scope,{screen}))throw new ApiError(409,"review_stale");
 if(revision!==null&&org.revision!==revision)throw new ApiError(409,"review_stale");
 return true;
}
function rrError(e){
 if(e instanceof ReviewInputError)return e.message;
 return ({review_stale:"Источники или доступ изменились. Подтверждение устарело; проверьте данные заново.",
  bank_coverage_gap:"Весь исходный период не покрыт банковскими выписками. Загрузите недостающие месяцы.",
  bank_account_identity_conflict:"БИК текущих реквизитов отличается от БИК сохранённого счёта. Расчёт заблокирован до проверки реквизитов.",
  bank_review_required:"Подтвердите покрытие всех банковских счетов.",
  review_required:"Подтвердите полноту всех источников.",
  opening_unconfirmed:"Начальное сальдо не подтверждено.",
  opening_baseline_conflict:"У контрагента уже принят другой исходный остаток или исходная дата. Не меняйте их автоматически.",
  unresolved_bank_operation:"Не все суммы банковских операций разобраны.",
  realization_unreviewed:"Разберите каждую реализацию.",
  realization_unconfirmed:"Черновик или неподтверждённая реализация не может считаться выполненной.",
  legacy_unreviewed:"Не все прежние движения учтены или явно сопоставлены.",
  legacy_mapping_mismatch:"Связь с прежним движением не совпадает. Проверьте сумму, дату, контрагента и договор.",
  allocation_direction:"Выберите допустимое направление операции.",
  refund_unconfirmed:"Укажите фактически подтверждённое поступление для возврата.",
  refund_exceeds_payment:"Сумма возврата превышает подтверждённое поступление.",
  review_disposition_conflict:"Ранее уже подтверждено другое основание, исходное сальдо или распределение операции. Не меняйте их автоматически; используйте прежнее подтверждение по ID.",
  review_history_limit:"Объём предыдущих подтверждений требует отдельной проверки.",
  snapshot_already_saved:"Расчёт уже сохранён. Откройте подтверждение по его ID.",
  reconciliation_limit:"Слишком большой объём для этого прототипа. Выберите меньший период после проверки исходной даты.",
  aggregate_limit:"Суммы превышают безопасный диапазон.",statement_export_limit:"Слишком много строк расчёта.",not_found:"Подтверждение или данные недоступны.",
  revision_conflict:"Данные изменились. Обновите источники.",snapshot_integrity_failed:"Не удалось подтвердить целостность сохранённого расчёта.",preview_layout_limit:"Сохранённый расчёт не помещается в печатную форму (максимум 1000 строк). Данные не изменены. Для печати сформируйте расчёт за более короткий период, сохранив исходную дату."})[e?.code]||"Не удалось подтвердить действие. Проверьте связь и данные.";
}
function rrState(inv,parties){
 return {inv,parties,openingBalance:"",openingEvidence:"",accountInventory:"",realizationEvidence:"",legacyEvidence:"",
  bank:new Map(inv.accounts.map(a=>[a.id,""])),
  real:new Map(inv.realizations.map(r=>[r.id,{disposition:"",evidence:"",legacy:""}])),
  allocations:new Map(inv.operations.map(o=>[o.id,[rrNewAllocation(o)]])),
  standalone:new Map(inv.legacy.map(m=>[m.id,""])),refreshers:[],lockedOpening:false,lockedReal:new Set(),lockedBank:new Set(),lockedStandalone:new Set()};
}
function rrMajor(n){const v=BigInt(n),a=v<0n?-v:v;return (v<0n?"-":"")+String(a/100n)+"."+String(a%100n).padStart(2,"0")}
function rrNewAllocation(o,full=true){
 return {id:crypto.randomUUID(),kind:"",party:"",amount:full&&Number.isSafeInteger(o.amount)?rrMajor(o.amount):"",evidence:"",contract:"",legacy:"",refund_against:""};
}
function rrReuse(s,prior){
 const d=prior?.evidence,i=s.inv;
 rrRequire(prior.status==="review_confirmed"&&d&&Array.isArray(d.realization_reviews)&&Array.isArray(d.allocated)&&Array.isArray(d.standalone),"Прежнее подтверждение не удалось проверить.");
 if(d.party===i.party){
  rrRequire(d.baseline===i.baseline&&Number.isSafeInteger(d.opening_balance),"Для того же контрагента сохраните прежнюю исходную дату и остаток.");
  s.openingBalance=rrMajor(d.opening_balance);s.openingEvidence=d.opening_evidence;s.lockedOpening=true;
 }
 // Another counterparty keeps its own independent opening; no transfer of balances.
 for(const r of d.realization_reviews)if(s.real.has(r.document)){s.real.set(r.document,{disposition:r.disposition,evidence:r.evidence,legacy:r.legacy||""});s.lockedReal.add(r.document)}
 const byOp=new Map();
 for(const a of d.allocated)if(s.allocations.has(a.operation)){if(!byOp.has(a.operation))byOp.set(a.operation,[]);byOp.get(a.operation).push({id:a.id,kind:a.kind,party:a.party||"",amount:rrMajor(a.value),evidence:a.evidence,contract:a.contract,legacy:a.legacy||"",refund_against:a.refund_against||""})}
 for(const [op,rows] of byOp){s.allocations.set(op,rows);s.lockedBank.add(op)}
 for(const m of d.standalone)if(s.standalone.has(m.movement)){s.standalone.set(m.movement,m.evidence);s.lockedStandalone.add(m.movement)}
 // Coverage must be confirmed again for the actual requested period.
 return s;
}
function rrBuildPayload(s){
 const i=s.inv,knownParties=new Set(s.parties.map(x=>x.id)),knownLegacy=new Map(i.legacy.map(x=>[x.id,x])),used=new Set();
 const p={party:i.party,baseline:i.baseline,from:i.from,to:i.to,source_digest:i.source_digest,opening_balance:rrMoney(s.openingBalance,{signed:true,max:10**15}),
  opening_evidence:rrText(s.openingEvidence,"Подтверждение исходного остатка"),account_inventory_evidence:rrText(s.accountInventory,"Полнота списка счетов"),
  realization_evidence:rrText(s.realizationEvidence,"Полнота реализации"),legacy_evidence:rrText(s.legacyEvidence,"Полнота прежних движений"),
  bank_evidence:[],realization_reviews:[],allocated:[],standalone:[]};
 function link(id,expected){
  if(!id)return null;
  const m=knownLegacy.get(id);
  rrRequire(m&&!used.has(id)&&m.kind===expected.kind&&m.party===expected.party&&m.date===expected.date&&m.value===expected.value&&m.contract===expected.contract&&(!("invoice" in expected)||m.invoice===expected.invoice),"Проверьте связь с прежним движением: она должна быть точной и единственной.");
  used.add(id);return id;
 }
 for(const a of i.accounts)p.bank_evidence.push({account:a.id,evidence:rrText(s.bank.get(a.id),"Подтверждение счёта •••• "+a.account.slice(-4))});
 for(const r of i.realizations){
  const v=s.real.get(r.id);rrRequire(v&&["actual","not_actual"].includes(v.disposition),"Укажите решение по каждой реализации.");
  const actual=v.disposition==="actual";
  rrRequire(!actual||r.status==="prepared"&&r.demo===false&&i.baseline<=r.event_date&&r.event_date<=i.to&&Number.isSafeInteger(r.total)&&r.total>0,"Фактической реализацией может быть только подтверждённая подготовленная запись в исходном периоде.");
  p.realization_reviews.push({document:r.id,disposition:v.disposition,evidence:rrText(v.evidence,"Подтверждение реализации"),legacy:actual?link(v.legacy,{kind:"sale",party:r.party,date:r.event_date,value:r.total,contract:r.contract||"",invoice:r.invoice}):null});
 }
 const payments=new Map(),refunds=[],allocationIds=new Set();
 for(const o of i.operations){
  const rows=s.allocations.get(o.id)||[];let sum=0n;rrRequire(rows.length>0,"Разберите каждую банковскую операцию.");
  for(const a of rows){
   rrRequire(RR_UUID.test(a.id)&&!allocationIds.has(a.id)&&["pay","refund","excluded"].includes(a.kind),"Укажите решение по каждой части операции без повторов.");allocationIds.add(a.id);
   const value=rrMoney(a.amount);sum+=BigInt(value);
   const excluded=a.kind==="excluded";
   rrRequire(excluded||knownParties.has(a.party),"Выберите контрагента для поступления или возврата.");
   rrRequire(excluded||a.kind==="pay"&&o.direction==="in"||a.kind==="refund"&&o.direction==="out","Проверьте направление банковской операции.");
   // Previously confirmed exclusion may include an explicit contract note. Preserve its exact decision; new exclusions have blank contract.
   const contract=excluded&&!s.lockedBank.has(o.id)?"":rrText(a.contract,"Договор",true),legacy=excluded?null:link(a.legacy,{kind:a.kind,party:a.party,date:o.date,value,contract});
   const item={id:a.id,operation:o.id,party:excluded?null:a.party,kind:a.kind,value,evidence:rrText(a.evidence,"Основание банковской операции"),contract,legacy,refund_against:a.kind==="refund"?rrRef(a.refund_against):null};
   if(a.kind==="pay"){rrRequire(!payments.has(a.id),"Повтор идентификатора распределения.");payments.set(a.id,{item,date:o.date,remaining:value})}
   if(a.kind==="refund")refunds.push({item,date:o.date});
   p.allocated.push(item);
  }
  rrRequire(Number.isSafeInteger(o.amount)&&sum===BigInt(o.amount),"Сумма частей должна точно совпадать с банковской операцией № "+o.number+".");
 }
 for(const r of refunds){
  const original=payments.get(r.item.refund_against);
  rrRequire(original&&original.date<=r.date&&original.item.party===r.item.party&&original.item.contract===r.item.contract,"Выберите подтверждённое исходное поступление для возврата.");
  original.remaining-=r.item.value;rrRequire(original.remaining>=0,"Возврат превышает исходное поступление.");
 }
 for(const m of i.legacy){
  const evidence=String(s.standalone.get(m.id)||"").trim();
  if(used.has(m.id)){rrRequire(!evidence,"Прежнее движение нельзя одновременно связать и учесть отдельно.");continue}
  p.standalone.push({movement:m.id,evidence:rrText(evidence,"Подтверждение отдельного прежнего движения")});
 }
 rrRequire(p.allocated.length<=1500,"Слишком много частей операций для прототипа.");
 return p;
}
const rrPartyName=(s,id)=>s.parties.find(p=>p.id===id)?.name||"Контрагент (не найден в списке)";
const rrPartyOptions=s=>[["","Выберите контрагента"],...s.parties.map(p=>[p.id,p.name+(p.archived?" (архив)":"")])];
function rrField(label,value,onChange,{max=180,type="text",placeholder=""}={}){
 const n=el("input",{type,value:value??"",maxlength:String(max),placeholder});
 n.addEventListener("input",()=>onChange(n.value));return field(label,n);
}
function rrSelect(label,opts,value,onChange){
 const n=choice("review-choice",opts,value);n.addEventListener("change",()=>onChange(n.value));return field(label,n);
}
function rrPaged(title,items,renderRow){
 let page=0;const limit=15,body=el("div",{class:"rr-page-body"}),controls=el("div",{class:"bank-pagination"});
 const root=el("details",{class:"panel rr-section"},el("summary",{},title+" · "+items.length),body,controls);
 function render(){
  const rows=items.slice(page*limit,(page+1)*limit);
  body.replaceChildren(...(rows.length?rows.map(renderRow):[text("Нет записей.")]));
  const prev=button("Предыдущие",()=>{page--;render()}),next=button("Следующие",()=>{page++;render()});
  prev.disabled=page===0;next.disabled=(page+1)*limit>=items.length;
  controls.replaceChildren(prev,el("span",{class:"bank-page-count"},items.length?(page*limit+1)+"–"+Math.min((page+1)*limit,items.length)+" из "+items.length:"0"),next);
 }
 root.addEventListener("toggle",()=>{if(root.open&&!body.childNodes.length)render()});return root;
}
function rrRefresh(s){s.refreshers=s.refreshers.filter(f=>f.node.isConnected);for(const r of s.refreshers)r.fn()}
function rrDynamicChoice(s,label,initial,getOptions,onChange){
 const select=choice("review-link",[],initial);let value=initial||"";
 function update(){
  const opts=getOptions(),available=opts.some(([k])=>k===value);
  if(!available&&value){value="";onChange("")}
  select.replaceChildren(...opts.map(([k,v])=>el("option",{value:k},v)));select.value=value;
 }
 select.addEventListener("change",()=>{value=select.value;onChange(value);rrRefresh(s)});
 s.refreshers.push({node:select,fn:update});update();
 return field(label,select);
}
const rrLegacyOpts=(s,f)=>[["","Нет связи с прежним движением"],...s.inv.legacy.filter(f).map(m=>[m.id,shortDate(m.date)+" · "+m.kind+" · "+bankAmount(m.value)+" · "+(m.reference||"Без примечания")])];
function rrRealCard(s,r){
 const v=s.real.get(r.id),actualAllowed=r.status==="prepared"&&r.demo===false&&s.inv.baseline<=r.event_date&&r.event_date<=s.inv.to;
 const controls=el("div",{class:"rr-card-controls"});
 if(s.lockedReal.has(r.id))return el("article",{class:"rr-source-card"},el("b",{},r.reference+" · "+bankAmount(r.total)),text(shortDate(r.event_date)+" · "+rrPartyName(s,r.party)),el("span",{class:"mini-chip green"},"Ранее подтверждено · "+(v.disposition==="actual"?"Фактическая реализация":"Не фактическая реализация")),text(v.evidence),text(v.legacy?"Прежнее движение связано":"Без прежнего движения"));
 const card=el("article",{class:"rr-source-card"},el("div",{class:"rr-source-head"},el("b",{},r.reference),el("b",{},bankAmount(r.total))),
  text(shortDate(r.event_date)+" · "+rrPartyName(s,r.party)+" · "+(r.status==="prepared"?"Подготовлен":"Черновик")),
  rrSelect("Факт реализации",[["","Выберите решение"],...(actualAllowed?[["actual","Поставка / работа выполнена"]]:[]),["not_actual","Не является фактической реализацией"]],v.disposition,x=>{v.disposition=x;if(x!=="actual")v.legacy="";paint();rrRefresh(s)}),
  rrField("Основание подтверждения",v.evidence,x=>v.evidence=x,{placeholder:"Документ или проверенный факт"}),controls);
 function paint(){controls.replaceChildren(...(v.disposition==="actual"?[rrDynamicChoice(s,"Связать с прежней реализацией (если она уже учтена)",v.legacy,()=>rrLegacyOpts(s,m=>m.kind==="sale"&&m.party===r.party&&m.date===r.event_date&&m.value===r.total&&m.contract===(r.contract||"")&&m.invoice===r.invoice),x=>v.legacy=x)]:[]))}
 paint();return card;
}
function rrAllocationCard(s,o,a,canRemove,remove){
 const middle=el("div",{class:"rr-card-controls"});
 function payCandidates(){
  const opts=[["","Выберите исходное поступление"]];
  for(const op of s.inv.operations){
   if(op.date>o.date||op.direction!=="in")continue;
   for(const p of s.allocations.get(op.id)||[])if(p.kind==="pay"&&p.party===a.party&&p.contract===a.contract)opts.push([p.id,shortDate(op.date)+" · № "+op.number+" · "+(p.amount||"—")+" ₽"]);
  }return opts;
 }
 const whole=el("section",{class:"rr-allocation"},el("div",{class:"rr-allocation-head"},el("b",{},"Распределение суммы"),canRemove?button("Удалить часть",remove):null),
  el("div",{class:"rr-grid"},rrField("Сумма, ₽",a.amount,x=>{a.amount=x;rrRefresh(s)},{max:19}),
   rrSelect("Решение",[["","Выберите решение"],[o.direction==="in"?"pay":"refund",o.direction==="in"?"Оплата контрагента":"Возврат контрагенту"],["excluded","Не относится к сверкам контрагентов"]],a.kind,x=>{a.kind=x;a.party="";a.legacy="";a.refund_against="";a.contract="";paint();rrRefresh(s)})),
  rrField("Основание решения",a.evidence,x=>a.evidence=x,{placeholder:"Назначение или документ, проверенные вручную"}),middle);
 function paint(){
  middle.replaceChildren();
  if(a.kind!=="pay"&&a.kind!=="refund")return;
  middle.append(rrSelect("Контрагент",rrPartyOptions(s),a.party,x=>{a.party=x;rrRefresh(s)}),
   rrField("Договор (если есть)",a.contract,x=>{a.contract=x;rrRefresh(s)}),
   rrDynamicChoice(s,"Связать с прежним движением (если уже учтено)",a.legacy,()=>{
    let n;try{n=rrMoney(a.amount)}catch{return [["","Нет связи с прежним движением"]]}
    return rrLegacyOpts(s,m=>m.kind===a.kind&&m.party===a.party&&m.date===o.date&&m.value===n&&m.contract===a.contract);
   },x=>a.legacy=x));
  if(a.kind==="refund")middle.append(rrDynamicChoice(s,"Исходное поступление для возврата",a.refund_against,payCandidates,x=>a.refund_against=x));
 }
 paint();return whole;
}
function rrBankCard(s,o){
 const rows=s.allocations.get(o.id),peer=o.direction==="in"?o.payer:o.receiver;
 const content=el("div",{class:"rr-allocations"});
 if(s.lockedBank.has(o.id))return el("article",{class:"rr-source-card"},el("b",{},shortDate(o.date)+" · № "+o.number+" · "+bankAmount(o.amount)),text(peer?.name||"Контрагент банка"),text(o.purpose||""),el("span",{class:"mini-chip green"},"Ранее подтверждено"),rows.map(a=>el("div",{class:"rr-locked-row"},el("b",{},({pay:"Оплата",refund:"Возврат",excluded:"Не относится"})[a.kind]+" · "+a.amount+" ₽"),a.party?text(rrPartyName(s,a.party)):null,text(a.evidence),a.legacy?text("Прежнее движение связано"):null,a.refund_against?text("Исходное поступление связано"):null)));
 const card=el("article",{class:"rr-source-card"},el("div",{class:"rr-source-head"},el("b",{},shortDate(o.date)+" · № "+o.number),el("b",{class:o.direction==="in"?"bank-sum in":"bank-sum"},bankAmount(o.amount,o.direction==="in"?"+":"−"))),
  text((peer?.name||"Контрагент банка")+(peer?.inn?" · ИНН "+peer.inn:"")),text(o.purpose||"Назначение не указано"),content,
  button("Добавить часть",()=>{rows.push(rrNewAllocation(o,false));paint();rrRefresh(s)}));
 function paint(){content.replaceChildren(...rows.map((a,index)=>rrAllocationCard(s,o,a,rows.length>1,()=>{rows.splice(index,1);paint();rrRefresh(s)})))}
 paint();return card;
}
function rrLegacyCard(s,m){
 const linked=el("p",{class:"rr-linked"});
 if(s.lockedStandalone.has(m.id))return el("article",{class:"rr-source-card"},el("b",{},m.kind+" · "+shortDate(m.date)+" · "+bankAmount(m.value)),text(rrPartyName(s,m.party)),el("span",{class:"mini-chip green"},"Ранее подтверждено отдельно"),text(s.standalone.get(m.id)));
 function refresh(){
  const used=[...s.real.values()].some(v=>v.disposition==="actual"&&v.legacy===m.id)||[...s.allocations.values()].flat().some(a=>(a.kind==="pay"||a.kind==="refund")&&a.legacy===m.id);
  linked.textContent=used?"Связано вручную. Не заполняйте отдельное основание.":"Нет связи. Подтвердите отдельно только реальное небанковское движение.";
 }
 s.refreshers.push({node:linked,fn:refresh});refresh();
 return el("article",{class:"rr-source-card"},el("div",{class:"rr-source-head"},el("b",{},m.kind+" · "+shortDate(m.date)),el("b",{},bankAmount(m.value))),
  text(rrPartyName(s,m.party)+" · "+(m.reference||"Без примечания")),linked,
  rrField("Основание отдельного прежнего движения",s.standalone.get(m.id),x=>s.standalone.set(m.id,x)));
}
async function rrParties(scope,revision){
 const rows=[];let total=null;
 for(let page=1;page<=10;page++){
  const p=await api("orgs/"+scope.id+"/buyers?page="+page,"GET",null,null,scope.actor);
  rrRequire(p.revision===revision&&Array.isArray(p.rows)&&Number.isSafeInteger(p.count),"Список контрагентов изменился. Обновите данные.");
  if(total===null)total=p.count;
  rrRequire(total===p.count&&total<=1000,"Список контрагентов слишком большой для прототипа.");
  rows.push(...p.rows.map(({id,name,archived})=>({id,name,archived})));
  if(rows.length>=total)break;
 }
 rrRequire(rows.length===total&&new Set(rows.map(r=>r.id)).size===rows.length,"Не удалось получить полный список контрагентов.");
 return rows;
}
function startBankReview(){
 if(!navigationAllowed()||!canWrite()||tab!=="bank")return;
 const scope=rrScope();
 return run(async()=>{
  if(!await rrFresh(scope,null,false))return;
  const parties=await rrParties(scope,org.revision);if(!rrSame(scope,{screen:false}))return;
  rrChoose(scope,parties);
 })
}
function rrChoose(scope,parties){
 const party=choice("party",[["","Выберите контрагента"],...parties.map(p=>[p.id,p.name+(p.archived?" (архив)":"")])],"");
 const baseline=input("baseline","","date"),from=input("from",bankFilters?.from||dateNow(),"date"),to=input("to",bankFilters?.to||dateNow(),"date");
 const ref=el("input",{placeholder:"UUID подтверждения или расчёта",maxlength:36,"aria-label":"ID сохранённого подтверждения или расчёта"}),previous=el("input",{placeholder:"Необязательно: ID прошлого подтверждения",maxlength:36,"aria-label":"ID предыдущего подтверждения"});
 const status=el("p",{role:"status",class:"bank-import-status"});
 async function inventory(){
  try{
   rrRequire(parties.some(p=>p.id===party.value)&&RR_DAY.test(baseline.value)&&RR_DAY.test(from.value)&&RR_DAY.test(to.value)&&baseline.value<=from.value&&from.value<=to.value,"Выберите контрагента, исходную дату и корректный период.");
   if(!await rrFresh(scope))return;
   let prior=null;
   if(previous.value.trim()){
    rrRequire(RR_UUID.test(previous.value.trim()),"Введите верный ID предыдущего подтверждения.");
    prior=await api("orgs/"+scope.id+"/"+RR_PATH+"review/"+previous.value.trim().toLowerCase(),"GET",null,null,scope.actor);
    rrRequire(rrPriorValid(scope,prior,previous.value.trim().toLowerCase()),"Прежнее подтверждение не удалось проверить.");
    const sameParty=prior.evidence.party===party.value;
    rrRequire(!sameParty||prior.evidence.baseline===baseline.value,"Для того же контрагента сохраните прежнюю исходную дату.");
    if(!window.confirm(sameParty?"Использовать прежние решения и исходное сальдо этого контрагента без изменения? Новые строки и полноту источников проверьте заново.":"Использовать подтверждённые решения организации без изменения? Исходное сальдо другого контрагента не будет перенесено; введите собственное."))return;
   }
   const q=new URLSearchParams({party:party.value,baseline:baseline.value,from:from.value,to:to.value});
   const inv=await api("orgs/"+scope.id+"/"+RR_PATH+"inventory?"+q,"GET",null,null,scope.actor);
   rrRequire(rrSame(scope)&&inv.revision===org.revision&&inv.party===party.value&&inv.baseline===baseline.value&&inv.from===from.value&&inv.to===to.value&&RR_DIGEST.test(inv.source_digest)&&["accounts","operations","realizations","legacy"].every(k=>Array.isArray(inv[k])),"Инвентаризация изменилась. Повторите.");
   const freshParties=await rrParties(scope,inv.revision);
   if(!rrSame(scope)||org.revision!==inv.revision)throw new ApiError(409,"review_stale");
   const state=rrState(inv,freshParties);rrEditor(scope,prior?rrReuse(state,prior):state);
  }catch(e){if(e.status===401)throw e;status.textContent=rrError(e)}
 }
 async function recover(kind){
  try{
   rrRequire(RR_UUID.test(ref.value.trim()),"Введите точный ID из сохранённого подтверждения.");
   if(!await rrFresh(scope))return;
   if(kind==="review")await rrReadReview(scope,ref.value.trim().toLowerCase());else await rrReadSnapshot(scope,ref.value.trim().toLowerCase());
  }catch(e){if(e.status===401)throw e;status.textContent=rrError(e)}
 }
 open("Подготовить расчёт сверки",el("div",{class:"rr-layout"},panel(el("h2",{},"Контрагент и период"),field("Контрагент",party),
  field("Исходная дата остатка",baseline),text("Указывайте первоначальную дату принятого сальдо. При следующем расчёте для этого контрагента сохраняйте ту же исходную дату и то же сальдо; начало отчётного периода может отличаться."),
  el("div",{class:"rr-grid"},field("Период с",from),field("Период по",to)),field("Повторный расчёт: ID предыдущего подтверждения",previous),text("Если ранее подтверждали эти операции, укажите ID подтверждения. Прежние решения будут только для чтения. Исходное сальдо переносится только для того же контрагента и той же исходной даты; новые записи проверяются отдельно."),el("div",{class:"bank-warning"},text("Будут проверены все счета, реализация и прежние движения организации, а не только выбранный банковский счёт.")),
  button("Загрузить источники",()=>run(inventory),true),status),
  panel(el("h2",{},"Открыть сохранённое"),text("В прототипе нет списка прежних подтверждений. Введите ID из результата."),field("ID",ref),el("div",{class:"rr-actions"},button("Открыть подтверждение",()=>run(()=>recover("review"))),button("Открыть расчёт",()=>run(()=>recover("snapshot")))))),"Сначала проверка источников. Не создаёт бухгалтерских проводок и юридического акта.");
}
function rrEditor(scope,s){
 const inv=s.inv,status=el("p",{role:"status",class:"bank-import-status"}),confirmButton=button("Подтвердить решения",()=>run(confirm),true);
 let pending=null,finished=false,dirty=false,lockedControls=[];
 const sections=el("div",{class:"rr-layout"},panel(el("h2",{},"Исходный остаток и полнота"),text(rrPartyName(s,inv.party)+" · "+shortDate(inv.from)+" — "+shortDate(inv.to)),text("Исходная дата: "+shortDate(inv.baseline)+"; это не начало отчётного периода."),
  ...(s.lockedOpening?[el("div",{class:"rr-locked-row"},el("b",{},"Ранее подтверждённое исходное сальдо · "+s.openingBalance+" ₽"),text(s.openingEvidence))]:[
   rrField("Подтверждённое исходное сальдо, ₽",s.openingBalance,x=>s.openingBalance=x,{max:19,placeholder:"0,00, если подтверждено нулевое"}),
   rrField("Основание исходного сальдо",s.openingEvidence,x=>s.openingEvidence=x)]),
  rrField("Подтверждение полного списка банковских счетов",s.accountInventory,x=>s.accountInventory=x),
  rrField("Подтверждение полноты реализации",s.realizationEvidence,x=>s.realizationEvidence=x),
  rrField("Подтверждение полноты прежних движений",s.legacyEvidence,x=>s.legacyEvidence=x)),
  panel(el("h2",{},"Покрытие выписками"),text("Инвентаризация доступна после серверной проверки непрерывности выписок. Подтвердите полноту каждого счёта самостоятельно."),inv.accounts.map(a=>rrField("Основание · "+bankMasked(a),s.bank.get(a.id),x=>s.bank.set(a.id,x)))),
  rrPaged("Реализация: подтвердить фактическое выполнение",inv.realizations,r=>rrRealCard(s,r)),
  rrPaged("Банк: разобрать каждую операцию",inv.operations,o=>rrBankCard(s,o)),
  rrPaged("Прежние движения: сопоставить или подтвердить отдельно",inv.legacy,m=>rrLegacyCard(s,m)));
 const tail=panel(el("div",{class:"bank-warning"},el("b",{},"Требуется проверка всех источников"),text("Суммы расчёта появятся только после сохранения подтверждённых решений. Никаких автоматических платежей, списаний или юридических актов.")),
  confirmButton,status);
 function lockReview(){sections.inert=true;lockedControls=[...sections.querySelectorAll("button,input,textarea,select")].map(n=>[n,n.dataset.busy!=="1"]);for(const [n] of lockedControls){n.disabled=true;delete n.dataset.busy}}
 async function confirm(){
  try{
   if(!pending){
    const payload=rrBuildPayload(s);
    rrRequire(new TextEncoder().encode(JSON.stringify({...payload,expected_revision:inv.revision})).length<=131072,"Объём подтверждения превышает предел прототипа. Нужен отдельный поэтапный процесс проверки; не исключайте операции ради размера.");
    if(!window.confirm("Подтвердить все введённые решения? Они сохранятся отдельно и не изменят бухгалтерские проводки."))return;
    if(!await rrFresh(scope,inv.revision))return;
    pending={key:crypto.randomUUID(),body:{...payload,expected_revision:inv.revision}};
    lockReview();confirmButton.textContent="Повторить подтверждение";
   }else if(!await rrFresh(scope))return;
   const r=await api("orgs/"+scope.id+"/"+RR_PATH+"review","POST",pending.body,pending.key,scope.actor,30000);
   if(!rrSame(scope))return;
   rrRequire(r.status==="review_confirmed"&&RR_UUID.test(r.id)&&RR_DIGEST.test(r.snapshot_digest)&&Number.isSafeInteger(r.revision),"Ответ подтверждения не проверен. Не создавайте новое решение.");
   finished=true;org.revision=r.revision;pending=null;
   rrConfirmed(scope,{id:r.id,snapshot_digest:r.snapshot_digest,ready_revision:r.revision,revision:r.revision,stale:null,snapshot:null,evidence:{party:inv.party,baseline:inv.baseline,from:inv.from,to:inv.to}},true);
  }catch(e){
   if(e.status===401)throw e;
   // On a definitive API rejection the same unsaved form may be corrected.
   if(pending&&e.status>=400&&e.status<500&&e.status!==408&&e.code!=="invalid_response"){
    pending=null;sections.inert=false;for(const [n,wasDisabled] of lockedControls)n.disabled=wasDisabled;lockedControls=[];
    confirmButton.textContent="Подтвердить решения";
   }
   status.textContent=pending?"Результат не подтверждён. Не создавайте новый расчёт. Повторите тот же запрос.":rrError(e);
  }
 }
 open("Проверка источников",el("div",{class:"rr-layout"},sections,tail),"Вручную разберите источники всей организации.",null,false);
 sections.addEventListener("input",()=>dirty=true);sections.addEventListener("change",()=>dirty=true);activeDirty=()=>!finished&&(dirty||!!pending);
}
async function rrReadReview(scope,id){
 const r=await api("orgs/"+scope.id+"/"+RR_PATH+"review/"+encodeURIComponent(id),"GET",null,null,scope.actor);
 rrRequire(rrSame(scope)&&r.id===id&&r.status==="review_confirmed"&&RR_DIGEST.test(r.snapshot_digest)&&Number.isSafeInteger(r.ready_revision)&&Number.isSafeInteger(r.revision),"Подтверждение не удалось проверить.");
 if(r.snapshot){rrRequire(RR_UUID.test(r.snapshot),"Неверный ID расчёта.");await rrReadSnapshot(scope,r.snapshot,{review:r.id,digest:r.snapshot_digest});return}
 rrConfirmed(scope,r,false);
}
function rrConfirmed(scope,r,needsReadback){
 const status=el("p",{role:"status",class:"bank-import-status"});
 let pending=null,savedId=null;
 const buttonSave=button("Сохранить расчёт",()=>run(save),true),buttonRefresh=button("Проверить подтверждение",()=>run(async()=>{try{if(await rrFresh(scope))await rrReadReview(scope,r.id)}catch(e){if(e.status===401)throw e;status.textContent=rrError(e)}}));
 buttonSave.disabled=needsReadback||r.stale!==false||r.ready_revision!==r.revision;
 async function save(){
  try{
   if(savedId){if(await rrFresh(scope))await rrReadSnapshot(scope,savedId,{review:r.id,digest:r.snapshot_digest});return}
   if(!pending){
    if(!await rrFresh(scope,r.ready_revision))return;
    pending={key:crypto.randomUUID(),body:{review:r.id,snapshot_digest:r.snapshot_digest,expected_revision:r.ready_revision}};
    buttonRefresh.disabled=true;delete buttonRefresh.dataset.busy;
    buttonSave.textContent="Повторить сохранение";
   }else if(!await rrFresh(scope))return;
   const result=await api("orgs/"+scope.id+"/"+RR_PATH+"snapshot","POST",pending.body,pending.key,scope.actor,30000);
   if(!rrSame(scope))return;
   rrRequire(result.status==="calculation_saved"&&RR_UUID.test(result.id)&&result.review===r.id&&result.snapshot_digest===r.snapshot_digest&&Number.isSafeInteger(result.revision),"Ответ сохранения не подтверждён.");
   org.revision=result.revision;savedId=result.id;pending=null;buttonSave.textContent="Открыть сохранённый расчёт";
   await rrReadSnapshot(scope,savedId,{review:r.id,digest:r.snapshot_digest});
  }catch(e){
   if(e.status===401)throw e;
   if(pending&&e.status>=400&&e.status<500&&e.status!==408&&e.code!=="invalid_response"){pending=null;buttonRefresh.disabled=false;buttonSave.textContent="Сохранить расчёт";if(e.code==="review_stale"||e.code==="revision_conflict"){buttonSave.disabled=true;delete buttonSave.dataset.busy}}
   status.textContent=savedId?"Расчёт сохранён. Нажмите «Открыть сохранённый расчёт» для проверки.":pending?"Ответ потерян. Повторите тот же запрос, не создавая новый расчёт.":rrError(e);
  }
 }
 open("Решения подтверждены",panel(text("ID подтверждения: "+r.id),text("Исходный период "+shortDate(r.evidence?.baseline)+"; отчётный период "+shortDate(r.evidence?.from)+" — "+shortDate(r.evidence?.to)),
  el("div",{class:"bank-warning"},text(needsReadback?"Сначала проверьте сохранённое подтверждение на сервере.":r.stale?"Подтверждение устарело; сохранение расчёта недоступно.":"Подтверждение проверено. Отдельно сохраните расчёт.")),
  el("div",{class:"rr-actions"},buttonRefresh,buttonSave),status),"Решения сохранены; расчёт ещё не юридический акт.",null,false);
 activeDirty=()=>!!pending;
}
function rrSourceReference(row){
 const id=String(row.id||""),ref=row.reference||"";
 if(id.startsWith("bank:"))return "Банковская операция"+(row.contract?" · "+row.contract:"");
 if(id.startsWith("realization:")){
  const m=/^(act|upd2)(?: ([1-9][0-9]{0,7}))?$/.exec(ref);
  if(m)return (m[1]==="act"?"Акт":"УПД")+(m[2]?" № "+m[2]:"")+(row.contract?" · "+row.contract:"");
 }
 return ref||row.contract||"";
}
function rrSnapshotValid(r,id,scope,expected=null){
 const d=r?.data;
 const sums={sale:1,pay:-1,refund:1,debit:1,credit:-1,back:-1};
 const valid= r?.id===id&&r.status==="calculation_saved"&&RR_UUID.test(r.review)&&RR_DIGEST.test(r.snapshot_digest)&&d?.status==="calculation_saved"&&d.organization===scope.id&&d.snapshot_digest===r.snapshot_digest&&
 ["start","debit","credit","end","count"].every(k=>Number.isSafeInteger(d[k]))&&d.debit>=0&&d.credit>=0&&d.count>=0&&
 Array.isArray(d.rows)&&d.rows.length===d.count&&d.rows.every(x=>Number.isSafeInteger(x.value)&&x.value>0&&["sale","pay","refund","debit","credit","back"].includes(x.kind))&&
 BigInt(d.start)+BigInt(d.debit)-BigInt(d.credit)===BigInt(d.end)&&(!expected||expected.review===r.review&&expected.digest===r.snapshot_digest);
 if(!valid)return false;
 return d.rows.reduce((n,x)=>n+(sums[x.kind]>0?BigInt(x.value):0n),0n)===BigInt(d.debit)&&d.rows.reduce((n,x)=>n+(sums[x.kind]<0?BigInt(x.value):0n),0n)===BigInt(d.credit);
}
const RR_PREVIEW_LABEL="Предварительный расчёт PDF";
const RR_PREVIEW_NOTICE="НЕ АКТ · НЕ ПОДПИСАН";
function rrCanPreview(scope,record,view=null){
 return !!(record&&RR_UUID.test(record.id)&&rrSame(scope)&&(!view||view.isConnected)&&rrSnapshotValid(record,record.id,scope,{review:record.review,digest:record.snapshot_digest}));
}
function rrPreviewAction(scope,record,view){
 if(!rrCanPreview(scope,record))return null;
 return button(RR_PREVIEW_LABEL,()=>{
  if(navigationAllowed()&&rrCanPreview(scope,record,view))return run(()=>rrDownloadPreview(scope,record,view));
 },true);
}
async function rrDownloadPreview(scope,record,view){
 const current=()=>rrCanPreview(scope,record,view);
 if(!current())return;
 try{
  if(!await rrFresh(scope)||!current())return;
  const route=RR_PATH+"snapshot/"+encodeURIComponent(record.id);
  // Frozen calculations are independent of later unrelated organization revisions.
  // Read back exact authorized identity/digest before asking for the same preview.
  const verified=await api("orgs/"+scope.id+"/"+route,"GET",null,null,scope.actor);
  if(!current()||!rrSnapshotValid(verified,record.id,scope,{review:record.review,digest:record.snapshot_digest}))throw new ApiError(409,"snapshot_integrity_failed");
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
  let blob;
  try{
   const r=await fetch("/api/v1/orgs/"+scope.id+"/"+route+"/preview.pdf",{method:"GET",headers:{Accept:"application/pdf","X-Mini-Actor":scope.actor},credentials:"same-origin",cache:"no-store",redirect:"error",signal:controller.signal});
   if(!r.ok){let d;try{d=await r.json()}catch{}throw new ApiError(r.status,d?.error||"pdf_failed")}
   if(r.headers.get("Content-Type")?.split(";")[0]!=="application/pdf")throw Error("Неверный формат PDF");
   const length=r.headers.get("Content-Length");
   if(length&&(!/^\d+$/.test(length)||Number(length)>20*1024*1024))throw new ApiError(409,"preview_layout_limit");
   blob=await r.blob();
   if(blob.size<5||blob.size>20*1024*1024||await blob.slice(0,5).text()!=="%PDF-")throw Error("Неверный PDF");
  }finally{clearTimeout(timer)}
  if(!current()||!await rrFresh(scope)||!current())return;
  const objectUrl=URL.createObjectURL(blob),link=el("a",{href:objectUrl,download:"predvaritelnyy-raschet-sverki.pdf"});
  try{document.body.append(link);link.click()}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(objectUrl),30000)}
  alert("Предварительный PDF подготовлен. "+RR_PREVIEW_NOTICE+".");
 }catch(e){if(e.status===401)throw e;if(current())alert(rrError(e))}
}
async function rrReadSnapshot(scope,id,expected=null){
 const r=await api("orgs/"+scope.id+"/"+RR_PATH+"snapshot/"+encodeURIComponent(id),"GET",null,null,scope.actor);
 rrRequire(rrSame(scope)&&rrSnapshotValid(r,id,scope,expected),"Целостность сохранённого расчёта не подтверждена.");
 const d=r.data,sign={sale:1,pay:-1,refund:1,debit:1,credit:-1,back:-1};
 const kinds={sale:"Реализация",pay:"Оплата",refund:"Возврат",debit:"Дебет",credit:"Кредит",back:"Возврат"};
 const view=el("div",{class:"rr-layout"},panel(el("h2",{},d.buyer),text(shortDate(d.from)+" — "+shortDate(d.to)),text("ID расчёта: "+r.id)),
  el("div",{class:"bank-metrics rr-totals"},[["Начальное сальдо",d.start],["Дебет",d.debit],["Кредит",d.credit],["Конечное сальдо",d.end]].map(([label,v])=>el("div",{class:"bank-metric"},el("span",{},label),el("strong",{},bankAmount(v))))),
  panel(el("h2",{},"Документы расчёта"),el("div",{class:"rr-read-table"},d.rows.map(row=>el("div",{class:"rr-read-row"},el("span",{},shortDate(row.date)),el("div",{},el("b",{},kinds[row.kind]),text(rrSourceReference(row))),el("b",{},sign[row.kind]>0?bankAmount(row.value):"—"),el("b",{},sign[row.kind]<0?bankAmount(row.value):"—"))))),
  el("div",{class:"bank-warning"},el("b",{},RR_PREVIEW_NOTICE),text("PDF является только предварительным расчётом. Юридический акт, подписи и проводки не создаются. Существующие акты сверки остаются без изменений.")));
 const action=rrPreviewAction(scope,r,view);
 if(action)view.append(panel(el("h2",{},"Предварительный расчёт"),text("PDF будет сформирован из неизменных сохранённых данных с предупреждением на каждой странице."),action));
 open("Сохранённый расчёт сверки",view,"Сохранённые данные неизменны.",null,false);
}
