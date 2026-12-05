import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8');
const loader=html.split('\n').find(line=>line.startsWith('async function v14Read('));
const start=html.indexOf('async function v14Parallel(');
const pool=html.slice(start,html.indexOf('\n}',start)+2);
for(const [count,width,expected] of [[0,23,0],[2500,23,3],[10000,23,10],[2500,48,4],[20000,64,32]]){
 const requests=[];
 const ctx={v14Epoch:1,v14Cache:new Map(),sheets:{token:'synthetic'},sheetsSignedIn:()=>true,
   v14BookMeta:async()=>({sheets:[{properties:{title:'synthetic',lastRow:count,lastColumn:width,gridProperties:{columnCount:width}}}]}),
   columnLabel:n=>{let s='';for(;n>0;n=Math.floor((n-1)/26))s=String.fromCharCode(65+(n-1)%26)+s;return s;},
   getSheetValues:async(book,tab,range)=>{
     requests.push(range);const m=/^[A-Z]+(\d+):[A-Z]+(\d+)$/.exec(range),first=+m[1],last=+m[2];
     assert.ok(last-first+1<=1000);assert.ok((last-first+1)*width<=40000);
     // Include interior blanks and trimmed trailing rows to verify physical row positions.
     return Array.from({length:last-first},(_,i)=>(first+i)%7===0?[]:[first+i]);
   }};
 vm.createContext(ctx);vm.runInContext(loader,ctx);
 const [rows,duplicate]=await Promise.all([ctx.v14Read('sales','synthetic',width),ctx.v14Read('sales','synthetic',width)]);
 assert.equal(rows,duplicate);assert.equal(rows.length,count);assert.equal(requests.length,expected);
 for(let i=0;i<rows.length;i++)if(rows[i].length)assert.equal(rows[i][0],i+1);
 await ctx.v14Read('sales','synthetic',width);assert.equal(requests.length,expected);
 ctx.v14Cache.clear();ctx.getSheetValues=async()=>{throw Error('temporary failure');};
 if(count){await assert.rejects(ctx.v14Read('sales','synthetic',width),/temporary/);assert.equal(ctx.v14Cache.size,0);}
}
const ctx={};vm.createContext(ctx);vm.runInContext(pool,ctx);
let active=0,peak=0;const started=[],release=new Map();
const result=ctx.v14Parallel([0,1,2,3,4],job=>{
 started.push(job);peak=Math.max(peak,++active);
 return new Promise(resolve=>release.set(job,()=>{active--;resolve(job*2);}));
});
assert.deepEqual(started,[0,1,2]);
release.get(1)();await new Promise(resolve=>setImmediate(resolve));
assert.deepEqual(started,[0,1,2,3]); // slot refills without waiting for slow job 0
release.get(3)();await new Promise(resolve=>setImmediate(resolve));
assert.deepEqual(started,[0,1,2,3,4]);
release.get(4)();release.get(2)();release.get(0)();
assert.deepEqual(Array.from(await result),[0,2,4,6,8]);assert.equal(peak,3);
assert.equal((await ctx.v14Parallel([],()=>{throw Error('must not run');})).length,0);
let releaseFailure,releaseSlow;const failureStarted=[];
const rejected=ctx.v14Parallel([0,1,2,3],job=>{failureStarted.push(job);return new Promise((resolve,reject)=>{if(job===0)releaseFailure=()=>reject(Error('blocked'));else releaseSlow=resolve;});});
releaseFailure();await assert.rejects(rejected,/blocked/);releaseSlow();await new Promise(resolve=>setImmediate(resolve));
assert.deepEqual(failureStarted,[0,1,2]);
console.log('PASS: reduced requests, gateway bounds, row ordering/blanks, shared cache, retry, work-conserving three-worker queue');
