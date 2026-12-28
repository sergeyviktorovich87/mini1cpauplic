// Reproduce DOMString coercion by replaceChildren; exercise the exact production UI.
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class Node{
 constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.hidden=false;this.isConnected=true;}
 append(...nodes){this.children.push(...nodes.map(n=>n instanceof Node?n:String(n)))}
 replaceChildren(...nodes){this.children=[];this.append(...nodes)}
 setAttribute(k,v){this[k]=String(v)}
 addEventListener(k,f){(this.events??={})[k]=f}
 click(){return this.events?.click?.()}

}
const app=new Node("app"),notice=new Node("notice");
const timers=new Map();let seq=0;
const evt=()=>{const events=new Map();return {addEventListener(k,f){if(!events.has(k))events.set(k,new Set());events.get(k).add(f)},removeEventListener(k,f){events.get(k)?.delete(f)},fire(k){for(const f of [...(events.get(k)||[])])f()}}};
const doc={...evt(),querySelector:s=>({"#app":app,"#notice":notice})[s],createElement:t=>new Node(t),createTextNode:s=>String(s),hidden:false};
const win={...evt(),confirm:()=>true};
const ctx=vm.createContext({Node,document:doc,window:win,navigator:{},location:{},Intl,Date,URL,URLSearchParams,console,setTimeout:fn=>{timers.set(++seq,fn);return seq},clearTimeout:id=>timers.delete(id)});
vm.runInContext(fs.readFileSync(process.argv[2]||"web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),ctx);
const e=s=>vm.runInContext(s,ctx);
e('user={actor:"7",appearance_scope:"demo",update_admin:true};org={id:"synthetic",role:"owner"};settingsMode="child";open=(label,node)=>{const prev=app.children[0]?.children[0];if(prev)prev.isConnected=false;app.replaceChildren(node)};api=async()=>response;run=async fn=>fn();session=async()=>true;mayLeave=()=>true;');
function rendered(n){return n instanceof Node?n.children.map(rendered).join(" "):n}
function all(n,tag){return n instanceof Node?[...(n.tagName===tag?[n]:[]),...n.children.flatMap(c=>all(c,tag))]:[]}
(async()=>{
 for(const [state,pending,stale] of [["unconfigured",false,false],["unavailable",false,false],["ready",false,false],["checking",false,false],["available",false,false],["available",false,true],["ready",true,false],["applying",false,false],["up_to_date",false,false],["updated",false,false],["held",false,false],["error",false,false]]){
  ctx.response={state,pending,stale,configured:state!=="unconfigured",auto_enabled:true,current_version:"0.1.1-alpha28",available:"0.1.1-alpha29",checked_at:"2026-12-27T05:00:00Z",can_check:!pending,can_apply:state==="available"&&!pending&&!stale,changes:["Синтетическое исправление"]};
  await e("updatesScreen()");
  const card=all(app,"section")[0];assert.ok(card,state);
  assert.doesNotMatch(rendered(card),/\bnull\b|\bundefined\b/,state+" must not contain coerced optional children");
  assert.ok(all(card,"h2").length===1,state);assert.equal(all(card,"button").length,2,state);
  assert.equal(all(card,"h3").length,state==="available"&&!stale?1:0,state);
  if(state==="unconfigured")assert.match(rendered(card),/публичный канал обновлений/);
  if(state==="held")assert.match(rendered(card),/Автоустановка не пропускает выпуски/);
  if(stale)assert.match(rendered(card),/Проверка устарела/);
  assert.equal(all(card,"button")[1].disabled,!ctx.response.can_apply,state);
 }
 const retryAt=Math.floor(Date.now()/1000)+120;
 const yakutsk=new Intl.DateTimeFormat("ru-RU",{timeZone:"Asia/Yakutsk",dateStyle:"short",timeStyle:"short"}).format(new Date(retryAt*1000))+" (Якутск)";
 for(const [reason,notice] of [["GITHUB_RATE_LIMITED","GitHub временно ограничил запросы."],["GITHUB_RATE_BUDGET_LOW","Лимита запросов GitHub недостаточно для безопасной проверки."],["ATTESTATION_TRUST_ROOT_UNAVAILABLE","Не удалось получить корневые сертификаты для проверки подписи."]]){
  ctx.response={state:"error",pending:false,configured:true,current_version:"0.1.1-alpha29",checked_at:new Date().toISOString(),can_check:false,can_apply:false,advice:{reason,retry_at:retryAt,message:"UNTRUSTED_SENTINEL"}};
  await e("updatesScreen()");const card=all(app,"section")[0],output=rendered(card);
  assert.ok(output.includes(notice+" Повторить проверку после "+yakutsk+"."),reason);assert.doesNotMatch(output,/UNTRUSTED_SENTINEL|\bnull\b|\bundefined\b/);
  assert.equal(all(card,"button")[0].disabled,true);assert.equal(all(card,"button")[1].disabled,true);
 }
 for(const advice of [{reason:"UNTRUSTED_SENTINEL",retry_at:retryAt},{reason:"GITHUB_RATE_LIMITED",retry_at:Math.floor(Date.now()/1000)-1},{reason:"GITHUB_RATE_LIMITED",retry_at:10**15},null]){
  ctx.response={...ctx.response,can_check:true,advice};await e("updatesScreen()");const card=all(app,"section")[0];assert.doesNotMatch(rendered(card),/UNTRUSTED_SENTINEL|Повторить проверку после/);assert.equal(all(card,"button")[0].disabled,false);assert.equal(all(card,"button")[1].disabled,true);
 }

 const card=()=>all(app,"section")[0], buttons=()=>all(card(),"button");
 const reset=()=>{if(card())card().isConnected=false;timers.clear()};
 const base={state:"available",pending:false,configured:true,stale:false,current_version:"0.1.1-alpha28",available:"0.1.1-alpha29",checked_at:new Date().toISOString(),can_check:true,can_apply:true,request_id:"old",changes:["test"]};
 let calls=[],responses=[],fallback=null;
 ctx.mockApi=async(path,method,payload)=>{calls.push({path,method,payload});const v=responses.length?responses.shift():fallback;if(v instanceof Error)throw v;return v};
 e('api=mockApi');
 const advance=async()=>{const it=timers.entries().next();assert.equal(it.done,false,"poll must be scheduled");const [k,fn]=it.value;timers.delete(k);fn();await new Promise(setImmediate)};
 reset();responses=[base,{accepted:true,request_id:"new"},{...base},new Error("offline"),{...base,state:"checking",request_id:"new",pending:true,can_check:false,can_apply:false},{...base,request_id:"new"},{accepted:true,request_id:"install"},{...base,state:"updated",request_id:"install",can_apply:false}];
 await e("updatesScreen()");assert.equal(buttons().length,2);await buttons()[0].click();
 assert.equal(buttons()[0].disabled,true);assert.equal(buttons()[1].disabled,true);assert.equal(all(card(),"h3").length,0);
 await advance();assert.match(rendered(card()),/Нет связи/);assert.equal(buttons().length,1);
 await advance();assert.equal(buttons()[1].disabled,true);await advance();assert.equal(buttons()[1].disabled,false);assert.equal(timers.size,0);
 await buttons()[1].click();assert.equal(buttons()[1].disabled,true);assert.deepEqual(JSON.parse(JSON.stringify(calls.filter(x=>x.method==="POST").map(x=>x.payload))),[{action:"check"},{action:"apply",checked_request_id:"new"}]);assert.equal(timers.size,0);
 reset();calls=[];responses=[base,new Error("ambiguous POST")];fallback=base;
 await e("updatesScreen()");await buttons()[0].click();assert.equal(buttons()[1].disabled,true);
 for(let i=0;i<59;i++)await advance();
 assert.equal(timers.size,0);assert.equal(buttons()[0].disabled,false);assert.equal(buttons()[1].disabled,true);assert.equal(calls.filter(x=>x.method==="POST").length,1);
 reset();calls=[];responses=[{...base,state:"checking",request_id:"old",can_check:false,can_apply:false}];fallback=base;
 await e("updatesScreen()");doc.hidden=true;await advance();assert.equal(calls.length,1);doc.hidden=false;
 win.fire("focus");await advance();assert.equal(calls.length,2);
 reset();calls=[];responses=[{...base,state:"checking",request_id:"old",can_check:false,can_apply:false}];await e("updatesScreen()");card().isConnected=false;await advance();assert.equal(calls.length,1);assert.equal(timers.size,0);
 console.log("UPDATES_AUTOPOLL_OK exact request, stale response, transient GET, no auto replay, bounded ambiguity, hidden/detached cleanup");
 console.log("UPDATES_UI_STATES_OK 12 states, no DOMString null, correct notices and actions, 7 advice cases");
})().catch(err=>{console.error(err);process.exit(1)});
