"use strict";
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
class Node{
 constructor(tag=""){this.tag=tag;this.children=[];this.attrs={};this.dataset={};this.hidden=false;this.disabled=false;this.listeners={}}
 append(...c){this.children.push(...c)} prepend(...c){this.children.unshift(...c)} replaceChildren(...c){this.children=c} setAttribute(k,v){this.attrs[k]=String(v)} removeAttribute(k){delete this.attrs[k]} addEventListener(k,v){this.listeners[k]=v} querySelector(){return null} querySelectorAll(){return []} remove(){}
}
const app=new Node("app"),notice=new Node("notice"),root=new Node("html"),body=new Node("body"),meta=new Node("meta"),listeners={};
const doc={hidden:false,documentElement:root,body,querySelector:s=>({"#app":app,"#notice":notice,'meta[name="theme-color"]':meta})[s],createElement:t=>new Node(t),createTextNode:s=>String(s),addEventListener:(k,v)=>listeners[k]=v,cookie:"csrftoken=test"};
const A={authenticated:true,actor:"1",appearance_scope:"a".repeat(64),organizations:[{id:"a",name:"A",role:"owner",revision:1}]};
const validId="11111111-1111-4111-8111-111111111111";
const token={id:"AQ",rawId:new Uint8Array([1]).buffer,type:"public-key",response:{clientDataJSON:new Uint8Array([2]).buffer,attestationObject:new Uint8Array([3]).buffer,authenticatorData:new Uint8Array([4]).buffer,signature:new Uint8Array([5]).buffer,userHandle:new Uint8Array([6]).buffer},getClientExtensionResults:()=>({})};
const calls=[];let nativeCreate,nativeGet,finish={id:validId,label:"Phone"},authFinish={authenticated:true},nextSession=A,apiReject=null;
const nav={credentials:{create:()=>nativeCreate(),get:()=>nativeGet()}};
const c=vm.createContext({document:doc,window:{addEventListener(){},confirm(){return false},scrollTo(){},localStorage:{getItem(){return null}}},Node,navigator:nav,isSecureContext:true,PublicKeyCredential:{parseCreationOptionsFromJSON:o=>o,parseRequestOptionsFromJSON:o=>o},FormData:class{get(k){return k==="password"?"synthetic-password":"Phone"}},URLSearchParams,AbortController,setTimeout,clearTimeout,Intl,Date,console,location:{reload(){}},atob:s=>Buffer.from(s,"base64").toString("binary"),btoa:s=>Buffer.from(s,"binary").toString("base64"),
 mockApi:async(path,method,body,key,actor)=>{
 calls.push({path,actor});
 if(apiReject===path)throw Object.assign(Error("passkey_failed"),{status:403,code:"passkey_failed"});
 if(path==="session")return nextSession;
 if(path==="passkeys")return {keys:[]};
 if(path.endsWith("/start"))return {request_id:validId,publicKey:{}};
 if(path==="passkeys/register/finish")return finish;
 if(path==="passkeys/auth/finish")return authFinish;
 throw Error("unexpected API "+path)
 }});
vm.runInContext(fs.readFileSync(process.argv[2]||"web/server-ui.js","utf8").replace(/run\(start\);\s*$/,""),c);
const ev=s=>vm.runInContext(s,c);c.A=A;
ev("api=mockApi;user=A;org=null");
function walk(n,fn){if(!(n instanceof Node))return;fn(n);for(const k of n.children)walk(k,fn)}
function text(n){return n instanceof Node?n.children.map(text).join(" "):String(n)}
async function waitIdle(){for(let i=0;i<200;i++){if(!ev("busy")&&!ev("foregroundCheck"))return;await new Promise(r=>setTimeout(r,5))}throw Error("UI stuck busy")}
async function submitEnrollment(){
 await ev("securityScreen()");
 let form;walk(app,n=>{if(n.tag==="form"&&!form)form=n});
 assert.ok(form);
 form.listeners.submit({preventDefault(){},currentTarget:form});
 await waitIdle();
}
function reset(){doc.hidden=false;ev("clear();user=A;org=null");calls.length=0;nativeCreate=async()=>token;nativeGet=async()=>token;finish={id:validId,label:"Phone"};authFinish={authenticated:true};nextSession=A;apiReject=null;notice.textContent=""}
(async()=>{
 reset();
 // System credential manager changes visibility during the native prompt. The
 // exact foreground gate must wait for the busy operation and then reveal only
 // a revalidated account; the successful enrollment must return to the chooser.
 nativeCreate=async()=>{doc.hidden=true;listeners.visibilitychange();assert.equal(app.hidden,true);doc.hidden=false;listeners.visibilitychange();return token};
 await submitEnrollment();
 assert.equal(app.hidden,false);
 assert.equal(ev("user.actor"),"1");assert.equal(ev("org"),null);
 assert.match(text(app),/Выберите организацию, чтобы начать работу/);
 assert.match(text(app),/Биометрия включена/);
 assert.ok(calls.some(x=>x.path==="passkeys/register/finish"&&x.actor==="1"));
 assert.ok(calls.filter(x=>x.path==="session").length>=2);
 // When enrollment starts within an organization, retain its existing
 // membership and show the persistent confirmation in the Security view.
 reset();ev("org=A.organizations[0];open=(title,content)=>app.replaceChildren(content)");await submitEnrollment();
 assert.equal(ev("org.id"),"a");assert.match(text(app),/Вход по биометрии/);assert.match(text(app),/Биометрия включена/);
 // Invalid or failed registration may not claim success or navigate.
 reset();finish={label:"Phone"};await submitEnrollment();
 assert.doesNotMatch(text(app),/Биометрия включена/);assert.match(notice.textContent,/не подтвердил регистрацию/);
 reset();apiReject="passkeys/register/finish";await submitEnrollment();
 assert.match(notice.textContent,/Не удалось подтвердить ключ доступа/);assert.doesNotMatch(text(app),/Биометрия включена/);
 reset();nativeCreate=async()=>{const e=Error("Native cancelled");e.name="NotAllowedError";throw e};await submitEnrollment();
 assert.match(notice.textContent,/отменена или не завершена/);assert.ok(!calls.some(x=>x.path==="passkeys/register/finish"));
 reset();nextSession={...A,actor:"2"};await submitEnrollment();
 assert.equal(ev("user"),null);assert.doesNotMatch(text(app),/Биометрия включена/);assert.match(notice.textContent,/сеанс изменился/);
 // Login response success alone cannot establish a UI session.
 reset();ev("clear()");nextSession={authenticated:false};await ev("run(biometricLogin)");
 assert.equal(ev("user"),null);assert.match(notice.textContent,/вход не сохранён/);
 reset();ev("clear()");authFinish={authenticated:false};await ev("run(biometricLogin)");
 assert.match(notice.textContent,/не подтвердил вход/);assert.ok(!calls.some(x=>x.path==="session"));
 reset();ev("clear()");await ev("run(biometricLogin)");
 assert.equal(ev("user.actor"),"1");assert.match(text(app),/Выберите организацию/);
 console.log("PASSKEY_UI_OK: native visibility, confirmed enrollment return, malformed/denied/cancelled registration, changed actor, missing login session, valid login");
})().catch(e=>{console.error(e);process.exit(1)});
