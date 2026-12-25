const {chromium,webkit}=require('playwright'),assert=require('node:assert/strict');
const engine=process.env.MINI_BROWSER==='webkit'?webkit:chromium;
const options={headless:true};if(engine===chromium)options.args=['--no-sandbox'];
(async()=>{const browser=await engine.launch(options);
try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:320,height:640}});
 const p=await ctx.newPage(), requests=[], errors=[];p.on('request',r=>requests.push([new URL(r.url()).pathname,r.method()]));p.on('pageerror',e=>errors.push(e.message));
 const b=name=>p.getByRole('button',{name,exact:true}),login=p.getByLabel('Логин',{exact:true}),password=p.getByLabel('Пароль',{exact:true});
 await p.goto('https://localhost:18443/');await p.getByRole('heading',{name:'Вход в систему',exact:true}).waitFor();await login.waitFor();
 assert.equal(await password.getAttribute('type'),'password');assert.equal(await login.getAttribute('placeholder'),'Ваш логин');assert.equal(await password.getAttribute('placeholder'),'Ваш пароль');assert.equal(await login.getAttribute('autocomplete'),'username');assert.equal(await password.getAttribute('autocomplete'),'current-password');
 // Auth changes may not be sent on preview, rotation, or password reveal.
 async function geometry(width,height){
  await p.setViewportSize({width,height});
  const r=await p.evaluate(()=>{let a=document.querySelector('.login-scene'),f=document.querySelector('.login-card'),brand=document.querySelector('.login-side'),art=document.querySelector('.login-brand-art'),s=getComputedStyle(art);const box=n=>{const r=n.getBoundingClientRect();return {left:r.left,right:r.right,width:r.width,top:r.top,bottom:r.bottom}};return {w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,f:box(f),brand:box(brand),background:s.backgroundImage,display:s.display,inputs:[...a.querySelectorAll('input,button')].map(e=>({...box(e),h:e.getBoundingClientRect().height}))}});
  assert.ok(r.scroll<=r.w+1,JSON.stringify(r));assert.ok(r.f.width<=361&&r.f.left>=0&&r.f.right<=width,JSON.stringify(r));
  assert.ok(r.inputs.every(e=>e.left>=-1&&e.right<=width+1&&e.h>=44),JSON.stringify(r));
  assert.equal(r.display!=='none'&&r.background.includes('login-landscape.svg'),width>=650);if(width>=650)assert.ok(r.f.left>width*.28&&r.brand.right<=r.f.left,JSON.stringify(r));
  if(width>=1024)assert.ok(r.brand.right<r.f.left,JSON.stringify(r));
  await b('Войти').scrollIntoViewIfNeeded();assert.ok(await b('Войти').isVisible());assert.ok(await p.getByText('Вход в личный рабочий аккаунт',{exact:true}).isVisible());
  if(process.env.MINI_LOGIN_SCREENSHOTS){await p.evaluate(()=>scrollTo(0,0));await p.screenshot({path:process.env.MINI_LOGIN_SCREENSHOTS+'/login-'+(process.env.MINI_BROWSER||'chromium')+'-'+width+'x'+height+'.png'})}
 }
 for(const [w,h] of [[320,640],[390,844],[720,900],[840,380],[1440,900]])await geometry(w,h);
 const artwork=await p.request.get('https://localhost:18443/login-landscape.svg');assert.ok(artwork.ok());assert.match(artwork.headers()['content-type'],/^image\/svg\+xml/);assert.match(await artwork.text(),/<svg\b/);
 await login.fill('a');await password.fill('synthetic-preview-only');await b('Показать введённое').click();assert.equal(await password.getAttribute('type'),'text');assert.equal(await password.inputValue(),'synthetic-preview-only');assert.equal(await b('Скрыть введённое').getAttribute('aria-pressed'),'true');
 // Simulate the app going to the background on a Fold without relying on OS visibility APIs.
 await p.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))});
 assert.equal(await password.getAttribute('type'),'password');assert.equal(await password.inputValue(),'synthetic-preview-only');assert.equal(await b('Показать введённое').getAttribute('aria-pressed'),'false');
 assert.ok(!requests.some(([u,m])=>m==='POST'),JSON.stringify(requests));
 // Explicit submit of a wrong password remains on login, visible recovery, no secret displayed.
 await password.fill('bad-test-password');await b('Войти').click();await p.getByText('Неверный логин или пароль.',{exact:true}).waitFor();assert.equal(await password.getAttribute('type'),'password');
 await password.fill('test-demo-password-A1');await b('Войти').click();await p.getByRole('combobox',{name:'Организация'}).waitFor();assert.equal(await p.locator('.login-scene').count(),0);
 const meta=await p.locator('meta[name=theme-color]').getAttribute('content');assert.equal(meta,'#f5f5fa');
 await b('Выйти').click();await p.getByRole('heading',{name:'Вход в систему',exact:true}).waitFor();assert.equal(await password.inputValue(),'');assert.equal(await p.evaluate(()=>localStorage.length),0);
 assert.deepEqual(errors,[]);console.log('LOGIN_BROWSER_OK narrow, Fold, short landscape, desktop, visibility, password reveal, rejection, login/logout');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
