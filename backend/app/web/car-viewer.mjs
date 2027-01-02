import { resolveCar } from "./car-config.mjs";

// The supplied, textured RB22 is a studio reference, never an assertion about
// the selected driver/team. No synthetic car or invented team livery is drawn.
const MODEL_URL = "/assets/models/2026_redbull_rb22.glb";
const POSTER_URL = "/assets/models/2026_redbull_rb22-preview.png";
const MODEL_INFO = "/api/v1/ui/car-model";
const DEFAULT_YAW = -.10;

function reduceLargeTextures(root, renderer) {
  const limit = Math.min(2048, renderer.capabilities.maxTextureSize);
  const sources = new Set(), textures = new Set();
  root.traverse(node => {
    if (!node.isMesh) return;
    for (const material of Array.isArray(node.material) ? node.material : [node.material]) {
      for (const t of Object.values(material)) {
        if (!t?.isTexture || textures.has(t)) continue;
        textures.add(t);
        const img = t.image;
        if (!sources.has(t.source) && img && Math.max(img.width, img.height) > limit) {
          const scale = limit / Math.max(img.width, img.height);
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(img.width * scale));
          canvas.height = Math.max(1, Math.round(img.height * scale));
          const ctx = canvas.getContext("2d");
          if (ctx) {
            ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
            t.image = canvas;
          }
        }
        sources.add(t.source);
        t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
        t.needsUpdate = true;
      }
    }
  });
  return textures;
}

function studioLighting(THREE, renderer, scene) {
  // Procedural soft-box reflections with no third-party image or network fetch.
  const studio = new THREE.Scene();
  studio.background = new THREE.Color(0x526580);
  const planes = [];
  const softBox = (position, size, colour, strength) => {
    const material = new THREE.MeshBasicMaterial({
      color: new THREE.Color(colour).multiplyScalar(strength),
      side: THREE.DoubleSide
    });
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(...size), material);
    mesh.position.set(...position);
    mesh.lookAt(0, 0, 0);
    studio.add(mesh); planes.push(mesh);
  };
  softBox([0, 6, 0], [8, 5], 0xeaf7ff, 3);
  softBox([5, 2, 3], [5, 4], 0xfff2dc, 2.5);
  softBox([-5, 2, -2], [4, 5], 0x74aaff, 2);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(studio, .032);
  scene.environment = environment.texture;
  scene.environmentIntensity = .9;
  pmrem.dispose();
  for (const plane of planes) { plane.geometry.dispose(); plane.material.dispose(); }
  scene.add(new THREE.HemisphereLight(0xe2edff, 0x566078, 1.6));
  const directional = new THREE.DirectionalLight(0xfff6e8, 2.4);
  directional.position.set(5, 7, 5);
  const rim = new THREE.DirectionalLight(0x9bbeff, 2.0);
  rim.position.set(-5, 3, -4);
  scene.add(directional, rim);
  return environment;
}

