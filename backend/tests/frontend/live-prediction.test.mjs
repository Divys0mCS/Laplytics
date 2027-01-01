import test from "node:test";
import assert from "node:assert/strict";
import {ForecastRequest,predictionKey,validForecast} from "../../app/web/live-prediction.mjs";

const key={epoch:"test-epoch",driver:22,completed_laps:1};
const result={mode:"fixture",session_key:42,epoch:key.epoch,driver_number:22,completed_laps:1,
  status:"ready",target_lap:2,model_version:"synthetic-pace-1",validation:"synthetic_fixture_only",
  nominal_coverage:.9,lower_ms:19000,prediction_ms:20000,upper_ms:21000,baseline_ms:20000};

test("checkpoint is current, connected and completed",()=>{
  const state={status:"running",resumeHead:null,cursor:{epoch:key.epoch},
    get:()=>({channels:{completed_laps:1}})};
  assert.deepEqual(predictionKey(state,22,true),key);
  assert.equal(predictionKey(state,22,false),null);
  assert.equal(predictionKey({...state,status:"completed"},22,true),null);
  assert.equal(predictionKey({...state,resumeHead:4},22,true),null);
});

test("reject foreign or invalid predictions",()=>{
  assert.equal(validForecast(result,key,42),true);
  assert.equal(validForecast({...result,driver_number:11},key,42),false);
  assert.equal(validForecast({...result,target_lap:3},key,42),false);
  assert.equal(validForecast({...result,lower_ms:30000},key,42),false);
});

test("deduplicate, cancel, and discard outdated async replies",async()=>{
  const pending=[],shown=[];
  const request=new ForecastRequest(42,(r,label)=>shown.push([r,label]),
    (url,options)=>new Promise(resolve=>pending.push({resolve,options})));
  const first=request.update(key);
  await request.update(key);
  assert.equal(pending.length,1);
  const second=request.update({...key,driver:11});
  assert.equal(pending[0].options.signal.aborted,true);
  pending[0].resolve({ok:true,json:async()=>result});
  await first;
  assert.equal(shown.some(([r])=>r),false);
  pending[1].resolve({ok:true,json:async()=>({...result,driver_number:11})});
  await second;
  assert.equal(shown.at(-1)[0].driver_number,11);
  await request.update(null,"Disconnected");
  assert.deepEqual(shown.at(-1),[null,"Disconnected"]);
});
