const {chromium,webkit}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs'),cp=require('node:child_process');
const engine=process.env.MINI_BROWSER==='webkit'?webkit:chromium;
const files=process.env.BANK_UI_FILES,proof=process.env.BANK_UI_PROOF;
const url='https://localhost:18447/';
const sizes=[[390,844],[720,900],[1440,900]];
const name='Синтетический покупатель';
(async()=>{
 assert.ok(files&&proof,'BANK_UI_FILES and BANK_UI_PROOF required');fs.mkdirSync(proof,{recursive:true});
 const options={headless:true};if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
 if(engine===chromium)options.args=['--no-sandbox'];
 const browser=await engine.launch(options);let p=null,phase='startup';
 try{
  const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844},acceptDownloads:true});
  p=await ctx.newPage();const errors=[];p.on('pageerror',e=>errors.push(e.message));
  // Every post below hits the actual fixture via the app's own controls.
  const posts=[];p.on('response',r=>{if(r.request().method()==='POST'&&r.url().includes('/bank/'))posts.push({url:r.url(),status:r.status()})});
  const b=(nm,root=p)=>root.getByRole('button',{name:nm,exact:true});
  const heading=nm=>p.getByRole('heading',{name:nm,exact:true});
  const rows=()=>p.locator('.bank-list .bank-table tbody tr');
  const metric=(label,root=p)=>root.locator('.bank-metric').filter({has:p.getByText(label,{exact:true})}).locator('strong');
  const money=async (label,expected,root=p)=>{const actual=(await metric(label,root).innerText()).replace(/\s/g,'');assert.equal(actual,expected)};
  // A nested native select can include option text in Playwright getByLabel's
  // exact string matcher. Locate the real labelled control by direct label text,
  // then prove the browser's native label association, visibility and enabled state.
  async function labelledSelect(root,label){
   const select=root.locator('xpath=.//label[normalize-space(text()[1])='+JSON.stringify(label)+']/select');
   await select.waitFor({state:'visible'});assert.equal(await select.count(),1,label);
   assert.ok(await select.isEnabled(),label);
   assert.ok(await select.evaluate((n,l)=>n.tagName==='SELECT'&&Array.from(n.labels||[]).some(x=>Array.from(x.childNodes).filter(t=>t.nodeType===3).map(t=>t.textContent).join('').trim()===l),label),'Native label association missing: '+label);
   return select;
  }
  async function login(page,role){await page.goto(url);await page.getByLabel('Логин').fill(role);await page.getByLabel('Пароль').fill('synthetic-test-password-2026');await b('Войти',page).click();await page.getByRole('combobox',{name:'Организация'}).selectOption({label:'Синтетическая организация'});await page.getByRole('heading',{name:'Главная',exact:true}).waitFor();}
  async function nav(page){
   // The loading skeleton already has the Главная heading and a menu button.
   // Wait for the actual dashboard journal render (and the loading panel gone),
   // rather than clicking that button while the app intentionally gates navigation.
   await page.locator('main .jr-toolbar').waitFor({state:'visible'});
   await page.locator('main .skeleton').waitFor({state:'detached'});
   const menu=b('Открыть меню',page);assert.ok(await menu.isEnabled());await menu.click();
   const drawer=page.getByRole('dialog',{name:'Меню'});await drawer.waitFor({state:'visible'});
   await b('Банк и выписки',drawer).click();
   await page.getByRole('heading',{name:'Банк и выписки',exact:true}).waitFor();
   await page.getByRole('combobox',{name:'Расчётный счёт'}).waitFor();
  }
  async function layout(label,ctl){
   for(const [width,height] of sizes){
    await p.setViewportSize({width,height});await p.evaluate(()=>{window.scrollTo(0,0);const d=document.querySelector('dialog.bank-import-dialog[open]');if(d)d.scrollTop=0;return new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))});
    const geo=await p.evaluate(()=>{
     const rd=n=>n.getBoundingClientRect().toJSON(),d=document.querySelector('dialog.bank-import-dialog[open]'),actions=d?.querySelector('.bank-import-actions'),hh=document.querySelector('.mini-mobilebar');
     const h1=document.querySelector('main .mini-header h1');return {w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,vh:innerHeight,dialog:d?rd(d):null,actions:actions?rd(actions):null,header:hh?.getClientRects().length?rd(hh):null,heading:h1?.getClientRects().length?rd(h1):null,dialogScroll:d?{height:d.clientHeight,content:d.scrollHeight}:null};
    });
    assert.ok(geo.scroll<=geo.w+1,JSON.stringify(geo));
    if(geo.dialog){assert.ok(geo.dialog.left>=-1&&geo.dialog.right<=geo.w+1&&geo.dialog.top>=-1&&geo.dialog.bottom<=geo.vh+1,JSON.stringify(geo));assert.ok(geo.dialogScroll.height>0&&geo.dialogScroll.content>=geo.dialogScroll.height,JSON.stringify(geo));}
    if(!geo.dialog&&geo.heading){assert.ok(geo.heading.left>=-1&&geo.heading.right<=geo.w+1&&geo.heading.height>=16,JSON.stringify(geo));if(geo.header)assert.ok(geo.heading.top>=geo.header.bottom-1,JSON.stringify(geo))}
    if(ctl){await ctl.scrollIntoViewIfNeeded();await ctl.click({trial:true});}
    await p.screenshot({path:path.join(proof,`${label}-${process.env.MINI_BROWSER||'chromium'}-${width}.png`),fullPage:true});
   }
   await p.setViewportSize({width:390,height:844});
  }
  async function showPeriod(from,to,count){
   await p.locator('.bank-period input[name="from"]').fill(from);await p.locator('.bank-period input[name="to"]').fill(to);
   const response=p.waitForResponse(r=>r.url().includes('/bank/journal?')&&r.url().includes('from='+from)&&r.url().includes('to='+to));
   await b('Показать').click();const res=await response;assert.equal(res.status(),200);
   await p.waitForFunction(n=>document.querySelector('.bank-page-count')?.textContent.endsWith('по выпискам: '+n),count);assert.equal(await rows().count(),count);
  }
  const dialog=p.getByRole('dialog',{name:'Импорт выписки'});
  // Observe actual HTTP status plus the application's awaited, rendered result.
  // Never rely on Chromium inspector retention of a fetch response body. Exact
  // API fields and final persisted financial invariants are checked independently
  // by the HTTPS fixture and database readback, not a mocked browser response.
  async function preview(fn,expected,fresh=null,existing=null){
   await b('Загрузить выписку').click();await dialog.getByLabel('Файл банковской выписки').setInputFiles(path.join(files,fn));
   const response=p.waitForResponse(r=>r.url().includes('/bank/preview?')&&r.request().method()==='POST');await b('Проверить выписку',dialog).click();
   const res=await response;assert.equal(res.status(),expected);
   if(expected===200){
    await metric('Новые операции',dialog).waitFor({state:'visible'});
    await money('Новые операции',String(fresh),dialog);await money('Уже сохранены',String(existing),dialog);
    await money('Новые без связи',String(fresh),dialog);
   }else{
    await dialog.getByText('Пересекающиеся выписки отличаются по операциям или остаткам. Новые данные не записаны.',{exact:true}).waitFor();
    assert.equal(await dialog.locator('.bank-import-metrics').count(),0);
   }
  }
  async function confirm(button,expected){const response=p.waitForResponse(r=>r.url().includes('/bank/commit?')&&r.request().method()==='POST');await b(button,dialog).click();const res=await response;assert.equal(res.status(),201);await dialog.waitFor({state:'detached'});await p.getByText(expected===2?'Выписка загружена: 2 новые операции.':'Выписка загружена: 1 новая операция.',{exact:true}).waitFor();await p.waitForFunction(n=>document.querySelector('.bank-page-count')?.textContent.endsWith('по выпискам: '+n),expected===2?2:3);}
  phase='owner login and bank journal';await login(p,'owner');await nav(p);await b('Загрузить выписку').waitFor();
  const select=p.getByRole('combobox',{name:'Расчётный счёт'});assert.equal(await select.locator('option').count(),2);
  await layout('bank-empty',b('Загрузить выписку'));
  phase='initial statement preview and import';await preview('first.txt',200,2,0);assert.equal(posts.filter(r=>r.url.includes('/bank/commit?')).length,0);
  await b('Подтвердить 2 новые операции',dialog).waitFor();await layout('bank-preview',b('Подтвердить 2 новые операции',dialog));await confirm('Подтвердить 2 новые операции',2);
  assert.equal(await rows().count(),2);await money('Конечный остаток','102₽');await layout('bank-journal',b('Списания'));
  await b('Списания').click();assert.equal(await rows().count(),0);await b('Все операции').click();assert.equal(await rows().count(),2);
  const search=p.getByRole('searchbox',{name:'Поиск по текущей странице'});await search.fill('нет-синтетического-совпадения');assert.equal(await rows().count(),0);await search.fill('');assert.equal(await rows().count(),2);
  phase='exact repeat';await preview('repeat.txt',200,0,2);assert.equal(await b('Подтвердить выписку',dialog).count(),0);await b('Закрыть',dialog).last().click();await dialog.waitFor({state:'detached'});assert.equal(posts.filter(r=>r.url.includes('/bank/commit?')).length,1);
  phase='overlap import';await preview('overlap.txt',200,1,2);await b('Подтвердить 1 новую операцию',dialog).waitFor();await confirm('Подтвердить 1 новую операцию',1);await money('Конечный остаток','101₽');
  phase='conflicting statement';await preview('conflict.txt',409);await b('Отмена',dialog).click();await dialog.waitFor({state:'detached'});assert.equal(posts.filter(r=>r.url.includes('/bank/commit?')).length,2);
  phase='period/account selection';await showPeriod('2026-01-03','2026-01-04',1);await money('Начальный остаток','102₽');
  const active=await select.inputValue();const historic=await select.locator('option').evaluateAll((opts,a)=>opts.find(o=>o.value!==a).value,active);
  const pastResponse=p.waitForResponse(r=>r.url().includes('/bank/journal?')&&r.url().includes('account='+historic));await select.selectOption(historic);assert.equal((await pastResponse).status(),200);await p.waitForFunction(()=>document.querySelector('.bank-page-count')?.textContent.endsWith('по выпискам: 0'));assert.equal(await b('Загрузить выписку').count(),0);await money('Конечный остаток','200₽');await layout('bank-historic');
  const currentResponse=p.waitForResponse(r=>r.url().includes('/bank/journal?')&&r.url().includes('account='+active));await select.selectOption(active);assert.equal((await currentResponse).status(),200);await b('Загрузить выписку').waitFor();await showPeriod('2026-01-01','2026-01-04',3);
  phase='reconciliation counterparty and period';await b('Подготовить расчёт сверки').click();await heading('Подготовить расчёт сверки').waitFor();const partySelect=await labelledSelect(p.locator('main'),'Контрагент');assert.equal(await partySelect.locator('option').count(),2);await partySelect.selectOption({label:name});assert.equal(await partySelect.locator('option:checked').innerText(),name);await p.getByLabel('Исходная дата остатка').fill('2026-01-01');await p.getByLabel('Период с').fill('2026-01-01');await p.getByLabel('Период по').fill('2026-01-04');await b('Загрузить источники').click();await heading('Проверка источников').waitFor();
  phase='reconciliation source review';await p.getByLabel('Подтверждённое исходное сальдо, ₽').fill('5.00');for(const label of ['Основание исходного сальдо','Подтверждение полного списка банковских счетов','Подтверждение полноты реализации','Подтверждение полноты прежних движений'])await p.getByLabel(label,{exact:true}).fill('Синтетическое подтверждение');
  const covers=p.getByLabel(/^Основание · /);assert.equal(await covers.count(),2);for(const n of await covers.all())await n.fill('Синтетическое полное покрытие');
  await p.getByText('Банк: разобрать каждую операцию · 3',{exact:true}).click();const allocations=p.locator('.rr-allocation');await allocations.first().waitFor();assert.equal(await allocations.count(),3);
  // Match real incoming/refund controls, not source-array order.
  const pay=[],refund=[];for(const a of await allocations.all()){const opts=await (await labelledSelect(a,'Решение')).locator('option').evaluateAll(n=>n.map(x=>x.value));(opts.includes('pay')?pay:refund).push(a);}
  assert.equal(pay.length,2);assert.equal(refund.length,1);
  for(const a of pay){await (await labelledSelect(a,'Решение')).selectOption('pay');await (await labelledSelect(a,'Контрагент')).selectOption({label:name});await a.getByLabel('Основание решения').fill('Синтетическая оплата');}
  const a=refund[0];await (await labelledSelect(a,'Решение')).selectOption('refund');await (await labelledSelect(a,'Контрагент')).selectOption({label:name});await a.getByLabel('Основание решения').fill('Синтетический возврат');const against=await labelledSelect(a,'Исходное поступление для возврата');assert.equal(await against.locator('option').count(),3);await against.selectOption({index:1});
  await layout('bank-reconcile-editor',b('Подтвердить решения'));
  phase='confirm/recheck/save frozen review';p.once('dialog',d=>d.accept());await b('Подтвердить решения').click();await heading('Решения подтверждены').waitFor();assert.equal(await b('Сохранить расчёт').isDisabled(),true);await b('Проверить подтверждение').click();await p.waitForFunction(()=>Array.from(document.querySelectorAll('button')).some(x=>x.textContent.trim()==='Сохранить расчёт'&&!x.disabled));
  await b('Сохранить расчёт').click();await heading('Сохранённый расчёт сверки').waitFor();await p.getByText('НЕ АКТ · НЕ ПОДПИСАН',{exact:true}).waitFor();await money('Начальное сальдо','5₽');await money('Дебет','1₽');await money('Кредит','2₽');await money('Конечное сальдо','4₽');await layout('bank-reconcile-saved',b('Предварительный расчёт PDF'));
  phase='preliminary PDF download';const download=p.waitForEvent('download');const pdfResponse=p.waitForResponse(r=>r.url().endsWith('/preview.pdf'));await b('Предварительный расчёт PDF').click();const pr=await pdfResponse;assert.equal(pr.status(),200);assert.equal(pr.headers()['content-type'],'application/pdf');const dl=await download;assert.equal(dl.suggestedFilename(),'predvaritelnyy-raschet-sverki.pdf');const pdf=path.join(proof,`bank-preview-${process.env.MINI_BROWSER||'chromium'}.pdf`);await dl.saveAs(pdf);const raw=fs.readFileSync(pdf);assert.equal(raw.subarray(0,5).toString(),'%PDF-');const txt=cp.execFileSync('pdftotext',['-layout',pdf,'-'],{encoding:'utf8'});assert.match(txt,/НЕ АКТ · НЕ ПОДПИСАН/);assert.match(txt,/Сальдо на конец: 4,00/);await p.getByText('Предварительный PDF подготовлен. НЕ АКТ · НЕ ПОДПИСАН.',{exact:true}).waitFor();
  // Fresh viewer/editor sessions must be scoped independently. Editor can
  // preview but viewer cannot even reach mutation controls.
  phase='viewer/editor role quadrature';for(const role of ['viewer','editor']){const c=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844}});const page=await c.newPage();page.on('pageerror',e=>errors.push(e.message));await login(page,role);await nav(page);await page.locator('.bank-metrics').waitFor();assert.equal(await b('Загрузить выписку',page).count(),role==='editor'?1:0);assert.equal(await b('Подготовить расчёт сверки',page).count(),role==='editor'?1:0);await c.close();}
  assert.equal(errors.length,0,errors.join('\n'));console.log('BANK_FULL_BROWSER_OK',process.env.MINI_BROWSER||'chromium','390/720/1440 layouts; account switching; confirmation and exact duplicate/overlap/conflict; roles; actual saved preliminary PDF');
 }catch(e){
  console.error('BANK_BROWSER_FAILURE_PHASE',phase);
  if(p&&!p.isClosed())try{console.error('BANK_BROWSER_SYNTHETIC_DOM',JSON.stringify(await p.evaluate(()=>({headings:Array.from(document.querySelectorAll('main h1,main h2,dialog[open] h2')).map(x=>x.textContent.trim()).slice(0,20),labels:Array.from(document.querySelectorAll('main label.mini-label')).slice(0,30).map(l=>({direct:Array.from(l.childNodes).filter(t=>t.nodeType===3).map(t=>t.textContent).join('').trim(),select:l.querySelector('select')?.name||null,optionCount:l.querySelector('select')?.options.length??null})),status:Array.from(document.querySelectorAll('main .bank-import-status,dialog[open] .bank-import-status,#notice')).map(x=>x.textContent.trim()).filter(Boolean)}))))}catch(err){console.error('BANK_BROWSER_DIAGNOSTIC_UNAVAILABLE',String(err))}
  throw e;
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
