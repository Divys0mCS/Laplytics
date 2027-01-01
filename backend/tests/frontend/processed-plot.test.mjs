import test from "node:test";
import assert from "node:assert/strict";
import {segments,traceBounds} from "../../app/web/processed-plot.mjs";
const sample={time_s:[-.1,0,.25,.5,2,2.25],speed_kph:[0,100,null,120,130,140],
              brake_active:[false,true,null,false,true,false]};
test("processed trace keeps zero, missing, original time and gap breaks",()=>{
  assert.deepEqual(segments(sample,"speed_kph"),[[[-.1,0],[0,100]],[[.5,120]],[[2,130],[2.25,140]]]);
  assert.deepEqual(segments(sample,"brake_active"),[[[-.1,0],[0,1]],[[.5,0]],[[2,1],[2.25,0]]]);
});
test("bounds use original source domain and missing values cannot become zeros",()=>{
  const a=segments(sample,"speed_kph");
  assert.deepEqual(traceBounds([{segments:a}],"speed_kph"),{xmin:-.1,xmax:2.25,ymin:0,ymax:140,n:5});
  assert.equal(traceBounds([{segments:[]}],"speed_kph"),null);
  assert.throws(()=>segments({...sample,time_s:[0,0,.25,.5,2,2.25]},"speed_kph"));
  assert.throws(()=>segments({...sample,brake_active:[0,true,null,false,true,false]},"brake_active"));
  assert.throws(()=>segments({...sample,speed_kph:[0,100,120]},"speed_kph"));
});
