import test from "node:test";
import assert from "node:assert/strict";
import {ViewerState,retryDelay,VIEWER_IDLE_MS} from "../../app/staging_web/viewer-state.mjs";
test("display freeze retains only the latest incoming frame and resumes there",()=>{
 const viewer=new ViewerState(),a={status:"streaming",seq:1},b={status:"streaming",seq:2},c={status:"streaming",seq:3};
 assert.equal(viewer.pause(),false);
 assert.equal(viewer.receive(a),a);assert.equal(viewer.pause(),true);
 assert.equal(viewer.receive(b),null);assert.equal(viewer.receive(c),null);
 assert.equal(viewer.resume(),c);assert.equal(viewer.paused,false);
});
test("terminal source states override viewer pause; reconnect clears data",()=>{
 const viewer=new ViewerState();
 for(const status of ["completed","failed","stopped"]){
  viewer.receive({status:"streaming"});viewer.pause();const f={status};
  assert.equal(viewer.receive(f),f);assert.equal(viewer.paused,false);assert.equal(viewer.pause(),false);
  viewer.clear();assert.equal(viewer.resume(),null);
 }
});
test("backoff is bounded and heartbeat allows the maximum snapshot interval",()=>{
 assert.deepEqual([0,1,2,3].map(retryDelay),[1000,2000,4000,null]);
 assert.equal(retryDelay(-1),null);assert.equal(retryDelay(1.5),null);
 assert.ok(VIEWER_IDLE_MS>5000);
});
