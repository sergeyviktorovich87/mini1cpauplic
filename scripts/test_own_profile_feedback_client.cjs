// Exercise the exact own-profile lookup handler, not a separate copy of the logic.
// This dependency-free synthetic DOM test complements the real browser fixture.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const src=fs.readFileSync(path.join(__dirname,'../web/server-ui.js'),'utf8');
const start=src.indexOf('function installOwnProfileLookup('),end=src.indexOf('\nasync function preparePrintImage(',start);
assert.ok(start>=0&&end>start);
const source=src.slice(start,end);
const find=(node,predicate)=>{if(!node||typeof node!=='object')return undefined;if(predicate(node))return node;for(const child of node.children||[]){const result=find(child,predicate);if(result)return result}};
async function scenario(initial,row,expectedLabel,expectedNotice,expectedChanges){
 let pending,dialog,slot,postCount=0;const notices=[],events=[];
 const controls=Object.fromEntries(Object.entries({...initial,demo:'false',bank:'Manual bank',bic:'123456789',acc:'111',corr:'222',vat:'none',sign:'Signer'}).map(([k,value])=>[k,{value,setAttribute(){},addEventListener(){},closest(){return {after:x=>{slot=x}}},dispatchEvent(e){events.push([k,e.type])}}]));
 const form={elements:{namedItem:k=>controls[k]},isConnected:true};
 const el=(tag,attrs,...children)=>({tag,attrs,children:children.flat(Infinity)});
 const context={user:{actor:'synthetic',appearance_scope:'s'},org:{id:'org',workspace_id:'ws',role:'owner',revision:4},snapshot:{revision:4},tab:'profile',formNode:form,document:{hidden:false},app:{hidden:false,contains:x=>x===form},foregroundCheck:false,foregroundGate:false,workspacesEnabled:()=>true,canManageWorkspace:()=>true,session:async()=>true,lookupInput:()=>({inn:initial.inn,kpp:initial.kpp}),api:async(url,method,body)=>{assert.equal(url,'orgs/org/profile-lookup');assert.equal(method,'POST');assert.equal(body.inn,initial.inn);postCount++;return {revision:4,found:[row]}},lookupMatches:result=>result.found,LOOKUP_STATUS:{ACTIVE:['Действующий','ok']},LOOKUP_BRANCH:{INDIVIDUAL:'Индивидуальный предприниматель',MAIN:'Головная организация'},el,text:x=>x,chip:x=>x,icon:x=>x,navigationAllowed:()=>true,run:fn=>{pending=fn()},alert:x=>notices.push(x),modal:(title,body)=>{dialog={title,body,open:true,close(){this.open=false}};return dialog},Event:class{constructor(type){this.type=type}}};
 vm.runInNewContext(source+'\ninstallOwnProfileLookup(formNode, "")',context);
 find(slot,n=>n.tag==='button').attrs.click();await pending;
 assert.equal(dialog.title,'Реквизиты своей организации');const btn=find(dialog.body,n=>n.tag==='button'&&n.attrs.class.includes('lookup-fill'));
 assert.ok(btn.children.includes(expectedLabel),`preview incorrectly labels ${btn.children.join(' ')}`);
 btn.attrs.click();await pending;assert.equal(dialog.open,false);assert.equal(notices.at(-1),expectedNotice);assert.equal(postCount,1);
 assert.deepEqual(events,expectedChanges.map(k=>[k,'input']));for(const [k,v] of Object.entries({bank:'Manual bank',bic:'123456789',acc:'111',corr:'222',vat:'none',sign:'Signer'}))assert.equal(controls[k].value,v);
 assert.equal(controls.address.value,row.inn.length===10&&row.address?row.address:initial.address);
 assert.equal(controls.name.value,row.name);assert.equal(controls.inn.value,row.inn);assert.equal(controls.kpp.value,row.kpp);
}
(async()=>{
 const ip={name:'ИП Пример',inn:'123456789047',kpp:'',address:'Ручной адрес'};
 const individual={...ip,address:'',status:'ACTIVE',branch:'INDIVIDUAL'};
 await scenario(ip,individual,'Готово','ИП найден. Новых реквизитов нет. Недостающие данные заполните вручную.',[]);
 const org={name:'ООО Пример',inn:'1234567894',kpp:'123456789',address:'Учебный адрес'};
 const legal={...org,status:'ACTIVE',branch:'MAIN'};
 await scenario(org,legal,'Готово','Организация найдена. Новых реквизитов нет. Недостающие данные заполните вручную.',[]);
 await scenario({...org,name:'Старое название',kpp:'',address:'Ручной адрес'},legal,'Использовать указанные реквизиты','Реквизиты заполнены в форме. Проверьте и сохраните вручную.',['name','kpp','address']);
 console.log('OWN_PROFILE_FEEDBACK_OK: unchanged IP and ООО; changed organization; no bank data changes; only lookup POST');
})().catch(err=>{console.error(err);process.exit(1)});
