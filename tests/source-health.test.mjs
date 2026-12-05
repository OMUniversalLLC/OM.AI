import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../apps-script/Monitor.gs',import.meta.url),'utf8');
function context(responses) {
  const ctx={omProps_:()=>({getProperty:()=> 'test-key'}),omNow_:()=> '2026-12-05T00:00:00Z',
    omNum_:Number,omRound_:Math.round,omUrl_:x=>x,
    omJson_:()=>{const x=responses.shift();if(x instanceof Error)throw x;return x;}};
  vm.createContext(ctx);vm.runInContext(source,ctx);ctx.omSaveSignals_=()=>0;return ctx;
}
const store={store_id:'TEST'};
const flow={flowSegmentData:{currentSpeed:20,freeFlowSpeed:40}};
for(const incidents of [new Error('Unavailable'),{}]) {
  const r=context([flow,incidents]).omTomTom_(store,28,-82);
  assert.equal(r.status,'partial');assert.match(r.detail,/unavailable/i);
  assert.doesNotMatch(r.detail,/0 incident/);
}
assert.equal(context([flow,{incidents:[]}]).omTomTom_(store,28,-82).status,'ok');
assert.equal(context([{}, {incidents:[]}]).omTomTom_(store,28,-82).status,'partial');
const point={properties:{forecastHourly:'https://example.test/hourly'}};
assert.equal(context([point,{properties:{periods:[]}},{features:[]}]).omWeather_(store,28,-82).status,'partial');
assert.throws(()=>context([point,{properties:{periods:[]} },{}]).omWeather_(store,28,-82),/feature list/);
const weather={properties:{periods:[{shortForecast:'Clear',temperature:75,startTime:'2026-12-05T00:00:00Z'}]}};
assert.equal(context([point,weather,{features:[]}]).omWeather_(store,28,-82).status,'ok');
const news=context([]);
news.UrlFetchApp={fetch:()=>({getResponseCode:()=>200,getContentText:()=>'<invalid/>'})};
news.XmlService={parse:()=>({getRootElement:()=>({getChild:()=>null})})};
assert.throws(()=>news.omNews_(store),/RSS channel/);
console.log('External source failure/empty-response tests passed');
