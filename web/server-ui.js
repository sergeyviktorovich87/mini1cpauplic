"use strict";
const app=document.querySelector("#app"), notice=document.querySelector("#notice");
const el=(tag,attrs={},...children)=>{const n=document.createElement(tag);for(const [k,v] of Object.entries(attrs)){if(k==="class")n.className=v;else if(k==="click"){if(v)n.addEventListener("click",v);}else if(k==="submit")n.addEventListener("submit",v);else if(k==="change")n.addEventListener("change",v);else if(k==="value")n.value=v;else if(v!==false&&v!==null)n.setAttribute(k,v===true?"":String(v));}for(const c of children.flat(Infinity))if(c!=null)n.append(c instanceof Node?c:document.createTextNode(String(c)));return n};
const button=(s,fn,primary=false)=>el("button",{type:"button",class:"btn "+(primary?"primary":"soft"),click:fn},s);
const text=(s)=>el("p",{},s), panel=(...c)=>el("section",{class:"panel card mini-lists"},c), row=(...c)=>el("div",{class:"mini-row"},c);
const input=(name,value="",type="text")=>el("input",{name,type,value,required:true});
const field=(label,control)=>el("label",{class:"mini-label"},label,control);
const fieldText=(label,name,value="",required=true)=>{const i=input(name,value);i.required=required;return field(label,i)};
const choice=(name,opts,value)=>{const n=el("select",{name,required:true},opts.map(([k,v])=>el("option",{value:k},v)));if(value!=null)n.value=value;return n};
const form=(children,action,caption="Сохранить")=>el("form",{class:"mini-form",submit:e=>{e.preventDefault();if(!busy&&!pending){const values=new FormData(e.currentTarget);run(()=>action(values),false)}}},children,el("button",{type:"submit",class:"btn primary"},caption));
const currency=n=>displayMoney(n);
const documentNumber=v=>{if(!String(v).trim())return null;if(!/^\d+$/.test(String(v).trim())||!Number.isSafeInteger(Number(v))||Number(v)<1||Number(v)>99999999)throw Error("Некорректный номер");return Number(v)};
const dateNow=()=>new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Yakutsk",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
function minor(s,scale){const t=String(s).trim().replace(",",".");if(!new RegExp("^\\d+(?:\\.\\d{1,"+scale+"})?$").test(t))throw Error("Введите число без лишних знаков");const [a,b=""]=t.split("."), n=BigInt(a)*10n**BigInt(scale)+BigInt(b.padEnd(scale,"0"));if(n>999999999999n)throw Error("Слишком большая сумма");return Number(n)}
const csrf=()=>document.cookie.split("; ").find(x=>x.startsWith("csrftoken="))?.split("=")[1]||"";
let user=null,org=null,tab="home",page=1,snapshot=null,busy=false,pending=null;
const alert=(s)=>{notice.textContent=s};
class ApiError extends Error{constructor(status,error){super(error);this.status=status;this.code=error}}
async function api(path,method="GET",body=null,key=null,actor=user?.actor,timeoutMs=15000){
 const headers={Accept:"application/json"};
 if(method==="GET"&&org&&path.startsWith(base()+"summary?")&&typeof readIssueKey==="function"){
  const token=readIssueKey();if(token)headers["X-Mini-Issue-Key"]=token
 }
 if(actor)headers["X-Mini-Actor"]=actor;
 if(method==="POST"){headers["Content-Type"]="application/json";headers["X-CSRFToken"]=csrf();if(key)headers["Idempotency-Key"]=key}
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeoutMs);
 try {
 const r=await fetch("/api/v1/"+path,{method,headers,credentials:"same-origin",cache:"no-store",redirect:"error",body:body===null?undefined:JSON.stringify(body),signal:controller.signal});
 let data;try{data=await r.json()}catch{throw new ApiError(r.status,"invalid_response")}
 if(!r.ok)throw new ApiError(r.status,data.error||"request_failed");return data
 } finally {clearTimeout(timer)}
}
const base=()=> "orgs/"+org.id+"/";
const canWrite=()=>org&&["owner","editor"].includes(org.role);
function clear(){if(typeof journalFilters!=="undefined")journalFilters=null;apHide();removeGate();workspaceId=null;workspaceView=false;workspaceChooserStatus="";settingsMode=null;settingsOrigin=null;settingsReturnTab="home";user=null;org=null;snapshot=null;pending=null;resetEditor();orgDemo=null;orgProfileReady=null;shellKey="";drawerNode=null;app.hidden=false;app.replaceChildren();observeMobilebar(null)}
async function session(){let s;try{s=await api("session","GET",null,null,null)}catch(e){apHide();throw e}if(!s.authenticated){const uncertain=!!pending;clear();login();if(uncertain)alert("Сессия истекла. После входа проверьте предыдущую операцию.");return false}if(user&&(s.actor!==user.actor||s.appearance_scope!==user.appearance_scope)){const uncertain=!!pending;clear();login();alert(uncertain?"Аккаунт изменился. После входа проверьте результат предыдущей операции.":"Аккаунт изменился. Войдите снова.");return false}user=s;org=s.organizations.find(x=>x.id===org?.id)||null;syncWorkspace();if(!foregroundCheck&&!document.hidden)apRestore();return true}

// Local appearance preferences. No organization, document or photo ever leaves this browser.
// The authenticated actor is the existing server account id. Never infer it from local storage.
const AP_DEFAULT=Object.freeze({theme:"light",accent:"violet",background:"mountains",opacity:85,size:100,density:"normal",photo:""});
const AP_OPTIONS=Object.freeze({theme:["light","dark","system"],accent:["violet","blue","teal","ochre","slate"],background:["mountains","plain","photo"],opacity:[55,60,65,70,75,80,85,90,95,97,100],size:[85,90,95,100,105,110,115,120,125],density:["normal","compact"]});
const AP_MAX_PHOTO=700000; // encoded ASCII characters, <=525 kB decoded JPEG
let appearanceActor=null,appearanceKey=null,appearanceApplied=null,appearanceCanvas=null,appearanceVersion=0,appearancePreviewRefresh=null;
const appearanceMedia=window.matchMedia?.("(prefers-color-scheme: dark)");
function apKey(actor){const scope=user?.appearance_scope;return user?.actor===actor&&typeof actor==="string"&&typeof scope==="string"&&/^[a-f0-9]{64}$/.test(scope)?"mini1c:appearance:v1:"+scope:null}
function apNormalize(raw){
 const p={...AP_DEFAULT};
 if(raw&&typeof raw==="object"&&!Array.isArray(raw)){
  for(const key of Object.keys(AP_OPTIONS))if(AP_OPTIONS[key].includes(raw[key]))p[key]=raw[key];
  if(typeof raw.photo==="string"&&raw.photo.length<=AP_MAX_PHOTO&&/^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(raw.photo))p.photo=raw.photo;
 }
 if(p.background==="photo"&&!p.photo)p.background="mountains";
 return p;
}
function apRead(actor){
 const key=apKey(actor);if(!key)return {...AP_DEFAULT};
 try{const raw=window.localStorage.getItem(key);if(!raw||raw.length>AP_MAX_PHOTO+2048)return {...AP_DEFAULT};return apNormalize(JSON.parse(raw))}catch{return {...AP_DEFAULT}}
}
function apSave(actor,prefs){
 const key=apKey(actor);if(!key)throw Error("Настройки доступны после входа");
 const safe=apNormalize(prefs);
 // One key, one atomic storage operation; a quota/storage error leaves old values intact.
 window.localStorage.setItem(key,JSON.stringify(safe));
 return safe;
}
function apDark(p){return p.theme==="dark"||(p.theme==="system"&&!!appearanceMedia?.matches)}
const AP_ATTRS=["theme","accent","bg","opacity","size","density"];
function apSetAttrs(node,p,preview=false){
 if(!node)return;
 if(preview||JSON.stringify(p)!==JSON.stringify(AP_DEFAULT)){
  const values=[apDark(p)?"dark":"light",p.accent,p.background,String(p.opacity),String(p.size),p.density];
  AP_ATTRS.forEach((name,i)=>node.setAttribute("data-mini-"+name,values[i]));
 }else for(const name of AP_ATTRS)node.removeAttribute("data-mini-"+name);
}
function apHide(){
 appearanceVersion++;
 appearanceActor=null;appearanceKey=null;appearanceApplied=null;
 if(appearanceCanvas){appearanceCanvas.remove();appearanceCanvas=null}
 const root=document.documentElement;
 if(root){for(const name of AP_ATTRS)root.removeAttribute("data-mini-"+name)}
 document.querySelector('meta[name="theme-color"]')?.setAttribute("content","#f5f5fa");
 // The hidden editor stays in memory but no non-financial personal photo remains painted.
 const canvas=app.querySelector?.(".appearance-preview-photo");
 if(canvas){canvas.width=1;canvas.height=1}
}
function apCanShow(actor){return !!apKey(actor)&&user?.actor===actor&&!document.hidden&&!foregroundCheck&&!foregroundGate}
function apBytes(data){
 if(typeof data!=="string"||data.length>AP_MAX_PHOTO||!/^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(data))throw Error("Неверное фото");
 const b=atob(data.slice("data:image/jpeg;base64,".length));return Uint8Array.from(b,c=>c.charCodeAt(0));
}
// Identify and bound dimensions *before* decode: prevents malformed or extreme-compression inputs.
function apImageSize(b){
 const u16=(i)=>b[i]*256+b[i+1],u32=(i)=>b[i]*16777216+b[i+1]*65536+b[i+2]*256+b[i+3];
 const str=(i,n)=>String.fromCharCode(...b.slice(i,i+n));
 const le24=(i)=>b[i]+b[i+1]*256+b[i+2]*65536;
 if(b.length>=33&&b[0]===137&&str(1,3)==="PNG"&&b[4]===13&&b[5]===10&&b[6]===26&&b[7]===10&&u32(8)===13&&str(12,4)==="IHDR")return {width:u32(16),height:u32(20),type:"image/png"};
 if(b.length>=12&&b[0]===255&&b[1]===216){
  const sof=[0xc0,0xc1,0xc2,0xc3,0xc5,0xc6,0xc7,0xc9,0xca,0xcb,0xcd,0xce,0xcf];
  let i=2;while(i+3<b.length){
   if(b[i++]!==255)break;while(b[i]===255&&i<b.length)i++;const marker=b[i++];
   if(marker===0xd9||marker===0xda)break;
   if(marker===0xd8||marker===0x01||(marker>=0xd0&&marker<=0xd7))continue;
   const length=u16(i);if(length<2||i+length>b.length)break;
   if(sof.includes(marker)&&length>=8)return {width:u16(i+5),height:u16(i+3),type:"image/jpeg"};
   i+=length;
  }
 }
 if(b.length>=30&&str(0,4)==="RIFF"&&str(8,4)==="WEBP"){
  const kind=str(12,4);
  if(kind==="VP8X")return {width:le24(24)+1,height:le24(27)+1,type:"image/webp"};
  if(kind==="VP8 "&&b[23]===0x9d&&b[24]===0x01&&b[25]===0x2a)return {width:(b[26]+256*b[27])&0x3fff,height:(b[28]+256*b[29])&0x3fff,type:"image/webp"};
  if(kind==="VP8L"&&b[20]===0x2f)return {width:1+((b[21]|b[22]<<8)&0x3fff),height:1+((b[22]>>6|b[23]<<2|b[24]<<10)&0x3fff),type:"image/webp"};
 }
 throw Error("Выберите фото JPG, PNG или WebP");
}
function apCheckImageSize(size,max=8192,pixels=20000000){
 if(!Number.isInteger(size.width)||!Number.isInteger(size.height)||size.width<1||size.height<1||size.width>max||size.height>max||size.width*size.height>pixels)throw Error("Размер изображения слишком большой")
}
async function apDecodePhoto(data){
 const bytes=apBytes(data),size=apImageSize(bytes);
 if(size.type!=="image/jpeg")throw Error("Неверное фото");
 apCheckImageSize(size,1440,1440*1440);
 if(typeof createImageBitmap!=="function")throw Error("В этом браузере нет поддержки личного фото");
 return createImageBitmap(new Blob([bytes],{type:"image/jpeg"}));
}
async function apPreparePhoto(file){
 if(!file?.size||file.size>8*1024*1024)throw Error("Фото должно быть не больше 8 МБ");
 if(typeof createImageBitmap!=="function")throw Error("В этом браузере личное фото недоступно");
 const bytes=new Uint8Array(await file.arrayBuffer()),size=apImageSize(bytes);apCheckImageSize(size);
 // Re-encode pixels, stripping metadata and rejecting scripts, SVG, remote URLs and EXIF.
 const bitmap=await createImageBitmap(new Blob([bytes],{type:size.type}));
 try{
  apCheckImageSize(bitmap);
  const c=document.createElement("canvas");
  for(const bound of [1440,1080,800]){
   const f=Math.min(1,bound/Math.max(bitmap.width,bitmap.height));
   c.width=Math.max(1,Math.round(bitmap.width*f));c.height=Math.max(1,Math.round(bitmap.height*f));
   const ctx=c.getContext("2d",{alpha:false});if(!ctx)throw Error("Фото не поддерживается");
   ctx.fillStyle="#ffffff";ctx.fillRect(0,0,c.width,c.height);ctx.drawImage(bitmap,0,0,c.width,c.height);
   for(const quality of [.78,.62,.44]){
    const photo=c.toDataURL("image/jpeg",quality);
    if(photo.length<=AP_MAX_PHOTO&&photo.startsWith("data:image/jpeg;base64,"))return photo;
   }
  }
  throw Error("Не удалось сжать фото");
 }finally{bitmap.close()}
}
async function apPaint(canvas,p,valid){
 try{
  const bitmap=await apDecodePhoto(p.photo);
  try{
   if(!valid()||!canvas.isConnected)return false;
   if(bitmap.width>1440||bitmap.height>1440||bitmap.width*bitmap.height>1440*1440)return false;
   canvas.width=bitmap.width;canvas.height=bitmap.height;
   const ctx=canvas.getContext("2d");if(!ctx)return false;
   ctx.drawImage(bitmap,0,0);return true;
  }finally{bitmap.close()}
 }catch{return false}
}
function apRestore(force=false){
 const actor=user?.actor;
 if(!apCanShow(actor)){apHide();return}
 const key=apKey(actor),prefs=apRead(actor);
 if(!force&&actor===appearanceActor&&key===appearanceKey&&appearanceApplied&&JSON.stringify(prefs)===JSON.stringify(appearanceApplied))return;
 apHide();appearanceActor=actor;appearanceKey=key;appearanceApplied=prefs;
 apSetAttrs(document.documentElement,prefs);
 document.querySelector('meta[name="theme-color"]')?.setAttribute("content",apDark(prefs)?"#171926":"#f5f5fa");
 if(prefs.background==="photo"&&prefs.photo){
  const current=++appearanceVersion,canvas=el("canvas",{class:"appearance-global-photo","aria-hidden":"true",hidden:true});
  appearanceCanvas=canvas;document.body.prepend(canvas);
  const valid=()=>appearanceVersion===current&&appearanceActor===actor&&apKey(actor)===key&&apCanShow(actor);
  apPaint(canvas,prefs,valid).then(ok=>{
   if(!valid())return;
   if(ok)canvas.hidden=false;
   else{canvas.remove();appearanceCanvas=null;document.documentElement?.setAttribute("data-mini-bg","mountains")}
  });
 }
}
appearanceMedia?.addEventListener?.("change",()=>{
 if(apCanShow(user?.actor)&&appearanceApplied?.theme==="system")apRestore(true);
 if(apCanShow(user?.actor))appearancePreviewRefresh?.();
});
function apOpen(){
 if(!navigationAllowed()||!mayLeave()||!apKey(user?.actor))return;
 const actor=user.actor,key=apKey(actor),oldOrg=org?.id;
 closeDialogs();return run(async()=>{if(!await session())return;if(apKey(actor)!==key||org?.id!==oldOrg||!org){chooseOrg();return}apOpenVerified()})
}
function apOpenVerified(){
 closeDialogs();resetEditor();
 const actor=user.actor,key=apKey(actor);
 let saved=apRead(actor),draft={...saved},generation=0,reading=false;
 const layout=el("div",{class:"appearance-layout"});
 const controls=el("section",{class:"panel appearance-controls"});
 const preview=el("section",{class:"panel appearance-preview"});
 const action=el("div",{class:"appearance-actions"});
 const file=el("input",{type:"file",accept:"image/jpeg,image/png,image/webp",hidden:true,"aria-label":"Выбрать личное фото"});
 const hint=el("p",{class:"appearance-photo-hint"},"Личное фото остаётся только на этом устройстве.");
 const replacePhoto=linkButton("Заменить фото",()=>{if(valid())file.click()});
 const removePhoto=linkButton("Удалить фото",()=>{
  if(!valid())return;generation++;reading=false;draft.photo="";if(draft.background==="photo")draft.background="mountains";refresh();
 });
 const colorNames={violet:"Фиолетовый",blue:"Синий",teal:"Бирюзовый",ochre:"Охра",slate:"Серый"};
 const selectors=[];
 const option=(key,value,label,cls="appearance-option",extra={})=>{
  const b=el("button",{type:"button",class:cls,"aria-pressed":draft[key]===value,"aria-label":label,...extra,click:()=>{
   if(!valid())return;
   if(key==="background"&&value==="photo"&&!draft.photo){file.click();return}
   if(key==="background"){generation++;reading=false}
   draft[key]=value;refresh();
  }},...(cls==="appearance-swatch"?[el("span",{"aria-hidden":"true"},"✓")]:(cls==="appearance-bg-option"&&value==="photo"?[icon("photo"),label]:[label])));
  selectors.push([b,key,value]);return b
 };
 const group=(title,child)=>el("div",{class:"appearance-group"},el("h2",{},title),child);
 const range=(key,title,min,max)=>{
  const values=AP_OPTIONS[key],i=el("input",{type:"range",id:"appearance-"+key,name:key,min:0,max:values.length-1,step:1,value:values.indexOf(draft[key]),"aria-label":title});
  const o=el("output",{for:"appearance-"+key},draft[key]+"%");
  const update=()=>{i.value=values.indexOf(draft[key]);i.setAttribute("aria-valuetext",draft[key]+"%");o.textContent=draft[key]+"%"};
  i.addEventListener("input",()=>{const v=values[Number(i.value)];if(v!==undefined&&valid()){draft[key]=v;refresh()}});
  selectors.push(update);
  return el("div",{class:"appearance-range"},el("div",{},el("label",{for:"appearance-"+key},title),o),i)
 };
 const sample=el("div",{class:"appearance-preview-sample"},
  el("div",{class:"appearance-preview-summary"},
   el("div",{class:"appearance-preview-label"},"Выставлено"),el("strong",{class:"appearance-preview-amount"},"124 000 ₽"),
   el("progress",{value:56,max:124,"aria-label":"Оплачено 56 000 из 124 000 рублей"}),
   el("div",{class:"money-split"},el("div",{},text("Оплачено"),el("b",{},"56 000 ₽")),el("div",{},text("Осталось"),el("b",{},"68 000 ₽")))),
  el("h2",{},"Последние счета"),el("div",{class:"appearance-preview-row"},el("div",{},el("b",{},"Счёт № 28"),text("Ждёт оплаты")),el("b",{},"68 000 ₽")),
  el("div",{class:"appearance-preview-row"},el("div",{},el("b",{},"Счёт № 27"),text("Оплачен")),el("b",{},"56 000 ₽")),
  el("span",{class:"btn primary appearance-preview-only","aria-hidden":"true"},"Создать счёт"));
 const previewCanvas=el("canvas",{class:"appearance-preview-photo","aria-hidden":"true",hidden:true});
 preview.append(el("h2",{},"Предпросмотр"),text("Пример, не реальные данные"),sample);
 sample.prepend(previewCanvas);
 const apply=el("button",{type:"button",class:"btn primary",click:()=>run(async()=>{
  if(reading||!valid())return;
  // Authoritatively verify the same account before persisting, without any finance endpoint.
  if(!await session()||!valid())return;
  try{saved=apSave(actor,draft);draft={...saved}}catch{throw Error("Не удалось сохранить оформление: память устройства недоступна или заполнена")}
  apRestore(true);refresh();alert("Оформление сохранено на этом устройстве.")
 })},"Применить");
 const reset=linkButton("По умолчанию",()=>{
  if(!valid())return;generation++;reading=false;draft={...AP_DEFAULT};refresh()
 });
 action.append(reset,apply);
 controls.append(
  group("Тема",el("div",{class:"appearance-options"},option("theme","light","Светлая"),option("theme","dark","Тёмная"),option("theme","system","Системная"))),
  group("Цвет акцента",el("div",{class:"appearance-swatches"},Object.entries(colorNames).map(([v,l])=>option("accent",v,l,"appearance-swatch",{"data-swatch":v,title:l})))),
  group("Фон",el("div",{},el("div",{class:"appearance-backgrounds"},option("background","mountains","Набережная","appearance-bg-option",{"data-bg":"mountains"}),option("background","plain","Без фона","appearance-bg-option",{"data-bg":"plain"}),option("background","photo","Своё фото","appearance-bg-option",{"data-bg":"photo"})),hint,el("div",{class:"appearance-photo-actions"},replacePhoto,removePhoto),file)),
  range("opacity","Непрозрачность панелей",55,100),range("size","Размер текста",85,125),
  group("Плотность",el("div",{class:"appearance-options"},option("density","normal","Обычная"),option("density","compact","Компактная"))));
 layout.append(controls,preview);
 function valid(){return layout.isConnected&&user?.actor===actor&&apKey(actor)===key&&!document.hidden&&!foregroundGate&&!foregroundCheck}
 let previewSeq=0;
 function refresh(){
  for(const item of selectors){
   if(typeof item==="function")item();else{const [b,k,v]=item;b.setAttribute("aria-pressed",String(draft[k]===v))}
  }
  replacePhoto.hidden=removePhoto.hidden=!draft.photo;
  apply.disabled=reading;
  hint.textContent=reading?"Подготовка фото…":"Личное фото остаётся только на этом устройстве.";
  apSetAttrs(preview,draft,true);
  previewCanvas.hidden=true;previewCanvas.width=1;previewCanvas.height=1;
  const seq=++previewSeq;
  if(draft.background==="photo"&&draft.photo){
   const check=()=>seq===previewSeq&&valid();
   apPaint(previewCanvas,draft,check).then(ok=>{if(check()){if(ok)previewCanvas.hidden=false;else preview.setAttribute("data-mini-bg","mountains")}});
  }
 }
 file.addEventListener("change",async()=>{
  const selected=file.files?.[0];file.value="";
  if(!selected||!valid())return;
  const g=++generation;reading=true;refresh();
  try{
   const photo=await apPreparePhoto(selected);
   if(g!==generation||!valid())return;
   draft={...draft,photo,background:"photo"};
  }catch(e){if(g===generation&&valid())alert(e.message)}
  finally{if(g===generation){reading=false;if(valid())refresh()}}
 });
 open("Оформление",layout,"Настройки этого устройства. Документы и суммы не меняются.",action,false);
 appearancePreviewRefresh=refresh;
 activeDirty=()=>reading||JSON.stringify(draft)!==JSON.stringify(saved);
 refresh();
}

