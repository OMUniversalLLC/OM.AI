import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8');
const lottery=html.split('\n').find(x=>x.startsWith('function v14Lottery('));
const ctx={mcReview:null,v14Blank:x=>x,v14Panel:(a,b,c)=>[a,b,c].join('|'),v14Obj:()=>[],v14Date:()=>true};
vm.createContext(ctx);vm.runInContext(lottery,ctx);
const failed=ctx.v14Lottery([{error:'Network unavailable',rows:[]}]);
assert.match(failed,/Network unavailable/);
assert.doesNotMatch(failed,/No approved settlement exports imported|Actual settlement feed not connected/);
assert.match(ctx.v14Lottery([{rows:[]}]),/No approved settlement exports imported/);
const start=html.indexOf('async function v13Read('),reader=html.slice(start,html.indexOf('\n}',start)+2);
const pending=[],x={source:0,tab:0,page:0};
const reports={sheetsSignedIn:()=>true,v13IsView:()=>true,v13Select:()=>x,
  v13Modules:{purchases:[['Report','exports',['test']]]},sheets:{auth:1,token:'synthetic'},
  storesSheets:{exports:['Report','configured']},state:{view:'purchases'},v13Paint(){},
  getSheet:()=>new Promise(resolve=>pending.push(resolve)),v13PageSize:100};
vm.createContext(reports);vm.runInContext('let v13Seq=0;'+reader,reports);
const old=reports.v13Read('purchases'),fresh=reports.v13Read('purchases');
pending[0]({});await old;
assert.equal(x.busy,true,'Older request must not clear the newer request loading state');
pending[1]({sheets:[{properties:{title:'test',lastRow:0,lastColumn:2,gridProperties:{columnCount:2}}}]});
await fresh;assert.equal(x.busy,false);assert.equal(x.data.last,0);
console.log('PASS: failed settlement reads remain errors; superseded requests preserve the active loading state');
