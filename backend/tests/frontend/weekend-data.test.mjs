import test from "node:test";
import assert from "node:assert/strict";
import {duration,filteredLaps,eligibleLap,observedRange,points,quality} from "../../app/web/weekend-data.mjs";
test("missing and rounded lap values stay distinct",()=>{
  assert.equal(duration(null),"—");assert.equal(duration(59.9999),"1:00.000");
  assert.equal(duration(90.123),"1:30.123");
});
test("source flags must explicitly support accurate filtered lap",()=>{
  const row={lap_time_seconds:80,accurate:true,deleted:false,generated:false};
  assert.equal(eligibleLap(row),true);
  for(const invalid of [{deleted:null},{generated:true},{accurate:false},{lap_time_seconds:null}])
    assert.equal(eligibleLap({...row,...invalid}),false);
  assert.deepEqual(filteredLaps([row,{...row,deleted:true}],true),[row]);
  assert.equal(quality({...row,deleted:true}),"Deleted");
});
test("weather range and plot points preserve zero and missing",()=>{
  const records=[{x:0,y:0},{x:1,y:null},{x:2,y:10}];
  assert.deepEqual(observedRange(records,"y"),[0,10]);
  assert.deepEqual(points(records,"x","y"),[[0,0],null,[2,10]]);
  assert.equal(observedRange(records,"missing"),null);
});
