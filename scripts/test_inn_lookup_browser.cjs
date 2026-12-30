// Browser-only UI acceptance on isolated HTTPS fixture. Routes simulate configured capability and public lookup,
// never touching a registry provider. The fixture's A remains synthetic; provider responses below are artificial.
const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,options={headless:true};
if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
if(engine===chromium)options.args=["--no-sandbox"];
(async()=>{
 const browser=await engine.launch(options);
 try{
  const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:320,height:780}});
  const p=await ctx.newPage(),errors=[],queries=[],capabilities=[];
  let revision=0,enabled=true,forceFail=false;
  p.on("pageerror",e=>errors.push(e.message));
  // Simulate profile real mode in UI only; actual isolated fixture data remains synthetic and untouched.
  await p.route("**/summary?*",async route=>{const r=await route.fetch(),data=await r.json();revision=data.revision;await route.fulfill({response:r,json:{...data,demo:false,profile_ready:true}})});
  const candidates=[
   {name:"ООО Пример",inn:"7701234567",kpp:"770101001",address:"Условный адрес головной организации",status:"ACTIVE",branch:"MAIN"},
   {name:"Филиал Пример с очень длинным условным названием для проверки переноса строки",inn:"7701234567",kpp:"770102001",address:"Условный адрес филиала",status:"LIQUIDATED",branch:"BRANCH"}
  ];
  await p.route("**/counterparty-lookup",async route=>{
   if(route.request().method()==="GET"){capabilities.push(route.request().url());await route.fulfill({status:200,json:{enabled,revision}});return}
   const data=route.request().postDataJSON();queries.push(data);
   if(forceFail){await route.fulfill({status:503,json:{error:"lookup_unavailable"}});return}
   await route.fulfill({status:200,json:{revision,limited:false,found:candidates.filter(x=>!data.kpp||x.kpp===data.kpp)}})
  });
  const button=(name,root=p)=>root.getByRole("button",{name,exact:true});
  const layout=async()=>{const v=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,buttons:[...document.querySelectorAll("button")].filter(x=>x.offsetWidth&&x.offsetHeight).filter(x=>{const r=x.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1}).map(x=>x.textContent.trim())}));assert.ok(v.scroll<=v.w+1,JSON.stringify(v));assert.deepEqual(v.buttons,[],JSON.stringify(v))};
  await p.goto("https://localhost:18443/");await p.getByLabel("Логин").fill("a");await p.getByLabel("Пароль").fill("test-demo-password-A1");await button("Войти").click();await p.getByLabel("Организация").selectOption({label:"A"});
  await p.getByRole("heading",{name:"Главная",exact:true}).waitFor();await p.waitForFunction(()=>document.querySelector("#app")&&!document.querySelector(".skeleton")&&!document.querySelector("#app").hidden);await button("Открыть меню").click();const drawer=p.getByRole("dialog",{name:"Меню"});await drawer.waitFor();await button("Контрагенты",drawer).click();await p.getByRole("heading",{name:"Контрагенты",exact:true}).waitFor();await p.waitForFunction(()=>!document.querySelector(".skeleton"));await button("Добавить контрагента").click();
  await button("Найти по ИНН").waitFor();assert.equal(capabilities.length,1);await layout();
  await p.getByLabel("Название",{exact:true}).fill("Исходное название");
  await p.getByLabel("Телефон",{exact:true}).fill("+0000000000");await p.getByLabel("Почта",{exact:true}).fill("manual@example.invalid");await p.getByLabel("Прежняя запись договора",{exact:true}).fill("Ручной договор");
  await p.getByLabel("ИНН",{exact:true}).fill(candidates[0].inn);
  assert.equal(queries.length,0);
  forceFail=true;await button("Найти по ИНН").click();await p.getByRole("status").getByText(/недоступен|вручную/).waitFor();
  assert.equal(await p.getByLabel("Название",{exact:true}).inputValue(),"Исходное название");
  forceFail=false;await button("Найти по ИНН").click();
  const dialog=p.getByRole("dialog",{name:"Контрагенты по ИНН"});await dialog.waitFor();
  assert.equal(await dialog.getByText("Деятельность прекращена",{exact:true}).count(),1);
  assert.equal(await dialog.getByText("Головная организация",{exact:true}).count(),1);
  assert.equal(await dialog.getByText("Филиал",{exact:true}).count(),1);
  for(const width of [320,390,1440]){await p.setViewportSize({width,height:844});await layout()}
  assert.equal(await p.getByLabel("Название",{exact:true}).inputValue(),"Исходное название");
  await dialog.getByRole("button",{name:/^Заполнить Филиал Пример/}).click();await dialog.waitFor({state:"detached"});
  assert.equal(await p.getByLabel("Название",{exact:true}).inputValue(),candidates[1].name);
  assert.equal(await p.getByLabel("КПП",{exact:true}).inputValue(),candidates[1].kpp);
  assert.equal(await p.getByLabel("Телефон",{exact:true}).inputValue(),"+0000000000");
  assert.equal(await p.getByLabel("Почта",{exact:true}).inputValue(),"manual@example.invalid");
  assert.equal(await p.getByLabel("Прежняя запись договора",{exact:true}).inputValue(),"Ручной договор");
  assert.deepEqual(queries,[{inn:candidates[0].inn},{inn:candidates[0].inn}]);
  await p.setViewportSize({width:320,height:780});
  p.once("dialog",d=>d.dismiss());await button("Назад").click();assert.equal(await p.getByLabel("Название",{exact:true}).inputValue(),candidates[1].name);
  // Exit without saving, then confirm that a disabled provider leaves a usable manual form.
  p.once("dialog",d=>d.accept());await button("Назад").click();await p.getByRole("heading",{name:"Контрагенты",exact:true}).waitFor();
  assert.equal(await p.getByText(candidates[1].name,{exact:true}).count(),0);
  enabled=false;await button("Добавить контрагента").click();await p.getByRole("heading",{name:"Новый контрагент",exact:true}).waitFor();
  await p.waitForFunction(()=>!Array.from(document.querySelectorAll("form input")).some(x=>x.disabled));
  assert.equal(await button("Найти по ИНН").count(),0);assert.ok(await button("Сохранить").isVisible());
  assert.deepEqual(errors,[]);
  console.log("INN_BROWSER_OK: synthetic routes, 320/390/1440, failure retry, branch/status, exact selective fill, dirty cancel, manual fallback");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
