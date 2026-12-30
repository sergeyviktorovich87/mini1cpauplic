/* Disposable synthetic HTTPS browser acceptance; no production files or traffic. */
const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path"),crypto=require("node:crypto");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium,options={headless:true};if(engine===chromium)options.args=["--no-sandbox"];
if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
const fixture=process.env.MINI_IMPORT_FIXTURE_DIR,origin="https://localhost:"+process.env.MINI_IMPORT_PORT,proof=process.env.MINI_IMPORT_SCREEN_DIR;assert.ok(fixture&&proof&&/^\d+$/.test(process.env.MINI_IMPORT_PORT));
(async()=>{const browser=await engine.launch(options);let p;try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844}});p=await ctx.newPage();p.setDefaultTimeout(25000);const errors=[],posts=[];p.on("pageerror",e=>errors.push(e.message));
 const button=(name,root=p)=>root.getByRole("button",{name,exact:true});
 const idle=page=>page.waitForFunction(()=>!busy&&!pending&&!foregroundCheck&&!foregroundGate&&!document.querySelector("#app").hidden&&!document.querySelector(".skeleton"));
 const title=async (name,page=p)=>{await page.getByRole("heading",{name,exact:true}).first().waitFor();await idle(page)};
 const nav=async (name,page=p)=>{const bar=page.locator(".mini-mobilebar");for(let i=0;i<3&&await button("Назад",bar).isVisible();i++){await button("Назад",bar).click();await idle(page)}await button("Открыть меню",bar).click();const drawer=page.getByRole("dialog",{name:"Меню"});await drawer.waitFor();await button(name,drawer).click();await drawer.waitFor({state:"detached"});await title(name,page)};
 const login=async (page,user,password,org)=>{page.setDefaultTimeout(25000);await page.goto(origin+"/");await page.getByLabel("Логин").fill(user);await page.getByLabel("Пароль").fill(password);await button("Войти",page).click();await page.getByRole("combobox",{name:"Организация"}).selectOption({label:org});await title("Главная",page)};
 const openImport=async()=>{await nav("Настройки");await p.getByRole("button",{name:/Импорт номенклатуры/}).click();await title("Импорт номенклатуры");await p.locator("select[name=source_key]").selectOption("1c-desktop-main");
  const policy=p.locator("select[name=ambiguous_policy]");assert.deepEqual(await policy.evaluate(n=>({label:n.labels.length===1?n.labels[0].firstChild.textContent.trim():null,opts:[...n.options].map(x=>[x.value,x.text])})),{label:"Возможные совпадения",opts:[["skip","Пропустить строку"],["create","Создать отдельно"]]});
  const before=posts.length;assert.equal(await policy.inputValue(),"skip");await policy.selectOption("create");assert.equal(await policy.inputValue(),"create");await policy.selectOption("skip");assert.equal(await policy.inputValue(),"skip");assert.equal(posts.length,before,"policy selection without Preview never uploads");
 };
 const response=(suffix,status)=>p.waitForResponse(r=>r.request().method()==="POST"&&new URL(r.url()).pathname.endsWith(suffix)&&(!status||r.status()===status));
 const file=()=>p.locator(".catalog-import-screen input[type=file]");
 const choose=async name=>{const before=posts.length;await file().setInputFiles(path.join(fixture,name));if(name.endsWith(".csv"))await p.getByText("Заголовки CSV сопоставлены. Проверьте столбцы.",{exact:true}).waitFor();else if(name.endsWith(".xls")){await p.getByText("Порядок столбцов XLS фиксирован. Идентификаторы 1С сохраняются.",{exact:true}).waitFor();assert.equal(await p.locator(".catalog-import-mapping select:disabled").count(),4)}assert.equal(posts.length,before,"file selection must never upload");assert.equal(await p.getByRole("button",{name:/^Импортировать \d+ позиций$/}).count(),0)};
 const preview=async counts=>{const r=response("/directory-import/preview");await button("Предпросмотр").click();const rr=await r;assert.equal(rr.status(),200,(await rr.text()).slice(0,200));const value=await rr.json();assert.deepEqual(value.counts,counts);await p.getByText("Предпросмотр готов. Проверьте результат.",{exact:true}).waitFor();await idle(p);return value};
 await login(p,"a","test-demo-password-A1","A");p.on("request",r=>{if(r.method()==="POST"&&r.url().includes("/directory-import/"))posts.push(r)});await openImport();
 const standard={ready_pending:75};await choose("synthetic.csv");assert.equal(posts.length,0);const csv=await preview(standard);assert.equal(csv.rows.length,75);
 await choose("synthetic.xlsx");const xlsx=await preview(standard);assert.deepEqual(xlsx.rows,csv.rows);
 await choose("synthetic.xls");const xls=await preview(standard);assert.deepEqual(xls.rows,csv.rows);assert.equal(xls.new_count,75);assert.equal(xls.rows.filter(x=>x.duplicate_name).length,4);assert.equal(xls.rows.filter(x=>x.data.unit==="шт").length,58);assert.ok(xls.rows.every(x=>x.data.article===""));
 // Change the real synthetic DB revision via the authenticated test context. The
 // visible old preview must refuse a commit without dispatching the file again.
 const sess=await (await ctx.request.get(origin+"/api/v1/session")).json(),base=origin+"/api/v1/orgs/"+sess.organizations[0].id;
 const csrf=(await ctx.cookies()).find(c=>c.name==="csrftoken").value;
 const concurrent=await ctx.request.post(base+"/catalog",{headers:{Origin:origin,"X-CSRFToken":csrf,"X-Mini-Actor":sess.actor,"Idempotency-Key":crypto.randomUUID()},data:{expected_revision:xls.revision,item:null,details:{name:"Синтетический параллельный товар",unit:"шт",price:200,kind:"goods",code:"SYNTH-RACE"}}});assert.equal(concurrent.status(),201);
 const beforeStale=posts.length;await button("Импортировать 75 позиций").click();await p.getByText("Данные изменились. Выполните предпросмотр заново.",{exact:true}).waitFor();await idle(p);assert.equal(posts.length,beforeStale);assert.equal(await button("Импортировать 75 позиций").count(),0);await preview(standard);
 const layout=async selector=>{
  const keys=["data-mini-size","data-mini-theme","data-mini-opacity"],before=await p.evaluate(k=>Object.fromEntries(k.map(x=>[x,document.documentElement.getAttribute(x)])),keys);
  try{for(const size of ["100","125"])for(const theme of ["light","dark"])for(const width of [320,390,720,1440]){
   await p.setViewportSize({width,height:width>=720?900:844});await p.evaluate(({size,theme})=>{Object.assign(document.documentElement.dataset,{miniSize:size,miniTheme:theme,miniOpacity:"55"})},{size,theme});await p.evaluate(()=>document.fonts.ready);
   const m=await p.locator(selector).evaluate(n=>{
    const rect=n.getBoundingClientRect(),box=x=>x.getBoundingClientRect().toJSON(),style=x=>getComputedStyle(x),visible=x=>x.getClientRects().length&&x.getBoundingClientRect().width>0;
    const info=x=>({tag:x.tagName,cls:typeof x.className==="string"?x.className:"",name:x.getAttribute("name"),text:x.textContent?.trim().slice(0,90),rect:box(x),scroll:x.scrollWidth,client:x.clientWidth,display:style(x).display,overflowX:style(x).overflowX,grid:style(x).gridTemplateColumns,minWidth:style(x).minWidth,maxWidth:style(x).maxWidth,wordBreak:style(x).wordBreak,overflowWrap:style(x).overflowWrap});
    const nodes=[n,...n.querySelectorAll("*")].filter(visible),offenders=nodes.filter(x=>{const r=x.getBoundingClientRect();return x.scrollWidth>x.clientWidth+1||r.left<rect.left-1||r.right>rect.right+1}).slice(0,30).map(info);
    const textOverflow=[];const walker=document.createTreeWalker(n,NodeFilter.SHOW_TEXT);
    for(let t=walker.nextNode();t&&textOverflow.length<20;t=walker.nextNode()){const r=document.createRange();r.selectNodeContents(t);for(const q of r.getClientRects())if(q.width>0&&(q.left<rect.left-1||q.right>rect.right+1)){textOverflow.push({text:t.data.trim().slice(0,90),rect:q.toJSON(),parent:info(t.parentElement)});break}}
    const policy=n.querySelector("select[name=ambiguous_policy]");let policyFit=null;
    if(policy){const c=style(policy),ctx=document.createElement("canvas").getContext("2d");ctx.font=String(c.fontWeight)+" "+c.fontSize+" "+c.fontFamily;const available=policy.clientWidth-parseFloat(c.paddingLeft)-parseFloat(c.paddingRight)-24;policyFit={available,options:[...policy.options].map(x=>({text:x.text,width:ctx.measureText(x.text).width}))};}
    return {w:document.documentElement.clientWidth,page:document.documentElement.scrollWidth,rect:rect.toJSON(),over:n.scrollWidth>n.clientWidth+1,controls:[...n.querySelectorAll("button,input,select")].filter(visible).map(box),mapping:[...n.querySelectorAll(".catalog-import-mapping .mini-label")].map(x=>style(x).gridTemplateColumns),policyFit,offenders,textOverflow};
   });
   const filename=selector.slice(1)+"-"+theme+"-"+size+"-"+width+"-"+engine.name()+".png";
   const bounds=m.rect.left>=-1&&m.rect.right<=width+1&&!m.over&&m.page<=m.w+1&&m.controls.every(r=>r.left>=-1&&r.right<=width+1);
   const mappingOk=selector!==".catalog-import-screen"||size!=="125"||width>420||m.mapping.length===4&&m.mapping.every(v=>v.trim().split(/\s+/).length===1);
   const policyOk=selector!==".catalog-import-screen"||m.policyFit?.options.length===2&&m.policyFit.options.every(x=>x.width<=m.policyFit.available+1);
   if(!bounds||!mappingOk||!policyOk){console.error("DIRECTORY_IMPORT_LAYOUT_OVERFLOW",JSON.stringify({selector,width,size,theme,metrics:m}));await p.screenshot({path:path.join(proof,"failed-"+filename)});}
   assert.ok(bounds&&mappingOk&&policyOk,JSON.stringify({selector,width,size,theme,metrics:m}));
   await p.screenshot({path:path.join(proof,filename)});
  }}finally{await p.setViewportSize({width:390,height:844});await p.evaluate(v=>{for(const [k,x] of Object.entries(v))if(x===null)document.documentElement.removeAttribute(k);else document.documentElement.setAttribute(k,x)},before)}
 };
 await layout(".catalog-import-screen");assert.equal(posts.filter(r=>r.url().endsWith("/commit")).length,0);
 // Native browser sends the Blob itself. The synthetic fixture suppresses
 // only the first actual successful server receipt after its real commit.
 const lost=response("/directory-import/commit",201);await button("Импортировать 75 позиций").click();const receipt=await lost;assert.equal(receipt.status(),201);const receiptHeaders=receipt.headers();assert.equal(receiptHeaders["content-length"],"0");assert.match(receiptHeaders["content-type"]||"",/^application\/json(?:;|$)/i);await button("Повторить тот же запрос").waitFor();
 assert.ok(await p.getByRole("heading",{name:"Результат операции неизвестен",exact:true}).isVisible());console.log("DIRECTORY_IMPORT_CLIENT_UNCERTAIN_OK");
 const replay=response("/directory-import/commit",200);await button("Повторить тот же запрос").click();assert.equal((await replay).status(),200);await title("Номенклатура");await p.locator(".catalog-import-item").first().waitFor();
 const commits=posts.filter(r=>r.url().endsWith("/commit"));assert.equal(commits.length,2);
 for(const key of ["idempotency-key","x-mini-import-options","x-mini-import-preview","x-mini-expected-revision","x-mini-import-new-count","x-mini-import-skip-confirmed"])assert.equal(commits[0].headers()[key],commits[1].headers()[key]);
 // Exact raw-body SHA is asserted by the fixture runner from Django WSGI reads.
 assert.equal(await p.locator(".catalog-import-item").count(),75);
 const noNull=async page=>assert.equal(await page.locator(".catalog-import-pending").evaluate(n=>[...n.childNodes].some(x=>x.nodeType===Node.TEXT_NODE&&x.textContent.trim()==="null")),false,"pending list must never render literal null");await noNull(p);
 // New pending positions never enter the ordinary picker (only 2 manual rows).
 const checkPicker=async count=>{await button("Все").click();await title("Номенклатура");assert.equal(await p.locator(".record-row").count(),count);await nav("Счета");await button("Новый счёт").click();await title("Новый счёт");await button("Из номенклатуры").click();const picker=p.getByRole("dialog",{name:"Подбор номенклатуры"});await picker.locator(".bulk-catalog-row").first().waitFor();assert.equal(await picker.locator(".bulk-catalog-row").count(),count);await p.keyboard.press("Escape");await picker.waitFor({state:"detached"});await nav("Номенклатура");await p.getByRole("button",{name:/^Не заполнено/}).click();await title("Номенклатура")};
 await checkPicker(2);
 const item=name=>p.locator(".catalog-import-item").filter({has:p.getByText(name,{exact:true})});const target="Тестовая позиция 10",other="Тестовая позиция 11";
 const openItem=async name=>{const row=item(name);assert.equal(await row.count(),1);await row.locator("summary").first().click();await row.locator(".catalog-import-edit").waitFor();return row};
 let row=await openItem(target);await row.getByRole("radio",{name:"Товар",exact:true}).check();assert.equal(await button("Сохранить и добавить",row).isDisabled(),true);
 const saved=response("/catalog-import-pending",201);await button("Сохранить",row).click();assert.equal((await (await saved).json()).details.price,null);await title("Номенклатура");
 row=await openItem(target);assert.ok(await row.getByRole("radio",{name:"Товар",exact:true}).isChecked());const price=row.locator("input[name=price]");assert.equal(await price.inputValue(),"");await price.fill("0");
 const zero=response("/catalog-import-pending",201);await button("Сохранить",row).click();assert.equal((await (await zero).json()).details.price,0);await title("Номенклатура");row=await openItem(target);assert.equal(await row.locator("input[name=price]").inputValue(),"0");
 await layout(".catalog-import-pending");const promoted=response("/catalog-import-pending",201);await button("Сохранить и добавить",row).click();assert.match((await (await promoted).json()).catalog_item,/^[0-9a-f-]{36}$/);await title("Номенклатура");assert.equal(await p.locator(".catalog-import-item").count(),74);await noNull(p);
 row=await openItem(other);const archive=response("/catalog-import-pending/archive",201),confirm=p.waitForEvent("dialog").then(async d=>{assert.equal(d.message(),"Перенести незаполненную позицию в архив?");await d.accept()});await Promise.all([confirm,button("В архив",row).click()]);assert.equal((await (await archive).json()).archived,true);await title("Номенклатура");assert.equal(await p.locator(".catalog-import-item").count(),73);
 await button("Архив импорта").click();await title("Номенклатура");const restore=response("/catalog-import-pending/archive",201),restoreConfirm=p.waitForEvent("dialog").then(async d=>{assert.equal(d.message(),"Восстановить позицию для заполнения?");await d.accept()});await Promise.all([restoreConfirm,button("Восстановить").click()]);assert.equal((await (await restore).json()).archived,false);await title("Номенклатура");
 await p.getByRole("button",{name:/^Не заполнено/}).click();await title("Номенклатура");assert.equal(await p.locator(".catalog-import-item").count(),74);await noNull(p);
 await openImport();for(const name of ["synthetic.xlsx","synthetic.csv","synthetic.xls"]){await choose(name);const v=await preview({unchanged_skip:75});assert.equal(v.new_count,0);assert.equal(await p.getByRole("button",{name:/^Импортировать /}).count(),0)}
 // Duplicate UUIDs are explicit review, never merged; acknowledge skipping
 // exactly two rows before one independent synthetic row can be imported.
 await choose("synthetic-duplicates.xls");const dup=await preview({duplicate_in_file:2,ready_pending:1});assert.equal(dup.skip_review_count,2);const addOne=button("Импортировать 1 позиций");assert.equal(await addOne.isDisabled(),true);
 await p.getByText("Строки и результаты проверки (3)",{exact:true}).click();assert.equal(await p.getByText("Дубликат ID",{exact:true}).count(),2);await p.getByRole("checkbox",{name:"Подтверждаю пропуск 2 строк после проверки"}).check();assert.equal(await addOne.isEnabled(),true);
 const added=response("/directory-import/commit",201);await addOne.click();assert.equal((await (await added).json()).created,1);await title("Номенклатура");assert.equal(await p.locator(".catalog-import-item").count(),75);
 await checkPicker(3);await ctx.close();
 for(const [u,password,orgName,count,editable] of [["viewer","test-demo-password-V3","A",75,false],["editor","test-demo-password-E4","A",75,true],["b","test-demo-password-B2","B",0,false]]){
  const c=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844}}),page=await c.newPage();page.on("pageerror",e=>errors.push(e.message));await login(page,u,password,orgName);await nav("Настройки",page);
  assert.equal(await page.getByRole("button",{name:/Импорт номенклатуры/}).count(),u==="b"?1:0);await nav("Номенклатура",page);await page.getByRole("button",{name:/^Не заполнено/}).click();await title("Номенклатура",page);
  assert.equal(await page.locator(".catalog-import-item,.catalog-import-static").count(),count);assert.equal(await page.locator(".catalog-import-item").count(),editable?count:0);await noNull(page);await c.close();
 }
 assert.deepEqual(errors,[]);console.log("DIRECTORY_IMPORT_BROWSER_OK",engine.name());
 }catch(error){if(p&&!p.isClosed())try{await p.screenshot({path:path.join(proof,"failed-state.png")})}catch{}throw error}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
