const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path"),fs=require("node:fs");
(async()=>{const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,opts={headless:true};if(engine===chromium)opts.args=["--no-sandbox"];if(process.env.MINI_BROWSER_PATH)opts.executablePath=process.env.MINI_BROWSER_PATH;
 const browser=await engine.launch(opts);try{
 const p=await browser.newPage({ignoreHTTPSErrors:true,viewport:{width:720,height:900}}),errors=[];p.on("pageerror",e=>errors.push(e.message));const button=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const idle=()=>p.waitForFunction(()=>!busy&&!pending&&!foregroundCheck&&!foregroundGate&&!document.querySelector(".skeleton"));
 await p.goto("https://localhost:18443/");await p.getByLabel("Логин").fill("a");await p.getByLabel("Пароль").fill("test-demo-password-A1");await button("Войти").click();await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await p.locator(".jr-list").waitFor();await idle();
 const navigate=async(name)=>{if(await button("Назад",p.locator(".mini-mobilebar")).isVisible()){await button("Назад",p.locator(".mini-mobilebar")).click();await idle()}if(await button("Открыть меню").isVisible())await button("Открыть меню").click();await button(name).click();await idle()};
 const shot=async(name)=>{const dir=process.env.MINI_CONTRACT_SCREEN_DIR;if(dir){fs.mkdirSync(dir,{recursive:true});await p.screenshot({path:path.join(dir,name+".png")})}};
 await navigate("Контрагенты");await button("ДЕМО УК").click();await button("Договоры").click();await p.locator(".contract-heading").waitFor();await idle();
 await button("Добавить").click();let dlg=p.getByRole("dialog");await dlg.getByLabel("Номер (или б/н)").fill("12");await dlg.getByLabel("Дата",{exact:true}).fill("2026-12-01");await dlg.getByLabel("Название / предмет").fill("Обслуживание");await dlg.getByLabel("Основной").check();await button("Сохранить",dlg).click();await p.locator(".contract-row").waitFor();await idle();assert.ok(await p.getByText("№ 12 от 01.12.2026",{exact:true}).isVisible());
 await shot("fold");
 await button("Добавить").click();dlg=p.getByRole("dialog");await dlg.getByLabel("Номер (или б/н)").fill("27");await dlg.getByLabel("Дата",{exact:true}).fill("2026-12-15");await dlg.getByLabel("Название / предмет").fill("Монтаж");await button("Сохранить",dlg).click();await p.waitForFunction(()=>document.querySelectorAll(".contract-row").length===2);await idle();
 await p.locator(".contract-row").filter({hasText:"Монтаж"}).click();dlg=p.getByRole("dialog");p.once("dialog",x=>x.accept());await button("В архив",dlg).click();await p.getByText("Архив · 1",{exact:true}).waitFor();await idle();
 await p.locator(".contract-row").filter({hasText:"Монтаж"}).click();await button("Восстановить",p.getByRole("dialog")).click();await p.getByText("Архив · 0",{exact:true}).waitFor();await idle();
 await navigate("Главная");await button("Новый счёт").click();await p.locator(".strict-invoice").waitFor();await idle();await p.locator("select[name=party]").selectOption({label:"ДЕМО УК"});
 await p.waitForFunction(()=>document.querySelector('input[name=contract]').value.includes("Обслуживание"));
 await p.setViewportSize({width:390,height:844});await button("Выбрать договор").click();await p.locator(".contract-picker-list .contract-row").first().waitFor();await shot("phone");
 await p.locator(".contract-picker-list .contract-row").filter({hasText:"Монтаж"}).click();assert.ok((await p.locator("input[name=contract]").inputValue()).includes("Монтаж"));
 await button("Выбрать договор").click();await button("Указать вручную").click();await p.getByLabel("Договор",{exact:true}).fill("Ручной договор");await button("Готово",p.getByRole("dialog")).click();assert.equal(await p.locator("input[name=contract]").inputValue(),"Ручной договор");
 await button("Выбрать договор").click();await button("Без договора",p.getByRole("dialog")).click();assert.equal(await p.locator("input[name=contract]").inputValue(),"");
 for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:900});assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false)}
 assert.deepEqual(errors,[]);console.log("CONTRACT_BROWSER_OK");
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