const supportsBiometry=()=>typeof PublicKeyCredential!=="undefined"&&!!navigator.credentials&&isSecureContext;
const from64=s=>{const b=atob(s.replace(/-/g,"+").replace(/_/g,"/").padEnd(Math.ceil(s.length/4)*4,"="));return Uint8Array.from(b,c=>c.charCodeAt(0)).buffer};
const to64=buffer=>{if(buffer==null)return null;return btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/g,"")};
function challengeOptions(o,registration){
 const pk=PublicKeyCredential;
 if(registration&&typeof pk.parseCreationOptionsFromJSON==="function")return pk.parseCreationOptionsFromJSON(o);
 if(!registration&&typeof pk.parseRequestOptionsFromJSON==="function")return pk.parseRequestOptionsFromJSON(o);
 const x={...o,challenge:from64(o.challenge)};
 if(registration){x.user={...o.user,id:from64(o.user.id)};x.excludeCredentials=(o.excludeCredentials||[]).map(k=>({...k,id:from64(k.id)}))}
 else if(o.allowCredentials)x.allowCredentials=o.allowCredentials.map(k=>({...k,id:from64(k.id)}));
 return x
}
function credentialJson(c,reg){
 if(!c)throw Error("Биометрия отменена");
 const r=c.response;let response={clientDataJSON:to64(r.clientDataJSON)};
 if(reg){response.attestationObject=to64(r.attestationObject);if(r.getTransports)response.transports=r.getTransports()}
 else {response.authenticatorData=to64(r.authenticatorData);response.signature=to64(r.signature);response.userHandle=to64(r.userHandle)}
 return {id:c.id,rawId:to64(c.rawId),type:c.type,response,clientExtensionResults:c.getClientExtensionResults(),authenticatorAttachment:c.authenticatorAttachment||undefined}
}
async function biometricLogin(){
 if(!supportsBiometry())throw Error("На этом устройстве биометрический вход недоступен");
 const req=await api("passkeys/auth/start","POST",{},null,null);
 const credential=await navigator.credentials.get({publicKey:challengeOptions(req.publicKey,false)});
 const result=await api("passkeys/auth/finish","POST",{request_id:req.request_id,credential:credentialJson(credential,false)},null,null);
 if(result.authenticated!==true)throw Error("Сервер не подтвердил вход по биометрии");
 if(!await session())throw Error("Ключ проверен, но вход не сохранён. Повторите вход или используйте пароль.");
 await entryScreen()
}
const BIO_ENROLLED="Биометрия включена. Для проверки ключа выйдите и нажмите «Войти по биометрии».";
async function enrollBiometry(f){
 const actor=user?.actor,scope=user?.appearance_scope;
 if(!actor)throw Error("Сначала войдите в аккаунт");
 const password=f.get("password");for(const i of app.querySelectorAll('input[type="password"]'))i.value="";
 const req=await api("passkeys/register/start","POST",{password},null,actor);
 const c=await navigator.credentials.create({publicKey:challengeOptions(req.publicKey,true)});
 const result=await api("passkeys/register/finish","POST",{request_id:req.request_id,credential:credentialJson(c,true),label:f.get("label")},null,actor);
 if(typeof result.id!=="string"||! /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(result.id))throw Error("Сервер не подтвердил регистрацию ключа. Проверьте список ключей.");
 if(!await session()||user?.actor!==actor||user?.appearance_scope!==scope)throw Error("Ключ зарегистрирован, но сеанс изменился. Войдите снова.");
 if(org)await securityScreen(BIO_ENROLLED);
 else await entryScreen(BIO_ENROLLED);
 alert("Ключ доступа добавлен")
}
async function securityScreen(status=""){
 const data=await api("passkeys");const back=()=>run(async()=>{if(org)await load();else await entryScreen()});
 const list=panel(el("h2",{},"Вход по биометрии"),text("Используется системный ключ доступа: отпечаток, Face ID или PIN устройства. Биометрические данные не передаются приложению."),status?el("p",{role:"status"},status):null,org?null:button("Назад",back));
 if(supportsBiometry())list.append(form([fieldText("Название устройства","label","Мой телефон"),field("Подтверди пароль",el("input",{name:"password",type:"password",autocomplete:"current-password",required:true}))],enrollBiometry,"Включить биометрию"));else list.append(text("На этом устройстве биометрический вход недоступен."));
 for(const k of data.keys)list.append(row(el("div",{},el("b",{},k.label),text(k.current?"Текущий ключ":k.last_used?"Использовался":"Новый ключ")),button("Отозвать",()=>run(async()=>{
  app.replaceChildren(panel(el("h2",{},"Отозвать ключ?"),text(k.label),form([field("Подтверди пароль",el("input",{name:"password",type:"password",autocomplete:"current-password",required:true}))],async f=>{
   const password=f.get("password");for(const i of app.querySelectorAll('input[type="password"]'))i.value="";
   await api("passkeys/revoke","POST",{key:k.id,password});if(await session())await securityScreen();
  },"Отозвать ключ"),button("Отмена",()=>run(securityScreen))))
 }))));
 if(org)open("Безопасность",list,"",null,false);else app.replaceChildren(list)
}
// Independent workspaces: UI permissions only reflect the last verified session.
// Every operation is still authorized by the server, never by these controls.
let workspaceId=null,workspaceView=false,workspaceChooserStatus="",invitationToken=null;
const wsRevision=v=>Number.isSafeInteger(v)&&v>=0;
const uuidLike=v=>typeof v==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v);
const workspacesEnabled=()=>user?.workspaces_enabled===true;
const wsList=()=>workspacesEnabled()&&Array.isArray(user.workspaces)?user.workspaces.filter(w=>uuidLike(w.id)&&w.active===true):[];
const currentWorkspace=()=>wsList().find(w=>w.id===workspaceId)||null;
const platformAdmin=()=>workspacesEnabled()&&user?.platform_admin===true;
const canManageWorkspace=id=>wsList().some(w=>w.id===id&&w.can_manage===true&&w.role==="owner");
function syncWorkspace(){
 if(!workspacesEnabled()){workspaceId=null;return}
 const list=wsList();
 if(org&&list.some(w=>w.id===org.workspace_id))workspaceId=org.workspace_id;
 if(!list.some(w=>w.id===workspaceId))workspaceId=list.length===1?list[0].id:null;
}
function workspaceOrganizations(){
 const all=Array.isArray(user?.organizations)?user.organizations:[];
 return workspacesEnabled()?all.filter(o=>workspaceId&&o.workspace_id===workspaceId):all
}
function workspaceReset(){
 closeDialogs();resetEditor();org=null;snapshot=null;orgDemo=null;orgProfileReady=null;query="";statusFilter="all";month=dateNow().slice(0,7);tab="home";page=1;shellKey="";workspaceView=true;
}
function workspacePage(title,description,...nodes){
 workspaceReset();
 app.replaceChildren(el("section",{class:"panel ws-page mini-lists"},el("h1",{tabindex:"-1"},title),description?text(description):null,...nodes));
 const forms=app.querySelectorAll("form");if(forms.length){let changed=false;for(const f of forms){f.addEventListener("input",()=>{changed=true});f.addEventListener("change",()=>{changed=true})}activeDirty=()=>changed}
 app.querySelector("h1")?.focus({preventScroll:true});window.scrollTo?.(0,0)
}
const wsBack=()=>settingsOrigin?button("К настройкам",()=>workspaceNavigation(restoreSettingsOrigin)):button("К выбору организации",()=>{if(navigationAllowed()&&mayLeave())chooseOrg()});
function workspaceAdminGuard(id){
 if(!uuidLike(id)||!canManageWorkspace(id))throw Error("У вас нет права управлять этим рабочим аккаунтом.");
}
function workspaceActorGuard(actor,id,platform=false){
 if(user?.actor!==actor||(platform?!platformAdmin():!canManageWorkspace(id)))throw Error("Доступ изменился. Вернитесь к выбору организации.")
}
function workspaceNavigation(fn){if(!navigationAllowed()||!mayLeave())return;closeDialogs();resetEditor();return run(fn)}
function wsMutation(action){
 let attempt=null;
 return async payload=>{
  let signature=JSON.stringify(payload);
  if(attempt&&attempt.signature!==signature)throw Error("Предыдущий запрос не подтверждён. Вернитесь к списку и проверьте результат перед новым изменением.");
  if(!attempt)attempt={signature,key:crypto.randomUUID()};
  try{const result=await action(payload,attempt.key);attempt=null;return result}
  catch(e){if(e instanceof ApiError&&e.status>=400&&e.status<500)attempt=null;throw e}
 }
}
function createWorkspaceOrg(id){
 workspaceAdminGuard(id);const actor=user.actor,w=wsList().find(x=>x.id===id);
 const save=wsMutation((data,key)=>api("workspaces/"+id+"/organizations","POST",data,key,actor));
 const f=form([fieldText("Название организации","name","")],async values=>{
  workspaceActorGuard(actor,id);
  const name=String(values.get("name")||"").trim();if(!name||name.length>150)throw Error("Введите название организации до 150 символов");
  const result=await save({name});if(!uuidLike(result?.id))throw Error("Сервер не подтвердил создание. Проверьте список организаций.");
  if(!await session())return;
  workspaceActorGuard(actor,id);
  const created=user.organizations.find(o=>o.id===result.id&&o.workspace_id===id&&o.role==="owner");
  if(!created)throw Error("Организация создана, но доступ ещё не подтверждён. Обновите список.");
  workspaceId=id;workspaceView=false;settingsOrigin=null;settingsMode="child";settingsReturnTab="home";org=created;snapshot=null;resetEditor();shellKey="";orgDemo=null;orgProfileReady=null;tab="profile";page=1;query="";statusFilter="all";
  await load();alert("Организация создана. Заполните реквизиты.");
 },"Создать организацию");
 workspacePage("Новая организация",w.name+". Организация будет принадлежать только этому рабочему аккаунту.",f,wsBack())
}
const wsRoleLabels={owner:"Владелец",member:"Сотрудник",editor:"Бухгалтер",viewer:"Только просмотр"};
function grantEditor(organizations,initial=[]){
 const opts=[];
 const group=el("fieldset",{class:"ws-grants"},el("legend",{},"Доступ к организациям"),organizations.length?button("Все текущие организации",()=>{for(const r of opts)r.check.checked=true}):null);
 const byId=new Map(Array.isArray(initial)?initial.map(g=>[g.org_id,g.role]):[]);
 for(const company of organizations){
  if(!uuidLike(company.id))continue;
  const check=el("input",{type:"checkbox",name:"grant-"+company.id,checked:byId.has(company.id)});
  const select=choice("role-"+company.id,[["editor","Бухгалтер"],["viewer","Только просмотр"]],byId.get(company.id)==="viewer"?"viewer":"editor");
  opts.push({id:company.id,check,select});
  group.append(el("div",{class:"ws-grant"},el("label",{class:"ws-check"},check,el("span",{},company.name)),field("Роль в "+company.name,select)));
 }
 if(!opts.length)group.append(text("Организаций пока нет. Сначала создайте организацию."));
 group.append(text("Новые организации не добавляются к этим правам автоматически."));
 return {group,grants:()=>opts.filter(r=>r.check.checked).map(r=>({org_id:r.id,role:r.select.value}))}
}
function inviteShare(result,back){
 if(!result||typeof result.link!=="string"||!result.link.startsWith("/#invite="))throw Error("Сервер не подтвердил ссылку приглашения.");
 // Keep the bearer link in the currently rendered screen only; never persist it.
 const url=new URL(result.link,location.origin);
 if(url.origin!==location.origin||url.pathname!=="/"||url.search||!/^#invite=[A-Za-z0-9_-]{20,256}$/.test(url.hash))throw Error("Получен неверный формат приглашения.");
 const link=el("input",{type:"text",readonly:true,value:url.href,"aria-label":"Ссылка приглашения",autocomplete:"off"});
 const copy=button("Скопировать ссылку",async()=>{try{await navigator.clipboard.writeText(link.value);alert("Ссылка скопирована")}catch{link.focus();link.select();alert("Скопируйте выделенную ссылку вручную.")}},true);
 workspacePage("Приглашение создано","Передайте ссылку только тому человеку, для которого создано приглашение. Она одноразовая.",link,copy,result.expires_at?text("Действует до "+new Date(result.expires_at).toLocaleString("ru-RU")):null,button("Готово",()=>workspaceNavigation(back)))
}
async function workspaceInvites(id=null,platform=false){
 if(platform){if(!platformAdmin())throw Error("Доступно только администратору платформы")}else workspaceAdminGuard(id);
 const actor=user.actor,basePath=platform?"platform/invites":"workspaces/"+id+"/invites";
 const back=platform?platformScreen:()=>workspaceMembers(id);
 workspacePage("Приглашения","Загрузка…",button("Назад",()=>workspaceNavigation(back)));
 let data;
 try{data=await api(basePath);if(!await session())return;workspaceActorGuard(actor,id,platform)}catch(e){if(user?.actor===actor)chooseOrg();throw e}
 const statuses={active:"Действует",used:"Использовано",revoked:"Отозвано",expired:"Истекло"};
 const entries=(Array.isArray(data.invitations)?data.invitations:[]).filter(i=>uuidLike(i.id)).map(i=>el("div",{class:"ws-member panel"},el("div",{},el("b",{},statuses[i.status]||"Неизвестный статус"),text("Создано: "+new Date(i.created_at).toLocaleString("ru-RU")),text("До: "+new Date(i.expires_at).toLocaleString("ru-RU"))),
 i.status==="active"?button("Отозвать приглашение",()=>workspaceNavigation(async()=>{
  workspaceActorGuard(actor,id,platform);if(!window.confirm("Отозвать неиспользованное приглашение?"))return;
  try{await api(basePath+"/"+i.id+"/revoke","POST",{},crypto.randomUUID(),actor)}
  catch(e){if(e.status===404||e.status===409){await workspaceInvites(id,platform);alert("Приглашение уже изменилось. Проверьте свежий список.");return}throw e}
  await workspaceInvites(id,platform);alert("Приглашение отозвано.")
 })):null));
 const create=platform?button("Пригласить владельца",()=>workspaceNavigation(async()=>{
  workspaceActorGuard(actor,id,true);let result;
  try{result=await api(basePath,"POST",{},crypto.randomUUID(),actor)}
  catch(e){if(!(e instanceof ApiError)||e.status>=500||e.code==="invite_response_lost"){await workspaceInvites(null,true);throw Error("Результат создания неизвестен. Проверьте новые приглашения в списке и отзовите ненужное перед повтором.")}throw e}
  if(!await session())return;workspaceActorGuard(actor,id,true);inviteShare(result,()=>workspaceInvites(null,true))
 }),true):null;
 workspacePage(platform?"Приглашения владельцев":"Приглашения сотрудников","Ссылки показаны только один раз при создании. Неиспользованное приглашение можно отозвать.",create,entries.length?entries:text("Приглашений пока нет."),button("Назад",()=>workspaceNavigation(back)))
}
async function workspaceMembers(id){
 workspaceAdminGuard(id);const actor=user.actor,w=wsList().find(x=>x.id===id);
 workspacePage("Сотрудники","Загрузка…",wsBack());
 let data;
 try{data=await api("workspaces/"+id+"/members");if(!await session())return;workspaceActorGuard(actor,id)}catch(e){if(user?.actor===actor)chooseOrg();throw e}
 const organizations=Array.isArray(data.organizations)?data.organizations.filter(o=>uuidLike(o.id)):[];
 const members=Array.isArray(data.members)?data.members:[];
 const entries=members.map(member=>{
  const label=wsRoleLabels[member.role]||"Сотрудник";
  const details=el("div",{},el("b",{},member.username),text(label+" · "+(member.active?"Активен":"Доступ отключён")),member.role==="owner"?null:text((member.grants||[]).map(g=>(organizations.find(o=>o.id===g.org_id)?.name||"Организация")+" — "+(wsRoleLabels[g.role]||"Роль")).join("; ")||"Нет доступа к организациям"));
  return el("div",{class:"ws-member panel"},details,member.role==="member"&&member.user_id!=null?button("Изменить доступ",()=>workspaceNavigation(()=>editMember(id,member,organizations))):null);
 });
 workspacePage("Сотрудники",w.name,button("Пригласить сотрудника",()=>workspaceNavigation(()=>inviteMember(id,organizations)),true),button("Приглашения",()=>workspaceNavigation(()=>workspaceInvites(id))),entries.length?entries:text("Сотрудников ещё нет."),wsBack())
}
function inviteMember(id,organizations){
 workspaceAdminGuard(id);const actor=user.actor,grants=grantEditor(organizations);
 let uncertain=false;
 const create=async body=>{
  if(uncertain)throw Error("Результат предыдущего приглашения неизвестен. Вернитесь к списку приглашений и проверьте его.");
  try{return await api("workspaces/"+id+"/invites","POST",body,crypto.randomUUID(),actor)}
  catch(e){if(!(e instanceof ApiError)||e.status>=500||e.code==="invite_response_lost")uncertain=true;throw e}
 };
 const f=form([grants.group],async()=>{
  workspaceActorGuard(actor,id);
  const selected=grants.grants();if(!selected.length)throw Error("Выберите хотя бы одну организацию.");let result;
  try{result=await create({grants:selected})}catch(e){if(uncertain){await workspaceInvites(id);throw Error("Результат создания неизвестен. Проверьте новые приглашения в списке и отзовите ненужное перед повтором.")}throw e}
  if(!await session())return;workspaceActorGuard(actor,id);
  inviteShare(result,()=>workspaceInvites(id))
 },"Создать приглашение");
 workspacePage("Приглашение сотрудника","Выберите организации и права. Человек создаст собственный логин и пароль или войдёт в существующий аккаунт.",f,button("Назад",()=>workspaceNavigation(()=>workspaceMembers(id))))
}
function editMember(id,member,organizations){
 workspaceAdminGuard(id);if(member.role!=="member"||!/^\d+$/.test(String(member.user_id))||!wsRevision(member.revision))throw Error("Права недоступны. Обновите список сотрудников.");
 const actor=user.actor,grants=grantEditor(organizations,member.grants);
 const active=choice("active",[["true","Активен"],["false","Отключён"]],String(member.active===true));
 const save=wsMutation((body,key)=>api("workspaces/"+id+"/members/"+encodeURIComponent(member.user_id),"POST",body,key,actor));
 const f=form([field("Доступ к рабочему аккаунту",active),grants.group],async values=>{
  workspaceActorGuard(actor,id);
  const enabled=values.get("active")==="true";
  if(!enabled&&!window.confirm("Отключить сотруднику доступ к этому аккаунту? Его документы и доступ к другим аккаунтам не удалятся."))return;
  try{await save({active:enabled,grants:grants.grants(),expected_revision:member.revision})}
  catch(e){if(e.status===409){await workspaceMembers(id);alert("Права уже изменились. Откройте сотрудника, проверьте свежие данные и подтвердите изменения заново.");return}throw e}
  await workspaceMembers(id);alert("Права сохранены.")
 },"Сохранить права");
 workspacePage("Доступ сотрудника",member.username,f,button("Назад",()=>workspaceNavigation(()=>workspaceMembers(id))))
}
async function platformMembers(id){
 if(!platformAdmin()||!uuidLike(id))throw Error("Недоступно");
 const actor=user.actor;
 workspacePage("Пользователи аккаунта","Загрузка…",button("Назад",()=>workspaceNavigation(platformScreen)));
 let data;
 try{data=await api("platform/workspaces/"+id+"/members");if(!await session())return;workspaceActorGuard(actor,null,true)}catch(e){if(user?.actor===actor)chooseOrg();throw e}
 const members=(Array.isArray(data.members)?data.members:[]).map(m=>el("div",{class:"ws-member panel"},el("b",{},m.username),text((wsRoleLabels[m.role]||"Сотрудник")+" · "+(m.active===true?"Активен":"Доступ отключён"))));
 workspacePage("Пользователи аккаунта","Только состав и состояние аккаунта. Доступ к финансовым документам не предоставляется.",members.length?members:text("Нет пользователей."),button("Назад",()=>workspaceNavigation(platformScreen)))
}
async function platformScreen(){
 if(!platformAdmin())throw Error("Доступно только администратору платформы");
 const actor=user.actor;
 workspacePage("Управление платформой","Загрузка…",wsBack());
 let data;
 try{data=await api("platform/workspaces");if(!await session())return;workspaceActorGuard(actor,null,true)}catch(e){if(user?.actor===actor)chooseOrg();throw e}
 const list=Array.isArray(data.workspaces)?data.workspaces:[];
 const entries=list.filter(w=>uuidLike(w.id)).map(w=>el("div",{class:"ws-member panel"},
  el("div",{},el("b",{},w.name),text(w.active===true?"Активен":"Отключён"),text("Пользователи: "+(Number.isSafeInteger(w.users)?w.users:"—")+" · Организации: "+(Number.isSafeInteger(w.organizations)?w.organizations:"—"))),
  button("Пользователи",()=>workspaceNavigation(()=>platformMembers(w.id))),button(w.active===true?"Отключить":"Включить",()=>workspaceNavigation(async()=>{
   workspaceActorGuard(actor,null,true);if(!wsRevision(w.revision))throw Error("Состояние аккаунта недоступно. Обновите список.");const active=w.active!==true;
   if(!window.confirm((active?"Включить":"Отключить")+" рабочий аккаунт «"+w.name+"»? Финансовые данные не удаляются."))return;
   try{await api("platform/workspaces/"+w.id,"POST",{active,expected_revision:w.revision},crypto.randomUUID(),actor)}
   catch(e){if(e.status===409){await platformScreen();alert("Состояние аккаунта уже изменилось. Проверьте обновлённый список перед следующим действием.");return}throw e}
   await session();if(platformAdmin())await platformScreen();else chooseOrg()
  }))));
 workspacePage("Управление платформой","Только техническая статистика и доступ к аккаунтам. Чужие финансовые документы здесь недоступны.",
 button("Приглашения владельцев",()=>workspaceNavigation(()=>workspaceInvites(null,true)),true),entries.length?entries:text("Рабочих аккаунтов пока нет."),wsBack())
}
function readInvitation(){
 const hash=location.hash||"";
 if(/^#invite=[A-Za-z0-9_-]{20,256}$/.test(hash)){invitationToken=hash.slice(8);try{history.replaceState(null,"",location.pathname+location.search)}catch{}}
}
function leaveInvitation(){invitationToken=null;if(user)chooseOrg();else login()}
async function invitationScreen(){
 if(!user)document.querySelector('meta[name="theme-color"]')?.setAttribute("content","#f5f5fa");
 const token=invitationToken;const requester=user?.actor??null;
 if(!token){if(user)chooseOrg();else login();return}
 workspaceReset();app.replaceChildren(panel(text("Проверяем приглашение…")));
 let preview;
 try{preview=await api("invitations/preview","POST",{token},null,user?.actor)}
 catch(e){
  app.replaceChildren(panel(el("h1",{},"Приглашение недоступно"),text("Ссылка могла быть использована, истечь или потерять доступ. Войдите в аккаунт или попросите новую ссылку."),button("Войти",leaveInvitation)));
  return;
 }
 if(token!==invitationToken||(user?.actor??null)!==requester||!["owner","workspace"].includes(preview?.kind))throw Error("Неизвестный тип приглашения");
 const actor=user?.actor??null,owner=preview.kind==="owner";
 const fields=[];
 if(!actor)fields.push(field("Логин",el("input",{name:"username",autocomplete:"username",required:true,maxlength:150})),field("Пароль",el("input",{name:"password",type:"password",autocomplete:"new-password",required:true,minlength:12,maxlength:512})));
 if(owner)fields.push(fieldText("Название рабочего аккаунта","workspace_name",""));
 const submit=form(fields,async values=>{
  if(token!==invitationToken||(user?.actor??null)!==actor)throw Error("Аккаунт изменился. Откройте ссылку заново.");
  const body={token};
  if(!actor){body.username=String(values.get("username")||"").trim();body.password=values.get("password");for(const i of app.querySelectorAll('input[type="password"]'))i.value=""}
  if(owner)body.workspace_name=String(values.get("workspace_name")||"").trim();
  let result;
  try{result=await api("invitations/accept","POST",body,null,actor)}
  finally{delete body.password}
  if(result?.authenticated!==true||!uuidLike(result.workspace_id))throw Error("Сервер не подтвердил присоединение. Попробуйте войти в аккаунт.");
  invitationToken=null;
  if(await session()){workspaceId=result.workspace_id;syncWorkspace();chooseOrg("Приглашение принято.");alert("Приглашение принято.")}
 },actor?"Принять приглашение":"Создать аккаунт");
 workspacePage(owner?"Приглашение владельца":"Приглашение сотрудника",owner?"Создайте свой независимый рабочий аккаунт.":(preview.workspace_name?"Рабочий аккаунт: "+preview.workspace_name:"Вас пригласили в рабочий аккаунт."),submit,
 actor?button("Войти другим пользователем",()=>run(signout)):button("Уже есть аккаунт? Войти",()=>login()),button("Отказаться",leaveInvitation))
}
async function entryScreen(status=""){
 if(invitationToken)return invitationScreen();
 if(user)chooseOrg(status);else login()
}

// The public login screen uses only static art, never a user's private appearance.
function setLoginPasswordVisibility(password,show,visible){
 password.type=visible?"text":"password";show.setAttribute("aria-label",visible?"Скрыть введённое":"Показать введённое");show.setAttribute("title",visible?"Скрыть пароль":"Показать пароль");show.setAttribute("aria-pressed",String(visible));show.replaceChildren(icon(visible?"eyeoff":"eye"));
}
function login(){
 workspaceView=false;
 const password=el("input",{id:"login-password",name:"password",type:"password",autocomplete:"current-password",placeholder:"Ваш пароль",required:true});
 const show=el("button",{type:"button",class:"login-eye","aria-label":"Показать введённое",title:"Показать пароль","aria-controls":"login-password","aria-pressed":"false",click:()=>{
  setLoginPasswordVisibility(password,show,password.type!=="text");
 }},icon("eye"));
 const credentials=form([field("Логин",el("input",{name:"username",autocomplete:"username",autocapitalize:"none",spellcheck:"false",placeholder:"Ваш логин",required:true})),el("div",{class:"login-password-field"},el("label",{class:"mini-label",for:"login-password"},"Пароль"),el("div",{class:"login-password-control"},password,show))],async f=>{
  const secret=f.get("password");setLoginPasswordVisibility(password,show,false);
  await api("login","POST",{username:f.get("username"),password:secret},null,null);if(await session()){if(["Неверный логин или пароль.","Слишком много попыток. Попробуйте через 15 минут."].includes(notice.textContent))alert("");await entryScreen()}
 },"Войти");
 const bio=supportsBiometry()?el("div",{class:"login-bio"},el("button",{type:"button",class:"btn soft login-biometry",click:()=>{setLoginPasswordVisibility(password,show,false);run(biometricLogin)}},icon("fingerprint"),el("span",{},"Войти по биометрии"))):null;
 const photo=el("aside",{class:"login-side","aria-hidden":"true"},el("div",{class:"login-brand-art"}));
 const brand=el("div",{class:"login-brand"},el("strong",{},"Счёт"),el("span",{},"Мини 1С"));
 const info=el("p",{class:"login-meta"},icon("shield"),el("span",{},"Вход в личный рабочий аккаунт"));
 app.replaceChildren(el("main",{class:"login-scene"},photo,brand,el("section",{class:"login-content","aria-labelledby":"login-heading"},el("div",{class:"login-card"},
 el("h1",{id:"login-heading"},"Вход в систему"),invitationToken?text("Войдите, чтобы принять приглашение."):null,credentials,bio,info,invitationToken?el("div",{class:"login-invite"},button("К приглашению",()=>run(invitationScreen)),button("Отказаться от приглашения",leaveInvitation)):null))));
 document.querySelector('meta[name="theme-color"]')?.setAttribute("content","#111a32");
}

function pick(){return choice("organization",[["","Выберите организацию"],...workspaceOrganizations().map(x=>[x.id,x.name])],org?.id||"")}
function chooseOrg(status=""){
 if(typeof journalFilters!=="undefined")journalFilters=null;
 settingsMode=null;settingsOrigin=null;settingsReturnTab="home";workspaceView=false;workspaceChooserStatus=status;resetEditor();shellKey="";orgDemo=null;orgProfileReady=null;syncWorkspace();
 const select=pick();select.addEventListener("change",()=>{if(select.value)changeOrg(select.value,select)});
 const nodes=[el("h1",{id:"org-chooser-heading"},"Выбор организации"),status?el("p",{class:"ws-status",role:"status"},status):null];
 if(workspacesEnabled()){
  const ws=currentWorkspace(),list=wsList(),account=choice("workspace",[["","Выберите рабочий аккаунт"],...list.map(w=>[w.id,w.name])],workspaceId||"");
  if(list.length)nodes.push(field("Рабочий аккаунт",account));
  else nodes.push(text("Рабочий аккаунт не назначен. Для доступа нужна ссылка-приглашение."));
  account.addEventListener("change",()=>{if(!navigationAllowed())return;workspaceReset();workspaceId=account.value||null;chooseOrg()});
  if(ws)nodes.push(text("Выберите организацию, чтобы начать работу."),field("Организация",select),workspaceOrganizations().length?null:text("Организаций пока нет."),canManageWorkspace(ws.id)?button("Создать организацию",()=>workspaceNavigation(()=>createWorkspaceOrg(ws.id)),true):null,canManageWorkspace(ws.id)?button("Сотрудники и приглашения",()=>workspaceNavigation(()=>workspaceMembers(ws.id))):null);
  if(platformAdmin())nodes.push(button("Управление платформой",()=>workspaceNavigation(platformScreen)));
 }else nodes.push(text("Выберите организацию, чтобы начать работу."),field("Организация",select));
 nodes.push(el("button",{type:"button",class:"btn soft org-chooser-biometry",click:()=>run(securityScreen)},icon("fingerprint"),el("span",{},"Биометрия")),el("button",{type:"button",class:"btn soft org-chooser-signout",click:()=>run(signout)},"Выйти"));
 const photo=el("aside",{class:"login-side","aria-hidden":"true"},el("div",{class:"login-brand-art"}));
 const brand=el("div",{class:"login-brand"},el("strong",{},"Счёт"),el("span",{},"Мини 1С"));
 app.replaceChildren(el("main",{class:"org-chooser-scene"},photo,brand,el("section",{class:"login-content","aria-labelledby":"org-chooser-heading"},el("div",{class:"login-card ws-chooser"},nodes))))
}
async function signout(actor=user?.actor){
 clear();app.hidden=false;app.replaceChildren(panel(text("Выход…")));
 try{await api("logout","POST",{},null,actor);login()}
 catch(e){
  if(e.status===401){login();alert("Предыдущая сессия уже недоступна.");return}
  app.replaceChildren(panel(text("Локальные данные скрыты. Выход на сервере не подтверждён."),button("Повторить выход",()=>run(()=>signout(actor)))));
 }
}
function disable(v){app.querySelectorAll("button,input,select,textarea").forEach(n=>{if(v){if(!n.disabled){n.dataset.busy="1";n.disabled=true}}else if(n.dataset.busy){n.disabled=false;delete n.dataset.busy}})}
async function run(fn,reset=true){if(busy||foregroundCheck||foregroundGate)return;busy=true;disable(true);if(reset)alert("");try{await fn()}catch(e){if(e.status===401){clear();login();alert("Сессия изменена. Войдите снова.")}else alert(({invalid_contract:"Проверьте номер, дату, название и статус договора.",duplicate_contract:"Такой договор уже есть у контрагента.",contract_selection_conflict:"Договор изменился. Обновите список и выберите его снова.",invalid_realization_defaults:"Укажите ФИО и должность подписанта или оставьте все поля пустыми.",revision_conflict:"Данные изменились в другой вкладке. Обновите список перед новой операцией.",historical_vat_confirmation_required:"Обновите приложение и подтвердите изменение исторической ставки НДС 20%.",invalid_credentials:"Неверный логин или пароль.",login_throttled:"Слишком много попыток. Попробуйте через 15 минут.",account_changed:"Аккаунт изменился.",duplicate_number:"Номер уже занят.",invoice_party_identity_mismatch:"Реквизиты стороны отличаются от исходного счёта или не подтверждены. Проверьте ИНН и наименование. Ранее подготовленный документ требует отдельной проверки.",catalog_classification_conflict:"Позиция номенклатуры изменилась. Выберите её заново.",invoice_line_kind_mismatch:"Вид позиции отличается от исходного счёта. Используйте вид из счёта; для товаров оформите УПД.",duplicate_movement:"Такая операция уже существует.",invoice_already_linked:"Со счётом уже связан документ. Откройте счёт и выберите «Создать на основании» для перехода к нему.",invalid_due:"Срок оплаты не может быть раньше даты счёта.",invalid_vat_date:"Ставка НДС не соответствует фактической дате передачи или выполнения работ. Проверьте дату.",seller_profile_required:"Заполните реквизиты продавца.",invoice_limit:"Сумма превышает остаток.",statement_export_limit:"Слишком большой акт сверки. Уменьшите период.",unsupported_pdf_character:"Документ содержит неподдерживаемый символ. Проверьте текст.",passkey_failed:"Не удалось подтвердить ключ доступа. Повторите попытку или войдите паролем.",passkey_limit:"Достигнут предел ключей доступа."})[e.code]||(e.name==="NotAllowedError"?"Биометрическая проверка отменена или не завершена. Повторите попытку или используйте пароль.":("Ошибка: "+(e.code||e.message))))}finally{busy=false;disable(false)}}
async function load(){
 snapshot=null;closeDialogs();resetEditor();if(tab==="profile")settingsMode="child";else settingsMode=null;
 const requested={actor:user?.actor,id:org?.id,role:org?.role,tab,month,query,status:statusFilter,page};
 const same=()=>user?.actor===requested.actor&&org?.id===requested.id&&org?.role===requested.role&&tab===requested.tab&&month===requested.month&&query===requested.query&&statusFilter===requested.status&&page===requested.page;
 const content=org?ensureShell():null;
 if(content){content.replaceChildren(header(HEADS[tab]||"Счёт"),el("section",{class:"panel skeleton","aria-live":"polite"},text("Обновление данных…"),el("div",{}),el("div",{}),el("div",{})));syncShell()}
 else app.replaceChildren(panel(text("Обновление данных…")));
 try{if(!await session())return}catch(e){shellKey="";app.replaceChildren(panel(text("Нет связи с сервером."),button("Повторить",()=>run(load))));throw e}
 if(!org||!same()){orgDemo=null;orgProfileReady=null;shellKey="";chooseOrg();return}
 let p,profile=null;
 try{
  let params=new URLSearchParams({page:String(requested.page)});
  if(requested.tab==="home")journalParams(params);
  if(["invoices","drafts"].includes(requested.tab)&&requested.month)params.set("month",requested.month);
  if(["invoices","drafts"].includes(requested.tab)&&requested.query)params.set("q",requested.query);
  if(requested.tab==="invoices")params.set("status",requested.status);
  if(requested.tab==="realizations")params.set("kind",requested.status);
  const scope="orgs/"+requested.id+"/";
  const readingPending=requested.tab==="catalog"&&["pending","pending-archived"].includes(requested.status);
  if(readingPending)params.set("state",requested.status==="pending"?"pending":"archived");
  p=await api(scope+(readingPending?"catalog-import-pending":requested.tab==="home"?"summary":requested.tab)+"?"+params,"GET",null,null,requested.actor);
  if(!same()){shellKey="";chooseOrg();return}
  if(!Number.isSafeInteger(p.revision))throw Error("Некорректная версия данных");
  if(requested.tab==="catalog"&&!readingPending){
   try{const q=await api(scope+"catalog-import-pending?state=pending&page=1","GET",null,null,requested.actor);
    if(!same()){shellKey="";chooseOrg();return}
    if(q.revision===p.revision&&Number.isSafeInteger(q.pending_count)&&q.pending_count>=0)p={...p,catalogPendingCount:q.pending_count};
   }catch(e){if(!same()){shellKey="";chooseOrg();return}if([401,403,404].includes(e.status))throw e}
  }
  if(requested.tab!=="profile"&&(typeof p.demo!=="boolean"||typeof p.profile_ready!=="boolean")&&(orgDemo===null||orgProfileReady===null)){
   profile=await api(scope+"profile","GET",null,null,requested.actor);
   if(!same()){shellKey="";chooseOrg();return}
   if(profile.revision!==p.revision)throw new ApiError(409,"revision_conflict");
  }
 }catch(e){if(!same()){shellKey="";chooseOrg();return}if(e.status!==401){shellKey="";app.replaceChildren(panel(text("Не удалось загрузить данные."),button("Повторить",()=>run(load)),button("Выйти",()=>run(signout))))}throw e}
 if(!same()){shellKey="";chooseOrg();return}
 if(typeof p.demo==="boolean")orgDemo=p.demo;
 if(typeof p.profile_ready==="boolean")orgProfileReady=p.profile_ready;
 if(requested.tab==="profile"){orgProfileReady=!!p.profile;orgDemo=typeof p.demo==="boolean"?p.demo:null}
 if(profile){orgProfileReady=!!profile.profile;orgDemo=typeof profile.demo==="boolean"?profile.demo:null}
 snapshot=p;org.revision=p.revision;render();window.scrollTo?.(0,0);focusHeading();
 if(tab==="home"&&p.receipt)presentReceipt(p);
}
async function write(path,body,revision=snapshot?.revision,after=null){
 if(!canWrite()||pending||!Number.isSafeInteger(revision))throw Error("Обновите данные");
 const issuing=path==="invoices"||path==="drafts/issue";
 const retry=issuing&&readIssueKey();
 pending={path:base()+path,key:retry||crypto.randomUUID(),body:{...body,expected_revision:revision},actor:user.actor,issuing,orgId:org.id,role:org.role,appearanceScope:user.appearance_scope,after};
 if(["catalog-import-pending","catalog-import-pending/archive"].includes(path))pending.catalogSource=directoryScope();
 if(issuing)saveIssueKey(pending.key);
 await sendPending()
}
async function sendPending(){
 const p=pending;if(!p)return;
 let result;
 try{
  result=await (p.importUpload?sendImportRawPending(p):p.catalogSource?sendCatalogSourcePending(p):api(p.path,"POST",p.body,p.key,p.actor));
  if(p.issuing&&(!result||result.status!=="issued"||typeof result.id!=="string"||!Number.isSafeInteger(result.revision)))throw new ApiError(200,"invalid_response")
 }
 catch(e){
  if(e.status===401){clear();login();alert("Сессия завершена. Проверьте результат операции после входа.");return}
  if(e.status>=400&&e.status<500&&e.status!==408&&e.code!=="invalid_response"){
   pending=null;
   const directoryOperation=p.importUpload?.scope||p.catalogSource;
   if(directoryOperation&&[403,404].includes(e.status)){
    try{if(await session())directoryScopeLost(directoryOperation,null,!!p.importUpload)}catch{app.hidden=true;apHide();recoveryGate()}
   }
   p.importUpload?.reject?.();
   if(p.issuing&&e.code!=="idempotency_conflict"&&e.status!==403)forgetIssue(p.key);
   if(p.uncertain||p.issuing&&e.code==="idempotency_conflict"){if(p.issuing){tab="home";page=1}snapshot=null;app.replaceChildren(panel(text("Не удалось подтвердить предыдущую операцию. Проверьте историю перед повторным внесением."),button("Обновить список",()=>run(load))));return}
   // Known rejection: no commit. Keep the form and its original revision for a safe retry.
   throw e
  }
  // Unknown commit outcome: retain the exact key, endpoint, payload and actor in memory.
  p.uncertain=true;renderPending();return
 }
 pending=null;resetEditor();
 if(p.importUpload){tab="catalog";statusFilter="pending";page=1;query="";settingsMode=null;settingsOrigin=null}
 else if(p.path.endsWith("/drafts")){tab="drafts";page=1;month=p.body.invoice.date.slice(0,7);query="";statusFilter="all"}
 else if(p.path.endsWith("/drafts/discard")){tab="drafts";page=1}
 else if(p.issuing){
  page=1;query="";statusFilter="all";
  if(tab==="home"){
   const f=journalState();f.register="invoices";f.q="";f.missing=false;
   if(f.party!==p.body.party)f.party="";
   if(f.from>p.body.date||f.to&&f.to<p.body.date){f.from="";f.to=""}
  }else{tab="invoices";month=(p.body.invoice?.date||p.body.date||"").slice(0,7)}
 }
 else if(p.path.includes("/realizations")){if(tab!=="home")tab="realizations";page=1;query="";statusFilter="all"}
 snapshot=null;try{
  await load();
  if(p.issuing){
   if(snapshot&&org?.id===p.orgId&&user?.actor===p.actor&&org.revision===result.revision){
    if(!snapshot.receipt){snapshot.receipt=result;presentReceipt(snapshot)}
   }else if(!snapshot?.receipt)alert("Счёт выставлен. Проверьте обновлённый список.")
  }else if(p.importUpload){if(user?.actor===p.actor&&org?.id===p.orgId)alert("Импортировано "+result.created+" позиций. Заполните тип и цену.")}
  else {
   const continued=!p.uncertain&&snapshot&&org?.id===p.orgId&&org.role===p.role&&user?.actor===p.actor&&user.appearance_scope===p.appearanceScope&&snapshot.revision===result.revision&&org.revision===result.revision;
   if(continued&&p.path.endsWith("/print-layouts")&&result?.form===p.body.form&&result.issuance_enabled===true&&org.role==="owner"){
    settingsMode="child";await printLayoutScreen(p.body.form);alert("Макет сохранён")
   }else{
    alert(p.path.endsWith("/drafts/discard")?"Черновик удалён":"Сохранено");
    if(p.after&&continued)await p.after();
   }
  }
 }catch{if(p.issuing){tab="home";page=1}app.replaceChildren(panel(text("Операция сохранена. Не повторяйте её."),button("Обновить список",()=>run(load))))}
}
function renderPending(){app.replaceChildren(panel(el("h2",{},"Результат операции неизвестен"),text("Ответ сервера потерян. Не создавайте новую операцию. Повтор проверки отправит тот же запрос без дублирования."),button("Повторить тот же запрос",()=>run(sendPending),true),text("Если закрыть приложение, сначала проверьте список операций после нового входа.")))}
const HEADS={realizations:"Реализация",home:"Главная",invoices:"Счета",drafts:"Счета",buyers:"Контрагенты",catalog:"Номенклатура",profile:"Реквизиты","statement-documents":"Акты сверки"};
const NAV=[["home","Главная","home"],["invoices","Счета","doc"],["realizations","Реализация","doc"],["statement-documents","Акты сверки","balance"],["buyers","Контрагенты","people"],["catalog","Номенклатура","box"]];
const ROLE={owner:"Владелец",editor:"Редактор",viewer:"Просмотр"};
const ICONS={stamp:"M4 20h16M3 16v-2a2 2 0 0 1 2-2h4V9a4 4 0 1 1 6 0v3h4a2 2 0 0 1 2 2v2Z",comment:"M5 18a3 3 0 0 1-2-3V7a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-7l-6 4Z",trash:"M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7",eye:"M2 12s3.7-6 10-6 10 6 10 6-3.7 6-10 6-10-6-10-6Zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",eyeoff:"m3 3 18 18M10.6 6.1 12 6c6.3 0 10 6 10 6a17 17 0 0 1-3.4 3.8M6.1 7.8C3.5 9.5 2 12 2 12s3.7 6 10 6c1 0 2-.1 2.9-.5",fingerprint:"M4.6 8a8 8 0 0 1 14.8 0M3 11v2a19 19 0 0 1 0 3M6 17c0-3.8-1-8 3.5-10a6 6 0 0 1 8.5 5.5c0 3 0 5-1 7.5M9 21c1.3-3.5 1-5.7 1-8a2 2 0 1 1 4 0c0 4 0 6-1 9M6 20l.5-2",gear:"M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14Z",platform:"M3 4h18v16H3zM3 10h18M7 15h4",photo:"M3 4h18v16H3zM4 17l5-5 4 4 3-3 5 5M15 8h.01",palette:"M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 0-4h-1a2 2 0 0 1 0-4h3a6 6 0 0 0 0-12M7 10h.01M10 6h.01M15 7h.01",menu:"M4 6h16M4 12h16M4 18h10",back:"m15 5-7 7 7 7",close:"m6 6 12 12M18 6 6 18",right:"m9 6 6 6-6 6",down:"m6 9 6 6 6-6",plus:"M12 4v16M4 12h16",home:"m3 10 9-7 9 7M5 10v11h5v-7h4v7h5V10",doc:"M5 3h9l5 5v13H5zM14 3v5h5M8 13h8M8 17h8",draft:"M5 3h14v18H5zM8 8h8M8 12h8M8 16h5",people:"M9 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM2 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M17 5a4 4 0 0 1 0 7M18 15a5 5 0 0 1 4 5v1",box:"M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7 5l9 5",balance:"M3 7h18M12 3v18M7 21h10M6 7l-4 8h8zM18 7l-4 8h8z",bank:"M3 9 12 3l9 6H3ZM5 11v7m5-7v7m5-7v7m5-7v7M3 21h18M3 18h18",shield:"m12 2 8 4v6c0 4-4 8-8 10-4-2-8-6-8-10V6zM8 12l3 3 5-6",logout:"M10 3H4v18h6M10 12h12l-5-5m5 5-5 5",dots:"M5 12h.01M12 12h.01M19 12h.01",search:"M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14Zm5-2 6 6",filter:"M4 6h16M7 12h10M10 18h4",refresh:"M20 11a8 8 0 1 0-2 6M20 5v6h-6",check:"m5 12 4 4L19 6",calendar:"M4 5h16v16H4zM8 3v4M16 3v4M4 10h16"};
function icon(k){
 if(!document.createElementNS)return el("span",{"aria-hidden":"true"},({home:"⌂",plus:"+",back:"‹",right:"›",dots:"…",menu:"☰",close:"×"})[k]||"");
 const s=document.createElementNS("http://www.w3.org/2000/svg","svg"),p=document.createElementNS("http://www.w3.org/2000/svg","path");
 for(const [a,v] of Object.entries({viewBox:"0 0 24 24",width:"20",height:"20",fill:"none",stroke:"currentColor","stroke-width":k==="dots"?"3":"1.8","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true",focusable:"false"}))s.setAttribute(a,v);
 p.setAttribute("d",ICONS[k]||"");s.append(p);return s
}
const icoButton=(label,k,fn)=>el("button",{type:"button",class:"mini-icon","aria-label":label,title:label,click:fn},icon(k));
const primary=(label,fn,k="plus")=>el("button",{type:"button",class:"btn primary mini-primary",click:fn},icon(k),el("span",{},label));
const linkButton=(label,fn,k=null)=>el("button",{type:"button",class:"mini-link",click:fn},k?icon(k):null,label);
function displayMoney(n){if(!Number.isSafeInteger(n))return "—";const v=BigInt(n),a=v<0n?-v:v;return (v<0n?"−":"")+new Intl.NumberFormat("ru-RU").format(a/100n)+(a%100n?","+String(a%100n).padStart(2,"0"):"")+" ₽"}
const shortDate=s=>{const d=String(s||"").split("-");return d.length===3?d[2]+"."+d[1]+"."+d[0]:"—"};
const compactDate=s=>{const d=String(s||"").split("-");return d.length===3?d[2]+" "+["янв.","фев.","мар.","апр.","мая","июн.","июл.","авг.","сен.","окт.","ноя.","дек."][Number(d[1])-1]:"—"};
const monthLabel=s=>{if(!s)return "Весь период";const d=String(s).split("-");return ["Январь","Февраль","Март","Апрель","Май","Июнь","Июль","Август","Сентябрь","Октябрь","Ноябрь","Декабрь"][Number(d[1])-1]+" "+d[0]};
function invoiceStatus(r){if(r.status==="void")return ["Аннулирован","neutral"];if(r.due===0)return ["Оплачен","green"];if(r.payment_due&&r.payment_due<dateNow())return ["Просрочен","red"];if(r.paid>0)return ["Частично","amber"];return ["Ждёт оплаты","wait"]}
const chip=(label,tone="neutral")=>el("span",{class:"mini-chip "+tone},label);
const docStatus=r=>chip(...invoiceStatus(r));
let month=dateNow().slice(0,7),query="",statusFilter="all",activeDirty=null,subView=false,orgDemo=null,orgProfileReady=null,shellKey="",drawerNode=null;
const isDirty=()=>!!activeDirty?.();
const navigationAllowed=()=>!busy&&!pending&&!foregroundCheck&&!foregroundGate&&!document.hidden;
function mayLeave(){return !isDirty()||window.confirm("Есть несохранённые изменения. Выйти без сохранения?")}
let invoiceModalCapture=null,invoiceSuspension=null;
function captureInvoiceModal(){const resume=invoiceModalCapture?.();if(resume)invoiceSuspension=resume}
function resumeInvoiceModal(){if(!invoiceSuspension||!navigationAllowed())return;const resume=invoiceSuspension;invoiceSuspension=null;if(!resume())alert("Незавершённый подбор или строка не восстановлены: данные или права изменились. Проверьте актуальную версию.")}
function trackInvoiceModal(dialog,capture){invoiceModalCapture=capture;dialog.addEventListener("close",()=>{if(invoiceModalCapture===capture)invoiceModalCapture=null})}
function resetEditor(){activeDirty=null;subView=false;appearancePreviewRefresh=null;invoiceModalCapture=null;invoiceSuspension=null;}
function closeDrawer(){if(drawerNode?.open)drawerNode.close();drawerNode=null;}
function closeDialogs(){for(const d of app.querySelectorAll("dialog[open]"))d.close();drawerNode=null}
function modal(title,content,options={}){
 const previous=document.activeElement;
 const d=el("dialog",{class:"mini-modal "+(options.drawer?"mini-drawer":""),"aria-label":title},
  options.drawer?content:el("div",{class:"modal-inner"},el("header",{class:"modal-head"},el("h2",{},title),icoButton("Закрыть","close",()=>d.close())),content));
 d.addEventListener("close",()=>{d.remove();if(drawerNode===d)drawerNode=null;if(previous?.isConnected&&!document.hidden)previous.focus()});
 d.addEventListener("click",e=>{if(e.target===d&&e.clientX!==undefined){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close()}});
 app.append(d);d.showModal();return d
}
// Keep the quantity/price dialog inside the visible, keyboard-adjusted viewport.
function alignPickerToViewport(dialog,fields){
 const viewport=window.visualViewport;let observer=null,done=false;
 const alignField=()=>{
  const field=document.activeElement;if(!fields.includes(field)||!dialog.open||!dialog.hasAttribute("data-pick-top"))return;
  const box=field.getBoundingClientRect(),outer=dialog.getBoundingClientRect(),pad=Math.min(8,Math.max(0,(outer.height-box.height)/2));
  if(box.top<outer.top+pad)dialog.scrollTop+=box.top-outer.top-pad;
  else if(box.bottom>outer.bottom-pad)dialog.scrollTop+=box.bottom-outer.bottom+pad
 };
 const cleanup=()=>{if(done)return;done=true;viewport?.removeEventListener("resize",sync);viewport?.removeEventListener("scroll",sync);window.removeEventListener("resize",sync);for(const field of fields)field.removeEventListener("focus",sync);observer?.disconnect();dialog.removeEventListener("close",cleanup)};
 function sync(){
  if(!dialog.isConnected||!dialog.open){cleanup();return}
  // Pinch zoom should retain native dialog placement; browser keyboard does not change scale.
  const scale=viewport?.scale??1,height=viewport?.height??window.innerHeight,offset=viewport?.offsetTop??0;
  if(!Number.isFinite(height)||!Number.isFinite(offset)||height<=0||Math.abs(scale-1)>.01||window.innerWidth>899){dialog.removeAttribute("data-pick-top");return}
  dialog.setAttribute("data-pick-top","");dialog.style.setProperty("--pick-visible-height",height+"px");dialog.style.setProperty("--pick-visible-top",Math.max(0,offset)+"px");alignField()
 }
 viewport?.addEventListener("resize",sync);viewport?.addEventListener("scroll",sync);window.addEventListener("resize",sync);
 for(const field of fields)field.addEventListener("focus",sync);
 dialog.addEventListener("close",cleanup,{once:true});
 // App replacement can detach a native dialog without emitting close.
 if(typeof MutationObserver!=="undefined"){observer=new MutationObserver(()=>{if(!dialog.isConnected)cleanup()});observer.observe(app,{childList:true})}
 sync();return sync
}
function actionMenu(title,choices){
 if(!navigationAllowed()||!choices.length)return;let d;
 const rows=choices.map(([label,fn,k="right",danger=false])=>el("button",{type:"button",class:"menu-action"+(danger?" danger":""),click:()=>{d.close();fn()}},icon(k),el("span",{},label)));
 d=modal(title,el("div",{class:"menu-actions"},rows))
}
function goto(k,{keep=false}={}){
 if(!navigationAllowed()||!mayLeave())return;settingsMode=k==="profile"?"child":null;settingsOrigin=null;if(k==="profile"&&tab!=="profile")settingsReturnTab=tab;closeDialogs();resetEditor();if(!keep&&tab!==k){query="";statusFilter="all"}tab=k;page=1;return run(load)
}
function accountSignout(){if(!navigationAllowed()||!mayLeave())return;closeDialogs();resetEditor();return run(signout)}
function changeOrg(id,select){
 if(!navigationAllowed()||!mayLeave()){select.value=org?.id||"";return}
 settingsMode=null;settingsOrigin=null;settingsReturnTab="home";closeDialogs();resetEditor();query="";statusFilter="all";month=dateNow().slice(0,7);tab="home";page=1;orgDemo=null;orgProfileReady=null;org=workspaceOrganizations().find(o=>o.id===id)||null;
 snapshot=null;shellKey="";app.replaceChildren(panel(text("Подключение к организации…")));
 return run(load)
}
function navLink(k,label,kicon){const current=!settingsMode&&(tab===k||k==="invoices"&&tab==="drafts")&&!(subView&&app.querySelector?.(".appearance-layout"));return el("button",{type:"button",class:"navlink"+(current?" on":""),"aria-current":current?"page":null,click:()=>goto(k)},icon(kicon),el("span",{},label))}
// Keep work navigation scrollable independently of the fixed Settings area.
let settingsMode=null,settingsOrigin=null,settingsReturnTab="home";
function settingsRow(title,description,k,action,danger=false){
 return el("button",{type:"button",class:"settings-row"+(danger?" settings-danger":""),"aria-label":title,click:action},icon(k),el("span",{class:"settings-row-label"},el("b",{},title),description?el("span",{},description):null),danger?null:icon("right"))
}
function settingsGroup(title,rows){return rows.some(Boolean)?el("section",{class:"settings-group"},el("h2",{},title),el("div",{class:"settings-rows"},rows)):null}
function settingsNavigation(){
 if(!navigationAllowed()||!mayLeave()||!org)return;
 const actor=user.actor,id=org.id,role=org.role;
 if(!settingsMode&&tab!=="profile")settingsReturnTab=tab;
 closeDialogs();resetEditor();
 return run(async()=>{if(!await session())return;if(user?.actor!==actor||org?.id!==id||org?.role!==role){chooseOrg();return}settingsHomeVerified()})
}
function settingsChild(action){
 return ()=>{if(!navigationAllowed()||!mayLeave()||!org)return;settingsMode="child";action()}
}
function settingsWorkspaceAction(action){
 return settingsChild(()=>{settingsOrigin={actor:user.actor,org:org.id,role:org.role};workspaceNavigation(action)})
}
async function restoreSettingsOrigin(){
 const origin=settingsOrigin;settingsOrigin=null;
 if(!origin||!await session())return;
 const prior=user.organizations.find(o=>o.id===origin.org&&o.role===origin.role);
 if(user.actor!==origin.actor||!prior){chooseOrg();return}
 org=prior;workspaceView=false;syncWorkspace();shellKey="";tab="home";page=1;query="";statusFilter="all";orgDemo=null;orgProfileReady=null;
 await load();if(org?.id===origin.org)settingsHomeVerified()
}
function settingsOrgVerified(){
 if(!org||!workspacesEnabled())return;
 settingsMode="child";
 const actions=[
  canManageWorkspace(workspaceId)?settingsRow("Создать организацию","Новая организация в рабочем аккаунте","plus",settingsWorkspaceAction(()=>createWorkspaceOrg(workspaceId))):null,
  settingsRow("Сменить рабочий аккаунт","Выбрать другой доступный аккаунт","right",()=>workspaceNavigation(()=>{settingsOrigin=null;workspaceReset();chooseOrg()}))
 ];
 open("Организации и аккаунт",el("div",{class:"settings-layout settings-organizations"},settingsGroup("Рабочий аккаунт",actions)),"Управление организациями",null,false)
}
const UPDATE_LABELS={unconfigured:"Обновлятор ещё не подключён",unavailable:"Состояние недоступно",ready:"Готов к проверке",checking:"Идёт проверка",available:"Доступно обновление",up_to_date:"Установлена последняя версия",applying:"Идёт установка",updated:"Обновление установлено",held:"Установка приостановлена",error:"Не удалось завершить обновление"};
function updatesOwned(scope){return user?.actor===scope.actor&&user?.appearance_scope===scope.appearance&&user?.update_admin===true&&org?.id===scope.org&&org?.role===scope.role&&settingsMode==="child"&&scope.node?.isConnected}
function updatesCurrent(scope){return updatesOwned(scope)&&!document.hidden&&!app.hidden&&!foregroundCheck&&!foregroundGate}
async function updatesScreen(){
 if(user?.update_admin!==true||!org)return;
 const scope={actor:user.actor,appearance:user.appearance_scope,org:org.id,role:org.role};
 const card=el("section",{class:"panel update-panel","aria-live":"polite"},text("Получаю состояние обновлятора…"));scope.node=card;
 open("Обновления",el("div",{class:"settings-layout update-layout"},card),"Установка проверенных выпусков",null,false);
 let attempts=0,gateWaits=0,timer=null,inFlight=false,acting=false,awaiting=null,exhausted=false,closed=false,observer=null;
 const MAX_POLLS=60,BUSY_STATES=["checking","applying"];
 const value=(label,v)=>el("div",{class:"update-detail"},el("span",{},label),el("b",{},v));
 const stopTimer=()=>{if(timer!==null)clearTimeout(timer);timer=null};
 const clean=()=>{if(closed)return;closed=true;stopTimer();observer?.disconnect();document.removeEventListener('visibilitychange',wake);window.removeEventListener('focus',wake);window.removeEventListener('pagehide',clean)};
 const queue=(delay=3000)=>{stopTimer();if(closed||!updatesOwned(scope)){clean();return}if(document.hidden||foregroundGate)return;
  timer=setTimeout(()=>{timer=null;if(!updatesOwned(scope)){clean();return}if(document.hidden||foregroundGate||acting||inFlight)return;
   if(!updatesCurrent(scope)){if(++gateWaits<20)queue(500);return}gateWaits=0;void refresh()},delay)
 };
 const wake=()=>{if(!updatesOwned(scope)){clean();return}if(document.hidden){stopTimer();return}attempts=0;gateWaits=0;if(!awaiting)exhausted=false;if(!inFlight&&!acting)queue(0)};
 const advice=p=>{
  const reason=p?.advice?.reason,retryMs=Number.isSafeInteger(p?.advice?.retry_at)?p.advice.retry_at*1000:NaN,checkedMs=Date.parse(p?.checked_at);
  const msg=reason==="GITHUB_RATE_LIMITED"?"GitHub временно ограничил запросы.":reason==="GITHUB_RATE_BUDGET_LOW"?"Лимита запросов GitHub недостаточно для безопасной проверки.":reason==="ATTESTATION_TRUST_ROOT_UNAVAILABLE"?"Не удалось получить корневые сертификаты для проверки подписи.":null;
  if(p?.state!=="error"||!msg||!Number.isFinite(checkedMs)||!Number.isFinite(new Date(retryMs).getTime())||retryMs<=Date.now()||retryMs>checkedMs+7260000)return null;
  return {retryMs,message:msg+" Повторить проверку после "+new Intl.DateTimeFormat("ru-RU",{timeZone:"Asia/Yakutsk",dateStyle:"short",timeStyle:"short"}).format(new Date(retryMs))+" (Якутск)."}
 };
 const needsPoll=p=>!p||!!awaiting||p.pending===true||BUSY_STATES.includes(p.state)||p.state==='unavailable';
 const continuePoll=(p)=>{if(!needsPoll(p)){attempts=0;const a=advice(p);if(a)queue(Math.max(1000,a.retryMs-Date.now()+1000));return}if(++attempts<MAX_POLLS){queue();return}exhausted=true;if(p)renderStatus(p);else renderOffline()};
 const renderOffline=()=>card.replaceChildren(el('h2',{},'Нет связи с обновлятором'),text(exhausted?'Состояние не подтверждено. Повторите вручную.':'Сервер может перезапускаться. Повторяю проверку состояния.'),button('Повторить',()=>{attempts=0;exhausted=false;void refresh()}));
 const act=async(action,p)=>{
  if(acting||inFlight||!navigationAllowed()||!updatesCurrent(scope)||!mayLeave()||p['can_'+action]!==true||advice(p))return;
  if((!!awaiting&&!exhausted)||(action==='apply'&&(awaiting||exhausted)))return;
  if(action==='apply'&&!window.confirm('Установить проверенный выпуск? На время обновления приложение может быть недоступно.'))return;
  acting=true;stopTimer();
  try{await run(async()=>{if(!await session()||!updatesCurrent(scope))return;
   try{
    const r=await api('updates','POST',action==='apply'?{action,checked_request_id:p.request_id}:{action},null,scope.actor);
    if(!updatesOwned(scope))return;
    if(r.accepted!==true||typeof r.request_id!=='string'||!r.request_id)throw Error('Запрос не подтверждён');
    awaiting={id:r.request_id};attempts=0;exhausted=false;alert(action==='check'?'Проверка запрошена.':'Установка запрошена. Сервер проверит пакет ещё раз.');
   }catch(e){if(!updatesOwned(scope))return;if(e.status===401)throw e;if(e.status===403){clean();settingsHomeVerified();return}if(e.status===409){alert('Состояние изменилось. Проверьте ещё раз.');return}
    awaiting={id:null};attempts=0;exhausted=false;alert('Ответ на запрос не получен. Проверяю статус, не повторяя операцию.')}
  },false)}finally{acting=false;if(updatesCurrent(scope))await refresh();else if(updatesOwned(scope))queue(500)}
 };
 const renderStatus=p=>{
  const when=typeof p.checked_at==='string'&&Number.isFinite(Date.parse(p.checked_at))?new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Yakutsk',dateStyle:'short',timeStyle:'short'}).format(new Date(p.checked_at))+' (Якутск)':'—';
  const check=button('Проверить',()=>act('check',p)),apply=button('Обновить',()=>act('apply',p),true),a=advice(p);
  check.disabled=p.can_check!==true||acting||(!exhausted&&!!awaiting)||!!a;apply.disabled=p.can_apply!==true||acting||!!awaiting||exhausted||!!a;
  const trusted=!awaiting&&!p.pending&&!exhausted;
  const waiting=!!awaiting&&!exhausted&&!BUSY_STATES.includes(p.state);
  const state=p.pending===true||waiting?(awaiting?.id===null?'Ожидаю подтверждения':'Запрос принят'):(UPDATE_LABELS[p.state]||'Состояние недоступно');
  card.replaceChildren(...[el('h2',{class:'update-state'},state),value('Текущая версия',p.current_version||'—'),value('Доступная версия',trusted&&p.state==='available'&&p.stale!==true?p.available||'—':'—'),value('Последняя проверка',when),value('Автоматически',p.auto_enabled===true?'03:00 · Якутск':p.configured===true?'Отключено':'Не подключено'),
   p.state==='unconfigured'?text('Нужно один раз подключить проверяемый публичный канал обновлений на сервере.'):null,
   p.state==='held'?text('Проверьте причину остановки на сервере. Автоустановка не пропускает выпуски.'):null,
   p.stale===true&&p.state==='available'?text('Проверка устарела. Сначала проверьте выпуск снова.'):null,
   trusted&&p.state==='available'&&p.stale!==true?el('div',{class:'update-changes'},el('h3',{},'Что нового'),Array.isArray(p.changes)&&p.changes.length?el('ul',{},p.changes.map(x=>el('li',{},x))):text('Список изменений недоступен.')):null,
   a?text(a.message):null,
   exhausted?text('Завершение не подтверждено. Статус обновится при возвращении на экран; можно запустить новую проверку, если она доступна.'):null,
   el('div',{class:'update-actions'},check,apply)].filter(node=>node!==null));
 };
 const refresh=async()=>{
  if(closed||!updatesOwned(scope)){clean();return}if(!updatesCurrent(scope)||acting||inFlight)return;
  stopTimer();inFlight=true;let p;
  try{p=await api('updates','GET',null,null,scope.actor,4000)}catch(e){if(!updatesOwned(scope)){clean();return}if(!updatesCurrent(scope))return;if(e.status===401){clean();clear();login();return}if(e.status===403){clean();settingsHomeVerified();return}renderOffline();continuePoll(null);return}finally{inFlight=false}
  if(!updatesOwned(scope)){clean();return}if(!updatesCurrent(scope))return;
  if(awaiting?.id&&p.request_id===awaiting.id&&!p.pending&&!BUSY_STATES.includes(p.state)&&p.state!=='unavailable'){awaiting=null;attempts=0;exhausted=false}
  renderStatus(p);continuePoll(p);
 };
 document.addEventListener('visibilitychange',wake);window.addEventListener('focus',wake);window.addEventListener('pagehide',clean);
 if(typeof MutationObserver==='function'){observer=new MutationObserver(records=>{if(!updatesOwned(scope))clean();else if(records.some(r=>r.type==='attributes'&&r.target===app)&&updatesCurrent(scope))wake()});observer.observe(app,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']})}
 await refresh();
}
function settingsHomeVerified(){
 if(!org)return;
 settingsMode="root";settingsOrigin=null;
 const own=[settingsRow("Реквизиты организации","Название, ИНН, банковские данные","bank",settingsChild(()=>goto("profile"))),
  org.role==="owner"&&orgDemo===false?settingsRow("Печатные формы","Размер и расположение печати и подписи","stamp",settingsChild(()=>run(()=>printLayoutScreen()))):null,
  directoryImportAllowed()?settingsRow("Импорт номенклатуры","Из 1С · XLS / XLSX / CSV","box",settingsChild(directoryImportScreen)):null,
  canManageWorkspace(workspaceId)?settingsRow("Сотрудники и доступ","Роли и приглашения","people",settingsWorkspaceAction(()=>workspaceMembers(workspaceId))):null,
  workspacesEnabled()?settingsRow("Организации и аккаунт","Создать организацию, сменить аккаунт","plus",settingsChild(settingsOrgVerified)):null];
 const personal=[apKey(user?.actor)?settingsRow("Оформление","Тема, цвет, фон и размер текста","palette",settingsChild(apOpen)):null,
  settingsRow("Безопасность","Биометрия и ключи доступа","shield",settingsChild(()=>workspaceNavigation(securityScreen)))];
 const platform=platformAdmin()?settingsGroup("Администратор платформы",[settingsRow("Управление платформой","Аккаунты, пользователи, состояние","platform",settingsWorkspaceAction(platformScreen))]):null;
 const updateSettings=user?.update_admin===true?settingsGroup("Приложение",[settingsRow("Обновления","Версии и ночная автоустановка","refresh",settingsChild(()=>run(updatesScreen)))]):null;
 const content=el("div",{class:"settings-layout"},settingsGroup("Рабочий аккаунт",own),settingsGroup("Личное",personal),updateSettings,platform,el("div",{class:"settings-rows settings-exit"},settingsRow("Выйти из аккаунта",null,"logout",accountSignout,true)),el("p",{class:"settings-version"},"Версия 0.1.1-alpha35"));
 const access=el("section",{class:"panel settings-access"},el("h2",{},"Доступ"),el("b",{},ROLE[org.role]||"Пользователь"),text(org.name),platformAdmin()?el("div",{class:"settings-access-role"},el("b",{},"Администратор платформы"),text("Только техническое управление. Чужие финансовые данные недоступны.")):null);
 open("Настройки",el("div",{class:"settings-grid"},content,access),"Управление приложением и доступом",null,false)
}
function sideContents(drawer=false){
 const select=pick();select.addEventListener("change",()=>changeOrg(select.value,select));
 const active=!!settingsMode;
 return [
  el("div",{class:"side-scroll"},
   el("div",{class:"side-brand"},el("img",{src:"/brand.svg",alt:"",width:"40",height:"40"}),el("div",{class:"side-brand-copy"},el("strong",{},"Мини-1С")),drawer?icoButton("Закрыть меню","close",()=>closeDrawer()):null),
   el("div",{class:"org-picker"},workspacesEnabled()&&currentWorkspace()?text(currentWorkspace().name):null,field("Организация",select)),
   el("nav",{"aria-label":"Документы"},NAV.map((n,i)=>i===4?[el("div",{class:"side-nav-divider","aria-hidden":"true"}),navLink(...n)]:navLink(...n)))),
  el("div",{class:"side-fixed"},el("button",{type:"button",class:"navlink settings-entry"+(active?" on":""),"aria-current":active?"page":null,click:settingsNavigation},icon("gear"),el("span",{},"Настройки"),icon("right")),
   el("div",{class:"side-bottom"},el("div",{class:"role-mark"},icon("people"),el("div",{},el("b",{},ROLE[org?.role]||"Пользователь"),el("span",{},"Мой аккаунт")))))
 ]
}
function showDrawer(){if(!navigationAllowed()||drawerNode?.open)return;drawerNode=modal("Меню",el("div",{class:"drawer-inner"},sideContents(true)),{drawer:true})}
let mobilebarObserver=null,mobilebarDetachObserver=null,mobilebarScroll=null,observedMobilebar=null;
function observeMobilebar(bar){
 mobilebarObserver?.disconnect();mobilebarObserver=null;mobilebarDetachObserver?.disconnect();mobilebarDetachObserver=null;
 if(mobilebarScroll)window.removeEventListener?.("scroll",mobilebarScroll);mobilebarScroll=null;observedMobilebar=bar;
 const style=document.documentElement?.style;
 if(!style)return;
 const property="--mini-mobilebar-height";
 if(!bar){style.removeProperty(property);return}
 const update=()=>{
  if(observedMobilebar!==bar)return;
  if(!bar.isConnected){observeMobilebar(null);return}
  const height=bar.getBoundingClientRect().height;
  if(height>0)style.setProperty(property,Math.ceil(height)+"px");
  else style.removeProperty(property);
 };
 // Let top-of-page background show through; once rows scroll behind the
 // sticky header, use its existing solid chrome to prevent overlapping text.
 mobilebarScroll=()=>{if(observedMobilebar!==bar||!bar.isConnected)return;if((window.scrollY||0)<1)bar.setAttribute("data-mini-at-top","");else bar.removeAttribute("data-mini-at-top")};
 mobilebarScroll();window.addEventListener?.("scroll",mobilebarScroll,{passive:true});
 update();
 if(typeof ResizeObserver==="function"){mobilebarObserver=new ResizeObserver(update);mobilebarObserver.observe(bar)}
 // All shell replacement paths change the app's direct children. A hidden
 // desktop bar has size zero already, so ResizeObserver alone may never fire
 // when it is detached. Observe only app child replacement, never the subtree.
 if(typeof MutationObserver==="function"){mobilebarDetachObserver=new MutationObserver(()=>{if(observedMobilebar===bar&&!bar.isConnected)observeMobilebar(null)});mobilebarDetachObserver.observe(app,{childList:true})}
}
function ensureShell(){
 // Do not keep old organization data visible when account or organization changes.
 const key=user?.actor+"|"+org?.id+"|"+org?.role;
 let main=app.querySelector?.("main.mini-content");
 if(main&&shellKey===key)return main;
 closeDialogs();shellKey=key;
 main=el("main",{class:"mini-content",id:"main-content"});
 app.replaceChildren(el("aside",{class:"mini-side"},sideContents()),el("div",{class:"mini-work"},el("div",{class:"mini-mobilebar"},icoButton("Открыть меню","menu",showDrawer),el("div",{class:"mobile-brand"},el("b",{},"Счёт"),el("span",{},org.name)),el("span",{class:"mini-mode","aria-live":"polite"})),main));
 observeMobilebar(app.querySelector(".mini-mobilebar"));
 return main
}
function modeChip(){return orgProfileReady===false?chip("Нет реквизитов","amber"):orgProfileReady===true?(orgDemo===true?chip("ДЕМО","amber"):orgDemo===false?chip("Рабочая"):null):null}
function syncShell(){
 const aside=app.querySelector(".mini-side");if(aside)aside.replaceChildren(...sideContents());
 const bar=app.querySelector(".mini-mobilebar");if(bar){
  const invoice=app.querySelector(".strict-invoice"),pageTitle=invoice?app.querySelector("main h1")?.textContent:"Счёт";
  bar.classList.toggle("invoice-mobile-header",!!invoice);
  const journal=!!app.querySelector(".jr-toolbar")&&!subView&&tab==="home";
  bar.classList.toggle("jr-bar",journal);
  if(journal){
   const orgTitle=el("button",{type:"button",class:"jr-org","aria-label":"Выбрать организацию",click:showDrawer},
    el("span",{},(orgProfileReady===true&&orgDemo===true?"ДЕМО · ":"")+org.name),icon("down"));
   bar.replaceChildren(...[icoButton("Открыть меню","menu",showDrawer),orgTitle,journalAction()].filter(Boolean));return
  }
  bar.replaceChildren(...[icoButton(subView?"Назад":"Открыть меню",subView?"back":"menu",subView?backToList:showDrawer),el("div",{class:"mobile-brand"},invoice?el("h1",{tabindex:"-1"},pageTitle||"Счёт"):el("b",{},"Счёт"),el("span",{},(invoice&&orgProfileReady===true&&orgDemo===true?"ДЕМО · ":"")+org.name)),invoice?(pageTitle==="Черновик"?chip("Черновик","wait"):null):modeChip()].filter(Boolean))
 }
}
function header(title,desc="",action=null){return el("header",{class:"mini-header"},el("div",{class:"desktop-context"},org.name,modeChip()),el("div",{class:"heading-row"},el("div",{},el("h1",{tabindex:"-1"},title),desc?text(desc):null),action),)}
function focusHeading(){const mobile=app.querySelector(".mini-mobilebar.invoice-mobile-header h1");const h=mobile?.getClientRects?.().length?mobile:app.querySelector("main h1");if(h)h.focus({preventScroll:true})}
function pageAction(label,fn,k="plus"){return el("div",{class:"mini-page-action"},primary(label,fn,k))}
function backToList(){
 if(settingsMode==="child")return settingsNavigation();
 if(!navigationAllowed()||!mayLeave())return;
 if(settingsMode==="root"){
  settingsMode=null;settingsOrigin=null;tab=(settingsReturnTab==="drafts"||NAV.some(x=>x[0]===settingsReturnTab))?settingsReturnTab:"home";page=1
 }
 closeDialogs();resetEditor();return run(load)
}
function open(label,content,desc="",action=null,track=true){
 closeDialogs();resetEditor();subView=true;
 const main=ensureShell();
 main.replaceChildren(...[header(label,desc,linkButton(settingsMode==="root"?"К работе":settingsMode==="child"?"К настройкам":"К списку",backToList,"back")),content,action].filter(Boolean));
 if(track){const forms=main.querySelectorAll("form");if(forms.length){let changed=false;for(const f of forms){f.addEventListener("input",()=>{changed=true});f.addEventListener("change",()=>{changed=true})}activeDirty=()=>changed}}
 syncShell();window.scrollTo?.(0,0);focusHeading()
}
function discardInvoiceDraft(r){
 if(!navigationAllowed()||!canWrite()||tab!=="drafts"||!r?.id||!r.data)return;
 const scope={actor:user?.actor,id:org?.id,role:org?.role,revision:snapshot?.revision};
 const current=()=>user?.actor===scope.actor&&org?.id===scope.id&&org?.role===scope.role&&snapshot?.revision===scope.revision&&org?.revision===scope.revision&&tab==="drafts"&&canWrite()&&!document.hidden&&!foregroundCheck&&!foregroundGate;
 if(!current())return;
 const label="Черновик № "+r.data.number+" · "+(r.buyer||"Без названия");
 if(!window.confirm("Удалить "+label+"?"+(isDirty()?" Несохранённые изменения также будут потеряны.":"")+" Выставленные счета не затрагиваются."))return;
 return run(async()=>{
  if(!await session())return;
  if(!current())throw new ApiError(409,"revision_conflict");
  await write("drafts/discard",{draft:r.id},scope.revision)
 })
}
function invoiceRow(r,selectedId=null){
 const isDraft=tab==="drafts"&&r.data;
 const name=isDraft?(r.buyer||"Черновик № "+r.data.number):r.buyer, no=isDraft?r.data.number:r.number,d=isDraft?r.data.date:r.date;
 const money=isDraft?(r.total??null):r.total;
 const info=el("div",{class:"doc-name"},el("b",{},name||"Без названия"),el("span",{},"№ "+no+" · "+compactDate(d)));
 const tail=el("div",{class:"doc-tail"},money===null?null:el("b",{class:"mini-amount"},displayMoney(money)),isDraft?chip("Черновик"):docStatus(r));
 const inner=[el("div",{class:"doc-id"},el("b",{},"№ "+no),el("span",{},compactDate(d))),info,tail,el("div",{class:"doc-date"},isDraft?"—":compactDate(r.payment_due)),el("div",{class:"doc-state"},isDraft?chip("Черновик"):docStatus(r)),icon("right")];
 const row=isDraft&&(!canWrite()||orgProfileReady!==true)?el("div",{class:"doc-row read-only"},inner):el("button",{type:"button",class:"doc-row"+(selectedId===r.id?" selected":""),"aria-current":selectedId===r.id?"true":null,click:()=>{if(!navigationAllowed()||!mayLeave())return;run(()=>isDraft?invoiceForm(r):invoiceDetail(r.id))},"aria-label":(isDraft?"Открыть черновик № ":"Открыть счёт № ")+no},inner);
 if(isDraft&&canWrite())return el("div",{class:"draft-row-shell"},row,icoButton("Удалить черновик № "+no,"trash",()=>discardInvoiceDraft(r)));
 return row
}
function invoiceRows(data,selectedId=null){
 return el("section",{class:"panel doc-list"},el("div",{class:"doc-head"},["Документ","Контрагент","Сумма","Срок оплаты","Статус",""].map(v=>el("span",{},v))),data.rows.length?data.rows.map(r=>invoiceRow(r,selectedId)):el("div",{class:"mini-empty"},icon("doc"),el("b",{},"Пока нет записей"),text(canWrite()?"Измените фильтр или добавьте первый документ.":"Нет документов по выбранным условиям.")))
}
function renderPager(data){
 const size=["home","invoices","drafts","statement-documents"].includes(tab)?50:100;
 if(data.count<=size&&page===1)return el("p",{class:"mini-count"},data.count?"Показано "+data.rows.length+" из "+data.count:"0 документов");
 return el("div",{class:"mini-pager"},el("button",{class:"mini-icon",type:"button","aria-label":"Предыдущая страница",disabled:page===1,click:()=>{if(!navigationAllowed())return;page--;run(load)}},icon("back")),el("span",{},"Страница "+page+" · всего "+data.count),el("button",{class:"mini-icon",type:"button","aria-label":"Следующая страница",disabled:page*size>=data.count,click:()=>{if(!navigationAllowed())return;page++;run(load)}},icon("right")))
}
function showFilter(){
 if(!navigationAllowed())return;
 const monthInput=el("input",{type:"month",name:"month",value:month,required:true});
 const statusInput=choice("status",[["all","Все"],["open","Ждут оплаты"],["paid","Оплаченные"],["overdue","Просроченные"],["void","Аннулированные"]],statusFilter);
 let d;
 const filterForm=form([field("Месяц",monthInput),tab==="invoices"?field("Статус",statusInput):null],async f=>{
  const m=f.get("month");if(!/^\d{4}-\d{2}$/.test(m))throw Error("Выберите месяц");month=m;statusFilter=tab==="invoices"?f.get("status"):"all";page=1;d.close();await load()
 },"Применить");
 d=modal("Фильтры",el("div",{class:"filter-form"},filterForm))
}
function invoiceFilter(k,status){
 if(!navigationAllowed()||!mayLeave())return;
 statusFilter=status;goto(k,{keep:true})
}
function invoiceToolbar(){
 const q=el("input",{type:"search",name:"q","aria-label":"Номер или контрагент",placeholder:"Номер или контрагент",maxlength:"150",value:query});
 const f=el("form",{class:"mini-search",submit:e=>{e.preventDefault();if(!navigationAllowed()||!mayLeave())return;query=q.value.trim();page=1;run(load)}},q,el("button",{type:"submit",class:"mini-icon","aria-label":"Найти"},icon("search")));
 const tabs=[["Все","invoices","all"],["Черновики","drafts","all"],["К оплате","invoices","open"],["Оплачены","invoices","paid"]].map(([label,k,status])=>{
  const selected=tab===k&&(k==="drafts"||statusFilter===status);
  return el("button",{type:"button",class:selected?"on":"","aria-pressed":String(selected),click:()=>invoiceFilter(k,status)},label)
 });
 return el("div",{class:"invoice-toolbar work-invoice-toolbar"},el("div",{class:"searchbar"},f,icoButton("Фильтры"+(statusFilter!=="all"?" (активны)":""),"filter",showFilter)),el("div",{class:"mini-tabs work-invoice-tabs",role:"group","aria-label":"Тип документов"},tabs),tab==="invoices"&&["overdue","void"].includes(statusFilter)?linkButton("Сбросить статус",()=>invoiceFilter("invoices","all")):null)
}
const documentCount=n=>String(n)+" "+(n%100>=11&&n%100<=14?"документов":n%10===1?"документ":n%10>=2&&n%10<=4?"документа":"документов");
function readinessWarning(){return orgProfileReady===false?el("p",{class:"setup-warning"},org.role==="owner"?"Заполните реквизиты организации, чтобы выставлять документы.":"Реквизиты не настроены. Обратитесь к владельцу организации."):null}
function newInvoiceAction(){if(orgProfileReady!==true)return org.role==="owner"?pageAction("Настроить реквизиты",()=>goto("profile"),"bank"):null;return canWrite()?pageAction("Новый счёт",()=>run(()=>invoiceForm())):null}
function newStatementAction(){
 if(!canWrite())return null;
 const scope=realScope();
 const current=()=>navigationAllowed()&&tab==="statement-documents"&&canWrite()&&currentDocumentScope(scope);
 return pageAction("Создать акт сверки",()=>{if(current())journalBuyer(buyer=>{if(current()&&buyer?.id)statementForm(buyer)},"",{includeArchived:true})},"plus");
}
function render(){
 if(pending){renderPending();return}
 resetEditor();const content=ensureShell(),data=snapshot;syncShell();
 if(tab==="realizations"){renderRealizations(content,data);return}
 if(tab==="home"){renderJournal(content,data);return}
 const head=HEADS[tab]||"Счёт",action=["invoices","drafts"].includes(tab)?newInvoiceAction():tab==="statement-documents"?newStatementAction():canWrite()&&tab!=="profile"&&!catalogPendingMode()?pageAction(({invoices:"Новый счёт",drafts:"Новый счёт",buyers:"Добавить контрагента",catalog:"Добавить позицию"})[tab],()=>run(async()=>{if(["invoices","drafts"].includes(tab))await invoiceForm();else if(tab==="buyers")await buyerForm();else catalogForm()})):null;
 content.replaceChildren(header(head,["invoices","drafts"].includes(tab)?documentCount(data.count)+" · "+monthLabel(month):"",action));
 if(tab==="profile"){settingsMode="child";subView=true;syncShell();const pp=profilePanel(data);content.replaceChildren(header(head,"",linkButton("К настройкам",backToList,"back")),pp);let changed=false;for(const f of pp.querySelectorAll("form,.print-images-panel")){f.addEventListener("input",()=>{changed=true});f.addEventListener("change",()=>{changed=true})}activeDirty=()=>changed;return}
 if(["invoices","drafts"].includes(tab)){content.append(...[readinessWarning(),invoiceToolbar(),invoiceRows(data),renderPager(data)].filter(Boolean));return}
 if(tab==="catalog"){content.append(catalogImportToolbar(data));if(catalogPendingMode()){content.append(renderCatalogPending(data),renderPager(data));return}}
 const list=panel();
 if(tab==="buyers"&&canWrite())content.append(el("p",{class:"mini-count inn-list-hint"},"Добавьте контрагента или откройте его карточку, чтобы найти реквизиты по ИНН."));
 if(!data.rows.length)list.append(el("div",{class:"mini-empty"},icon("doc"),el("b",{},"Пока нет записей")));
 for(const r of data.rows){
  if(tab==="buyers")list.append(el("button",{type:"button",class:"record-row","aria-label":r.name,click:()=>actionMenu(r.name,[["Договоры",()=>run(()=>partyContracts(r)),"doc"],["Сверка",()=>run(()=>statementForm(r)),"balance"],...(canWrite()?[["Изменить",()=>run(async()=>buyerForm(r)),"doc"]]:[])])},el("div",{},el("b",{},r.name),text(r.archived?"Архив":r.details?.inn||"")),icon("right")));
  else if(tab==="catalog")list.append(el(canWrite()?"button":"div",{type:canWrite()?"button":null,class:"record-row",click:canWrite()?()=>run(async()=>catalogForm(r)):null},el("div",{},el("b",{},r.name),text(r.unit+" · "+(r.archived?"Архив":r.code))),el("b",{class:"mini-amount"},displayMoney(r.price)),canWrite()?icon("right"):null));
  else if(tab==="statement-documents")list.append(el("button",{type:"button",class:"record-row",click:()=>run(()=>savedStatement(r.id))},el("div",{},el("b",{},"Акт № "+r.number+" · "+r.buyer),text(r.from+" — "+r.to)),el("b",{class:"mini-amount"},displayMoney(r.end)),icon("right")))
 }
 content.append(list,renderPager(data))
}

function profilePanel(d){
 const p=d.profile||{name:org.name,vat:"none",days:7};const labels={name:"Наименование",inn:"ИНН",kpp:"КПП",address:"Адрес",bank:"Банк",bic:"БИК",acc:"Расчётный счёт",corr:"Корр. счёт",sign:"Подписант"};
 if(org.role!=="owner")return panel(text(p.name),text("Редактировать реквизиты может владелец."));
 const signerLabels={seller_position:["Должность подписанта актов / УПД",90],seller_name:["ФИО подписанта актов / УПД",90],seller_authority:["Основание полномочий подписанта",190]},signers=d.realization_defaults||{};
 let profileDirty=false;const details=panel(text(d.demo===true?"Демонстрационная организация. Реальные реквизиты запрещены.":"Проверка контрольных цифр не подтверждает принадлежность счёта."),form([Object.entries(labels).map(([k,v])=>fieldText(v,k,p[k]||"",k==="name")),field("НДС",choice("vat",["none","0","5","7","10","22"].map(v=>[v,v==="none"?"Без НДС":v+"%"]),p.vat)),field("Дней на оплату",input("days",p.days,"number")),field("Режим",choice("demo",[["true","Демо"],["false","Рабочий"]],String(d.demo??!workspacesEnabled()))),el("h2",{},"Подписант актов и УПД по умолчанию"),text("Укажите фактические данные представителя своей организации. Будут предложены только в новых черновиках актов и УПД; можно изменить или очистить перед сохранением. Оставьте все поля пустыми, если хотите отказаться от автозаполнения."),Object.entries(signerLabels).map(([k,[label,maxlength]])=>field(label,el("input",{type:"text",name:"realization_"+k,value:signers[k]||"",maxlength})))],f=>write("profile",{profile:{...Object.fromEntries(Object.keys(labels).map(k=>[k,f.get(k)])),vat:f.get("vat"),days:Number(f.get("days"))},demo:f.get("demo")==="true",realization_defaults:Object.fromEntries(Object.keys(signerLabels).map(k=>[k,f.get("realization_"+k)]))})));
 const original=details.querySelector("form");original.addEventListener("input",()=>profileDirty=true);original.addEventListener("change",()=>profileDirty=true);
 if(d.demo!==true)installOwnProfileLookup(original,p.inn||'');
 if(d.demo===false)details.append(printImagesPanel(d,()=>profileDirty));return details;
}
function installOwnProfileLookup(formNode,savedInn){
 const keys=['name','inn','kpp','address'],controls=Object.fromEntries(keys.map(k=>[k,formNode.elements.namedItem(k)])),mode=formNode.elements.namedItem('demo');
 const scope={actor:user?.actor,appearanceScope:user?.appearance_scope,id:org?.id,workspaceId:org?.workspace_id,revision:snapshot?.revision};
 const current=()=>user?.actor===scope.actor&&user?.appearance_scope===scope.appearanceScope&&org?.id===scope.id&&org?.workspace_id===scope.workspaceId&&(!workspacesEnabled()||canManageWorkspace(scope.workspaceId))&&org?.role==='owner'&&org?.revision===scope.revision&&snapshot?.revision===scope.revision&&tab==='profile'&&formNode.isConnected&&app.contains(formNode)&&mode.value==='false'&&!document.hidden&&!app.hidden&&!foregroundCheck&&!foregroundGate;
 const values=()=>Object.fromEntries(keys.map(k=>[k,controls[k].value]));
 const same=before=>keys.every(k=>controls[k].value===before[k]);
 async function revalidate(){
  if(!current())return false;
  try{if(!await session())return false}catch{app.hidden=true;closeDialogs();recoveryGate();return false}
  if(!current()){closeDialogs();alert('Доступ или данные организации изменились. Повторите поиск.');return false}return true
 }
 async function search(){
  if(!current()){alert('Поиск доступен только в рабочей организации.');return}
  const expected=lookupInput(controls),before=values();
  if(savedInn&&savedInn!==expected.inn){alert('ИНН уже сохранён для другой организации. Создайте отдельную организацию.');return}
  if(!await revalidate()||!same(before))return;
  try{
   const result=await api('orgs/'+scope.id+'/profile-lookup','POST',expected.kpp?expected:{inn:expected.inn},null,scope.actor);
   if(!current()||!same(before)||!await revalidate()||!same(before))return;
   if(result.revision!==scope.revision){alert('Данные изменились. Повторите поиск.');return}
   const rows=lookupMatches(result,expected.inn,expected.kpp);
   if(!rows.length){alert('Организация не найдена. Проверьте ИНН или заполните реквизиты вручную.');return}
   let dialog;
   const cards=rows.map(r=>{
    const [status,tone]=LOOKUP_STATUS[r.status],next={name:r.name,inn:r.inn,kpp:r.kpp,address:r.inn.length===10&&r.address?r.address:before.address};
    const labels={name:'Наименование',inn:'ИНН',kpp:'КПП',address:'Адрес'};
    const changes=keys.filter(k=>before[k]!==next[k]).map(k=>text(labels[k]+': '+(before[k]||'—')+' → '+(next[k]||'—')));
    return el('article',{class:'lookup-result'},el('div',{class:'lookup-result-meta'},chip(status,tone),el('span',{},LOOKUP_BRANCH[r.branch])),el('b',{},r.name),text('ИНН '+r.inn+(r.kpp?' · КПП '+r.kpp:'')),text(r.address||'Адрес не предоставлен; ручное поле сохранится.'),changes.length?changes:text('Новых реквизитов нет.'),r.status!=='ACTIVE'?el('p',{class:'lookup-caution'},'Проверьте статус перед оформлением документов.'):null,el('button',{type:'button',class:'btn soft lookup-fill',click:()=>{if(!navigationAllowed())return;run(async()=>{if(!dialog?.open||!await revalidate()||!dialog.open||!same(before)){alert('Реквизиты изменились. Повторите поиск.');return}for(const k of keys)if(controls[k].value!==next[k]){controls[k].value=next[k];controls[k].dispatchEvent(new Event('input',{bubbles:true}))}dialog.close();alert(changes.length?'Реквизиты заполнены в форме. Проверьте и сохраните вручную.':(r.branch==='INDIVIDUAL'?'ИП найден.':'Организация найдена.')+' Новых реквизитов нет. Недостающие данные заполните вручную.')})}},icon('check'),changes.length?'Использовать указанные реквизиты':'Готово'))
   });
   dialog=modal('Реквизиты своей организации',el('div',{class:'lookup-results'},text('Выберите запись. Изменения ниже применятся только к форме; банк, счета, БИК, НДС и подписант не изменятся.'),result.limited?text('Список может быть неполным. Укажите точный КПП.'):null,cards))
  }catch(e){if(e.status===401)throw e;if(current())alert(e.code==='profile_inn_mismatch'?'ИНН уже сохранён для другой организации. Создайте отдельную организацию.':lookupFailure(e))}
 }
 controls.inn.setAttribute('inputmode','numeric');controls.inn.setAttribute('maxlength','12');controls.kpp.setAttribute('inputmode','numeric');controls.kpp.setAttribute('maxlength','9');
 const find=el('button',{type:'button',class:'btn soft inn-lookup-button',click:()=>{if(navigationAllowed())run(search)}},icon('search'),'Найти по ИНН');
 const slot=el('div',{class:'inn-lookup-field'},find);controls.inn.closest('label').after(slot);
 const visibility=()=>{slot.hidden=mode.value!=='false'};mode.addEventListener('change',visibility);visibility()
}
async function preparePrintImage(file){
 if(!file||file.size>8*1024*1024||!["image/png","image/jpeg"].includes(file.type))throw Error("Выберите PNG или JPEG до 8 МБ");
 if(file.size<=81920)return file;
 if(typeof createImageBitmap!=="function")throw Error("Этот браузер требует PNG/JPEG до 80 КБ");
 const image=await createImageBitmap(file);
 try{
  if(image.width*image.height>16000000)throw Error("Изображение слишком большое");
  for(const size of [600,480,360,240]){
   const factor=Math.min(1,size/Math.max(image.width,image.height)),canvas=document.createElement("canvas");
   canvas.width=Math.max(1,Math.round(image.width*factor));canvas.height=Math.max(1,Math.round(image.height*factor));
   canvas.getContext("2d").drawImage(image,0,0,canvas.width,canvas.height);
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,file.type,.85));
   if(blob&&blob.size<=81920)return blob
  }
  throw Error("Слишком сложное изображение. Уменьшите файл до 80 КБ.")
 }finally{image.close()}
}
async function printLayoutScreen(initial="invoice"){
 if(org?.role!=="owner"||orgDemo!==false||!snapshot)return;
 const scope={actor:user.actor,id:org.id,revision:snapshot.revision,appearance:user.appearance_scope};
 const same=()=>user?.actor===scope.actor&&user?.appearance_scope===scope.appearance&&org?.id===scope.id&&org.role==="owner"&&snapshot?.revision===scope.revision&&org.revision===scope.revision&&!document.hidden;
 if(!await session()||!same())throw new ApiError(409,"revision_conflict");
 const state=await api(base()+"print-layouts","GET",null,null,scope.actor);
 if(!same()||state.revision!==scope.revision||state.issuance_enabled!==true)throw new ApiError(409,"revision_conflict");
 const names={invoice:"Счёт","act-copy":"Акт","upd2-copy":"УПД"};
 const keys=["x","y","w","h"], labels={x:"X, мм",y:"Y, мм",w:"Ширина, мм",h:"Высота, мм"};
 const elementNames={stamp:"Печать",signature:"Подпись"};
 let chosen=initial in names?initial:"invoice",kind="stamp",zoom=100,data=null,changed=false;
 const host=el("section",{class:"layout-designer"}), paperArea=el("div",{class:"layout-paper-area"}), tools=el("section",{class:"panel layout-tools"}), error=el("p",{class:"layout-validation",role:"status","aria-live":"polite"});
 const selector=choice("form",Object.entries(names),chosen);
 const chooseKind=el("div",{class:"layout-elements"}), fields=el("div",{class:"layout-fields"}), zoomLabel=el("span",{},"100%");
 const label=el("p",{class:"layout-note"},"Настройки формы действуют только для явно выбранных новых изображений при подготовке документа. Ранее оформленные документы не изменяются. Образцы графические, не электронные подписи.");
 const paper=el("div",{class:"layout-paper","aria-label":"Синтетический лист A4"}), sampleHeader=el("div",{class:"layout-paper-header"}), graphicRegion=el("div",{class:"layout-region"}), boxes={};
 paper.append(sampleHeader,graphicRegion,el("div",{class:"layout-paper-footer"},"Графические образцы · не электронные подписи"));
 paperArea.append(paper);
 const validData=(value)=>{
  const region=state.forms[chosen].region,[rx,ry,rw,rh]=region;
  for(const name of ["stamp","signature"]){const {x,y,w,h}=value[name];if(![x,y,w,h].every(Number.isSafeInteger)||w<50||h<50||x<rx||y<ry||x+w>rx+rw||y+h>ry+rh)return false}
  const a=value.stamp,b=value.signature;return a.x+a.w<=b.x||b.x+b.w<=a.x||a.y+a.h<=b.y||b.y+b.h<=a.y;
 };
 const drawRect=(n,r)=>{const [w,h]=state.forms[chosen].page;n.style.left=100*r.x/w+"%";n.style.top=100*r.y/h+"%";n.style.width=100*r.w/w+"%";n.style.height=100*r.h/h+"%";};
 function draw(){
  const cfg=state.forms[chosen],[pw,ph]=cfg.page,[x,y,w,h]=cfg.region;
  paper.style.aspectRatio=pw+"/"+ph;paper.style.width=zoom+"%";
  sampleHeader.replaceChildren(el("b",{},names[chosen]+" · образец расположения"),el("span",{},"ОБРАЗЕЦ · НЕ ДЛЯ ОПЛАТЫ · НЕ ПОДПИСАН"),el("small",{},"Отдельный графический лист"));
  drawRect(graphicRegion,{x,y,w,h});
  const ok=validData(data);
  for(const name of Object.keys(boxes)){if(ok)drawRect(boxes[name],data[name]);boxes[name].classList.toggle("selected",name===kind)}
  error.textContent=ok?"":"Изображения должны быть внутри выделенной области и не пересекаться.";
  save.disabled=!ok;preview.disabled=!ok;zoomLabel.textContent=zoom+"%";
 }
 function editFields(){
  fields.replaceChildren(...keys.map(k=>{
   const n=el("input",{type:"number",inputmode:"decimal",min:0,max:300,step:.1,value:(data[kind][k]/10).toFixed(1),required:true,"aria-label":elementNames[kind]+" "+labels[k]});
   n.addEventListener("input",()=>{const v=n.value.trim();data[kind][k]=/^\d+(?:\.\d)?$/.test(v)&&v.length<7?Math.round(Number(v)*10):NaN;changed=true;draw()});
   return field(labels[k],n);
  }));
  chooseKind.replaceChildren(...Object.entries(elementNames).map(([k,v])=>el("button",{type:"button",class:"btn "+(kind===k?"primary":"soft"),"aria-pressed":kind===k,click:()=>{kind=k;editFields();draw()}},v)));
 }
 function selectForm(value){
  chosen=value;selector.value=value;data=JSON.parse(JSON.stringify(state.forms[value].payload));changed=false;kind="stamp";editFields();draw();
 }
 for(const name of Object.keys(elementNames)){
  const mark=el("div",{class:"layout-mark layout-mark-"+name,role:"button",tabindex:0,"aria-label":"Переместить "+elementNames[name]},el("span",{},elementNames[name]),el("i",{class:"layout-handle","aria-hidden":"true"}));
  boxes[name]=mark;paper.append(mark);
  mark.addEventListener("keydown",ev=>{if(!["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].includes(ev.key))return;ev.preventDefault();const delta={ArrowUp:[0,-10],ArrowDown:[0,10],ArrowLeft:[-10,0],ArrowRight:[10,0]}[ev.key];kind=name;const next={...data[name],x:data[name].x+delta[0],y:data[name].y+delta[1]},value={...data,[name]:next};if(validData(value)){data=value;changed=true;editFields();draw()}});
  mark.addEventListener("pointerdown",ev=>{
   if(ev.button!==0||busy||!same())return;ev.preventDefault();kind=name;editFields();draw();
   const resize=ev.target.classList.contains("layout-handle"),start={...data[name]},rect=paper.getBoundingClientRect(),[pw,ph]=state.forms[chosen].page,x0=ev.clientX,y0=ev.clientY,id=ev.pointerId;
   mark.setPointerCapture(id);
   const move=e=>{if(e.pointerId!==id||!same())return;const dx=Math.round((e.clientX-x0)*pw/rect.width),dy=Math.round((e.clientY-y0)*ph/rect.height);
    const next=resize?{...start,w:start.w+dx,h:start.h+dy}:{...start,x:start.x+dx,y:start.y+dy};const value={...data,[name]:next};if(validData(value)){data=value;changed=true;editFields();draw()}};
   const end=e=>{if(e.pointerId!==id)return;mark.removeEventListener("pointermove",move);mark.removeEventListener("pointerup",end);mark.removeEventListener("pointercancel",end)};
   mark.addEventListener("pointermove",move);mark.addEventListener("pointerup",end);mark.addEventListener("pointercancel",end)
  });
 }
 selector.addEventListener("change",()=>{if(changed&&!window.confirm("Потерять несохранённый макет?")){selector.value=chosen;return}selectForm(selector.value)});
 const save=button("Сохранить макет",()=>run(async()=>{if(!same()||!validData(data))throw Error("Проверьте макет и обновите данные");await write("print-layouts",{form:chosen,payload:data},scope.revision)}),true);
 const preview=button("PDF-предпросмотр",()=>run(async()=>{if(!same()||!validData(data))throw Error("Проверьте макет");const q=new URLSearchParams({form:chosen,payload:JSON.stringify(data)});await downloadPDF("print-layouts/preview?"+q,scope.revision,"layout-sample.pdf")}));
 tools.append(el("h2",{},"Элементы"),chooseKind,fields,error,row(button("Сбросить",()=>{data=JSON.parse(JSON.stringify(state.forms[chosen].default));changed=true;editFields();draw()}),save),preview);
 const zoomBar=row(button("−",()=>{zoom=Math.max(50,zoom-25);draw()}),zoomLabel,button("+",()=>{zoom=Math.min(175,zoom+25);draw()}));
 host.append(label,field("Форма",selector),el("div",{class:"layout-columns"},el("section",{class:"panel layout-preview"},zoomBar,paperArea),tools));
 open("Печатные формы",host,"Конструктор размера и расположения",null,false);activeDirty=()=>changed;selectForm(chosen)
}
function printImagesPanel(d,profileDirty){
 const section=el("details",{class:"print-images-panel"},el("summary",{},"Печать и подпись"),text("Изображения для печатного счёта, не электронная подпись. PNG/JPEG до 8 МБ, крупные изображения уменьшаются. Новые изображения не изменяют уже выставленные счета."));
 for(const [kind,label] of [["stamp","Печать"],["signature","Подпись"]]){
  const file=el("input",{type:"file",accept:"image/png,image/jpeg","aria-label":label});
  const scope={actor:user?.actor,id:org?.id,revision:snapshot?.revision};
  const valid=()=>user?.actor===scope.actor&&org?.id===scope.id&&org?.role==="owner"&&snapshot?.revision===scope.revision&&file.isConnected&&!document.hidden;
  section.append(el("section",{class:"print-image-row"},el("b",{},label+" · "+(d.print_assets?.[kind]?"сохранено":"не задано")),file,
   button("Сохранить: "+label,()=>run(async()=>{
    if(profileDirty())throw Error("Сначала сохраните реквизиты");
    const f=await preparePrintImage(file.files?.[0]);
    const bytes=new Uint8Array(await f.arrayBuffer());if(!valid())throw Error("Организация изменилась");
    let raw="";for(const b of bytes)raw+=String.fromCharCode(b);
    await write("print-assets",{kind,mime:f.type,image:btoa(raw)},scope.revision)
   })),d.print_assets?.[kind]?button("Убрать: "+label,()=>run(async()=>{
    if(profileDirty()||!valid())throw Error("Сначала сохраните реквизиты");
    if(confirm("Убрать изображение для новых счетов? Старые счета не изменятся."))await write("print-assets",{kind,mime:null,image:null},scope.revision)
   })):null))
 }
 return section
}
const LOOKUP_STATUS={
 ACTIVE:["Действующий","green"],
 LIQUIDATING:["В процессе ликвидации","red"],
 LIQUIDATED:["Деятельность прекращена","red"],
 BANKRUPT:["Банкротство","red"],
 REORGANIZING:["Реорганизация","amber"]
};
const LOOKUP_BRANCH={MAIN:"Головная организация",BRANCH:"Филиал",INDIVIDUAL:"Индивидуальный предприниматель"};
const lookupRoleAllowed=()=>canWrite()&&orgProfileReady===true&&orgDemo===false;
function buyerLookupScope(formNode){
 return {actor:user?.actor,id:org?.id,role:org?.role,revision:snapshot?.revision,formNode}
}
function buyerLookupCurrent(scope){
 return !!scope&&user?.actor===scope.actor&&org?.id===scope.id&&org?.role===scope.role&&snapshot?.revision===scope.revision&&org?.revision===scope.revision&&tab==="buyers"&&scope.formNode?.isConnected&&app.contains(scope.formNode)&&lookupRoleAllowed()
}
function lookupText(value,max,empty=false){
 return typeof value==="string"&&value.length<=max&&(empty||value.trim().length>0)&&!/[\x00-\x1f\ud800-\udfff]/u.test(value)
}
function lookupMatches(data,inn,kpp=""){
 // Validate the narrow public result again before any display or form fill. Never trust arbitrary provider properties.
 if(!data||!Number.isSafeInteger(data.revision)||!Array.isArray(data.found)||data.found.length>10||typeof data.limited!=="boolean")throw new ApiError(502,"lookup_bad_response");
 for(const r of data.found){
  if(!r||!lookupText(r.name,150)||!lookupText(r.address,190,true)||r.inn!==inn||
    typeof r.status!=="string"||typeof r.branch!=="string"||typeof r.kpp!=="string"||!Object.prototype.hasOwnProperty.call(LOOKUP_STATUS,r.status)||!Object.prototype.hasOwnProperty.call(LOOKUP_BRANCH,r.branch)||
    (inn.length===10?(!/^[0-9]{9}$/.test(r.kpp)||r.kpp==="000000000"||r.branch==="INDIVIDUAL"):(r.kpp!==""||r.branch!=="INDIVIDUAL"))||
    (kpp&&r.kpp!==kpp))throw new ApiError(502,"lookup_bad_response");
 }
 return data.found.map(r=>({name:r.name,inn:r.inn,kpp:r.kpp,address:r.address,status:r.status,branch:r.branch}))
}
function lookupInput(controls){
 const inn=controls.inn.value.trim(),kpp=controls.kpp.value.trim();
 if(!/^(?:[0-9]{10}|[0-9]{12})$/.test(inn))throw Error("Введите ИНН из 10 или 12 цифр.");
 if(kpp&&(inn.length===12||!/^[0-9]{9}$/.test(kpp)||kpp==="000000000"))throw Error("Для организации укажите КПП из 9 цифр. Для ИП оставьте КПП пустым.");
 return {inn,kpp};
}
async function revalidateBuyerLookup(scope){
 // Network checks and visibility boundaries keep any result out of another organization or a hidden screen.
 if(document.hidden||app.hidden||foregroundCheck||foregroundGate||!buyerLookupCurrent(scope))return false;
 try{
  if(!await session())return false;
 }catch{
  app.hidden=true;closeDialogs();recoveryGate();return false
 }
 if(user?.actor!==scope.actor||org?.id!==scope.id||org?.role!==scope.role){snapshot=null;chooseOrg();alert("Доступ к организации изменился.");return false}
 if(!buyerLookupCurrent(scope)){alert("Данные изменились. Проверьте актуальные реквизиты перед повторным поиском.");return false}
 return !document.hidden&&!app.hidden&&!foregroundCheck&&!foregroundGate
}
function fillBuyerFromLookup(scope,controls,result,expected){
 if(!buyerLookupCurrent(scope)||controls.inn.value.trim()!==expected.inn||controls.kpp.value.trim()!==expected.kpp)return false;
 // Explicitly copy only the four legal identity fields; phone, email, contract, and every other field are left untouched.
 for(const k of ["name","inn","kpp","address"]){
  if(controls[k].value!==result[k]){controls[k].value=result[k];controls[k].dispatchEvent(new Event("input",{bubbles:true}))}
 }
 return true
}
function showBuyerLookupMatches(scope,controls,expected,rows,limited){
 let dialog;
 const cards=rows.map(r=>{
  const [status,tone]=LOOKUP_STATUS[r.status];
  return el("article",{class:"lookup-result"},el("div",{class:"lookup-result-meta"},chip(status,tone),el("span",{},LOOKUP_BRANCH[r.branch])),
   el("b",{class:"lookup-result-name"},r.name),
   text("ИНН "+r.inn+(r.kpp?" · КПП "+r.kpp:"")),
   text(r.address||"Адрес не указан"),
   r.status!=="ACTIVE"?el("p",{class:"lookup-caution"},"Проверьте статус перед оформлением новых документов."):null,
   el("button",{type:"button",class:"btn soft lookup-fill","aria-label":"Заполнить "+r.name+(r.kpp?", КПП "+r.kpp:""),click:()=>{
    if(!navigationAllowed())return;
    run(async()=>{
     if(!await revalidateBuyerLookup(scope))return;
     if(!fillBuyerFromLookup(scope,controls,r,expected)){alert("Реквизиты изменились. Повторите поиск.");return}
     dialog.close();alert("Реквизиты заполнены. Проверьте их и сохраните контрагента.")
    })
   }},icon("check"),"Заполнить"))
 });
 dialog=modal("Контрагенты по ИНН",el("div",{class:"lookup-results"},text("Выберите нужную организацию или филиал. Данные не сохраняются автоматически."),limited?el("p",{class:"lookup-caution"},"Список может быть неполным. Укажите точный КПП и повторите поиск."):null,cards));
}
function lookupFailure(e){
 const messages={
 invalid_inn:"Некорректный ИНН. Проверьте цифры и повторите поиск.",
 invalid_kpp:"Некорректный КПП. Проверьте цифры и повторите поиск.",
 lookup_throttled:"Лимит запросов исчерпан. Попробуйте позже или заполните реквизиты вручную.",
 lookup_bad_response:"Сервис вернул неполные или некорректные данные. Заполните реквизиты вручную."
 };
 return messages[e.code]||(e.status===400?"Проверьте ИНН и КПП.":e.status===429?"Лимит запросов исчерпан. Попробуйте позже.":e.status===502?"Сервис вернул некорректные данные. Заполните реквизиты вручную.":"Поиск сейчас недоступен. Введённые данные сохранены в форме; реквизиты можно заполнить вручную.")
}
async function lookupBuyer(scope,controls){
 if(!buyerLookupCurrent(scope))return;
 const expected=lookupInput(controls),body=expected.kpp?expected:{inn:expected.inn};
 try{
  const result=await api("orgs/"+scope.id+"/counterparty-lookup","POST",body,null,scope.actor);
  if(!buyerLookupCurrent(scope)||document.hidden||app.hidden||foregroundCheck||foregroundGate)return;
  if(!await revalidateBuyerLookup(scope))return;
  if(result.revision!==scope.revision){alert("Данные изменились. Проверьте актуальную версию перед поиском.");return}
  const rows=lookupMatches(result,expected.inn,expected.kpp);
  if(!rows.length){alert(result.limited?"Точный филиал не найден. Укажите КПП или заполните вручную.":"Контрагент не найден. Проверьте ИНН или заполните вручную.");return}
  if(controls.inn.value.trim()!==expected.inn||controls.kpp.value.trim()!==expected.kpp)return;
  showBuyerLookupMatches(scope,controls,expected,rows,result.limited)
 }catch(e){
  if(e.status===401)throw e;
  if(document.hidden||app.hidden||foregroundCheck||foregroundGate)return;
  if([403,404].includes(e.status)&&!await revalidateBuyerLookup(scope))return;
  if(buyerLookupCurrent(scope))alert(lookupFailure(e))
 }
}
function contractTabs(r,selected){
 const switchTo=(which)=>{if(!navigationAllowed()||!mayLeave())return;run(()=>which==="contracts"?partyContracts(r):which==="details"?buyerForm(r):partyDocuments(r))};
 return el("div",{class:"panel contract-tabs",role:"group","aria-label":"Карточка контрагента"},[["details","Реквизиты"],["contracts","Договоры"],["documents","Документы"]].map(([key,label])=>el("button",{type:"button",class:key===selected?"on":"","aria-pressed":String(key===selected),click:()=>switchTo(key)},label)));
}
function partyDocuments(r){
 tab="home";page=1;Object.assign(journalState(),{party:r.id,register:"invoices",from:"",to:"",q:"",missing:false});return load();
}
function contractHeading(c){return (c.number.toLowerCase()==="б/н"?"б/н":"№ "+c.number)+" от "+shortDate(c.date)}
function contractPath(party){return "parties/"+encodeURIComponent(party)+"/contracts"}
// An obsolete picker/editor callback is not a permission or revision change.
// Recheck the UI identity after every await before allowing realHide().
async function readContractData(scope,path,live){
 if(!live()||!currentDocumentScope(scope))return null;
 let result;
 try{result=await api("orgs/"+scope.id+"/"+path,"GET",null,null,scope.actor)}
 catch(e){if(live()&&currentDocumentScope(scope)&&[403,404].includes(e.status))realHide();throw e}
 if(!live()||!currentDocumentScope(scope))return null;
 if(!await session()||!live())return null;
 if(!currentDocumentScope(scope)||result.revision!==scope.revision){if(!document.hidden&&!foregroundCheck&&!foregroundGate)realHide();return null}
 return result
}
function contractRow(c,select,chosen=false){
 return el("button",{type:"button",class:"contract-row"+(chosen?" selected":""),click:select},el("span",{class:"contract-row-copy"},el("strong",{},contractHeading(c)),el("span",{},c.name)),c.preferred?chip("Основной","green"):c.archived?chip("В архиве","neutral"):null,icon(chosen?"check":"right"));
}
async function partyContracts(r,pg=1){
 const s=realScope(),root=el("div",{class:"contract-card"}),live=()=>root.isConnected,current=()=>currentDocumentScope(s)&&live();
 open(r.name,root,"Контрагенты / Карточка");
 root.append(contractTabs(r,"contracts"),panel(text("Загрузка договоров…")));
 const data=await readContractData(s,contractPath(r.id)+"?page="+pg,live);
 if(!data||!current()||data.party!==r.id)return;
 const active=await readContractData(s,contractPath(r.id)+"?active=1&page=1",live);
 if(!active||!current()||active.party!==r.id)return;
 const writable=canWrite()&&!data.archived,activeRows=data.rows.filter(c=>!c.archived),archivedRows=data.rows.filter(c=>c.archived);
 const edit=c=>{
  if(!navigationAllowed()||!current())return;
  if(!writable)return;
  let dialog;const preferred=el("input",{type:"checkbox",name:"preferred"});preferred.checked=!!c?.preferred;
  const save=(details)=>run(async()=>{if(!current()||!canWrite()||!await session()||!current())return;await write(contractPath(r.id),{contract:c?.id||null,details},s.revision,()=>partyContracts(r,pg));});
  const f=el("form",{class:"mini-form",submit:e=>{e.preventDefault();if(!navigationAllowed()||!current()||!f.reportValidity())return;const v=new FormData(f);save({number:v.get("number"),date:v.get("date"),name:v.get("name"),archived:!!c?.archived,preferred:!c?.archived&&preferred.checked})}},fieldText("Номер (или б/н)","number",c?.number||""),field("Дата",input("date",c?.date||dateNow(),"date")),fieldText("Название / предмет","name",c?.name||""),c?.archived?null:field("Основной",preferred),el("button",{type:"submit",class:"btn primary"},"Сохранить"),c?button(c.archived?"Восстановить":"В архив",()=>{if(navigationAllowed()&&window.confirm(c.archived?"Восстановить договор?":"Переместить договор в архив?"))save({number:c.number,date:c.date,name:c.name,archived:!c.archived,preferred:false})}):null,button("Отмена",()=>dialog.close()));
  f.elements.number.maxLength=60;f.elements.name.maxLength=140;
  dialog=modal(c?"Договор":"Новый договор",f);
 };
 const rows=(items)=>items.map(c=>writable?contractRow(c,()=>edit(c)):el("div",{class:"contract-row"},el("span",{class:"contract-row-copy"},el("strong",{},contractHeading(c)),el("span",{},c.name)),c.preferred?chip("Основной","green"):c.archived?chip("В архиве"):null));
 const activeCount=data.archived?null:active.count,archivedCount=data.archived?null:data.count-active.count;
 root.replaceChildren(contractTabs(r,"contracts"),panel(el("div",{class:"contract-heading"},el("h2",{},"Договоры"),writable?primary("Добавить",()=>edit(null)):null),
  text("Действующие"+(activeCount===null?"":" · "+activeCount)),...rows(activeRows),!activeRows.length?text("На этой странице нет действующих договоров."):null,
  expandable("Архив"+(archivedCount===null?"":" · "+archivedCount),null,el("div",{},...rows(archivedRows),!archivedRows.length?text("На этой странице нет архивных договоров."):null),true,"contract-archive"),
  data.count>100?row(pg>1?button("Назад",()=>run(()=>partyContracts(r,pg-1))):null,text("Страница "+pg+" из "+Math.ceil(data.count/100)),pg*100<data.count?button("Далее",()=>run(()=>partyContracts(r,pg+1))):null):null,
  text("Основной договор предлагается в новом счёте. Ранее выставленные документы не изменяются.")));
}
async function buyerForm(r){
 if(!canWrite()){if(r)open(r.name,el("div",{},contractTabs(r,"details"),panel(...Object.entries(r.details||{}).map(([k,v])=>v?text(({name:"Название",inn:"ИНН",kpp:"КПП",address:"Адрес",phone:"Телефон",email:"Почта",contract:"Прежняя запись договора"})[k]+": "+v):null))),"Контрагенты / Карточка");return;}
 const fields={name:"Название",inn:"ИНН",kpp:"КПП",address:"Адрес",phone:"Телефон",email:"Почта",contract:"Прежняя запись договора"};
 const controls=Object.fromEntries(Object.keys(fields).map(k=>{
  const n=input(k,r?.details?.[k]||(k==="name"?r?.name||"": ""));
  n.required=k==="name";
  if(k==="inn"||k==="kpp"){n.setAttribute("inputmode","numeric");n.setAttribute("maxlength",k==="inn"?"12":"9")}
  return [k,n]
 }));
 const innSlot=el("div",{class:"inn-lookup-field"},field(fields.inn,controls.inn));
 const formNode=form(Object.keys(fields).map(k=>k==="inn"?innSlot:field(fields[k],controls[k])),f=>write("buyers",{party:r?.id||null,details:Object.fromEntries(Object.keys(fields).map(k=>[k,f.get(k)]))}));
 open(r?r.name:"Новый контрагент",el("div",{},r?contractTabs(r,"details"):null,panel(formNode,r?button(r.archived?"Восстановить":"В архив",()=>{if(!mayLeave())return;run(()=>write("buyers/archive",{party:r.id,archived:!r.archived}))}):null)),r?"Контрагенты / Карточка":"");
 const helper=el("div",{class:"inn-lookup-helper","aria-live":"polite"});
 if(!lookupRoleAllowed()){
  if(canWrite())innSlot.append(el("small",{class:"inn-lookup-helper"},orgDemo===true?"Поиск по ИНН доступен только в рабочей организации.":"Для поиска по ИНН настройте реквизиты рабочей организации."));
  return; // No remote access from demo/viewer/missing profile.
 }
 innSlot.append(helper);
 const scope=buyerLookupScope(formNode);
 const stillCurrent=()=>buyerLookupCurrent(scope)&&!document.hidden&&!app.hidden&&!foregroundCheck&&!foregroundGate;
 const fallback=(message,retry=true)=>{
  if(!stillCurrent())return;
  helper.replaceChildren(el("small",{},message),retry?el("button",{type:"button",class:"btn soft inn-lookup-retry",click:()=>{if(navigationAllowed()&&stillCurrent())run(checkCapability)}},icon("refresh"),"Проверить подключение"):null);
 };
 async function checkCapability(){
  if(!stillCurrent())return;
  helper.replaceChildren(el("small",{},"Проверяю подключение поиска по ИНН…"));
  try{
   const capability=await api("orgs/"+scope.id+"/counterparty-lookup","GET",null,null,scope.actor,2500);
   if(!stillCurrent())return;
   if(capability.revision!==scope.revision){fallback("Данные изменились. Обновите список контрагентов перед поиском.",false);return}
   if(capability.enabled===true){
    innSlot.classList.add("lookup-enabled");
    const label=el("span",{},"Найти по ИНН");
    const find=el("button",{type:"button",class:"btn soft inn-lookup-button",click:()=>{
     if(!navigationAllowed()||!buyerLookupCurrent(scope))return;
     label.textContent="Поиск…";find.setAttribute("aria-busy","true");
     run(()=>lookupBuyer(scope,controls)).finally(()=>{label.textContent="Найти по ИНН";find.setAttribute("aria-busy","false")})
    }},icon("search"),label);
    helper.replaceChildren();helper.setAttribute("hidden","");innSlot.append(find)
   }else if(capability.reason==="not_configured")fallback("Поиск по ИНН не подключён на сервере. Можно ввести реквизиты вручную.");
   else if(capability.reason==="organization_not_ready")fallback("Для поиска по ИНН настройте реквизиты рабочей организации.",false);
   else fallback("Поиск по ИНН недоступен. Можно ввести реквизиты вручную.");
  }catch(e){
   if(e.status===401)throw e;
   if([403,404].includes(e.status)&&!document.hidden&&!await revalidateBuyerLookup(scope))return;
   fallback("Не удалось проверить подключение поиска по ИНН. Ручной ввод доступен.");
  }
 }
 await checkCapability();
}

// 1C source import. File bytes and signed preview stay in this screen's memory;
// neither a file selection nor a local header suggestion performs an upload.
function directoryImportAllowed(){return !!user?.actor&&!!org&&org.role==="owner"&&(!workspacesEnabled()||canManageWorkspace(org.workspace_id))}
const directoryScope=()=>({actor:user?.actor,appearance:user?.appearance_scope,id:org?.id,role:org?.role,workspace:org?.workspace_id});
function directoryIdentityCurrent(s){return !!s?.actor&&user?.actor===s.actor&&user?.appearance_scope===s.appearance&&org?.id===s.id&&org?.role===s.role&&org?.workspace_id===s.workspace}
function directoryVisible(){return !document.hidden&&!app.hidden&&!foregroundCheck&&!foregroundGate}
function directoryScopeCurrent(s,node=null){return directoryIdentityCurrent(s)&&(!node||(node.isConnected&&app.contains(node)))&&directoryVisible()}
function directoryScopeLost(s,node=null,owner=false){
 // Session refresh may replace identity/privileges. Never leave that person's
 // old upload/form visible merely because the caller aborted an async result.
 if(user&&(!node||(node.isConnected&&app.contains(node)))&&(!directoryIdentityCurrent(s)||(owner&&!directoryImportAllowed()))){snapshot=null;resetEditor();chooseOrg();alert("Доступ к организации изменился.")}
}
async function directoryRaw(path,bytes,optionsText,actor,extra={}){
 const headers={Accept:"application/json","Content-Type":"application/octet-stream","X-CSRFToken":csrf(),"X-Mini-Actor":actor,"X-Mini-Import-Options":optionsText,...extra};
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
 try{
  const r=await fetch("/api/v1/"+path,{method:"POST",headers,credentials:"same-origin",cache:"no-store",redirect:"error",body:bytes,signal:controller.signal});
  let data;try{data=await r.json()}catch{throw new ApiError(r.status,"invalid_response")}
  if(!r.ok)throw new ApiError(r.status,data.error||"request_failed");return data
 }finally{clearTimeout(timer)}
}
async function sendImportRawPending(p){
 const u=p.importUpload;
 if(!await session()||pending!==p)throw new ApiError(401,"account_changed");
 if(!directoryIdentityCurrent(u.scope)||!directoryImportAllowed()){directoryScopeLost(u.scope,null,true);throw new ApiError(403,"forbidden")}
 // Before the first dispatch, the preview must still be current. An uncertain
 // replay deliberately omits this client check: the server checks the original
 // key and payload before checking current revision and returns the receipt.
 if(!p.uncertain&&org.revision!==u.revision)throw new ApiError(409,"revision_conflict");
 if(!directoryVisible())throw Error("Откройте приложение для повторной проверки");
 const result=await directoryRaw(p.path,u.bytes,u.optionsText,p.actor,{"Idempotency-Key":p.key,"X-Mini-Import-Preview":u.token,"X-Mini-Import-Skip-Confirmed":u.skip,"X-Mini-Expected-Revision":String(u.revision),"X-Mini-Import-New-Count":String(u.count)});
 if(result?.kind!=="catalog_1c_pending"||result.source_key!==u.sourceKey||result.created!==u.count||!Number.isSafeInteger(result.revision)||result.revision!==u.revision+1)throw new ApiError(200,"invalid_response");
 return result
}
async function sendCatalogSourcePending(p){
 // A retained edit contains user data. Check fresh access before dispatch,
 // including retries. Only replay's revision check is deliberately omitted.
 if(!await session()||pending!==p)throw new ApiError(401,"account_changed");
 if(!directoryIdentityCurrent(p.catalogSource)||!canWrite()){directoryScopeLost(p.catalogSource);throw new ApiError(403,"forbidden")}
 if(!p.uncertain&&org.revision!==p.body.expected_revision)throw new ApiError(409,"revision_conflict");
 if(!directoryVisible())throw Error("Откройте приложение для повторной проверки");
 const result=await api(p.path,"POST",p.body,p.key,p.actor);
 const archive=p.path.endsWith("/archive"),body=p.body;
 const base=result&&result.id===body.entry&&Number.isSafeInteger(result.revision)&&result.revision===body.expected_revision+1;
 const valid=archive?base&&result.archived===body.archived&&result.catalog_item===null:base&&result.archived===false&&(body.complete===true?uuidLike(result.catalog_item):result.catalog_item===null)&&result.details&&Object.keys(result.details).length===5&&["name","unit","code","price","kind"].every(k=>result.details[k]===body.details[k]);
 if(!valid)throw new ApiError(200,"invalid_response");return result
}
const DIRECTORY_SCHEMA=Object.freeze({name:"Наименование",source_uuid:"Уникальный идентификатор номенклатуры",article:"Артикул",unit:"Единица измерения"});
const DIRECTORY_STATUS=Object.freeze({ready_pending:"Новая позиция",unchanged_skip:"Уже импортирована",existing_conflict:"Данные ID изменились",archived_conflict:"Позиция в архиве",ambiguous_existing:"Возможно совпадение",duplicate_in_file:"Дубликат ID",error:"Ошибка строки"});
const DIRECTORY_ERROR=Object.freeze({import_1c_header:"Проверьте соответствие четырёх заголовков и номера столбцов.",import_mapping:"Укажите четыре разных столбца.",import_options:"Проверьте настройки файла и источник.",import_file_size:"Размер файла должен быть до 2 МБ.",import_unsupported_format:"Выберите XLS, XLSX или CSV.",import_xls_unsupported:"Формат XLS не соответствует защищённой выгрузке 1С. Сохраните как XLSX или CSV.",revision_conflict:"Данные изменились. Выполните предпросмотр заново.",import_preview_invalid:"Подтверждение устарело. Выполните предпросмотр заново.",import_preview_changed:"Результат изменился. Выполните предпросмотр заново.",import_access_changed:"Доступ изменился. Откройте настройки заново.",import_invalid_format:"Не удалось прочитать файл. Проверьте формат XLS/XLSX/CSV.",import_csv_settings:"Проверьте кодировку и разделитель CSV.",import_row_limit:"До 1000 строк за один импорт.",import_source_key:"Выберите источник 1С.",invalid_source_uuid:"Некорректный ID 1С.",name_required:"Нет наименования.",unit_required:"Нет единицы измерения.",formula_like_text:"Недопустимый формат поля."});
// Only the first logical CSV row, exact known headings. Quoted cells and
// escaped quotes supported; no silent inference of unknown column names.
function directoryCsvHeader(s,sep){
 let out=[],field="",quoted=false,after=false;
 for(let i=0;i<Math.min(s.length,4096);i++){
  const c=s[i];
  if(quoted){if(c==='"'){if(s[i+1]==='"'){field+='"';i++}else{quoted=false;after=true}}else field+=c;continue}
  if(c===sep){out.push(field.trim());field="";after=false;if(out.length>=48)return null;continue}
  if(c==='\r'||c==='\n'){out.push(field.trim());return out}if(after)return null;
  if(c==='"'){if(field)return null;quoted=true}else field+=c
 }
 return !quoted&&s.length<=4096?[...out,field.trim()]:null
}
function directoryCsvMap(s,sep){const h=directoryCsvHeader(s.replace(/^\uFEFF/,""),sep);if(!h)return null;const pairs=Object.entries(DIRECTORY_SCHEMA).map(([k,v])=>[k,h.indexOf(v)]);return pairs.every(([k,i])=>i>=0&&h.filter(x=>x===DIRECTORY_SCHEMA[k]).length===1)?Object.fromEntries(pairs):null}
function directoryOptions(file,sourceKey,policy,encoding,separator,columns){
 const name=typeof file?.name==="string"?file.name.toLowerCase():"",format=name.endsWith(".xlsx")?"xlsx":name.endsWith(".csv")?"csv":name.endsWith(".xls")?"xls":null;
 if(!format)throw Error("Выберите XLS, XLSX или CSV.");
 if(!Number.isSafeInteger(file.size)||file.size<1||file.size>2*1024*1024)throw Error("Файл должен быть от 1 байта до 2 МБ");
 if(typeof sourceKey!=="string"||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(sourceKey))throw Error("Выберите источник 1С (латинский код источника)");
 if(!["skip","create"].includes(policy))throw Error("Выберите действие для совпадающих позиций");
 const keys=Object.keys(DIRECTORY_SCHEMA),mapping=Object.fromEntries(keys.map(k=>[k,Number(columns[k])]));
 if(keys.some(k=>typeof columns[k]!=="string"||!/^(?:0|[1-9][0-9]?)$/.test(columns[k]))||Object.values(mapping).some(x=>!Number.isInteger(x)||x<0||x>=48)||new Set(Object.values(mapping)).size!==4)throw Error("Укажите четыре разных столбца");
 if(format==="xls"&&keys.some((k,i)=>mapping[k]!==i))throw Error("Для XLS порядок четырёх столбцов фиксирован");
 if(format==="csv"&&(!["utf-8-sig","cp1251"].includes(encoding)||![";",",","\t"].includes(separator)))throw Error("Проверьте настройки CSV");
 return {kind:"catalog_1c_pending",format,mapping,header:1,sheet:0,encoding:format==="csv"?encoding:"",separator:format==="csv"?separator:"",source_key:sourceKey,ambiguous_policy:policy}
}
function directoryReviewValid(p,scope,options,revision){
 const count=n=>Number.isSafeInteger(n)&&n>=0&&n<=1000,known=k=>Object.prototype.hasOwnProperty.call(DIRECTORY_STATUS,k);
 if(!p||p.organization!==scope.id||p.kind!=="catalog_1c_pending"||p.source_key!==options.source_key||p.ambiguous_policy!==options.ambiguous_policy||!Object.entries(DIRECTORY_SCHEMA).every(([k,v])=>p.header?.[k]===v)||!Number.isSafeInteger(p.revision)||p.revision!==revision||!Array.isArray(p.rows)||p.rows.length>1000||!count(p.new_count)||!count(p.skip_review_count)||typeof p.preview_token!=="string"||p.preview_token.length<1||p.preview_token.length>4096||!/^[-A-Za-z0-9_.:]+$/.test(p.preview_token)||typeof p.organization_name!=="string"||!p.counts||Array.isArray(p.counts)||typeof p.counts!=="object")return false;
 const calculated={};let skips=0,last=1;
 for(const row of p.rows){
  if(!row||!Number.isSafeInteger(row.row)||row.row<=last||row.row>1020||!known(row.status))return false;last=row.row;
  calculated[row.status]=(calculated[row.status]||0)+1;
  if(!["ready_pending","unchanged_skip"].includes(row.status))skips++;
  if(row.status!=="error"&&(!row.data||!uuidLike(row.data.source_uuid)||typeof row.data.name!=="string"||typeof row.data.unit!=="string"||typeof row.data.article!=="string"))return false;
 }
 return (calculated.ready_pending||0)===p.new_count&&skips===p.skip_review_count&&Object.entries(p.counts).every(([k,n])=>known(k)&&count(n)&&n>0&&calculated[k]===n)&&Object.keys(p.counts).length===Object.keys(calculated).length
}
function directoryImportScreen(){
 if(!directoryImportAllowed())return;
 const scope=directoryScope(),root=el("section",{class:"catalog-import-screen"}),feedback=el("p",{class:"catalog-import-feedback",role:"status","aria-live":"polite"}),output=el("div",{class:"catalog-import-preview"});
 const file=el("input",{type:"file",accept:".xls,.xlsx,.csv,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"}),source=choice("source_key",[["","Выберите источник"],["1c-desktop-main","Рабочая 1С"],["other","Другой источник"]],""),customSource=el("input",{name:"custom_source",maxlength:64,placeholder:"Код на латинице"}),encoding=choice("encoding",[["utf-8-sig","UTF-8"],["cp1251","Windows-1251"]],"utf-8-sig"),sep=choice("separator",[[";","Точка с запятой"],[",","Запятая"],["\t","Табуляция"]],";"),policy=choice("ambiguous_policy",[["skip","Пропустить строку"],["create","Создать отдельно"]],"skip");
 const customSlot=el("div",{hidden:true},field("Код другого источника",customSource)),csv=el("div",{class:"mini-fields catalog-import-csv",hidden:true},field("Кодировка CSV",encoding),field("Разделитель CSV",sep));
 const keys=Object.keys(DIRECTORY_SCHEMA),cols=Object.fromEntries(keys.map((k,i)=>[k,choice(k,Array.from({length:48},(_,j)=>[String(j),"Столбец "+(j+1)]),String(i))]));
 let preview=null,sequence=0;
 const current=()=>directoryScopeCurrent(scope,root)&&settingsMode==="child"&&directoryImportAllowed();
 function invalidate(){sequence++;preview=null;output.replaceChildren();feedback.textContent="";}
 function discard(){if(!navigationAllowed())return;file.value="";invalidate();settingsNavigation()}
 function options(f=file.files?.[0]){return directoryOptions(f,source.value==="other"?customSource.value:source.value,policy.value,encoding.value,sep.value,Object.fromEntries(keys.map(k=>[k,cols[k].value])))}
 async function suggestCsv(){const f=file.files?.[0],seq=sequence;csv.hidden=!f?.name.toLowerCase().endsWith(".csv");if(csv.hidden||!f||!f.size||f.size>2*1024*1024)return;
  try{const bytes=await f.slice(0,16384).arrayBuffer();const s=new TextDecoder(encoding.value==="cp1251"?"windows-1251":"utf-8",{fatal:true}).decode(bytes,{stream:true});const mapping=directoryCsvMap(s,sep.value);
   if(sequence!==seq||file.files?.[0]!==f||!current())return;if(mapping)for(const k of keys)cols[k].value=String(mapping[k]);feedback.textContent=mapping?"Заголовки CSV сопоставлены. Проверьте столбцы.":"Проверьте кодировку, разделитель и столбцы вручную."
  }catch{if(sequence===seq&&current())feedback.textContent="Не удалось определить заголовки CSV. Проверьте настройки."}}
 file.addEventListener("change",()=>{invalidate();const f=file.files?.[0],isXls=!!f?.name.toLowerCase().endsWith(".xls");for(const [i,k] of keys.entries()){cols[k].value=String(i);cols[k].disabled=isXls}csv.hidden=true;if(isXls)feedback.textContent="Порядок столбцов XLS фиксирован. Идентификаторы 1С сохраняются.";else void suggestCsv()});
 for(const c of [encoding,sep])c.addEventListener("change",()=>{invalidate();void suggestCsv()});
 source.addEventListener("change",()=>{invalidate();customSlot.hidden=source.value!=="other"});customSource.addEventListener("input",invalidate);
 for(const c of [policy,...Object.values(cols)])c.addEventListener("change",invalidate);
 function renderPreview(p){
  const ids=new Set(p.rows.map(r=>r.key?.[0]==="source_uuid"?r.key[1]:r.data?.source_uuid).filter(uuidLike));
  const confirm=el("input",{type:"checkbox"}),commit=button("Импортировать "+p.new_count+" позиций",()=>{if(navigationAllowed())run(()=>commitPreview(p))},true);commit.disabled=!p.new_count||p.skip_review_count>0;
  confirm.addEventListener("change",()=>{commit.disabled=!p.new_count||p.skip_review_count>0&&!confirm.checked});p.confirm=confirm;
  const more=el("details",{class:"catalog-import-rows"},el("summary",{},"Строки и результаты проверки ("+p.rows.length+")"),p.rows.map(r=>el("div",{class:"catalog-import-review-row"},el("div",{},el("b",{},"Строка "+r.row+" · "+(r.data?.name||"—")),text((r.data?.unit||"")+(r.duplicate_name?" · Одинаковое название":"")+(r.ambiguous_existing?" · Создаётся отдельно":"")),r.error?text(DIRECTORY_ERROR[r.error]||"Проверьте строку"):null),chip(DIRECTORY_STATUS[r.status],r.status==="ready_pending"?"green":r.status==="unchanged_skip"?"neutral":"amber"))));
  output.replaceChildren(panel(el("div",{class:"catalog-import-result"},icon("check"),el("b",{},p.rows.length+" строк · "+ids.size+" уникальных ID")),el("p",{},"Организация: "+p.organization_name),el("div",{class:"catalog-import-counts"},Object.entries(p.counts).map(([k,n])=>chip(DIRECTORY_STATUS[k]+" · "+n,k==="ready_pending"?"green":"neutral"))),more,el("p",{class:"catalog-import-caution"},"Тип и цена не заполнены. Позиции нельзя выбрать в счёт, пока оба поля не указаны."),p.rows.some(r=>r.ambiguous_existing)?el("p",{class:"catalog-import-caution"},"Совпадающие позиции будут добавлены отдельно. Уже существующие записи не изменятся."):null,p.skip_review_count?el("label",{class:"catalog-import-check"},confirm,"Подтверждаю пропуск "+p.skip_review_count+" строк после проверки"):null,p.new_count?commit:text("Новых позиций нет. Ничего не импортировано.")))
 }
 async function inspect(){
  invalidate();const seq=sequence,f=file.files?.[0];let opt;try{opt=options(f)}catch(e){feedback.textContent=e.message;return}
  const optionsText=JSON.stringify(opt);feedback.textContent="Проверяю файл…";
  try{
   if(!await session())return;if(!current()){directoryScopeLost(scope,root,true);return}
   // Snapshot exact <=2 MiB bytes only after the user deliberately clicked.
   const bytes=new Blob([await f.arrayBuffer()],{type:"application/octet-stream"});
   if(!current()||seq!==sequence||file.files?.[0]!==f||bytes.size!==f.size)return;
   const p=await directoryRaw("orgs/"+scope.id+"/directory-import/preview",bytes,optionsText,scope.actor);
   if(!current()||seq!==sequence)return;
   if(!await session())return;if(!current()){directoryScopeLost(scope,root,true);return}
   if(seq!==sequence||file.files?.[0]!==f)return;
   if(!directoryReviewValid(p,scope,opt,org.revision))throw new ApiError(409,"import_preview_changed");
   preview={...p,file:f,bytes,options:opt,optionsText};feedback.textContent="Предпросмотр готов. Проверьте результат.";renderPreview(preview)
  }catch(e){
   if(!current()||seq!==sequence)return;if(e.status===401)throw e;
   if([403,404].includes(e.status)){
    try{if(!await session())return;if(!current()){directoryScopeLost(scope,root,true);return}}catch{app.hidden=true;apHide();recoveryGate();return}
   }
   feedback.textContent=DIRECTORY_ERROR[e.code]||"Не удалось проверить файл. Измените настройки или повторите."
  }
 }
 async function commitPreview(p){
  if(preview!==p||!p.new_count||p.skip_review_count&&!p.confirm.checked||file.files?.[0]!==p.file)return;
  if(JSON.stringify(options())!==p.optionsText)return;
  if(!await session())return;if(!current()){directoryScopeLost(scope,root,true);return}
  if(preview!==p||file.files?.[0]!==p.file||JSON.stringify(options())!==p.optionsText)return;
  if(org.revision!==p.revision){invalidate();feedback.textContent=DIRECTORY_ERROR.revision_conflict;return}
  if(pending)return;
  pending={path:"orgs/"+scope.id+"/directory-import/commit",key:crypto.randomUUID(),actor:scope.actor,orgId:scope.id,issuing:false,importUpload:{scope,bytes:p.bytes,optionsText:p.optionsText,sourceKey:p.options.source_key,token:p.preview_token,skip:p.skip_review_count?"yes":"no",revision:p.revision,count:p.new_count,reject:()=>{if(current()){invalidate();feedback.textContent="Импорт не подтверждён. Повторите предпросмотр."}}}};
  await sendPending()
 }
 root.append(panel(el("h2",{},"Файл Excel"),field("Источник 1С",source),customSlot,field("Файл XLS, XLSX или CSV",file),text("До 2 МБ и 1000 строк. XLS — только стандартная выгрузка 1С из четырёх столбцов. Файл отправляется только по кнопке проверки."),csv,el("h2",{},"Сопоставление полей"),text("Первый лист · первая строка заголовков. Для XLS порядок фиксирован; для XLSX и CSV можно изменить."),el("div",{class:"catalog-import-mapping"},keys.map(k=>field(DIRECTORY_SCHEMA[k],cols[k]))),field("Возможные совпадения",policy),text("При совпадении можно пропустить строку или создать отдельную позицию. Существующие позиции не изменятся. Одинаковые названия с разными ID остаются отдельными позициями."),button("Предпросмотр",()=>{if(navigationAllowed())run(inspect)},true),button("Отмена",discard),feedback),output);
 open("Импорт номенклатуры",root,"Из 1С",null,false);activeDirty=()=>!!file.files?.length
}
function catalogPendingMode(){return tab==="catalog"&&["pending","pending-archived"].includes(statusFilter)}
function catalogImportToolbar(d){
 const count=Number.isSafeInteger(d.pending_count)?d.pending_count:Number.isSafeInteger(d.catalogPendingCount)?d.catalogPendingCount:null;
 const tabs=[["all","Все"],["pending","Не заполнено"+(count===null?"":" "+count)],["pending-archived","Архив импорта"]];
 const where=catalogPendingMode()?statusFilter:"all";
 return el("div",{class:"catalog-import-toolbar"},el("div",{class:"mini-tabs catalog-import-tabs",role:"group","aria-label":"Номенклатура"},tabs.map(([v,label])=>el("button",{type:"button",class:where===v?"on":"","aria-pressed":String(where===v),click:()=>{if(!navigationAllowed()||!mayLeave())return;statusFilter=v;page=1;return run(load)}},label))))
}
function pendingCatalogDetails(values){
 const kind=values.kind||null,amount=String(values.price??"").trim();
 if(kind!==null&&!["goods","service"].includes(kind))throw Error("Выберите тип");
 const price=amount===""?null:minor(amount,2);
 return {name:String(values.name??"").trim(),unit:String(values.unit??"").trim(),code:String(values.code??"").trim(),price,kind}
}
function renderCatalogPending(d){
 const scope={...directoryScope(),revision:d.revision},archived=statusFilter==="pending-archived",root=panel(),dirty=new Set();root.classList.add("catalog-import-pending");
 const valid=()=>directoryScopeCurrent(scope,root)&&tab==="catalog"&&statusFilter===(archived?"pending-archived":"pending")&&canWrite()&&snapshot?.revision===scope.revision&&org?.revision===scope.revision;
 async function revalidate(){if(!valid())throw new ApiError(409,"revision_conflict");if(!await session())return false;if(!directoryIdentityCurrent(scope)){directoryScopeLost(scope,root);return false}if(!valid())throw new ApiError(409,"revision_conflict");return true}
 function alterArchive(r){if(!navigationAllowed()||!valid()||!mayLeave())return;if(!window.confirm(archived?"Восстановить позицию для заполнения?":"Перенести незаполненную позицию в архив?"))return;run(async()=>{if(await revalidate())await write("catalog-import-pending/archive",{entry:r.id,archived:!archived},scope.revision)})}
 function edit(r){
  const v=r.details||{},price=el("input",{name:"price",type:"text",inputmode:"decimal",value:v.price===null?"":decimal(v.price,2),placeholder:"Не указана",maxlength:24});
  const radios=[["","Не указан"],["goods","Товар"],["service","Услуга"]].map(([value,label])=>el("label",{class:"catalog-import-radio"},el("input",{type:"radio",name:"kind",value,checked:(v.kind||"")===value}),label));
  const kind=el("fieldset",{class:"catalog-import-kind"},el("legend",{},"Тип"),el("div",{class:"catalog-import-options"},radios));
  const name=field("Наименование",el("input",{name:"name",value:v.name,maxlength:190,required:true})),unit=field("Ед. изм.",el("input",{name:"unit",value:v.unit,maxlength:12,required:true})),code=field("Артикул / код",el("input",{name:"code",value:v.code||"",maxlength:30}));
  const save=el("button",{type:"submit",name:"save",class:"btn soft"},"Сохранить"),promote=el("button",{type:"submit",name:"complete",class:"btn primary"},"Сохранить и добавить");
  const editor=el("form",{class:"mini-form catalog-import-edit",submit:e=>{
   e.preventDefault();if(!navigationAllowed()||!valid())return;
   const complete=e.submitter?.name==="complete",values=Object.fromEntries(new FormData(e.currentTarget));
   if([...dirty].some(id=>id!==r.id)&&!window.confirm("Несохранённые изменения в других позициях будут потеряны. Продолжить?"))return;
   run(async()=>{const details=pendingCatalogDetails(values);if(complete&&(details.price===null||details.kind===null))throw Error("Укажите тип и цену");if(await revalidate())await write("catalog-import-pending",{entry:r.id,details,complete},scope.revision)})
  }},kind,field("Цена, ₽",price),el("details",{class:"catalog-import-more-fields"},el("summary",{},"Название, единица и артикул"),name,unit,code),text("Пустая цена не равна нулю. Сохраните поля или добавьте позицию в номенклатуру после заполнения типа и цены."),el("div",{class:"catalog-import-editor-actions"},save,promote));
  function updatePromote(){try{const details=pendingCatalogDetails(Object.fromEntries(new FormData(editor)));promote.disabled=details.kind===null||details.price===null}catch{promote.disabled=true}}
  const changed=()=>{dirty.add(r.id);updatePromote()};editor.addEventListener("input",changed);editor.addEventListener("change",changed);updatePromote();return editor
 }
 root.append(el("div",{class:"catalog-import-pending-head"},el("h2",{},archived?"Архив импорта":"Не заполнено"),text(d.count+" позиций")));
 if(!d.rows.length)root.append(el("div",{class:"mini-empty"},icon("box"),el("b",{},archived?"Архив пуст":"Нет незаполненных позиций")));
 for(const r of d.rows){const v=r.details||{},label=v.kind==="goods"?"Товар":v.kind==="service"?"Услуга":"—",tail=el("div",{class:"catalog-import-tail"},el("span",{},"Тип: "+label),el("span",{},"Цена: "+(v.price===null?"—":displayMoney(v.price))),chip(archived?"Архив":r.missing?.length?"Не заполнено":"Готово к добавлению",archived||r.missing?.length?"amber":"green")),body=[el("div",{class:"catalog-import-name"},el("b",{},v.name||r.name),text((v.unit||r.unit)+(v.code?" · "+v.code:""))),tail];
  if(canWrite()&&!archived){const detail=el("details",{class:"catalog-import-item"},el("summary",{},body,icon("down")));let opened=false;detail.addEventListener("toggle",()=>{if(detail.open&&!opened){opened=true;detail.append(edit(r),button("В архив",()=>alterArchive(r)))}});root.append(detail)}
  else root.append(el("div",{class:"catalog-import-static"},body,canWrite()&&archived?button("Восстановить",()=>alterArchive(r)):null));
 }
 activeDirty=()=>dirty.size>0;return root
}

function catalogForm(r){open("Номенклатура",panel(form([fieldText("Название","name",r?.name||""),fieldText("Ед. изм.","unit",r?.unit||"шт"),fieldText("Цена, ₽","price",r?(r.price/100).toFixed(2):""),fieldText("Код","code",r?.code||"",false),field("Тип",choice("kind",[["goods","Товар"],["service","Услуга"]],r?.kind))],f=>write("catalog",{item:r?.id||null,details:{name:f.get("name"),unit:f.get("unit"),price:minor(f.get("price"),2),code:f.get("code"),kind:f.get("kind")}})),r?button(r.archived?"Восстановить":"В архив",()=>run(()=>write("catalog/archive",{item:r.id,archived:!r.archived}))):null))}
const decimal=(n,scale)=>{const s=BigInt(n).toString().padStart(scale+1,"0");return (s.slice(0,-scale)+"."+s.slice(-scale)).replace(/\.?0+$/,"")||"0"};
function lineTotal(q,p){const quantity=minor(q,3),price=minor(p,2);if(quantity<=0||quantity>999999999)throw Error("Количество вне допустимого диапазона");const n=(BigInt(quantity)*BigInt(price)+500n)/1000n;if(n>999999999999n)throw Error("Слишком большая сумма");return Number(n)}
function expandable(title,summary,content,opened=false,cls=""){return el("details",{class:"detail-group "+cls,open:opened},el("summary",{},el("div",{},el("b",{},title),summary),icon("right")),content)}
function invoiceCatalogScope(editor,block){
 return {actor:user?.actor,appearanceScope:user?.appearance_scope,id:org?.id,role:org?.role,revision:snapshot?.revision,editor,block}
}
function invoiceCatalogCurrent(scope){
 return !!scope&&user?.actor===scope.actor&&user?.appearance_scope===scope.appearanceScope&&org?.id===scope.id&&org?.role===scope.role&&org?.revision===scope.revision&&snapshot?.revision===scope.revision&&canWrite()&&orgProfileReady===true&&scope.editor?.isConnected&&app.contains(scope.editor)&&(!scope.block||(scope.block.isConnected&&scope.editor.contains(scope.block)))&&(!scope.target||(scope.target.isConnected&&scope.target.closest("dialog[open]")&&app.contains(scope.target)))&&!document.hidden&&!app.hidden&&!foregroundCheck&&!foregroundGate
}
async function revalidateInvoiceCatalog(scope){
 if(!invoiceCatalogCurrent(scope))return false;
 try{if(!await session())return false}catch{captureInvoiceModal();app.hidden=true;closeDialogs();recoveryGate();return false}
 if(user?.actor!==scope.actor||user?.appearance_scope!==scope.appearanceScope||org?.id!==scope.id||org?.role!==scope.role){snapshot=null;chooseOrg();alert("Доступ к организации изменился.");return false}
 if(!invoiceCatalogCurrent(scope)){closeDialogs();alert("Данные изменились. Проверьте актуальную версию перед выбором позиции.");return false}
 return true
}
const invoiceCatalogText=(value,max,empty=false)=>lookupText(value,max*2,empty)&&Array.from(value).length<=max;
function invoiceCatalogRows(data,page,revision){
 if(!data||data.revision!==revision)throw new ApiError(409,"revision_conflict");
 if(data.page!==page||!Number.isSafeInteger(data.count)||data.count<0||!Array.isArray(data.rows)||data.rows.length>100)throw Error("Некорректный ответ номенклатуры");
 return data.rows.filter(r=>r?.archived===false&&typeof r.id==="string"&&invoiceCatalogText(r.name,190)&&invoiceCatalogText(r.unit,12)&&Number.isSafeInteger(r.price)&&r.price>=0&&r.price<=999999999999&&invoiceCatalogText(r.code,30,true)&&["goods","service"].includes(r.kind)).map(r=>({id:r.id,name:r.name,unit:r.unit,price:r.price,code:r.code,kind:r.kind}))
}
function applyInvoiceCatalog(scope,item,dirty,recalculate){
 if(!invoiceCatalogCurrent(scope)||(!scope.target&&!scope.block))return false;
 const target=scope.target||scope.block,n=target.dataset.line;
 const fields=["name","unit","price","kind","catalog_id","code"].map(k=>target.querySelector("[name='"+k+n+"']"));
 if(fields.some(x=>!x))return false;
 [fields[0].value,fields[1].value,fields[2].value,fields[3].value,fields[4].value,fields[5].value]=[item.name,item.unit,decimal(item.price,2),item.kind,item.id,item.code];
 dirty();recalculate();return true
}
function showInvoiceCatalog(scope,dirty,recalculate){
 if(!navigationAllowed()||!invoiceCatalogCurrent(scope))return;
 let dialog,currentPage=1,query="";
 const search=el("input",{type:"search",maxlength:150,placeholder:"Название или код","aria-label":"Поиск по номенклатуре"});
 const status=el("p",{class:"catalog-picker-status",role:"status"}),results=el("div",{class:"catalog-picker-results"}),pager=el("div",{class:"mini-pager"});
 const find=button("Найти",()=>run(()=>loadPage(1,search.value.trim())));
 async function loadPage(page,requestedQuery){
  if(!dialog?.open||!invoiceCatalogCurrent(scope))return;
  results.replaceChildren();pager.replaceChildren();status.textContent="Поиск…";
  try{
   const params=new URLSearchParams({active:"1",page:String(page),q:requestedQuery});
   const data=await api("orgs/"+scope.id+"/catalog?"+params.toString(),"GET",null,null,scope.actor);
   if(!dialog.open||!invoiceCatalogCurrent(scope)||!await revalidateInvoiceCatalog(scope)||!dialog.open)return;
   const rows=invoiceCatalogRows(data,page,scope.revision);currentPage=page;query=requestedQuery;
   // If the query changed while a request was outstanding, don't display old results.
   if(search.value.trim()!==query){status.textContent="Нажмите «Найти», чтобы обновить поиск.";return}
   status.textContent=rows.length?"Найдено: "+data.count:"Подходящих позиций нет. Можно заполнить строку вручную.";
   results.replaceChildren(...rows.map(item=>el("button",{type:"button",class:"record-row catalog-picker-row",click:()=>{
    if(!navigationAllowed()||!dialog.open||search.value.trim()!==query)return;
    run(async()=>{
     if(!dialog.open||!await revalidateInvoiceCatalog(scope)||!dialog.open)return;
     if(!applyInvoiceCatalog(scope,item,dirty,recalculate))return;
     dialog.close();alert("Позиция добавлена. Количество и цену можно изменить.");
    })
   }},el("div",{},el("b",{},item.name),text(item.unit+(item.code?" · "+item.code:""))),el("b",{class:"mini-amount"},displayMoney(item.price)),icon("right"))));
   if(data.count>100||page>1)pager.replaceChildren(
    el("button",{type:"button",class:"btn soft","aria-label":"Предыдущая страница номенклатуры",disabled:page===1,click:()=>run(()=>loadPage(currentPage-1,query))},"‹"),
    el("span",{},"Страница "+page),
    el("button",{type:"button",class:"btn soft","aria-label":"Следующая страница номенклатуры",disabled:page*100>=data.count,click:()=>run(()=>loadPage(currentPage+1,query))},"›"));
  }catch(e){
   if(e.status===401)throw e;
   if(!dialog.open||!invoiceCatalogCurrent(scope))return;
   if([403,404].includes(e.status)&&!await revalidateInvoiceCatalog(scope))return;
   status.textContent=e.status===409?"Данные изменились. Закройте поиск и обновите список.":"Не удалось загрузить номенклатуру. Повторите поиск или заполните строку вручную.";
  }
 }
 search.addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();find.click()}});
 search.addEventListener("input",()=>{results.replaceChildren();pager.replaceChildren();status.textContent="Нажмите «Найти», чтобы выполнить поиск."});
 dialog=modal("Выбор из номенклатуры",el("div",{class:"catalog-picker"},el("div",{class:"searchbar catalog-picker-search"},search,find),status,results,pager));
 run(()=>loadPage(1,"")).then(()=>{if(dialog.open&&!document.hidden)search.focus()});
}
// Bulk selection quantities are stored as exact thousandths, just like invoice rows.
const BULK_MAX_QTY=999999999;
function bulkQuantity(raw){
 const value=String(raw).trim();
 if(value.length>16)throw Error("Количество слишком большое");
 const qty=minor(value,3);
 if(qty>BULK_MAX_QTY)throw Error("Количество не более 999999,999");
 return qty
}
const bulkQuantityText=qty=>decimal(qty,3).replace(".",",");
const bulkLineAmount=item=>lineTotal(decimal(item.qty,3),decimal(item.price,2));
function editorBuyerName(editor){
 const picker=editor.querySelector("select[name=party]");
 return picker?.value?picker.selectedOptions[0]?.textContent:"Подбор"
}
function showInvoiceBulkCatalog(scope,capacity,commit,restored=null){
 if(!navigationAllowed()||!invoiceCatalogCurrent(scope))return;
 let dialog,currentPage=restored?.page||1,query=restored?.query||"",kind=restored?.kind||"",generation=0,selectionRevision=0,rowUpdates=[],positionDialog=null,positionState=null,restorePosition=restored?.position||null,searchTimer=null,queuedPage=null,loadingPage=false,splitRatio=restored?.splitRatio??70;
 const selected=new Map(restored?.selected||[]),search=el("input",{type:"search",maxlength:150,value:query,placeholder:"Название или код","aria-label":"Поиск по номенклатуре"});
 const status=el("p",{class:"catalog-picker-status",role:"status"}),results=el("div",{class:"catalog-picker-results"}),pager=el("div",{class:"mini-pager"}),count=el("span"),total=el("b",{class:"mini-amount"}),selectedRows=el("div",{class:"bulk-selected-results"}),selectedCount=el("span",{class:"bulk-selected-count"});
 const catalogScroll=el("div",{class:"bulk-catalog-scroll",tabindex:"0","aria-label":"Список номенклатуры"},results,pager);
 selectedRows.setAttribute("tabindex","0");selectedRows.setAttribute("aria-label","Список выбранных позиций");
 let ready=false,restoreScroll=restored?.scroll||null,selectedEdits=new Map(),requestedPage=currentPage,requestedText=query,requestedKind=kind;
 const selectionSummary=(replacement=null)=>{
  let sum=0n;
  try{
   for(const item of selected.values())if(item.id!==replacement?.id)sum+=BigInt(bulkLineAmount(item));
   if(replacement)sum+=BigInt(bulkLineAmount(replacement));
   return {sum,ok:sum<=999999999999n}
  }catch{return {sum,ok:false}}
 };
 function openPosition(item,saved=null){
  if(!ready||positionDialog?.open||!dialog?.open||!navigationAllowed()||!invoiceCatalogCurrent(scope)||(!selected.has(item.id)&&selected.size>=capacity))return;
  const previous=selected.get(item.id);
  const qty=el("input",{type:"text",inputmode:"decimal",class:"pick-quantity",maxlength:16,value:saved?.qty??bulkQuantityText(previous?.qty||1000),"aria-label":"Количество "+item.name,autocomplete:"off",spellcheck:"false"});
  const price=el("input",{type:"text",inputmode:"decimal",class:"pick-price",maxlength:16,value:saved?.price??decimal(previous?.price??item.price,2).replace(".",","),"aria-label":"Цена "+item.name,autocomplete:"off",spellcheck:"false"});
  const amount=el("input",{type:"text",class:"pick-amount",readonly:true,value:"","aria-label":"Сумма "+item.name,tabindex:"-1"});
  const error=el("p",{class:"bulk-catalog-error",role:"status","aria-live":"polite",hidden:true});
  let d;
  const read=()=>{
   const q=bulkQuantity(qty.value),p=minor(price.value,2);
   if(q<=0)throw Error("Количество должно быть больше нуля");
   const row={...item,qty:q,price:p};
   const sum=bulkLineAmount(row);
   if(!selectionSummary(row).ok)throw Error("Слишком большая сумма подбора");
   return {row,sum}
  };
  const submit=el("button",{type:"button",class:"btn primary",click:()=>{
   if(!d?.open||positionDialog!==d||!dialog.open||!navigationAllowed()||!invoiceCatalogCurrent(scope))return;
   if(!selected.has(item.id)&&selected.size>=capacity)return;
   try{const {row}=read();selected.set(item.id,row);selectionRevision++;positionState=null;d.close();syncAll()}catch(e){update();error.textContent=e.message;error.hidden=false}
  }},"Добавить");
  function update(){
   if(!d?.open)return;
   positionState=()=>({id:item.id,selected:!!previous,qty:qty.value,price:price.value});
   let qOK=true,pOK=true;
   try{qOK=bulkQuantity(qty.value)>0}catch{qOK=false}
   try{minor(price.value,2)}catch{pOK=false}
   qty.setAttribute("aria-invalid",String(!qOK));price.setAttribute("aria-invalid",String(!pOK));
   try{const {sum}=read();amount.value=decimal(sum,2).replace(".",",");error.hidden=true;submit.disabled=false}catch(e){amount.value="—";error.textContent=e.message;error.hidden=false;submit.disabled=true}
  }
  qty.addEventListener("input",update);price.addEventListener("input",update);
  for(const field of [qty,price])field.addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();if(!submit.disabled)submit.click()}});
  d=modal("Добавление позиции",el("div",{class:"pick-position-body"},el("div",{class:"pick-position-description"},el("b",{},item.name),el("span",{},(previous?"Уже выбрано: изменения заменят количество и цену · ":"")+item.unit)),
   el("div",{class:"pick-position-inputs"},field("Количество",qty),field("Цена, ₽",price)),field("Сумма, ₽",amount),error,
   el("div",{class:"line-edit-actions"},button("Отмена",()=>d.close()),submit)));
  d.classList.add("pick-position-dialog");positionDialog=d;const syncPickerViewport=alignPickerToViewport(d,[qty,price]);
  d.addEventListener("close",()=>{if(positionDialog===d){positionDialog=null;positionState=null;syncAll();if(previous&&dialog?.open&&!document.hidden)selectedEdits.get(item.id)?.focus()}});
  update();refreshSelection();if(!document.hidden){qty.focus({preventScroll:true});syncPickerViewport()}
 }
 const resultRow=(item)=>{
  const plus=el("button",{type:"button",class:"pick-step pick-add","aria-label":"Добавить "+item.name,click:()=>{if(plus.isConnected&&search.value.trim()===query&&!restorePosition)openPosition(item)}},"+");
  const sync=()=>{plus.disabled=!ready||!!restorePosition||(!selected.has(item.id)&&selected.size>=capacity)};
  rowUpdates.push({sync});sync();
  return el("div",{class:"bulk-catalog-row"},el("div",{class:"bulk-catalog-copy"},el("b",{},item.name),el("span",{class:"bulk-catalog-compact-meta"},(item.code?item.code+" · ":"")+item.unit)),el("span",{class:"bulk-catalog-code"},item.code||"—"),el("span",{class:"bulk-catalog-unit"},item.unit),el("span",{class:"bulk-catalog-price"},displayMoney(item.price)),plus)
 };
 function renderSelected(){
  const offset=selectedRows.scrollTop;selectedEdits=new Map();
  selectedCount.textContent=String(selected.size);
  selectedRows.replaceChildren(...(selected.size?[...selected.values()].map(item=>{
   const edit=el("button",{type:"button",class:"bulk-selected-edit","aria-label":"Изменить "+item.name,disabled:!ready||!!restorePosition,click:()=>{if(!restorePosition&&selected.get(item.id)===item)openPosition(item)}},el("b",{class:"bulk-selected-name"},item.name),el("span",{class:"bulk-selected-qty"},bulkQuantityText(item.qty)+" "+item.unit),el("span",{class:"bulk-selected-price"},displayMoney(item.price)),el("strong",{class:"bulk-selected-amount"},displayMoney(bulkLineAmount(item))));
   selectedEdits.set(item.id,edit);
   const remove=el("button",{type:"button",class:"bulk-selected-remove pick-step","aria-label":"Убрать "+item.name,disabled:!ready||!!restorePosition,click:()=>{
    if(!ready||!dialog?.open||positionDialog?.open||restorePosition||!navigationAllowed()||!invoiceCatalogCurrent(scope)||selected.get(item.id)!==item)return;
    selected.delete(item.id);selectionRevision++;syncAll()
   }},icon("close"));
   return el("div",{class:"bulk-selected-row"},edit,remove)
  }):[el("p",{class:"bulk-selected-empty"},"Добавьте позиции из номенклатуры.")]))
  if(Number.isFinite(offset))selectedRows.scrollTop=offset;
 }
 const apply=button("Перенести в счёт",()=>{
  if(!ready||!navigationAllowed()||positionDialog?.open||restorePosition)return;
  run(async()=>{
   if(!dialog?.open||positionDialog?.open||!selected.size||!selectionSummary().ok)return;
   const stamp=selectionRevision,wantedPage=generation;
   if(!await revalidateInvoiceCatalog(scope)||!dialog.open)return;
   if(positionDialog?.open||stamp!==selectionRevision||wantedPage!==generation||!selectionSummary().ok){alert("Количество изменилось. Проверьте подбор.");return}
   const rows=[...selected.values()];
   if(rows.length>capacity||!commit(rows))return;
   dialog.close()
  }).then(()=>{if(dialog?.open&&invoiceCatalogCurrent(scope))syncAll()})
 },true);
 const refreshSelection=()=>{
  const summary=selectionSummary();
  count.textContent="Итого за подбор";
  total.textContent=summary.ok?displayMoney(Number(summary.sum)):"Слишком большая сумма";
  apply.disabled=!ready||selected.size===0||!summary.ok||!!positionDialog?.open||!!restorePosition
 };
 function syncAll(){for(const row of rowUpdates)row.sync();renderSelected();refreshSelection()}
 const controls=el("div",{class:"bulk-catalog-tabs",role:"group","aria-label":"Тип номенклатуры"});
 const typeButtons=[["","Все"],["goods","Товары"],["service","Услуги"]].map(([value,label])=>el("button",{type:"button",class:"bulk-type","aria-pressed":String(value===kind),click:()=>{if(!navigationAllowed())return;kind=value;for(const b of typeButtons)b.setAttribute("aria-pressed",String(b.dataset.kind===kind));requestPage(1,search.value.trim())},"data-kind":value},label));
 controls.append(...typeButtons);
 async function loadPage(page,requestedQuery){
  if(!dialog?.open||positionDialog?.open||!invoiceCatalogCurrent(scope))return;
  const stamp=++generation,wantedKind=kind;requestedPage=page;requestedText=requestedQuery;requestedKind=kind;ready=false;syncAll();
  search.disabled=false;delete search.dataset.busy;
  rowUpdates=[];results.replaceChildren();pager.replaceChildren();status.hidden=false;status.textContent="Поиск…";
  try{
   const params=new URLSearchParams({active:"1",page:String(page),q:requestedQuery});if(wantedKind)params.set("kind",wantedKind);
   const data=await api("orgs/"+scope.id+"/catalog?"+params.toString(),"GET",null,null,scope.actor);
   if(!dialog.open||stamp!==generation||!invoiceCatalogCurrent(scope)||!await revalidateInvoiceCatalog(scope)||!dialog.open||stamp!==generation)return;
   const rows=invoiceCatalogRows(data,page,scope.revision);currentPage=page;query=requestedQuery;
   if(search.value.trim()!==query||kind!==wantedKind)return;
   status.textContent=rows.length?"":"Подходящих позиций нет.";status.hidden=!!rows.length;
   ready=true;results.replaceChildren(...rows.map(resultRow));syncAll();
   if(data.count>100||page>1)pager.replaceChildren(
    el("button",{type:"button",class:"btn soft","aria-label":"Предыдущая страница номенклатуры",disabled:page===1,click:()=>requestPage(currentPage-1,query)},"‹"),
    el("span",{},"Страница "+page),
    el("button",{type:"button",class:"btn soft","aria-label":"Следующая страница номенклатуры",disabled:page*100>=data.count,click:()=>requestPage(currentPage+1,query)},"›"));
   if(restoreScroll){const saved=restoreScroll;restoreScroll=null;if(saved.page===page&&saved.query===requestedQuery&&saved.kind===wantedKind){catalogScroll.scrollTop=saved.catalog;selectedRows.scrollTop=saved.selected}}
   if(restorePosition){const saved=restorePosition;const item=saved.selected?selected.get(saved.id):rows.find(x=>x.id===saved.id);if(item)setTimeout(()=>{if(dialog?.open&&restorePosition===saved&&navigationAllowed()&&invoiceCatalogCurrent(scope)){restorePosition=null;syncAll();openPosition(item,saved)}},0);else{restorePosition=null;syncAll();alert("Незавершённая позиция больше недоступна.");}}
  }catch(e){
   if(e.status===401)throw e;
   if(!dialog.open||stamp!==generation||!invoiceCatalogCurrent(scope))return;
   if([403,404].includes(e.status)&&!await revalidateInvoiceCatalog(scope))return;
   ready=false;syncAll();status.hidden=false;status.textContent=e.status===409?"Данные изменились. Закройте подбор и обновите список.":"Не удалось загрузить номенклатуру. Повторите поиск."
  }
 }
 function requestPage(page,text){
  clearTimeout(searchTimer);searchTimer=null;
  if(!dialog?.open||positionDialog?.open||!invoiceCatalogCurrent(scope))return;
  requestedPage=page;requestedText=text;requestedKind=kind;
  if(loadingPage||busy){queuedPage={page,text,kind};return}
  loadingPage=true;
  return run(()=>loadPage(page,text)).finally(()=>{
   loadingPage=false;
   if(!dialog?.open||!invoiceCatalogCurrent(scope))return;
   const next=queuedPage;queuedPage=null;
   if(next&&next.text===search.value.trim()&&next.kind===kind&&!searchTimer)requestPage(next.page,next.text);
   else if(!busy)syncAll()
  })
 }
 function queueSearch(delay=250){
  if(positionDialog?.open||!dialog?.open||!invoiceCatalogCurrent(scope))return;
  generation++;ready=false;queuedPage=null;requestedPage=1;requestedText=search.value.trim();requestedKind=kind;
  rowUpdates=[];results.replaceChildren();pager.replaceChildren();status.hidden=false;status.textContent="Поиск…";syncAll();
  clearTimeout(searchTimer);
  searchTimer=setTimeout(()=>{searchTimer=null;requestPage(1,search.value.trim())},delay)
 }
 search.addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();queueSearch(0)}});
 search.addEventListener("input",()=>queueSearch());
 const tableHead=(cls,items)=>el("div",{class:cls,"aria-hidden":"true"},...items.map(([name,css])=>el("span",{class:css},name)));
 const catalogHead=tableHead("bulk-catalog-columns",[["Наименование / код","bulk-head-name"],["Код","bulk-head-code"],["Ед.","bulk-head-unit"],["Цена, ₽","bulk-head-price"],["","bulk-head-action"]]);
 const selectedHead=tableHead("bulk-selected-columns",[["Наименование","bulk-head-name"],["Кол-во","bulk-head-qty"],["Цена, ₽","bulk-head-price"],["Сумма, ₽","bulk-head-amount"]]);
 const upper=el("section",{class:"bulk-catalog-panel",id:"bulk-catalog-pane","aria-label":"Номенклатура"},el("header",{class:"bulk-catalog-heading"},el("h3",{},"Номенклатура")),el("div",{class:"bulk-catalog-tools"},el("div",{class:"catalog-picker-search"},icon("search"),search),controls),catalogHead,el("div",{class:"bulk-catalog-content"},catalogScroll,status));
 const lower=el("section",{class:"bulk-selected-panel",id:"bulk-selected-pane","aria-label":"Выбранные позиции"},el("header",{class:"bulk-selected-heading"},el("h3",{},"Выбранные позиции"),selectedCount),selectedHead,selectedRows);
 const splitter=el("div",{class:"bulk-splitter",role:"separator",tabindex:"0","aria-label":"Высота списка номенклатуры","aria-orientation":"horizontal","aria-controls":"bulk-catalog-pane bulk-selected-pane","aria-valuemin":"25","aria-valuemax":"80","aria-valuenow":String(splitRatio)},el("span",{"aria-hidden":"true"}));
 const footer=el("div",{class:"bulk-catalog-footer"},el("div",{class:"bulk-catalog-total"},count,total),apply);
 const body=el("div",{class:"catalog-picker bulk-catalog"},upper,splitter,lower,footer);
 function setSplit(value){
  splitRatio=Math.max(25,Math.min(80,Math.round(value)));
  body.style?.setProperty("--bulk-upper",splitRatio+"fr");body.style?.setProperty("--bulk-lower",(100-splitRatio)+"fr");
  splitter.setAttribute("aria-valuenow",String(splitRatio))
 }
 let drag=null;
 splitter.addEventListener("pointerdown",e=>{if(e.button!==0||!navigationAllowed())return;drag=e.pointerId;splitter.setPointerCapture?.(drag);e.preventDefault()});
 splitter.addEventListener("pointermove",e=>{if(e.pointerId!==drag)return;const u=upper.getBoundingClientRect(),l=lower.getBoundingClientRect();const height=u.height+l.height;if(height>0)setSplit((e.clientY-u.top-splitter.getBoundingClientRect().height/2)/height*100)});
 for(const event of ["pointerup","pointercancel","lostpointercapture"])splitter.addEventListener(event,e=>{if(e.pointerId===drag)drag=null});
 splitter.addEventListener("keydown",e=>{const step={ArrowUp:-5,ArrowDown:5,Home:25-splitRatio,End:80-splitRatio}[e.key];if(step!==undefined){e.preventDefault();setSplit(splitRatio+step)}});
 dialog=modal("Подбор номенклатуры",body);setSplit(splitRatio);
 dialog.classList.add("bulk-catalog-dialog");
 const titleNode=dialog.querySelector(".modal-head h2");if(titleNode){const titleWrap=el("div",{class:"bulk-modal-title"});titleNode.replaceWith(titleWrap);titleWrap.append(titleNode,el("p",{class:"bulk-catalog-subtitle"},(editorBuyerName(scope.editor)||"")+" · "+(app.querySelector(".invoice-editor-header h1")?.textContent||"Счёт")));}
 dialog.addEventListener("close",()=>{clearTimeout(searchTimer);queuedPage=null;generation++;if(positionDialog?.open)positionDialog.close()});
 trackInvoiceModal(dialog,()=>{if(!dialog.open)return null;const state={page:search.value.trim()===requestedText&&kind===requestedKind?requestedPage:1,query:search.value.trim(),kind,splitRatio,selected:[...selected],scroll:{page:currentPage,query,kind,catalog:catalogScroll.scrollTop||0,selected:selectedRows.scrollTop||0},position:positionDialog?.open?positionState?.():restorePosition};return ()=>{if(!invoiceCatalogCurrent(scope))return false;showInvoiceBulkCatalog(scope,capacity,commit,state);return true}});
 syncAll();requestPage(currentPage,query)
}
function invoicePrintSelection(current,saved){
 const kinds=["stamp","signature"],take=assets=>Object.fromEntries(kinds.filter(k=>assets?.[k]).map(k=>[k,assets[k]]));
 const available=take(current);let selected=take(saved);
 const state=()=>{
  const included=Object.keys(selected),configured=Object.keys(available);
  const stale=included.some(k=>selected[k]!==available[k]);
  const partial=included.length>0&&included.some(k=>selected[k]===available[k])&&configured.some(k=>selected[k]!==available[k]);
  let hint="Изображения в печатной форме (не ЭП).";
  if(stale)hint+=" В черновике есть устаревшие изображения. Снимите галочку, чтобы убрать их; при повторном включении будут выбраны только актуальные.";
  else if(partial)hint+=" Ранее выбранные изображения сохранены. Снимите и снова установите галочку, чтобы включить все настроенные.";
  else if(configured.length===1)hint+=" Настроена только "+(configured[0]==="stamp"?"печать":"подпись")+". При включении будет добавлена только она.";
  else if(!configured.length)hint+=" Изображения не настроены в реквизитах организации.";
  return {checked:included.length>0,indeterminate:stale||partial,disabled:!included.length&&!configured.length,hint}
 };
 return {snapshot:()=>({...selected}),state,toggle:()=>{selected=Object.keys(selected).length?{}:{...available};return state()}}
}
function invoicePrintCheckbox(current,saved){
 const selection=invoicePrintSelection(current,saved);
 const control=el("input",{type:"checkbox",name:"print_images","aria-describedby":"invoice-print-images-hint"});
 const hint=el("p",{id:"invoice-print-images-hint",class:"invoice-print-hint","aria-live":"polite"});
 const sync=state=>{control.checked=state.checked;control.indeterminate=state.indeterminate;control.disabled=state.disabled;hint.textContent=state.hint};
 sync(selection.state());
 // Explicit toggle only. Never recompute saved IDs merely from current settings.
 control.addEventListener("change",()=>sync(selection.toggle()));
 return {element:el("div",{class:"invoice-print-choice"},el("label",{class:"invoice-print-check"},control,el("span",{},"Печать и подпись")),hint),selection}
}
// Opt-in graphics are never applied silently. Actual server geometry is
// checked without reserving any persistent number; only explicit confirmation
// can pass the version/digest/page-mode selection to the issue mutation.
async function confirmLayoutForIssue(scope,form,assets,documentData,current){
 if(!Object.keys(assets||{}).length)return {};
 if(!current(scope))throw new ApiError(409,"revision_conflict");
 const state=await api("orgs/"+scope.id+"/print-layouts/available","GET",null,null,scope.actor);
 if(!current(scope)||state.revision!==scope.revision)throw new ApiError(409,"revision_conflict");
 const layout=state.active_layouts?.[form];if(!layout)return {};
 const plan=await api("orgs/"+scope.id+"/print-layouts/document-preflight","POST",{form,layout,expected_revision:scope.revision,...documentData},null,scope.actor);
 if(!current(scope)||plan.revision!==scope.revision||plan.layout!==layout||typeof plan.extra_page!=="boolean"||typeof plan.token!=="string")throw new ApiError(409,"revision_conflict");
 const pages=plan.pages_by_payment_state?plan.pages_by_payment_state[0]:plan.pages;
 if(!Number.isSafeInteger(pages)||pages<1)throw Error("Некорректный результат проверки печати");
 const count=pages+(plan.extra_page?1:0);
 if(!window.confirm("Применить сохранённый макет печати и подписи? Листов: "+count+". "+(plan.extra_page?"Для изображений нужен отдельный графический лист. ":"")+"Это графические изображения, не электронная подпись. Отмена не создаёт документ."))return null;
 if(!await session()||!current(scope))throw new ApiError(409,"revision_conflict");
 return {print_layout:{layout,token:plan.token,extra_page:plan.extra_page}};
}
async function invoiceForm(draft,copy=null){
 if(!canWrite())throw Error("У вас нет права редактировать документы");
 if(orgProfileReady!==true)throw Error("Сначала настройте реквизиты организации");
 const originalScope={actor:user?.actor,id:org?.id,revision:snapshot?.revision,role:org?.role};
 const validScope=()=>user?.actor===originalScope.actor&&org?.id===originalScope.id&&org?.role===originalScope.role&&snapshot?.revision===originalScope.revision&&canWrite()&&orgProfileReady===true;
 const data=await api(base()+"buyers?page=1");
 if(!validScope()||data.revision!==originalScope.revision)throw new ApiError(409,"revision_conflict");
 const d=draft?.data||{date:dateNow(),due:dateNow(),vat:"none",contract:"",lines:[],party:tab==="home"?journalState().party||undefined:undefined,...copy};
 let chosen=d.party?data.rows.find(x=>x.id===d.party):null;
 if(d.party&&!chosen){const result=await api(base()+"buyers?selected="+encodeURIComponent(d.party));if(!validScope()||result.revision!==originalScope.revision)throw new ApiError(409,"revision_conflict");chosen=result.rows[0]||null;}
 const known=new Map(data.rows.filter(x=>!x.archived).map(x=>[x.id,x]));
 if(chosen&&!chosen.archived)known.set(chosen.id,chosen);
 const buyerSelect=choice("party",[["","Выберите контрагента"],...Array.from(known.values(),x=>[x.id,x.name])],d.party||"");
 let dirty=!!copy,saveButton,issueButton,preview,vatSummary,editor,positionCount,empty,addButton,pickButton;
 const markDirty=()=>{dirty=true;updateButtons()};
 let selectedContract=null,contractSeq=0,previousBuyer=buyerSelect.value;
 const contractValue=el("input",{type:"hidden",name:"contract",value:d.contract||""});
 const contractButton=el("button",{type:"button",class:"contract-choice","aria-label":"Выбрать договор",click:()=>showContracts()},el("span",{},d.contract||"Без договора"),icon("down"));
 const contractScope=()=>validScope()&&editor?.isConnected&&!document.hidden&&!foregroundCheck&&!foregroundGate;
 const updateContract=(value,id=null,mark=true)=>{contractValue.value=value;selectedContract=id;contractButton.firstChild.textContent=value||"Без договора";if(mark)markDirty()};
 function showContracts(){
  if(!navigationAllowed()||!contractScope()||!buyerSelect.value)return;
  contractSeq++;
  const party=buyerSelect.value,scope=realScope(),list=el("div",{class:"contract-picker-list"}),status=text("Загрузка…");let dialog,seq=0;
  const live=()=>editor?.isConnected&&buyerSelect.value===party&&dialog?.open;
  const current=()=>live()&&contractScope()&&currentDocumentScope(scope);
  const pick=(value,id=null)=>{if(!current()||!navigationAllowed())return;contractSeq++;updateContract(value,id);dialog.close()};
  function manual(){if(!current())return;seq++;const ctl=fieldText("Договор","manual_contract",contractValue.value,false),v=ctl.querySelector("input");v.maxLength=180;list.replaceChildren(ctl,button("Готово",()=>{if(v.reportValidity())pick(v.value.trim())},true));status.textContent="";v.focus()}
  dialog=modal("Выбрать договор",el("div",{class:"contract-picker"},text(known.get(party)?.name||""),status,list,button("Без договора",()=>pick("")),button("Указать вручную",manual),text("Нажмите на договор — он сразу в счёте."),button("Отмена",()=>dialog.close())));
  dialog.classList.add("contract-picker-dialog");
  async function fetchPage(pg){
   const n=++seq;status.textContent="Загрузка…";list.replaceChildren();
   try{const response=await readContractData(scope,contractPath(party)+"?active=1&page="+pg,()=>live()&&seq===n);if(!response||!current()||seq!==n||response.party!==party)return;
    status.textContent=response.rows.length?"":"Нет действующих договоров";
    const entries=response.rows.map(c=>contractRow(c,()=>pick(c.text,c.id),selectedContract===c.id||(!selectedContract&&contractValue.value===c.text)));if(response.count>100)entries.push(row(pg>1?button("Назад",()=>fetchPage(pg-1)):null,text("Страница "+pg),pg*100<response.count?button("Далее",()=>fetchPage(pg+1)):null));list.replaceChildren(...entries)
   }catch(e){if(current()&&seq===n)status.textContent="Не удалось загрузить список. Повторите выбор."}
  }
  fetchPage(1)
 }
 function buyerChanged(){
  const party=buyerSelect.value;if(party===previousBuyer)return;
  const first=!previousBuyer&&!draft&&!copy&&!contractValue.value&&contractSeq===0;
  previousBuyer=party;contractSeq++;updateContract("");contractButton.disabled=!party;markDirty();if(first&&party)offerPreferred()
 }
 async function offerPreferred(){
  if(draft||copy||contractValue.value||!buyerSelect.value)return;
  const party=buyerSelect.value,scope=realScope(),n=++contractSeq;
  const live=()=>editor?.isConnected&&buyerSelect.value===party&&contractSeq===n&&!contractValue.value;
  const current=()=>contractScope()&&live()&&currentDocumentScope(scope);
  try{const resp=await readContractData(scope,contractPath(party)+"?active=1&page=1",live);if(resp&&current()&&resp.party===party){const c=resp.rows.find(x=>x.preferred);if(c)updateContract(c.text,c.id)}}catch(e){/* directory optional; explicit selection remains available */}
 }
 buyerSelect.addEventListener("change",buyerChanged);
 const updateButtons=()=>{if(saveButton)saveButton.setAttribute("aria-disabled",String(!!draft&&!dirty));if(issueButton)issueButton.setAttribute("aria-disabled","false")};
 const selectBuyer=buyer=>{
  if(!buyer||buyer.archived||!validScope()||!editor.isConnected||buyerSelect.value===buyer.id)return;
  if(!known.has(buyer.id)){
   known.set(buyer.id,buyer);
   buyerSelect.append(el("option",{value:buyer.id},buyer.name))
  }
  buyerSelect.value=buyer.id;buyerChanged()
 };
 const lines=el("div",{class:"invoice-lines"});let index=0;
 const getField=(block,k)=>block.querySelector("[name='"+k+block.dataset.line+"']");
 function calcPreview(){
  let total=0n,ok=true,i=0;
  for(const block of lines.children){
   const get=k=>getField(block,k);
   block.querySelector(".line-no").textContent=String(++i);
   block.querySelector(".line-title").textContent=get("name").value.trim()||"Новая позиция";
   const amount=block.querySelector(".line-amount");
   const qty=get("qty").value.replace(".",",");
   const unitPrice=displayMoney(minor(get("price").value,2));
   block.querySelector(".line-subtitle").textContent=qty+" "+(get("unit").value||"шт")+" × "+unitPrice;
   block.querySelector(".line-qty").textContent=qty;
   block.querySelector(".line-unit").textContent=get("unit").value;
   block.querySelector(".line-price").textContent=unitPrice;
   try{const n=lineTotal(get("qty").value,get("price").value);total+=BigInt(n);amount.textContent=displayMoney(n)}catch{ok=false;amount.textContent="—"}
  }
  if(preview)preview.textContent=ok&&total<=999999999999n?displayMoney(Number(total)):"—";
  if(positionCount)positionCount.textContent=String(i);
  if(empty)empty.hidden=i!==0;
  if(addButton)addButton.setAttribute("aria-disabled",String(i>=100));
  if(pickButton)pickButton.setAttribute("aria-disabled",String(i>=100));
  if(vatSummary&&editor)vatSummary.textContent=editor.elements.vat.value==="none"?"Без НДС":"Включая НДС "+editor.elements.vat.value+"%"
 }
 function add(l){
  if(lines.children.length>=100){alert("Не более 100 позиций");return null}
  const n=index++,title=el("b",{class:"line-title"},l.name),subtitle=el("span",{class:"line-subtitle"}),amount=el("b",{class:"line-amount"});
  const block=el("div",{class:"invoice-line","data-line":String(n)},
   el("button",{type:"button",class:"line-table-row",click:()=>editLine(block)},el("span",{class:"line-no"}),el("span",{class:"line-copy"},title,subtitle),el("span",{class:"line-qty"}),el("span",{class:"line-unit"}),el("span",{class:"line-price"}),amount),
   ["name","unit","qty","price","kind","catalog_id","code"].map(k=>el("input",{type:"hidden",name:k+n,value:k==="qty"?decimal(l.qty,3):k==="price"?decimal(l.price,2):(l[k]||"")})));
  lines.append(block);return block
 }
 function editLine(block=null,restored=null){
  if(!navigationAllowed()||!validScope()||!editor?.isConnected)return;
  if(!block&&lines.children.length>=100){alert("Не более 100 позиций");return}
  const n=block?block.dataset.line:"new",original=restored||(block?Object.fromEntries(["name","unit","qty","price","kind","catalog_id","code"].map(k=>[k,getField(block,k).value])):{name:"",unit:"шт",qty:"1",price:"0",kind:"",catalog_id:"",code:""});
  let dialog;
  const value=k=>getField(temp,k).value,amount=el("b",{class:"mini-amount"}),message=el("p",{class:"line-edit-status",role:"status"});
  const picker=el("button",{type:"button",class:"btn soft catalog-pick-button",click:()=>{
   const scope=invoiceCatalogScope(editor,block);scope.target=temp;showInvoiceCatalog(scope,()=>{},recalc)
  }},icon("box"),"Из номенклатуры");
  function recalc(){try{amount.textContent=displayMoney(lineTotal(value("qty"),value("price")))}catch{amount.textContent="—"}}
  const editFields=el("div",{class:"line-edit-fields","data-line":n},fieldText("Позиция","name"+n,original.name),picker,
   el("div",{class:"line-edit-pair"},fieldText("Количество","qty"+n,original.qty),fieldText("Ед. изм.","unit"+n,original.unit)),
   fieldText("Цена, ₽","price"+n,original.price),...["kind","catalog_id","code"].map(k=>el("input",{type:"hidden",name:k+n,value:original[k]||""})));
  const temp=editFields;temp.addEventListener("input",e=>{if([getField(temp,"name"),getField(temp,"unit")].includes(e.target)){getField(temp,"kind").value="";getField(temp,"catalog_id").value="";getField(temp,"code").value=""}recalc()});
  const restoreScope=invoiceCatalogScope(editor,block),scope={...restoreScope,target:temp};
  const drop=block?linkButton("Удалить строку",()=>run(async()=>{
   if(!dialog.open||!await revalidateInvoiceCatalog(scope)||!dialog.open)return;dialog.close();block.remove();markDirty();calcPreview()
  }),"close"):null;
  const done=button("Готово",()=>run(async()=>{
   if(!dialog.open||!await revalidateInvoiceCatalog(scope)||!dialog.open)return;
   try{
    const name=value("name").trim(),unit=value("unit").trim(),qty=minor(value("qty"),3),price=minor(value("price"),2);
    if(!invoiceCatalogText(name,240)||!invoiceCatalogText(unit,40))throw Error("Заполните название и единицу измерения");
    lineTotal(value("qty"),value("price"));
    const kind=value("kind"),catalog_id=value("catalog_id"),code=value("code");
    if(block){for(const [k,v] of Object.entries({name,unit,qty:decimal(qty,3),price:decimal(price,2),kind,catalog_id,code}))getField(block,k).value=v}
    else if(!add({name,unit,qty,price,kind,catalog_id,code}))return;
    dialog.close();markDirty();calcPreview()
   }catch(e){message.textContent=e.message}
  }),true);
  dialog=modal(block?"Строка "+([...lines.children].indexOf(block)+1):"Новая позиция",el("div",{class:"line-editor-dialog-body"},temp,el("div",{class:"line-edit-total"},el("span",{},"Сумма"),amount),message,drop,el("div",{class:"line-edit-actions"},button("Отмена",()=>dialog.close()),done)));
  dialog.classList.add("line-editor-dialog");
  trackInvoiceModal(dialog,()=>{if(!dialog.open)return null;const saved=Object.fromEntries(["name","unit","qty","price","kind","catalog_id","code"].map(k=>[k,value(k)]));return ()=>{if(!invoiceCatalogCurrent(restoreScope))return false;editLine(block,saved);return true}});recalc()
 }
 d.lines.forEach(add);
 const date=field("Дата",input("date",d.date,"date"));
 const orgName=org.name||workspaceOrganizations().find(o=>o.id===org.id)?.name||"Текущая организация";
 const number=fieldText("Номер","number",d.number||"",false);
 number.querySelector("input").setAttribute("aria-label","Номер (пусто — автоматически)");
 const metadata=el("section",{class:"invoice-meta invoice-editor-panel","aria-labelledby":"invoice-meta-heading"},
  el("div",{class:"invoice-panel-heading invoice-position-heading"},el("h2",{id:"invoice-meta-heading"},"Реквизиты счёта"),draft?icoButton("Удалить черновик","trash",()=>discardInvoiceDraft(draft)):null),
  el("div",{class:"jr-party"},field("Контрагент",buyerSelect),
   icoButton("Поиск контрагента","search",()=>journalBuyer(selectBuyer,buyerSelect.value))),
  el("div",{class:"invoice-number-date"},number,date),
  el("div",{class:"mini-label"},"Договор",contractValue,contractButton),field("Оплатить до",input("due",d.due,"date")));
 metadata.querySelector("[name='number']").placeholder="Авто";
 positionCount=el("span",{class:"invoice-tab-count"},"0");
 addButton=el("button",{type:"button",class:"mini-link jr-add",click:()=>editLine()},icon("plus"),"Добавить позицию");
 pickButton=el("button",{type:"button",class:"mini-link jr-pick",click:()=>{if(lines.children.length>=100){alert("Не более 100 позиций");return}showInvoiceBulkCatalog(invoiceCatalogScope(editor,null),100-lines.children.length,items=>{
  if(!validScope()||items.length+lines.children.length>100)return false;
  if(!items.every(i=>Number.isSafeInteger(i.qty)&&i.qty>0&&i.qty<=BULK_MAX_QTY&&Number.isSafeInteger(i.price)&&i.price>=0))return false;
  for(const item of items)add({name:item.name,unit:item.unit,qty:item.qty,price:item.price,kind:item.kind,catalog_id:item.id,code:item.code});
  markDirty();calcPreview();return true
 })}},icon("box"),"Из номенклатуры");
 empty=el("p",{class:"invoice-empty"},"Добавьте позицию вручную или подберите из номенклатуры.");
 const headings=el("div",{class:"invoice-table-head","aria-hidden":"true"},el("span",{},"№"),el("span",{},"Наименование"),el("span",{class:"line-qty"},"Кол-во"),el("span",{class:"line-unit"},"Ед."),el("span",{class:"line-price"},"Цена, ₽"),el("span",{},"Сумма, ₽"));
 const tax=choice("vat",["none","0","5","7","10","22","20"].map(v=>[v,v==="none"?"Без НДС":v==="20"?"Включая НДС 20% (реализация до 2026)":"Включая НДС "+v+"%"]),d.vat);
 tax.setAttribute("aria-label","НДС");
 const positions=el("section",{class:"invoice-positions invoice-editor-panel","aria-labelledby":"invoice-positions-heading"},
  el("div",{class:"invoice-panel-heading invoice-position-heading"},el("h2",{id:"invoice-positions-heading"},"Товары и услуги"),pickButton),
  el("div",{class:"invoice-table"},headings,lines,empty),
  el("div",{class:"jr-addrow"},addButton,el("span",{class:"invoice-position-count","aria-live":"polite"},"Позиций: ",positionCount),tax));
 const printChoice=orgDemo===false?invoicePrintCheckbox(data.print_assets,d.print_assets):null;
 const noteSummary=el("span",{class:"jr-summary"},d.note?"Заполнен":"");
 const terms=el("section",{class:"invoice-terms invoice-editor-panel","aria-labelledby":"invoice-terms-heading"},
  el("h2",{class:"invoice-panel-heading",id:"invoice-terms-heading"},"Условия оплаты"),
  printChoice?.element||null,
  expandable([icon("comment"),"Комментарий"],noteSummary,
    el("textarea",{name:"note","aria-label":"Комментарий",rows:"3",maxlength:"500"},d.note||""),!!d.note,"jr-note"));
 async function submitInvoice(f,issue){
  if(!validScope()||!editor.isConnected)throw new ApiError(409,"revision_conflict");
  if(draft&&!dirty){
   if(!issue){alert("Изменений нет. Можно выставить сохранённый черновик.");return}
   if(!chosen||chosen.archived||buyerSelect.value!==d.party)throw Error("Выберите действующего контрагента");
   const plan=await confirmLayoutForIssue(originalScope,"invoice",d.print_assets,{invoice:d,draft:draft.id},()=>validScope()&&editor.isConnected&&!document.hidden&&org.revision===originalScope.revision);
   if(plan===null)return;
   return write("drafts/issue",{draft:draft.id,...plan})
  }
  if(!lines.children.length)throw Error("Добавьте хотя бы одну позицию");
  const inv={party:f.get("party"),number:documentNumber(f.get("number")),date:f.get("date"),due:f.get("due"),vat:f.get("vat"),contract:f.get("contract"),note:f.get("note"),lines:[...lines.children].map(c=>{const n=c.dataset.line;return {name:f.get("name"+n),unit:f.get("unit"+n),qty:minor(f.get("qty"+n),3),price:minor(f.get("price"+n),2),...(f.get("kind"+n)?{kind:f.get("kind"+n),code:f.get("code"+n)||""}:{}),...(f.get("catalog_id"+n)?{catalog_id:f.get("catalog_id"+n)}:{})}})};
  if(selectedContract)inv.contract_id=selectedContract;
  if(printChoice)inv.print_assets=printChoice.selection.snapshot();
  if(!inv.party)throw Error("Выберите контрагента");
  const payload={draft:draft?.id||null,invoice:inv};
  if(draft&&d.vat==="20"&&inv.vat!=="20"){
   if(!window.confirm("Изменить историческую ставку НДС 20%? Проверьте ставку на дату реализации."))return;
   payload.confirm_historical_vat_change=true;
  }
  if(!issue)return write("drafts",payload);
  const plan=await confirmLayoutForIssue(originalScope,"invoice",inv.print_assets,{invoice:inv,draft:draft?.id||null},()=>validScope()&&editor.isConnected&&!document.hidden&&org.revision===originalScope.revision);
  if(plan===null)return;
  return draft?write("drafts/issue",{...payload,...plan}):write("invoices",{...inv,...plan})
 }
 // Capture values before run() disables the fields. Enter in a text box must
 // never publish or save an invoice by accident.
 function commitInvoice(issue){
  if(!navigationAllowed()||!editor.reportValidity())return;
  if(!validScope()||!editor.isConnected){alert("Данные изменились в другой вкладке. Обновите список перед новой операцией.");return}
  // Freeze the selected contract before the asynchronous print preflight.
  // A preferred-directory response started earlier cannot update the editor.
  contractSeq++;
  const fields=new FormData(editor);
  return run(()=>submitInvoice(fields,issue))
 }
 editor=el("form",{class:"invoice-editor strict-invoice",submit:e=>e.preventDefault()},el("div",{class:"editor-main"},metadata,positions,terms));
 saveButton=button("В черновики",()=>commitInvoice(false));
 saveButton.setAttribute("aria-label","Сохранить черновик");
 issueButton=button("Выставить счёт",()=>commitInvoice(true),true);
 if(draft)issueButton.setAttribute("aria-label","Выставить сохранённый черновик");
 editor.addEventListener("input",e=>{if(e.target.name==="note")noteSummary.textContent=e.target.value.trim()?"Заполнен":""});
 preview=el("strong",{},"—");vatSummary=el("span",{class:"dock-vat"});
 const dock=el("div",{class:"invoice-dock"},vatSummary,el("div",{class:"dock-total"},text("Итого"),preview),el("div",{class:"invoice-dock-actions"},saveButton,issueButton));
 editor.append(dock);
 editor.addEventListener("input",()=>{markDirty();calcPreview()});
 editor.addEventListener("change",()=>{markDirty();calcPreview()});
 open(draft?"Черновик":"Новый счёт",editor,orgName,null,false);
 const editorHeader=editor.previousElementSibling;if(editorHeader?.classList){editorHeader.classList.add("invoice-editor-header");if(draft)editorHeader.querySelector(".heading-row")?.append(el("span",{class:"mini-chip wait invoice-editor-status"},"Черновик"))}
 activeDirty=()=>dirty||!!invoiceSuspension;updateButtons();calcPreview();contractButton.disabled=!buyerSelect.value;offerPreferred();
}

