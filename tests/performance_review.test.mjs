import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8');
function extract(name){const start=html.indexOf('async function '+name+'(');assert.ok(start>=0);return html.slice(start,html.indexOf('\n}',start)+2);}
function harness({last=2,allocated=10000,pause=false,fail=false}={}){
 const calls=[];let active=0,peak=0,release;
 const gate=pause?new Promise(resolve=>release=resolve):Promise.resolve();
 const names=['daily','monthly','issues','runs'];
 const ctx={sheets:{auth:1,token:'synthetic'},storesSheets:{monecloud:['Source','configured']},
   sheetsSignedIn:()=>true,state:{view:'salesreview'},renderView(){},columnLabel:()=> 'B',
   mcSnapshot:raw=>({raw}),mcSchemas:Object.fromEntries(names.map(n=>[n,'a,b'])),
   getSheet:async(book,path,params)=>{
     calls.push({path,params});
     if(!path){await gate;return {properties:{title:'OM AI Private Operations Data'},sheets:names.map(title=>({properties:{title,...(last===undefined?{}:{lastRow:last}),gridProperties:{rowCount:allocated,columnCount:2}}}))};}
     peak=Math.max(peak,++active);await new Promise(resolve=>setImmediate(resolve));active--;
     if(fail)throw Error('read unavailable');
     assert.equal(params.valueRenderOption,'UNFORMATTED_VALUE');return {values:[['a','b'],[1,2]]};
   }};
 vm.createContext(ctx);
 vm.runInContext('let mcReview=null,mcRequest=0,mcPending=null;'+extract('v14Parallel')+extract('readMcReview')+extract('mcReadSnapshot'),ctx);
 return {ctx,calls,release,peak:()=>peak,result:()=>vm.runInContext('mcReview',ctx)};
}
const h=harness();await Promise.all([h.ctx.readMcReview(),h.ctx.readMcReview(),h.ctx.readMcReview()]);
assert.equal(h.calls.filter(x=>!x.path).length,1);
assert.equal(h.calls.filter(x=>x.path).length,4);
assert.equal(h.peak(),3);
assert.ok(h.calls.filter(x=>x.path).every(x=>decodeURIComponent(x.path).endsWith('A1:B2')));
assert.equal(Object.keys(h.result().raw).length,4);
await h.ctx.readMcReview();assert.equal(h.calls.filter(x=>!x.path).length,2); // explicit refresh still reads fresh data
const empty=harness({last:0});await empty.ctx.readMcReview();assert.equal(empty.calls.length,1);
const wideAllocation=harness({last:2,allocated:50000});await wideAllocation.ctx.readMcReview();assert.ok(wideAllocation.result().raw);
const bad=harness({last:20001,allocated:50000});await bad.ctx.readMcReview();assert.match(bad.result().error,/review limit/);
const stale=harness({pause:true});const task=stale.ctx.readMcReview();stale.ctx.sheets.auth++;stale.release();await task;
assert.equal(stale.calls.length,1);assert.equal(stale.result(),null);
const broken=harness({fail:true});await broken.ctx.readMcReview();assert.match(broken.result().error,/read unavailable/);
assert.equal(vm.runInContext('mcPending',broken.ctx),null);
console.log('PASS: shared Sales Review load, used-row bounds, three-tab concurrency, fresh refresh, empty/oversized sources and stale-session suppression');
