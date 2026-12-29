// Real UI + server workspace flow in isolated HTTPS WSGI fixture. No mocked routes.
const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,options={headless:true};
if(engine===chromium)options.args=["--no-sandbox"];
if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
const base="https://localhost:18443/",A="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",C="cccccccc-cccc-4ccc-8ccc-cccccccccccc";
const OA="10101010-1010-4010-8010-101010101010",OC="30303030-3030-4030-8030-303030303030";
(async()=>{
 const browser=await engine.launch(options);
 const newPage=async()=>{const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:320,height:780}});return ctx.newPage()};
 const errors=[];
 function monitor(p){p.on("pageerror",e=>errors.push(e.message))}
 const b=(p,name)=>p.getByRole("button",{name,exact:true});
 const sel=(p,name)=>p.locator("select[name='"+name+"']");
 const h=(p,name)=>p.getByRole("heading",{name,exact:true});
 async function stable(p){await p.waitForFunction(()=>!document.querySelector(".skeleton")&&!Array.from(document.querySelectorAll("button")).some(x=>x.dataset.busy==="1"))}
 async function layout(p){await stable(p);const v=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,buttons:[...document.querySelectorAll("button")].filter(x=>x.offsetWidth&&x.offsetHeight).filter(x=>{const r=x.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1}).map(x=>x.textContent.trim())}));assert.ok(v.scroll<=v.w+1,JSON.stringify(v));assert.deepEqual(v.buttons,[],JSON.stringify(v))}
 async function login(p,username,password){await p.goto(base);await p.getByLabel("Логин",{exact:true}).fill(username);await p.getByLabel("Пароль",{exact:true}).fill(password);await b(p,"Войти").click();await p.waitForURL(base);await p.waitForFunction(()=>!!document.querySelector(".ws-chooser"));await stable(p)}
 async function session(p){return p.evaluate(async()=>await(await fetch("/api/v1/session",{cache:"no-store",credentials:"same-origin"})).json())}
 async function denied(p,org){const status=await p.evaluate(async id=>{const s=await(await fetch("/api/v1/session",{cache:"no-store"})).json();return (await fetch("/api/v1/orgs/"+id+"/profile",{headers:{"X-Mini-Actor":s.actor},cache:"no-store"})).status},org);assert.equal(status,404)}
 async function menu(p,label){
 if(await b(p,"К настройкам").isVisible())await b(p,"К настройкам").click();
 else if(await h(p,"Реквизиты").isVisible())await p.locator(".mini-mobilebar").getByRole("button",{name:"Назад",exact:true}).click();
 else{await b(p,"Открыть меню").click();const drawer=p.getByRole("dialog",{name:"Меню"});await drawer.getByRole("button",{name:"Настройки",exact:true}).click()}
 await h(p,"Настройки").waitFor();
 if(["Сменить рабочий аккаунт","Создать организацию"].includes(label)){await p.locator(".settings-row").filter({has:p.getByText("Организации и аккаунт",{exact:true})}).click();await h(p,"Организации и аккаунт").waitFor();await p.locator(".settings-row").filter({has:p.getByText(label,{exact:true})}).click()}
 else await p.locator(".settings-row").filter({has:p.getByText("Сотрудники и доступ",{exact:true})}).click()
}
 async function link(p){await h(p,"Приглашение создано").waitFor();return p.getByLabel("Ссылка приглашения").inputValue()}
 try{
  // Existing shared accountant: two independent workspaces, effective grants only.
  const accountant=await newPage();monitor(accountant);await login(accountant,"accountant","synthetic-B1-strong");
  await sel(accountant,"workspace").selectOption(A);await sel(accountant,"organization").waitFor();
  assert.deepEqual(await sel(accountant,"organization").locator("option").evaluateAll(xs=>xs.map(x=>x.value)),["",OA]);assert.equal(await b(accountant,"Создать организацию").count(),0);
  await sel(accountant,"workspace").selectOption(C);assert.deepEqual(await sel(accountant,"organization").locator("option").evaluateAll(xs=>xs.map(x=>x.value)),["",OC]);await layout(accountant);
  for(const width of [320,390,720,1440]){await accountant.setViewportSize({width,height:900});await layout(accountant);assert.equal(await b(accountant,"Создать организацию").count(),0);assert.equal(await b(accountant,"Управление платформой").count(),0);}
  await accountant.setViewportSize({width:320,height:780});
  // Platform admin has no financial organization. Mint a link to a new independent owner.
  const platform=await newPage();monitor(platform);await login(platform,"platform","synthetic-P1-strong");
  assert.equal(await sel(platform,"organization").count(),0);await layout(platform);await denied(platform,OA);await b(platform,"Управление платформой").click();
  await h(platform,"Управление платформой").waitFor();await b(platform,"Приглашения владельцев").waitFor();
  assert.equal(await platform.getByText("A2",{exact:true}).count(),0);
  await b(platform,"Приглашения владельцев").click();await b(platform,"Пригласить владельца").waitFor();await b(platform,"Пригласить владельца").click();const ownerLink=await link(platform);
  // New personal identity accepts owner invitation and creates two live organizations.
  const owner=await newPage();monitor(owner);await owner.goto(ownerLink);await h(owner,"Приглашение владельца").waitFor();assert.equal(await owner.evaluate(()=>location.hash),"");
  await owner.getByLabel("Логин",{exact:true}).fill("new-tenant-owner");await owner.getByLabel("Пароль",{exact:true}).fill("Synthet1c-Owner-password-992!");
  await owner.getByLabel("Название рабочего аккаунта",{exact:true}).fill("Независимый аккаунт #3");await b(owner,"Создать аккаунт").click();await b(owner,"Создать организацию").waitFor();
  assert.equal(await b(owner,"Управление платформой").count(),0);await layout(owner);await denied(owner,OA);
  for(const name of ["Рабочая организация один","Рабочая организация два"]){
   await owner.setViewportSize({width:name==="Рабочая организация один"?320:720,height:900});
   if(name==="Рабочая организация один")await b(owner,"Создать организацию").click();else await menu(owner,"Создать организацию");await h(owner,"Новая организация").waitFor();await owner.getByLabel("Название организации",{exact:true}).fill(name);
   await b(owner,"Создать организацию").click();await h(owner,"Реквизиты").waitFor();await stable(owner);
   const visibleProfileHeading=async()=>{const v=await owner.evaluate(()=>{const bar=document.querySelector(".mini-mobilebar").getBoundingClientRect(),heading=document.querySelector("main h1").getBoundingClientRect();return {barBottom:bar.bottom,headingTop:heading.top,scrollY}});assert.ok(v.scrollY<=1&&v.headingTop>=v.barBottom-1,JSON.stringify(v))};
   await visibleProfileHeading();
   assert.equal(await owner.getByLabel("Наименование",{exact:true}).inputValue(),name);assert.equal(await sel(owner,"demo").inputValue(),"false");
   // Fresh organization: actual secured profile search; no automatic save, preserves bank and private IP address.
   const legal=name==="Рабочая организация один",inn=legal?"1234567894":"123456789047";
   const field=x=>owner.getByLabel(x,{exact:true});
   const profilePosts=[];const track=r=>{if(r.method()==="POST"&&new URL(r.url()).pathname.endsWith("/profile"))profilePosts.push(r.postDataJSON())};
   owner.on("request",track);
   await field("ИНН").fill(inn);await field("Адрес").fill("Ручной адрес");await field("Банк").fill("Синтетический банк");
   const bic="123456789";
   const code=(prefix,digit)=>Array.from({length:10},(_,i)=>digit.repeat(19)+i).find(n=>Array.from(prefix+n).reduce((a,c,j)=>a+Number(c)*[7,1,3][j%3],0)%10===0);
   const acc=code(bic.slice(-3),"1"),corr=code("0"+bic.slice(4,6),"2");
   await field("БИК").fill(bic);await field("Расчётный счёт").fill(acc);await field("Корр. счёт").fill(corr);
   await b(owner,"Найти по ИНН").click();let found=owner.getByRole("dialog",{name:"Реквизиты своей организации"});await found.waitFor();
   await found.getByRole("button",{name:"Закрыть",exact:true}).click();
   assert.equal(await field("Адрес").inputValue(),"Ручной адрес");assert.equal(profilePosts.length,0);
   await b(owner,"Найти по ИНН").click();await found.waitFor();
   await found.getByRole("button",{name:legal?"Использовать указанные реквизиты":"Готово",exact:true}).click();
   await found.waitFor({state:"detached"});
   const notice=owner.locator("#notice");
   await notice.getByText(legal?"Реквизиты заполнены в форме. Проверьте и сохраните вручную.":"ИП найден. Новых реквизитов нет. Недостающие данные заполните вручную.",{exact:true}).waitFor();
   await owner.evaluate(()=>window.scrollTo(0,0));await visibleProfileHeading();
   assert.equal(await field("Наименование").inputValue(),name);
   assert.equal(await field("ИНН").inputValue(),inn);
   assert.equal(await field("КПП").inputValue(),legal?"123456789":"");
   assert.equal(await field("Адрес").inputValue(),legal?"Учебная улица":"Ручной адрес");
   assert.equal(await field("Банк").inputValue(),"Синтетический банк");
   assert.equal(await field("БИК").inputValue(),bic);assert.equal(await field("Расчётный счёт").inputValue(),acc);assert.equal(await field("Корр. счёт").inputValue(),corr);
   assert.equal(profilePosts.length,0);
   await layout(owner);
   const savedProfile=owner.waitForResponse(r=>r.request().method()==="POST"&&new URL(r.url()).pathname.endsWith("/profile"));
   await b(owner,"Сохранить").click();const saved=await savedProfile;assert.equal(saved.status(),201);const persisted=await saved.json();assert.equal(persisted.profile.inn,inn);assert.equal(persisted.profile.acc,acc);assert.equal(persisted.profile.corr,corr);assert.equal(persisted.demo,false);assert.equal(persisted.revision,profilePosts[0].expected_revision+1);await stable(owner);
   assert.equal(profilePosts.length,1);
   assert.equal(profilePosts[0].profile.inn,inn);assert.equal(profilePosts[0].profile.acc,acc);
   await owner.getByRole("button",{name:"Найти по ИНН",exact:true}).waitFor();
   owner.off("request",track);

  }
  const ownSession=await session(owner),ids=Object.fromEntries(ownSession.organizations.map(o=>[o.name,o.id]));
  assert.equal(ownSession.organizations.length,2);const first=ids["Рабочая организация один"],second=ids["Рабочая организация два"];assert.ok(first&&second);
  // Owner grants only the first organization, role viewing. New user is independent.
  await menu(owner,"Сотрудники");await h(owner,"Сотрудники").waitFor();await b(owner,"Пригласить сотрудника").waitFor();await b(owner,"Пригласить сотрудника").click();
  await h(owner,"Приглашение сотрудника").waitFor();await owner.locator("input[name='grant-"+first+"']").check();await sel(owner,"role-"+first).selectOption("viewer");
  await b(owner,"Создать приглашение").click();const staffLink=await link(owner);
  const staff=await newPage();monitor(staff);await staff.goto(staffLink);await h(staff,"Приглашение сотрудника").waitFor();
  await staff.getByLabel("Логин",{exact:true}).fill("fresh-staff-user");await staff.getByLabel("Пароль",{exact:true}).fill("Synthet1c-Staff-passphrase-383!");
  await b(staff,"Создать аккаунт").click();await sel(staff,"organization").waitFor();
  assert.deepEqual((await session(staff)).organizations.map(o=>[o.id,o.role]),[[first,"viewer"]]);assert.equal(await b(staff,"Создать организацию").count(),0);await denied(staff,second);await denied(staff,OC);
  await layout(staff);
  // Role adjustment takes effect on staff's next verified session.
  await owner.reload();await b(owner,"Сотрудники и приглашения").waitFor();await b(owner,"Сотрудники и приглашения").click();await h(owner,"Сотрудники").waitFor();await owner.getByText("fresh-staff-user",{exact:true}).waitFor();
  const member=owner.locator(".ws-member").filter({hasText:"fresh-staff-user"});
  await member.getByRole("button",{name:"Изменить доступ",exact:true}).click();await h(owner,"Доступ сотрудника").waitFor();
  // A second authorized operation revokes access while this old form is still open.
  const revokedStatus=await owner.evaluate(async()=>{
   const s=await(await fetch("/api/v1/session",{cache:"no-store"})).json(),w=s.workspaces[0].id;
   const list=await(await fetch("/api/v1/workspaces/"+w+"/members",{headers:{"X-Mini-Actor":s.actor},cache:"no-store"})).json();
   const m=list.members.find(x=>x.username==="fresh-staff-user"),csrf=document.cookie.split("; ").find(x=>x.startsWith("csrftoken=")).split("=")[1];
   const r=await fetch("/api/v1/workspaces/"+w+"/members/"+m.user_id,{method:"POST",headers:{"X-Mini-Actor":s.actor,"X-CSRFToken":csrf,"Content-Type":"application/json"},body:JSON.stringify({active:false,grants:m.grants,expected_revision:m.revision})});return r.status
  });
  assert.equal(revokedStatus,200);
  await owner.locator("input[name='grant-"+second+"']").check();await sel(owner,"role-"+second).selectOption("editor");await b(owner,"Сохранить права").click();
  await h(owner,"Сотрудники").waitFor();await owner.getByText("Доступ отключён",{exact:false}).waitFor();await owner.locator("#notice").getByText(/Права уже изменились/).waitFor();
  assert.equal((await session(staff)).organizations.length,0);
  // Only an explicit fresh review can re-enable and change the grants.
  await owner.locator(".ws-member").filter({hasText:"fresh-staff-user"}).getByRole("button",{name:"Изменить доступ",exact:true}).click();
  await h(owner,"Доступ сотрудника").waitFor();await sel(owner,"active").selectOption("true");await owner.locator("input[name='grant-"+second+"']").check();await sel(owner,"role-"+second).selectOption("editor");
  await b(owner,"Сохранить права").click();await h(owner,"Сотрудники").waitFor();await owner.getByText("fresh-staff-user",{exact:true}).waitFor();
  assert.deepEqual(new Map((await session(staff)).organizations.map(o=>[o.id,o.role])),new Map([[first,"viewer"],[second,"editor"]]));
  // Platform can disable the new independent account without joining its books.
  await platform.reload();await b(platform,"Управление платформой").waitFor();await b(platform,"Управление платформой").click();await h(platform,"Управление платформой").waitFor();
  const newWs=platform.locator(".ws-member").filter({hasText:"Независимый аккаунт #3"});await newWs.waitFor();
  assert.equal(await platform.getByText("Рабочая организация один",{exact:true}).count(),0);await denied(platform,first);
  platform.once("dialog",d=>d.accept());await newWs.getByRole("button",{name:"Отключить",exact:true}).click();await newWs.getByRole("button",{name:"Включить",exact:true}).waitFor();
  assert.equal((await session(staff)).organizations.length,0);await denied(staff,first);await staff.reload();
  await staff.getByText("Рабочий аккаунт не назначен. Для доступа нужна ссылка-приглашение.",{exact:true}).waitFor();await layout(staff);
  // Other existing workspaces unaffected.
  assert.equal((await session(accountant)).organizations.length,2);
  assert.deepEqual(errors,[]);
  console.log("WORKSPACE_REAL_BROWSER_OK: real platform invite, new owner, two organizations, live defaults, member grants, permission update, workspace disable, independent scopes");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
