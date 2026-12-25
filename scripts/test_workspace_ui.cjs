// State + DOM-shape regression for production workspace UI against synthetic HTTP responses.
// No real credential, invitation, financial record, or external provider.
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class Node{
 constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.attrs={};this.events={};this.checked=false;this.disabled=false;this.hidden=false;this.isConnected=true;}
 append(...nodes){this.children.push(...nodes.flat(Infinity))}
 prepend(...nodes){this.children.unshift(...nodes.flat(Infinity))}
 replaceChildren(...nodes){this.children=nodes.flat(Infinity)}
 setAttribute(k,v){this.attrs[k]=String(v);if(k==="checked")this.checked=true;if(k==="disabled")this.disabled=true;if(k==="hidden")this.hidden=true;this[k]=k==="checked"||k==="disabled"||k==="hidden"?true:String(v)}
 removeAttribute(k){delete this.attrs[k]}
 addEventListener(k,v){this.events[k]??=[];this.events[k].push(v)}
 querySelectorAll(selector){let out=[];walk(this,n=>{if(n===this)return;if(selector==="form"&&n.tagName==="form"||selector==="button,input,select,textarea"&&["button","input","select","textarea"].includes(n.tagName)||selector==='input[type="password"]'&&n.tagName==="input"&&n.type==="password")out.push(n)});return out}
 querySelector(selector){return this.querySelectorAll(selector)[0]||null}
 focus(){} select(){} remove(){this.isConnected=false}
}
function walk(n,fn){if(n instanceof Node){fn(n);n.children.forEach(c=>walk(c,fn))}else if(Array.isArray(n))n.forEach(c=>walk(c,fn))}
function rendered(n){if(n instanceof Node)return n.children.map(rendered).join(" ");if(Array.isArray(n))return n.map(rendered).join(" ");return typeof n==="string"?n:""}
const app=new Node("app"),notice=new Node("notice"),root=new Node("html"),calls=[],responses=[];
const response=(status,data)=>({status,ok:status<300,json:async()=>data});
const location={origin:"https://mini.example",pathname:"/",search:"",hash:"",reload(){}},history={replaceState(_,__,url){location.hash="";location.pathname=url}};
const context=vm.createContext({
 document:{hidden:false,documentElement:root,addEventListener(){},querySelector:s=>({"#app":app,"#notice":notice})[s],createElement:t=>new Node(t),createTextNode:s=>s,body:new Node("body"),cookie:"csrftoken=test"},
 Node,window:{addEventListener(){},confirm(){return true},scrollTo(){}},navigator:{},isSecureContext:true,crypto:{randomUUID:()=>"11111111-1111-4111-8111-111111111111"},
 fetch:async(url,opt)=>{calls.push({url,opt});let r=responses.shift();if(typeof r==="function")r=await r();if(r instanceof Error)throw r;if(!r)throw Error("unexpected fetch "+url);return r},
 FormData:class{constructor(f){this.data={};walk(f,n=>{if(n.name&&!n.disabled)this.data[n.name]=n.value})}get(k){return this.data[k]??null}},
 AbortController,setTimeout,clearTimeout,Intl,Date,URL,URLSearchParams,console,location,history
});
vm.runInContext(fs.readFileSync(process.argv[2]||"web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),context);
const ev=s=>vm.runInContext(s,context);
const A="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",B="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",O1="10101010-1010-4010-8010-101010101010",O2="20202020-2020-4020-8020-202020202020",O3="30303030-3030-4030-8030-303030303030";
const wa={id:A,name:"Мой аккаунт",role:"owner",can_manage:true,active:true},wb={id:B,name:"Аккаунт работодателя",role:"member",can_manage:false,active:true};
const oa={id:O1,name:"А-компания",workspace_id:A,role:"owner",revision:0},ob={id:O2,name:"Б-компания",workspace_id:B,role:"viewer",revision:1},oc={id:O3,name:"Новая компания",workspace_id:A,role:"owner",revision:0};
const owner={authenticated:true,actor:"7",appearance_scope:"a".repeat(64),workspaces_enabled:true,platform_admin:false,workspaces:[wa,wb],organizations:[oa,ob]};
const token="abcdefghijklmnop1234567890_test_nonce";
Object.assign(context,{A,B,O1,O2,O3,owner,oa,ob,oc,token});
function find(fn){let out;walk(app,n=>{if(fn(n))out=n});return out}
const button=label=>find(n=>n.tagName==="button"&&rendered(n)===label);
function control(name){return find(n=>n.name===name)}
function fire(n,event){assert.ok(n,"missing control");n.events[event]?.forEach(f=>f({preventDefault(){},currentTarget:n,target:n}))}
async function settle(){for(let i=0;i<100&&ev("busy");i++)await new Promise(r=>setTimeout(r,5));assert.equal(ev("busy"),false)}
async function submit(values={}){
 await settle();const f=find(n=>n.tagName==="form");assert.ok(f,"missing form");for(const [k,v] of Object.entries(values)){const n=control(k);assert.ok(n,k);n.value=v}
 fire(f,"submit");for(let i=0;i<100&&ev("busy");i++)await new Promise(r=>setTimeout(r,5));
 assert.equal(ev("busy"),false,"UI still busy");
}
function setup(u=owner){context.u=u;ev("user=u;org=null;workspaceId=null;workspaceView=false;busy=false;pending=null;foregroundCheck=false;foregroundGate=null;document.hidden=false;chooseOrg()")}
(async()=>{
 setup({authenticated:true,actor:"7",organizations:[{id:"legacy",name:"Старая организация",role:"owner"}]});
 assert.match(rendered(app),/Старая организация/);assert.equal(button("Создать организацию"),undefined);
 setup();
 assert.equal(control("organization"),undefined);control("workspace").value=A;fire(control("workspace"),"change");
 assert.match(rendered(app),/А-компания/);assert.doesNotMatch(rendered(control("organization")),/Б-компания/);
 assert.ok(button("Создать организацию"));assert.ok(button("Сотрудники и приглашения"));
 assert.throws(()=>ev("workspaceAdminGuard(B)"),/нет права/);
 control("workspace").value=B;fire(control("workspace"),"change");
 assert.match(rendered(control("organization")),/Б-компания/);assert.doesNotMatch(rendered(control("organization")),/А-компания/);assert.equal(button("Создать организацию"),undefined);
 control("workspace").value=A;fire(control("workspace"),"change");
 // Creation from selection screen: server determines owner membership, then profile opens.
 ev("load=async()=>{app.replaceChildren(text('PROFILE:'+tab+':'+org.id))};");
 fire(button("Создать организацию"),"click");
 responses.push(response(201,{id:O3,name:oc.name}),response(200,{...owner,organizations:[oa,ob,oc]}));
 await submit({name:oc.name});assert.equal(calls.at(-2).url,"/api/v1/workspaces/"+A+"/organizations");assert.deepEqual(JSON.parse(calls.at(-2).opt.body),{name:oc.name});assert.equal(calls.at(-2).opt.headers["X-Mini-Actor"],"7");assert.equal(calls.at(-2).opt.headers["X-CSRFToken"],"test");assert.equal(ev("tab"),"profile");assert.equal(ev("org.id"),O3);
 setup();ev("workspaceId=A;chooseOrg()");
 responses.push(response(200,{organizations:[{id:O1,name:oa.name}],members:[{user_id:7,username:"Owner",role:"owner",active:true,revision:0,grants:[]},{user_id:8,username:"Staff",role:"member",active:true,revision:4,grants:[{org_id:O1,role:"viewer"}]}]}),response(200,owner));
 await ev("run(()=>workspaceMembers(A))");assert.match(rendered(app),/Staff/);assert.equal(button("Изменить доступ")!==undefined,true);
 // Stale permission form never overwrites a later revocation. A 409 reloads data without a second mutation.
 fire(button("Изменить доступ"),"click");await settle();
 const mutationCount=calls.filter(c=>c.opt.method==="POST").length;
 responses.push(response(409,{error:"revision_conflict"}),response(200,{organizations:[{id:O1,name:oa.name}],members:[{user_id:8,username:"Staff",role:"member",active:false,revision:5,grants:[]}]}),response(200,owner));
 await submit({active:"true"});
 const editCall=calls.find(c=>c.url==="/api/v1/workspaces/"+A+"/members/8");
 assert.equal(editCall.opt.method,"POST");assert.equal(JSON.parse(editCall.opt.body).expected_revision,4);
 assert.equal(calls.filter(c=>c.opt.method==="POST").length,mutationCount+1);assert.match(rendered(app),/Доступ отключён/);assert.match(notice.textContent,/Права уже изменились/);
 fire(button("Пригласить сотрудника"),"click");assert.equal(control("grant-"+O2),undefined);assert.ok(control("grant-"+O1));
 const before=calls.length;await submit();assert.equal(calls.length,before);assert.match(notice.textContent,/Выберите/);
 fire(button("Все текущие организации"),"click");assert.equal(control("grant-"+O1).checked,true);control("role-"+O1).value="viewer";
 responses.push(response(201,{id:O3,token,link:"/#invite="+token,expires_at:"2026-12-24T11:00:00Z"}),response(200,owner));
 await submit();const invite=calls.at(-2);assert.equal(invite.url,"/api/v1/workspaces/"+A+"/invites");assert.deepEqual(JSON.parse(invite.opt.body),{grants:[{org_id:O1,role:"viewer"}]});assert.equal(find(n=>n.attrs["aria-label"]==="Ссылка приглашения").value,location.origin+"/#invite="+token);
 // Only a token-holder link is sent in POST; fragment never remains in the URL or local storage.
 ev("clear();");location.hash="#invite="+token;ev("readInvitation()");assert.equal(location.hash,"");assert.equal(ev("invitationToken"),token);
 responses.push(response(200,{kind:"owner",expires_at:"2026-12-24T11:00:00Z"}));
 await ev("run(invitationScreen)");assert.match(rendered(app),/Приглашение владельца/);assert.equal(calls.at(-1).url,"/api/v1/invitations/preview");assert.equal(calls.at(-1).opt.method,"POST");assert.deepEqual(JSON.parse(calls.at(-1).opt.body),{token});assert.equal(calls.at(-1).opt.headers["X-Mini-Actor"],undefined);
 const newUser={...owner,actor:"9",workspaces:[wa],organizations:[]};
 responses.push(response(201,{authenticated:true,workspace_id:A}),response(200,newUser));
 await submit({username:"new-owner",password:"synthetic-passphrase",workspace_name:"Новый аккаунт"});
 const accept=calls.at(-2);assert.equal(accept.url,"/api/v1/invitations/accept");assert.deepEqual(JSON.parse(accept.opt.body),{token,username:"new-owner",password:"synthetic-passphrase",workspace_name:"Новый аккаунт"});
 assert.equal(ev("invitationToken"),null);assert.equal(ev("user.actor"),"9");assert.match(rendered(app),/Приглашение принято/);assert.ok(button("Создать организацию"));
 // Existing personal login: join without account creation credentials.
 setup();location.hash="#invite="+token;ev("readInvitation()");
 responses.push(response(200,{kind:"workspace",workspace_name:wb.name}));
 await ev("run(invitationScreen)");assert.equal(control("username"),undefined);assert.equal(control("password"),undefined);
 responses.push(response(200,{authenticated:true,workspace_id:B}),response(200,owner));
 await submit();assert.deepEqual(JSON.parse(calls.at(-2).opt.body),{token});assert.equal(calls.at(-2).opt.headers["X-Mini-Actor"],"7");assert.equal(ev("workspaceId"),B);
 // Platform administration never reads financial orgs or grants.
 setup({...owner,platform_admin:true,workspaces:[],organizations:[]});
 assert.ok(button("Управление платформой"));assert.equal(button("Создать организацию"),undefined);
 responses.push(response(200,{workspaces:[{id:A,name:wa.name,active:true,revision:2,users:2,organizations:1,financial_total:"should not render"}]}),response(200,{...owner,platform_admin:true,workspaces:[],organizations:[]}));
 await ev("run(platformScreen)");assert.match(rendered(app),/Пользователи: 2/);assert.doesNotMatch(rendered(app),/should not render|А-компания/);
 const platformMutations=calls.filter(c=>c.opt.method==="POST").length;
 responses.push(response(409,{error:"revision_conflict"}),response(200,{workspaces:[{id:A,name:wa.name,active:false,revision:3,users:2,organizations:1}]}),response(200,{...owner,platform_admin:true,workspaces:[],organizations:[]}));
 fire(button("Отключить"),"click");await settle();
 const statusCall=calls.find(c=>c.url==="/api/v1/platform/workspaces/"+A&&c.opt.method==="POST");
 assert.deepEqual(JSON.parse(statusCall.opt.body),{active:false,expected_revision:2});assert.equal(calls.filter(c=>c.opt.method==="POST").length,platformMutations+1);
 assert.ok(button("Включить"));assert.match(notice.textContent,/Состояние аккаунта уже изменилось/);
 responses.push(response(200,{...owner,platform_admin:false,workspaces:[],organizations:[]}));
 await ev("beginForegroundCheck()");assert.doesNotMatch(rendered(app),/Пользователи: 2/);assert.equal(button("Управление платформой"),undefined);
 assert.ok(calls.every(c=>!c.url.includes(token)));
 console.log("WORKSPACE_UI_OK chooser isolation, owner creation, permission controls, grants, invite accepts, platform metadata, stale revision rejection and foreground revocation");
})().catch(e=>{console.error(e);process.exit(1)});
