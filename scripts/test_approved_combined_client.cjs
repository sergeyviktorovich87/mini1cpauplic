/* Integration regression for shared mutation dispatch, separate from feature tests. */
"use strict";
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict");
const source=fs.readFileSync("web/server-ui.js","utf8");
const a=source.indexOf("async function write("),b=source.indexOf("function renderPending(",a);
assert.ok(a>=0&&b>a);
const ctx=vm.createContext({crypto:{randomUUID:()=>"11111111-1111-4111-8111-111111111111"},console});
vm.runInContext(`
var pending=null,org={id:"A",role:"owner",revision:0},user={actor:"owner",appearance_scope:"scope"},snapshot={revision:0},tab="catalog",statusFilter="pending",settingsMode="child",settingsOrigin="home",page=1,query="",month="",received=[],alerts=[],continued=[],plan=null,failed=false,roleChange=false;
const base=()=>"/orgs/A/",canWrite=()=>org.role!=="viewer",readIssueKey=()=>null,saveIssueKey=()=>{},resetEditor=()=>{},forgetIssue=()=>{},directoryScope=()=>({actor:user.actor,id:org.id,role:org.role,appearance:user.appearance_scope}),alert=x=>alerts.push(x),printLayoutScreen=async f=>continued.push(f);
const load=async()=>{if(roleChange)org.role="viewer";snapshot={revision:org.revision}};
const api=async(path,method,body,key,actor)=>{received.push([path,method,JSON.stringify(body),key,actor]);if(failed)throw Error("lost");org.revision=body.expected_revision+1;return {...plan,revision:org.revision}};
const sendCatalogSourcePending=async p=>{received.push(["catalog-source",p.catalogSource.role,p.key]);return api(p.path,"POST",p.body,p.key,p.actor)};
const sendImportRawPending=async p=>{received.push(["import-raw",p.key]);org.revision++;return {created:75,revision:org.revision}};
const renderPending=()=>received.push(["unknown"]);
`,ctx);
vm.runInContext(source.slice(a,b),ctx);
const ev=s=>vm.runInContext(s,ctx);
const js=x=>JSON.parse(JSON.stringify(x));
(async()=>{
 ev('plan={form:"invoice",issuance_enabled:true};tab="profile"');
 await ev('write("print-layouts",{form:"invoice",payload:{}},0)');assert.deepEqual(js(ev("continued")),["invoice"]);
 ev('plan={id:"contract"};var callback=()=>continued.push("contract")');
 await ev('write("parties/P/contracts",{contract:null,details:{}},1,callback)');assert.deepEqual(js(ev("continued")),["invoice","contract"]);
 ev('plan={id:"source"};tab="catalog";statusFilter="pending"');
 await ev('write("catalog-import-pending",{entry:"source",complete:false,details:{}},2)');
 const edit=js(ev("received.slice(-2)"));assert.equal(edit[0][0],"catalog-source");assert.equal(edit[0][1],"owner");
 assert.match(edit[1][0],/\/catalog-import-pending$/);assert.equal(JSON.parse(edit[1][2]).expected_revision,2);
 assert.deepEqual(js(ev("continued")),["invoice","contract"]);
 ev('pending={path:"/orgs/A/directory-import/commit",key:"raw-key",actor:user.actor,orgId:org.id,importUpload:{}}');
 await ev("sendPending()");assert.equal(ev("tab"),"catalog");assert.equal(ev("statusFilter"),"pending");assert.equal(ev("settingsMode"),null);assert.match(ev("alerts.at(-1)"),/75/);
 // Lost contract response must not invoke its after callback on replay.
 ev('plan={id:"contract2"};failed=true;var rev=org.revision');
 await ev('write("parties/P/contracts",{contract:null,details:{}},rev,()=>continued.push("unsafe"))');assert.equal(ev("pending.uncertain"),true);
 const before=js(ev("received.at(-2)"));ev("failed=false");await ev("sendPending()");assert.deepEqual(js(ev("received.at(-1)")),before);assert.equal(ev("pending"),null);assert.deepEqual(js(ev("continued")),["invoice","contract"]);
 // A role changed by load cannot reopen constructor or invoke another callback.
 ev('plan={form:"invoice",issuance_enabled:true};roleChange=true;rev=org.revision');
 await ev('write("print-layouts",{form:"invoice",payload:{}},rev,()=>continued.push("unsafe"))');assert.deepEqual(js(ev("continued")),["invoice","contract"]);assert.equal(ev("org.role"),"viewer");
 console.log("APPROVED_COMBINED_CLIENT_OK shared routing, exact retries, callback scope, import route and constructor reopening");
})().catch(e=>{console.error(e);process.exit(1)});
