"use strict";
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict");
const code=fs.readFileSync(require("node:path").join(__dirname,"../web/bank-ui.js"),"utf8");
let sent;
const ctx={
 URLSearchParams,AbortController,setTimeout,clearTimeout,console,
 displayMoney:n=>String(n/100)+" ₽",csrf:()=>"syntheticcsrf",
 fetch:async(url,params)=>{sent={url,params};return {ok:true,json:async()=>({ok:true})}},
};
vm.createContext(ctx);vm.runInContext(code,ctx);
const run=(expr)=>vm.runInContext(expr,ctx);
assert.match(run('bankError({code:"bank_account_identity_conflict"})'),/БИК.*заблокирована/);
assert.equal(run('bankAmount(null)'),"—");
assert.equal(run('bankAmount(12345,"+")'),"+123.45 ₽");
assert.equal(run('bankAmount(9007199254740992)'),"—");
assert.equal(run('bankCount(2)'),"2 новые операции");
assert.equal(run('bankCount(12)'),"12 новых операций");
assert.equal(run('bankCount(21)'),"21 новая операция");
assert.equal(run('bankMatches({direction:"in",review_status:"unmatched",number:"42",party_name:"Пример",party_inn:"123",amount:12345,purpose:"Оплата"},"review","оплата")'),true);
assert.equal(run('bankMatches({direction:"in",review_status:"unmatched",number:"42",amount:12345},"out","")'),false);
ctx.sample={account:"40802810000000000001",revision:5,preview_token:"synthetic-token",operations:[],start:"2026-01-01",end:"2026-01-03",opening:10000,incoming:200,outgoing:100,closing:10100,count:3,new_count:2,existing_count:1};
ctx.scope={account:ctx.sample.account,revision:5,actor:"synthetic",id:"org-synthetic"};
assert.equal(run('bankPreviewValid(sample,scope)'),true);
ctx.sample.closing=10101;assert.equal(run('bankPreviewValid(sample,scope)'),false);ctx.sample.closing=10100;
ctx.file={name:"synthetic.txt",size:500};
(async()=>{
 await run('bankBinary("preview",scope,file)');
 assert.equal(sent.params.body,ctx.file);assert.equal(sent.params.headers["Content-Type"],"application/octet-stream");assert.equal(sent.params.credentials,"same-origin");
 await run('bankBinary("commit",scope,file,sample)');
 assert.equal(sent.params.body,ctx.file);assert.equal(sent.params.headers["X-Mini-Bank-Preview"],ctx.sample.preview_token);assert.equal(sent.params.headers["X-Mini-Bank-Revision"],"5");
 console.log("BANK_UI_CLIENT_OK: money, counts, current-page filtering, preview balance, raw file request contract");
})().catch(e=>{console.error(e);process.exit(1)});
