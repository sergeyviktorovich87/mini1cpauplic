// HTTPS loopback only. Run on a fresh test_web_fixture.py with MINI_REALIZATION_FIXTURE=1.
const {chromium,webkit}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs");
const engine=process.env.MINI_BROWSER==="webkit"?webkit:chromium;
const options={headless:true};
if(engine===chromium)options.args=["--no-sandbox"];
if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
(async()=>{
 const browser=await engine.launch(options);
 let phase="login";
 try{
  const p=await browser.newPage({ignoreHTTPSErrors:true,viewport:{width:390,height:844},acceptDownloads:true});
  p.setDefaultTimeout(10000);
  const errors=[],posts=[],issued=[],serverStatus=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.on("request",r=>{
   if(r.method()!=="POST")return;
   const path=new URL(r.url()).pathname;
   posts.push(path);
   if(path.endsWith("/invoices"))issued.push([r.headers()["idempotency-key"],r.postData()]);
  });
  const button=(name,root=p)=>root.getByRole("button",{name,exact:true});
  const idle=()=>p.waitForFunction(()=>!busy&&!pending&&!foregroundCheck&&!foregroundGate&&!document.querySelector(".skeleton"));
  const journal=async(count)=>{
   await p.locator(".jr-list").waitFor();await idle();
   assert.equal(await p.locator(".jr-row").count(),count);
  };
  const enter=async()=>{
   await p.getByRole("combobox",{name:"Организация"}).selectOption({label:"A"});
   await p.locator(".jr-list").waitFor();await idle();
  };
  const tab=async(name,count)=>{
   await button(name,p.locator(".jr-tabs")).click();await journal(count);
   assert.equal(await button(name,p.locator(".jr-tabs")).getAttribute("aria-pressed"),"true");
  };
  const layout=async()=>{
   const geometry=await p.evaluate(()=>{
    const root=document.documentElement;
    const rect=n=>n.getBoundingClientRect();
    const overlap=(a,b)=>a.left<b.right-1&&a.right>b.left+1&&a.top<b.bottom-1&&a.bottom>b.top+1;
    return {overflow:root.scrollWidth>root.clientWidth+1,rows:[...document.querySelectorAll(".jr-row")].map(r=>{
     const link=r.querySelector(".jr-link"),number=r.querySelector(".jr-number"),money=r.querySelector(".jr-sum"),buyer=r.querySelector(".jr-buyer");
     return !!link&&(rect(link).right>innerWidth+1||[number,money,buyer].some(el=>overlap(rect(el),rect(link))))
    })};
   });
   assert.ok(!geometry.overflow&&!geometry.rows.includes(true),JSON.stringify({viewport:p.viewportSize(),geometry}));
  };
  await p.goto("https://localhost:18443/");
  await p.getByLabel("Логин").fill("a");await p.getByLabel("Пароль").fill("test-demo-password-A1");
  await button("Войти").click();await enter();await journal(3);
  phase="register filters";
  for(const [width,height] of [[320,780],[390,844],[675,705],[720,900],[820,900],[1440,900]]){
   await p.setViewportSize({width,height});await layout();
  }
  await button("Контрагент").click();
  await p.getByRole("searchbox",{name:"Поиск контрагента"}).fill("деМО");
  await p.locator(".jr-buyers .record-row").filter({hasText:"ДЕМО УК"}).click();
  await journal(3);await tab("Акты",0);await tab("УПД",0);
  assert.match(await button("Контрагент").innerText(),/ДЕМО УК/);
  await tab("Счета",3);await button("Период").click();
  await p.getByLabel("С",{exact:true}).fill("2026-01-01");await p.getByLabel("По",{exact:true}).fill("2026-01-31");
  await button("Применить").click();await journal(1);
  assert.ok(await button("Открыть счёт № 12").isVisible());
  await button("Сбросить фильтр «Период»").click();await journal(3);
  const search=p.locator(".jr-find input");
  await search.fill("908,50 ₽");await search.press("Enter");await journal(1);
  assert.ok(await button("Открыть счёт № 13").isVisible());
  await button("Сбросить поиск").click();await journal(3);
  phase="linked act";
  await p.setViewportSize({width:675,height:705});
  await p.locator(".jr-chips button").last().click();await journal(3);
  const row=p.locator(".jr-row").filter({has:button("Открыть счёт № 12")});
  await button("Оформить",row).click();p.once("dialog",d=>d.accept());
  await p.locator("button.real-choice").filter({hasText:"Акт выполненных работ"}).click();
  const field=name=>p.locator('.real-form [name="'+name+'"]');
  assert.equal(await field("contract").inputValue(),"Договор 12");
  for(const [name,value] of Object.entries({seller_position:"Директор",seller_name:"Иванов И.И.",buyer_position:"Директор",buyer_name:"Петров П.П."}))await field(name).fill(value);
  await button("Сохранить черновик").click();await journal(3);
  await p.setViewportSize({width:320,height:780});await layout();
  await button("Черновик акта",row).click();p.once("dialog",d=>d.accept());
  await button("Подготовить документ").click();await journal(2);
  await button("Все счета").click();await journal(3);
  assert.ok(await button("Акт № 1",row).isVisible());
  await tab("Акты",1);await button("Счёт № 12").click();await p.locator(".invoice-hero").waitFor();
  await button("Назад").click();await journal(1);await tab("Счета",3);
  phase="linked UPD and draft removal";
  const goods=p.locator(".jr-row").filter({has:button("Открыть счёт № 13")});
  await button("Оформить",goods).click();
  await p.locator("button.real-choice").filter({hasText:"УПД"}).click();
  assert.equal(await field("qty").inputValue(),"0.23");
  await field("kind").selectOption("goods");await button("Сохранить черновик").click();
  await journal(3);assert.ok(await button("Черновик УПД",goods).isVisible());
  await tab("УПД",1);assert.ok(await button("Счёт № 13").isVisible());
  await p.locator(".jr-row>.mini-icon").click();p.once("dialog",d=>d.accept());
  await button("Удалить черновик").click();await journal(0);await tab("Счета",3);
  assert.ok(await button("Оформить",goods).isVisible());
  const fill=async()=>{
   await button("Новый счёт").click();await p.locator(".strict-invoice").waitFor();await idle();
   assert.equal(await p.locator("select[name=party] option:checked").textContent(),"ДЕМО УК");
   await button("Из номенклатуры").click();
   for(const name of ["ТО 4 лифтов","Трос"]){
    await p.locator(".bulk-catalog-row").filter({hasText:name}).locator(".pick-add").click();
    await button("Добавить").click();
   }
   await button("Перенести в счёт").click();await p.locator(".invoice-line").first().waitFor();await idle();
   assert.equal(await p.locator(".invoice-line").count(),2);await layout();
   await p.locator("input[name=contract]").press("Enter");await idle();
   assert.ok(await button("Выставить счёт").isVisible());
  };
  const pdf=async()=>{
   const receipt=p.locator(".jr-receipt");await receipt.waitFor();
   const download=p.waitForEvent("download");
   await button("Скачать PDF",receipt).click();
   const file=await download;
   assert.match(file.suggestedFilename(),/^invoice-\d+\.pdf$/);
   assert.equal(fs.readFileSync(await file.path()).subarray(0,5).toString(),"%PDF-");
   await idle();assert.equal(await p.evaluate(()=>readIssueKey()),null);
  };
  phase="lost acknowledgement and exact replay";
  // Send real requests to Django. Drop the acknowledgement *after* reading
  // the successful response, so the document exists even if the UI cannot tell.
  p.on("response",r=>{
   if(r.request().method()==="POST"&&new URL(r.url()).pathname.endsWith("/invoices"))serverStatus.push(r.status());
  });
  await p.evaluate(()=>{
   const request=window.fetch.bind(window);
   let count=0;
   window.fetch=async (url,options)=>{
    const response=await request(url,options);
    if(options?.method==="POST"&&url.endsWith("/invoices")&&++count!==2){
     await response.arrayBuffer();
     throw new TypeError("Lost acknowledgement in test")
    }
    return response
   }
  });
  await p.setViewportSize({width:390,height:844});await fill();
  await button("Выставить счёт").evaluate(n=>{n.click();n.click()});
  const retry=button("Повторить тот же запрос");await retry.waitFor();
  assert.equal(issued.length,1);assert.deepEqual(serverStatus,[201]);
  assert.equal(await p.evaluate(()=>readIssueKey()),issued[0][0]);
  await retry.click();await journal(4);await pdf();
  assert.deepEqual(serverStatus,[201,200]);assert.deepEqual(issued[0],issued[1]);
  phase="reload with a committed invoice";
  await p.setViewportSize({width:1440,height:900});await fill();
  await button("Выставить счёт").click();await retry.waitFor();await p.reload();
  await enter();await journal(5);await pdf();
  assert.deepEqual(serverStatus,[201,200,201]);assert.equal(issued.length,3);
  assert.notEqual(issued[0][0],issued[2][0]);
  assert.equal(posts.some(s=>/\/(drafts|movements)(\/|$)/.test(s)),false);
  phase="background during successful issue";
  await p.setViewportSize({width:720,height:900});
  await button("Контрагент").click();await p.locator(".jr-buyers .record-row").first().click();await journal(5);
  await fill();
  await p.evaluate(()=>{
   const request=window.fetch.bind(window);
   window.fetch=async (url,options)=>{
    const response=await request(url,options);
    if(options?.method==="POST"&&url.endsWith("/invoices")){
     Object.defineProperty(document,"hidden",{configurable:true,value:true});
     document.dispatchEvent(new Event("visibilitychange"))
    }
    return response
   }
  });
  await button("Выставить счёт").click();
  await p.waitForFunction(()=>document.querySelector("#app").hidden&&!busy&&!pending);
  assert.equal(await p.locator(".jr-receipt").count(),0);
  await p.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event("visibilitychange"))});
  await journal(6);await pdf();
  assert.equal(issued.length,4);assert.deepEqual(serverStatus,[201,200,201,201]);
  phase="optional draft and edited issue";
  await p.setViewportSize({width:720,height:900});
  await button("Новый счёт").click();await p.locator(".strict-invoice").waitFor();await idle();
  await button("Поиск контрагента").click();
  await p.getByRole("searchbox",{name:"Поиск контрагента"}).fill("деМО");
  await p.locator(".jr-buyers .record-row").filter({hasText:"ДЕМО УК"}).click();
  await p.getByLabel("Номер (пусто — автоматически)",{exact:true}).fill("95");
  await button("Из номенклатуры").click();
  await p.locator(".bulk-catalog-row").filter({hasText:"Трос"}).locator(".pick-add").click();
  await button("Добавить").click();await button("Перенести в счёт").click();await idle();
  await button("Сохранить черновик").click();await button("Открыть черновик № 95").click();
  await p.getByLabel("Номер (пусто — автоматически)",{exact:true}).fill("96");
  await button("Выставить сохранённый черновик").evaluate(n=>{n.click();n.click()});
  await pdf();
  assert.equal(posts.filter(s=>s.endsWith("/drafts")).length,1);
  assert.equal(posts.filter(s=>s.endsWith("/drafts/issue")).length,1);
  assert.equal(posts.filter(s=>s.endsWith("/movements")).length,0);
  assert.match(await p.locator(".jr-receipt").innerText(),/№ 96/);
  assert.deepEqual(errors,[]);
  console.log("JOURNAL_BROWSER_OK: filters, linked act/UPD, draft removal, optional drafts, double click, lost response, replay, reload, resume, PDF");
 }catch(e){console.error("JOURNAL_FAILED",phase);throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
