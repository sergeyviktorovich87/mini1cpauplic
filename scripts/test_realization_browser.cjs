const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium;
const options={headless:true};if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
if(engine===chromium)options.args=["--no-sandbox"];
(async()=>{
 const browser=await engine.launch(options);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844},acceptDownloads:true});
 const p=await ctx.newPage(),errors=[];p.on("pageerror",e=>errors.push(e.message));
 const url="https://localhost:18443/",button=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const idle=async()=>await p.waitForFunction(()=>!busy&&!foregroundCheck&&!foregroundGate&&!pending);
 const title=async label=>{await p.getByRole("heading",{name:label,exact:true}).waitFor();await p.waitForFunction(()=>document.querySelector("#app")&&!document.querySelector(".skeleton")&&!document.querySelector("#app").hidden);await idle()};
 const nav=async name=>{await idle();if(await button("Открыть меню").isVisible()){await button("Открыть меню").click();const drawer=p.getByRole("dialog",{name:"Меню"});await drawer.waitFor();await button(name,drawer).click()}else await button(name,p.locator(".mini-side")).click()};
 const login=async(name,password)=>{await p.goto(url);await p.getByLabel("Логин").fill(name);await p.getByLabel("Пароль").fill(password);await button("Войти").click();await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await title("Главная")};
 const layout=async()=>{const info=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,bad:[...document.querySelectorAll("button,input,select")].filter(x=>x.offsetWidth&&x.offsetHeight).filter(x=>x.getBoundingClientRect().right>innerWidth+2||x.getBoundingClientRect().left< -2).map(x=>x.getAttribute("aria-label")||x.textContent.trim())}));assert.ok(info.scroll<=info.w+2,JSON.stringify(info));assert.deepEqual(info.bad,[],JSON.stringify(info))};
 const screenSet=async label=>{
  if(!process.env.MINI_INVOICE_SCREENSHOTS)return;
  const before=await p.evaluate(()=>({theme:document.documentElement.dataset.miniTheme,accent:document.documentElement.dataset.miniAccent,size:document.documentElement.dataset.miniSize})),vp=p.viewportSize();
  for(const theme of ["light","dark"])for(const width of [320,390,720,1440]){
   await p.setViewportSize({width,height:844});await p.evaluate(t=>Object.assign(document.documentElement.dataset,{miniTheme:t,miniAccent:"blue",miniSize:"100"}),theme);await layout();
   await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/"+label+"-"+theme+"-"+(process.env.MINI_BROWSER||"chromium")+"-"+width+".png",fullPage:true})
  }
  await p.setViewportSize(vp);await p.evaluate(a=>{Object.assign(document.documentElement.dataset,{miniTheme:a.theme,miniAccent:a.accent,miniSize:a.size})},before)
 };
 const field=(n)=>p.locator('.real-form [name="'+n+'"]');
 const chooseParty=async()=>{await button("Выбрать контрагента").click();const d=p.getByRole("dialog",{name:"Контрагент"});await d.waitFor();await button("ДЕМО УК",d).click();await d.waitFor({state:"detached"})};
 const fillSign=async()=>{for(const [k,v] of Object.entries({seller_position:"Директор",seller_name:"Иванов И.И.",buyer_position:"Директор",buyer_name:"Петров П.П.",seller_authority:"Доверенность 1",buyer_authority:"Устав"}))await field(k).fill(v)};
 let choicesCaptured=false;const chooseNew=async kind=>{await button("Новый документ").click();const d=p.getByRole("dialog",{name:"Новый документ"});await d.waitFor();if(!choicesCaptured){await screenSet("realization-new-choices");choicesCaptured=true}await d.locator("button.real-choice").filter({hasText:kind}).click();await d.waitFor({state:"detached"})};
 const chooseCatalog=async (name,qty,suspend=false)=>{await button("Из номенклатуры").click();const d=p.getByRole("dialog",{name:"Подбор номенклатуры"});await d.waitFor();const r=d.locator(".real-picker-row").filter({hasText:name});await r.waitFor();await r.getByRole("textbox",{name:"Количество "+name,exact:true}).fill(qty);
 if(suspend){
  await p.evaluate(()=>{Object.defineProperty(document,"hidden",{configurable:true,value:true});document.dispatchEvent(new Event("visibilitychange"))});
  await p.waitForFunction(()=>document.querySelector("#app").hidden);
  await p.evaluate(()=>{Object.defineProperty(document,"hidden",{configurable:true,value:false});document.dispatchEvent(new Event("visibilitychange"))});
  await d.waitFor();await r.waitFor();assert.equal(await r.getByRole("textbox",{name:"Количество "+name,exact:true}).inputValue(),qty);
  await p.evaluate(()=>delete document.hidden)
 }
 await button("Добавить",r).click();await d.waitFor({state:"detached"})};
 await login("a","test-demo-password-A1");await nav("Настройки");await title("Настройки");await button("Реквизиты организации").click();await title("Реквизиты");
 await p.locator('input[name="realization_seller_position"]').fill("Директор");await p.locator('input[name="realization_seller_name"]').fill("Иванов И.И.");await p.locator('input[name="realization_seller_authority"]').fill("Доверенность 1");
 const presetResponse=p.waitForResponse(r=>r.request().method()==="POST"&&r.url().endsWith("/profile"));await button("Сохранить").click();assert.equal((await presetResponse).status(),201);await title("Реквизиты");
 await (await button("К настройкам").isVisible()?button("К настройкам"):button("Назад",p.locator(".mini-mobilebar"))).click();await title("Настройки");
 await (await button("К работе").isVisible()?button("К работе"):button("Назад",p.locator(".mini-mobilebar"))).click();await title("Главная");await nav("Реализация");await title("Реализация");
 for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:844});await layout()}
 await p.setViewportSize({width:320,height:844});await p.evaluate(()=>Object.assign(document.documentElement.dataset,{miniTheme:"dark",miniAccent:"blue",miniSize:"125"}));await layout();
 const posts=[];p.on("request",r=>{if(r.method()==="POST"&&r.url().includes("/realizations"))posts.push(r.postDataJSON())});
 await chooseNew("Акт выполненных работ");await title("Новый акт");await layout();
 assert.equal(await field("seller_name").inputValue(),"Иванов И.И.");assert.equal(await field("seller_position").inputValue(),"Директор");assert.equal(await field("buyer_name").inputValue(),"");
 await chooseParty();
 // Historical test of January document for December work, no future issuance.
 await field("date").fill("2026-01-04");await field("event_date").fill("2025-12-31");await field("period_from").fill("2025-12-01");await field("period_to").fill("2025-12-31");await field("location").fill("Демо объект: 4 лифта");await field("contract").fill("Договор ТО");
 await chooseCatalog("ТО 4 лифтов за декабрь","1");await fillSign();await layout();await screenSet("realization-act-form");
 assert.match(await p.locator(".real-form-total").innerText(),/40[\s\u00a0]678,30/);
 await button("Сохранить черновик").click();await title("Реализация");await p.locator(".real-row").first().waitFor();
 assert.equal(posts[0].document.invoice,null);assert.equal(posts[0].document.period_from,"2025-12-01");assert.equal(posts[0].document.lines[0].price,4067830);
 await p.locator(".real-row").first().click();await title("Акт · без номера");p.once("dialog",d=>d.accept());await button("Подготовить документ").click();await title("Реализация");
 await button("Открыть Акт № 1").click();await title("Акт № 1");assert.match(await p.locator("main").innerText(),/Доверенность 1/);
 const dl=p.waitForEvent("download");await button("Скачать PDF проекта").click();assert.match((await dl).suggestedFilename(),/realization-preview-1.pdf/);
 await button("Назад").click();await title("Реализация");
 await chooseNew("УПД");await title("Новый УПД-2");await chooseParty();await chooseCatalog("Трос","0,23",true);
 p.once("dialog",d=>d.accept());await button("Грузоотправитель — продавец").click();await idle();assert.equal(await field("consignor").inputValue(),"A");
 p.once("dialog",d=>d.accept());await button("Грузополучатель — покупатель").click();await idle();assert.equal(await field("consignee").inputValue(),"ДЕМО УК");assert.equal(await field("received_date").inputValue(),"");assert.equal(await field("buyer_name").inputValue(),"");await fillSign();
 await field("contract").fill("Договор поставки");
 for(const [key,value] of Object.entries({consignor:"Отправитель",consignor_address:"Адрес 1",consignee:"Получатель",consignee_address:"Адрес 2",seller_responsible_position:"Директор",seller_responsible_name:"Иванов И.И.",buyer_responsible_position:"Директор",buyer_responsible_name:"Петров П.П."}))await field(key).fill(value);
 await layout();assert.match(await p.locator(".real-form-total").innerText(),/908,50/);await screenSet("realization-upd-form");
 // Keep exact idempotency key and payload when server response is lost.
 let intercepted=false,firstKey,secondKey;await p.route("**/realizations",async route=>{if(route.request().method()==="POST"&&!intercepted){intercepted=true;firstKey=route.request().headers()["idempotency-key"];const r=await route.fetch();assert.equal(r.status(),201);await route.abort()}else{if(route.request().method()==="POST")secondKey=route.request().headers()["idempotency-key"];await route.continue()}});
 await button("Сохранить черновик").click();await p.getByRole("heading",{name:"Результат операции неизвестен"}).waitFor();
 await button("Повторить тот же запрос").click();await title("Реализация");assert.equal(firstKey,secondKey);
 await button("УПД",p.locator(".real-tabs")).click();await title("Реализация");assert.equal(await p.locator(".real-row").count(),1);
 await p.locator(".real-row").click();await title("УПД · без номера");p.once("dialog",d=>d.accept());await button("Подготовить документ").click();await title("Реализация");
 await button("Открыть УПД № 1").click();await title("УПД № 1");assert.match(await p.locator("main").innerText(),/не подписан/i);
 await button("Назад").click();await title("Реализация");await button("Все",p.locator(".real-tabs")).click();await title("Реализация");await p.locator(".real-row").nth(1).waitFor();await screenSet("realization-list");
 await chooseNew("Акт выполненных работ");await title("Новый акт");await button("Из счёта").click();const inv=p.getByRole("dialog",{name:"Выбор полного счёта"});await inv.waitFor();
 await inv.locator(".record-row").filter({hasText:"Счёт № 11 · ДЕМО УК"}).waitFor();
 await inv.locator(".record-row").filter({hasText:"Счёт № 12 · ДЕМО УК"}).waitFor();
 const invoiceMonth=inv.getByLabel("Месяц счёта (пусто — все месяцы)",{exact:true});await invoiceMonth.fill("2025-12");assert.equal(await invoiceMonth.inputValue(),"2025-12");const monthResponse=p.waitForResponse(r=>r.request().method()==="GET"&&r.url().includes("/invoices?")&&new URL(r.url()).searchParams.get("month")==="2025-12");await button("Найти",inv).click();const filtered=await monthResponse;assert.equal(filtered.status(),200);assert.deepEqual((await filtered.json()).rows.map(r=>r.number),[11]);
 await inv.locator(".record-row").filter({hasText:"Счёт № 11 · ДЕМО УК"}).waitFor();assert.equal(await inv.locator(".record-row").filter({hasText:"Счёт № 12 · ДЕМО УК"}).count(),0);
 p.once("dialog",d=>d.accept());await inv.locator(".record-row").filter({hasText:"Счёт № 11 · ДЕМО УК"}).click();await inv.waitFor({state:"detached"});
 await p.getByText("Связан полный счёт № 11",{exact:false}).waitFor();assert.equal(await field("qty").getAttribute("readonly"),"");await button("Отвязать счёт").click();assert.equal(await field("qty").getAttribute("readonly"),null);
 // Navigate away from dirty form deliberately; viewer sees no creation or prepare controls.
 p.once("dialog",d=>d.accept());await button("Назад").click();await title("Реализация");
 // Prepare both paper forms, including a direct draft with genuinely unknown recipient.
 await button("Открыть Акт № 1").click();await title("Акт № 1");p.once("dialog",d=>d.accept());let paperResponse=p.waitForResponse(r=>r.request().method()==="POST"&&r.url().endsWith("/realizations/paper"));await button("Подготовить печатную форму").click();assert.equal((await paperResponse).status(),201);await title("Реализация");
 await button("Открыть Акт № 1").click();await title("Акт № 1");let paperDownload=p.waitForEvent("download");await button("Скачать форму для подписи").click();assert.match((await paperDownload).suggestedFilename(),/realization-paper-act-2026-1.pdf/);await button("Назад").click();await title("Реализация");
 await chooseNew("УПД");await title("Новый УПД-2");await chooseParty();await chooseCatalog("Трос","0,23");await field("contract").fill("Договор поставки");await field("seller_position").fill("Директор");await field("seller_name").fill("Иванов И.И.");
 for(const [key,value] of Object.entries({consignor:"Отправитель",consignor_address:"Адрес 1",consignee:"Получатель",consignee_address:"Адрес 2",seller_responsible_position:"Директор",seller_responsible_name:"Иванов И.И."}))await field(key).fill(value);
 for(const key of ["buyer_position","buyer_name","buyer_responsible_position","buyer_responsible_name"])assert.equal(await field(key).inputValue(),"");
 await button("Сохранить черновик").click();await title("Реализация");await button("УПД",p.locator(".real-tabs")).click();await title("Реализация");await p.locator(".real-row").filter({hasText:"без номера"}).click();await title("УПД · без номера");p.once("dialog",d=>d.accept());paperResponse=p.waitForResponse(r=>r.request().method()==="POST"&&r.url().endsWith("/realizations/paper"));await button("Подготовить печатную форму").click();assert.equal((await paperResponse).status(),201);await title("Реализация");
 await button("Открыть УПД № 2").click();await title("УПД № 2");paperDownload=p.waitForEvent("download");await button("Скачать форму для подписи").click();const downloaded=await paperDownload;assert.match(downloaded.suggestedFilename(),/realization-paper-upd2-/);const raw=await require("node:fs/promises").readFile(await downloaded.path());assert.equal(raw.subarray(0,4).toString(),"%PDF");await button("Назад").click();await title("Реализация");
 // List deletion is separate from row opening; prepared documents have no delete affordance.
 await button("Все",p.locator(".real-tabs")).click();await title("Реализация");
 await chooseNew("Акт выполненных работ");await title("Новый акт");await chooseParty();await chooseCatalog("ТО 4 лифтов за декабрь","1");await field("number").fill("97");await button("Сохранить черновик").click();await title("Реализация");
 const remove=button("Удалить Акт № 97");await remove.waitFor();
 for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:844});await layout();assert.equal(await remove.isVisible(),true)}
 await p.setViewportSize({width:320,height:844});p.once("dialog",d=>{assert.match(d.message(),/ДЕМО УК/);return d.dismiss()});await remove.click();assert.equal(await remove.count(),1);
 p.once("dialog",d=>d.accept());await remove.click();await title("Реализация");await remove.waitFor({state:"detached"});
 assert.equal(await button("Удалить Акт № 1").count(),0);
 // Direct invoice-card entry: exact transfer, no autosave, explicit classification,
 // safe recovery when a response was lost and a new application instance opens.
 const directInvoice=async (month,n)=>{
  await nav("Счета");await title("Счета");await button("Фильтры").click();
  const filters=p.getByRole("dialog",{name:"Фильтры"});await filters.getByLabel("Месяц").fill(month);await button("Применить",filters).click();await filters.waitFor({state:"detached"});
  await button("Открыть счёт № "+n).click();await title("Счёт № "+n);
 };
 const direct=async ()=>{
  await button("Действия со счётом").click();
  const actions=p.getByRole("dialog",{name:"Действия со счётом"});await button("Создать на основании",actions).click()
 };
 await directInvoice("2025-12",11);
 const beforePosts=posts.length;await direct();
 let directChooser=p.getByRole("dialog",{name:"Создать на основании"});await directChooser.waitFor();
 p.once("dialog",d=>d.dismiss());await directChooser.locator("button.real-choice").filter({hasText:"Акт выполненных работ"}).click();
 assert.equal(await directChooser.isVisible(),true);assert.equal(posts.length,beforePosts);
 p.once("dialog",d=>d.accept());await directChooser.locator("button.real-choice").filter({hasText:"Акт выполненных работ"}).click();await title("Новый акт");
 assert.equal(await field("contract").inputValue(),"Договор 11");assert.equal(await field("qty").inputValue(),"1");assert.equal(await field("price").inputValue(),"40678.3");assert.equal(await field("qty").getAttribute("readonly"),"");assert.equal(posts.length,beforePosts);
 const movements=[];p.on("request",r=>{if(r.method()==="POST"&&r.url().includes("/movements"))movements.push(r)});
 let directLost=false;
 await p.route("**/realizations",async route=>{if(route.request().method()==="POST"&&!directLost){directLost=true;const res=await route.fetch();assert.equal(res.status(),201);await route.abort()}else await route.continue()});
 await button("Сохранить черновик").click();await p.getByRole("heading",{name:"Результат операции неизвестен"}).waitFor();
 const directDocument=posts.at(-1).document;assert.equal(directDocument.contract,"Договор 11");assert.equal(directDocument.lines[0].kind,"service");assert.equal(directDocument.lines[0].price,4067830);
 await p.unroute("**/realizations");await p.reload();
 await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await title("Главная");
 await directInvoice("2025-12",11);await direct();await title("Акт · без номера");
 assert.match(await p.locator("main").innerText(),/Связан счёт/);assert.equal(posts.length,beforePosts+1);assert.equal(await button("Редактировать").count(),1);
 await button("Назад").click();await title("Реализация");
 await directInvoice("2026-02",13);await direct();directChooser=p.getByRole("dialog",{name:"Создать на основании"});
 await directChooser.locator("button.real-choice").filter({hasText:"УПД"}).click();await title("Новый УПД-2");
 assert.equal(await field("qty").inputValue(),"0.23");assert.equal(await field("price").inputValue(),"3950");assert.equal(await field("kind").inputValue(),"");
 const invalidKind=field("kind");assert.equal(await invalidKind.evaluate(e=>e.required&&e.validity.valueMissing),true);await invalidKind.evaluate(e=>e.addEventListener("invalid",()=>e.dataset.browserInvalid="1",{once:true}));await button("Сохранить черновик").click();await p.waitForFunction(()=>document.querySelector('select[name="kind"]')?.dataset.browserInvalid==="1");await title("Новый УПД-2");assert.equal(posts.length,beforePosts+1);
 await field("kind").selectOption("goods");await button("Сохранить черновик").click();await title("Реализация");
 assert.equal(posts.at(-1).document.lines[0].qty,230);assert.equal(posts.at(-1).document.lines[0].kind,"goods");
 assert.equal(movements.length,0);await directInvoice("2026-02",13);await direct();await title("УПД · без номера");assert.equal(posts.length,beforePosts+2);
 await button("Назад").click();await title("Реализация");
 await button("Открыть меню").click();await button("Настройки",p.getByRole("dialog",{name:"Меню"})).click();await title("Настройки");await button("Выйти из аккаунта").click();await button("Войти").waitFor();await login("viewer","test-demo-password-V3");await nav("Реализация");await title("Реализация");assert.equal(await button("Новый документ").count(),0);await button("Открыть УПД № 1").click();await title("УПД № 1");assert.equal(await button("Подготовить документ").count(),0);assert.equal(await button("Редактировать").count(),0);
 await button("Назад").click();await title("Реализация");
 await directInvoice("2026-02",13);assert.equal(await button("Действия со счётом").count(),0);
 await button("Назад").click();await title("Счета");
 await nav("Реализация");await title("Реализация");const revoke=await ctx.request.post(url+"__mini_test__/revoke-viewer");assert.equal(revoke.status(),200);assert.equal(await revoke.text(),"REVOKED");const denied=p.waitForResponse(r=>r.request().method()==="GET"&&/\/realizations\/[0-9a-f-]{36}$/.test(r.url())&&r.status()===404);await button("Открыть УПД № 1").click();assert.equal((await (await denied).json()).error,"not_found");await p.getByText("Доступ или данные изменились. Обновите список.").waitFor();assert.equal(await p.locator(".real-row").count(),0);
 assert.deepEqual(errors,[]);
 console.log("REALIZATION_BROWSER_OK");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
