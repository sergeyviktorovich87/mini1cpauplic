// Actual HTTPS UI + CSP + synthetic DB. No real user data, no external traffic.
const {chromium,webkit}=require('playwright'),assert=require('node:assert/strict');
const engine=process.env.MINI_BROWSER==='webkit'?webkit:chromium,options={headless:true};
if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
if(engine===chromium)options.args=['--no-sandbox'];
(async()=>{const browser=await engine.launch(options);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:320,height:780},colorScheme:'light'});
 const p=await ctx.newPage(),errors=[],writes=[],external=[];p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>{if(!r.url().startsWith('https://localhost:18443/'))external.push(r.url());if(r.method()==='POST')writes.push(r.url())});
 const button=(name,root=p)=>root.getByRole('button',{name,exact:true});
 const heading=async name=>{await p.getByRole('heading',{name,exact:true}).waitFor();await p.waitForFunction(()=>document.querySelector('#app')&&!document.querySelector('.skeleton')&&!document.querySelector('#app').hidden)};
 const signIn=async(name,password,org)=>{await p.getByLabel('Логин').fill(name);await p.getByLabel('Пароль').fill(password);await button('Войти').click();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:org});await heading('Главная')};
 const menu=async(name)=>{if(await button('Открыть меню').isVisible()){await button('Открыть меню').click();const drawer=p.getByRole('dialog',{name:'Меню'});await drawer.waitFor();await button('Настройки',drawer).click()}else await button('Настройки',p.locator('.mini-side')).click();await heading('Настройки');await p.locator('.settings-row').filter({has: p.getByText(name==='Выйти'?'Выйти из аккаунта':name,{exact:true})}).click()};
 const state=()=>p.evaluate(()=>({theme:document.documentElement.getAttribute('data-mini-theme'),accent:document.documentElement.getAttribute('data-mini-accent'),size:document.documentElement.getAttribute('data-mini-size'),density:document.documentElement.getAttribute('data-mini-density'),photo:!!document.querySelector('.appearance-global-photo:not([hidden])')}));
 const noOverflow=async()=>{const r=await p.evaluate(()=>({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,buttons:[...document.querySelectorAll('button')].filter(x=>x.offsetWidth&&x.offsetHeight).filter(x=>x.getBoundingClientRect().right>innerWidth+1||x.getBoundingClientRect().left< -1).map(x=>x.textContent.trim())}));assert.ok(r.scroll<=r.width+1,JSON.stringify(r));assert.deepEqual(r.buttons,[],JSON.stringify(r))};
 const save=async()=>{await button('Применить').click();await p.getByText('Оформление сохранено на этом устройстве.',{exact:true}).waitFor()};
 await p.goto('https://localhost:18443/');await signIn('a','test-demo-password-A1','A');assert.equal((await state()).theme,null);
 await menu('Оформление');await heading('Оформление');await button('Тёмная').click();await button('Синий').click();await button('Компактная').click();await p.getByRole('slider',{name:'Размер текста'}).press('End');await p.getByRole('slider',{name:'Непрозрачность панелей'}).press('Home');
 assert.equal((await state()).theme,null);assert.equal(await p.locator('.appearance-preview').getAttribute('data-mini-theme'),'dark');
 await save();assert.deepEqual(await state(),{theme:'dark',accent:'blue',size:'125',density:'compact',photo:false});
 for(const width of [320,390,1440]){await p.setViewportSize({width,height:844});await noOverflow()}
 await p.setViewportSize({width:390,height:844});await p.locator('input[type="file"]').setInputFiles('web/icon-512.png');await button('Удалить фото').waitFor();await p.locator('.appearance-preview-photo:not([hidden])').waitFor();await save();await p.locator('.appearance-global-photo:not([hidden])').waitFor();assert.equal((await state()).photo,true);
 assert.deepEqual(writes.map(x=>new URL(x).pathname),['/api/v1/login']);assert.deepEqual(external,[]);
 // Retain same owner's preferences across reload; never paint on a different user's login/organization.
 await p.reload();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'A'});await heading('Главная');await p.locator('.appearance-global-photo:not([hidden])').waitFor();assert.equal((await state()).theme,'dark');await noOverflow();
 await menu('Выйти');await button('Войти').waitFor();assert.equal((await state()).theme,null);assert.equal((await state()).photo,false);
 await signIn('b','test-demo-password-B2','B');assert.equal((await state()).theme,null);assert.equal((await state()).photo,false);await menu('Выйти');await button('Войти').waitFor();
 await signIn('a','test-demo-password-A1','A');await p.locator('.appearance-global-photo:not([hidden])').waitFor();await menu('Оформление');await heading('Оформление');
 // The reset action is a draft preview, not persisted until Apply.
 await button('По умолчанию').click();assert.equal((await state()).theme,'dark');assert.equal(await p.locator('.appearance-preview').getAttribute('data-mini-theme'),'light');await save();assert.equal((await state()).theme,null);assert.equal((await state()).photo,false);
 await button('Системная').click();await save();await p.emulateMedia({colorScheme:'dark'});await p.waitForFunction(()=>document.documentElement.getAttribute('data-mini-theme')==='dark');await p.emulateMedia({colorScheme:'light'});await p.waitForFunction(()=>document.documentElement.getAttribute('data-mini-theme')==='light');
 await button('По умолчанию').click();await save();assert.equal((await state()).theme,null);
 assert.ok(p.url().startsWith('https://localhost:18443/'));assert.deepEqual(external,[]);assert.deepEqual(errors,[]);
 console.log('APPEARANCE_BROWSER_OK: strict HTTPS/CSP, preview, dark/system, 320/390/1440, local photo, reload, logout, independent account, reset, no writes beyond auth');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
