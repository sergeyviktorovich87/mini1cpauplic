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
  await p.setViewportSize({width,height});await p.evaluate(()=>scrollTo(0,0));
  const r=await p.evaluate(()=>{const a=document.querySelector('.login-scene'),f=document.querySelector('.login-card'),photo=document.querySelector('.login-side'),content=document.querySelector('.login-content'),brand=document.querySelector('.login-brand'),art=document.querySelector('.login-brand-art'),s=getComputedStyle(art);const box=n=>{const r=n.getBoundingClientRect();return {left:r.left,right:r.right,width:r.width,top:r.top,bottom:r.bottom,height:r.height}};return {w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,f:box(f),photo:box(photo),content:box(content),brand:box(brand),art:box(art),background:s.backgroundImage,display:s.display,scheme:getComputedStyle(a).colorScheme,inputs:[...a.querySelectorAll('input,button')].map(e=>({...box(e),h:e.getBoundingClientRect().height}))}});
  assert.ok(r.scroll<=r.w+1,JSON.stringify(r));assert.ok(r.f.width<=561&&r.f.left>=0&&r.f.right<=width,JSON.stringify(r));
  assert.ok(r.inputs.every(e=>e.left>=-1&&e.right<=width+1&&e.h>=44),JSON.stringify(r));
  assert.equal(r.display!=='none'&&r.background.includes('login-waterfront.webp'),true);assert.ok(r.art.width>=r.photo.width-1&&r.art.height>=r.photo.height-1,JSON.stringify(r));
  if(width>=650){assert.equal(r.scheme,'light');assert.ok(r.photo.width>=width*.44&&r.photo.width<=width*.56&&r.photo.height>=height-1&&r.photo.right<=r.f.left&&r.brand.bottom<=r.f.top&&Math.abs(r.brand.left-r.f.left)<=4,JSON.stringify(r))}
  else{assert.equal(r.scheme,'dark');assert.ok(r.photo.width>=width-1&&r.photo.height>=176&&r.content.top<r.photo.bottom&&r.brand.bottom<r.content.top,JSON.stringify(r));if(height>=640)assert.ok(r.content.top>=height*.27&&r.content.top<=height*.38,JSON.stringify(r))}
  assert.equal(await login.count(),1);assert.equal(await password.count(),1);
  const support=await p.evaluate(()=>typeof PublicKeyCredential!=='undefined'&&!!navigator.credentials&&isSecureContext);assert.equal(await b('Войти по биометрии').count(),support?1:0);
  await b('Войти').scrollIntoViewIfNeeded();assert.ok(await b('Войти').isVisible());assert.ok(await p.getByText('Вход в личный рабочий аккаунт',{exact:true}).isVisible());
  if(process.env.MINI_LOGIN_SCREENSHOTS){await p.evaluate(()=>scrollTo(0,0));await p.screenshot({path:process.env.MINI_LOGIN_SCREENSHOTS+'/login-'+(process.env.MINI_BROWSER||'chromium')+'-'+width+'x'+height+'.png'})}
 }
 for(const [w,h] of [[320,640],[390,844],[720,900],[840,380],[1440,900]])await geometry(w,h);
 const artwork=await p.request.get('https://localhost:18443/login-waterfront.webp');assert.ok(artwork.ok());assert.match(artwork.headers()['content-type'],/^image\/webp/);const bytes=await artwork.body();assert.equal(bytes.subarray(0,4).toString('ascii'),'RIFF');assert.equal(bytes.subarray(8,12).toString('ascii'),'WEBP');
 const loaded=await p.evaluate(()=>new Promise((resolve,reject)=>{const a=new Image();a.onload=()=>resolve(a.naturalWidth>0&&a.naturalHeight>0);a.onerror=reject;a.src='/login-waterfront.webp'}));assert.equal(loaded,true);
 // Simulated keyboard: narrow visual viewport, password remains focusable and submit reachable by scroll.
 await p.setViewportSize({width:320,height:390});await password.focus();await password.scrollIntoViewIfNeeded();assert.equal(await password.evaluate(e=>document.activeElement===e),true);await b('Войти').scrollIntoViewIfNeeded();const submit=await b('Войти').boundingBox();assert.ok(submit.y>=-1&&submit.y+submit.height<=391);
 await p.emulateMedia({reducedMotion:'reduce'});assert.equal(await p.locator('.login-scene').evaluate(e=>getComputedStyle(e).animationName),'none');await p.emulateMedia({reducedMotion:'no-preference'});await p.setViewportSize({width:390,height:844});
 await login.fill('a');await password.fill('synthetic-preview-only');await b('Показать введённое').click();assert.equal(await password.getAttribute('type'),'text');assert.equal(await password.inputValue(),'synthetic-preview-only');assert.equal(await b('Скрыть введённое').getAttribute('aria-pressed'),'true');
 // Simulate the app going to the background on a Fold without relying on OS visibility APIs.
 await p.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))});
 assert.equal(await password.getAttribute('type'),'password');assert.equal(await password.inputValue(),'synthetic-preview-only');assert.equal(await b('Показать введённое').getAttribute('aria-pressed'),'false');
 assert.ok(!requests.some(([u,m])=>m==='POST'),JSON.stringify(requests));
 // Explicit submit of a wrong password remains on login, visible recovery, no secret displayed.
 await password.fill('bad-test-password');await b('Войти').click();await p.getByText('Неверный логин или пароль.',{exact:true}).waitFor();assert.equal(await password.getAttribute('type'),'password');
 await password.fill('test-demo-password-A1');await b('Войти').click();await p.getByRole('combobox',{name:'Организация'}).waitFor();assert.equal(await p.locator('.login-scene').count(),0);
 const chooser=p.locator('.org-chooser-scene'),orgSelect=p.getByRole('combobox',{name:'Организация',exact:true});
 await chooser.getByRole('heading',{name:'Выбор организации',exact:true}).waitFor();
 // A successful retry must clear the prior failed-login notice, not carry it to the organization chooser.
 assert.equal(await p.locator('#notice').textContent(),'');
 assert.equal(await orgSelect.evaluate(e=>e.tagName),'SELECT');assert.equal(await orgSelect.evaluate(e=>e.required),true);assert.equal(await orgSelect.inputValue(),'');assert.equal(await orgSelect.locator('option').first().textContent(),'Выберите организацию');
 assert.ok(await chooser.getByText('Выберите организацию, чтобы начать работу.',{exact:true}).isVisible());assert.ok(await b('Биометрия').isEnabled());assert.ok(await b('Выйти').isEnabled());
 const priorWrites=requests.filter(([,m])=>m==='POST').length;
 for(const [width,height] of [[320,640],[390,844],[720,900],[840,380],[1440,900]]){
  await p.setViewportSize({width,height});await p.evaluate(()=>scrollTo(0,0));
  const r=await chooser.evaluate(a=>{const box=n=>{const b=n.getBoundingClientRect();return {left:b.left,right:b.right,top:b.top,bottom:b.bottom,width:b.width,height:b.height}};const photo=a.querySelector('.login-side'),art=a.querySelector('.login-brand-art'),f=a.querySelector('.ws-chooser'),brand=a.querySelector('.login-brand');return {w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,f:box(f),photo:box(photo),brand:box(brand),art:box(art),background:getComputedStyle(art).backgroundImage,scheme:getComputedStyle(a).colorScheme,controls:[...a.querySelectorAll('select,button')].map(box)}});
  assert.ok(r.scroll<=r.w+1&&r.f.width<=561&&r.f.left>=0&&r.f.right<=width,JSON.stringify(r));assert.ok(r.controls.every(e=>e.left>=-1&&e.right<=width+1&&e.height>=44),JSON.stringify(r));assert.ok(r.background.includes('login-waterfront.webp')&&r.art.width>=r.photo.width-1&&r.art.height>=r.photo.height-1,JSON.stringify(r));
  if(width>=650)assert.ok(r.scheme==='light'&&r.photo.width>=width*.44&&r.photo.width<=width*.56&&r.photo.height>=height-1&&r.photo.right<=r.f.left&&r.brand.bottom<=r.f.top&&Math.abs(r.brand.left-r.f.left)<=4,JSON.stringify(r));
  else assert.ok(r.scheme==='dark'&&r.photo.width>=width-1&&r.brand.bottom<r.f.top,JSON.stringify(r));
  if(process.env.MINI_LOGIN_SCREENSHOTS){await p.evaluate(()=>scrollTo(0,0));await p.screenshot({path:process.env.MINI_LOGIN_SCREENSHOTS+'/chooser-'+(process.env.MINI_BROWSER||'chromium')+'-'+width+'x'+height+'.png'})}
  await b('Выйти').scrollIntoViewIfNeeded();assert.ok(await b('Выйти').isVisible());
 }
 await p.setViewportSize({width:320,height:390});await orgSelect.focus();await orgSelect.scrollIntoViewIfNeeded();assert.equal(await orgSelect.evaluate(e=>document.activeElement===e),true);await p.keyboard.press('Tab');assert.equal(await b('Биометрия').evaluate(e=>document.activeElement===e),true);await b('Выйти').scrollIntoViewIfNeeded();const exitBox=await b('Выйти').boundingBox();assert.ok(exitBox.y>=-1&&exitBox.y+exitBox.height<=391);
 assert.equal(requests.filter(([,m])=>m==='POST').length,priorWrites);await p.setViewportSize({width:390,height:844});

 const meta=await p.locator('meta[name=theme-color]').getAttribute('content');assert.equal(meta,'#f5f5fa');
 await b('Выйти').click();await p.getByRole('heading',{name:'Вход в систему',exact:true}).waitFor();assert.equal(await password.inputValue(),'');assert.equal(await p.evaluate(()=>localStorage.length),0);
 // Preserve an outstanding-operation warning through an otherwise successful real login.
 const warning='Сессия истекла. После входа проверьте предыдущую операцию.';
 await p.locator('#notice').evaluate((e,s)=>{e.textContent=s},warning);
 await login.fill('a');await password.fill('test-demo-password-A1');await b('Войти').click();await chooser.getByRole('heading',{name:'Выбор организации',exact:true}).waitFor();
 assert.equal(await p.locator('#notice').textContent(),warning);
 await b('Выйти').click();await p.getByRole('heading',{name:'Вход в систему',exact:true}).waitFor();
 assert.deepEqual(errors,[]);console.log('LOGIN_BROWSER_OK narrow, Fold, short landscape, desktop, visibility, password reveal, rejection, login/logout, CHOOSER_BROWSER_OK');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
