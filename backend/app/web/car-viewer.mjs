import {resolveCar} from "./car-config.mjs";
// The fallback is a static, original raster illustration, drawn once per identity.
// It requires only Canvas2D (no WebGL, external imagery or data URI).
function fallback(canvas,colour){
  const ctx=canvas.getContext("2d");if(!ctx)return;
  const w=canvas.width,h=canvas.height;ctx.clearRect(0,0,w,h);ctx.save();ctx.translate(w/2,h/2);ctx.rotate(-.19);
  const rect=(x,y,ww,hh,r,fill)=>{ctx.fillStyle=fill;ctx.beginPath();if(ctx.roundRect)ctx.roundRect(x,y,ww,hh,r);else ctx.rect(x,y,ww,hh);ctx.fill();};
  ctx.fillStyle="#0007";ctx.beginPath();ctx.ellipse(14,18,320,115,0,0,Math.PI*2);ctx.fill();
  for(const x of [-185,160])for(const y of [-105,45]){rect(x,y,100,60,14,"#10141b");rect(x+7,y+9,86,42,8,"#262c35");}
  rect(-240,-77,450,154,28,"#151c25");rect(-250,-124,37,248,4,"#27313a");rect(215,-116,28,232,5,"#191f27");
  const paint=ctx.createLinearGradient(0,-85,0,85);paint.addColorStop(0,"#e3e8ee");paint.addColorStop(.37,colour);paint.addColorStop(1,"#252f3b");
  ctx.fillStyle=paint;ctx.beginPath();ctx.moveTo(-210,-39);ctx.lineTo(-92,-62);ctx.lineTo(37,-49);ctx.lineTo(162,-18);ctx.lineTo(228,-13);ctx.lineTo(228,13);ctx.lineTo(162,18);ctx.lineTo(37,49);ctx.lineTo(-92,62);ctx.lineTo(-210,39);ctx.closePath();ctx.fill();
  rect(-116,-86,145,46,17,colour);rect(-116,40,145,46,17,colour);rect(-65,-30,87,60,23,"#090e15");
  ctx.strokeStyle="#79828d";ctx.lineWidth=7;ctx.strokeRect(-63,-32,83,64);
  rect(204,-109,11,218,2,colour);rect(-243,-110,12,220,2,colour);ctx.restore();
}
export function createCarViewer(element){
  const canvas=element.querySelector("[data-car-canvas]"), picture=element.querySelector("[data-car-fallback]"),
    status=element.querySelector("[data-car-status]"), label=element.querySelector("[data-car-identity]"),
    buttons=[...element.querySelectorAll("button")];
  const motion=matchMedia("(prefers-reduced-motion: reduce)");
  let desired=resolveCar(), signature="", failed=false, starting=false, visible=false, active=false, renderer, scene, camera, THREE, geometry, shown, shownKey, paint=[], frame=0, generation=0, yaw=0, targetYaw=0, targetColour, transitionStart=0, disposed=false;
  const models=new Map(), variants=new Map();
  const setStatus=(text,interactive=false)=>{status.textContent=text;buttons.forEach(b=>b.disabled=!interactive);};
  const stop=()=>{if(frame)cancelAnimationFrame(frame);frame=0;};
  const showFallback=(message)=>{stop();failed=true;active=false;canvas.hidden=true;picture.hidden=false;fallback(picture,desired.colour);setStatus(message);};
  const canRender=()=>active&&visible&&!document.hidden&&!disposed;
  const render=now=>{
    frame=0;if(!canRender())return;
    const elapsed=motion.matches||!transitionStart?1:Math.min(1,(now-transitionStart)/220);
    if(shown){
      if(elapsed===1)yaw=targetYaw;else yaw+=(targetYaw-yaw)*Math.min(1,.15+elapsed*.18);
      shown.rotation.y=yaw;
      for(const m of paint) m.color.lerp(targetColour,elapsed===1?1:.18);
    }
    try{renderer.render(scene,camera);}catch{showFallback("Illustrative car · Static view");return;}
    if(elapsed<1)schedule();else transitionStart=0;
  };
  const schedule=()=>{if(canRender()&&!frame)frame=requestAnimationFrame(render);};
  const change=()=>{transitionStart=motion.matches?0:performance.now();schedule();};
  function resize(){
    if(!canRender())return;
    const stage=canvas.parentElement, w=stage.clientWidth,h=stage.clientHeight;if(!w||!h)return;
    renderer.setPixelRatio(Math.min(devicePixelRatio||1,1.5));
    renderer.setSize(w,h,false);camera.aspect=w/h;
    const distance= Math.max(7.5,8.5/camera.aspect);
    camera.position.set(8,5.6,5.5).normalize().multiplyScalar(distance);
    camera.lookAt(0,0,0);camera.updateProjectionMatrix();schedule();
  }
  async function model(spec){
    if(!spec.path){const item=geometry.createPlaceholder();return {root:geometry.normalizeModel(item.root),materials:item.paint};}
    if(!models.has(spec.path)){
      models.set(spec.path,(async()=>{
        const {GLTFLoader}=await import("./vendor/three/loaders/GLTFLoader.js");
        const manager=new THREE.LoadingManager();
        manager.setURLModifier(url=>{
          // Embedded GLB textures use blob URLs. Reject external resources.
          if(url.startsWith("blob:")||url.startsWith("data:")||new URL(url,location.href).href===new URL(spec.path,location.href).href)return url;
          throw Error("External model resource blocked");
        });
        return (await new GLTFLoader(manager).loadAsync(spec.path)).scene;
      })());
    }
    const loaded=await models.get(spec.path);
    const cloned=loaded.clone(true);
    cloned.traverse(node=>{if(node.isMesh)node.material=Array.isArray(node.material)?node.material.map(m=>m.clone()):node.material.clone();});
    return {root:geometry.normalizeModel(cloned,spec.rotationY),materials:geometry.selectPaintMaterials(cloned,spec.paintMaterialNames)};
  }
  async function useModel(){
    if(!active)return;
    const ticket=++generation, spec=desired;
    const key=JSON.stringify([spec.path,spec.rotationY,spec.paintMaterialNames]);
    if(shown&&shownKey===key){targetColour=new THREE.Color(desired.colour);change();return;}
    setStatus("Illustrative car · Loading model");
    const getVariant=(variantKey,variantSpec)=>{
      if(!variants.has(variantKey))variants.set(variantKey,model(variantSpec));
      return variants.get(variantKey);
    };
    let item, usedFallback=false;
    try{item=await getVariant(key,spec);}catch{item=await getVariant("placeholder",{...spec,path:null});usedFallback=true;}
    if(ticket!==generation||disposed||!active){return;}
    if(shown)scene.remove(shown);
    shown=item.root;shownKey=key;paint=item.materials;
    targetColour=new THREE.Color(desired.colour);for(const m of paint)m.color.copy(targetColour);
    scene.add(shown);shown.rotation.y=yaw;
    canvas.hidden=false;picture.hidden=true;resize();
    setStatus(usedFallback?"Model unavailable · Original 3D placeholder":spec.path?"Illustrative 3D car":"Original 3D placeholder",true);
    schedule();
  }
  async function init(){
    if(starting||failed||disposed||!visible||document.hidden)return;
    starting=true;
    try{
      [THREE,geometry]=await Promise.all([import("./vendor/three/three.module.min.js"),import("./car-geometry.mjs")]);
      if(disposed)return;
      renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true,powerPreference:"low-power"});
      renderer.setClearColor(0x000000,0);
      renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.25;
      scene=new THREE.Scene();scene.add(new THREE.HemisphereLight(0xe2eeff,0x59626b,2.2));
      const key=new THREE.DirectionalLight(0xfff6e8,3.1);key.position.set(4,7,5);scene.add(key);
      const rim=new THREE.DirectionalLight(0x8cbfff,2.2);rim.position.set(-5,3,-4);scene.add(rim);
      camera=new THREE.PerspectiveCamera(42,1,.1,100);
      active=true;resize();await useModel();
    }catch{showFallback("Illustrative car · Static view (3D unavailable)");}
  }
  for(const button of buttons)button.addEventListener("click",()=>{targetYaw=button.hasAttribute("data-car-reset")?0:targetYaw+Number(button.dataset.carTurn)*Math.PI/6;change();});
  canvas.addEventListener("webglcontextlost",event=>{event.preventDefault();showFallback("Illustrative car · Static view (3D unavailable)");});
  const observer=new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;if(visible){init();resize();schedule();}else stop();});
  observer.observe(element);
  const resizer=new ResizeObserver(resize);resizer.observe(canvas.parentElement);
  const onVisibility=()=>{if(document.hidden)stop();else{init();resize();schedule();}};
  document.addEventListener("visibilitychange",onVisibility);
  const motionChange=()=>{transitionStart=0;schedule();};
  motion.addEventListener("change",motionChange);
  const dispose=()=>{disposed=true;stop();observer.disconnect();resizer.disconnect();document.removeEventListener("visibilitychange",onVisibility);motion.removeEventListener("change",motionChange);renderer?.dispose();};
  // Keep bfcache usable on back/forward navigation.
  window.addEventListener("pagehide",event=>{if(!event.persisted)dispose();});
  function setIdentity(identity={}){
    const next=resolveCar(identity), nextSignature=JSON.stringify(next);
    if(nextSignature===signature)return;
    signature=nextSignature;desired=next;
    label.textContent=[next.driver,next.team].filter(Boolean).join(" · ")||"No driver selected";
    label.textContent+=" · "+(next.colourSource==="neutral"?"Neutral livery":next.colourSource==="palette"?"Team palette (illustrative)":"Session team colour");
    element.style.setProperty("--car-livery",next.colour);fallback(picture,next.colour);
    if(active)useModel();
  }
  setIdentity();
  return {setIdentity};
}
