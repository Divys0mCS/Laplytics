// Original abstract open-wheel geometry. No team or official brand assets.
import * as THREE from "./vendor/three/three.module.min.js";
export function createPlaceholder() {
  const root=new THREE.Group();
  const paint=new THREE.MeshStandardMaterial({name:"laplytics-paint",color:0xaab5c4,metalness:.55,roughness:.29});
  const carbon=new THREE.MeshStandardMaterial({name:"laplytics-carbon",color:0x141c25,metalness:.38,roughness:.62});
  const rubber=new THREE.MeshStandardMaterial({name:"laplytics-rubber",color:0x15181c,roughness:.89});
  const hub=new THREE.MeshStandardMaterial({color:0x596673,metalness:.8,roughness:.36});
  const cockpit=new THREE.MeshStandardMaterial({color:0x06080c,roughness:.8});
  const mesh=(geometry,material,x,y,z)=>{const m=new THREE.Mesh(geometry,material);m.position.set(x,y,z);root.add(m);return m;};
  const box=(w,h,l,x,y,z,m)=>mesh(new THREE.BoxGeometry(w,h,l),m,x,y,z);
  const ell=(w,h,l,x,y,z,m)=>{const o=mesh(new THREE.SphereGeometry(1,22,12),m,x,y,z);o.scale.set(w,h,l);return o;};
  const body=(points,depth,y,material)=>{
    const shape=new THREE.Shape();points.forEach(([x,z],i)=>i?shape.lineTo(x,z):shape.moveTo(x,z));shape.closePath();
    const g=new THREE.ExtrudeGeometry(shape,{depth,bevelEnabled:true,bevelSize:.08,bevelThickness:.05,bevelSegments:2,steps:1});
    g.rotateX(Math.PI/2);return mesh(g,material,0,y,0);
  };
  // Floor, central monocoque, narrowing nose and two sculpted sidepods.
  body([[-.82,-1.65],[.82,-1.65],[.76,.3],[.42,1.2],[-.42,1.2],[-.76,.3]],.10,.22,carbon);
  ell(.47,.43,1.44,0,.47,-.3,paint);
  ell(.24,.22,1.26,0,.44,1.27,paint);
  for(const side of [-1,1]){
    ell(.38,.27,.94,side*.62,.36,-.32,paint);
    box(.12,.12,1.25,side*.87,.28,-.3,carbon);
  }
  // Wings, endplates, suspension and wheels.
  box(2.38,.10,.48,0,.24,2.28,carbon);
  box(2.16,.10,.29,0,.34,2.16,paint);
  box(1.9,.10,.42,0,1.05,-2.35,carbon);
  box(1.76,.09,.24,0,1.18,-2.34,paint);
  for(const side of [-1,1]){
    box(.08,.30,.50,side*1.18,.33,2.27,carbon);
    box(.08,.48,.51,side*.93,.98,-2.34,carbon);
    box(.09,.68,.13,side*.35,.68,-2.31,carbon);
    for(const z of [1.60,-1.55]){
      const width=z<0?.52:.44;
      const tyre=mesh(new THREE.CylinderGeometry(.53,.53,width,36),rubber,side*1.08,.53,z);
      tyre.rotation.z=Math.PI/2;
      for(const f of [-1,1]){
        const rim=mesh(new THREE.CylinderGeometry(.31,.31,.025,28),hub,side*1.08+f*(width/2+.006),.53,z);
        rim.rotation.z=Math.PI/2;
      }
      const arm=box(.88,.065,.10,side*.64,.43,z,carbon);arm.rotation.y=side*.18;
    }
  }
  ell(.31,.09,.52,0,.85,.12,cockpit);
  const halo=mesh(new THREE.TorusGeometry(.32,.045,10,32),carbon,0,.94,.12);halo.rotation.x=Math.PI/2;halo.scale.y=1.45;
  box(.07,.29,.10,0,.81,.51,carbon);
  ell(.21,.33,.25,0,.89,-.64,paint);
  return {root,paint:[paint]};
}
// Exact opt-in names only. Textured/vertex-coloured materials are not safe to tint.
export function selectPaintMaterials(root,names) {
  const allowed=new Set(names), result=new Set();
  root.traverse(node=>{
    if(!node.isMesh)return;
    for(const material of Array.isArray(node.material)?node.material:[node.material]){
      if(material?.color && allowed.has(material.name) && !material.map && !material.vertexColors) result.add(material);
    }
  });
  return [...result];
}
export function normalizeModel(root,rotationY=0) {
  const wrapper=new THREE.Group();wrapper.add(root);root.rotation.y+=Number.isFinite(rotationY)?rotationY:0;
  root.updateMatrixWorld(true);
  const box=new THREE.Box3().setFromObject(root), size=box.getSize(new THREE.Vector3());
  const extent=Math.max(size.x,size.y,size.z);
  if(!Number.isFinite(extent)||extent<=0)throw Error("Empty model");
  const center=box.getCenter(new THREE.Vector3());
  wrapper.position.copy(center).multiplyScalar(-5.5/extent);
  wrapper.scale.setScalar(5.5/extent);
  const centered=new THREE.Group();centered.add(wrapper);return centered;
}
