"use strict";
// Bank evidence screens. Account selection and file bytes stay only in this page's memory.
let bankFilters=null;
function resetBank(){bankFilters=null}
function bankScope(){
 return {actor:user?.actor,id:org?.id,role:org?.role,workspace:org?.workspace_id??null,revision:org?.revision,account:bankFilters?.account};
}
function bankSame(s,{revision=true}={}){
 return user?.actor===s.actor&&org?.id===s.id&&org?.role===s.role&&(org?.workspace_id??null)===s.workspace&&
  (!revision||org?.revision===s.revision)&&bankFilters?.account===s.account&&tab==="bank"&&!document.hidden&&!foregroundCheck&&!foregroundGate;
}
function bankState(){
 const key=JSON.stringify([user?.actor,org?.id,org?.role,org?.workspace_id??null]);
 if(!bankFilters||bankFilters.key!==key){const today=dateNow();bankFilters={key,account:"",from:today.slice(0,7)+"-01",to:today,offset:0,limit:100,filter:"all",query:""}}
 return bankFilters;
}
function bankChange(patch){
 if(!navigationAllowed())return;
 Object.assign(bankState(),patch);
 return run(load);
}
function bankError(e){
 return ({bank_account_required:"Выберите расчётный счёт.",bank_unsupported_account:"Счёт выписки не совпадает с настроенными реквизитами организации.",
 bank_invalid_format:"Не удалось прочитать выписку. Нужен TXT 1C ClientBankExchange 1.03.",
 bank_unsupported_encoding:"Кодировка выписки не поддерживается. Используйте Windows-1251 или UTF-8 с BOM.",
 bank_missing_posting_date:"В выписке отсутствует дата списания или поступления.",
 bank_balance_mismatch:"Остатки и суммы операций не сходятся. Выписка не загружена.",
 bank_overlap_conflict:"Пересекающиеся выписки отличаются по операциям или остаткам. Новые данные не записаны.",
 bank_preview_expired:"Проверка устарела. Проверьте тот же файл снова.",
 bank_preview_mismatch:"Файл, организация или права изменились. Проверьте выписку заново.",
 stale_revision:"Данные изменились. Обновите журнал и проверьте файл заново.",
 bank_evidence_conflict:"Сохранённые операции требуют проверки. Выписка не загружена.",
 bank_account_identity_conflict:"БИК текущих реквизитов отличается от БИК сохранённого счёта. Загрузка заблокирована до проверки реквизитов.",
 bank_limit:"Размер выписки или выбранный период превышает допустимый предел.",
 body_too_large:"Выписка больше 16 МБ.",permission_denied:"Нет права загружать выписки.",
 revision_conflict:"Данные изменились. Обновите журнал."})[e?.code]||"Не удалось выполнить операцию. Проверьте связь и повторите.";
}
async function loadBank(requested,same){
 try{
  const filters=bankState(),scope="orgs/"+requested.id+"/";
  const list=await api(scope+"bank/accounts","GET",null,null,requested.actor);
  if(!same())return;
  if(!Array.isArray(list.accounts)||!Number.isSafeInteger(list.revision))throw Error("Некорректный ответ банка");
  if(!list.accounts.some(x=>x.account===filters.account)){
   filters.account=(list.accounts.find(x=>x.active)||list.accounts[0])?.account||"";filters.offset=0;
  }
  let journal=null;
  if(filters.account){
   const q=new URLSearchParams({account:filters.account,from:filters.from,to:filters.to,offset:String(filters.offset),limit:String(filters.limit)});
   journal=await api(scope+"bank/journal?"+q,"GET",null,null,requested.actor);
   if(!same())return;
   if(journal.revision!==list.revision||journal.account!==filters.account||!Array.isArray(journal.operations)||!Array.isArray(journal.imports))throw new ApiError(409,"revision_conflict");
  }
  if(orgProfileReady===null||orgDemo===null){
   const profile=await api(scope+"profile","GET",null,null,requested.actor);
   if(!same())return;
   if(profile.revision!==list.revision)throw new ApiError(409,"revision_conflict");
   orgProfileReady=!!profile.profile;orgDemo=typeof profile.demo==="boolean"?profile.demo:null;
  }
  snapshot={revision:list.revision,accounts:list.accounts,journal};org.revision=list.revision;
  render();window.scrollTo?.(0,0);focusHeading();
 }catch(e){
  if(!same())return;
  if(e.status===401)throw e;
  const content=ensureShell();
  content.replaceChildren(header("Банк и выписки"),panel(text(bankError(e)),button("Обновить",()=>run(load),true)));
  syncShell();
 }
}
const bankCount=n=>String(n)+" "+(n%100>=11&&n%100<=14?"новых операций":n%10===1?"новая операция":n%10>=2&&n%10<=4?"новые операции":"новых операций");
const bankAmount=(v,sign="")=>Number.isSafeInteger(v)?(sign&&v>0?sign:"")+displayMoney(v):"—";
const bankMasked=a=>String(a?.bank||"Расчётный счёт")+" · •••• "+String(a?.account||"").slice(-4);
const bankMetrics=(data)=>el("div",{class:"bank-metrics"},
 [["Начальный остаток",data?.opening,"",""],["Поступления",data?.incoming,"+","in"],["Списания",data?.outgoing,"−",""],["Конечный остаток",data?.closing,"","total"]].map(([label,v,sign,tone])=>
  el("div",{class:"bank-metric "+tone},el("span",{},label),el("strong",{},bankAmount(v,sign)))));
