// Real source function, synthetic scoped data, explicit confirmation and stale input/session checks.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const ctx=vm.createContext({document:{hidden:false},app:{hidden:false,contains:()=>true},window:{confirm:()=>false},URLSearchParams});vm.runInContext(fs.readFileSync('web/realization-ui.js','utf8'),ctx);const ev=s=>vm.runInContext(s,ctx);
ev(`var foregroundCheck=false,foregroundGate=null,tab='realizations',user={actor:'a',appearance_scope:'s'},org={id:'a',role:'owner',revision:4},snapshot={revision:4},scope=realScope(),buyer='b',confirmed=false,changedCount=0,calls=[],message='',stale=false,lateEdit=false;
const controls={consignor:{value:'Old'},consignor_address:{value:'Old addr'},consignee:{value:''},consignee_address:{value:'Manual addr'},received_date:{value:''},seller_name:{value:''}};
const form={isConnected:true,querySelector:s=>controls[s.split("'")[1]]};const canWrite=()=>['owner','editor'].includes(org.role);const changed=()=>changedCount++;const alert=s=>message=s;
window.confirm=s=>confirmed;const session=async()=>{if(stale)org.revision=5;return true};
readDocumentData=async(s,path,current)=>{calls.push(path);if(lateEdit)controls.consignor.value='Manually changed';if(!current())return null;return path==='profile'?{profile:{name:'Seller',address:'Address'}}:{rows:[{id:'b',name:'Buyer',details:{name:'Buyer official',address:''},archived:false}]}};
`);
(async()=>{const seller=()=>ev(`realPrefillTransfer(scope,form,'consignor',null,()=>buyer,changed)`),recipient=()=>ev(`realPrefillTransfer(scope,form,'consignee',buyer,()=>buyer,changed)`);
 await seller();assert.equal(ev('controls.consignor.value'),'Old');assert.equal(ev('changedCount'),0);
 ev('confirmed=true');await seller();assert.equal(ev('controls.consignor.value'),'Seller');assert.equal(ev('controls.consignor_address.value'),'Address');await recipient();assert.equal(ev('controls.consignee.value'),'Buyer official');assert.equal(ev('controls.consignee_address.value'),'Manual addr');assert.equal(ev('controls.received_date.value'),'');assert.equal(ev('controls.seller_name.value'),'');assert.equal(ev('changedCount'),2);
 ev('stale=true;controls.consignor.value="Before"');await seller();assert.equal(ev('controls.consignor.value'),'Before');assert.equal(ev('changedCount'),2);
 ev('stale=false;org.revision=4;lateEdit=true');await seller();assert.equal(ev('controls.consignor.value'),'Manually changed');assert.equal(ev('changedCount'),2);
 ev('lateEdit=false;org.role="viewer"');await seller();assert.equal(ev('changedCount'),2);assert.equal(ev('calls.length'),5);console.log('REBUILT_TRANSFER_SCOPE_OK: explicit confirmation only, partial fields, stale session, manual edit and viewer gates')})().catch(e=>{console.error(e);process.exit(1)});
