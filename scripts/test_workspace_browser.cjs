// Real browser layout/interaction acceptance of workspace UI on isolated HTTPS.
// Workspace API responses are synthetic; server API/migration tests use separate real DB.
const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,options={headless:true};
if(engine===chromium)options.args=["--no-sandbox"];
if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
const A="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",B="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",O1="10101010-1010-4010-8010-101010101010",O2="20202020-2020-4020-8020-202020202020",O3="30303030-3030-4030-8030-303030303030",inv="40404040-4040-4040-8040-404040404040";
const wa={id:A,name:"Мой рабочий аккаунт с очень длинным тестовым названием",role:"owner",can_manage:true,active:true},wb={id:B,name:"Аккаунт работодателя",role:"member",can_manage:false,active:true};
const oa={id:O1,name:"А-компания",workspace_id:A,role:"owner",revision:0},ob={id:O2,name:"Б-компания",workspace_id:B,role:"viewer",revision:0},oc={id:O3,name:"Новая компания",workspace_id:A,role:"owner",revision:0};
const owner={authenticated:true,actor:"7",appearance_scope:"a".repeat(64),workspaces_enabled:true,platform_admin:false,workspaces:[wa,wb],organizations:[oa,ob]};
const token="abcdefghijklmnop1234567890_test_nonce";
(async()=>{
 const browser=await engine.launch(options);
 try{
 // Synthetic API routing must not run under a service worker; real workspace acceptance below uses an unmodified browser.
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,serviceWorkers:"block",viewport:{width:320,height:780}}),p=await ctx.newPage(),errors=[],calls=[];
 p.on("pageerror",e=>errors.push(e.message));
 let session={...owner,organizations:[...owner.organizations]},invited=false,revoked=false;
 await p.route("**/api/v1/**",async route=>{
  const req=route.request(),path=new URL(req.url()).pathname.replace("/api/v1/",""),method=req.method();
  const data=method==="POST"?req.postDataJSON():null;calls.push({path,method,data,actor:req.headers()["x-mini-actor"]});
  let result,status=200;
  if(path==="session")result=session;
  else if(path==="workspaces/"+A+"/organizations"&&method==="POST"){assert.equal(data.name,oc.name);session={...session,organizations:[oa,ob,oc]};result={id:O3,name:oc.name};status=201}
  else if(path==="orgs/"+O3+"/profile"){result={revision:0,profile:null,demo:null}}
  else if(path==="workspaces/"+A+"/members"){result={organizations:[{id:O1,name:oa.name},{id:O3,name:oc.name}],members:[{user_id:7,username:"Owner",role:"owner",active:true,revision:0,grants:[]},{user_id:8,username:"Бухгалтер",role:"member",active:true,revision:4,grants:[{org_id:O1,role:"viewer"}]}]}}
  else if(path==="workspaces/"+A+"/invites"&&method==="POST"){invited=true;assert.deepEqual(data,{grants:[{org_id:O1,role:"viewer"},{org_id:O3,role:"editor"}]});result={id:inv,token,link:"/#invite="+token,expires_at:"2026-12-24T11:00:00Z"};status=201}
  else if(path==="workspaces/"+A+"/invites"&&method==="GET"){result={invitations:invited?[{id:inv,created_at:"2026-12-23T11:00:00Z",expires_at:"2026-12-24T11:00:00Z",status:revoked?"revoked":"active"}]:[]}}
  else if(path==="workspaces/"+A+"/invites/"+inv+"/revoke"){revoked=true;result={id:inv}}
  else if(path==="platform/workspaces"){result={workspaces:[{id:A,name:wa.name,active:true,revision:2,users:2,organizations:2,financial_total:"MUST_NOT_DISPLAY"}]}}
  else if(path==="platform/workspaces/"+A+"/members"){result={members:[{user_id:8,username:"Бухгалтер",role:"member",active:true,revision:4,grants:[{org_id:O1}],financial_total:"MUST_NOT_DISPLAY"}]}}
  else if(path==="invitations/preview"){assert.deepEqual(data,{token});result={kind:"workspace",workspace_name:wa.name,expires_at:"2026-12-24T11:00:00Z"}}
  else if(path==="invitations/accept"){
   assert.equal(data.token,token);assert.equal(data.username,"test-new-member");assert.equal(data.password,"synthetic-test-password-2026");
   session={authenticated:true,actor:"9",appearance_scope:"b".repeat(64),workspaces_enabled:true,platform_admin:false,workspaces:[{...wa,role:"member",can_manage:false}],organizations:[{...oa,role:"viewer"}]};
   result={workspace_id:A,authenticated:true};status=201
  }
  else{result={error:"fixture_unexpected_path"};status=500}
  await route.fulfill({status,json:result,headers:{"cache-control":"no-store"}})
 });
 const b=name=>p.getByRole("button",{name,exact:true});
 const sel=name=>p.locator("select[name='"+name+"']");
 const heading=name=>p.getByRole("heading",{name,exact:true});
 const stable=async()=>{await p.waitForFunction(()=>!document.querySelector(".skeleton")&&!Array.from(document.querySelectorAll("button")).some(x=>x.dataset.busy==="1"))};
 const layout=async()=>{await stable();const v=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,buttons:[...document.querySelectorAll("button")].filter(x=>x.offsetWidth&&x.offsetHeight).filter(x=>{const r=x.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1}).map(x=>x.textContent.trim())}));assert.ok(v.scroll<=v.w+1,JSON.stringify(v));assert.deepEqual(v.buttons,[],JSON.stringify(v))};
 await p.goto("https://localhost:18443/");await sel("workspace").waitFor();
 assert.equal(await sel("organization").count(),0);
 await sel("workspace").selectOption(B);await sel("organization").waitFor();assert.deepEqual(await sel("organization").locator("option").evaluateAll(xs=>xs.map(x=>x.value)),["",O2]);assert.equal(await b("Создать организацию").count(),0);
 await sel("workspace").selectOption(A);await b("Создать организацию").waitFor();
 for(const width of [320,390,1440]){await p.setViewportSize({width,height:844});await layout()}
 await p.setViewportSize({width:320,height:780});await b("Создать организацию").click();await heading("Новая организация").waitFor();await p.getByLabel("Название организации",{exact:true}).fill(oc.name);await b("Создать организацию").click();
 await heading("Реквизиты").waitFor();await stable();assert.equal(await p.getByLabel("Наименование",{exact:true}).inputValue(),oc.name);assert.equal(await sel("demo").inputValue(),"false");
 await p.locator(".mini-mobilebar").getByRole("button",{name:"Назад",exact:true}).click();await heading("Настройки").waitFor();await p.locator(".settings-row").filter({has:p.getByText("Сотрудники и доступ",{exact:true})}).click();await heading("Сотрудники").waitFor();await b("Пригласить сотрудника").waitFor();await stable();await b("Пригласить сотрудника").click();await heading("Приглашение сотрудника").waitFor();await b("Все текущие организации").click();assert.equal(await p.locator("input[name='grant-"+O2+"']").count(),0);await sel("role-"+O1).selectOption("viewer");await layout();await b("Создать приглашение").click();await heading("Приглашение создано").waitFor();assert.equal(await p.getByLabel("Ссылка приглашения").inputValue(),"https://localhost:18443/#invite="+token);
 await b("Готово").click();await heading("Приглашения сотрудников").waitFor();await b("Отозвать приглашение").waitFor();p.once("dialog",d=>d.accept());await b("Отозвать приглашение").click();await p.getByText("Отозвано",{exact:true}).waitFor();assert.ok(revoked);await layout();
 // Platform-only administrator sees metadata, not finance or organization selector.
 session={...owner,platform_admin:true,workspaces:[],organizations:[]};await p.reload();try{await b("Управление платформой").waitFor()}catch(e){console.error("WORKSPACE_MOCK_PLATFORM_DIAGNOSTIC",JSON.stringify({body:(await p.locator("body").innerText()).slice(0,1000),paths:calls.slice(-10).map(x=>[x.path,x.method]),errors}));throw e};assert.equal(await sel("organization").count(),0);await b("Управление платформой").click();await heading("Управление платформой").waitFor();await b("Пользователи").waitFor();assert.equal(await p.getByText("MUST_NOT_DISPLAY").count(),0);await b("Пользователи").click();await heading("Пользователи аккаунта").waitFor();await p.getByText("Бухгалтер",{exact:true}).waitFor();assert.equal(await p.getByText("MUST_NOT_DISPLAY").count(),0);await layout();
 // New user accepts one-time invite; fragment stripped, POST only, no cross-scope controls.
 session={authenticated:false};await p.goto("https://localhost:18443/#invite="+token);await heading("Приглашение сотрудника").waitFor();assert.equal(await p.evaluate(()=>location.hash),"");await p.getByLabel("Логин",{exact:true}).fill("test-new-member");await p.getByLabel("Пароль",{exact:true}).fill("synthetic-test-password-2026");await b("Создать аккаунт").click();await sel("organization").waitFor();assert.equal(await b("Создать организацию").count(),0);assert.equal(await b("Управление платформой").count(),0);assert.deepEqual(await sel("organization").locator("option").evaluateAll(xs=>xs.map(x=>x.value)),["",O1]);await layout();
 assert.deepEqual(errors,[]);assert.ok(calls.every(c=>!c.path.includes(token)));
 assert.ok(calls.filter(c=>c.method==="POST"&&!c.path.startsWith("invitations/")).every(c=>c.actor==="7"));
 console.log("WORKSPACE_BROWSER_OK: separate accounts, create & profile, invites/grants/revoke, platform metadata, new member, 320/390/1440");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