function bankStatusLabel(value){
 return value==="matched"?["Связана","in"]:value==="excluded"?["Не относится",""]:value==="unmatched"?["Не сопоставлена","review"]:["Связь не проверена",""];
}
function bankMatches(r,f,q){
 if(f==="in"&&r.direction!=="in"||f==="out"&&r.direction!=="out"||f==="review"&&r.review_status!=="unmatched")return false;
 const s=String(q||"").trim().toLocaleLowerCase("ru-RU");
 return !s||[r.number,r.party_name,r.party_inn,r.purpose,bankAmount(r.amount),String(Number.isSafeInteger(r.amount)?r.amount/100:"")].some(v=>String(v||"").toLocaleLowerCase("ru-RU").includes(s));
}
function bankTable(rows){
 if(!rows.length)return el("div",{class:"bank-empty"},el("strong",{},"Нет операций"),text("За выбранный период или по фильтру записей не найдено."));
 const wrap=el("div",{class:"bank-table-wrap"});
 const table=el("table",{class:"bank-table"},el("thead",{},el("tr",{},["Дата","Документ","Контрагент / назначение","Сумма","Связь"].map(s=>el("th",{scope:"col"},s)))));
 const body=el("tbody");
 for(const r of rows){
  const [label,tone]=bankStatusLabel(r.review_status);
  body.append(el("tr",{},el("td",{class:"bank-date"},shortDate(r.date)),el("td",{class:"bank-doc"},el("b",{},"№ "+r.number),el("span",{},r.type||"Документ")),
   el("td",{class:"bank-party"},el("b",{},r.party_name||"Без наименования"),r.party_inn?el("span",{},"ИНН "+r.party_inn):null,el("span",{class:"bank-purpose"},r.purpose||"Назначение не указано")),
   el("td",{class:"bank-sum "+(r.direction==="in"?"in":"")},bankAmount(r.amount,r.direction==="in"?"+":"−")),el("td",{class:"bank-status "+tone},label)));
 }
 table.append(body);wrap.append(table);return wrap;
}
function renderBank(content,data){
 const f=bankState(),accounts=data?.accounts||[],journal=data?.journal;
 const selected=accounts.find(a=>a.account===f.account);
 const accountSelect=choice("bank-account",accounts.map(a=>[a.account,bankMasked(a)]),f.account);
 accountSelect.setAttribute("aria-label","Расчётный счёт");
 accountSelect.disabled=!accounts.length;
 accountSelect.addEventListener("change",()=>bankChange({account:accountSelect.value,offset:0,filter:"all",query:""}));
 const action=selected?.active&&canWrite()?pageAction("Загрузить выписку",()=>bankImport(selected),"bank"):null;
 const from=input("from",f.from,"date"),to=input("to",f.to,"date");
 const period=el("form",{class:"bank-period",submit:e=>{e.preventDefault();if(!from.value||!to.value||from.value>to.value){alert("Проверьте даты периода.");return}bankChange({from:from.value,to:to.value,offset:0})}},
  field("С",from),field("По",to),el("button",{type:"submit",class:"btn soft"},"Показать"));
 content.replaceChildren(header("Банк и выписки","За период "+shortDate(f.from)+" — "+shortDate(f.to),action),
  el("section",{class:"panel bank-account-period"},field("Расчётный счёт",accountSelect),period));
 if(!selected){
  content.append(panel(el("h2",{},"Нет банковского счёта"),text(orgDemo===true?"Банковские выписки доступны в рабочей организации.":"Настройте расчётный счёт в реквизитах рабочей организации."),org.role==="owner"?button("Открыть реквизиты",()=>goto("profile"),true):null));
  syncShell();return;
 }
 if(!journal)return;
 if(selected.identity_conflict)content.append(el("div",{class:"bank-warning"},el("strong",{},"БИК счёта изменился"),text("Показана история прежнего банка. Загрузка выписок и новый расчёт сверки заблокированы до проверки реквизитов.")));
 content.append(bankMetrics(journal));
 if(!journal.coverage_complete)content.append(el("div",{class:"bank-warning"},el("strong",{},"Неполное покрытие выписками"),text("Остатки показываются только для подтверждённых границ. Загрузите недостающие периоды.")));
 const all=journal.operations||[],results=el("div",{class:"bank-results"}),filters=el("div",{class:"bank-filter-tabs","aria-label":"Операции на странице"});
 const search=el("input",{type:"search",value:f.query,placeholder:"Документ, ИНН или сумма","aria-label":"Поиск по текущей странице"});
 const summary=el("span",{class:"bank-page-count","aria-live":"polite"});
 function repaint(){
  const rows=all.filter(r=>bankMatches(r,f.filter,f.query));
  results.replaceChildren(bankTable(rows));
  summary.textContent="На странице: "+rows.length+" из "+all.length+" · по выпискам: "+journal.total;
  for(const b of filters.querySelectorAll("button")){const on=b.dataset.kind===f.filter;b.classList.toggle("on",on);b.setAttribute("aria-pressed",String(on))}
 }
 for(const [k,v] of [["all","Все операции"],["in","Поступления"],["out","Списания"],["review","Не сопоставлены"]]){
  const b=el("button",{type:"button","data-kind":k,click:()=>{f.filter=k;repaint()}},v);filters.append(b);
 }
 search.addEventListener("input",()=>{f.query=search.value;repaint()});
 const pager=el("div",{class:"bank-pagination"},button("Назад",()=>bankChange({offset:Math.max(0,f.offset-f.limit)})),summary,button("Далее",()=>bankChange({offset:f.offset+f.limit})));
 pager.firstElementChild.disabled=f.offset===0;pager.lastElementChild.disabled=!journal.has_more;
 const list=el("section",{class:"panel bank-list"},filters,el("div",{class:"bank-search"},icon("search"),search,el("span",{},"На текущей странице")),results,pager);
 content.append(list);
 if(journal.imports.length)content.append(el("details",{class:"panel bank-import-history"},el("summary",{},"Загруженные выписки · "+journal.imports.length),
  journal.imports.map(r=>el("div",{class:"bank-history-row"},el("b",{},shortDate(r.start)+" — "+shortDate(r.end)),el("span",{},r.count+" операций"),el("span",{},"Остаток "+bankAmount(r.closing))))));
 content.append(el("p",{class:"bank-footnote"},"Исходный TXT не сохраняется. Банковские данные не создают проводок."));
 if(canWrite())content.append(panel(el("h2",{},"Сверка с контрагентом"),text("Вручную подтвердите исходное сальдо и источники. Сохранённый расчёт ещё не является юридическим актом."),button("Подготовить расчёт сверки",startBankReview,true)));
 repaint();syncShell();
}
async function bankBinary(kind,scope,file,preview=null){
 const h={Accept:"application/json","Content-Type":"application/octet-stream","X-CSRFToken":csrf(),"X-Mini-Actor":scope.actor};
 if(preview){h["X-Mini-Bank-Preview"]=preview.preview_token;h["X-Mini-Bank-Revision"]=String(preview.revision)}
 const c=new AbortController(),timeout=setTimeout(()=>c.abort(),45000);
 try{
  const q=new URLSearchParams({account:scope.account});
  const response=await fetch("/api/v1/orgs/"+scope.id+"/bank/"+kind+"?"+q,{method:"POST",headers:h,body:file,credentials:"same-origin",cache:"no-store",redirect:"error",signal:c.signal});
  let data;try{data=await response.json()}catch{throw new ApiError(response.status,"invalid_response")}
  if(!response.ok)throw new ApiError(response.status,data.error||"request_failed");
  return data;
 }finally{clearTimeout(timeout)}
}
function bankPreviewValid(data,scope){
 return data?.account===scope.account&&data.revision===scope.revision&&typeof data.preview_token==="string"&&Array.isArray(data.operations)&&/^\d{4}-\d{2}-\d{2}$/.test(data.start)&&/^\d{4}-\d{2}-\d{2}$/.test(data.end)&&data.start<=data.end&&
  ["opening","closing","incoming","outgoing","count","new_count","existing_count"].every(k=>Number.isSafeInteger(data[k])&&data[k]>=0)&&
  BigInt(data.opening)+BigInt(data.incoming)-BigInt(data.outgoing)===BigInt(data.closing)&&data.new_count+data.existing_count===data.count;
}
function bankImport(account){
 if(!navigationAllowed()||!canWrite()||!account?.active||account.account!==bankFilters?.account)return;
 const scope=bankScope(),fileInput=el("input",{type:"file",accept:".txt,text/plain","aria-label":"Файл банковской выписки"});
 const stage=el("div",{class:"bank-import-stage"}),status=el("p",{class:"bank-import-status",role:"status","aria-live":"polite"});
 let dialog,file=null,preview=null;
 const valid=()=>dialog?.open&&dialog.isConnected&&bankSame(scope)&&canWrite();
 function selectFile(){
  file=null;preview=null;status.textContent="";
  stage.replaceChildren(el("section",{class:"bank-import-block"},el("h3",{},"Выберите банковскую выписку"),text("TXT в формате 1C ClientBankExchange 1.03, не более 16 МБ."),fileInput),
   el("section",{class:"bank-import-block"},el("h3",{},"Расчётный счёт"),el("b",{},bankMasked(account)),text("Проверим даты, остатки и повторы. Запись произойдёт только после подтверждения.")),
   el("div",{class:"bank-import-actions"},button("Отмена",()=>dialog.close()),button("Проверить выписку",()=>run(checkFile),true)));
 }
 async function checkFile(){
  if(!valid())return;
  file=fileInput.files?.[0]||null;
  if(!file||file.size<1||file.size>16*1024*1024){status.textContent="Выберите TXT не более 16 МБ.";return}
  try{
   if(!await session())return;
   if(!valid()){if(dialog?.open){dialog.close();alert("Данные изменились. Обновите журнал и проверьте выписку заново.")}return}
   const data=await bankBinary("preview",scope,file);
   if(!valid())return;
   if(!bankPreviewValid(data,scope))throw new ApiError(409,"bank_preview_mismatch");
   preview=data;showPreview();
  }catch(e){if(e.status===401)throw e;if(dialog?.open)status.textContent=bankError(e)}
 }
 function showPreview(){
  const p=preview;
  status.textContent="";
  stage.replaceChildren(el("section",{class:"bank-import-block"},el("div",{class:"bank-import-title"},el("h3",{},file.name),el("span",{class:"bank-verified"},icon("check"),"Проверен")),text("1C ClientBankExchange 1.03")),
   el("section",{class:"bank-import-block"},el("h3",{},"Счёт и период"),el("b",{},bankMasked(account)),text(shortDate(p.start)+" — "+shortDate(p.end)),
    el("div",{class:"bank-equation"},bankAmount(p.opening)+" + "+bankAmount(p.incoming)+" − "+bankAmount(p.outgoing)+" = "+bankAmount(p.closing))),
   el("div",{class:"bank-import-metrics"},[["Новые операции",p.new_count,"in"],["Уже сохранены",p.existing_count,""],["Новые без связи",p.new_count,"review"]].map(([label,n,tone])=>el("div",{class:"bank-metric "+tone},el("span",{},label),el("strong",{},n)))),
   el("section",{class:"bank-import-block"},el("h3",{},"Операции выписки"),text("Показано "+p.operations.length+" из "+p.count+"; подробная история будет в журнале."),bankTable(p.operations)),
   el("div",{class:"bank-warning"},text("Исходный TXT не хранится. Проводки не создаются. Связи с реализацией будут проверяться отдельно.")),
   el("div",{class:"bank-import-actions"},button("Отмена",()=>dialog.close()),button(p.already_imported?"Закрыть":(p.new_count?"Подтвердить "+(p.new_count%10===1&&p.new_count%100!==11?p.new_count+" новую операцию":bankCount(p.new_count)):"Подтвердить выписку"),p.already_imported?()=>dialog.close():()=>run(commitFile),true)));
 }
 async function commitFile(){
  if(!valid()||!file||!preview)return;
  try{
   if(!await session())return;
   if(!valid()){if(dialog?.open){dialog.close();alert("Данные изменились. Обновите журнал и проверьте выписку заново.")}return}
   const result=await bankBinary("commit",scope,file,preview);
   if(!valid())return;
   if(!Number.isSafeInteger(result.revision)||!Number.isSafeInteger(result.new_count))throw Error("invalid response");
   const msg=result.already_imported?"Эта выписка уже загружена.":"Выписка загружена: "+bankCount(result.new_count)+".";
   const start=preview.start,end=preview.end;dialog.close();bankFilters.from=start;bankFilters.to=end;bankFilters.offset=0;
   org.revision=result.revision;
   try{await load();alert(msg)}catch{alert(msg+" Обновите журнал.")}
  }catch(e){if(e.status===401)throw e;if(dialog?.open)status.textContent=e.status>=400&&e.status<500?bankError(e):"Результат не подтверждён. Закройте окно, обновите журнал и проверьте тот же файл заново. Повторный импорт не создаст дублей."}
 }
 dialog=modal("Импорт выписки",el("div",{class:"bank-import-body"},stage,status));
 dialog.classList.add("bank-import-dialog");
 dialog.addEventListener("close",()=>{file=null;preview=null;fileInput.value=""});
 selectFile();
}
