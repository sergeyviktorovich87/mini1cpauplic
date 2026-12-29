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
 const back=async(label)=>{const a=button(label);if(await a.isVisible())await a.click();else await button('Назад',p.locator('.mini-mobilebar')).click()};

 const dashboardLayout=async(expectedBuiltIn,label)=>{
  for(const [width,height] of [[320,780],[390,844],[720,900],[1440,900]]){
   await p.setViewportSize({width,height});await noOverflow();
   assert.equal(await p.locator('.work-metric').count(),0);
   assert.equal(await p.locator('.work-panorama').count(),0);
   assert.ok(await p.locator('.jr-filters').isVisible()&&await p.locator('.jr-tabs').isVisible());
   const grid=await p.locator('.jr-filters').evaluate(e=>{const r=[...e.children].map(c=>c.getBoundingClientRect());return {twoColumns:Math.abs(r[1].top-r[2].top)<2&&r[2].left>=r[1].right,overflow:e.scrollWidth>e.clientWidth+1}});
   assert.ok(grid.twoColumns&&!grid.overflow,JSON.stringify(grid));
   await p.evaluate(()=>window.scrollTo(0,0));await p.waitForFunction(()=>!busy);
   if(width<=760)await p.waitForFunction(()=>document.querySelector('.jr-bar')?.hasAttribute('data-mini-at-top'));
   // Actual computed panel alpha, not inherited opacity on text or actions.
   const glass=await p.evaluate(()=>{
    const root=getComputedStyle(document.documentElement),alpha=c=>{const parts=c.match(/[\d.]+/g).map(Number);return parts.length===4?parts[3]:1};
    const targets=[...document.querySelectorAll('.jr-tabs,.jr-list,.jr-find,.jr-filter,.jr-chips button[aria-pressed=false]')];
    const mobile=document.querySelector('.jr-bar');if(mobile?.offsetHeight)targets.push(mobile);
    const list=getComputedStyle(document.querySelector('.jr-list')),a=alpha(list.backgroundColor),rgb=list.backgroundColor.match(/[\d.]+/g).map(Number).slice(0,3);
    // Conservative extremes of the existing tinted waterfront/photo backgrounds
    // (black source in light; white source in dark), valid independent of crop/blur.
    const back=root.colorScheme==='dark'?[133,138,150]:[143,146,151];
    const blended=rgb.map((v,i)=>v*a+back[i]*(1-a));
    const channels=hex=>hex.match(/[a-f0-9]{2}/gi).map(v=>parseInt(v,16));
    const lum=rgb=>rgb.map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
    const contrastOf=(foreground,background)=>{const x=lum(foreground),y=lum(background);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
    // Test the whole allowed opacity range at its lowest endpoint, including
    // header tint (5%) and hovered/focused rows (8%) against the same worst-case
    // backdrop. Normal-size secondary text must remain readable there too.
    const endpoint=a<.8?.55:.8;const worst=rgb.map((v,i)=>v*endpoint+back[i]*(1-endpoint)),accent=channels(list.getPropertyValue('--accent').trim());
    const tint=weight=>worst.map((v,i)=>v*(1-weight)+accent[i]*weight);
    const contrast=['--ink','--muted','--sub','--accent-dark'].flatMap(k=>[blended,worst,tint(.05),tint(.08)].map(background=>contrastOf(channels(list.getPropertyValue(k).trim()),background)));
    return {expected:Number(root.getPropertyValue('--panel-opacity')),targets:targets.map(n=>[n.className,alpha(getComputedStyle(n).backgroundColor),Number(getComputedStyle(n).opacity)]),primary:alpha(getComputedStyle(document.querySelector('.jr-chips button[aria-pressed=true]')).backgroundColor),input:Number(getComputedStyle(document.querySelector('.jr-find input')).opacity),contrast};
   });
   assert.ok(glass.targets.every(([,a,o])=>Math.abs(a-glass.expected)<.01&&o===1),JSON.stringify(glass));assert.equal(glass.primary,1);assert.equal(glass.input,1);assert.ok(glass.contrast.every(r=>r>=4.5),JSON.stringify(glass));

   assert.equal(await p.evaluate(()=>{const s=getComputedStyle(document.body,'::before');return s.display!=='none'&&s.backgroundImage.includes('login-waterfront.webp')}),expectedBuiltIn);
   const action=p.locator('.mini-header .mini-page-action');if(await action.count())assert.equal(await action.evaluate(e=>getComputedStyle(e).position),'static');
   if(process.env.MINI_INVOICE_SCREENSHOTS)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+'/dashboard-'+label+'-'+(process.env.MINI_BROWSER||'chromium')+'-'+width+'.png'});
   const drawer=await button('Открыть меню').isVisible();if(drawer)await button('Открыть меню').click();
   const side=drawer?p.getByRole('dialog',{name:'Меню'}):p.locator('.mini-side');await side.waitFor();
   assert.equal(await side.locator('.side-nav-divider').count(),1);assert.equal(await side.locator('.side-landscape').count(),0);assert.equal(await side.locator('nav').getByRole('button').count(),6);
   assert.equal(await side.getByRole('button',{name:'Настройки',exact:true}).count(),1);assert.equal(await side.getByText('Мой аккаунт',{exact:true}).count(),1);assert.equal(await side.getByRole('combobox',{name:'Организация'}).count(),1);
   assert.ok(await side.locator('.side-fixed').evaluate(e=>e.getBoundingClientRect().bottom<=innerHeight+1&&e.getBoundingClientRect().top>=0));assert.equal(await side.locator('.side-scroll').evaluate(e=>getComputedStyle(e).overflowY),'auto');
   const sideBuiltIn=await side.locator('.side-scroll').evaluate(e=>getComputedStyle(e.closest('.drawer-inner,.mini-side')).backgroundImage.includes('login-waterfront.webp'));assert.equal(sideBuiltIn,expectedBuiltIn);
   if(process.env.MINI_INVOICE_SCREENSHOTS&&drawer)await p.screenshot({path:process.env.MINI_INVOICE_SCREENSHOTS+'/sidebar-'+label+'-'+(process.env.MINI_BROWSER||'chromium')+'-'+width+'.png'});
   if(drawer)await button('Закрыть меню',side).click();await noOverflow();
  }
  await p.setViewportSize({width:320,height:780});
 };
 await p.goto('https://localhost:18443/');await signIn('a','test-demo-password-A1','A');assert.equal((await state()).theme,null);await dashboardLayout(true,'default');
 await menu('Оформление');await heading('Оформление');await button('Тёмная').click();await button('Синий').click();await button('Компактная').click();await p.getByRole('slider',{name:'Размер текста'}).press('End');await p.getByRole('slider',{name:'Непрозрачность панелей'}).press('Home');
 assert.equal((await state()).theme,null);assert.equal(await p.locator('.appearance-preview').getAttribute('data-mini-theme'),'dark');assert.equal(await p.locator('.appearance-preview').getAttribute('data-mini-opacity'),'55');assert.equal(await p.getByRole('slider',{name:'Непрозрачность панелей'}).getAttribute('aria-valuetext'),'55%');
 await save();assert.deepEqual(await state(),{theme:'dark',accent:'blue',size:'125',density:'compact',photo:false});assert.equal(await p.locator('html').getAttribute('data-mini-opacity'),'55');
 for(const width of [320,390,1440]){await p.setViewportSize({width,height:844});await noOverflow()}
 await back('К настройкам');await heading('Настройки');await back('К работе');await heading('Главная');await dashboardLayout(true,'dark-builtin');await menu('Оформление');await heading('Оформление');
 await p.setViewportSize({width:390,height:844});await p.locator('input[type="file"]').setInputFiles('web/icon-512.png');await button('Удалить фото').waitFor();await p.locator('.appearance-preview-photo:not([hidden])').waitFor();await save();await p.locator('.appearance-global-photo:not([hidden])').waitFor();assert.equal((await state()).photo,true);
 assert.deepEqual(writes.map(x=>new URL(x).pathname),['/api/v1/login']);assert.deepEqual(external,[]);
 // Retain same owner's preferences across reload; never paint on a different user's login/organization.
 await p.reload();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'A'});await heading('Главная');await p.locator('.appearance-global-photo:not([hidden])').waitFor();assert.equal((await state()).theme,'dark');await noOverflow();await dashboardLayout(false,'dark-custom');assert.equal(await p.locator('html').getAttribute('data-mini-opacity'),'55');await p.evaluate(()=>document.documentElement.dataset.miniTheme='light');await dashboardLayout(false,'light-custom-low-opacity');await p.evaluate(()=>document.documentElement.dataset.miniTheme='dark');
 await menu('Выйти');await button('Войти').waitFor();assert.equal((await state()).theme,null);assert.equal((await state()).photo,false);
 await signIn('b','test-demo-password-B2','B');assert.equal((await state()).theme,null);assert.equal((await state()).photo,false);await menu('Выйти');await button('Войти').waitFor();
 await signIn('a','test-demo-password-A1','A');await p.locator('.appearance-global-photo:not([hidden])').waitFor();await menu('Оформление');await heading('Оформление');
 // The reset action is a draft preview, not persisted until Apply.
 await button('По умолчанию').click();assert.equal((await state()).theme,'dark');assert.equal(await p.locator('.appearance-preview').getAttribute('data-mini-theme'),'light');await save();assert.equal((await state()).theme,null);assert.equal((await state()).photo,false);
 await button('Системная').click();await save();await p.emulateMedia({colorScheme:'dark'});await p.waitForFunction(()=>document.documentElement.getAttribute('data-mini-theme')==='dark');await p.emulateMedia({colorScheme:'light'});await p.waitForFunction(()=>document.documentElement.getAttribute('data-mini-theme')==='light');
 await button('По умолчанию').click();await save();assert.equal((await state()).theme,null);
 await button('Без фона').click();await save();await back('К настройкам');await heading('Настройки');await back('К работе');await heading('Главная');await dashboardLayout(false,'plain');await menu('Оформление');await heading('Оформление');await button('По умолчанию').click();await save();
 assert.ok(p.url().startsWith('https://localhost:18443/'));assert.deepEqual(external,[]);assert.deepEqual(errors,[]);
 console.log('APPEARANCE_BROWSER_OK: strict HTTPS/CSP, preview, dark/system, 320/390/1440, local photo, reload, logout, independent account, reset, no writes beyond auth');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
