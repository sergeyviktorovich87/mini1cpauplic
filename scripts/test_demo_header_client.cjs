// Exercise exact shell rendering and organization-switch reset in a synthetic DOM.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const src=fs.readFileSync(path.join(__dirname,'../web/server-ui.js'),'utf8');
function extract(start,end){const a=src.indexOf(start),b=src.indexOf(end,a);assert.ok(a>=0&&b>a);return src.slice(a,b)}
const script=extract('function modeChip(){','\nfunction header(')+extract('function changeOrg(id,select){','\nfunction navLink(');
const el=(tag,attrs,...children)=>({tag,attrs,children:children.flat(Infinity)}),txt=node=>typeof node==='string'?node:(node?.children||[]).map(txt).join('');
let shellMode='journal';const bar={children:[],classList:{toggle(){}},replaceChildren(...args){this.children=args}};
const app={querySelector(q){if(q==='.mini-mobilebar')return bar;if(q==='.strict-invoice')return shellMode==='invoice'?{}:null;if(q==='main h1')return {textContent:'Счёт №1'};if(q==='.jr-toolbar')return shellMode==='journal'?{}:null;return null},replaceChildren(){bar.children=[]}};
const ctx=vm.createContext({el,text:x=>x,chip:x=>el('span',{},x),icon:()=>'',icoButton:()=>'',app,org:{id:'demo',name:'A'},tab:'home',orgDemo:true,orgProfileReady:true,subView:false,shellKey:'old',settingsMode:null,settingsOrigin:null,settingsReturnTab:'home',query:'',statusFilter:'all',page:1,month:'',snapshot:null,showDrawer(){},backToList(){},journalAction:()=>'',navigationAllowed:()=>true,mayLeave:()=>true,closeDialogs(){},resetEditor(){},dateNow:()=> '2026-12-29',workspaceOrganizations:()=>[{id:'real',name:'B'}],panel:x=>x,run:f=>f(),load(){}});
vm.runInContext(script,ctx);
const render=(demo,ready,name='A')=>{ctx.orgDemo=demo;ctx.orgProfileReady=ready;ctx.org.name=name;vm.runInContext('syncShell()',ctx);return txt(bar)};
for(const mode of ['journal','invoice','profile']){
 shellMode=mode;ctx.tab=mode==='journal'?'home':'profile';
 assert.ok(!render(true,false).includes('ДЕМО'),mode+' absent profile mislabeled');
 assert.ok(!render(true,null).includes('ДЕМО'),mode+' unknown readiness mislabeled');
 assert.ok(!render(false,true).includes('ДЕМО'),mode+' real profile mislabeled');
 assert.ok(render(true,true).includes('ДЕМО'),mode+' real demo label missing');
}
shellMode='journal';ctx.tab='home';render(true,true,'A');vm.runInContext('changeOrg("real",{})',ctx);
assert.equal(ctx.orgDemo,null);assert.equal(ctx.orgProfileReady,null);vm.runInContext('syncShell()',ctx);assert.ok(!txt(bar).includes('ДЕМО'));assert.ok(txt(bar).includes('B'));assert.ok(!txt(bar).includes('A'));
assert.ok(!render(true,false,'B').includes('ДЕМО'));assert.ok(!render(false,true,'B').includes('ДЕМО'));
console.log('DEMO_HEADER_OK: missing/unknown/real/demo profiles across journal, invoice and profile; organization change resets prior state');
