// State-focused unit test of exact script, not a browser or layout test.
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class FakeNode {constructor(){this.children=[];this.dataset={};} append(...c){this.children.push(...c)} replaceChildren(...c){this.children=c} setAttribute(k,v){this[k]=v} addEventListener(k,v){this[k]=v} querySelectorAll(){return this.testControls||[]} querySelector(){return null} remove(){}}
const nodes={"#app":new FakeNode(),"#notice":new FakeNode()};
const calls=[],responses=[];
const response=(status,data)=>({status,ok:status<300,json:async()=>data});
const context=vm.createContext({document:{addEventListener(){},querySelector:s=>nodes[s],createElement:()=>new FakeNode(),createTextNode:s=>s,body:new FakeNode(),cookie:"csrftoken=test"},Node:FakeNode,window:{addEventListener(){},confirm(){return false},scrollTo(){}},navigator:{},isSecureContext:true,crypto:{randomUUID:()=>"11111111-1111-4111-8111-111111111111"},fetch:async(url,opt)=>{calls.push({url,opt});let r=responses.shift();if(typeof r==="function")r=await r();if(r instanceof Error)throw r;if(!r)throw Error("unexpected fetch");return r},FormData:class{constructor(f){this.value=f.control.disabled?null:f.control.value}},AbortController,setTimeout,clearTimeout,Intl,Date,URLSearchParams,console,location:{reload(){}}});
let script=fs.readFileSync("web/server-ui.js","utf8");
script=script.replace(/run\(start\);\s*$/,"");
vm.runInContext(script,context);
const ev=s=>vm.runInContext(s,context);
// State harness intentionally stubs layout: browser test checks actual DOM, styles and selectors.
ev("var published=[];ensureShell=()=>new Node();syncShell=()=>{};render=()=>published.push({org:org.id,tab,revision:snapshot.revision,rows:snapshot.rows});focusHeading=()=>{};");
(async()=>{
 assert.equal(ev("minor('1234,56',2)"),123456);
 ev("var got;var formNode=form([],f=>{got=f.value});var control={disabled:false,value:'present',dataset:{}};formNode.control=control;app.testControls=[control];formNode.submit({preventDefault(){},currentTarget:formNode});");
 await new Promise(r=>setImmediate(r));
 assert.equal(ev("got"),"present");ev("app.testControls=[]");

 assert.throws(()=>ev("minor('1.234',2)"));
 ev("user={actor:'1'};org={id:'a',role:'owner'};tab=\"invoices\";orgDemo=true;orgProfileReady=true;snapshot={revision:2};");
 responses.push(Error("lost"));
 await ev("write('movements',{value:100})");
 assert.equal(ev("pending.uncertain"),true);
 assert.equal(ev("pending.body.expected_revision"),2);
 responses.push(response(200,{revision:3}),response(200,{authenticated:true,actor:"1",organizations:[{id:"a",role:"owner",revision:3,name:"A"}]}),response(200,{revision:3,count:0,rows:[],demo:true,profile_ready:true}));
 await ev("sendPending()");
 assert.equal(ev("pending"),null);
 assert.equal(calls[0].opt.headers["Idempotency-Key"],calls[1].opt.headers["Idempotency-Key"]);
 assert.equal(calls[0].opt.body,calls[1].opt.body);
 assert.equal(calls[0].opt.headers["X-Mini-Actor"],"1");
 responses.push(Error("lost"),response(403,{error:"forbidden"}));
 await ev("write('movements',{value:200})");
 await ev("sendPending()");
 assert.equal(ev("pending"),null);assert.equal(ev("snapshot"),null);
 ev("user={actor:'1'};org={id:'a',role:'owner'};snapshot={revision:3};");
 responses.push(response(401,{error:"account_changed"}));
 await ev("write('movements',{value:300})");
 assert.equal(ev("user"),null);assert.equal(ev("pending"),null);
 // Simulate delayed A result while newly mounted controls receive events. The old version mutates globals before busy guard; this test would fail.
 ev("user={actor:'1',organizations:[{id:'a',name:'A',role:'owner',revision:4},{id:'b',name:'B',role:'owner',revision:9}]};org=user.organizations[0];tab='invoices';page=1;query='';statusFilter='all';orgDemo=true;orgProfileReady=true;snapshot={revision:4};");
 let release,started;
 const held=new Promise(r=>release=r),entered=new Promise(r=>started=r);
 responses.push(response(200,{authenticated:true,actor:"1",organizations:[{id:"a",name:"A",role:"owner",revision:4},{id:"b",name:"B",role:"owner",revision:9}]}),()=>{started();return held});
 const a=ev("run(load)");await entered;
 ev("var orgSelect={value:'b'};changeOrg('b',orgSelect);goto('buyers');");
 assert.equal(ev("org.id"),"a");assert.equal(ev("tab"),"invoices");assert.equal(ev("orgSelect.value"),"a");
 release(response(200,{revision:4,count:1,rows:[{buyer:"A-only"}],demo:true,profile_ready:true}));await a;
 assert.equal(ev("published.at(-1).org"),"a");assert.equal(ev("published.at(-1).rows[0].buyer"),"A-only");
 // A deliberate stale context mutation (not reachable through controls) is rejected before publish.
 let release2,started2;const held2=new Promise(r=>release2=r),entered2=new Promise(r=>started2=r);
 responses.push(response(200,{authenticated:true,actor:"1",organizations:[{id:"a",name:"A",role:"owner",revision:4},{id:"b",name:"B",role:"owner",revision:9}]}),()=>{started2();return held2});
 const prior=ev("published.length"),a2=ev("run(load)");await entered2;ev("org=user.organizations[1]");release2(response(200,{revision:4,count:1,rows:[{buyer:"A-only"}],demo:true,profile_ready:true}));await a2;
 assert.equal(ev("published.length"),prior);assert.equal(ev("snapshot"),null);
 // Dirty editor cannot be left without explicit confirmation; known rejection never silently replaces input.
 ev("user={actor:'1',organizations:[{id:'a',name:'A',role:'owner',revision:4}]};org=user.organizations[0];tab='drafts';snapshot={revision:4};activeDirty=()=>true;");
 ev("goto('buyers')");assert.equal(ev("tab"),"drafts");assert.equal(ev("isDirty()"),true);
 responses.push(response(409,{error:"revision_conflict"}));await assert.rejects(ev("write('drafts',{draft:null,invoice:{date:'2026-12-22'}})"));
 assert.equal(ev("isDirty()"),true);assert.equal(ev("snapshot.revision"),4);assert.equal(ev("pending"),null);
 // A failed foreground identity check hides the original form, preserves its dirty state in memory and gates navigation until revalidated.
 ev("var originalView=app.children;document.hidden=false;");
 responses.push(Error("network unavailable"));await ev("beginForegroundCheck()");
 assert.equal(ev("app.hidden"),true);assert.equal(ev("isDirty()"),true);assert.equal(ev("app.children===originalView"),true);assert.ok(ev("foregroundGate"));
 ev("goto('buyers')");assert.equal(ev("tab"),"drafts");
 responses.push(response(200,{authenticated:true,actor:"1",organizations:[{id:"a",name:"A",role:"owner",revision:4}]}));await ev("beginForegroundCheck()");
 assert.equal(ev("app.hidden"),false);assert.equal(ev("isDirty()"),true);assert.equal(ev("app.children===originalView"),true);assert.equal(ev("foregroundGate"),null);
 assert.match(ev("displayMoney(9007199254740991)"),/,91/);
 assert.equal(ev("lineTotal('1,005','1')"),101);
 // Exact draft discard action: cancellation, confirmed scoped request, role and stale-session guard.
 ev(`var deleted=[];var confirmed=false;var confirmation="";var revokeDelete=false;
  tab="drafts";user={actor:"1",organizations:[{id:"a",role:"owner",revision:4}]};org=user.organizations[0];snapshot={revision:4};foregroundGate=null;foregroundCheck=false;
  window.confirm=m=>{confirmation=m;return confirmed};session=async()=>{if(revokeDelete)user.actor="2";return true};
  write=async(path,data,rev)=>deleted.push([path,data.draft,rev]);activeDirty=()=>true;
  var dr={id:"draft-id",buyer:"Тестовый покупатель",data:{number:7}};
 `);
 await ev("discardInvoiceDraft(dr)");assert.equal(ev("deleted.length"),0);
 assert.match(ev("confirmation"),/Черновик № 7 · Тестовый покупатель/);assert.match(ev("confirmation"),/Несохранённые изменения/);
 await ev("confirmed=true;discardInvoiceDraft(dr)");assert.deepEqual(JSON.parse(ev("JSON.stringify(deleted)")),[["drafts/discard","draft-id",4]]);
 await ev("org.role='viewer';discardInvoiceDraft(dr)");assert.equal(ev("deleted.length"),1);
 await ev("org.role='owner';revokeDelete=true;discardInvoiceDraft(dr)");assert.equal(ev("deleted.length"),1);
 // Execute the actual direct-invoice helper and chooser in an isolated state VM;
 // no layout assertion is implied. Browser regression separately checks DOM.
 const realizationSource=fs.readFileSync("web/realization-ui.js","utf8");
 const directContext=vm.createContext({document:{hidden:false},app:{hidden:false},console,
  dateNow:()=>"2026-12-29",window:{confirm:()=>false}});
 vm.runInContext(realizationSource,directContext);
 const directEv=s=>vm.runInContext(s,directContext);
 directEv(`var busy=false,pending=null,foregroundCheck=false,foregroundGate=null,tab="invoices",
  user={actor:"a",appearance_scope:"scopeA"},org={id:"A",role:"owner",revision:1},snapshot={revision:1},orgProfileReady=true,
  events=[],scenario={},invoice={id:"I",status:"issued",buyer:{name:"Синтетический покупатель"},party:"P",number:13,date:"2026-02-02",contract:"Договор",vat:"none",lines:[{name:"Трос",unit:"кг",qty:230,price:395000,total:90850}]};
  const navigationAllowed=()=>!busy&&!pending&&!foregroundCheck&&!foregroundGate&&!document.hidden;
  const canWrite=()=>org.role==="owner";
  async function goto(k){tab=k;if(scenario.switchOrg)org={...org,id:"B"}}
  async function run(fn){if(busy)return;busy=true;try{await fn()}finally{busy=false}}
  const originalNew=realNew;
  realNew=(source)=>events.push(["new",busy,source.inv.id]);
  realDetail=async id=>events.push(["detail",id]);
  realFetch=async (scope,path)=>{events.push(path);
   if(path.startsWith("realizations")){const count=scenario.count||0;return {count,rows:Array.from({length:count},(_,i)=>({id:"R"+i,status:"draft",number:null,data:{kind:"act",date:"2026-12-29"}}))}}
   if(scenario.switchActor){user.actor="b";return null}
   return {...invoice,status:scenario.void?"void":"issued"}
  };
  function alert(message){events.push(["alert",message])}
  function shortDate(d){return d}
  var legacyLabels=[],legacyActions=[];
  function actionMenu(title,choices){events.push(["legacy",choices.length]);legacyLabels=choices.map(c=>c[0]);legacyActions=choices.map(c=>c[1])}
  function resetCase(x){scenario=x;events=[];tab="invoices";user.actor="a";org={id:"A",role:"owner",revision:1};snapshot={revision:1}}
 `);
 for(const [scenario,expected] of [
  [{},["realizations?invoice=I","invoices/I",["new",false,"I"]]],
  [{count:1},["realizations?invoice=I",["detail","R0"]]],
  [{count:2},["realizations?invoice=I",["legacy",2]]],
  [{switchOrg:true},[]],
  [{switchActor:true},["realizations?invoice=I","invoices/I"]],
  [{void:true},["realizations?invoice=I","invoices/I",["alert","Счёт больше не актуален."]]]
 ]){
  directEv("resetCase("+JSON.stringify(scenario)+")");await directEv("realFromInvoice('I')");
  assert.deepEqual(JSON.parse(directEv("JSON.stringify(events)")),expected)
 }
 // Same kind/date/number/status must still have distinct visible identities.
 directEv(`resetCase({count:2});realFetch=async ()=>({count:2,rows:["12345678-0000-4000-8000-000000000001","12345678-0000-4000-8000-000000000002"].map(id=>({id,status:"draft",number:null,data:{kind:"act",date:"2026-12-29"}}))})`);
 await directEv("realFromInvoice('I')");
 const duplicateLabels=JSON.parse(directEv("JSON.stringify(legacyLabels)"));
 assert.equal(new Set(duplicateLabels).size,2);assert.match(duplicateLabels[0],/ID 12345678-0000-4000-8000-000000000001$/);assert.match(duplicateLabels[1],/ID 12345678-0000-4000-8000-000000000002$/);
 directEv("legacyActions[1]()");await new Promise(r=>setImmediate(r));
 assert.deepEqual(JSON.parse(directEv("JSON.stringify(events.at(-1))")),["detail","12345678-0000-4000-8000-000000000002"]);
 const prefill=JSON.parse(directEv("JSON.stringify(realInvoicePrefill('upd2',invoice))"));
 assert.equal(prefill.data.lines[0].kind,"");assert.equal(prefill.data.lines[0].qty,230);assert.equal(prefill.data.lines[0].price,395000);assert.equal(prefill.data.lines[0].total,90850);
 assert.equal(prefill.data.invoice,"I");assert.equal(prefill.data.contract,"Договор");assert.equal(prefill.data.number,null);assert.equal(prefill.data.event_date,"2026-12-29");
 assert.equal(directEv("realInvoicePrefill('act',invoice).data.lines[0].kind"),"service");
 assert.equal(directEv("invoice.lines[0].kind"),undefined);
 const typedPrefill=JSON.parse(directEv("JSON.stringify(realInvoicePrefill('upd2',{...invoice,lines:[{...invoice.lines[0],kind:'goods',code:'0007'}]}))"));
 assert.equal(typedPrefill.data.lines[0].kind,"goods");assert.equal(typedPrefill.data.lines[0].code,"0007");assert.equal(typedPrefill.data.lines[0].qty,230);

 directEv(`var last=null,lastDialog=null,accepted=false,revokeOnSession=false;
  window.confirm=()=>accepted;
  realNew=originalNew;
  function el(tag,attrs,...children){return {tag,attrs,children}}
  function icon(){return {}}
  function text(s){return s}
  function modal(title,content){lastDialog={title,content,closed:false,close(){this.closed=true},classList:{add(){}}};return lastDialog}
  function session(){if(revokeOnSession)user.actor="b";return true}
  realHide=()=>events.push(["hidden"]);
  realForm=async (kind,record)=>events.push(["form",kind,record.data.lines[0].kind]);
  const priorRun=run;run=fn=>last=priorRun(fn);
  function openSource(){resetCase({});tab="realizations";realNew({s:realScope(),inv:invoice})}
  function pick(n){lastDialog.content.children[0][n].attrs.click()}
 `);
 directEv("openSource();accepted=false;pick(1)");
 assert.equal(directEv("lastDialog.closed"),false);assert.equal(directEv("events.length"),0);
 directEv("accepted=true;pick(1)");await directEv("last");
 assert.equal(directEv("lastDialog.closed"),true);assert.deepEqual(JSON.parse(directEv("JSON.stringify(events)")),[["form","act","service"]]);
 directEv("openSource();pick(0)");await directEv("last");
 assert.deepEqual(JSON.parse(directEv("JSON.stringify(events)")),[["form","upd2",""]]);
 directEv("openSource();invoice.lines[0].kind='goods';accepted=true;pick(1)");
 assert.equal(directEv("lastDialog.closed"),false);
 assert.deepEqual(JSON.parse(directEv("JSON.stringify(events)")),[["alert","В счёте есть товары. Выберите УПД."]]);
 directEv("delete invoice.lines[0].kind");
 directEv("openSource();user.actor='other';pick(0)");
 assert.equal(directEv("lastDialog.closed"),false);assert.equal(directEv("events.length"),0);
 directEv("openSource();revokeOnSession=true;pick(0)");await directEv("last");
 assert.deepEqual(JSON.parse(directEv("JSON.stringify(events)")),[["hidden"]]);
 // Saved print asset IDs are frozen until an explicit native checkbox toggle.
 ev(`var sel=invoicePrintSelection({stamp:"s1",signature:"g1"},null)`);
 assert.equal(ev("sel.state().checked"),false);assert.equal(ev("sel.state().disabled"),false);
 assert.deepEqual(JSON.parse(ev("JSON.stringify(sel.snapshot())")),{});
 ev("sel.toggle()");assert.deepEqual(JSON.parse(ev("JSON.stringify(sel.snapshot())")),{stamp:"s1",signature:"g1"});
 ev("sel=invoicePrintSelection({stamp:'s1',signature:'g1'},{stamp:'s1'})");
 assert.equal(ev("sel.state().checked"),true);assert.equal(ev("sel.state().indeterminate"),true);assert.deepEqual(JSON.parse(ev("JSON.stringify(sel.snapshot())")),{stamp:"s1"});
 ev("sel.toggle()");assert.deepEqual(JSON.parse(ev("JSON.stringify(sel.snapshot())")),{});
 ev("sel.toggle()");assert.deepEqual(JSON.parse(ev("JSON.stringify(sel.snapshot())")),{stamp:"s1",signature:"g1"});
 ev("sel=invoicePrintSelection({stamp:'updated'},{stamp:'old',signature:'old-sign'})");
 assert.equal(ev("sel.state().indeterminate"),true);assert.deepEqual(JSON.parse(ev("JSON.stringify(sel.snapshot())")),{stamp:"old",signature:"old-sign"});
 ev("sel.toggle();sel.toggle()");assert.deepEqual(JSON.parse(ev("JSON.stringify(sel.snapshot())")),{stamp:"updated"});assert.equal(ev("sel.state().indeterminate"),false);
 ev("sel=invoicePrintSelection({}, {stamp:'old'})");assert.equal(ev("sel.state().disabled"),false);ev("sel.toggle()");assert.equal(ev("sel.state().disabled"),true);
 console.log("CLIENT_STATE_OK: exact-key retry, account isolation, delayed-org read race, dirty guard, exact money, direct realization");
})().catch(e=>{console.error(e);process.exit(1)});
