// State/DOM-shape regression of the exact production script with synthetic HTTP responses only.
// No registry service, real organization, credentials or browser is used.
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class FakeNode{
 constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.events=[];this.isConnected=true;this.classList={add:()=>{}}}
 append(...c){this.children.push(...c)}replaceChildren(...c){this.children=c}setAttribute(k,v){this[k]=v}addEventListener(k,v){this[k]=v}
 querySelectorAll(){return this.testControls||[]}querySelector(){return null}contains(n){return n.isConnected!==false}remove(){this.isConnected=false}
 dispatchEvent(e){this.events.push(e.type)}
}
const app=new FakeNode("app"),notice=new FakeNode("notice"),nodes={"#app":app,"#notice":notice};
const calls=[],responses=[];
const response=(status,data)=>({status,ok:status<300,json:async()=>data});
const context=vm.createContext({
 document:{hidden:false,addEventListener(){},querySelector:s=>nodes[s],createElement:t=>new FakeNode(t),createTextNode:s=>s,body:new FakeNode("body"),cookie:"csrftoken=test"},
 Node:FakeNode,Event:class{constructor(type,options){this.type=type;this.options=options}},window:{addEventListener(){},confirm(){return false},scrollTo(){}},navigator:{},isSecureContext:true,
 crypto:{randomUUID:()=>{throw Error("Read-only lookup must never issue an operation key")}},fetch:async(url,opt)=>{calls.push({url,opt});let r=responses.shift();if(typeof r==="function")r=await r();if(r instanceof Error)throw r;if(!r)throw Error("unexpected fetch");return r},
 FormData:class{},AbortController,setTimeout,clearTimeout,Intl,Date,URLSearchParams,console,location:{reload(){}}
});
vm.runInContext(fs.readFileSync("web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),context);
const ev=s=>vm.runInContext(s,context);
ev("var seenPanel,seenMatches;open=(label,p)=>{seenPanel=p;subView=true};showBuyerLookupMatches=(scope,controls,expected,rows,limited)=>{seenMatches={scope,controls,expected,rows,limited}};chooseOrg=()=>{snapshot=null;seenPanel=null};");
function walk(n,fn){if(n==null)return;if(n instanceof FakeNode){fn(n);for(const x of n.children)walk(x,fn)}}
function find(selector){let f;walk(ev("seenPanel"),n=>{if(selector(n))f=n});return f}
const lookupButton=()=>find(n=>n.className?.includes("inn-lookup-button"));
const getForm=()=>find(n=>n.tagName==="form");
const getInputs=()=>{const out={};walk(ev("seenPanel"),n=>{if(n.tagName==="input"&&n.name)out[n.name]=n});return out};
const a={id:"a",name:"A",role:"owner",revision:4},session=()=>response(200,{authenticated:true,actor:"1",organizations:[a]});
const active={name:"ООО Пример",inn:"7701234567",kpp:"770101001",address:"Россия, условный адрес",status:"ACTIVE",branch:"MAIN"};
const inactive={name:"Филиал Пример",inn:"7701234567",kpp:"770102001",address:"Условный адрес филиала",status:"LIQUIDATED",branch:"BRANCH"};
function setup(role="owner",demo=false,profile=true){
 context.a={...a,role};ev("user={actor:'1',organizations:[a]};org=a;tab='buyers';snapshot={revision:4};orgDemo="+demo+";orgProfileReady="+profile+";busy=false;pending=null;foregroundCheck=false;foregroundGate=null;app.hidden=false;seenMatches=null;");
}
(async()=>{
 // Demo and viewer never send lookup or capability requests; no lookup button.
 setup("owner",true);await ev("buyerForm()");assert.equal(calls.length,0);assert.equal(lookupButton(),undefined);
 setup("viewer",false);await ev("buyerForm()");assert.equal(calls.length,0);
 setup("editor",false,false);await ev("buyerForm()");assert.equal(calls.length,0);assert.equal(lookupButton(),undefined);
 // Absent provider: only a local GET capability; manual form remains.
 setup();responses.push(response(200,{enabled:false,reason:"not_configured",revision:4}));await ev("buyerForm()");
 assert.equal(calls.at(-1).opt.method,"GET");assert.equal(lookupButton(),undefined);assert.ok(getForm());
 const retry=find(n=>n.className?.includes("inn-lookup-retry"));assert.ok(retry);
 responses.push(response(200,{enabled:true,reason:"ready",revision:4}));retry.click();
 await new Promise(r=>setImmediate(r));assert.ok(lookupButton());assert.equal(calls.filter(c=>c.opt.method==="POST").length,0);
 // Configured real org: one capability GET, typing has made no POST.
 responses.push(response(200,{enabled:true,revision:4}));await ev("buyerForm()");
 assert.ok(lookupButton());assert.equal(calls.filter(c=>c.opt.method==="POST").length,0);
 const controls=getInputs();context.controls=controls;context.formNode=getForm();
 Object.assign(controls.name,{value:"Ручное название"});controls.inn.value=active.inn;
 controls.kpp.value="";controls.phone.value="+0000000";controls.email.value="manual@example.invalid";controls.contract.value="Договор 12";controls.address.value="Ручной адрес";
 ev("var scope=buyerLookupScope(formNode);scope.baseProvenance=Object.fromEntries(Object.keys(BASE_IDENTITY_LABELS).map(k=>[k,{value:controls[k].value,identity:controls.inn.value+'|'+controls.kpp.value,source:'manual'}]))");
 // Explicit lookup: only INN payload, no secret, no party save. Two candidates, inactive explicit, no auto fill.
 responses.push(response(200,{found:[active,inactive],limited:true,revision:4}),session());
 await ev("run(()=>lookupBuyer(scope,controls))");
 assert.equal(calls.filter(c=>c.opt.method==="POST").length,1);
 const post=calls.find(c=>c.opt.method==="POST");
 assert.equal(post.url,"/api/v1/orgs/a/counterparty-lookup");assert.deepEqual(JSON.parse(post.opt.body),{inn:active.inn});assert.equal(post.opt.headers["X-Mini-Actor"],"1");assert.equal(post.opt.headers["X-CSRFToken"],"test");assert.equal(post.opt.headers["Idempotency-Key"],undefined);
 assert.ok(ev("seenMatches.limited"));assert.equal(ev("seenMatches.rows.length"),2);assert.equal(ev("seenMatches.rows[1].status"),"LIQUIDATED");
 assert.equal(controls.name.value,"Ручное название");
 // Explicit fill changes only legal identity fields and emits input events for dirty guard.
 assert.equal(ev("fillBuyerFromLookup(scope,controls,seenMatches.rows[1],seenMatches.expected)"),true);
 assert.equal(controls.name.value,inactive.name);assert.equal(controls.kpp.value,inactive.kpp);assert.equal(controls.address.value,inactive.address);
 assert.equal(controls.phone.value,"+0000000");assert.equal(controls.email.value,"manual@example.invalid");assert.equal(controls.contract.value,"Договор 12");
 assert.ok(controls.name.events.includes("input"));assert.equal(controls.phone.events.length,0);
 assert.equal(calls.filter(c=>c.opt.method==="POST").length,1);
 // Exact KPP search does not silently select wrong branch; malformed fields rejected before filling.
 context.active=active;context.inactive=inactive;
 assert.throws(()=>ev("lookupMatches({found:[active],limited:false,revision:4},active.inn,inactive.kpp)"));
 assert.throws(()=>ev("lookupMatches({found:[{...active,name:'а'.repeat(151)}],limited:false,revision:4},active.inn)"));
 assert.throws(()=>ev("lookupMatches({found:[{...active,kpp:770101001}],limited:false,revision:4},active.inn)"));
 const prefix="123456789012",ogrn=prefix+String(BigInt(prefix)%11n%10n);
 context.registry={full_name:"Полное название",ogrn,management_name:"Тестовый руководитель",management_post:"",entrepreneur_name:""};
 assert.throws(()=>ev("lookupMatches({found:[{...active,registry:{...registry,ogrn:'invalid'}}],limited:false,revision:4},active.inn)"));
 ev("scope.registryControls=Object.fromEntries(Object.keys(REGISTRY_LIMITS).map(k=>[k,controls['registry_'+k]]));scope.registryIdentity=controls.inn.value+'|'+controls.kpp.value;scope.registryProvenance=Object.fromEntries(Object.keys(REGISTRY_LIMITS).map(k=>[k,{value:'',identity:scope.registryIdentity,source:'auto'}]));scope.registryPanel=document.createElement('details');scope.registryControls.management_post.value='Ручная должность';scope.registryProvenance.management_post={value:'Ручная должность',identity:scope.registryIdentity,source:'manual'};");
 assert.equal(ev("fillBuyerFromLookup(scope,controls,{...inactive,registry},{inn:inactive.inn,kpp:inactive.kpp})"),true);
 assert.equal(controls.registry_management_name.value,"Тестовый руководитель");
 assert.equal(controls.registry_management_post.value,"Ручная должность");
 assert.equal(controls.registry_ogrn.value,ogrn);
 // A→B without director/OGRN must not carry automatic A values into B.
 const bIdentity="1234567894",ipIdentity="123456789047";
 context.bResult={...active,inn:bIdentity,kpp:"123456789",registry:{full_name:"Организация B",ogrn:"",management_name:"",management_post:"",entrepreneur_name:""}};
 controls.inn.value=bIdentity;controls.kpp.value="";
 // Manual A field requires explicit confirmation; cancel leaves form untouched.
 assert.equal(ev("fillBuyerFromLookup(scope,controls,bResult,{inn:bResult.inn,kpp:''})"),false);
 assert.equal(controls.registry_management_name.value,"Тестовый руководитель");
 ev("scope.registryControls.management_post.value='';scope.registryProvenance.management_post={value:'',identity:bResult.inn+'|',source:'manual'}");
 assert.equal(ev("fillBuyerFromLookup(scope,controls,bResult,{inn:bResult.inn,kpp:''})"),true);
 assert.equal(controls.registry_management_name.value,"");assert.equal(controls.registry_ogrn.value,"");
 assert.equal(controls.registry_full_name.value,"Организация B");
 assert.equal(controls.address.value,active.address);
 assert.equal(ev("registryTransition({management_name:'A'},{management_name:{value:'A',identity:'A|',source:'auto'}},'B|').management_name.value"),"");
 // Explicit manual rebind is possible only after user confirmation.
 ev("window.confirm=()=>true");
 assert.equal(ev("registryTransition({management_name:'Ручной'},{management_name:{value:'Ручной',identity:'A|',source:'manual'}},'B|').management_name.value"),"Ручной");
 ev("window.confirm=()=>false");
 // IP query deliberately omits stale legal-entity KPP. Selection clears it.
 controls.inn.value=ipIdentity;controls.kpp.value="123456789";
 context.ipResult={name:"ИП Тест",inn:ipIdentity,kpp:"",address:"",status:"ACTIVE",branch:"INDIVIDUAL",registry:{full_name:"ИП Тест",ogrn:"",management_name:"",management_post:"",entrepreneur_name:"Условный Тест"}};
 assert.throws(()=>ev("lookupMatches({found:[{...ipResult,address:'Частный адрес'}],limited:false,revision:4},ipResult.inn)"));
 assert.equal(ev("lookupInput(controls).kpp"),"");
 assert.equal(ev("lookupInput(controls).originalKpp"),"123456789");
 assert.equal(ev("fillBuyerFromLookup(scope,controls,ipResult,lookupInput(controls))"),true);
 assert.equal(controls.kpp.value,"");assert.equal(controls.registry_management_name.value,"");assert.equal(controls.address.value,"");
 // A same-identity handwritten IP address is not erased by a missing provider field.
 controls.address.value="Ручной адрес ИП";ev("scope.baseProvenance.address={value:controls.address.value,identity:controls.inn.value+'|',source:'manual'}");
 assert.equal(ev("fillBuyerFromLookup(scope,controls,ipResult,lookupInput(controls))"),true);assert.equal(controls.address.value,"Ручной адрес ИП");
 // A stale manual address, when provider has none, requires explicit rebind.
 assert.equal(ev("registryTransition({name:'Имя',address:'Ручной адрес'},{name:{value:'Имя',identity:'A|',source:'auto'},address:{value:'Ручной адрес',identity:'A|',source:'manual'}},'B|',{},BASE_IDENTITY_LABELS)"),null);
 ev("window.confirm=()=>true");assert.equal(ev("registryTransition({name:'Имя',address:'Ручной адрес'},{name:{value:'Имя',identity:'A|',source:'auto'},address:{value:'Ручной адрес',identity:'A|',source:'manual'}},'B|',{},BASE_IDENTITY_LABELS).address.value"),"Ручной адрес");ev("window.confirm=()=>false");
 // Restore earlier context for existing failure/retry assertions.
 controls.inn.value=inactive.inn;controls.kpp.value=inactive.kpp;controls.name.value=inactive.name;


 const name=controls.name.value,phone=controls.phone.value;
 responses.push(response(503,{error:"lookup_unavailable"}));await ev("run(()=>lookupBuyer(scope,controls))");
 assert.equal(controls.name.value,name);assert.equal(controls.phone.value,phone);
 assert.match(notice.textContent,/вручную|недоступен/);
 assert.equal(JSON.parse(calls.at(-1).opt.body).kpp,inactive.kpp);
 // Invalid local input prevents any request.
 const prior=calls.length;controls.inn.value="123";await ev("run(()=>lookupBuyer(scope,controls))");assert.equal(calls.length,prior);
 controls.inn.value=active.inn;
 // Delayed result cannot display/overwrite after a scope change. Real navigation is gated while busy.
 controls.kpp.value="";let release,entered;
 const held=new Promise(r=>release=r),started=new Promise(r=>entered=r);
 responses.push(()=>{entered();return held});ev("seenMatches=null");
 const pending=ev("run(()=>lookupBuyer(scope,controls))");await started;
 ev("var picker={value:'b'};changeOrg('b',picker)");assert.equal(ev("org.id"),"a");assert.equal(ev("picker.value"),"a");
 ev("org={id:'b',role:'owner',revision:4}");release(response(200,{found:[active],limited:false,revision:4}));await pending;
 assert.equal(ev("seenMatches"),null);assert.equal(controls.name.value,name);
 // Service result after same user's role revocation must not show candidate or retain old form.
 setup();responses.push(response(200,{enabled:true,revision:4}));await ev("buyerForm()");context.controls=getInputs();context.formNode=getForm();context.controls.inn.value=active.inn;context.controls.kpp.value="";ev("scope=buyerLookupScope(formNode)");
 responses.push(response(200,{found:[active],limited:false,revision:4}),response(200,{authenticated:true,actor:"1",organizations:[{...a,role:"viewer"}]}));
 await ev("run(()=>lookupBuyer(scope,controls))");assert.equal(ev("seenMatches"),null);assert.equal(ev("seenPanel"),null);
 console.log("INN_UI_STATE_OK: demo/viewer gate, capability, explicit POST, multiple branches, inactive, selective fill/input events, invalid/failure, delayed scope switch and role revocation");
})().catch(e=>{console.error(e);process.exit(1)});
