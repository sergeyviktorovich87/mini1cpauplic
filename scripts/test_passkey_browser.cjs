const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox','--ignore-certificate-errors']});
 try{
  const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const p=await ctx.newPage(), net=[],errors=[];
  p.on('response',r=>{if(/\/api\/v1\/(passkeys|session|login|logout)/.test(r.url()))net.push([new URL(r.url()).pathname,r.status()])});
  p.on('pageerror',e=>errors.push(e.message));
  const cdp=await ctx.newCDPSession(p);
  await cdp.send('WebAuthn.enable');
  const {authenticatorId}=await cdp.send('WebAuthn.addVirtualAuthenticator',{options:{protocol:'ctap2',transport:'internal',hasResidentKey:true,hasUserVerification:true,isUserVerified:true,automaticPresenceSimulation:true}});
  const b=name=>p.getByRole('button',{name,exact:true});
  try {
   await p.goto('https://localhost/');
   await p.getByLabel('Логин').fill('a');await p.getByLabel('Пароль').fill('test-demo-password-A1');
   await b('Войти').click();await p.getByText('Выберите организацию, чтобы начать работу.',{exact:true}).waitFor();
   await b('Биометрия').click();await p.getByLabel('Название устройства').fill('CI virtual phone');await p.getByLabel('Подтверди пароль').fill('test-demo-password-A1');
   const reg=p.waitForResponse(r=>r.url().endsWith('/passkeys/register/finish'));
   await b('Включить биометрию').click();assert.equal((await reg).status(),201);
   await p.getByText('Биометрия включена. Для проверки ключа выйдите и нажмите «Войти по биометрии».',{exact:true}).waitFor();
   await p.getByText('Выберите организацию, чтобы начать работу.',{exact:true}).waitFor();
   await b('Биометрия').click();await p.getByText('CI virtual phone',{exact:true}).waitFor();
   const enrolled=await cdp.send('WebAuthn.getCredentials',{authenticatorId});assert.equal(enrolled.credentials.length,1);assert.equal(enrolled.credentials[0].isResidentCredential,true);
   await b('Назад').click();await b('Выйти').click();await b('Войти').waitFor();
   const auth=p.waitForResponse(r=>r.url().endsWith('/passkeys/auth/finish'));
   await b('Войти по биометрии').click();assert.equal((await auth).status(),200);
   await p.getByText('Выберите организацию, чтобы начать работу.',{exact:true}).waitFor();
   await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'A'});
   await p.getByRole('heading',{name:'Главная',exact:true}).waitFor();
   await p.waitForFunction(()=>!document.querySelector('.skeleton')&&!document.querySelector('#app').hidden);
   // Open the relocated security screen at the exact authorized RP origin.
   await b('Открыть меню').click();
   await p.getByRole('dialog',{name:'Меню'}).getByRole('button',{name:'Настройки',exact:true}).click();
   await p.getByRole('heading',{name:'Настройки',exact:true}).waitFor();
   const list=p.waitForResponse(r=>r.url().endsWith('/api/v1/passkeys')&&r.request().method()==='GET');
   await b('Безопасность').click();assert.equal((await list).status(),200);
   await p.getByRole('heading',{name:'Безопасность',exact:true}).waitFor();
   await p.getByText('CI virtual phone',{exact:true}).waitFor();
   await p.locator('.mini-mobilebar').getByRole('button',{name:'Назад',exact:true}).click();
   await p.getByRole('heading',{name:'Настройки',exact:true}).waitFor();
   assert.deepEqual(errors,[]);
   console.log('PASSKEY_REAL_BROWSER_OK actual registration, discoverable credential, UV, logout and login to org',JSON.stringify(net));
  }catch(e){console.error('PASSKEY_BROWSER_DIAGNOSTIC',JSON.stringify({net,errors,notice:await p.locator('#notice').textContent(),body:(await p.locator('body').innerText()).slice(0,1000)}));throw e}
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
