const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path"),fs=require("node:fs");
(async()=>{const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,opts={headless:true};if(engine===chromium)opts.args=["--no-sandbox"];if(process.env.MINI_BROWSER_PATH)opts.executablePath=process.env.MINI_BROWSER_PATH;
 const browser=await engine.launch(opts);try{
 const p=await browser.newPage({ignoreHTTPSErrors:true,viewport:{width:720,height:900}}),errors=[],writes=[];p.setDefaultTimeout(15000);p.on("request",r=>{if(r.method()==="POST"&&new URL(r.url()).pathname.includes("/orgs/"))writes.push({path:new URL(r.url()).pathname,body:r.postDataJSON()})});p.on("pageerror",e=>errors.push(e.message));const button=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const idle=()=>p.waitForFunction(()=>!busy&&!pending&&!foregroundCheck&&!foregroundGate&&!document.querySelector(".skeleton"));
 await p.goto("https://localhost:18443/");await p.getByLabel("Логин").fill("a");await p.getByLabel("Пароль").fill("test-demo-password-A1");await button("Войти").click();await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await p.locator(".jr-list").waitFor();await idle();
 const navigate=async(name)=>{if(await button("Назад",p.locator(".mini-mobilebar")).isVisible()){await button("Назад",p.locator(".mini-mobilebar")).click();await idle()}if(await button("Открыть меню").isVisible())await button("Открыть меню").click();await button(name).click();await idle()};
 const shot=async(name)=>{const dir=process.env.MINI_CONTRACT_SCREEN_DIR;if(dir){fs.mkdirSync(dir,{recursive:true});await p.screenshot({path:path.join(dir,name+".png")})}};
 await navigate("Контрагенты");await button("ДЕМО УК").click();await button("Договоры").click();await p.locator(".contract-heading").waitFor();await idle();
 await button("Добавить").click();let dlg=p.getByRole("dialog");await dlg.getByLabel("Номер (или б/н)").fill("12");await dlg.getByLabel("Дата",{exact:true}).fill("2026-12-01");await dlg.getByLabel("Название / предмет").fill("Обслуживание");await dlg.getByLabel("Основной").check();await button("Сохранить",dlg).click();await p.locator(".contract-row").waitFor();await idle();assert.ok(await p.getByText("№ 12 от 01.12.2026",{exact:true}).isVisible());
 
 await button("Добавить").click();dlg=p.getByRole("dialog");await dlg.getByLabel("Номер (или б/н)").fill("27");await dlg.getByLabel("Дата",{exact:true}).fill("2026-12-15");await dlg.getByLabel("Название / предмет").fill("Монтаж");await button("Сохранить",dlg).click();await p.waitForFunction(()=>document.querySelectorAll(".contract-row").length===2);await idle();
 await p.locator(".contract-row").filter({hasText:"Монтаж"}).click();dlg=p.getByRole("dialog");p.once("dialog",x=>x.accept());await button("В архив",dlg).click();await p.getByText("Архив · 1",{exact:true}).waitFor();await idle();
 await p.locator(".contract-row").filter({hasText:"Монтаж"}).click(); const restoration=p.waitForResponse(r=>r.request().method()==="POST" && new URL(r.url()).pathname.endsWith("/contracts") && r.request().postDataJSON().details?.archived===false); const confirmed=p.waitForEvent("dialog").then(async x=>{assert.equal(x.message(),"Восстановить договор?");await x.accept()}); await Promise.all([confirmed,button("Восстановить",p.getByRole("dialog")).click()]); const restoreResponse=await restoration; assert.equal(restoreResponse.status(),201); const restored=await restoreResponse.json(); assert.equal(restored.archived,false); assert.equal(restored.number,"27"); await p.getByText("Архив · 0",{exact:true}).waitFor(); await idle(); assert.equal(await p.evaluate(()=>snapshot?.revision),restored.revision);
 for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:900});assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await shot("directory-"+width)}
 await p.setViewportSize({width:720,height:900});
 await navigate("Главная");await button("Новый счёт").click();await p.locator(".strict-invoice").waitFor();await idle();await p.locator("select[name=party]").selectOption({label:"ДЕМО УК"});
 await p.waitForFunction(()=>document.querySelector('input[name=contract]').value.includes("Обслуживание"));
 await p.setViewportSize({width:390,height:844});await button("Выбрать договор").click();await p.locator(".contract-picker-list .contract-row").first().waitFor();for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:900});assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(await p.locator(".contract-picker-list .contract-row").count(),2);assert.equal(await p.locator(".contract-picker-list").evaluate(list=>Array.from(list.childNodes).some(n=>n.nodeType===Node.TEXT_NODE&&n.textContent.trim()==="null")),false,"no null text in contract picker");await shot("picker-"+width)}
 await p.setViewportSize({width:390,height:844});
 await p.locator(".contract-picker-list .contract-row").filter({hasText:"Монтаж"}).click();assert.ok((await p.locator("input[name=contract]").inputValue()).includes("Монтаж"));
 await button("Выбрать договор").click();await button("Указать вручную").click();await p.getByLabel("Договор",{exact:true}).fill("Ручной договор");await button("Готово",p.getByRole("dialog")).click();assert.equal(await p.locator("input[name=contract]").inputValue(),"Ручной договор");
 await button("Выбрать договор").click();await button("Без договора",p.getByRole("dialog")).click();assert.equal(await p.locator("input[name=contract]").inputValue(),"");
 // Switch buyer and verify that neither old ID nor preferred contract is copied.
 await p.locator("select[name=party]").selectOption({label:"Другой контрагент"});assert.equal(await p.locator("input[name=contract]").inputValue(),"");
 await button("Выбрать договор").click();await p.locator(".contract-picker-list .contract-row").first().waitFor();
 assert.equal(await p.locator(".contract-picker-list .contract-row").count(),1);
 assert.ok(await p.getByText("№ 88 от 01.12.2026",{exact:true}).isVisible());
 assert.equal(await p.getByText("Чужой договор",{exact:true}).count(),0);
 await button("Отмена",p.getByRole("dialog")).click();
 await p.locator("select[name=party]").selectOption({label:"ДЕМО УК"});assert.equal(await p.locator("input[name=contract]").inputValue(),"");
 await button("Выбрать договор").click();await p.locator(".contract-picker-list .contract-row").filter({hasText:"Монтаж"}).click();
 const frozen=await p.locator("input[name=contract]").inputValue();
 await p.locator("input[name=number]").fill("95");
 await button("Из номенклатуры").click();
 await p.locator(".bulk-catalog-row").filter({hasText:"ТО 4 лифтов"}).locator(".pick-add").click();await button("Добавить").click();await button("Перенести в счёт").click();await idle();
 await button("Сохранить черновик").click();await idle();await button("Открыть черновик № 95").waitFor();
 const post=writes.find(x=>x.path.endsWith("/drafts"));assert.equal(post.body.invoice.contract,frozen);assert.ok(post.body.invoice.contract_id);
 // Directory archive after the draft is saved must not alter that saved text.
 await navigate("Контрагенты");await button("ДЕМО УК").click();await button("Договоры").click();await p.locator(".contract-row").filter({hasText:"Монтаж"}).click();p.once("dialog",x=>x.accept());await button("В архив",p.getByRole("dialog")).click();await p.getByText("Архив · 1",{exact:true}).waitFor();await idle();
 await navigate("Счета");if(await button("Черновики").isVisible())await button("Черновики").click();await idle();await button("Открыть черновик № 95").click();await idle();
 assert.equal(await p.locator("input[name=contract]").inputValue(),frozen);
 await button("Выставить сохранённый черновик").click();await idle();
 assert.ok(writes.some(x=>x.path.endsWith("/drafts/issue")&&x.body.draft&&!x.body.invoice));
 // Viewer can read, not mutate.
 const v=await browser.newPage({ignoreHTTPSErrors:true,viewport:{width:720,height:900}});
 await v.goto("https://localhost:18443/");await v.getByLabel("Логин").fill("viewer");await v.getByLabel("Пароль").fill("test-demo-password-V3");await button("Войти",v).click();await v.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await v.locator(".jr-list").waitFor();await v.waitForFunction(()=>!busy&&!pending&&!document.querySelector(".skeleton"));
 if(await button("Открыть меню",v).isVisible())await button("Открыть меню",v).click();
 await button("Контрагенты",v).click();await v.waitForFunction(()=>!busy&&!document.querySelector(".skeleton"));await button("ДЕМО УК",v).click();await button("Договоры",v).click();await v.locator(".contract-heading").waitFor();
 assert.equal(await button("Добавить",v).count(),0);assert.equal(await v.locator(".contract-row button").count(),0);
 assert.deepEqual(errors,[]);console.log("CONTRACT_FULL_BROWSER_OK "+(process.env.MINI_BROWSER||"chromium"));
 }catch(error){const dir=process.env.MINI_CONTRACT_SCREEN_DIR;if(dir){const failed=browser.contexts().flatMap(c=>c.pages())[0];if(failed)try{fs.mkdirSync(dir,{recursive:true});await failed.screenshot({path:path.join(dir,"failed-state.png")})}catch(screenshotError){console.error("Synthetic screenshot unavailable:",screenshotError.message)}}throw error}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
