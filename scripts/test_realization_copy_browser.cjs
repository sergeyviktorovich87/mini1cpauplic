const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs/promises");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,options={headless:true};if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;if(engine===chromium)options.args=["--no-sandbox"];
(async()=>{const browser=await engine.launch(options);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844},acceptDownloads:true});
 const p=await ctx.newPage(),errors=[];p.on("pageerror",e=>errors.push(e.message));
 const b=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const ready=async name=>{await p.getByRole("heading",{name,exact:true}).waitFor();await p.waitForFunction(()=>!busy&&!foregroundCheck&&!foregroundGate&&!pending&&!document.querySelector("#app").hidden)};
 const login=async(name,password)=>{await p.goto("https://localhost:18443/");await p.getByLabel("Логин").fill(name);await p.getByLabel("Пароль").fill(password);await b("Войти").click();await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await ready("Главная")};
 const nav=async name=>{if(await b("Открыть меню").isVisible()){await b("Открыть меню").click();await b(name,p.getByRole("dialog",{name:"Меню"})).click()}else await b(name,p.locator(".mini-side")).click();await ready(name)};
 const read=async name=>{const dl=p.waitForEvent("download");await b(name).click();const d=await dl;return fs.readFile(await d.path())};
 const posts=[];p.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/realizations/copy"))posts.push(r.postDataJSON())});
 await login("a","test-demo-password-A1");await nav("Реализация");
 for(const name of ["Акт № 1","УПД № 1"]){
  await b("Открыть "+name).click();await ready(name);
  const original=await read("Скачать форму для подписи");
  assert.ok(!original.includes(Buffer.from("/Subtype /Image")));
  await b("Копия с изображениями").click();
  let dialog=p.getByRole("dialog",{name:"Графическая копия"}),check=dialog.getByRole("checkbox",{name:"Печать и подпись"});
  await dialog.waitFor();assert.equal(await check.isChecked(),false);assert.equal(await posts.length,name==="Акт № 1"?0:1);
  for(const width of [320,390,720,1440]){
   await p.setViewportSize({width,height:844});
   const box=await dialog.boundingBox();assert.ok(box.x>=0&&box.x+box.width<=width+1,JSON.stringify(box));
  }
  await p.setViewportSize({width:390,height:844});
  await b("Закрыть",dialog).click();await dialog.waitFor({state:"detached"});
  await b("Копия с изображениями").click();await dialog.waitFor();assert.equal(await check.isChecked(),false);
  await check.check();const res=p.waitForResponse(r=>r.request().method()==="POST"&&r.url().endsWith("/realizations/copy"));
  await b("Подготовить копию",dialog).click();const saved=await res;assert.equal(saved.status(),201,(await saved.text()).slice(0,200));
  assert.deepEqual(Object.keys(saved.request().postDataJSON().print_assets).sort(),["signature","stamp"]);
  await ready("Реализация");await b("Открыть "+name).click();await ready(name);
  const copy=await read("Скачать копию с изображениями");assert.ok(copy.includes(Buffer.from("/Subtype /Image")));assert.deepEqual(await read("Скачать копию с изображениями"),copy);assert.deepEqual(await read("Скачать форму для подписи"),original);
  await b("Назад").click();await ready("Реализация");
 }
 await ctx.clearCookies();await p.setViewportSize({width:390,height:844});await login("viewer","test-demo-password-V3");await nav("Реализация");await b("Открыть Акт № 1").click();await ready("Акт № 1");assert.equal(await b("Скачать копию с изображениями").count(),0);assert.equal(await b("Копия с изображениями").count(),0);
 assert.deepEqual(errors,[]);console.log("REALIZATION_COPY_BROWSER_OK")
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
