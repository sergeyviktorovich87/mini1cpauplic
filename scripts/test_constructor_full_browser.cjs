const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs/promises"),path=require("node:path");
(async()=>{const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,options={headless:true};if(engine===chromium)options.args=["--no-sandbox"];const browser=await engine.launch(options);let p;try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844},acceptDownloads:true});p=await ctx.newPage();p.setDefaultTimeout(20000);
 const errors=[],issued=[];p.on("pageerror",e=>errors.push(e.message));p.on("request",r=>{if(r.method()==="POST"&&new URL(r.url()).pathname.endsWith("/invoices"))issued.push(r.postDataJSON())});
 const b=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const idle=()=>p.waitForFunction(()=>!busy&&!pending&&!foregroundCheck&&!foregroundGate&&!document.querySelector(".skeleton"));
 const response=(suffix,method="POST")=>p.waitForResponse(r=>r.request().method()===method&&new URL(r.url()).pathname.endsWith(suffix));
 const shot=async n=>{const dir=process.env.MINI_LAYOUT_SCREEN_DIR;await p.screenshot({path:path.join(dir,n+".png")})};
 await p.goto("https://localhost:18443/");await p.getByLabel("Логин").fill("a");await p.getByLabel("Пароль").fill("test-demo-password-A1");await b("Войти").click();await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await p.locator(".jr-list").waitFor();await idle();
 const mobilebar=p.locator(".mini-mobilebar");
 const navigate=async name=>{await b("Открыть меню",mobilebar).click();const drawer=p.getByRole("dialog",{name:"Меню"});await drawer.waitFor();await b(name,drawer).click();await drawer.waitFor({state:"detached"});await idle()};
 await navigate("Настройки");await b("Печатные формы").click();await p.locator(".layout-designer").waitFor();await idle();
 const x=()=>p.getByLabel("Печать X, мм",{exact:true});
 await x().fill("1");assert.equal(await b("Сохранить макет").isEnabled(),false);
 await x().fill("135");assert.equal(await b("Сохранить макет").isEnabled(),true);
 const previewRes=response("/print-layouts/preview","GET"),download=p.waitForEvent("download");await b("PDF-предпросмотр").click();assert.equal((await previewRes).status(),200);const dl=await download;assert.equal(dl.suggestedFilename(),"layout-sample.pdf");await dl.saveAs(path.join(process.env.MINI_LAYOUT_SCREEN_DIR,"layout-sample.pdf"));await idle();
 const save=async form=>{const req=response("/print-layouts");await b("Сохранить макет").click();const r=await req;assert.equal(r.status(),201,(await r.text()).slice(0,200));const v=await r.json();assert.equal(r.request().postDataJSON().form,form);await p.locator(".layout-designer").waitFor();await idle();assert.equal(await p.evaluate(()=>snapshot?.revision),v.revision);return v};
 // A native select nested in a label also contributes its options to Playwright's text-label matcher. Select by its unique form field and assert the wrapping semantic label.
 const formSelect=()=>p.locator(".layout-designer select[name=form]");
 assert.equal(await formSelect().count(),1);assert.equal(await formSelect().evaluate(n=>n.labels.length===1&&n.labels[0].firstChild.textContent.trim()==="Форма"),true);
 const invoiceLayout=await save("invoice");assert.equal(await x().inputValue(),"135.0");
 await formSelect().selectOption("upd2-copy");assert.equal(await x().inputValue(),"80.0");await save("upd2-copy");
 await formSelect().selectOption("act-copy");await save("act-copy");
 await formSelect().selectOption("invoice");assert.equal(await x().inputValue(),"135.0");
 const mark=p.getByRole("button",{name:"Переместить Печать",exact:true});await mark.focus();await mark.press("ArrowRight");assert.equal(await x().inputValue(),"136.0");await b("Сбросить").click();assert.equal(await x().inputValue(),"130.0");
 // Revert to saved value without writing; confirm switching away from dirty view.
 const discard=p.waitForEvent("dialog").then(async d=>{assert.equal(d.message(),"Потерять несохранённый макет?");await d.accept()});await Promise.all([discard,formSelect().selectOption("act-copy")]);await formSelect().selectOption("invoice");assert.equal(await x().inputValue(),"135.0");
 for(const width of [390,720,1440]){await p.setViewportSize({width,height:900});const m=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,controls:document.querySelector(".layout-fields").scrollWidth,available:document.querySelector(".layout-fields").clientWidth}));assert.ok(m.scroll<=m.w+1,JSON.stringify(m));assert.ok(m.controls<=m.available+1,JSON.stringify(m));await shot("layout-"+width)}
 // Settings is a nested screen: first Back returns to the Settings root,
 // second Back returns to its originating work tab. Assert both real mobile transitions.
 await p.setViewportSize({width:390,height:844});await b("Назад",mobilebar).click();await p.locator(".settings-grid").waitFor();await idle();assert.equal(await p.locator(".layout-designer").count(),0);
 await b("Назад",mobilebar).click();await p.locator(".jr-list").waitFor();await idle();assert.equal(await p.locator(".settings-grid").count(),0);await b("Открыть меню",mobilebar).waitFor();
 // Exercise the mobile drawer after resize as well, not a programmatic goto.
 await navigate("Главная");await p.locator(".jr-list").waitFor();await b("Новый счёт").click();await p.locator(".strict-invoice").waitFor();await idle();await p.locator("select[name=party]").selectOption({label:"Покупатель"});await p.locator("input[name=number]").fill("95");
 await b("Добавить позицию").click();const line=p.getByRole("dialog",{name:"Новая позиция"});await line.waitFor();await line.getByLabel("Позиция",{exact:true}).fill("Товар");await line.getByLabel("Цена, ₽",{exact:true}).fill("3950");await b("Готово",line).click();await line.waitFor({state:"detached"});
 const check=p.getByRole("checkbox",{name:"Печать и подпись",exact:true});assert.equal(await check.isChecked(),false);await check.check();
 const pre=response("/print-layouts/document-preflight");const cancel=p.waitForEvent("dialog").then(async d=>{assert.match(d.message(),/Листов: [1-9]/);await d.dismiss()});await Promise.all([cancel,b("Выставить счёт").click()]);const pr=await pre;assert.equal(pr.status(),200);await idle();assert.equal(issued.length,0);assert.ok(await p.locator(".strict-invoice").isVisible());
 const pre2=response("/print-layouts/document-preflight"),issue=response("/invoices");const confirm=p.waitForEvent("dialog").then(async d=>{assert.match(d.message(),/Отмена не создаёт документ/);await d.accept()});await Promise.all([confirm,b("Выставить счёт").click()]);assert.equal((await pre2).status(),200);const r=await issue;assert.equal(r.status(),201,(await r.text()).slice(0,200));const inv=await r.json();assert.equal(issued.length,1);assert.equal(issued[0].print_layout.layout,invoiceLayout.layout);await idle();
 const sess=await (await ctx.request.get("https://localhost:18443/api/v1/session")).json(),base="https://localhost:18443/api/v1/orgs/"+sess.organizations[0].id;
 const pdf=await ctx.request.get(base+"/invoices/"+inv.id+"/pdf?revision="+inv.revision,{headers:{"X-Mini-Actor":sess.actor}});assert.equal(pdf.status(),200);const raw=await pdf.body();assert.ok(raw.toString("latin1").startsWith("%PDF-")&&raw.includes(Buffer.from("/Subtype /Image")));await fs.writeFile(path.join(process.env.MINI_LAYOUT_SCREEN_DIR,"invoice-browser.pdf"),raw);
 assert.deepEqual(errors,[]);console.log("CONSTRUCTOR_FULL_BROWSER_OK "+(process.env.MINI_BROWSER||"chromium"));
 }catch(error){if(p)try{await p.screenshot({path:path.join(process.env.MINI_LAYOUT_SCREEN_DIR,"failed-state.png")})}catch{}throw error}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
