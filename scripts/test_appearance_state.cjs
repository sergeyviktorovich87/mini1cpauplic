"use strict";
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class Node{
 constructor(){this.children=[];this.attrs={};this.dataset={};this.hidden=false;this.isConnected=true;}
 append(...nodes){this.children.push(...nodes)}
 prepend(...nodes){this.children.unshift(...nodes)}
 replaceChildren(...nodes){this.children=nodes}
 setAttribute(k,v){this.attrs[k]=String(v);if(k==="hidden")this.hidden=true}
 removeAttribute(k){delete this.attrs[k];if(k==="hidden")this.hidden=false}
 addEventListener(){}
 querySelectorAll(){return []}
 querySelector(){return null}
 remove(){this.isConnected=false}
}
const app=new Node(),notice=new Node(),body=new Node(),root=new Node(),meta=new Node(),store=new Map(),responses=[];
const media={matches:false,addEventListener(){}};
let throwOnSet=false,decodeRelease=null,draws=0;
Node.prototype.getContext=function(){return {drawImage(){draws++}}};
const c=vm.createContext({document:{hidden:false,documentElement:root,body,querySelector:s=>({"#app":app,"#notice":notice,'meta[name="theme-color"]':meta})[s],createElement:()=>new Node(),createTextNode:s=>s,addEventListener(){},cookie:"csrftoken=test"},
 window:{localStorage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>{if(throwOnSet)throw Error("quota");store.set(k,v)}},matchMedia:()=>media,addEventListener(){},confirm(){return false},scrollTo(){}},
 Node,Blob,createImageBitmap:(blob)=>new Promise(resolve=>{decodeRelease=resolve}),URLSearchParams,navigator:{},isSecureContext:true,Intl,Date,AbortController,setTimeout,clearTimeout,console,location:{reload(){}},atob:s=>Buffer.from(s,"base64").toString("binary"),
 fetch:async()=>{if(!responses.length)throw Error("unexpected fetch");const r=responses.shift();if(r instanceof Error)throw r;return {ok:true,status:200,json:async()=>r}}});
