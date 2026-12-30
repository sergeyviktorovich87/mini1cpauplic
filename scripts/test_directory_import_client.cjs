// Actual source client state, synthetic file/DOM/network; no browser/layout claim.
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class FakeNode{
 constructor(tag="div"){this.tagName=tag.toUpperCase();this.children=[];this.dataset={};this.attributes={};this.events={};this.value="";this.disabled=false;this.hidden=false;this.checked=false;this.parent=null;this._text="";this.classList={add:(...x)=>{this.className=[this.className,...x].filter(Boolean).join(" ")}}}
 append(...items){for(const x of items){if(x instanceof FakeNode)x.parent=this;this.children.push(x)}}
 replaceChildren(...items){for(const x of this.children)if(x instanceof FakeNode)x.parent=null;this.children=[];this._text="";this.append(...items)}
 setAttribute(k,v){this.attributes[k]=v;if(k==="hidden"||k==="disabled"||k==="checked"||k==="open")this[k]=true;else if(k==="name"||k==="type")this[k]=String(v)}
 getAttribute(k){return this.attributes[k]??null}
 addEventListener(k,v){(this.events[k]??=[]).push(v)}
 dispatch(k,e={}){for(const fn of this.events[k]||[])fn({target:this,currentTarget:this,preventDefault(){},...e})}
 contains(x){return this===x||this.children.some(c=>c instanceof FakeNode&&c.contains(x))}
 get isConnected(){return this===nodes["#app"]||!!this.parent?.isConnected}
 get textContent(){return this._text+this.children.map(c=>c instanceof FakeNode?c.textContent:String(c)).join("")}
 set textContent(v){this.replaceChildren();this._text=String(v)}
 querySelectorAll(){return []}querySelector(){return null}remove(){if(this.parent){this.parent.children=this.parent.children.filter(x=>x!==this);this.parent=null}}focus(){}
}
const nodes={"#app":new FakeNode(),"#notice":new FakeNode()},calls=[],responses=[];
const response=(status,data)=>({status,ok:status<300,json:async()=>data});
const context=vm.createContext({document:{hidden:false,addEventListener(){},querySelector:s=>nodes[s],createElement:t=>new FakeNode(t),createTextNode:s=>s,body:new FakeNode(),cookie:"csrftoken=synthetic"},Node:FakeNode,window:{addEventListener(){},confirm(){return true},scrollTo(){}},navigator:{},isSecureContext:true,crypto:{randomUUID:()=>"11111111-1111-4111-8111-111111111111"},fetch:async(url,opt)=>{calls.push({url,opt});let r=responses.shift();if(typeof r==="function")r=await r();if(r instanceof Error)throw r;if(!r)throw Error("unexpected fetch");return r},Blob,TextDecoder,AbortController,setTimeout,clearTimeout,Intl,Date,URLSearchParams,console,location:{reload(){}}});
vm.runInContext(fs.readFileSync("web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),context);
const ev=s=>vm.runInContext(s,context);const js=v=>JSON.parse(JSON.stringify(v));
const scope={actor:"owner",appearance:"scope",id:"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",role:"owner"},id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const schema={name:"Наименование",source_uuid:"Уникальный идентификатор номенклатуры",article:"Артикул",unit:"Единица измерения"};
const columns={name:"0",source_uuid:"1",article:"2",unit:"3"};
const opt={kind:"catalog_1c_pending",format:"csv",mapping:{name:0,source_uuid:1,article:2,unit:3},header:1,sheet:0,encoding:"utf-8-sig",separator:";",source_key:"1c-desktop-main",ambiguous_policy:"skip"};
const createReview=(rev=2,extra={})=>({...{organization:scope.id,organization_name:"Synthetic A",kind:"catalog_1c_pending",source_key:opt.source_key,ambiguous_policy:opt.ambiguous_policy,header:schema,revision:rev,rows:[{row:2,status:"ready_pending",key:["source_uuid",id],data:{name:"Synthetic",source_uuid:id,article:"",unit:"шт"}}],counts:{ready_pending:1},new_count:1,skip_review_count:0,preview_token:"synthetic:token"},...extra});
const cfg=()=>{context.scope=scope;ev("user={actor:scope.actor,appearance_scope:scope.appearance};org={id:scope.id,role:'owner',revision:2};snapshot={revision:2};tab='home';settingsMode='child';pending=null;busy=false;foregroundCheck=false;foregroundGate=null;app.hidden=false;document.hidden=false;var chooseCount=0;chooseOrg=()=>{chooseCount++;app.replaceChildren(new Node())};session=async()=>true;open=(label,node)=>{app.replaceChildren(node)};load=async()=>{snapshot={revision:org.revision};app.replaceChildren(new Node())}")}
const descendants=(node)=>[node,...node.children.filter(x=>x instanceof FakeNode).flatMap(descendants)];
const find=(fn)=>descendants(nodes["#app"]).find(fn);
const button=(s)=>find(n=>n.tagName==="BUTTON"&&n.textContent===s);
const field=(s)=>find(n=>n.name===s);
const settle=async()=>{for(let i=0;i<100&&ev("busy");i++)await new Promise(r=>setImmediate(r));assert.equal(ev("busy"),false)};
function makeFile(name,data="Synthetic"){const b=new Blob([data]);Object.defineProperty(b,"name",{value:name});return b}
(async()=>{
 context.columns=columns;context.options=opt;context.schema=schema;context.review=createReview();context.scope=scope;
 assert.deepEqual(js(ev("directoryOptions({name:'a.CSV',size:1},'1c-desktop-main','skip','utf-8-sig',';',columns)")),opt);
 assert.equal(ev("directoryOptions({name:'a.xlsx',size:1},'1c-desktop-main','create','utf-8-sig',';',columns).encoding"),"");
 for(const body of ["{name:'a.txt',size:1}","{name:'a.csv',size:0}","{name:'a.csv',size:2097153}"])assert.throws(()=>ev(`directoryOptions(${body},'1c-desktop-main','skip','utf-8-sig',';',columns)`));
 assert.deepEqual(js(ev("directoryOptions({name:'a.XLS',size:1},'1c-desktop-main','skip','utf-8-sig',';',columns)")),{...opt,format:"xls",encoding:"",separator:""});
 assert.throws(()=>ev("directoryOptions({name:'a.xls',size:1},'1c-desktop-main','skip','utf-8-sig',';', {...columns,unit:'0',name:'3'})"));
 assert.throws(()=>ev("directoryOptions({name:'a.csv',size:1},'','skip','utf-8-sig',';',columns)"));assert.throws(()=>ev("directoryOptions({name:'a.csv',size:1},'1c-desktop-main','skip','utf-8-sig',';', {...columns,unit:'0'})"));
 context.quotedHeader='\uFEFF"Единица измерения";Артикул;Наименование;Уникальный идентификатор номенклатуры\nшт';
 assert.deepEqual(js(ev("directoryCsvMap(quotedHeader,';')")),{name:2,source_uuid:3,article:1,unit:0});
 assert.equal(ev("directoryReviewValid(review,scope,options,2)"),true);assert.equal(ev("directoryReviewValid({...review,new_count:2},scope,options,2)"),false);assert.equal(ev("directoryReviewValid(review,scope,options,3)"),false);assert.equal(ev("directoryReviewValid({...review,source_key:'other'},scope,options,2)"),false);
 assert.deepEqual(js(ev("pendingCatalogDetails({name:' N ',unit:'шт',code:'',price:'',kind:''})")),{name:"N",unit:"шт",code:"",price:null,kind:null});
 assert.equal(ev("pendingCatalogDetails({name:'N',unit:'шт',code:'',price:'0',kind:'goods'}).price"),0);
 assert.equal(ev("pendingCatalogDetails({name:'N',unit:'шт',code:'',price:'0,23',kind:'service'}).price"),23);
 assert.throws(()=>ev("pendingCatalogDetails({price:'1.234',kind:'service'})"));
 cfg();assert.equal(ev("directoryImportAllowed()"),true);ev("org.role='editor'");assert.equal(ev("directoryImportAllowed()"),false);ev("org.role='owner';user.workspaces_enabled=true;org.workspace_id='cccccccc-cccc-4ccc-8ccc-cccccccccccc';user.workspaces=[]");assert.equal(ev("directoryImportAllowed()"),false);ev("user.workspaces=[{id:org.workspace_id,role:'owner',active:true,can_manage:true}]");assert.equal(ev("directoryImportAllowed()"),true);
 cfg();ev("directoryImportScreen()");const policy=field("ambiguous_policy");assert.ok(policy);assert.deepEqual(policy.children.map(n=>[n.value,n.textContent]),[["skip","Пропустить строку"],["create","Создать отдельно"]],"native policy options must stay concise and keep both exact API values");assert.equal(policy.value,"skip");console.log("DIRECTORY_IMPORT_POLICY_LABELS_OK");const f=find(n=>n.type==="file");assert.ok(f);f.files=[makeFile("source.csv",Object.values(schema).join(";")+"\nSynthetic;"+id+";;шт\n")];f.dispatch("change");await new Promise(r=>setImmediate(r));field("source_key").value="1c-desktop-main";field("source_key").dispatch("change");assert.equal(calls.length,0,"selection must not upload");
 responses.push(response(200,createReview()));button("Предпросмотр").dispatch("click");await settle();assert.equal(calls.length,1);assert.ok(button("Импортировать 1 позиций"));assert.ok(calls[0].opt.body instanceof Blob);const originalPreviewBody=calls[0].opt.body;assert.equal(await originalPreviewBody.text(),await f.files[0].text());
 const stale=button("Импортировать 1 позиций");f.files=[makeFile("next.csv",Object.values(schema).join(";")+"\nOther;"+id+";;шт\n")];f.dispatch("change");await new Promise(r=>setImmediate(r));assert.equal(button("Импортировать 1 позиций"),undefined);stale.dispatch("click");await settle();assert.equal(calls.length,1,"invalidated preview cannot send");
 // A partly rejected preview is not commit-ready until explicit skip confirmation.
 const rejected=createReview(2,{rows:[...createReview().rows,{row:3,status:"error",error:"invalid_source_uuid"}],counts:{ready_pending:1,error:1},skip_review_count:1});
 responses.push(response(200,rejected));button("Предпросмотр").dispatch("click");await settle();const commit=button("Импортировать 1 позиций");assert.equal(commit.disabled,true);commit.dispatch("click");await settle();assert.equal(calls.length,2);
 const confirm=find(n=>n.type==="checkbox");confirm.checked=true;confirm.dispatch("change");assert.equal(commit.disabled,false);
 // Lost reply retains the same immutable Blob, exact options/token/key; retry
 // after revision advanced is allowed because server verifies replay receipt.
 const snapshotBytes=calls[1].opt.body;responses.push(Error("lost reply"));commit.dispatch("click");await settle();assert.equal(calls.length,3);assert.equal(ev("pending.uncertain"),true);assert.equal(calls[2].opt.body,snapshotBytes);assert.equal(calls[2].opt.headers["X-Mini-Import-Skip-Confirmed"],"yes");
 ev("org.revision=3");responses.push(response(200,{kind:"catalog_1c_pending",created:1,source_key:opt.source_key,revision:3}));await ev("sendPending()");assert.equal(calls.length,4);assert.equal(calls[3].opt.body,calls[2].opt.body);assert.deepEqual(calls[3].opt.headers,calls[2].opt.headers);assert.equal(ev("pending"),null);assert.equal(ev("tab"),"catalog");assert.equal(ev("statusFilter"),"pending");
 // Changed revision/role/account must stop raw upload and stale preview rendering.
 cfg();ev("directoryImportScreen()");const f2=find(n=>n.type==="file");f2.files=[makeFile("source.csv",Object.values(schema).join(";")+"\nSynthetic;"+id+";;шт\n")];f2.dispatch("change");await new Promise(r=>setImmediate(r));field("source_key").value="1c-desktop-main";field("source_key").dispatch("change");responses.push(response(200,createReview()));button("Предпросмотр").dispatch("click");await settle();const staleRevision=button("Импортировать 1 позиций");ev("org.revision=4");staleRevision.dispatch("click");await settle();assert.equal(calls.length,5);assert.equal(button("Импортировать 1 позиций"),undefined);
 cfg();context.packet={scope,bytes:new Blob(["file"]),optionsText:JSON.stringify(opt),token:"synthetic:token",sourceKey:opt.source_key,skip:"no",revision:2,count:1};
 ev("pending={path:'orgs/'+scope.id+'/directory-import/commit',key:'key',actor:scope.actor,orgId:scope.id,importUpload:packet};session=async()=>{org.role='viewer';return true}");await assert.rejects(ev("sendImportRawPending(pending)"),e=>e.status===403);assert.equal(calls.length,5);assert.equal(ev("chooseCount"),1);
 cfg();ev("directoryImportScreen()");const f3=find(n=>n.type==="file");f3.files=[makeFile("source.csv",Object.values(schema).join(";")+"\nSynthetic;"+id+";;шт\n")];f3.dispatch("change");await new Promise(r=>setImmediate(r));field("source_key").value="1c-desktop-main";field("source_key").dispatch("change");
 responses.push(()=>{ev("session=async()=>{org.role='viewer';return true}");return response(200,createReview())});button("Предпросмотр").dispatch("click");await settle();assert.equal(calls.length,6);assert.equal(button("Импортировать 1 позиций"),undefined);assert.equal(ev("chooseCount"),1);
 // Pending JSON edit/archive retries must verify freshly current identity/role
 // before sending the retained private form and validate affirmative receipt.
 const details={name:"Synthetic",unit:"шт",code:"",price:0,kind:"goods"};context.editDetails=details;context.id=id;
 const setupEdit=()=>{cfg();ev("pending={path:'orgs/'+scope.id+'/catalog-import-pending',key:'pending-key',actor:scope.actor,orgId:scope.id,catalogSource:scope,uncertain:true,body:{entry:id,details:editDetails,complete:false,expected_revision:2}}")};
 setupEdit();const countBefore=calls.length;ev("session=async()=>{org.role='viewer';return true}");responses.push(response(403,{error:'forbidden'}));await ev("sendPending()");assert.equal(calls.length,countBefore,"known revoked role must not send retained private payload");responses.length=0;
 setupEdit();ev("org.revision=3");responses.push(response(200,{}));await ev("sendPending()");assert.equal(ev("pending?.uncertain"),true,"malformed success must retain exact request");
 const priorEdit=calls.at(-1);responses.push(response(200,{id,revision:3,archived:false,catalog_item:null,details}));await ev("sendPending()");assert.equal(ev("pending"),null);assert.equal(calls.at(-1).opt.body,priorEdit.opt.body);assert.deepEqual(calls.at(-1).opt.headers,priorEdit.opt.headers);
 setupEdit();ev("pending.uncertain=false;org.revision=4");const beforeStale=calls.length;responses.push(response(409,{error:'revision_conflict'}));await assert.rejects(ev("sendPending()"));assert.equal(calls.length,beforeStale,"first dispatch must not send stale revision");responses.length=0;
 cfg();ev("pending={path:'orgs/'+scope.id+'/catalog-import-pending/archive',key:'archive-key',actor:scope.actor,orgId:scope.id,catalogSource:scope,uncertain:true,body:{entry:id,archived:true,expected_revision:2}};org.revision=3");responses.push(response(200,{id,revision:3,archived:false,catalog_item:null,details}));await ev("sendPending()");assert.equal(ev("pending?.uncertain"),true);responses.push(response(200,{id,revision:3,archived:true,catalog_item:null,details}));await ev("sendPending()");assert.equal(ev("pending"),null);
 // Real DOM append(null) produces literal text "null". The FakeNode models
 // that conversion; check a populated list and its real empty state.
 cfg();context.pendingList={revision:2,count:1,rows:[{id,details:{name:"Synthetic",unit:"шт",code:"",price:null,kind:null},missing:["kind","price"]}]};
 ev("tab='catalog';statusFilter='pending'");const list=ev("renderCatalogPending(pendingList)");assert.equal(list.children.includes(null),false,"populated list must not append null text");assert.equal(list.textContent.includes("null"),false);
 context.pendingList={revision:2,count:0,rows:[]};const empty=ev("renderCatalogPending(pendingList)");assert.ok(empty.textContent.includes("Нет незаполненных позиций"));assert.equal(empty.children.includes(null),false);
 console.log("DIRECTORY_IMPORT_PENDING_DOM_OK");
 console.log("DIRECTORY_IMPORT_CLIENT_OK helpers, exact bytes/replay, explicit skip, stale revision/role and no upload on selection")
})().catch(e=>{console.error(e);process.exitCode=1});
