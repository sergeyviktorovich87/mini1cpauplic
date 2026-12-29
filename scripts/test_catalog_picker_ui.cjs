const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class FakeNode {
 constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.attrs={};this.listeners={};this.isConnected=true;this.value="";this.classList={add(){}};this.disabled=false;this.scrollTop=0;this.style={setProperty:(k,v)=>{this.style[k]=v},removeProperty:k=>{delete this.style[k]}}}
 append(...c){for(const x of c)if(x instanceof FakeNode)x.parent=this;this.children.push(...c)} replaceChildren(...c){this.children=[];this.append(...c)}setAttribute(k,v){this.attrs[k]=String(v);this[k]=v;if(k.startsWith("data-"))this.dataset[k.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]=String(v)} getAttribute(k){return this.attrs[k]??null} hasAttribute(k){return Object.hasOwn(this.attrs,k)} removeAttribute(k){delete this.attrs[k];delete this[k];if(k.startsWith("data-"))delete this.dataset[k.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]}
 addEventListener(k,v,options={}){(this.listeners[k]??=[]).push({v,once:!!options.once});this["on"+k]=(...args)=>{for(const l of [...(this.listeners[k]||[])]){if(l.once)this.removeEventListener(k,l.v);l.v(...args)}}} removeEventListener(k,v){if(this.listeners[k])this.listeners[k]=this.listeners[k].filter(l=>l.v!==v)} contains(n){return this===n||this.children.some(c=>c instanceof FakeNode&&c.contains(n))}
 get lastElementChild(){return this.children.at(-1)} get elements(){return Object.fromEntries(walk(this,n=>["input","select","textarea"].includes(n.tagName)&&n.name).map(n=>[n.name,n]))}
 querySelector(s){return walk(this,n=>s==="[name='"+n.name+"']"||s===n.tagName||(s.startsWith(".")&&n.className?.split(" ").includes(s.slice(1))))[0]||null} querySelectorAll(s){return walk(this,n=>s.startsWith("dialog")?n.tagName==="dialog"&&n.open:["button","input"].includes(n.tagName))}
 closest(s){for(let n=this;n;n=n.parent)if(s==="dialog[open]"&&n.tagName==="dialog"&&n.open)return n;return null} focus(){context.document.activeElement=this;this.onfocus?.()} getBoundingClientRect(){return this.tagName==="dialog"?{top:0,bottom:400,height:400}:{top:40,bottom:80,height:40}} showModal(){this.open=true} close(){this.open=false;this.onclose?.();this.remove()}remove(){this.isConnected=false;if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this)} click(){if(!this.disabled)this.onclick?.()}
}
function walk(root,f){const out=[];if(root instanceof FakeNode){if(f(root))out.push(root);for(const n of root.children)out.push(...walk(n,f))}return out}
const app=new FakeNode("app"),notice=new FakeNode("notice"),nodes={"#app":app,"#notice":notice};
const context=vm.createContext({document:{hidden:false,addEventListener(){},querySelector:s=>nodes[s],createElement:t=>new FakeNode(t),createTextNode:s=>s,body:new FakeNode("body")},Node:FakeNode,Event:class{},window:{innerWidth:390,innerHeight:844,addEventListener(){},removeEventListener(){}},navigator:{},isSecureContext:true,FormData:class{},AbortController,setTimeout,clearTimeout,Intl,Date,URLSearchParams,console,location:{reload(){}}});
vm.runInContext(fs.readFileSync("web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),context);
const ev=s=>vm.runInContext(s,context);
const a={id:"a",role:"owner",revision:4};
const item={id:"x",name:"Монтаж",unit:"м",price:123456,code:"МОН-123",kind:"goods",archived:false};
const responses=[],calls=[];context.a=a;context.item=item;
context.mockApi=async(path,method)=>{calls.push({path,method});let r=responses.shift();if(typeof r==="function")r=await r();if(r instanceof Error)throw r;if(!r)throw Error("unexpected request");return r};
ev("api=mockApi; var dirty=0, recalcs=0; var seenDialog; var chooseCount=0; session=async()=>{const s=await api('session','GET');user=s;org=s.organizations.find(x=>x.id===org?.id)||null;return true}; chooseOrg=()=>{chooseCount++;app.replaceChildren()}; modal=(title,body)=>{seenDialog=el('dialog',{},body);app.append(seenDialog);seenDialog.showModal();return seenDialog};");
const response=(rows=[item],revision=4)=>({rows,count:rows.length,page:1,revision});
const session=(role="owner")=>({authenticated:true,actor:"1",appearance_scope:"scope1",organizations:[{...a,role}]});
const editor=new FakeNode("form"),block=new FakeNode("details");block.dataset.line="0";editor.append(block);
const fields={};for(const [k,v] of Object.entries({name:"Manual",unit:"шт",price:"5.00",qty:"3.000",kind:"",catalog_id:"",code:""})){const n=new FakeNode("input");n.name=k+"0";n.value=v;fields[k]=n;block.append(n)}
context.editor=editor;context.block=block;
const setup=()=>{app.replaceChildren(editor);Object.assign(fields.name,{value:"Manual"});fields.unit.value="шт";fields.price.value="5.00";fields.qty.value="3.000";fields.kind.value="";fields.catalog_id.value="";fields.code.value="";ev("user={actor:'1',appearance_scope:'scope1',organizations:[a]};org=a;snapshot={revision:4};orgProfileReady=true;busy=false;pending=null;foregroundCheck=false;foregroundGate=null;app.hidden=false;dirty=0;recalcs=0;seenDialog=null;chooseCount=0")};
const finish=async()=>{for(let i=0;i<20&&ev("busy");i++)await new Promise(r=>setTimeout(r,0));assert.equal(ev("busy"),false)};
const open=()=>ev("showInvoiceCatalog(invoiceCatalogScope(editor,block),()=>dirty++,()=>recalcs++)");
const rows=()=>walk(ev("seenDialog"),n=>n.className?.includes("catalog-picker-row"));
(async()=>{
 assert.equal(ev("invoiceCatalogText('𠀀'.repeat(190),190)"),true);assert.equal(ev("invoiceCatalogText('𠀀'.repeat(191),190)"),false);
 setup();responses.push(response([item,{...item,id:"old",archived:true}]),session());open();await finish();assert.equal(rows().length,1);assert.equal(calls[0].path,"orgs/a/catalog?active=1&page=1&q=");
 responses.push(session());rows()[0].click();await finish();assert.equal(fields.name.value,"Монтаж");assert.equal(fields.unit.value,"м");assert.equal(fields.price.value,"1234.56");assert.equal(fields.qty.value,"3.000");assert.equal(fields.kind.value,item.kind);assert.equal(fields.code.value,item.code);assert.equal(fields.catalog_id.value,item.id);assert.equal(ev("dirty"),1);assert.equal(ev("recalcs"),1);assert.equal(ev("seenDialog.open"),false);assert.ok(calls.every(c=>c.method==="GET"));
 setup();responses.push(response([item],5),session());open();await finish();assert.equal(rows().length,0);assert.equal(fields.name.value,"Manual");
 setup();responses.push(response(),session("viewer"));open();await finish();assert.equal(rows().length,0);assert.equal(ev("chooseCount"),1);assert.equal(fields.name.value,"Manual");
 setup();responses.push(response(),session());open();await finish();responses.push(session("viewer"));rows()[0].click();await finish();assert.equal(fields.name.value,"Manual");assert.equal(ev("dirty"),0);
 setup();let release;const held=new Promise(r=>release=r);responses.push(()=>held);open();await new Promise(r=>setTimeout(r,0));ev("org={id:'b',role:'owner',revision:4}");release(response());await finish();assert.equal(rows().length,0);assert.equal(fields.name.value,"Manual");
 // Exercise the real invoice editor entry point, including a saved draft's issue/save guard.
 setup();
 ev("open=(label,node)=>{app.replaceChildren(node)}");
 responses.push({revision:4,rows:[{id:"buyer",name:"Buyer",archived:false}]});
 await ev("invoiceForm({id:'draft1',data:{party:'buyer',date:'2026-12-23',due:'2026-12-30',vat:'none',number:3,contract:'',lines:[{name:'Manual',qty:3000,unit:'шт',price:500}]}})");
 const issue=walk(app,n=>n.tagName==="button"&&n["aria-label"]==="Выставить сохранённый черновик")[0];
 const save=walk(app,n=>n.tagName==="button"&&n["aria-label"]==="Сохранить черновик")[0];
 assert.equal(issue["aria-disabled"],"false");assert.equal(save["aria-disabled"],"true");
 const actualLine=walk(app,n=>n.className==="invoice-line")[0];
 walk(actualLine,n=>n.className==="line-table-row")[0].click();
 const edit=ev("seenDialog"),picker=walk(edit,n=>n.className?.includes("catalog-pick-button"))[0];
 responses.push(response(),session());picker.click();await finish();assert.equal(rows().length,1);
 responses.push(session());rows()[0].click();await finish();
 assert.equal(actualLine.querySelector("[name='name0']").value,"Manual");
 assert.equal(edit.querySelector("[name='name0']").value,item.name);
 assert.equal(edit.querySelector("[name='qty0']").value,"3");
 const done=walk(edit,n=>n.tagName==="button"&&n.children.includes("Готово"))[0];
 responses.push(session());done.click();await finish();
 assert.equal(actualLine.querySelector("[name='name0']").value,item.name);
 assert.equal(actualLine.querySelector("[name='qty0']").value,"3");assert.equal(actualLine.querySelector("[name='kind0']").value,item.kind);assert.equal(actualLine.querySelector("[name='code0']").value,item.code);assert.equal(actualLine.querySelector("[name='catalog_id0']").value,item.id);
 assert.match(actualLine.querySelector(".line-amount").textContent,/3[\s\u00a0]703,68/);
 assert.equal(issue["aria-disabled"],"false");assert.equal(save["aria-disabled"],"false");assert.equal(ev("activeDirty()"),true);
 const second={...item,id:"y",name:"Наладка",price:25000,kind:"service"};
 const bulkButton=walk(app,n=>n.tagName==="button"&&n.children.includes("Из номенклатуры"))[0];
 responses.push(response([item,second]),session());bulkButton.click();await finish();
 const bulk=ev("seenDialog"),plus=(name,b=bulk)=>walk(b,n=>n["aria-label"]==="Добавить "+name)[0];
 const getButton=(d,label)=>walk(d,n=>n.tagName==="button"&&n.children.includes(label))[0];
 const getInput=(d,label)=>walk(d,n=>n.tagName==="input"&&n["aria-label"]===label)[0];
 const change=(input,value)=>{input.value=value;input.oninput({target:input})};
 const position=(b,name,selected=false)=>{(selected?walk(b,n=>n["aria-label"]==="Изменить "+name)[0]:plus(name,b)).click();const d=ev("seenDialog");assert.ok(d!==b&&d.open);return d};
 const addSelection=(b,name,q,p=null)=>{const d=position(b,name);change(getInput(d,"Количество "+name),q);if(p!==null)change(getInput(d,"Цена "+name),p);getButton(d,"Добавить").click();assert.equal(d.open,false)};
 addSelection(bulk,item.name,"2","1200,5");addSelection(bulk,second.name,"1");
 assert.equal(walk(bulk,n=>n.className==="bulk-catalog-panel").length,1);
 const selectedPanel=walk(bulk,n=>n.className==="bulk-selected-panel")[0];assert.ok(selectedPanel);assert.equal(walk(selectedPanel,n=>n.className==="bulk-selected-row").length,2);
 const apply=getButton(bulk,"Перенести в счёт");
 responses.push(session());apply.click();await finish();
 assert.deepEqual(walk(app,n=>n.className==="invoice-line").map(n=>n.querySelector("[name='qty"+n.dataset.line+"']").value),["3","2","1"]);
 assert.equal(walk(app,n=>n.className==="invoice-line")[1].querySelector("[name='price1']").value,"1200.5");
 const kept=actualLine.querySelector("[name='name0']").value;
 responses.push(response([item]),session());bulkButton.click();await finish();
 const cancelled=ev("seenDialog"),cancelPosition=position(cancelled,item.name);
 change(getInput(cancelPosition,"Количество "+item.name),"4");getButton(cancelPosition,"Отмена").click();
 assert.equal(getButton(cancelled,"Перенести в счёт").disabled,true);cancelled.close();
 assert.equal(walk(app,n=>n.className==="invoice-line").length,3);assert.equal(actualLine.querySelector("[name='name0']").value,kept);
 const kg={...item,id:"kg",name:"Трос",unit:"кг",price:395000,kind:"goods"},r1={...item,id:"r1",name:"Округление 1",price:100},r2={...item,id:"r2",name:"Округление 2",price:100};
 responses.push(response([kg,r1,r2]),session());bulkButton.click();await finish();
 let fractional=ev("seenDialog");
 const getTotal=b=>walk(b,n=>n.className==="bulk-catalog-total")[0].children[1].textContent;
 let pos=position(fractional,kg.name);
 const qty=getInput(pos,"Количество "+kg.name),price=getInput(pos,"Цена "+kg.name),amount=getInput(pos,"Сумма "+kg.name);
 change(qty,"0,23");assert.equal(amount.value,"908,5");change(qty,"0.23");assert.equal(amount.value,"908,5");
 for(const bad of ["","0,","-1","0,0001","1000000","1,2.3","0"]){change(qty,bad);assert.equal(getButton(pos,"Добавить").disabled,true,bad);assert.equal(qty["aria-invalid"],"true",bad)}
 change(qty,"0,23");change(price,"4000,01");assert.equal(amount.value,"920");change(price,"4000,001");assert.equal(getButton(pos,"Добавить").disabled,true);
 change(price,"3950");getButton(pos,"Добавить").click();assert.match(getTotal(fractional),/908,5/);
 pos=position(fractional,kg.name);assert.equal(getInput(pos,"Количество "+kg.name).value,"0,23");
 change(getInput(pos,"Цена "+kg.name),"4000");getButton(pos,"Отмена").click();assert.match(getTotal(fractional),/908,5/);
 addSelection(fractional,r1.name,"0.005");addSelection(fractional,r2.name,"0,005");assert.match(getTotal(fractional),/908,52/);
 // Direct editing replaces a selected value, not adds a duplicate.
 addSelection(fractional,kg.name,"0,23","3950");assert.match(getTotal(fractional),/908,52/);
 // Cancellation of an unfinished editor does not mutate prior selection.
 pos=position(fractional,kg.name);change(getInput(pos,"Количество "+kg.name),"");getButton(pos,"Отмена").click();assert.match(getTotal(fractional),/908,52/);
 // Restore raw invalid input in the child editor, keeping confirmed selections.
 pos=position(fractional,kg.name);change(getInput(pos,"Количество "+kg.name),"0,");
 responses.push(response([kg,r1,r2]),session());ev("captureInvoiceModal();closeDialogs();resumeInvoiceModal()");await finish();await new Promise(r=>setTimeout(r,10));
 pos=ev("seenDialog");assert.equal(getInput(pos,"Количество "+kg.name).value,"0,");assert.equal(getButton(pos,"Добавить").disabled,true);
 fractional=walk(app,n=>n.tagName==="dialog"&&n!==pos&&n.open)[0];change(getInput(pos,"Количество "+kg.name),"0,23");getButton(pos,"Добавить").click();
 // Repeated clicks while validation is pending cannot commit a duplicate.
 responses.push(session());getButton(fractional,"Перенести в счёт").click();getButton(fractional,"Перенести в счёт").click();await finish();
 const added=walk(app,n=>n.className==="invoice-line").slice(3);
 assert.deepEqual(added.map(n=>n.querySelector("[name='qty"+n.dataset.line+"']").value),["0.23","0.005","0.005"]);
 assert.match(added[0].querySelector(".line-amount").textContent,/908,5/);
 assert.equal(added[1].querySelector(".line-amount").textContent.replace(/[\s\u00a0]/g,""),"0,01₽");
 assert.equal(added[2].querySelector(".line-amount").textContent.replace(/[\s\u00a0]/g,""),"0,01₽");
 const oldName="Д".repeat(200),oldUnit="Е".repeat(13);actualLine.querySelector("[name='name0']").value=oldName;actualLine.querySelector("[name='unit0']").value=oldUnit;
 walk(actualLine,n=>n.className==="line-table-row")[0].click();
 let longEdit=ev("seenDialog");longEdit.querySelector("[name='price0']").value="6";
 // Background preserves unsaved fields only after exact identity/revision check.
 ev("captureInvoiceModal();closeDialogs();resumeInvoiceModal()");longEdit=ev("seenDialog");assert.equal(longEdit.querySelector("[name='price0']").value,"6");
 responses.push(session());walk(longEdit,n=>n.tagName==="button"&&n.children.includes("Готово"))[0].click();await finish();
 assert.equal(actualLine.querySelector("[name='price0']").value,"6");assert.equal(actualLine.querySelector("[name='name0']").value,oldName);assert.equal(actualLine.querySelector("[name='unit0']").value,oldUnit);
 walk(actualLine,n=>n.className==="line-table-row")[0].click();
 let stale=ev("seenDialog");stale.querySelector("[name='price0']").value="999";
 ev("captureInvoiceModal();closeDialogs();org={...org,revision:5};resumeInvoiceModal()");
 assert.equal(actualLine.querySelector("[name='price0']").value,"6");assert.equal(ev("seenDialog.open"),false);assert.equal(ev("invoiceSuspension"),null);
 ev("org=a");
 responses.push(response([item]),session());bulkButton.click();await finish();
 let suspendBulk=ev("seenDialog");addSelection(suspendBulk,item.name,"1");
 responses.push(response([item]),session());ev("captureInvoiceModal();closeDialogs();resumeInvoiceModal()");await finish();
 suspendBulk=ev("seenDialog");let editRestored=position(suspendBulk,item.name);assert.equal(getInput(editRestored,"Количество "+item.name).value,"1");getButton(editRestored,"Отмена").click();
 suspendBulk.close();ev("captureInvoiceModal();resumeInvoiceModal()");assert.equal(ev("invoiceSuspension"),null);
 setup();let capRows=null;context.capCommit=rows=>{capRows=rows;return true};
 const maxItem={...kg,id:"max",name:"Максимум",price:1},huge={...kg,id:"huge",name:"Большая цена",price:999999999999};
 responses.push(response([maxItem,kg,huge]),session());ev("showInvoiceBulkCatalog(invoiceCatalogScope(editor,block),1,capCommit)");await finish();
 fractional=ev("seenDialog");addSelection(fractional,maxItem.name,"999999.999");assert.equal(getButton(fractional,"Перенести в счёт").disabled,false);
 assert.equal(plus(kg.name,fractional).disabled,true);
 walk(fractional,n=>n["aria-label"]==="Убрать "+maxItem.name)[0].click();assert.equal(getButton(fractional,"Перенести в счёт").disabled,true);
 pos=position(fractional,huge.name);change(getInput(pos,"Количество "+huge.name),"2");assert.equal(getButton(pos,"Добавить").disabled,true);getButton(pos,"Отмена").click();
 addSelection(fractional,maxItem.name,"0.001");responses.push(session("viewer"));getButton(fractional,"Перенести в счёт").click();await finish();assert.equal(capRows,null);assert.equal(ev("chooseCount"),1);
 setup();responses.push(response([kg],4),session());ev("showInvoiceBulkCatalog(invoiceCatalogScope(editor,block),1,capCommit)");await finish();
 fractional=ev("seenDialog");addSelection(fractional,kg.name,"0,23");responses.push({...session(),organizations:[{...a,revision:5}]});getButton(fractional,"Перенести в счёт").click();await finish();assert.equal(capRows,null);
 setup();responses.push({...response([kg]),count:101},session());ev("showInvoiceBulkCatalog(invoiceCatalogScope(editor,block),2,capCommit)");await finish();
 fractional=ev("seenDialog");addSelection(fractional,kg.name,"0,23");
 // Debounce latest text; stale result cannot expose selectable rows.
 const auto=getInput(fractional,"Поиск по номенклатуре"),split=walk(fractional,n=>n.role==="separator")[0];assert.equal(split["aria-valuenow"],"70");
 split.onkeydown({key:"ArrowUp",preventDefault(){}});assert.equal(split["aria-valuenow"],"65");
 split.onkeydown({key:"End",preventDefault(){}});assert.equal(split["aria-valuenow"],"80");
 split.onkeydown({key:"Home",preventDefault(){}});assert.equal(split["aria-valuenow"],"25");
 const before=calls.length;change(auto,"т");change(auto,"тр");change(auto,"трос");
 responses.push(response([kg]),session());await new Promise(r=>setTimeout(r,280));await finish();
 assert.equal(calls.slice(before).filter(c=>c.path.includes("/catalog?")).length,1);assert.match(calls[before].path,/q=%D1%82%D1%80%D0%BE%D1%81/);
 let resolveHeld;responses.push(()=>new Promise(r=>resolveHeld=r));change(auto,"предыдущий");auto.onkeydown({key:"Enter",preventDefault(){}});await new Promise(r=>setTimeout(r,20));
 change(auto,"новый");auto.onkeydown({key:"Enter",preventDefault(){}});await new Promise(r=>setTimeout(r,20));responses.push(response([kg]),session());resolveHeld(response([r1]));await new Promise(r=>setTimeout(r,20));await finish();
 assert.equal(plus(r1.name,fractional),undefined);assert.ok(plus(kg.name,fractional));
 responses.push(new Error("network"));getInput(fractional,"Поиск по номенклатуре").onkeydown({key:"Enter",preventDefault(){}});await new Promise(r=>setTimeout(r,20));await finish();await new Promise(r=>setTimeout(r,0));assert.equal(getButton(fractional,"Перенести в счёт").disabled,true);
 responses.push({...response([kg]),count:101},session());getInput(fractional,"Поиск по номенклатуре").onkeydown({key:"Enter",preventDefault(){}});await new Promise(r=>setTimeout(r,20));await finish();assert.equal(getButton(fractional,"Перенести в счёт").disabled,false);
 responses.push({...response([r1]),count:101,page:2},session());
 walk(fractional,n=>n["aria-label"]==="Следующая страница номенклатуры")[0].click();await finish();addSelection(fractional,r1.name,"0.005");
 responses.push(response([r2]),session());walk(fractional,n=>n.dataset.kind==="service")[0].click();await finish();assert.match(getTotal(fractional),/908,51/);
 assert.equal(plus(kg.name,fractional),undefined);
 walk(fractional,n=>n.className==="bulk-catalog-scroll")[0].scrollTop=42;walk(fractional,n=>n.className==="bulk-selected-results")[0].scrollTop=27;
 pos=position(fractional,kg.name,true);change(getInput(pos,"Количество "+kg.name),"0,");
 responses.push(response([r2]),session());ev("captureInvoiceModal();closeDialogs();resumeInvoiceModal()");await finish();await new Promise(r=>setTimeout(r,10));
 pos=ev("seenDialog");assert.equal(getInput(pos,"Количество "+kg.name).value,"0,");
 fractional=walk(app,n=>n.tagName==="dialog"&&n!==pos&&n.open)[0];assert.equal(walk(fractional,n=>n.className==="bulk-catalog-scroll")[0].scrollTop,42);assert.equal(walk(fractional,n=>n.className==="bulk-selected-results")[0].scrollTop,27);change(getInput(pos,"Количество "+kg.name),"0,23");getButton(pos,"Добавить").click();
 assert.equal(walk(fractional,n=>n.className==="bulk-selected-row").length,2);
 walk(fractional,n=>n["aria-label"]==="Убрать "+r1.name)[0].click();assert.match(getTotal(fractional),/908,5/);
 addSelection(fractional,r2.name,"0.005");assert.match(getTotal(fractional),/908,51/);
 
 responses.push(session());getButton(fractional,"Перенести в счёт").click();await finish();assert.deepEqual(Array.from(capRows,r=>r.qty),[230,5]);
 assert.ok(calls.every(c=>c.method==="GET"||c.method===undefined));
 console.log("CATALOG_PICKER_UI_OK: fractional milliunits, half-up rows, invalid persistence, clamp/max/capacity, exact-key async/role/revision guards");
})().catch(e=>{console.error(e);process.exit(1)});