async function downloadPDF(path,revision,filename,share=false){
 const actor=user?.actor,orgid=org?.id;
 if(!actor||!orgid||!Number.isSafeInteger(revision)||snapshot?.revision!==revision)throw Error("Обновите данные");
 const url="/api/v1/"+base()+path+(path.includes("?")?"&":"?")+"revision="+revision;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
 let blob;
 try{
  const r=await fetch(url,{headers:{Accept:"application/pdf","X-Mini-Actor":actor},cache:"no-store",credentials:"same-origin",redirect:"error",signal:controller.signal});
  if(!r.ok){let d;try{d=await r.json()}catch{}throw new ApiError(r.status,d?.error||"pdf_failed")}
  if(r.headers.get("Content-Type")?.split(";")[0]!=="application/pdf")throw Error("Сервер не вернул PDF");
  blob=await r.blob();if(blob.size<5||blob.size>20*1024*1024||await blob.slice(0,5).text()!=="%PDF-")throw Error("Неверный PDF");
 }finally{clearTimeout(timer)}
 if(!await session()||user.actor!==actor||org?.id!==orgid||org.revision!==revision||document.hidden){alert("Данные или сеанс изменились. Обновите список перед выгрузкой.");return}
 if(share&&navigator.share&&navigator.canShare){
  const files=[new File([blob],filename,{type:"application/pdf"})];
  if(navigator.canShare({files})){
   try{await navigator.share({files,title:filename});return}catch(e){
    if(e.name==="AbortError")return;
    if(e.name!=="NotAllowedError")throw e
   }
  }
 }
 const link=el("a",{href:URL.createObjectURL(blob),download:filename});const objectUrl=link.href;
 document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(objectUrl),30000);alert("PDF подготовлен");
}
async function invoiceDetail(id){
 const scope={actor:user?.actor,id:org?.id,role:org?.role,revision:snapshot?.revision,tab};
 const stillCurrent=()=>user?.actor===scope.actor&&org?.id===scope.id&&org?.role===scope.role&&tab===scope.tab&&snapshot?.revision===scope.revision;
 // A selected detail cannot remain actionable after a verified stale/denied read.
 const hidePriorDetail=()=>{if(stillCurrent()&&app.querySelector(".invoice-detail-pane")){
  snapshot=null;closeDialogs();resetEditor();app.replaceChildren(panel(text("Счёт больше не актуален. Обновите список."),button("Обновить список",()=>run(load))))
 }};
 let d;
 try{d=await api(base()+"invoices/"+id)}catch(e){if([403,404,409].includes(e.status))hidePriorDetail();throw e}
 if(!stillCurrent()||d.revision!==scope.revision||d.id!==id){hidePriorDetail();throw new ApiError(409,"revision_conflict")}
 const actions=[];if(canWrite()&&d.status==="issued"){
  if(orgProfileReady===true)actions.push(["Создать на основании",()=>realFromInvoice(d.id),"doc"]);
  if(d.sold<d.total)actions.push(["Записать реализацию",()=>run(async()=>movementForm(d,"sale")),"draft"]);
  if(!d.paid&&!d.sold)actions.push(["Аннулировать счёт",()=>run(async()=>open("Аннулировать счёт",panel(text("Счёт № "+d.number+" останется в истории."),button("Подтверждаю",()=>run(()=>write("invoices/void",{invoice:d.id})),true)))),"close",true])
 }
 const payable=canWrite()&&d.status==="issued"&&d.due>0;
 const pdf=()=>run(()=>downloadPDF("invoices/"+id+"/pdf",d.revision,"invoice-"+d.number+".pdf"));
 if(tab==="invoices"&&Array.isArray(snapshot?.rows)&&snapshot.rows.some(r=>r.id===id)){
  showInvoiceMasterDetail(d,actions,payable,pdf);return
 }
 const mainCard=el("section",{class:"panel invoice-hero"},el("div",{class:"hero-top"},docStatus(d),actions.length?icoButton("Действия со счётом","dots",()=>actionMenu("Действия со счётом",actions)):null),
  text(d.status==="void"?"Аннулированная сумма":"К оплате осталось"),el("strong",{class:"summary-amount"},displayMoney(d.status==="void"?d.total:d.due)),
  el("div",{class:"money-split"},el("div",{},text("Счёт"),el("b",{},displayMoney(d.total))),el("div",{},text("Оплачено"),el("b",{},displayMoney(d.paid)))));
 const details=el("section",{class:"panel detail-document"},el("h2",{},"Документ"),text(d.seller.name+" → "+d.buyer.name),d.lines.map(l=>row(el("div",{},el("b",{},l.name),text(decimal(l.qty,3)+" "+l.unit+" × "+displayMoney(l.price))),el("b",{class:"mini-amount"},displayMoney(l.total)))),row("Срок оплаты",shortDate(d.payment_due)),row("НДС",d.vat==="none"?"Без НДС":d.vat+"%"),d.note?text(d.note):null,d.contract?text("Договор: "+d.contract):null,d.demo?el("p",{class:"demo-note"},"ДЕМО · не для оплаты"):null,text("Платёжный QR пока недоступен."),
  payable?linkButton("Скачать PDF",pdf,"doc"):null);
 open("Счёт № "+d.number,el("div",{class:"detail-stack"},mainCard,details),shortDate(d.date)+" · "+d.buyer.name,pageAction(payable?"Записать оплату":"Скачать PDF",payable?()=>run(async()=>movementForm(d,"pay")):pdf,payable?"plus":"doc"),false)
}
function showInvoiceMasterDetail(d,actions,payable,pdf){
 // Same authoritative detail and existing mutations; only rearrange the view.
 closeDialogs();resetEditor();subView=true;
 const main=ensureShell(),listAction=newInvoiceAction();
 const listPane=el("section",{class:"invoice-master-pane","aria-label":"Список счетов"},
  el("div",{class:"invoice-list-head"},el("div",{},el("h2",{},"Счета"),text(documentCount(snapshot.count)+" · "+monthLabel(month))),listAction),
  invoiceToolbar(),invoiceRows(snapshot,d.id),renderPager(snapshot));
 const heading=el("h1",{tabindex:"-1"},"Счёт № "+d.number);
 const controls=el("div",{class:"invoice-detail-buttons"},actions.length?icoButton("Действия со счётом","dots",()=>actionMenu("Действия со счётом",actions)):null,icoButton("Закрыть счёт","close",backToList));
 const details=el("section",{class:"panel invoice-master-document"},el("h2",{},"Документ"),text(d.seller.name+" → "+d.buyer.name),d.lines.map(l=>row(el("div",{},el("b",{},l.name),text(decimal(l.qty,3)+" "+l.unit+" × "+displayMoney(l.price))),el("b",{class:"mini-amount"},displayMoney(l.total)))),row("Срок оплаты",shortDate(d.payment_due)),row("НДС",d.vat==="none"?"Без НДС":d.vat+"%"),d.note?text(d.note):null,d.contract?text("Договор: "+d.contract):null,d.demo?el("p",{class:"demo-note"},"ДЕМО · не для оплаты"):null,text("Платёжный QR пока недоступен."));
 const right=el("section",{class:"invoice-detail-pane","aria-label":"Выбранный счёт"},
  el("div",{class:"invoice-detail-head"},heading,controls),
  el("dl",{class:"invoice-details-kv"},el("div",{},el("dt",{},"Дата"),el("dd",{},shortDate(d.date))),el("div",{},el("dt",{},"Контрагент"),el("dd",{},d.buyer.name)),el("div",{},el("dt",{},"Статус"),el("dd",{},docStatus(d))),el("div",{class:"invoice-kv-money"},el("dt",{},"Сумма счёта"),el("dd",{},displayMoney(d.total))),el("div",{},el("dt",{},"Оплачено"),el("dd",{},displayMoney(d.paid))),el("div",{class:"invoice-kv-due"},el("dt",{},d.status==="void"?"Аннулировано":"К оплате"),el("dd",{},displayMoney(d.status==="void"?d.total:d.due)))),
  el("div",{class:"invoice-detail-actions"},payable?primary("Записать оплату",()=>run(async()=>movementForm(d,"pay")),"plus"):null,button("Скачать PDF",pdf,!payable)),
  details);
 main.replaceChildren(el("div",{class:"work-invoice-master-detail"},listPane,right));syncShell();window.scrollTo?.(0,0);heading.focus({preventScroll:true})
}

