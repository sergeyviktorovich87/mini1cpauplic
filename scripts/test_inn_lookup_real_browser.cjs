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
 assert.equal(await p.getByLabel('Руководитель',{exact:true}).inputValue(),'Синтетический Руководитель');
 assert.equal(await p.getByLabel('Должность руководителя',{exact:true}).inputValue(),'Директор');
 assert.match(await p.getByLabel('Полное наименование',{exact:true}).inputValue(),/Общество/);
 // Two consecutive legal selections in the same unsaved form. B is missing director and OGRN.
 await p.getByLabel('ИНН',{exact:true}).fill('9876543210');await p.getByLabel('КПП',{exact:true}).fill('');
 await b('Найти по ИНН').click();await found.waitFor();await found.getByRole('button',{name:/Заполнить Организация B/}).click();await found.waitFor({state:'detached'});
 assert.equal(await p.getByLabel('Руководитель',{exact:true}).inputValue(),'');
 assert.equal(await p.getByLabel('ОГРН / ОГРНИП',{exact:true}).inputValue(),'');
 assert.equal(await p.getByLabel('Полное наименование',{exact:true}).inputValue(),'Организация B');
 // Then search IP without manually clearing B's KPP. Only explicit result selection clears it.
 await p.getByLabel('ИНН',{exact:true}).fill('123456789047');
 assert.equal(await p.getByLabel('КПП',{exact:true}).inputValue(),'123456789');
 await b('Найти по ИНН').click();await found.waitFor();await found.getByRole('button',{name:'Заполнить ИП Тест',exact:true}).click();await found.waitFor({state:'detached'});
 assert.equal(await p.getByLabel('КПП',{exact:true}).inputValue(),'');
 assert.equal(await p.getByLabel('ФИО предпринимателя',{exact:true}).inputValue(),'Условный Тест');
 assert.equal(await p.getByLabel('Адрес',{exact:true}).inputValue(),'');
 // Save the IP and read the private card back through the same actual API.
 assert.ok(ops.every(x=>x==='/api/v1/login'||x==='/__mini_test__/enable-lookup'||x.endsWith('/counterparty-lookup')));
 await b('Сохранить').click();await h('Контрагенты');await b('ИП Тест').click();await b('Изменить').click();await h('Контрагент');
 assert.equal(await p.getByLabel('Адрес',{exact:true}).inputValue(),'');
 assert.equal(await p.getByLabel('КПП',{exact:true}).inputValue(),'');
 assert.equal(await p.getByLabel('ФИО предпринимателя',{exact:true}).inputValue(),'Условный Тест');
 await b('Назад').click();await h('Контрагенты');await b('Добавить контрагента').click();await h('Новый контрагент');
 // Fresh A to verify actual save/reopen still keeps correct metadata.
 await p.getByLabel('Телефон',{exact:true}).fill('+0000000000');
 await p.getByLabel('ИНН',{exact:true}).fill('1234567894');
 await b('Найти по ИНН').click();await found.waitFor();await found.getByRole('button',{name:/КПП 123456780$/}).click();await found.waitFor({state:'detached'});
 assert.equal(await p.getByLabel('ФИО предпринимателя',{exact:true}).inputValue(),'');
 assert.equal(await p.getByLabel('Руководитель',{exact:true}).inputValue(),'Синтетический Руководитель');
 assert.deepEqual(queries,[{inn:'1234567894'},{inn:'9876543210'},{inn:'123456789047'},{inn:'1234567894'}]);assert.ok(ops.every(x=>x==='/api/v1/login'||x==='/__mini_test__/enable-lookup'||(x.endsWith('/counterparty-lookup')||x.endsWith('/buyers'))));
 for(const width of [320,390,720]){await p.setViewportSize({width,height:780});const m=await p.evaluate(()=>({w:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));assert.ok(m.scroll<=m.w+1,JSON.stringify(m))}
 assert.deepEqual(errors,[]);
 await b('Сохранить').click();await h('Контрагенты');await b('ООО ТЕСТ').click();await b('Изменить').click();await h('Контрагент');
 assert.equal(await p.getByLabel('Руководитель',{exact:true}).inputValue(),'Синтетический Руководитель');
 assert.equal(await p.getByLabel('Должность руководителя',{exact:true}).inputValue(),'Директор');
 assert.equal(await p.getByLabel('Телефон',{exact:true}).inputValue(),'+0000000000');
 assert.equal(ops.filter(x=>x.endsWith('/buyers')).length,2);assert.equal(queries.length,4);
 console.log('INN_REAL_API_BROWSER_OK disabled→enabled, actual auth/CSRF/GET/POST, explicit registry branch fill, order save and reread');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
