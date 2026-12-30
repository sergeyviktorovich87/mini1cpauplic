const {chromium,webkit}=require('playwright'),assert=require('node:assert/strict');
const engine=process.env.MINI_BROWSER==='webkit'?webkit:chromium;
const options={headless:true};if(engine===chromium)options.args=['--no-sandbox'];
if(process.env.MINI_BROWSER_EXECUTABLE)options.executablePath=process.env.MINI_BROWSER_EXECUTABLE;
(async()=>{const browser=await engine.launch(options);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844},acceptDownloads:true}),p=await ctx.newPage(),errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 const b=(name,root=p)=>root.getByRole('button',{name,exact:true});
 const h=async name=>{await p.getByRole('heading',{name,exact:true}).waitFor();await p.waitForFunction(()=>!document.querySelector('.skeleton')&&!document.querySelector('#app').hidden&&!Array.from(document.querySelectorAll('button')).some(x=>x.dataset.busy==='1'))};
 await p.goto(process.env.MINI_LAYOUT_TEST_URL||'https://localhost:18443/');await p.getByLabel('Логин').fill('a');await p.getByLabel('Пароль').fill('test-demo-password-A1');await b('Войти').click();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'A'});await h('Главная');
 await b('Открыть меню').click();await b('Настройки',p.getByRole('dialog',{name:'Меню'})).click();await h('Настройки');await b('Печатные формы').click();await h('Печатные формы');
 await p.getByLabel('Печать X, мм',{exact:true}).fill('135');
 const old=await p.evaluate(async()=>{const s=await(await fetch('/api/v1/session')).json();return (await(await fetch('/api/v1/orgs/'+s.organizations[0].id+'/print-layouts')).json()).forms.invoice.layout});
 assert.equal(old,null);
 await p.getByLabel('Печать X, мм',{exact:true}).fill('1');assert.equal(await b('Сохранить макет').isEnabled(),false);
 await p.getByLabel('Печать X, мм',{exact:true}).fill('135');assert.equal(await b('Сохранить макет').isEnabled(),true);
 const download=p.waitForEvent('download');await b('PDF-предпросмотр').click();const d=await download;assert.equal(d.suggestedFilename(),'layout-sample.pdf');
 await b('Сохранить макет').click();await h('Печатные формы');assert.equal(await p.getByLabel('Печать X, мм',{exact:true}).inputValue(),'135.0');
 await p.getByLabel('Форма',{exact:true}).selectOption('upd2-copy');assert.equal(await p.getByLabel('Печать X, мм',{exact:true}).inputValue(),'80.0');
 await p.getByLabel('Форма',{exact:true}).selectOption('invoice');assert.equal(await p.getByLabel('Печать X, мм',{exact:true}).inputValue(),'135.0');
 const mark=p.getByRole('button',{name:'Переместить Печать',exact:true});await mark.focus();await mark.press('ArrowRight');assert.equal(await p.getByLabel('Печать X, мм',{exact:true}).inputValue(),'136.0');
 await b('Сбросить').click();assert.equal(await p.getByLabel('Печать X, мм',{exact:true}).inputValue(),'130.0');
 for(const width of [320,390,720,1440]){await p.setViewportSize({width,height:900});const m=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,controls:document.querySelector('.layout-fields').scrollWidth,available:document.querySelector('.layout-fields').clientWidth}));assert.ok(m.scroll<=m.w+1,JSON.stringify(m));assert.ok(m.controls<=m.available+1,JSON.stringify(m));
 if(process.env.MINI_LAYOUT_SCREEN_DIR)await p.screenshot({path:process.env.MINI_LAYOUT_SCREEN_DIR+'/layout-'+width+'.png',fullPage:true});
 }
 assert.deepEqual(errors,[]);console.log('PRINT_LAYOUT_BROWSER_OK owner, invalid geometry, actual preview PDF, save, form scope, keyboard, reset, 320/390/720/1440');
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