function movementForm(d,kind){open(kind==="pay"?"Оплата":"Реализация",panel(text("Счёт № "+d.number),form([field("Дата",input("date",dateNow(),"date")),fieldText("Сумма, ₽","value",((kind==="pay"?d.due:d.total-d.sold)/100).toFixed(2)),fieldText("Номер документа / назначение","reference")],f=>write("movements",{party:d.party,invoice:d.id,kind,date:f.get("date"),value:minor(f.get("value"),2),contract:d.contract,reference:f.get("reference")}))))}
function statementForm(r){const scope=realScope();open("Сверка · "+r.name,panel(form([field("Начало",input("from",dateNow().slice(0,4)+"-01-01","date")),field("Конец",input("to",dateNow(),"date")),fieldText("Договор (необязательно)","contract","",false)],f=>statement(r,new URLSearchParams(Object.fromEntries(f)),1,scope),"Показать")))}
async function statement(r,q,p,scope=realScope()){if(!currentDocumentScope(scope))return;q.set("page",p);const d=await readDocumentData(scope,"parties/"+r.id+"/statement?"+q,currentDocumentScope);if(!d)return;open("Сверка · "+r.name,panel(row("Начальный остаток",currency(d.start)),row("Дебет",currency(d.debit)),row("Кредит",currency(d.credit)),row("Конечный остаток",currency(d.end)),canWrite()?button("Сохранить акт",()=>run(async()=>statementSaveForm(r,q,null,scope)),true):null,button("Скачать акт PDF",()=>run(()=>currentDocumentScope(scope)?downloadPDF("parties/"+r.id+"/statement/pdf?"+q,d.revision,"statement.pdf"):null),true),d.rows.map(m=>row(m.date+" · "+m.reference,currency(m.value))),row(button("Назад",()=>run(()=>statement(r,q,Math.max(1,p-1),scope))),p,button("Далее",()=>run(()=>statement(r,q,Math.min(Math.max(1,Math.ceil(d.count/100)),p+1),scope))))))}
function statementSaveForm(r,q,doc=null,scope=realScope()){
 if(!currentDocumentScope(scope)||!canWrite())return;
 const fields=[fieldText("Номер (пусто — автоматически)","number",doc?.number||"",false),field("Дата акта",input("date",doc?.date||dateNow(),"date")),field("Начало",input("from",q.get("from"),"date")),field("Конец",input("to",q.get("to"),"date")),fieldText("Договор (необязательно)","contract",q.get("contract")||"",false)];
 open(doc?"Исправить сохранённый акт":"Сохранить акт сверки",panel(text(doc?"Сохранение заменит прежнее содержимое акта данными текущей сверки. Движения не изменятся.":"Сохраняются данные документа, а не файл PDF. Новые движения не изменят сохранённый акт."),form(fields,async f=>{
 if(!currentDocumentScope(scope)||!canWrite()||!await session()||!currentDocumentScope(scope)||!canWrite())return;
 const payload={document:doc?.id||null,party:r.id,number:documentNumber(f.get("number")),date:f.get("date"),from:f.get("from"),to:f.get("to"),contract:f.get("contract")};tab="statement-documents";page=1;return write("statement-documents",payload,scope.revision);
 },doc?"Заменить данные":"Сохранить")));
}
async function savedStatement(id){
 const scope=realScope(),doc=await readDocumentData(scope,"statement-documents/"+id,currentDocumentScope);if(!doc)return;const d=doc.data;
 open("Акт № "+doc.number,panel(text(d.buyer+" · "+d.from+" — "+d.to),row("Начальный остаток",currency(d.start)),row("Дебет",currency(d.debit)),row("Кредит",currency(d.credit)),row("Конечный остаток",currency(d.end)),button("Скачать PDF акта",()=>run(()=>currentDocumentScope(scope)?downloadPDF("statement-documents/"+id+"/pdf",doc.revision,"statement-"+doc.number+".pdf"):null),true),canWrite()?button("Исправить акт",()=>run(async()=>statementSaveForm({id:doc.party},new URLSearchParams({from:d.from,to:d.to,contract:d.contract}),doc,scope))):null,text("Сохранённый документ. Новые движения не пересчитывают его автоматически.")));
}
window.addEventListener("beforeunload",e=>{if(pending||isDirty()){e.preventDefault();e.returnValue=""}});
window.addEventListener("pagehide",()=>{apHide();observeMobilebar(null);app.replaceChildren();snapshot=null;resetEditor();removeGate()});
let foregroundCheck=false,foregroundGate=null;
function removeGate(){if(foregroundGate){foregroundGate.remove();foregroundGate=null}}
function recoveryGate(){
 removeGate();
 const msg=isDirty()?"Несохранённые поля оставлены в памяти. Доступ к ним вернётся только после повторной проверки сессии.":"Данные скрыты до подтверждения сессии.";
 foregroundGate=el("section",{class:"panel loginbox foreground-gate",role:"alert"},el("h2",{},"Нет связи с сервером"),text(msg),button("Повторить проверку",()=>beginForegroundCheck(),true));
 document.body.append(foregroundGate)
}
async function beginForegroundCheck(){
 if(document.hidden||foregroundCheck)return;
 if(!user){removeGate();app.hidden=false;return}
 // Hide all financial DOM before network access. The separate retry gate never contains private data.
 captureInvoiceModal();app.hidden=true;apHide();closeDialogs();removeGate();foregroundCheck=true;let verified=false;
 try{
  while(busy)await new Promise(r=>setTimeout(r,40));
  if(!user)return;
  const old=org?.id,oldRole=org?.role,oldRev=snapshot?.revision;
  if(!await session())return;
  verified=true;
  if(workspaceView){if(invitationToken)await invitationScreen();else chooseOrg();return}
  if(!old&&app.querySelector(".ws-chooser")&&!org){chooseOrg(workspaceChooserStatus);return}
  if(pending){renderPending();return}
  if(old&&(!org||org.id!==old||org.role!==oldRole)){snapshot=null;resetEditor();orgDemo=null;orgProfileReady=null;shellKey="";chooseOrg();alert("Доступ к организации изменился.");return}
  if(old&&app.querySelector(".catalog-import-screen")&&!directoryImportAllowed()){snapshot=null;resetEditor();chooseOrg();alert("Доступ к импорту изменился.");return}
  if(old&&settingsMode==="root"){settingsHomeVerified();return}
  if(old&&app.querySelector(".settings-organizations")){if(workspacesEnabled())settingsOrgVerified();else settingsHomeVerified();return}
  if(old&&org.revision!==oldRev){
   if(isDirty()&&snapshot){alert("Данные изменились на сервере. Несохранённые поля оставлены. Чтобы продолжить, проверьте актуальную версию после возврата к списку.");return}
   snapshot=null;resetEditor();shellKey="";app.replaceChildren(panel(text("Данные изменились. Проверьте обновлённый список."),button("Обновить",()=>run(load))));return
  }
 }catch{
  // Preserve the unsaved DOM in memory but never reveal it until identity and membership are revalidated.
  recoveryGate();
 }finally{foregroundCheck=false;if(!document.hidden&&!foregroundGate){app.hidden=false;if(verified&&user){apRestore();appearancePreviewRefresh?.();resumeInvoiceModal();if(snapshot?.receipt)presentReceipt(snapshot)}}}
}
document.addEventListener("visibilitychange",()=>{
 if(!user){if(document.hidden){const p=app.querySelector?.(".login-scene input[name=password]"),b=app.querySelector?.(".login-eye");if(p&&b)setLoginPasswordVisibility(p,b,false)}return}
 if(document.hidden){captureInvoiceModal();apHide();app.hidden=true;closeDialogs();alert("");return}
 beginForegroundCheck()
});
window.addEventListener("pageshow",e=>{if(e.persisted)location.reload()});
window.addEventListener("hashchange",()=>{
 if(!/^#invite=[A-Za-z0-9_-]{20,256}$/.test(location.hash||""))return;
 if(!navigationAllowed()||!mayLeave()){alert("Ссылка получена. Завершите текущую операцию и откройте приглашение снова в новой вкладке.");return}
 readInvitation();run(async()=>{await session();await entryScreen()})
});
if("serviceWorker" in navigator&&isSecureContext)navigator.serviceWorker.register("/sw.js",{scope:"/",updateViaCache:"none"}).catch(()=>{});
async function start(){try{readInvitation();await session();await entryScreen()}catch(e){app.replaceChildren(panel(text("Не удалось подключиться к серверу."),button("Повторить",()=>run(start))));throw e}}
// Keep native PWA Back inside internal screens without serializing any private route/data.
function installInternalBack(){
 if(typeof history==='undefined'||typeof MutationObserver!=='function')return;
 const nonce=String(Date.now())+'-'+Math.random().toString(36).slice(2);
 const mark=slot=>({mini1cBack:nonce,slot});
 const ours=(value,slot)=>value?.mini1cBack===nonce&&value?.slot===slot;
 const target=()=>{
  const ds=app.querySelectorAll('dialog[open]');
  if(ds.length)return ()=>{ds[ds.length-1].close()};
  if(!user||invitationToken)return null;
  if(settingsOrigin)return ()=>workspaceNavigation(restoreSettingsOrigin);
  if(org){if(subView||settingsMode)return backToList;if(tab!=='home')return ()=>goto('home');return null}
  if(!app.querySelector('.org-chooser-scene')&&!app.querySelector('.login-scene'))return ()=>workspaceNavigation(()=>chooseOrg());
  return null
 };
 const needsGuard=()=>!!target()||!!pending||isDirty();
 const arm=()=>{
  if(document.hidden||!needsGuard()||ours(history.state,'guard'))return;
  if(navigator.userActivation&&navigator.userActivation.hasBeenActive!==true)return;
  try{if(!ours(history.state,'base'))history.replaceState(mark('base'),'');history.pushState(mark('guard'),'')}catch{}
 };
 window.addEventListener('popstate',event=>{
  if(!ours(event.state,'base'))return; // ignore unrelated, forward or old-document entries
  const action=target();
  if(!action&&!needsGuard())return; // stable root consumes guard once; next Back is normal
  arm(); // before asynchronous navigation, protects rapid Back while busy/dirty
  if(!navigationAllowed())return;
  if(action)action(); // existing mayLeave checks and modal cancel/close semantics
 });
 new MutationObserver(arm).observe(app,{subtree:true,childList:true,attributes:true,attributeFilter:['open','hidden','disabled']});
 document.addEventListener('visibilitychange',arm);
}
installInternalBack();
run(start);
