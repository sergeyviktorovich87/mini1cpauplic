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
 // The known Fold action-word clipping is reproduced by the R4 screenshot.
 // Test the reviewed CSS-only fix under authentic appearance tokens, retaining
 // the normal screenshots above and restoring every original attribute.
 const appearanceKeys=["data-mini-theme","data-mini-size","data-mini-opacity"];
 const beforeAppearance=await p.evaluate(keys=>Object.fromEntries(keys.map(k=>[k,document.documentElement.getAttribute(k)])),appearanceKeys);
 try{
  for(const width of [320,390,720,1440])for(const size of ["100","125"])for(const theme of ["light","dark"]){
   await p.setViewportSize({width,height:900});await p.evaluate(({size,theme})=>{Object.assign(document.documentElement.dataset,{miniSize:size,miniOpacity:"55",miniTheme:theme});window.scrollTo(0,0)},{size,theme});
   await p.evaluate(()=>document.fonts.ready);
   const metrics=await p.evaluate(()=>{
    const host=document.querySelector(".layout-designer"),panel=host.querySelector(".layout-tools"),row=panel.querySelector(":scope>.mini-row"),fields=panel.querySelector(".layout-fields"),content=host.closest("main"),note=host.querySelector(".layout-note"),formLabel=host.querySelector(":scope>.mini-label");
    const box=n=>{const r=n.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom}};
    const contains=(a,b)=>a.left>=b.left-1&&a.right<=b.right+1&&a.top>=b.top-1&&a.bottom<=b.bottom+1;
    const overflow=n=>n.scrollWidth>n.clientWidth+1;
    const rgb=value=>{const m=value.match(/^rgba?\(([^)]+)\)$/);if(!m)return null;return m[1].split(/[, /]+/).filter(Boolean).map(Number)};
    const lum=c=>c.slice(0,3).map(v=>{const n=v/255;return n<=.04045?n/12.92:((n+.055)/1.055)**2.4}).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
    const contrast=n=>{const c=getComputedStyle(n),fg=rgb(c.color),bg=rgb(c.backgroundColor);if(!fg||!bg||fg.length>3&&fg[3]!==1||bg.length>3&&bg[3]!==1)return null;const a=lum(fg),b=lum(bg);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05)};
    const buttons=[...row.querySelectorAll(":scope>.btn"),...panel.querySelectorAll(":scope>.btn")].map(n=>{
     const b=box(n),parent=box(n.parentElement),words=[];const walker=document.createTreeWalker(n,NodeFilter.SHOW_TEXT);
     for(let t=walker.nextNode();t;t=walker.nextNode())for(const m of t.data.matchAll(/[\p{L}\p{N}]+/gu)){
      const r=document.createRange();r.setStart(t,m.index);r.setEnd(t,m.index+m[0].length);
      const rects=[...r.getClientRects()].filter(x=>x.width>.1&&x.height>.1).map(x=>({left:x.left,right:x.right,top:x.top,bottom:x.bottom}));
      words.push({word:m[0],lines:new Set(rects.map(x=>Math.round(x.top*2))).size,inside:rects.every(x=>contains(x,b))})
     }
     return {label:n.textContent.trim(),inside:contains(b,parent)&&contains(b,box(panel))&&contains(b,box(content)),overflow:overflow(n),words};
    });
    return {width:document.documentElement.clientWidth,page:document.documentElement.scrollWidth,hostOverflow:overflow(host),rowOverflow:overflow(row),fieldsOverflow:overflow(fields),rowInside:contains(box(row),box(panel))&&contains(box(row),box(content)),buttons,noteContrast:contrast(note),formLabelContrast:contrast(formLabel),opacity:getComputedStyle(document.documentElement).getPropertyValue("--panel-opacity").trim(),fontSize:parseFloat(getComputedStyle(document.documentElement).fontSize)};
   });
   const detail=JSON.stringify({width,size,theme,metrics});assert.ok(metrics.page<=metrics.width+1&&!metrics.hostOverflow&&!metrics.rowOverflow&&!metrics.fieldsOverflow&&metrics.rowInside,detail);assert.equal(Number(metrics.opacity),.55,detail);assert.equal(metrics.fontSize,16*Number(size)/100,detail);
   assert.deepEqual(metrics.buttons.map(x=>x.label),["Сбросить","Сохранить макет","PDF-предпросмотр"],detail);
   for(const a of metrics.buttons){assert.ok(a.inside&&!a.overflow&&a.words.length>0,detail);for(const word of a.words)assert.ok(word.lines===1&&word.inside,detail)}
   assert.deepEqual(metrics.buttons[0].words.map(w=>w.word),["Сбросить"],detail);
   assert.ok(metrics.noteContrast>=4.5&&metrics.formLabelContrast>=4.5,detail);
   await shot(`layout-cosmetic-${width}-${size}-${theme}`);
  }
 }finally{await p.evaluate(values=>{for(const [k,v] of Object.entries(values))if(v===null)document.documentElement.removeAttribute(k);else document.documentElement.setAttribute(k,v)},beforeAppearance)}
 assert.deepEqual(await p.evaluate(keys=>Object.fromEntries(keys.map(k=>[k,document.documentElement.getAttribute(k)])),appearanceKeys),beforeAppearance);
 assert.equal(await x().inputValue(),"135.0");await idle();
 console.log("CONSTRUCTOR_FOLD_COSMETIC_16_OK");
 // Settings is a nested screen: first Back returns to the Settings root,
 // second Back returns to its originating work tab. Assert both real mobile transitions.
 await p.setViewportSize({width:390,height:844});await b("Назад",mobilebar).click();await p.locator(".settings-grid").waitFor();await idle();assert.equal(await p.locator(".layout-designer").count(),0);
 await b("Назад",mobilebar).click();await p.locator(".jr-list").waitFor();await idle();assert.equal(await p.locator(".settings-grid").count(),0);await b("Открыть меню",mobilebar).waitFor();
 // Exercise the mobile drawer after resize as well, not a programmatic goto.
 await navigate("Главная");await p.locator(".jr-list").waitFor();await b("Новый счёт").click();await p.locator(".strict-invoice").waitFor();await idle();await p.locator("select[name=party]").selectOption({label:"Покупатель"});await p.waitForFunction(()=>document.querySelector("input[name=contract]")?.value==="№ 12 от 01.12.2026 · Синтетическое обслуживание");await p.locator("input[name=number]").fill("95");
 await b("Добавить позицию").click();const line=p.getByRole("dialog",{name:"Новая позиция"});await line.waitFor();await line.getByLabel("Позиция",{exact:true}).fill("Товар");await line.getByLabel("Цена, ₽",{exact:true}).fill("3950");await b("Готово",line).click();await line.waitFor({state:"detached"});
 const check=p.getByRole("checkbox",{name:"Печать и подпись",exact:true});assert.equal(await check.isChecked(),false);await check.check();
 const pre=response("/print-layouts/document-preflight");const cancel=p.waitForEvent("dialog").then(async d=>{assert.match(d.message(),/Листов: [1-9]/);await d.dismiss()});await Promise.all([cancel,b("Выставить счёт").click()]);const pr=await pre;assert.equal(pr.status(),200);await idle();assert.equal(issued.length,0);assert.ok(await p.locator(".strict-invoice").isVisible());
 const pre2=response("/print-layouts/document-preflight"),issue=response("/invoices");const confirm=p.waitForEvent("dialog").then(async d=>{assert.match(d.message(),/Отмена не создаёт документ/);await d.accept()});await Promise.all([confirm,b("Выставить счёт").click()]);assert.equal((await pre2).status(),200);const r=await issue;assert.equal(r.status(),201,(await r.text()).slice(0,200));const inv=await r.json();assert.equal(issued.length,1);assert.equal(issued[0].contract,"№ 12 от 01.12.2026 · Синтетическое обслуживание");assert.match(issued[0].contract_id,/^[0-9a-f-]{36}$/);assert.equal(issued[0].print_layout.layout,invoiceLayout.layout);await idle();
 const sess=await (await ctx.request.get("https://localhost:18443/api/v1/session")).json(),base="https://localhost:18443/api/v1/orgs/"+sess.organizations[0].id;
 const pdf=await ctx.request.get(base+"/invoices/"+inv.id+"/pdf?revision="+inv.revision,{headers:{"X-Mini-Actor":sess.actor}});assert.equal(pdf.status(),200);const raw=await pdf.body();assert.ok(raw.toString("latin1").startsWith("%PDF-")&&raw.includes(Buffer.from("/Subtype /Image")));await fs.writeFile(path.join(process.env.MINI_LAYOUT_SCREEN_DIR,"invoice-browser.pdf"),raw);
 assert.deepEqual(errors,[]);console.log("CONSTRUCTOR_FULL_BROWSER_OK "+(process.env.MINI_BROWSER||"chromium"));
 }catch(error){if(p)try{await p.screenshot({path:path.join(process.env.MINI_LAYOUT_SCREEN_DIR,"failed-state.png")})}catch{}throw error}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
