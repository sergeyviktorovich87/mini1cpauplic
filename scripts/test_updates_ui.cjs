// Reproduce DOMString coercion by replaceChildren; exercise the exact production UI.
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class Node{
 constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.hidden=false;this.isConnected=true;}
 append(...nodes){this.children.push(...nodes.map(n=>n instanceof Node?n:String(n)))}
 replaceChildren(...nodes){this.children=[];this.append(...nodes)}
 setAttribute(k,v){this[k]=String(v)}
 addEventListener(){}
}
const app=new Node("app"),notice=new Node("notice");
const ctx=vm.createContext({Node,document:{querySelector:s=>({"#app":app,"#notice":notice})[s],createElement:t=>new Node(t),createTextNode:s=>String(s),addEventListener(){},hidden:false},window:{addEventListener(){}},navigator:{},location:{},Intl,Date,URL,URLSearchParams,console,setTimeout:()=>1,clearTimeout(){}});
vm.runInContext(fs.readFileSync(process.argv[2]||"web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),ctx);
const e=s=>vm.runInContext(s,ctx);
e('user={actor:"7",appearance_scope:"demo",update_admin:true};org={id:"synthetic",role:"owner"};settingsMode="child";open=(label,node)=>app.replaceChildren(node);api=async()=>response;');
function rendered(n){return n instanceof Node?n.children.map(rendered).join(" "):n}
function all(n,tag){return n instanceof Node?[...(n.tagName===tag?[n]:[]),...n.children.flatMap(c=>all(c,tag))]:[]}
(async()=>{
 for(const [state,pending,stale] of [["unconfigured",false,false],["unavailable",false,false],["ready",false,false],["checking",false,false],["available",false,false],["available",false,true],["ready",true,false],["applying",false,false],["up_to_date",false,false],["updated",false,false],["held",false,false],["error",false,false]]){
  ctx.response={state,pending,stale,configured:state!=="unconfigured",auto_enabled:true,current_version:"0.1.1-alpha21",available:"0.1.1-alpha22",checked_at:"2026-12-27T05:00:00Z",can_check:!pending,can_apply:state==="available"&&!pending&&!stale,changes:["Синтетическое исправление"]};
  await e("updatesScreen()");
  const card=all(app,"section")[0];assert.ok(card,state);
  assert.doesNotMatch(rendered(card),/\bnull\b|\bundefined\b/,state+" must not contain coerced optional children");
  assert.ok(all(card,"h2").length===1,state);
  assert.equal(all(card,"h3").length,state==="available"&&!stale?1:0,state);
  if(state==="unconfigured")assert.match(rendered(card),/публичный канал обновлений/);
  if(state==="held")assert.match(rendered(card),/Автоустановка не пропускает выпуски/);
  if(stale)assert.match(rendered(card),/Проверка устарела/);
  assert.equal(all(card,"button")[1].disabled,!ctx.response.can_apply,state);
 }
 console.log("UPDATES_UI_STATES_OK 12 states, no DOMString null, correct notices and actions");
})().catch(err=>{console.error(err);process.exit(1)});
