import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8');
const script=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]).join('\n');
new vm.Script(script);
function extract(name){const start=script.indexOf('function '+name+'(');assert.ok(start>=0);const end=script.indexOf('\n}',start)+2;return script.slice(start,end);}
let raw={open:false},reads=[];
const ctx=vm.createContext({document:{querySelector:()=>raw},state:{view:'purchases'},demo:true,sheetsSignedIn:()=>true,v13IsView:()=>true,v13Read:v=>reads.push(v),readTrafficSheets:()=>{},readMcReview:()=>{},intelRead:()=>{},workspaceSources:{}});
vm.runInContext('let lastSheetView;'+extract('v15RawReportsOpen')+'\n'+extract('updateSheetsForView'),ctx);
vm.runInContext('updateSheetsForView()',ctx);assert.deepEqual(reads,[]);
raw.open=true;vm.runInContext('updateSheetsForView();updateSheetsForView()',ctx);assert.deepEqual(reads,['purchases']);
raw=null;vm.runInContext("state.view='fuel';updateSheetsForView()",ctx);assert.deepEqual(reads,['purchases','fuel']);
assert.match(script,/compare:false/);
assert.match(script,/v14AddDays\(v15InitialEnd,-59\)/);
console.log('PASS: script syntax, hidden report gating, expansion load, duplicate render suppression, recent-period defaults');
