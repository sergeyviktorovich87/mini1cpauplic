// State-focused test; does not establish real browser layout or accessibility.
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class Node {constructor(){this.children=[];this.dataset={};this.style={};this.classList={toggle(){},contains(){return false}};this.disabled=false;this.events={}}
 append(...args){this.children.push(...args)} replaceChildren(...args){this.children=args} setAttribute(k,v){this[k]=v} addEventListener(k,v){this.events[k]=v} querySelectorAll(){return []} querySelector(){return null}}
const app=new Node(),notice=new Node();
const context=vm.createContext({document:{hidden:false,querySelector:s=>s==="#app"?app:notice,createElement:()=>new Node(),createTextNode:s=>s,addEventListener(){},body:new Node(),cookie:""},Node,window:{addEventListener(){},confirm(){return false},scrollTo(){}},navigator:{},crypto:{},Intl,Date,URLSearchParams,console,AbortController,setTimeout,clearTimeout,location:{}});
let script=fs.readFileSync("web/server-ui.js","utf8").replace(/run\(start\);\s*$/,"");vm.runInContext(script,context);
const ev=s=>vm.runInContext(s,context);
ev(`var view, calls=[],saved=[];
session=async()=>true;open=(label,node)=>{view=node};run=async f=>f();
user={actor:"a",appearance_scope:"scope"};org={id:"A",role:"owner",revision:0};snapshot={revision:0};orgDemo=false;
var d={stamp:{x:1300,y:1950,w:420,h:420},signature:{x:720,y:2020,w:480,h:140}};
var u={stamp:{x:800,y:1100,w:420,h:420},signature:{x:180,y:1480,w:480,h:140}};
const f=(page,region,payload)=>({page,region,payload,default:payload});
var state={revision:0,issuance_enabled:true,forms:{invoice:f([2100,2970],[120,1800,1730,750],d),"act-copy":f([2100,2970],[120,1800,1730,750],d),"upd2-copy":f([2970,2100],[120,1000,1300,800],u)}};
api=async()=>state;write=async(path,data,rev)=>saved.push([path,data,rev]);downloadPDF=async(...args)=>calls.push(args);
function find(attr,value){function visit(n){if(!(n instanceof Node))return;if(n[attr]===value)return n;for(const x of n.children.flat(Infinity)){const v=visit(x);if(v)return v}}return visit(view)}
function byText(value){function visit(n){if(!(n instanceof Node))return;if(n.children.includes(value))return n;for(const x of n.children.flat(Infinity)){const v=visit(x);if(v)return v}}return visit(view)}
function edit(x){const i=find("aria-label","Печать X, мм");i.value=x;i.events.input()}
`);
(async()=>{
 await ev("printLayoutScreen()");assert.equal(ev('find("aria-label","Печать X, мм").value'),"130.0");
 ev('edit("1")');assert.equal(ev('byText("Сохранить макет").disabled'),true);
 ev('edit("135.2")');assert.equal(ev('byText("Сохранить макет").disabled'),false);assert.equal(ev("activeDirty()"),true);
 await ev('byText("PDF-предпросмотр").events.click()');assert.match(ev('calls[0][0]'),/print-layouts\/preview\?/);
 await ev('byText("Сохранить макет").events.click()');assert.equal(ev("saved[0][1].payload.stamp.x"),1352);assert.equal(ev("saved[0][2]"),0);
 ev('var s=find("name","form");s.value="upd2-copy";s.events.change()');assert.equal(ev('find("name","form").value'),"invoice");
 ev('window.confirm=()=>true;s.value="upd2-copy";s.events.change()');assert.equal(ev('find("aria-label","Печать X, мм").value'),"80.0");
 ev('edit("85");byText("Сбросить").events.click()');assert.equal(ev('find("aria-label","Печать X, мм").value'),"80.0");
 ev('org.revision=1');await assert.rejects(ev('byText("Сохранить макет").events.click()'));
 ev(`org.revision=0;var requestLog=[];var scope={id:"A",revision:0,actor:"a"};var active="layout1";var approved=false;
 window.confirm=()=>approved;api=async(path,method,payload)=>{requestLog.push([path,method,payload]);return path.endsWith("available")?{revision:0,active_layouts:{invoice:active}}:{revision:0,layout:active,token:"testtoken",extra_page:true,pages_by_payment_state:[1,1,1]}};
 var same=s=>org.revision===s.revision&&user.actor===s.actor;
 var documentData={invoice:{sample:1}};
 `);
 const args='scope,"invoice",{stamp:"asset"},documentData,same';
 assert.equal(await ev('confirmLayoutForIssue('+args+')'),null);
 assert.equal(ev("requestLog.length"),2);
 ev("approved=true");const selected=await ev('confirmLayoutForIssue('+args+')');assert.equal(selected.print_layout.extra_page,true);assert.equal(selected.print_layout.layout,"layout1");
 ev("active=null;requestLog=[]");assert.equal(Object.keys(await ev('confirmLayoutForIssue('+args+')')).length,0);assert.equal(ev("requestLog.length"),1);
 ev("requestLog=[]");assert.equal(Object.keys(await ev('confirmLayoutForIssue(scope,"invoice",{},documentData,same)')).length,0);assert.equal(ev("requestLog.length"),0);
 ev("org.revision=1");await assert.rejects(ev('confirmLayoutForIssue('+args+')'));
 console.log("PRINT_LAYOUT_CLIENT_OK ordinary state, invalid geometry, preview, scoped save, dirty form switch, reset, stale revision, issue confirmation/no active/no images");
})().catch(e=>{console.error(e);process.exit(1)});
