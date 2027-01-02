import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "../../app/web/vendor/three/three.module.min.js";
import {GLTFLoader} from "../../app/web/vendor/three/loaders/GLTFLoader.js";
import {resolveCar,CAR_CONFIG,approvedModelPath} from "../../app/web/car-config.mjs";
import {createPlaceholder,selectPaintMaterials,normalizeModel} from "../../app/web/car-geometry.mjs";
test("provided session colour takes precedence; unknowns and synthetic drivers are neutral",()=>{
  assert.equal(resolveCar({driver:"Different driver",team:"Red Bull Racing",teamColour:"01abcd"}).colour,"#01abcd");
  assert.equal(resolveCar({team:"  McLaren   F1 Team "}).colour,"#ff8000");
  assert.equal(resolveCar({driver:"VER"}).colour,CAR_CONFIG.neutralColour);
  assert.equal(resolveCar({team:"unexpected new team",teamColour:"url(javascript:bad)"}).colourSource,"neutral");
  assert.equal(resolveCar({team:"Unknown"}).team,"");
});
test("only configured local model paths and exact team overrides are allowed",()=>{
  for(const path of ["https://example.com/car.glb","/assets/models/../file.glb","/assets/models/model.glb?x=1","/assets/models/nested/model.glb"])assert.equal(approvedModelPath(path),null);
  const config={...CAR_CONFIG,modelPath:"/assets/models/base.glb",teams:{"test team":{modelPath:"/assets/models/test.glb",paintMaterialNames:["paint"],modelRotationY:1}}};
  assert.equal(resolveCar({team:"Test Team"},config).path,"/assets/models/test.glb");
  assert.deepEqual(resolveCar({team:"Test Team"},config).paintMaterialNames,["paint"]);
  assert.equal(resolveCar({team:"Other"},config).path,"/assets/models/base.glb");
  assert.equal(resolveCar().path,null);
});
test("only intended paint on original geometry changes colour",()=>{
  const {root,paint}=createPlaceholder();
  const all=[];root.traverse(n=>{if(n.isMesh)all.push(n.material)});
  const other=all.filter(m=>m!==paint[0]), before=other.map(m=>m.color.getHex());
  paint[0].color.set("#ff8000");
  assert.deepEqual(other.map(m=>m.color.getHex()),before);
  assert.deepEqual(selectPaintMaterials(root,["laplytics-paint"]),paint);
  const normalized=normalizeModel(root), extent=new THREE.Box3().setFromObject(normalized).getSize(new THREE.Vector3());
  assert.ok(Math.abs(Math.max(extent.x,extent.y,extent.z)-5.5)<1e-6);
});
test("real vendored GLTFLoader decodes a locally generated unbranded GLB; textured paint excluded",async()=>{
  // In-memory glTF 2.0 triangle; this is an original integration fixture, not an asset download.
  const bin=new Float32Array([0,0,0,1,0,0,0,1,0]);
  const json={asset:{version:"2.0"},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
    meshes:[{primitives:[{attributes:{POSITION:0},material:0}]}],materials:[{name:"paint"}],
    buffers:[{byteLength:bin.byteLength}],bufferViews:[{buffer:0,byteOffset:0,byteLength:bin.byteLength,target:34962}],
    accessors:[{bufferView:0,componentType:5126,count:3,type:"VEC3",min:[0,0,0],max:[1,1,0]}]};
  const bytes=new TextEncoder().encode(JSON.stringify(json)), length=Math.ceil(bytes.length/4)*4;
  const glb=new ArrayBuffer(12+8+length+8+bin.byteLength), view=new DataView(glb);
  view.setUint32(0,0x46546c67,true);view.setUint32(4,2,true);view.setUint32(8,glb.byteLength,true);
  view.setUint32(12,length,true);view.setUint32(16,0x4e4f534a,true);
  new Uint8Array(glb,20,length).fill(32);new Uint8Array(glb,20,bytes.length).set(bytes);
  view.setUint32(20+length,bin.byteLength,true);view.setUint32(24+length,0x004e4942,true);
  new Uint8Array(glb,28+length).set(new Uint8Array(bin.buffer));
  const {scene}=await new GLTFLoader().parseAsync(glb,"");
  const [paint]=selectPaintMaterials(scene,["paint"]);assert.ok(paint);
  paint.map=new THREE.Texture();assert.deepEqual(selectPaintMaterials(scene,["paint"]),[]);
});
