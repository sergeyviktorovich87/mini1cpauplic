"use strict";
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const source=fs.readFileSync(require("node:path").join(__dirname,"../web/server-ui.js"),"utf8");
function extract(start,end){const a=source.indexOf(start),b=source.indexOf(end,a);assert.ok(a>=0&&b>a);return source.slice(a,b)}
const preferred=extract(" async function offerPreferred(){","\n buyerSelect.addEventListener"),commit=extract(" function commitInvoice(issue){","\n editor=el(");
function deferred(){let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}}
async function scenario(issue){
 const api=deferred(),preflight=deferred(),entered=deferred();
 const ctx=vm.createContext({api,preflight,entered,issue});
 vm.runInContext(`let contractSeq=0,selectedContract=null;const editor={isConnected:true,reportValidity:()=>true},contractValue={value:""},buyerSelect={value:"party"},draft=null,copy=null;const realScope=()=>({}),contractScope=()=>true,currentDocumentScope=()=>true,navigationAllowed=()=>true,validScope=()=>true,alert=()=>{};const updateContract=(value,id)=>{contractValue.value=value;selectedContract=id};let requested=0;const contractPath=party=>"parties/"+party+"/contracts";const readContractData=()=>{requested++;return api.promise};const FormData=function(){this.contract=contractValue.value};let captured=null;const submitInvoice=async f=>{captured={contract:f.contract,id:selectedContract};entered.resolve();await preflight.promise};const run=f=>f();${preferred}\n${commit}`,ctx);
 const pending=vm.runInContext('offerPreferred()',ctx);assert.equal(vm.runInContext('requested',ctx),1);const submitted=vm.runInContext('commitInvoice(issue)',ctx);await entered.promise;
 api.resolve({party:'party',rows:[{text:'Предпочтительный',id:'late-id',preferred:true}]});await pending;
 const result=vm.runInContext('JSON.stringify({captured,current:contractValue.value,selectedContract})',ctx);
 assert.deepEqual(JSON.parse(result),{captured:{contract:'',id:null},current:'',selectedContract:null});preflight.resolve();await submitted;
}
const send=extract("async function sendPending(){","\nfunction renderPending(){");
async function continuation(kind,mode){
 const ctx=vm.createContext({kind,mode});
 vm.runInContext(`let called=0,layoutOpened=0,notices=[],rendered=0,snapshot={revision:2},org={id:"org",role:"owner",revision:2},user={actor:"actor",appearance_scope:"scope"},settingsMode="root",tab="home",page=1;
 let pending={path:kind==="layout"?"orgs/org/print-layouts":"orgs/org/parties/party/contracts",body:{form:"invoice"},key:"key",actor:"actor",orgId:"org",role:"owner",appearanceScope:"scope",after:kind==="contract"?()=>{called++}:null};
 let attempts=0;const api=async()=>{attempts++;if(mode==="retry"&&attempts===1)throw Error("offline");return {revision:2,form:"invoice",issuance_enabled:true}},resetEditor=()=>{},alert=x=>notices.push(x),printLayoutScreen=async()=>{layoutOpened++},renderPending=()=>{rendered++},load=async()=>{snapshot={revision:2};if(mode==="scope-change")user.appearance_scope="new-scope"};${send}`,ctx);
 await vm.runInContext('sendPending()',ctx);if(mode==="retry")await vm.runInContext('sendPending()',ctx);
 const result=JSON.parse(vm.runInContext('JSON.stringify({called,layoutOpened,rendered})',ctx));
 assert.deepEqual(result,{called:kind==="contract"&&mode==="normal"?1:0,layoutOpened:kind==="layout"&&mode==="normal"?1:0,rendered:mode==="retry"?1:0});
}
(async()=>{await scenario(true);await scenario(false);console.log('CONTRACT_LAYOUT_CAPTURE_OK 2/2');for(const kind of ["layout","contract"])for(const mode of ["normal","retry","scope-change"])await continuation(kind,mode);console.log('CONTRACT_LAYOUT_CONTINUATION_OK 6/6')})().catch(e=>{console.error(e);process.exit(1)});
