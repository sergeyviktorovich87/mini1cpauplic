const {chromium,webkit}=require('playwright'),assert=require('node:assert/strict');
const engine=process.env.MINI_BROWSER==='webkit'?webkit:chromium,options={headless:true};
if(engine===chromium)options.args=['--no-sandbox'];
(async()=>{const browser=await engine.launch(options);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:320,height:480}}),p=await ctx.newPage(),errors=[],writes=[],updatePayloads=[];
 p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>{if(r.method()==='POST'){const url=new URL(r.url()).pathname;writes.push(url);if(url==='/api/v1/updates')updatePayloads.push(r.postDataJSON())}});
 const b=(name,root=p)=>root.getByRole('button',{name,exact:true});
 const back=async(label)=>{const a=b(label);if(await a.isVisible())await a.click();else await b('Назад',p.locator('.mini-mobilebar')).click()};
 const h=async name=>{await p.getByRole('heading',{name,exact:true}).waitFor();await p.waitForFunction(()=>!document.querySelector('.skeleton')&&!document.querySelector('#app').hidden&&!Array.from(document.querySelectorAll('button')).some(x=>x.dataset.busy==='1'))};
 await p.goto('https://localhost:18443/');await p.getByLabel('Логин').fill('a');await p.getByLabel('Пароль').fill('test-demo-password-A1');await b('Войти').click();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'A'});await h('Главная');
 const drawer=async()=>{await b('Открыть меню').click();const d=p.getByRole('dialog',{name:'Меню'});await d.waitFor();return d};
 let d=await drawer();
 assert.equal(await b('Оформление',d).count(),0);assert.equal(await b('Реквизиты',d).count(),0);assert.equal(await b('Выйти',d).count(),0);
 // At short viewport, verify the working menu can scroll while Settings stays put.
 const fixed=await d.locator('.settings-entry').boundingBox();
 assert.ok(fixed.height>=44&&fixed.y+fixed.height<=480);
 await d.locator('.side-scroll').evaluate(e=>{e.scrollTop=e.scrollHeight});
 const after=await d.locator('.settings-entry').boundingBox();assert.ok(Math.abs(after.y-fixed.y)<=1);
 await b('Настройки',d).click();await h('Настройки');
 const installedVersion=await p.evaluate(async()=>{const r=await fetch('/healthz',{cache:'no-store'});return (await r.json()).version});
 assert.equal(installedVersion,'0.1.1-alpha31');assert.equal(await p.locator('.settings-version').textContent(),'Версия '+installedVersion);
 assert.equal(await b('Сотрудники и доступ').count(),0);assert.equal(await b('Организации и аккаунт').count(),0);assert.equal(await b('Управление платформой').count(),0);assert.equal(await b('Обновления').count(),0);
 await b('Реквизиты организации').click();await h('Реквизиты');
 const field=p.getByLabel('Наименование',{exact:true});await field.fill('Unsaved synthetic organization');
 let prompts=0;const dismiss=dlg=>{prompts++;dlg.dismiss()};p.on('dialog',dismiss);await back('К настройкам');await p.waitForTimeout(100);p.off('dialog',dismiss);
 assert.equal(prompts,1);assert.equal(await field.inputValue(),'Unsaved synthetic organization');
 p.once('dialog',dlg=>dlg.accept());await back('К настройкам');await h('Настройки');
 await b('Оформление').click();await h('Оформление');await b('Тёмная').click();await p.getByRole('slider',{name:'Размер текста'}).press('End');await b('Применить').click();await p.getByText('Оформление сохранено на этом устройстве.',{exact:true}).waitFor();await back('К настройкам');await h('Настройки');
 for(const width of [320,390,1440]){await p.setViewportSize({width,height:780});const m=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));assert.ok(m.scroll<=m.w+1,JSON.stringify(m))}
 await p.setViewportSize({width:320,height:480});await back('К работе');await h('Главная');d=await drawer();assert.ok((await d.locator('.settings-entry').boundingBox()).y<480);await b('Настройки',d).click();await h('Настройки');/* Passkey routes require the exact HTTPS origin (443), not this fixture's 18443. Real navigation is asserted in test_passkey_browser.cjs. */ assert.ok(await b('Безопасность').isEnabled());assert.equal(await p.evaluate(async()=>{const s=await(await fetch('/api/v1/session')).json();return (await fetch('/api/v1/passkeys',{headers:{'X-Mini-Actor':s.actor},cache:'no-store'})).status}),403);await b('Выйти из аккаунта').click();await b('Войти').waitFor();
 // The platform owner (legacy root b), not organization owner a, can request a host update.
 await p.getByLabel('Логин').fill('b');await p.getByLabel('Пароль').fill('test-demo-password-B2');await b('Войти').click();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'B'});await h('Главная');
 d=await drawer();await b('Настройки',d).click();await h('Настройки');await b('Обновления').click();await h('Обновления');await p.getByText('Доступно обновление',{exact:true}).waitFor();

 // Native replaceChildren coerces null into a text node; check the rendered DOM
 // with real Chromium and WebKit for each state before proceeding to real requests.
 const statusPath='**/api/v1/updates';
 const initial=await p.evaluate(async()=>await(await fetch('/api/v1/updates',{cache:'no-store'})).json());
 let simulated,served=0;
 const routeStatus=async r=>{if(r.request().method()==='GET'){served++;await r.fulfill({json:simulated})}else await r.continue()};
 const refreshOnFocus=async()=>{const before=served;await p.evaluate(()=>window.dispatchEvent(new Event('focus')));for(let i=0;i<80&&served===before;i++)await p.waitForTimeout(100);assert.ok(served>before,'focus must fetch local state')};
 await p.route(statusPath,routeStatus);
 for(const [state,pending,stale,label] of [
  ['unconfigured',false,false,'Обновлятор ещё не подключён'],['unavailable',false,false,'Состояние недоступно'],
  ['ready',false,false,'Готов к проверке'],['checking',false,false,'Идёт проверка'],
  ['available',false,true,'Доступно обновление'],['held',false,false,'Установка приостановлена'],
  ['error',false,false,'Не удалось завершить обновление'],['applying',false,false,'Идёт установка'],
  ['ready',true,false,'Запрос принят'],['updated',false,false,'Обновление установлено'],
  ['up_to_date',false,false,'Установлена последняя версия'],['available',false,false,'Доступно обновление']
 ]){
  simulated={...initial,state,pending,stale,configured:state!=='unconfigured',can_check:!pending&&!['checking','applying','unconfigured','unavailable'].includes(state),can_apply:state==='available'&&!stale&&!pending};
  await refreshOnFocus();await p.locator('.update-state').filter({hasText:label}).waitFor();await h('Обновления');assert.equal(await b('Обновить статус').count(),0);assert.equal(await p.locator('.update-actions button').count(),2);
  const rawText=await p.locator('.update-panel').evaluate(n=>Array.from(n.childNodes).filter(x=>x.nodeType===3).map(x=>x.textContent).join(''));
  assert.equal(rawText,'',state+' has unexpected literal text nodes');
  assert.equal(await p.locator('.update-changes').count(),state==='available'&&!stale?1:0,state);
  assert.equal(await b('Обновить').isEnabled(),simulated.can_apply,state);
  if(state==='unconfigured')await p.getByText('Нужно один раз подключить проверяемый публичный канал обновлений на сервере.',{exact:true}).waitFor();
 }
 const retryAt=Math.floor(Date.now()/1000)+120;
 const yakutsk=new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Yakutsk',dateStyle:'short',timeStyle:'short'}).format(new Date(retryAt*1000))+' (Якутск)';
 for(const [reason,notice] of [['GITHUB_RATE_LIMITED','GitHub временно ограничил запросы.'],['GITHUB_RATE_BUDGET_LOW','Лимита запросов GitHub недостаточно для безопасной проверки.'],['ATTESTATION_TRUST_ROOT_UNAVAILABLE','Не удалось получить корневые сертификаты для проверки подписи.']]){
  simulated={...initial,state:'error',pending:false,stale:false,checked_at:new Date().toISOString(),can_check:false,can_apply:false,advice:{reason,retry_at:retryAt,message:'UNTRUSTED_SENTINEL'}};
  await refreshOnFocus();await p.getByText(notice+' Повторить проверку после '+yakutsk+'.',{exact:true}).waitFor();
  assert.equal(await b('Проверить').isEnabled(),false);assert.equal(await b('Обновить').isEnabled(),false);assert.equal(await p.getByText('UNTRUSTED_SENTINEL').count(),0);
 }
 simulated={...initial,state:'error',pending:false,stale:false,checked_at:new Date().toISOString(),can_check:true,can_apply:false};
 await refreshOnFocus();await b('Проверить').waitFor({state:'visible'});await p.waitForFunction(()=>[...document.querySelectorAll('button')].find(x=>x.textContent==='Проверить')?.disabled===false);
 assert.equal(await p.getByText(/Повторить проверку после/).count(),0);
 await p.unroute(statusPath,routeStatus);await p.evaluate(()=>window.dispatchEvent(new Event('focus')));await p.getByText('Синтетическое исправление <b>текст</b>',{exact:true}).waitFor();await h('Обновления');
 assert.equal(await b('Проверить').isEnabled(),true);assert.equal(await b('Обновить').isEnabled(),true);
 const approved=await p.evaluate(async()=>await(await fetch('/api/v1/updates',{cache:'no-store'})).json());assert.ok(approved.request_id);await p.getByText('Синтетическое исправление <b>текст</b>',{exact:true}).waitFor();assert.equal(await p.locator('.update-changes li b').count(),0);
 for(const width of [320,390,720]){await p.setViewportSize({width,height:780});const m=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));assert.ok(m.scroll<=m.w+1,JSON.stringify(m))}
 p.once('dialog',dlg=>dlg.dismiss());await b('Обновить').click();assert.equal(writes.filter(x=>x==='/api/v1/updates').length,0);
 const acceptedPromise=p.waitForResponse(r=>r.url().endsWith('/api/v1/updates')&&r.request().method()==='POST');p.once('dialog',dlg=>dlg.accept());await b('Обновить').click();const accepted=await(await acceptedPromise).json();assert.ok(accepted.request_id);await p.getByText('Запрос принят',{exact:true}).waitFor();await h('Обновления');
 assert.equal(await b('Проверить').isEnabled(),false);assert.equal(await b('Обновить').isEnabled(),false);
 assert.equal(writes.filter(x=>x==='/api/v1/updates').length,1);assert.deepEqual(updatePayloads,[{action:'apply',checked_request_id:approved.request_id}]);
 let phase=0;const recovery=async r=>{if(r.request().method()!=='GET')return r.continue();phase++;if(phase===1)return r.fulfill({status:503,json:{error:'updater_unavailable'}});if(phase===2)return r.fulfill({json:{...approved,pending:false,can_check:true,can_apply:true}});if(phase===3)return r.fulfill({json:{...approved,state:'applying',request_id:accepted.request_id,pending:false,can_check:false,can_apply:false}});return r.fulfill({json:{...approved,state:'updated',request_id:accepted.request_id,pending:false,can_check:true,can_apply:false}})};
 await p.route(statusPath,recovery);await p.getByText('Нет связи с обновлятором',{exact:true}).waitFor({timeout:10000});await p.getByText('Запрос принят',{exact:true}).waitFor({timeout:10000});assert.equal(await b('Обновить').isEnabled(),false);await p.getByText('Обновление установлено',{exact:true}).waitFor({timeout:15000});assert.equal(await b('Обновить статус').count(),0);assert.equal(await b('Обновить').isEnabled(),false);assert.equal(writes.filter(x=>x==='/api/v1/updates').length,1);const beforeExit=phase;await back('К настройкам');await h('Настройки');await p.waitForTimeout(3500);assert.equal(phase,beforeExit,'poll stops after exit');await p.unroute(statusPath,recovery);
 assert.deepEqual(errors,[]);assert.ok(writes.every(x=>['/api/v1/login','/api/v1/logout','/api/v1/updates'].includes(x)),JSON.stringify(writes));
 console.log('SETTINGS_BROWSER_OK fixed footer, 320x480, role gating, back navigation, dirty cancel, dark 125%, no financial writes')
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
