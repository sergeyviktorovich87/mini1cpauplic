const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const context=vm.createContext({document:{hidden:false},app:{hidden:false},window:{confirm:()=>false}});
vm.runInContext(fs.readFileSync("web/realization-ui.js","utf8"),context);
const ev=s=>vm.runInContext(s,context);
ev(`var busy=false,pending=null,foregroundCheck=false,foregroundGate=null,tab="realizations",user={actor:"a",appearance_scope:"scopeA"},org={id:"A",role:"owner",revision:1},snapshot={revision:1},events=[],confirmed=false,confirmation="";
 const navigationAllowed=()=>!busy&&!pending&&!document.hidden&&!foregroundCheck&&!foregroundGate;
 async function run(fn){busy=true;try{return await fn()}finally{busy=false}}
 realWrite=async(s,path,data)=>events.push([path,data.draft,s.revision]);
 window.confirm=m=>{confirmation=m;return confirmed};
 var r={id:"R",party_name:"Синтетический покупатель",status:"draft",number:null,data:{kind:"act",date:"2026-12-29"}};
 var scope=realScope();
`);
(async()=>{
 await ev("realDiscard(r,scope)");assert.equal(ev("events.length"),0);
 assert.match(ev("confirmation"),/Акт · без номера.*Синтетический покупатель.*2026-12-29.*ID R/);
 await ev("confirmed=true;realDiscard(r,scope)");assert.deepEqual(JSON.parse(ev("JSON.stringify(events)")),[["realizations/discard","R",1]]);
 await ev("r.status='prepared';realDiscard(r,scope)");assert.equal(ev("events.length"),1);
 await ev("r.status='draft';org.role='editor';realDiscard(r,realScope())");assert.equal(ev("events.length"),1);
 await ev("org.role='owner';snapshot.revision=2;org.revision=2;realDiscard(r,scope)");assert.equal(ev("events.length"),1);
 console.log("REALIZATION_DISCARD_CLIENT_OK")
})().catch(e=>{console.error(e);process.exit(1)});
