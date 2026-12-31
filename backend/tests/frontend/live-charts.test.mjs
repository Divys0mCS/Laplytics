import test from "node:test";
import assert from "node:assert/strict";
import {chartSeries,chartDomain} from "../../app/web/live-charts.mjs";
const sample=(s,v)=>({observed_at:new Date(s*1000).toISOString(),channels:{brake_active:v,speed_kph:v===null?null:100}});
test("traces break on unavailable values and time gaps; false is zero",()=>{
  const series=chartSeries([sample(0,false),sample(.25,true),sample(.5,null),sample(.75,false),sample(3,true)],0,"brake_active",0,4);
  assert.deepEqual(series,[[{x:0,y:0},{x:.25,y:1}],[{x:.75,y:0}],[{x:3,y:1}]]);
});
test("time window is based on source time not wall time",()=>{
  assert.deepEqual(chartDomain({manifest:null,lastObserved:null}),[0,15]);
  assert.deepEqual(chartDomain({manifest:{session:{starts_at:new Date(0).toISOString()}},lastObserved:36000}),[21,36]);
});
