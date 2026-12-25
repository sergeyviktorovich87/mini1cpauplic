// Actual HTTPS authenticated Django API (only external provider is a local synthetic function).
const {chromium,webkit}=require('playwright'),assert=require('node:assert/strict');
const engine=process.env.MINI_BROWSER==='webkit'?webkit:chromium,options={headless:true};
if(engine===chromium)options.args=['--no-sandbox'];
if(process.env.MINI_BROWSER_PATH)options.executablePath=process.env.MINI_BROWSER_PATH;
(async()=>{const browser=await engine.launch(options);try{
 const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:320,height:780}}),p=await ctx.newPage(),errors=[],queries=[],ops=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.on('request',r=>{if(r.method()==='POST'){const url=new URL(r.url()).pathname;ops.push(url);if(url.endsWith('/counterparty-lookup'))queries.push(r.postDataJSON())}});
 const b=(name,root=p)=>root.getByRole('button',{name,exact:true});
 const h=async name=>{await p.getByRole('heading',{name,exact:true}).waitFor();await p.waitForFunction(()=>!document.querySelector('.skeleton')&&!document.querySelector('#app').hidden&&!Array.from(document.querySelectorAll('button')).some(x=>x.dataset.busy==='1'))};
 await p.goto('https://localhost:18443/');await p.getByLabel('Логин').fill('a');await p.getByLabel('Пароль').fill('test-demo-password-A1');await b('Войти').click();await p.getByRole('combobox',{name:'Организация'}).selectOption({label:'A'});await h('Главная');
 await b('Открыть меню').click();const drawer=p.getByRole('dialog',{name:'Меню'});await b('Контрагенты',drawer).click();await h('Контрагенты');await b('Добавить контрагента').click();await h('Новый контрагент');
 await p.getByText('Поиск по ИНН не подключён на сервере. Можно ввести реквизиты вручную.',{exact:true}).waitFor();
 assert.equal(await b('Найти по ИНН').count(),0);assert.equal(await b('Проверить подключение').isEnabled(),true);
 await p.getByLabel('ИНН',{exact:true}).fill('1234567894');await p.getByLabel('Телефон',{exact:true}).fill('+0000000000');
 assert.equal(queries.length,0);
 const enable=await p.evaluate(async()=>await(await fetch('/__mini_test__/enable-lookup',{method:'POST'})).text());assert.equal(enable,'ENABLED');
 await b('Проверить подключение').click();await b('Найти по ИНН').waitFor();
 assert.equal(queries.length,0);assert.equal(await p.getByLabel('ИНН',{exact:true}).inputValue(),'1234567894');
 await b('Найти по ИНН').click();const found=p.getByRole('dialog',{name:'Контрагенты по ИНН'});await found.waitFor();
 assert.equal(await found.getByText('ООО ТЕСТ',{exact:true}).count(),2);
 await found.getByRole('button',{name:/КПП 123456780$/}).click();await found.waitFor({state:'detached'});
 assert.equal(await p.getByLabel('Название',{exact:true}).inputValue(),'ООО ТЕСТ');
 assert.equal(await p.getByLabel('КПП',{exact:true}).inputValue(),'123456780');
 assert.equal(await p.getByLabel('Телефон',{exact:true}).inputValue(),'+0000000000');
 assert.deepEqual(queries,[{inn:'1234567894'}]);assert.ok(ops.every(x=>x==='/api/v1/login'||x==='/__mini_test__/enable-lookup'||x.endsWith('/counterparty-lookup')));
 for(const width of [320,390,720]){await p.setViewportSize({width,height:780});const m=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));assert.ok(m.scroll<=m.w+1,JSON.stringify(m))}
 assert.deepEqual(errors,[]);
 console.log('INN_REAL_API_BROWSER_OK disabled→enabled without losing inputs, actual auth/CSRF/GET/POST, explicit branch fill and no writes');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
