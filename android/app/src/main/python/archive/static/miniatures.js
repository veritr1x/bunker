// Display real local models in the directory with one shared, short-lived renderer.
import * as THREE from "three";
import { figures, objectView, poseBox } from "./figures.js";
import { GLTFLoader } from "./vendor/three/addons/loaders/GLTFLoader.js";

let gpu, queue = Promise.resolve(), available = true;
async function preview(tile, url) {
  if (!tile.isConnected || tile.dataset.model !== url || !available) return;
  if (!gpu) {
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("webgl2",{antialias:true, alpha:true});
    if (!context) { available = false; return; }
    gpu = new THREE.WebGLRenderer({canvas,context,alpha:true,antialias:true});
    gpu.setSize(512,512,false);
  }
  const gltf = await new GLTFLoader().loadAsync(url);
  const model = gltf.scene;
  objectView(model, url.match(/\/(scenery-\w+)\.glb/)?.[1]);
  figures(model, url.match(/\/(ch\d{6})\.glb/)?.[1]);
  const scene = new THREE.Scene();
  try {
    if (!tile.isConnected || tile.dataset.model !== url) return;
    if (tile.dataset.pose) {
      try {
        const response = await fetch(tile.dataset.pose);
        if (response.ok) {
          const clip = THREE.AnimationClip.parse(await response.json());
          const mixer = new THREE.AnimationMixer(model);
          mixer.clipAction(clip).play();
          mixer.update(Math.min(.3,clip.duration/2));
        }
      } catch (_) { /* A rest pose still previews the actual model. */ }
    }
    if (tile.dataset.model !== url) return;
    model.rotation.y = -.42;
    model.rotation.x = url.includes("/scenery-to") ? -Math.PI / 2 : (model.userData.pitch || 0);
    const bounds = poseBox(model);
    const center = bounds.getCenter(new THREE.Vector3()), size = bounds.getSize(new THREE.Vector3());
    const half = Math.max(size.x, size.y) * .54;
    if (!half) return;
    const camera = new THREE.OrthographicCamera(-half,half,half,-half,.01,20 * (half+size.z));
    camera.position.copy(center);camera.position.z += (half+size.z)*3;
    scene.add(model,new THREE.HemisphereLight(0xffffff,0x9f927d,2.3));
    const key = new THREE.DirectionalLight(0xfffbed,1.8);
    key.position.set(1.5,3,2.5);
    scene.add(key);
    gpu.render(scene,camera);
    const copy = document.createElement("canvas");
    copy.width = copy.height = 512;
    copy.getContext("2d").drawImage(gpu.domElement,0,0);
    tile.replaceChildren(copy);
  } finally {
    model.traverse(o => {
      if (!o.isMesh) return;
      o.geometry.dispose();
      for (const mat of [].concat(o.material)) {
        for (const value of Object.values(mat)) if (value?.isTexture) {value.dispose();value.image?.close?.();}
        mat.dispose();
      }
      o.skeleton?.dispose();
    });
    gpu.renderLists.dispose();
  }
}
function schedule(tile) {
  const url = tile.dataset.model;
  if (!url) return;
  queue = queue.then(() => preview(tile,url)).catch(() => {
    // Unsupported WebGL or a missing local model must not block the link.
    if (tile.dataset.model === url) tile.hidden = true;
  });
}
const visible = new IntersectionObserver(entries => {
  for (const entry of entries) if (entry.isIntersecting) {
    visible.unobserve(entry.target);
    schedule(entry.target);
  }
});
for (const tile of document.querySelectorAll(".af-mini")) {
  visible.observe(tile);
  new MutationObserver(() => {
    tile.replaceChildren();
    tile.hidden = false;
    visible.observe(tile);
  }).observe(tile,{attributes:true,attributeFilter:["data-model"]});
}
window.addEventListener("pagehide",() => {
  gpu?.dispose();
  gpu = null;
});
