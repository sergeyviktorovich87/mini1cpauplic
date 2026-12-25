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
 console.log("CLIENT_STATE_OK: exact-key retry, account isolation, delayed-org read race, dirty guard, exact money");
})().catch(e=>{console.error(e);process.exit(1)});
