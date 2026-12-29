const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium;
const options={headless:true};if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
if(engine===chromium)options.args=["--no-sandbox"];
(async()=>{const browser=await engine.launch(options);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844}}),p=await ctx.newPage(),errors=[];
 p.on("pageerror",e=>errors.push(e.message));const button=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const nav=async name=>{await button("Открыть меню").click();await button(name,p.getByRole("dialog",{name:"Меню"})).click()};
 const title=async name=>{await p.getByRole("heading",{name,exact:true}).waitFor();await p.waitForFunction(()=>document.querySelector("#app")&&!document.querySelector(".skeleton")&&!document.querySelector("#app").hidden)};
 await p.goto("https://localhost:18443/healthz");
 await p.goto("https://localhost:18443/");await p.getByLabel("Логин").fill("a");await p.getByLabel("Пароль").fill("test-demo-password-A1");await button("Войти").click();
 await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});await title("Главная");
 await nav("Номенклатура");await title("Номенклатура");
 const item="Монтаж лифта с длинным названием для проверки переноса строки",archived="Монтаж архив";
 async function add(name,code,unit="м",price="1234.56"){
  await button("Добавить позицию").click();
  await p.getByLabel("Название",{exact:true}).fill(name);
  await p.getByLabel("Ед. изм.",{exact:true}).fill(unit);
  await p.getByLabel("Цена, ₽",{exact:true}).fill(price);
  await p.getByLabel("Код",{exact:true}).fill(code);
  await button("Сохранить").click();await button("Добавить позицию").waitFor();await p.getByText(name,{exact:true}).waitFor();
 }
 const kg="Трос для лифта с длинным названием в килограммах",round1="Округление 1",round2="Округление 2",buyer="Покупатель дробных количеств";
 await add(item,"МОН-123");await add(archived,"МОН-архив");await add(kg,"КГ-23","кг","3950");await add(round1,"ОКР-1","шт","1");await add(round2,"ОКР-2","шт","1");
 await p.locator(".record-row").filter({hasText:archived}).click();await button("В архив").click();await button("Добавить позицию").waitFor();await title("Номенклатура");
 await nav("Контрагенты");await title("Контрагенты");await button("Добавить контрагента").click();
 await p.getByLabel("Название",{exact:true}).fill(buyer);await button("Сохранить").click();await p.getByText(buyer,{exact:true}).waitFor();await title("Контрагенты");
 await nav("Счета");await title("Счета");await button("Новый счёт").click();await title("Новый счёт");
 const posts=[];p.on("request",r=>{if(r.method()==="POST")posts.push(r.url())});
 const first=p.locator(".invoice-line").first(),bulk=p.getByRole("dialog",{name:"Подбор номенклатуры"});
 await button("Из номенклатуры").click();await bulk.locator(".bulk-catalog-row").filter({hasText:item}).waitFor();
 assert.equal(await bulk.getByText(archived,{exact:true}).count(),0);
 const splitter=bulk.getByRole("separator",{name:"Высота списка номенклатуры"});
 await splitter.focus();await splitter.press("ArrowUp");assert.equal(await splitter.getAttribute("aria-valuenow"),"65");await splitter.press("ArrowDown");assert.equal(await splitter.getAttribute("aria-valuenow"),"70");
 const bar=await splitter.boundingBox();await p.mouse.move(bar.x+bar.width/2,bar.y+bar.height/2);await p.mouse.down();await p.mouse.move(bar.x+bar.width/2,bar.y-48,{steps:4});await p.mouse.up();assert.ok(Number(await splitter.getAttribute("aria-valuenow"))<70);await splitter.press("Home");assert.equal(await splitter.getAttribute("aria-valuenow"),"25");await splitter.press("End");assert.equal(await splitter.getAttribute("aria-valuenow"),"80");await splitter.press("ArrowUp");await splitter.press("ArrowUp");
 // Actual Chromium touch injection (not synthetic pointer dispatch) exercises
 // pointer capture and touch-action:none on a mobile viewport.
 if(engine===chromium){
  const cdp=await ctx.newCDPSession(p);
  try{
   await cdp.send("Emulation.setTouchEmulationEnabled",{enabled:true,maxTouchPoints:1});
   const box=await splitter.boundingBox(),x=box.x+box.width/2,y=box.y+box.height/2;
   await cdp.send("Input.dispatchTouchEvent",{type:"touchStart",touchPoints:[{x,y}]});
   await cdp.send("Input.dispatchTouchEvent",{type:"touchMove",touchPoints:[{x,y:y+30}]});
   await cdp.send("Input.dispatchTouchEvent",{type:"touchEnd",touchPoints:[]});
   assert.ok(Number(await splitter.getAttribute("aria-valuenow"))>70);
  }finally{await cdp.send("Emulation.setTouchEmulationEnabled",{enabled:false});await cdp.detach()}
  await splitter.press("End");await splitter.press("ArrowUp");await splitter.press("ArrowUp");
 }
 const catalogRegion=bulk.getByRole("region",{name:"Номенклатура",exact:true}),selectedRegion=bulk.getByRole("region",{name:"Выбранные позиции",exact:true});
 assert.equal(await catalogRegion.count(),1);assert.equal(await selectedRegion.count(),1);assert.equal(await catalogRegion.getByRole("heading",{name:"Номенклатура",exact:true}).count(),1);assert.equal(await selectedRegion.getByRole("heading",{name:"Выбранные позиции",exact:true}).count(),1);assert.equal(await bulk.getByRole("button",{name:"Найти",exact:true}).count(),0);
 for(const size of ["100","125"])for(const width of [320,390,720,1440]){
  await p.evaluate(size=>{document.documentElement.dataset.miniSize=size},size);
  await p.setViewportSize({width,height:width>=720?900:width===320?780:844});const metrics=await bulk.evaluate(d=>({w:innerWidth,rect:d.getBoundingClientRect().toJSON(),over:d.scrollWidth>d.clientWidth+1,b:[...d.querySelectorAll("button,input")].map(x=>x.getBoundingClientRect().toJSON())}));
  assert.ok(metrics.rect.left>=0&&metrics.rect.right<=width+1&&!metrics.over,JSON.stringify(metrics));
  assert.ok(metrics.b.every(r=>r.left>=0&&r.right<=width+1),JSON.stringify(metrics));
  const layout=await bulk.evaluate(d=>{const a=d.querySelector(".bulk-catalog-panel"),b=d.querySelector(".bulk-selected-panel"),f=d.querySelector(".bulk-catalog-footer"),scrolls=[d.querySelector(".bulk-catalog-scroll"),d.querySelector(".bulk-selected-results")];return {a:a.getBoundingClientRect().toJSON(),b:b.getBoundingClientRect().toJSON(),f:f.getBoundingClientRect().toJSON(),overflow:scrolls.map(x=>getComputedStyle(x).overflowY)}});
  assert.ok(layout.a.bottom<=layout.b.top+1&&layout.b.bottom<=layout.f.top+1&&layout.a.width===layout.b.width&&layout.f.bottom<=(width>=720?901:width===320?781:845),JSON.stringify(layout));assert.deepEqual(layout.overflow,["auto","auto"]);
  const styling=await bulk.evaluate(d=>[d.querySelector(".bulk-catalog-panel"),d.querySelector(".bulk-selected-panel")].map(n=>({border:parseFloat(getComputedStyle(n).borderTopWidth),radius:parseFloat(getComputedStyle(n).borderTopLeftRadius),bg:getComputedStyle(n).backgroundColor,head:getComputedStyle(n.querySelector("header")).backgroundColor})));assert.ok(styling.every(n=>n.border>=1&&n.radius>0&&n.bg!==n.head),JSON.stringify(styling));
 }
 await p.evaluate(()=>{document.documentElement.dataset.miniSize="100"});await p.setViewportSize({width:390,height:844});
 const search=bulk.getByRole("searchbox",{name:"Поиск по номенклатуре"});
 await search.fill("мОн-123");
 const row=bulk.locator(".bulk-catalog-row").filter({hasText:item});await row.waitFor();
 const position=p.getByRole("dialog",{name:"Добавление позиции"});
 async function openPosition(name){await bulk.getByRole("button",{name:"Добавить "+name,exact:true}).click();await position.waitFor();return position}
 const nativeBack=async()=>{await p.waitForFunction(()=>history.state?.slot==="guard"&&!busy&&!foregroundCheck&&!foregroundGate);await p.evaluate(()=>history.back())};
 // Actual same-document popstate through the opened position and bulk dialogs.
 await openPosition(item);await nativeBack();await position.waitFor({state:"detached"});assert.ok(await bulk.isVisible());
 await nativeBack();await bulk.waitFor({state:"detached"});await title("Новый счёт");assert.equal(posts.length,0);
 await button("Из номенклатуры").click();await bulk.locator(".bulk-catalog-row").filter({hasText:item}).waitFor();await search.fill("мОн-123");await row.waitFor();
 async function selectPosition(name,q,price=null){const d=await openPosition(name);await d.getByRole("textbox",{name:"Количество "+name,exact:true}).fill(q);if(price!==null)await d.getByRole("textbox",{name:"Цена "+name,exact:true}).fill(price);await button("Добавить",d).click();await d.waitFor({state:"detached"})}
 await selectPosition(item,"3","1200,50");
 if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/bulk-"+(process.env.MINI_BROWSER||"chromium")+".png"});
 await bulk.getByRole("button",{name:"Перенести в счёт",exact:true}).click();await bulk.waitFor({state:"detached"});
 assert.equal(await first.locator("input[name^=name]").inputValue(),item);
 assert.equal(await first.locator("input[name^=unit]").inputValue(),"м");
 assert.equal(await first.locator("input[name^=price]").inputValue(),"1200.5");
 assert.equal(await first.locator("input[name^=qty]").inputValue(),"3");
 assert.match(await first.locator(".line-amount").innerText(),/3[\s\u00a0]601,5/);
 assert.equal(posts.length,0);
 // Fractional selection through the real keyboard/input with exact per-row totals.
 await button("Из номенклатуры").click();const kgRow=bulk.locator(".bulk-catalog-row").filter({hasText:kg});await kgRow.waitFor();
 const apply=bulk.getByRole("button",{name:"Перенести в счёт",exact:true});
 const sum=bulk.locator(".bulk-catalog-total .mini-amount");
 await openPosition(kg);
 const qty=position.getByRole("textbox",{name:"Количество "+kg,exact:true}),price=position.getByRole("textbox",{name:"Цена "+kg,exact:true}),amount=position.getByRole("textbox",{name:"Сумма "+kg,exact:true}),addPosition=button("Добавить",position);
 await qty.fill("");assert.equal(await addPosition.isDisabled(),true);
 await qty.pressSequentially("0,23");assert.equal(await qty.inputValue(),"0,23");
 assert.equal(await qty.evaluate(e=>e.selectionStart),4);assert.equal(await amount.inputValue(),"908,5");
 await qty.fill("0.23");assert.equal(await amount.inputValue(),"908,5");
 await price.fill("4000,01");assert.equal(await amount.inputValue(),"920");
 await qty.fill("0,001");assert.equal(await amount.inputValue(),"4");
 await qty.fill("0,0001");assert.equal(await qty.getAttribute("aria-invalid"),"true");assert.equal(await addPosition.isDisabled(),true);
 await price.fill("3950");await qty.fill("0,23");
 // Keyboard shrink/offset are represented by a real smaller browser viewport
 // and controllable VisualViewport events. OS keyboard itself is not emulated.
 const keyboardPageScroll=await p.evaluate(()=>scrollY);
 async function emulateVisibleViewport(height,offsetTop,scale=1){await p.evaluate(({height,offsetTop,scale})=>{const v=window.visualViewport;if(!v)throw Error("VisualViewport required for browser acceptance");for(const [k,value] of Object.entries({height,offsetTop,scale}))Object.defineProperty(v,k,{configurable:true,value});v.dispatchEvent(new Event("resize"));v.dispatchEvent(new Event("scroll"))},{height,offsetTop,scale})}
 async function restoreVisibleViewport(){await p.evaluate(()=>{const v=window.visualViewport;for(const k of ["height","offsetTop","scale"])delete v[k];v.dispatchEvent(new Event("resize"));v.dispatchEvent(new Event("scroll"))})}
 async function checkKeyboardFocus(field,height,offset){
  await field.focus();
  const geo=await field.evaluate(input=>{const d=input.closest("dialog"),a=input.getBoundingClientRect(),b=d.getBoundingClientRect();return {field:a.toJSON(),dialog:b.toJSON(),active:document.activeElement===input,aligned:d.hasAttribute("data-pick-top"),pageScroll:scrollY}});
  assert.ok(geo.aligned&&geo.active&&geo.dialog.top>=offset-1&&geo.dialog.bottom<=offset+height+1,JSON.stringify(geo));
  assert.ok(geo.field.top>=geo.dialog.top-1&&geo.field.bottom<=geo.dialog.bottom+1,JSON.stringify(geo));assert.equal(geo.pageScroll,keyboardPageScroll)
 }
 for(const size of ["100","125"])for(const width of [320,390,720]){
  await p.evaluate(size=>{document.documentElement.dataset.miniSize=size},size);
  await p.setViewportSize({width,height:320});await emulateVisibleViewport(260,24);
  await checkKeyboardFocus(qty,260,24);await checkKeyboardFocus(price,260,24);
  assert.equal(await qty.inputValue(),"0,23");assert.equal(await price.inputValue(),"3950");assert.equal(await amount.inputValue(),"908,5");
  await restoreVisibleViewport();
 }
 await p.setViewportSize({width:320,height:230});await emulateVisibleViewport(180,18);await checkKeyboardFocus(qty,180,18);await checkKeyboardFocus(price,180,18);
 await emulateVisibleViewport(180,18,1.5);assert.equal(await position.getAttribute("data-pick-top"),null);
 await emulateVisibleViewport(180,18,1);await checkKeyboardFocus(qty,180,18);
 await restoreVisibleViewport();await p.setViewportSize({width:390,height:844});
 const scale=await p.evaluate(()=>document.documentElement.dataset.miniSize);
 for(const size of ["100","125"]){
  await p.evaluate(size=>{document.documentElement.dataset.miniSize=size},size);
  for(const width of [320,390,720,1440]){
   await p.setViewportSize({width,height:width>=720?900:width===320?780:844});const info=await position.evaluate(d=>({w:innerWidth,rect:d.getBoundingClientRect().toJSON(),over:d.scrollWidth>d.clientWidth+1,b:[...d.querySelectorAll("button,input")].map(x=>x.getBoundingClientRect().toJSON())}));
   assert.ok(info.rect.left>=0&&info.rect.right<=width+1&&!info.over,JSON.stringify(info));
   assert.ok(info.b.every(r=>r.left>=0&&r.right<=width+1),JSON.stringify(info));
   assert.ok(await qty.evaluate(e=>parseFloat(getComputedStyle(e).fontSize)>=16),"quantity field must not trigger iOS auto-zoom");
   if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/fractional-"+(process.env.MINI_BROWSER||"chromium")+"-"+width+"-"+size+".png"});
  }
 }
 await addPosition.click();await position.waitFor({state:"detached"});assert.match(await sum.innerText(),/908,5/);
 await openPosition(kg);assert.equal(await qty.inputValue(),"0,23");await price.fill("4000");await button("Отмена",position).click();await position.waitFor({state:"detached"});assert.match(await sum.innerText(),/908,5/);
 await search.fill("ОКР");
 await selectPosition(round1,"0.005");await selectPosition(round2,"0,005");assert.match(await sum.innerText(),/908,52/);
 assert.equal(await catalogRegion.getByText(kg,{exact:true}).count(),0);
 assert.equal(await selectedRegion.getByText(kg,{exact:true}).count(),1);
 assert.equal(await catalogRegion.getByRole("button",{name:"Убрать "+round1,exact:true}).count(),0);
 await selectedRegion.getByRole("button",{name:"Изменить "+kg,exact:true}).click();await position.waitFor();assert.equal(await qty.inputValue(),"0,23");
 await qty.fill("0,");
 // Exercise the existing foreground capture/resume path with a selected item outside the active query.
 await p.evaluate(()=>{Object.defineProperty(document,"hidden",{configurable:true,value:true});document.dispatchEvent(new Event("visibilitychange"))});
 await p.evaluate(()=>{delete document.hidden;if(document.hidden||Object.prototype.hasOwnProperty.call(document,"hidden"))throw Error("Fixture did not restore native document.hidden");document.dispatchEvent(new Event("visibilitychange"))});
 await position.waitFor();assert.equal(await qty.inputValue(),"0,");await qty.fill("0,23");await addPosition.click();await position.waitFor({state:"detached"});
 await p.waitForFunction(name=>document.activeElement?.getAttribute("aria-label")==="Изменить "+name,kg);
 assert.equal(await search.inputValue(),"ОКР");assert.equal(await selectedRegion.locator(".bulk-selected-row").count(),3);
 await selectedRegion.getByRole("button",{name:"Убрать "+round1,exact:true}).click();assert.match(await sum.innerText(),/908,51/);
 await selectPosition(round1,"0,005");assert.equal(await selectedRegion.locator(".bulk-selected-row").count(),3);assert.match(await sum.innerText(),/908,52/);
 // Filled lower table: fit both panes on phone, Fold and desktop, verify exact default split and screenshots.
 for(const size of ["100","125"])for(const width of [320,390,720,1440]){
  await p.evaluate(size=>{document.documentElement.dataset.miniSize=size},size);
  await p.setViewportSize({width,height:width>=720?900:width===320?780:844});
  const geo=await bulk.evaluate(d=>{const a=d.querySelector(".bulk-catalog-panel"),b=d.querySelector(".bulk-selected-panel"),s=d.querySelector(".bulk-selected-results");s.scrollTop=0;return {ratio:a.clientHeight/(a.clientHeight+b.clientHeight),h:s.clientHeight,scroll:s.scrollHeight,overflow:s.scrollWidth>s.clientWidth+1,rows:[...s.querySelectorAll(".bulk-selected-row")].map(r=>r.getBoundingClientRect().toJSON()),clip:s.getBoundingClientRect().toJSON()}});
  assert.ok(Math.abs(geo.ratio-.7)<.025&&!geo.overflow&&geo.h>0,JSON.stringify(geo));
  if(size==="100"&&width<=390)assert.ok(geo.rows[1].bottom<=geo.clip.bottom+2,JSON.stringify(geo));
  // User's accessibility zoom: never clip content inside rows, and every
  // selected row remains fully reachable even if only one fits at a time.
  if(size==="125"&&width<=390)assert.ok(await bulk.evaluate(d=>{const s=d.querySelector(".bulk-selected-results"),rows=[...s.querySelectorAll(".bulk-selected-row")];return rows.every(r=>{r.scrollIntoView({block:"start"});const a=r.getBoundingClientRect(),b=s.getBoundingClientRect();return a.top>=b.top-2&&a.bottom<=b.bottom+2})}),"all selected rows must be reachable at 125%");

  if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+"/picker-pro-"+(process.env.MINI_BROWSER||"chromium")+"-"+width+"-"+size+".png"});
 }
 await p.evaluate(size=>{document.documentElement.dataset.miniSize=size||"100"},scale);await p.setViewportSize({width:390,height:844});
 await apply.click();await bulk.waitFor({state:"detached"});
 const added=p.locator(".invoice-line").nth(1);assert.equal(await added.locator("input[name^=qty]").inputValue(),"0.23");
 assert.match(await added.locator(".line-amount").innerText(),/908,5/);
 for(const i of [2,3]){const r=p.locator(".invoice-line").nth(i);assert.equal(await r.locator("input[name^=qty]").inputValue(),"0.005");assert.match(await r.locator(".line-amount").innerText(),/0,01/)}
 assert.equal(posts.length,0);
 await first.locator(".line-table-row").click();let edit=p.getByRole("dialog",{name:"Строка 1"});
 await edit.getByLabel("Цена, ₽",{exact:true}).fill("10.50");
 await edit.getByRole("button",{name:"Отмена",exact:true}).click();await edit.waitFor({state:"detached"});
 assert.equal(await first.locator("input[name^=price]").inputValue(),"1200.5");
 await first.locator(".line-table-row").click();edit=p.getByRole("dialog",{name:"Строка 1"});
 await edit.getByLabel("Цена, ₽",{exact:true}).fill("10.50");
 const picker=button("Из номенклатуры",edit),dialog=p.getByRole("dialog",{name:"Выбор из номенклатуры"});
 await picker.click();await dialog.getByRole("searchbox").waitFor();await p.keyboard.press("Escape");await dialog.waitFor({state:"detached"});
 assert.equal(await edit.getByLabel("Цена, ₽",{exact:true}).inputValue(),"10.50");
 await button("Готово",edit).click();await edit.waitFor({state:"detached"});
 assert.match(await first.locator(".line-amount").innerText(),/31,5/);
 p.once("dialog",d=>d.dismiss());await button("Назад").click();assert.equal(await first.locator("input[name^=name]").inputValue(),item);
 p.once("dialog",d=>d.dismiss());await nativeBack();await title("Новый счёт");assert.equal(await first.locator("input[name^=name]").inputValue(),item);
 assert.equal(posts.length,0);
 // Actual server receives milliquantity integers unchanged and computes the same rounded row sum.
 await p.locator('select[name="party"]').selectOption({label:buyer});
 let draftPayload=null;p.on("request",r=>{if(r.method()==="POST"&&new URL(r.url()).pathname.endsWith("/drafts"))draftPayload=r.postDataJSON()});
 const saved=p.waitForResponse(r=>r.request().method()==="POST"&&new URL(r.url()).pathname.endsWith("/drafts"));
 const refreshed=p.waitForResponse(r=>r.request().method()==="GET"&&new URL(r.url()).pathname.endsWith("/drafts"));
 await button("Сохранить черновик").click();const result=await saved;assert.equal(result.status(),201);
 assert.deepEqual(draftPayload.invoice.lines.map(l=>l.qty),[3000,230,5,5]);
 const savedDraft=await result.json();assert.equal(savedDraft.total,94002);
 assert.deepEqual(draftPayload.invoice.lines.map(l=>[l.kind,l.code]),[["goods","МОН-123"],["goods","КГ-23"],["goods","ОКР-2"],["goods","ОКР-1"]]);
 const refresh=await refreshed;assert.equal(refresh.status(),200);const list=await refresh.json();
 const persisted=list.rows.find(r=>r.id===savedDraft.id);assert.ok(persisted);assert.equal(persisted.total,94002);
 assert.deepEqual(persisted.data.lines.map(l=>[l.kind,l.code,l.qty,l.price]),draftPayload.invoice.lines.map(l=>[l.kind,l.code,l.qty,l.price]));
 await p.getByText("Сохранено",{exact:true}).waitFor();
 await title("Счета");const postCount=posts.length;await nativeBack();await title("Главная");assert.equal(posts.length,postCount);
 assert.ok(await p.evaluate(()=>!Object.prototype.hasOwnProperty.call(document,"hidden")&&document.hidden===(document.visibilityState==="hidden")),"native document visibility fixture must be restored before actual Back");
 await p.waitForFunction(()=>!busy&&!foregroundCheck&&!foregroundGate);await p.evaluate(()=>history.back());
 await p.waitForFunction(()=>history.state?.slot==="base"||location.pathname==="/healthz");
 if(!p.url().endsWith('/healthz')){const left=p.waitForURL('**/healthz');await p.evaluate(()=>history.back());await left}
 assert.ok(p.url().endsWith('/healthz'),"Back from root must not trap the user");
 assert.deepEqual(errors,[]);

 console.log("CATALOG_PICKER_BROWSER_OK: quantity/price modal, real keyboard fractional 0,23 and 0.23, exact rounded row sums, 320/390/Fold 100/125%, cancellation and invalid guard, real draft POST exact milliunits");
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