export function createCarViewer(element) {
  const stage = element.querySelector(".car-stage");
  const canvas = element.querySelector("[data-car-canvas]");
  const poster = element.querySelector("[data-car-fallback]");
  const empty = element.querySelector("[data-car-empty]");
  const status = element.querySelector("[data-car-status]");
  const label = element.querySelector("[data-car-identity]");
  const controls = element.querySelector(".car-rotation");
  const buttons = [...controls.querySelectorAll("button")];
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let available = false, hasPoster = false, visible = false, starting = false;
  let active = false, disposed = false, failed = false, frame = 0;
  let renderer, scene, camera, root, environment, textures = new Set();
  let yaw = DEFAULT_YAW, targetYaw = DEFAULT_YAW, drag = null;
  let identitySignature = "";

  const setStatus = (text, interactive = false) => {
    status.textContent = text;
    buttons.forEach(b => b.disabled = !interactive);
    controls.hidden = !interactive;
    stage.dataset.interactive = String(interactive);
  };
  const stop = () => { if (frame) cancelAnimationFrame(frame); frame = 0; };
  const canRender = () => active && visible && !document.hidden && !disposed;
  function schedule() { if (canRender() && !frame) frame = requestAnimationFrame(render); }
  function showFallback(message) {
    stop(); failed = true; active = false;
    canvas.hidden = true;
    poster.hidden = !hasPoster;
    empty.hidden = hasPoster;
    empty.textContent = "3D preview unavailable";
    setStatus(message);
    element.dataset.modelState = "fallback";
  }
  function render() {
    frame = 0;
    if (!canRender() || !root) return;
    const delta = targetYaw - yaw;
    yaw = motion.matches || Math.abs(delta) < .001 ? targetYaw : yaw + delta * .24;
    root.rotation.y = yaw;
    try { renderer.render(scene, camera); }
    catch { showFallback(hasPoster ? "RB22 · Saved model preview (3D unavailable)" : "RB22 · 3D preview unavailable"); return; }
    if (yaw !== targetYaw) schedule();
  }
  function resize() {
    if (!canRender()) return;
    const width = stage.clientWidth, height = stage.clientHeight;
    if (!width || !height) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.35));
    renderer.setSize(width, height, false);
    // A stable orthographic studio framing keeps the whole car in shot
    // at every rotation, including phone-width aspect ratios.
    const aspect = width / height, viewWidth = Math.max(6.25, 3.5 * aspect);
    const viewHeight = viewWidth / aspect;
    Object.assign(camera, {left: -viewWidth / 2, right: viewWidth / 2,
                          top: viewHeight / 2, bottom: -viewHeight / 2});
    camera.updateProjectionMatrix();
    schedule();
  }
  async function init() {
    if (starting || failed || disposed || !available || !visible || document.hidden) return;
    starting = true;
    element.dataset.modelState = "loading";
    setStatus("Loading your RB22 model");
    try {
      const [THREE, geometry, {GLTFLoader}] = await Promise.all([
        import("./vendor/three/three.module.min.js"), import("./car-geometry.mjs"),
        import("./vendor/three/loaders/GLTFLoader.js")
      ]);
      if (disposed) return;
      renderer = new THREE.WebGLRenderer({canvas, alpha: true, antialias: true, powerPreference: "low-power"});
      renderer.setClearColor(0x000000, 0);
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.12;
      scene = new THREE.Scene();
      environment = studioLighting(THREE, renderer, scene);
      camera = new THREE.OrthographicCamera(-4, 4, 2, -2, .1, 80);
      camera.position.set(9.6, 4.8, 5.7);
      camera.lookAt(0, 0, 0);
      const manager = new THREE.LoadingManager();
      manager.setURLModifier(url => {
        if (url.startsWith("blob:") || url.startsWith("data:") ||
            new URL(url, location.href).href === new URL(MODEL_URL, location.href).href) return url;
        throw Error("External model resource blocked");
      });
      const loaded = await new GLTFLoader(manager).loadAsync(MODEL_URL, progress => {
        if (progress.lengthComputable && progress.total > 0) {
          const percent = Math.min(99, Math.round(100 * progress.loaded / progress.total));
          setStatus("Loading your RB22 model · " + percent + "%");
        }
      });
      if (disposed) return;
      textures = reduceLargeTextures(loaded.scene, renderer);
      root = geometry.normalizeModel(loaded.scene);
      root.rotation.y = yaw;
      scene.add(root);
      active = true;
      canvas.hidden = false; poster.hidden = true; empty.hidden = true;
      element.dataset.modelState = "ready";
      setStatus("RB22 · Interactive 3D reference", true);
      resize(); schedule();
    } catch {
      showFallback(hasPoster ? "RB22 · Saved model preview (3D unavailable)" : "RB22 · 3D preview unavailable");
    }
  }

  function setIdentity(identity = {}) {
    const next = resolveCar(identity), key = JSON.stringify([next.driver, next.team, next.colour]);
    if (key === identitySignature) return;
    identitySignature = key;
    label.textContent = [next.driver, next.team].filter(Boolean).join(" · ") || "No driver selected";
    label.textContent = "Telemetry: " + label.textContent;
    element.style.setProperty("--car-livery", next.colour);
  }
  setIdentity();
  // Load the asset only when explicitly enabled on the local server. The
  // existing dashboard is fully usable without WebGL or the optional asset.
  async function checkModel() {
    try {
      const response = await fetch(MODEL_INFO, {cache: "no-store"});
      const data = response.ok ? await response.json() : {};
      if (disposed) return;
      available = data.available === true;
      hasPoster = available && data.poster === true;
    } catch { available = false; }
    if (disposed) return;
    if (!available) {
      stage.hidden = true;
      element.dataset.modelState = "unavailable";
      setStatus("Private 3D reference not installed");
      return;
    }
    stage.hidden = false;
    if (hasPoster) {
      poster.src = POSTER_URL;
      poster.hidden = false; empty.hidden = true;
      poster.addEventListener("error", () => { hasPoster = false; poster.hidden = true; if (!active) empty.hidden = false; }, {once: true});
    }
    if (hasPoster) setStatus("RB22 · Loading interactive model");
    init();
  }

  for (const b of buttons) b.addEventListener("click", () => {
    targetYaw = b.hasAttribute("data-car-reset") ? DEFAULT_YAW : targetYaw + Number(b.dataset.carTurn) * Math.PI / 6;
    schedule();
  });
  // Horizontal drag complements keyboard-accessible controls; vertical
  // touch gestures still scroll the page.
  canvas.addEventListener("pointerdown", e => {
    if (!active || e.button !== 0) return;
    drag = {id: e.pointerId, x: e.clientX, yaw: targetYaw};
    canvas.setPointerCapture(e.pointerId);
    stage.dataset.dragging = "true";
  });
  canvas.addEventListener("pointermove", e => {
    if (drag?.id !== e.pointerId) return;
    targetYaw = drag.yaw + (e.clientX - drag.x) * .009;
    schedule();
  });
  for (const event of ["lostpointercapture", "pointercancel", "pointerup"]) canvas.addEventListener(event, () => {
    drag = null; stage.dataset.dragging = "false";
  });
  canvas.addEventListener("webglcontextlost", event => {
    event.preventDefault(); showFallback(hasPoster ? "RB22 · Saved model preview (3D unavailable)" : "RB22 · 3D preview unavailable");
  });
  const observer = new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    if (visible) { init(); resize(); schedule(); } else stop();
  });
  observer.observe(element);
  const resizer = new ResizeObserver(resize); resizer.observe(stage);
  const onVisibility = () => { if (document.hidden) stop(); else { init(); resize(); schedule(); } };
  document.addEventListener("visibilitychange", onVisibility);
  const motionChange = () => schedule(); motion.addEventListener("change", motionChange);
  function dispose() {
    disposed = true; stop(); observer.disconnect(); resizer.disconnect();
    document.removeEventListener("visibilitychange", onVisibility); motion.removeEventListener("change", motionChange);
    if (root) {
      const geometries = new Set(), materials = new Set();
      root.traverse(n => { if (n.isMesh) {
        geometries.add(n.geometry);
        for (const m of Array.isArray(n.material) ? n.material : [n.material]) materials.add(m);
      }});
      geometries.forEach(g => g.dispose()); materials.forEach(m => m.dispose());
    }
    textures.forEach(t => t.dispose()); environment?.dispose(); renderer?.dispose();
  }
  window.addEventListener("pagehide", e => { if (!e.persisted) dispose(); });
  checkModel();
  return {setIdentity};
}
