"use strict";
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const source=fs.readFileSync(require("node:path").join(__dirname,"../web/server-ui.js"),"utf8");
const start=source.indexOf("async function readContractData("),end=source.indexOf("\nfunction contractRow",start);
assert.ok(start>=0&&end>start);
const legacy=process.argv.includes("--legacy");
const oldSource=fs.readFileSync(require("node:path").join(__dirname,"../web/realization-ui.js"),"utf8");
const oldStart=oldSource.indexOf("async function readDocumentData("),oldEnd=oldSource.indexOf("\nasync function realWrite",oldStart);
const def=legacy?oldSource.slice(oldStart,oldEnd).replace("readDocumentData(","readContractData("):source.slice(start,end),scope={id:"org",actor:"owner",revision:1};
function deferred(){let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}}
async function scenario(change,{bad=false}={}){
 let live=true,current=true,hidden=0;
 const entered=deferred(),sessionResult=deferred();
 const ctx=vm.createContext({currentDocumentScope:()=>current,api:async()=>({revision:bad?2:1,rows:[{text:"A"}]}),session:()=>{entered.resolve();return sessionResult.promise},realHide:()=>hidden++,document:{hidden:false},foregroundCheck:false,foregroundGate:false});
 vm.runInContext(def,ctx);
 const p=ctx.readContractData(scope,"parties/A/contracts",()=>live&&(legacy?current:true));
 await entered.promise;
 if(change==="buyer switch"||change==="manual"||change==="close")live=false;
 if(change==="org change")current=false;
 sessionResult.resolve(true);
 const result=await p;
 return {result,hidden}
}
(async()=>{
 for(const change of ["buyer switch","manual","close"]){const {result,hidden}=await scenario(change);assert.equal(result,null,change);assert.equal(hidden,0,change)}
 for(const change of ["org change","revision mismatch"]){const {result,hidden}=await scenario(change,{bad:change==="revision mismatch"});assert.equal(result,null,change);assert.equal(hidden,1,change)}
 const valid=await scenario("none");assert.equal(valid.result.revision,1);assert.equal(valid.hidden,0);
 console.log("CONTRACT_DELAYED_SESSION_OK 6/6");
})().catch(e=>{console.error(e);process.exit(1)});
