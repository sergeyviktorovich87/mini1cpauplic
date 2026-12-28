const {chromium,webkit}=require('playwright'),assert=require('node:assert/strict');
const engine=process.env.MINI_BROWSER==='webkit'?webkit:chromium,opts={headless:true};if(engine===chromium)opts.args=['--no-sandbox'];
(async()=>{const browser=await engine.launch(opts);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844}}),p=await ctx.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));
 const b=(name,root=p)=>root.getByRole('button',{name,exact:true});
 const ready=async name=>{await p.getByRole('heading',{name,exact:true}).waitFor();await p.waitForFunction(()=>!document.querySelector('.skeleton')&&!document.querySelector('#app').hidden&&!document.querySelector('[data-busy="1"]'))};
 const response=path=>p.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith(path));
 await p.goto('https://localhost:18443/');await p.getByLabel('Логин').fill('a');await p.getByLabel('Пароль').fill('test-demo-password-A1');await b('Войти').click();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'A'});await ready('Главная');
 await b('Открыть меню').click();await b('Счета',p.getByRole('dialog',{name:'Меню'})).click();await ready('Счета');await b('Новый счёт').click();await ready('Новый счёт');
 await p.locator('select[name="party"]').selectOption({label:'Покупатель'});await p.getByLabel('Номер (пусто — автоматически)',{exact:true}).fill('91');
 await b('Добавить позицию').click();const line=p.getByRole('dialog',{name:'Новая позиция'});await line.waitFor();await line.getByLabel('Позиция',{exact:true}).fill('Синтетические работы 2025');await line.getByLabel('Цена, ₽',{exact:true}).fill('120');await b('Готово',line).click();await line.waitFor({state:'detached'});
 const terms=async()=>{await p.getByRole('heading',{name:'Условия оплаты',exact:true}).waitFor();const vat=p.locator('select[name="vat"]');assert.ok(await vat.isVisible());return vat};
 let vat=await terms();assert.equal(await vat.inputValue(),'none');await vat.selectOption('20');assert.match(await vat.locator('option:checked').textContent(),/20%.*до 2026/);
 for(const width of [320,390,720]){await p.setViewportSize({width,height:844});assert.ok(await vat.evaluate(el=>el.getBoundingClientRect().right<=innerWidth+1&&el.getBoundingClientRect().left>=0))}
 let pending=response('/drafts');await b('Сохранить черновик').click();let r=await pending;assert.equal(r.status(),201);assert.equal(r.request().postDataJSON().invoice.vat,'20');assert.equal((await r.json()).vat_total,2000);await ready('Счета');
 await b('Открыть черновик № 91').click();await ready('Черновик');vat=await terms();assert.equal(await vat.inputValue(),'20');await vat.selectOption('none');
 let changed=0;p.on('request',req=>{if(req.method()==='POST'&&new URL(req.url()).pathname.endsWith('/drafts'))changed++});
 const dialogPromise=p.waitForEvent('dialog');const canceled=b('Сохранить черновик').click();const dialog=await dialogPromise;assert.match(dialog.message(),/20%/);await dialog.dismiss();await canceled;assert.equal(changed,0);await ready('Черновик');
 p.once('dialog',d=>d.accept());pending=response('/drafts');await b('Сохранить черновик').click();r=await pending;assert.equal(r.status(),201);assert.equal(r.request().postDataJSON().confirm_historical_vat_change,true);assert.equal((await r.json()).vat_total,0);await ready('Счета');
 await b('Открыть черновик № 91').click();await ready('Черновик');vat=await terms();assert.equal(await vat.inputValue(),'none');assert.deepEqual(errors,[]);
 console.log('HISTORICAL_VAT_BROWSER_OK');
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