vm.runInContext(fs.readFileSync(process.argv[2]||"web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),c);
const ev=s=>vm.runInContext(s,c),get=s=>JSON.parse(JSON.stringify(ev(s)));
(async()=>{
 const A="a".repeat(64),B="b".repeat(64),C="c".repeat(64);c.A=A;c.B=B;c.C=C;
 const k=s=>"mini1c:appearance:v1:"+s;
 assert.deepEqual(get("apRead('1')"),get("AP_DEFAULT"));
 assert.equal(ev("apKey('1')"),null);ev("user={actor:'1',appearance_scope:A,organizations:[]}");
 assert.equal(ev("apKey('2')"),null);assert.equal(ev("apKey('1')"),k(A));
 assert.equal(ev("AP_DEFAULT.opacity"),85);
 for(const value of [55,60,65,70,75,80,85,90,95,97,100]){c.value=value;ev("apSave('1',{opacity:value})");assert.equal(ev("apRead('1').opacity"),value);}
 c.value=54;assert.equal(ev("apNormalize({opacity:value}).opacity"),85);
 ev("apSave('1',{theme:'dark',accent:'teal',background:'plain',size:125,density:'compact',opacity:85})");
 ev("user={actor:'2',appearance_scope:B,organizations:[]};apSave('2',{theme:'system',accent:'blue'})");
 assert.equal(ev("apRead('2').theme"),"system");assert.equal(ev("apRead('1').theme"),"light");
 store.set(k(C),JSON.stringify({theme:"url(http://x)",accent:"x",background:"photo",photo:"data:image/svg+xml;base64,abc=",opacity:0,size:999,density:"evil"}));
 ev("user={actor:'3',appearance_scope:C,organizations:[]}");
 assert.deepEqual(get("apRead('3')"),get("AP_DEFAULT"));
 ev("user={actor:'1',appearance_scope:A,organizations:[]}");
 const prior=store.get(k(A));throwOnSet=true;
 assert.throws(()=>ev("apSave('1',{theme:'light'})"));
 assert.equal(store.get(k(A)),prior);throwOnSet=false;
 ev("apRestore()");
 assert.equal(root.attrs["data-mini-theme"],"dark");assert.equal(root.attrs["data-mini-accent"],"teal");assert.equal(root.attrs["data-mini-size"],"125");assert.equal(meta.attrs["content"],"#171926");
 ev("document.hidden=true;apRestore(true)");assert.deepEqual(root.attrs,{});assert.equal(meta.attrs["content"],"#f5f5fa");
 ev("document.hidden=false;foregroundCheck=true;apRestore()");assert.deepEqual(root.attrs,{});
 ev("foregroundCheck=false;apRestore()");assert.equal(root.attrs["data-mini-theme"],"dark");
 responses.push(Error("network"));await assert.rejects(ev("session()"));assert.deepEqual(root.attrs,{});
 responses.push({authenticated:true,actor:"2",appearance_scope:B,organizations:[]});
 assert.equal(await ev("session()"),false);assert.equal(ev("user"),null);assert.deepEqual(root.attrs,{});
 ev("user={actor:'2',appearance_scope:B,organizations:[]};apRestore()");assert.equal(root.attrs["data-mini-theme"],"light");assert.equal(root.attrs["data-mini-accent"],"blue");
 media.matches=true;ev("apRestore(true)");assert.equal(root.attrs["data-mini-theme"],"dark");
 // Same numeric actor with changed scope must invalidate the old DOM/session.
 responses.push({authenticated:true,actor:"2",appearance_scope:C,organizations:[]});
 assert.equal(await ev("session()"),false);assert.equal(ev("user"),null);assert.deepEqual(root.attrs,{});
 ev("clear()");assert.deepEqual(root.attrs,{});assert.equal(ev("appearanceActor"),null);
 // Reject unsafe file types, invalid base64 and excessive dimensions before decode.
 assert.throws(()=>ev("apBytes('data:image/svg+xml;base64,AAAA')"));
 assert.throws(()=>ev("apImageSize(new Uint8Array([0,1,2]))"));
 assert.throws(()=>ev("apCheckImageSize({width:8192,height:8192})"));
 assert.doesNotThrow(()=>ev("apCheckImageSize({width:4032,height:3024})"));
 const jpeg=new Uint8Array([255,216,255,192,0,11,8,0,64,0,96,1,1,17,0]);
 c.jpeg=jpeg;assert.deepEqual(get("apImageSize(jpeg)"),{width:96,height:64,type:"image/jpeg"});
 // A decode completion after clear or account/scope change may not publish pixels.
 c.photo="data:image/jpeg;base64,"+Buffer.from(jpeg).toString("base64");
 ev("user={actor:'1',appearance_scope:A,organizations:[]};apSave('1',{theme:'dark',background:'photo',photo});apRestore()");
 const firstCanvas=ev("appearanceCanvas");assert.ok(firstCanvas.hidden);assert.ok(decodeRelease);
 const release=decodeRelease;ev("clear()");
 assert.equal(firstCanvas.isConnected,false);
 release({width:96,height:64,close(){}});await new Promise(r=>setImmediate(r));
 assert.equal(draws,0);assert.equal(ev("appearanceCanvas"),null);assert.deepEqual(root.attrs,{});
 // A verified, still-current decode does publish only this account's canvas.
 ev("user={actor:'1',appearance_scope:A,organizations:[]};apRestore()");
 const validCanvas=ev("appearanceCanvas");assert.ok(validCanvas.hidden);
 decodeRelease({width:96,height:64,close(){}});await new Promise(r=>setImmediate(r));
 assert.equal(draws,1);assert.equal(validCanvas.hidden,false);
 // A different opaque scope, including reused primary key, cannot read prior photo.
 responses.push({authenticated:true,actor:"1",appearance_scope:C,organizations:[]});
 assert.equal(await ev("session()"),false);
 assert.equal(validCanvas.isConnected,false);assert.equal(ev("appearanceCanvas"),null);assert.deepEqual(root.attrs,{});
 
 console.log("APPEARANCE_STATE_OK local actor isolation, invalid-prefs fallback, atomic storage quota, dark/system, clear/hidden/failed-session neutral, changed-account neutral, bounded image headers");
})().catch(e=>{console.error(e);process.exit(1)});
