const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium;
const options={headless:true};if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
if(engine===chromium)options.args=["--no-sandbox"];
(async()=>{const browser=await engine.launch(options);
try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844},acceptDownloads:true});
 const p=await ctx.newPage(),errors=[];let phase="startup";p.on("pageerror",e=>{errors.push(e.message);console.error("PAGE_ERROR",phase,e.message,e.stack)});p.on("requestfailed",r=>{if(r.url().includes("/api/v1/session"))console.error("SESSION_NET_FAILED",phase,r.failure()?.errorText)})
 const url="https://localhost:18443/",button=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const guard=async label=>{await p.getByRole("heading",{name:label,exact:true}).waitFor();await p.waitForFunction(()=>document.querySelector("#app")&&!document.querySelector(".skeleton")&&!document.querySelector("#app").hidden)};
 const layout=async()=>{const metrics=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,buttons:[...document.querySelectorAll("button")].filter(x=>x.offsetWidth&&x.offsetHeight).filter(x=>x.getBoundingClientRect().right>innerWidth+1||x.getBoundingClientRect().left< -1).map(x=>x.textContent.trim())}));if(metrics.scroll>metrics.w+1){const overflow=await p.evaluate(()=>Array.from(document.querySelectorAll("body *")).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0).map(e=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);return {tag:e.tagName,cls:typeof e.className==="string"?e.className:"",name:e.getAttribute("name"),left:Math.round(r.left),right:Math.round(r.right),width:Math.round(r.width),scroll:e.scrollWidth,client:e.clientWidth,tracks:c.gridTemplateColumns,min:c.minWidth,max:c.maxWidth,open:e.tagName==="DETAILS"?e.open:undefined}}).filter(x=>x.right>innerWidth+1||x.left< -1||x.scroll>x.client+1).slice(0,50));console.error("LAYOUT_OVERFLOW",JSON.stringify(overflow));}assert.ok(metrics.scroll<=metrics.w+1,JSON.stringify(metrics));assert.deepEqual(metrics.buttons,[],JSON.stringify(metrics))};
 // Guard against inherited sticky top covering the whole mobile editor.
 const dockLayout=async()=>{const info=await p.evaluate(()=>{const el=document.querySelector(".invoice-dock");if(!el||innerWidth>760)return null;const r=el.getBoundingClientRect();return {style:getComputedStyle(el).top,top:r.top,bottom:r.bottom,height:r.height,viewport:innerHeight}});if(info){assert.ok(info.height<info.viewport*.4&&info.top>info.viewport*.6&&Math.abs(info.bottom-info.viewport)<=2,JSON.stringify(info))}};
 const screenSet=async label=>{
  if(!process.env.MINI_INVOICE_SCREENSHOTS)return;
  const before=await p.evaluate(()=>({theme:document.documentElement.dataset.miniTheme,accent:document.documentElement.dataset.miniAccent,size:document.documentElement.dataset.miniSize})),vp=p.viewportSize();
  for(const theme of ["light","dark"])for(const width of [320,390,720,1440]){
   await p.setViewportSize({width,height:844});await p.evaluate(t=>Object.assign(document.documentElement.dataset,{miniTheme:t,miniAccent:"blue",miniSize:"100"}),theme);await layout();
   await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/"+label+"-"+theme+"-"+(process.env.MINI_BROWSER||"chromium")+"-"+width+".png",fullPage:true})
  }
  await p.setViewportSize(vp);await p.evaluate(a=>{Object.assign(document.documentElement.dataset,{miniTheme:a.theme,miniAccent:a.accent,miniSize:a.size})},before)
 };
 const nav=async name=>{if(await button("Открыть меню").isVisible()){await button("Открыть меню").click();const drawer=p.getByRole("dialog",{name:"Меню"});await drawer.waitFor();await button(name,drawer).click()}else await button(name,p.locator(".mini-side")).click()};
 const login=async (name,password)=>{await p.goto(url);await p.getByLabel("Логин").fill(name);await p.getByLabel("Пароль").fill(password);await button("Войти").click();await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await guard("Главная")};
 await login("a","test-demo-password-A1");await layout();
 await require("./header-overlap-check.cjs")(p,nav,guard);await layout();
 for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:844});await layout();assert.equal(await p.locator(".work-metric").count(),0);
  assert.deepEqual(await p.locator(".jr-tabs button[aria-pressed]").allTextContents(),["Счета","Акты","УПД"]);
  assert.ok(await p.locator(".jr-filters").isVisible()&&await p.locator(".jr-chips").isVisible());
  assert.equal(await button("Новый счёт").count(),1)}
 const menuNames=async root=>await root.getByRole("navigation",{name:"Документы"}).getByRole("button").allTextContents();
 const desktopMenu=await menuNames(p.locator(".mini-side"));
 const approvedMenu=["Главная","Счета","Реализация","Банк и выписки","Акты сверки","Контрагенты","Номенклатура"];
 assert.deepEqual(desktopMenu,approvedMenu);
 assert.equal(await button("Настройки",p.locator(".mini-side")).count(),1);
 if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/home-"+(process.env.MINI_BROWSER||"chromium")+"-1440.png"});
 await p.setViewportSize({width:320,height:780});await button("Открыть меню").click();await layout();const mobileDrawer=p.getByRole("dialog",{name:"Меню"});assert.deepEqual(await menuNames(mobileDrawer),approvedMenu);assert.equal(await button("Настройки",mobileDrawer).count(),1);await p.keyboard.press("Escape");await p.getByRole("dialog",{name:"Меню"}).waitFor({state:"detached"});assert.equal(await p.getByRole("dialog",{name:"Меню"}).count(),0);
 await nav("Контрагенты");await guard("Контрагенты");await button("Добавить контрагента").click();
 const buyer="Тестовый покупатель с очень длинным названием русской организации без сокращений";
 await p.getByLabel("Название",{exact:true}).fill(buyer);await button("Сохранить").click();await p.getByText("Сохранено",{exact:true}).waitFor();await p.getByText(buyer,{exact:true}).waitFor();await layout();
 await nav("Счета");await guard("Счета");await button("Новый счёт").click();await guard("Новый счёт");
 for(const h of ["Реквизиты счёта","Товары и услуги","Условия оплаты"])assert.ok(await p.getByRole("heading",{name:h,exact:true}).isVisible());assert.equal(await p.locator(".invoice-editor-tabs").count(),0);assert.match(await p.locator(".mini-mobilebar.invoice-mobile-header").innerText(),/Новый счёт/);assert.doesNotMatch(await p.locator(".mini-mobilebar.invoice-mobile-header").innerText(),/Черновик/);if(await p.evaluate(()=>orgDemo===true))assert.match(await p.locator(".mini-mobilebar.invoice-mobile-header .mobile-brand span").textContent(),/^ДЕМО · /);assert.ok(await p.locator("select[name=vat]").isVisible() && await p.locator("input[name=due]").isVisible());
 // The selected alpha is actual computed panel background in both themes and
 // all invoice viewport sizes; keep the bottom action dock and input text solid.
 await p.evaluate(async()=>{window.__testGlassPrefs={theme:document.documentElement.dataset.miniTheme,opacity:document.documentElement.dataset.miniOpacity}});
 const previousViewport=p.viewportSize();
 try{
  for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:844});
   for(const theme of ['light','dark'])for(const opacity of [55,60,65,70,75,80,85,100]){
    await p.evaluate(({theme,opacity})=>{document.documentElement.dataset.miniTheme=theme;document.documentElement.dataset.miniOpacity=String(opacity);window.scrollTo(0,0)},{theme,opacity});
    if(width<=760)await p.waitForFunction(()=>document.querySelector('.invoice-mobile-header')?.hasAttribute('data-mini-at-top'));
    const rendered=await p.evaluate(()=>{
     const alpha=c=>{const values=c.match(/[\d.]+/g).map(Number);return values.length===4?values[3]:1};
     const panels=[...document.querySelectorAll('.strict-invoice .invoice-editor-panel')];const h=document.querySelector('.invoice-mobile-header');if(h?.offsetHeight)panels.push(h);
     return {panels:panels.map(n=>[n.className,alpha(getComputedStyle(n).backgroundColor),Number(getComputedStyle(n).opacity)]),dock:alpha(getComputedStyle(document.querySelector('.invoice-dock')).backgroundColor),field:Number(getComputedStyle(document.querySelector('input[name=date]')).opacity)};
    });
    assert.ok(rendered.panels.every(([,a,o])=>Math.abs(a-opacity/100)<.01&&o===1),JSON.stringify({width,theme,opacity,rendered}));assert.equal(rendered.dock,1);assert.equal(rendered.field,1);await layout();
   }
  }
 }finally{await p.setViewportSize(previousViewport);await p.evaluate(()=>{const old=window.__testGlassPrefs;for(const [k,v] of Object.entries(old)){const attr=k==='theme'?'miniTheme':'miniOpacity';if(v)document.documentElement.dataset[attr]=v;else delete document.documentElement.dataset[attr]}delete window.__testGlassPrefs;});}
 const party=p.locator('select[name="party"]');
 assert.equal(await party.count(),1);
 assert.equal(await party.evaluate(n=>Array.from(n.labels||[]).some(l=>Array.from(l.childNodes).some(t=>t.nodeType===3&&t.textContent.trim()==="Контрагент"))),true);
 await party.selectOption({label:buyer});assert.equal(await party.evaluate(n=>n.selectedOptions[0].textContent),buyer);assert.ok(await party.inputValue());await layout();
 await layout();
 await p.getByLabel("Номер (пусто — автоматически)",{exact:true}).fill("1");await layout();
 await button("Добавить позицию").click();const edit=p.getByRole("dialog",{name:"Новая позиция"});await edit.waitFor();await p.getByLabel("Позиция",{exact:true}).fill("Работа по монтажу и пусконаладке с очень длинным названием для проверки переноса строки");await layout();
 await p.getByLabel("Цена, ₽",{exact:true}).fill("1234.56");await layout();if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/line-"+(process.env.MINI_BROWSER||"chromium")+".png"});await button("Готово",edit).click();await edit.waitFor({state:"detached"});await layout();
 for(const width of [390,1440,320]){await p.setViewportSize({width,height:844});await layout();await dockLayout();if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/invoice-"+(process.env.MINI_BROWSER||"chromium")+"-"+width+".png"})}
 await screenSet("invoice-editor");
 const approvedAppearance=await p.evaluate(()=>({theme:document.documentElement.dataset.miniTheme,accent:document.documentElement.dataset.miniAccent,size:document.documentElement.dataset.miniSize}));
 for(const theme of ["light","dark"])for(const size of ["100","125"])for(const width of [320,390,720,1440]){
  await p.setViewportSize({width,height:width>=720?900:width===320?780:844});await p.evaluate(({theme,size})=>Object.assign(document.documentElement.dataset,{miniTheme:theme,miniAccent:"blue",miniSize:size}),{theme,size});await layout();
  const heading=p.getByRole("heading",{name:"Новый счёт",exact:true});assert.equal(await heading.count(),1);assert.ok(await heading.isVisible());const headingBox=await heading.boundingBox();assert.ok(headingBox&&headingBox.width>=60&&headingBox.height>=16,JSON.stringify(headingBox));
  const panels=await p.locator('.invoice-editor-panel').evaluateAll(nodes=>nodes.map(n=>{const b=n.getBoundingClientRect();return {top:b.top,bottom:b.bottom,border:parseFloat(getComputedStyle(n).borderTopWidth),background:getComputedStyle(n).backgroundColor,heading:getComputedStyle(n.querySelector('.invoice-panel-heading')).backgroundColor}}));
  assert.equal(panels.length,3);assert.ok(panels.every((n,i)=>n.border>=1&&n.background!==n.heading&&(i===0||n.top>=panels[i-1].bottom+6)),JSON.stringify(panels));
  const dateGeo=await p.evaluate(()=>{const box=name=>document.querySelector('.strict-invoice [name="'+name+'"]').getBoundingClientRect().toJSON();return {num:box('number'),date:box('date'),due:box('due'),vat:box('vat')}});assert.ok(dateGeo.vat.top>=dateGeo.due.bottom+3&&dateGeo.due.top>=dateGeo.date.bottom+3,JSON.stringify(dateGeo));
  if(size==="125"&&width<=360){const {num:a,date:b}=dateGeo;assert.ok(Math.abs(a.x-b.x)<=1&&b.top>=a.bottom+3&&Math.abs(a.width-b.width)<=1&&a.width>=220&&b.width>=220,JSON.stringify(dateGeo))}else{assert.ok(dateGeo.date.left>=dateGeo.num.right+3,JSON.stringify(dateGeo))}
  await p.locator('input[name=due]').scrollIntoViewIfNeeded();const box=await p.locator('input[name=due]').boundingBox();assert.ok(box&&box.width>0);await p.locator('select[name=vat]').scrollIntoViewIfNeeded();await p.locator('input[name=due]').click({trial:true});await p.locator('select[name=vat]').click({trial:true});
  if(size==="125"&&process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/invoice-editor-"+theme+"-"+(process.env.MINI_BROWSER||"chromium")+"-"+width+"-125.png",fullPage:true});
 }
 await p.evaluate(a=>Object.assign(document.documentElement.dataset,{miniTheme:a.theme,miniAccent:a.accent,miniSize:a.size}),approvedAppearance);
 // CSS-only real-browser checks at both supported color/scale extremes; the appearance suite separately tests persistence.
 const appearance=await p.evaluate(()=>({theme:document.documentElement.dataset.miniTheme,accent:document.documentElement.dataset.miniAccent,size:document.documentElement.dataset.miniSize}));
 await p.setViewportSize({width:390,height:844});await p.evaluate(()=>{Object.assign(document.documentElement.dataset,{miniTheme:"dark",miniAccent:"blue",miniSize:"100"})});await layout();await dockLayout();
 if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/invoice-dark-"+(process.env.MINI_BROWSER||"chromium")+".png"});
 await p.setViewportSize({width:320,height:780});await p.evaluate(()=>{document.documentElement.dataset.miniSize="125"});await layout();
 await p.evaluate(a=>{Object.assign(document.documentElement.dataset,{miniTheme:a.theme,miniAccent:a.accent,miniSize:a.size})},appearance);
 await p.setViewportSize({width:320,height:844});await layout();
 // Dirty back cancellation preserves values.
 p.once("dialog",d=>d.dismiss());await button("Назад").click();assert.equal(await p.locator(".invoice-line input[name^=price]").inputValue(),"1234.56");
 // Reject before commit: visible editor/input retained, retry succeeds after correction.
 let rejected=false;await p.route("**/drafts",async route=>{if(route.request().method()==="POST"&&!rejected){rejected=true;await route.fulfill({status:409,contentType:"application/json",body:JSON.stringify({error:"duplicate_number"})})}else await route.continue()});
 await button("Сохранить черновик").click();await p.getByText("Номер уже занят.",{exact:true}).waitFor();
 assert.equal(await p.locator(".invoice-line input[name^=price]").inputValue(),"1234.56");
 await button("Сохранить черновик").click();await p.getByText("Сохранено",{exact:true}).waitFor();await guard("Счета");
 // Synthetic extra drafts; deletion itself is exercised through actual PWA controls.
 const extraDraft=async number=>{await p.evaluate(async number=>{const baseDraft=snapshot.rows.find(r=>r.data.number===1);await run(()=>write("drafts",{draft:null,invoice:{...baseDraft.data,number}}))},number);await guard("Счета")};
 await extraDraft(99);await layout();
 for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:844});await layout();assert.equal(await button("Удалить черновик № 99").isVisible(),true)}
 await p.setViewportSize({width:320,height:844});p.once("dialog",d=>{assert.match(d.message(),/Черновик № 99/);assert.ok(d.message().includes(buyer));return d.dismiss()});await button("Удалить черновик № 99").click();assert.equal(await button("Открыть черновик № 99").count(),1);
 p.once("dialog",d=>d.accept());await button("Удалить черновик № 99").click();await p.getByText("Черновик удалён",{exact:true}).waitFor();assert.equal(await button("Открыть черновик № 99").count(),0);
 await extraDraft(98);await button("Открыть черновик № 98").click();await guard("Черновик");await p.getByLabel("Номер (пусто — автоматически)",{exact:true}).fill("97");
 p.once("dialog",d=>{assert.match(d.message(),/Черновик № 98/);assert.match(d.message(),/Несохранённые изменения/);return d.accept()});await button("Удалить черновик").click();await p.getByText("Черновик удалён",{exact:true}).waitFor();assert.equal(await button("Открыть черновик № 98").count(),0);
 await button("Открыть черновик № 1").click();await guard("Черновик");await button("Выставить сохранённый черновик").click();await guard("Счета");await screenSet("invoice-list");
 phase="invoice-detail";
 // Test exact authenticated fetch revision mismatch; no stale detail or actions shown.
 const stale="**/invoices/*";
 await p.route(stale,async r=>{if(r.request().method()==="GET"){const res=await r.fetch(),d=await res.json();await r.fulfill({response:res,json:{...d,revision:d.revision+1}})}else await r.continue()});
 await button("Открыть счёт № 1").click();await p.getByText("Данные изменились в другой вкладке. Обновите список перед новой операцией.",{exact:true}).waitFor();assert.equal(await p.getByRole("heading",{name:"Счёт № 1",exact:true}).count(),0);
 await p.unroute(stale);
 await button("Открыть счёт № 1").click();await guard("Счёт № 1");await layout();
 for(const width of [320,390,720,1440]){
   await p.setViewportSize({width,height:844});await layout();
   assert.equal(await p.locator(".invoice-master-pane").isVisible(),width>=600);
   assert.equal(await p.locator(".invoice-detail-pane").isVisible(),true);
   assert.equal(await button("Закрыть счёт").isVisible(),width>=600);if(width<600)assert.equal(await button("Назад",p.locator(".mini-mobilebar")).isVisible(),true);
   assert.equal(await p.getByRole("button",{name:"Записать оплату",exact:true}).count(),1);
   assert.equal(await p.getByRole("button",{name:"Скачать PDF",exact:true}).count(),1);
   assert.equal(await p.locator(".doc-row.selected[aria-current=true]").count(),1);
   if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/master-detail-"+(process.env.MINI_BROWSER||"chromium")+"-"+width+".png"});
 }
 await screenSet("invoice-master-detail");
 // Same-row reselection and later stale revision: one detail, no stale payable controls.
 await p.setViewportSize({width:1440,height:844});await button("Открыть счёт № 1",p.locator(".invoice-master-pane")).click();await guard("Счёт № 1");
 assert.equal(await p.locator(".invoice-detail-pane").count(),1);
 await p.route(stale,async r=>{const res=await r.fetch(),d=await res.json();await r.fulfill({response:res,json:{...d,revision:d.revision+1}})});
 await button("Открыть счёт № 1",p.locator(".invoice-master-pane")).click();await p.getByText("Счёт больше не актуален. Обновите список.",{exact:true}).waitFor();assert.equal(await p.locator(".invoice-detail-pane").count(),0);assert.equal(await button("Записать оплату").count(),0);
 await p.unroute(stale);await button("Обновить список").click();await guard("Счета");
 // Real server status filters, overdue included in open and unpaid excluded from paid.
 await button("К оплате",p.locator(".work-invoice-tabs")).click();await p.locator(".work-invoice-tabs button[aria-pressed=true]").filter({hasText:"К оплате"}).waitFor();await button("Открыть счёт № 1").waitFor();
 await button("Оплачены",p.locator(".work-invoice-tabs")).click();await p.locator(".work-invoice-tabs button[aria-pressed=true]").filter({hasText:"Оплачены"}).waitFor();assert.equal(await button("Открыть счёт № 1").count(),0);
 await button("Все",p.locator(".work-invoice-tabs")).click();await button("Открыть счёт № 1").click();await guard("Счёт № 1");
 await p.setViewportSize({width:720,height:844});await p.evaluate(()=>{Object.assign(document.documentElement.dataset,{miniTheme:"dark",miniAccent:"blue",miniSize:"125"})});await layout();
 await p.setViewportSize({width:320,height:844});await layout();
 await p.evaluate(a=>{Object.assign(document.documentElement.dataset,{miniTheme:a.theme,miniAccent:a.accent,miniSize:a.size})},appearance);
 await button("Действия со счётом").click();await layout();await p.keyboard.press("Escape");
 await button("Записать оплату").click();await p.getByLabel("Сумма, ₽").fill("300");await p.getByLabel("Номер документа / назначение").fill("demo-payment");
 let intercepted=false,firstKey,secondKey;
 await p.route("**/movements",async route=>{if(!intercepted){intercepted=true;firstKey=route.request().headers()["idempotency-key"];const res=await route.fetch();assert.equal(res.status(),201);await route.abort()}else{secondKey=route.request().headers()["idempotency-key"];await route.continue()}});
 await button("Сохранить").click();await p.getByRole("heading",{name:"Результат операции неизвестен"}).waitFor();
 await button("Повторить тот же запрос").click();await guard("Счета");assert.equal(firstKey,secondKey);
 await button("Открыть счёт № 1").click();await guard("Счёт № 1");assert.match(await p.locator("main").innerText(),/934,56/);
 const dl=p.waitForEvent("download");await button("Скачать PDF").click();assert.match((await dl).suggestedFilename(),/invoice-1.pdf/);
 await button("Назад").click();await guard("Счета");await nav("Контрагенты");await guard("Контрагенты");
 await p.getByRole("button",{name:buyer,exact:true}).click();await button("Сверка").click();await button("Показать").click();
 await p.getByText("demo-payment",{exact:false}).waitFor();const act=p.waitForEvent("download");await button("Скачать акт PDF").click();assert.equal((await act).suggestedFilename(),"statement.pdf");
 assert.equal(await p.evaluate(()=>localStorage.length),0);assert.equal(await p.evaluate(()=>sessionStorage.length),0);
 await button("Назад",p.locator(".mini-mobilebar")).click();await guard("Контрагенты");
 await nav("Акты сверки");await guard("Акты сверки");await button("Создать акт сверки").waitFor();await layout();
 let actPosts=0;const trackActs=r=>{if(r.method()==="POST"&&new URL(r.url()).pathname.endsWith("/statement-documents"))actPosts++};p.on("request",trackActs);
 await button("Создать акт сверки").click();const chooseActBuyer=p.getByRole("dialog",{name:"Контрагент"});await chooseActBuyer.waitFor();
 await chooseActBuyer.getByRole("button",{name:buyer,exact:true}).waitFor();await p.keyboard.press("Escape");await chooseActBuyer.waitFor({state:"detached"});assert.equal(actPosts,0);
 await button("Создать акт сверки").click();await chooseActBuyer.waitFor();await chooseActBuyer.getByRole("button",{name:buyer,exact:true}).click();await guard("Сверка · "+buyer);assert.equal(actPosts,0);
 await button("Показать").click();await button("Сохранить акт").waitFor();assert.equal(actPosts,0);
 await button("Сохранить акт").click();await guard("Сохранить акт сверки");assert.equal(actPosts,0);
 await button("Сохранить").click();await guard("Акты сверки");await p.locator(".record-row").filter({hasText:buyer}).waitFor();assert.equal(actPosts,1);p.off("request",trackActs);
 await nav("Главная");await guard("Главная");await screenSet("dashboard-filled");
 await button("Открыть меню").click();await button("Настройки",p.getByRole("dialog",{name:"Меню"})).click();await guard("Настройки");await button("Выйти из аккаунта").click();await button("Войти").waitFor();
 assert.equal(await p.getByText(buyer,{exact:true}).count(),0);
 await login("viewer","test-demo-password-V3");assert.equal(await button("Новый счёт").count(),0);await nav("Счета");await guard("Счета");await button("Открыть счёт № 1").click();await guard("Счёт № 1");
 for(const width of [390,720,1440]){await p.setViewportSize({width,height:844});await layout();assert.equal(await button("Записать оплату").count(),0);assert.equal(await button("Новый счёт").count(),0);assert.equal(await button("Действия со счётом").count(),0);assert.equal(await button("Скачать PDF").count(),1)}
 await nav("Акты сверки");await guard("Акты сверки");assert.equal(await button("Создать акт сверки").count(),0);await p.locator(".record-row").filter({hasText:buyer}).click();await button("Скачать PDF акта").waitFor();assert.equal(await button("Исправить акт").count(),0);await nav("Счета");await guard("Счета");await button("Открыть счёт № 1").click();await guard("Счёт № 1");
 phase="foreground-revoke";
 // Real membership revocation on disposable loopback fixture. Browser routing
 // cannot reliably intercept same-origin session GET in WebKit. Do not fake the
 // access result; mutate only the isolated fixture and verify the actual API.
 if(process.env.GITHUB_ACTIONS==="true"){
   assert.equal(process.env.RUNNER_ENVIRONMENT,"github-hosted");
   const db=process.env.MINI_TEST_BROWSER_DB;assert.ok(db,"Exact synthetic test database path required");
   const script=[
    "import os,sqlite3,sys,pathlib",
    "p=pathlib.Path(sys.argv[1]).resolve()",
    "assert p.is_file() and p.suffix=='.sqlite3'",
    "assert p.name in ('chromium.sqlite3','webkit.sqlite3','browser-chromium-test_web_browser.sqlite3','browser-webkit-test_web_browser.sqlite3')",
    "assert str(p).startswith('/tmp/') or str(p).startswith(os.environ['RUNNER_TEMP']+'/')",
    "c=sqlite3.connect(p,timeout=10)",
    "c.execute('BEGIN IMMEDIATE')",
    "assert {r[0] for r in c.execute('SELECT username FROM auth_user')}=={'a','b','viewer'}",
    "assert {r[0] for r in c.execute('SELECT name FROM ledger_organization')}=={'A','B'}",
    "ids=list(c.execute(\"SELECT m.id FROM ledger_membership m JOIN auth_user u ON u.id=m.user_id JOIN ledger_organization o ON o.id=m.organization_id WHERE u.username='viewer' AND o.name='A' AND m.role='viewer'\"))",
    "assert len(ids)==1",
    "assert c.execute('DELETE FROM ledger_membership WHERE id=?',(ids[0][0],)).rowcount==1",
    "c.commit()"
   ].join("\n");
   const ses=await p.evaluate(async()=>{const r=await fetch("/api/v1/session",{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}});return r.json()});
   assert.equal(ses.authenticated,true);assert.ok(ses.organizations.some(x=>x.role==="viewer"));
   await p.evaluate(()=>{Object.defineProperty(document,"hidden",{configurable:true,value:true});document.dispatchEvent(new Event("visibilitychange"))});
   assert.equal(await p.locator("#app").isVisible(),false);
   require("node:child_process").execFileSync("python",["-c",script,db]);
   const revoked=await p.evaluate(async()=>{const r=await fetch("/api/v1/session",{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}});return r.json()});
   assert.equal(revoked.authenticated,true);assert.deepEqual(revoked.organizations,[]);
   await p.evaluate(async()=>{Object.defineProperty(document,"hidden",{configurable:true,value:false});await beginForegroundCheck()});
   try{await p.waitForFunction(()=>!document.querySelector("#app .invoice-detail-pane")&&!document.querySelector("#app").hidden)}catch(e){console.error("FOREGROUND_DIAG",JSON.stringify({state:await p.evaluate(()=>({hidden:document.hidden,appHidden:document.querySelector("#app").hidden,detail:!!document.querySelector("#app .invoice-detail-pane"),gate:!!document.querySelector(".foreground-gate"),notice:document.querySelector("#notice").textContent,body:document.body.innerText.slice(0,600),busy:typeof busy==="undefined"?null:busy,foregroundCheck:typeof foregroundCheck==="undefined"?null:foregroundCheck}))}));throw e}
   assert.equal(await p.locator(".invoice-detail-pane").count(),0);assert.equal(await p.getByText(buyer,{exact:true}).count(),0);
   await p.waitForFunction(()=>!busy&&!foregroundCheck);phase="foreground-reload";
   await p.evaluate(()=>{delete document.hidden}); // restore the browser's real visibility property before navigation
   await p.reload();const selector=p.getByRole("combobox",{name:"Организация"});await selector.waitFor();await p.waitForFunction(()=>!busy&&!foregroundCheck&&!document.querySelector("#app").hidden);
   assert.deepEqual(await selector.locator("option").evaluateAll(nodes=>nodes.map(x=>x.value)),[""]);assert.equal(await p.locator(".invoice-detail-pane").count(),0);
   console.log("REAL_MEMBERSHIP_REVOKE_OK: hidden, actual backend denied, foreground cleared, reload remains denied");
 }else console.log("REAL_MEMBERSHIP_REVOKE_REQUIRES_DISPOSABLE_HOSTED_FIXTURE");
 assert.deepEqual(errors,[]);
 console.log("BROWSER_OK: HTTPS, 320/390/1440, drawer keyboard, long text, dirty/rejected save, draft/issue, payment replay, PDF/statement, logout, viewer");
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
