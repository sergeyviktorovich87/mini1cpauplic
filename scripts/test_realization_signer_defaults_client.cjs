// Exact realization default helper and source wiring; no browser/backend write.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const src=fs.readFileSync(path.join(__dirname,'../web/realization-ui.js'),'utf8');
const extract=(a,b)=>{const x=src.indexOf(a),y=src.indexOf(b,x);assert.ok(x>=0&&y>x);return src.slice(x,y)};
const code=extract('function realTransferDefaults()','\nconst realTransferLabels')+extract('function realInvoicePrefill(','\nfunction realField(')+(src.includes('async function realDraftSignerData(')?extract('async function realDraftSignerData(','\nasync function realForm('):'');
let calls=[],valid=true,write=true,profileReady=true,reply;
const ctx=vm.createContext({dateNow:()=> '2026-12-29',realFetch:async(s,endpoint)=>{calls.push([s,endpoint]);return reply},realCurrent:()=>valid,canWrite:()=>write,orgProfileReady:profileReady});
vm.runInContext(code,ctx);
const fields=['seller_position','seller_name','seller_authority'], defaults={seller_position:'Директор',seller_name:'Синтетическое имя',seller_authority:'Устав'},buyerFields=['buyer_position','buyer_name','buyer_authority'];
const run=async(kind,record=null)=>{ctx.kind=kind;ctx.record=record;return JSON.parse(JSON.stringify(await vm.runInContext('realDraftSignerData("scope",kind,record)',ctx)))};
const values=(doc,keys)=>Object.fromEntries(keys.map(k=>[k,doc[k]]));
(async()=>{
 reply={realization_defaults:defaults};
 for(const kind of ['act','upd2']){
  const d=await run(kind);assert.deepEqual(values(d,fields),defaults);assert.ok(buyerFields.every(k=>d[k]===''));
  if(kind==='upd2'){assert.equal(d.transfer.seller_responsible_name,'');assert.equal(d.transfer.seller_responsible_position,'');assert.equal(d.transfer.received_date,null);assert.equal(d.transfer.buyer_responsible_name,'')}
 }
 assert.deepEqual(calls,[["scope","profile"],["scope","profile"]]);
 const old={id:'old',status:'draft',data:{kind:'act',seller_position:'Manual',seller_name:'',seller_authority:'',buyer_name:'Manual buyer'}};assert.deepEqual(await run('act',old),old.data);assert.equal(calls.length,2);
 const empty={id:'oldblank',status:'draft',data:{kind:'upd2',seller_position:'',seller_name:'',seller_authority:''}};assert.deepEqual(await run('upd2',empty),empty.data);assert.equal(calls.length,2);
 const explicit={status:'draft',data:{kind:'act',seller_name:'Explicit'}};assert.deepEqual(await run('act',explicit),explicit.data);assert.equal(calls.length,2);
 const invoice={id:'inv',party:'p',buyer:{name:'Buyer'},number:1,date:'2026-12-25',contract:'Contract',vat:'none',lines:[{name:'Service',qty:1000,price:200}]};ctx.invoice=invoice;const linked=JSON.parse(JSON.stringify(vm.runInContext('realInvoicePrefill("upd2",invoice)',ctx)));
 const d=await run('upd2',linked);assert.deepEqual(values(d,fields),defaults);assert.equal(d.invoice,'inv');assert.deepEqual(d.lines,linked.data.lines);assert.deepEqual(d.transfer,linked.data.transfer);
 assert.equal(linked.data.seller_name,'');
 valid=false;assert.equal(await run('act'),null);valid=true;write=false;assert.equal(await run('act'),null);write=true;ctx.orgProfileReady=false;assert.equal(await run('act'),null);ctx.orgProfileReady=true;
 reply={realization_defaults:{seller_name:'Incomplete'}};assert.equal((await run('act')).seller_name,'');
 reply={};assert.equal((await run('act')).seller_name,'');
 assert.ok(src.includes('d=await realDraftSignerData(s,kind,record)'));assert.ok(src.includes('if(!d||!realCurrent(s)||!canWrite()||orgProfileReady!==true)return;'));
 console.log('REALIZATION_SIGNER_DEFAULTS_OK: new act/UPD, linked invoice, old draft untouched, explicit manual choice, buyer/receipt untouched, stale/invalid defaults denied');
})().catch(err=>{console.error(err);process.exit(1)});
