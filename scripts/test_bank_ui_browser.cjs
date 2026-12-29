const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.MINI_BROWSER_PATH||"/usr/bin/chromium",args:["--no-sandbox"]});
 try{
  const c=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844}});
  const p=await c.newPage(),errors=[];p.on("pageerror",e=>errors.push(e.message));
  const b=(name,root=p)=>root.getByRole("button",{name,exact:true});
  const proof=process.env.BANK_UI_PROOF;
  async function layout(label){
   for(const width of [320,390,720,1440]){
    await p.setViewportSize({width,height:844});
    const geo=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,dialog:(()=>{const d=document.querySelector(".bank-import-dialog");return d?{left:d.getBoundingClientRect().left,right:d.getBoundingClientRect().right,w:innerWidth}:null})()}));
    assert.ok(geo.scroll<=geo.w+1,JSON.stringify(geo));
    if(geo.dialog)assert.ok(geo.dialog.left>=-1&&geo.dialog.right<=geo.dialog.w+1,JSON.stringify(geo));
    if(proof)await p.screenshot({path:path.join(proof,label+"-"+width+".png"),fullPage:true});
   }
   await p.setViewportSize({width:390,height:844});
  }
  await p.goto("https://localhost:18447/");
  await p.getByLabel("Логин").fill("synthetic");await p.getByLabel("Пароль").fill("synthetic-test-password-2026");
  await b("Войти").click();
  await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"Синтетическая организация"});
  await p.getByRole("heading",{name:"Главная",exact:true}).waitFor();
  await b("Открыть меню").click();
  await b("Банк и выписки",p.getByRole("dialog",{name:"Меню"})).click();
  await p.getByRole("heading",{name:"Банк и выписки",exact:true}).waitFor();
  await b("Загрузить выписку").waitFor();
  await layout("bank-empty");
  await b("Загрузить выписку").click();
  const dialog=p.getByRole("dialog",{name:"Импорт выписки"});
  await dialog.getByLabel("Файл банковской выписки").setInputFiles(process.env.BANK_UI_FILE);
  await b("Проверить выписку",dialog).click();
  await b("Подтвердить 2 новые операции",dialog).waitFor();
  await layout("bank-preview");
  await b("Подтвердить 2 новые операции",dialog).click();
  await p.getByText("Выписка загружена: 2 новые операции.",{exact:true}).waitFor();
  await p.locator(".bank-list .bank-table tbody tr").first().waitFor();
  assert.equal(await p.locator(".bank-list .bank-table tbody tr").count(),2);
  assert.match(await p.locator(".bank-metric.total").innerText(),/102/);
  await layout("bank-journal");
  await b("Списания").click();assert.equal(await p.locator(".bank-list .bank-table tbody tr").count(),0);
  await b("Все операции").click();assert.equal(await p.locator(".bank-list .bank-table tbody tr").count(),2);
  const search=p.getByRole("searchbox",{name:"Поиск по текущей странице"});await search.fill("нет-синтетического-совпадения");
  assert.equal(await p.locator(".bank-list .bank-table tbody tr").count(),0);
  await search.fill("");assert.equal(await p.locator(".bank-list .bank-table tbody tr").count(),2);
  await b("Загрузить выписку").click();
  await dialog.getByLabel("Файл банковской выписки").setInputFiles(process.env.BANK_UI_FILE);
  await b("Проверить выписку",dialog).click();
  await dialog.getByText("Уже сохранены",{exact:true}).waitFor();
  await b("Закрыть",dialog).last().click();
  assert.equal(errors.length,0,errors.join("\n"));
  console.log("BANK_BROWSER_OK: login, journal, preview, commit, two genuine payments, repeat preview, current-page filters; 320/390/720/1440 layouts");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
