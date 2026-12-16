// The Archive's 3D viewer: one costume as glTF, lit like a studio, turned by touch.
import * as THREE from "three";
import { GLTFLoader } from "./vendor/three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "./vendor/three/addons/controls/OrbitControls.js";

const stage = document.getElementById("stage");
const status = document.getElementById("stage-status");
// The page's words, in the chosen language (viewer.html).
const TEXT = JSON.parse(stage.dataset.texts || "{}");
const css = getComputedStyle(document.documentElement);
const paper = new THREE.Color(css.getPropertyValue("--bg-cream").trim() || "#d3ceb8");
const ink = new THREE.Color(css.getPropertyValue("--accent").trim() || "#3a372f");

const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
stage.prepend(renderer.domElement);

const scene = new THREE.Scene();
scene.background = paper;
scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8470, 2.2));
const key = new THREE.DirectionalLight(0xffffff, 1.6);
key.position.set(1.5, 3, 2.5);
scene.add(key);
const grid = new THREE.GridHelper(4, 16, ink, ink);
grid.material.transparent = true;
grid.material.opacity = 0.25;
scene.add(grid);

const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 50);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
// Coalesce input and asynchronous loads. With a stationary camera and
// a paused model the preserved canvas needs no further draws.
let frame = null, previousTime = null, nextPreview = 0, dragging = false;
function redraw() {
  if (frame === null && !document.hidden) frame = requestAnimationFrame(draw);
}
let cameraMoving = false;
controls.addEventListener("change", () => { cameraMoving = true; redraw(); });
controls.addEventListener("start", () => { dragging = true; });
controls.addEventListener("end", () => { dragging = false; });
renderer.domElement.addEventListener("webglcontextrestored", redraw);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) return redraw();
  if (frame !== null) cancelAnimationFrame(frame);
  frame = previousTime = null;
  nextPreview = 0;
  dragging = false;
});
// A bounded set must still fit the entire model after rotating a phone.
let fitDistance = 4, roomLimit = Infinity;
function zoomRange(distance, limit = roomLimit) {
  fitDistance = distance;
  roomLimit = limit;
  controls.minDistance = distance * .1;
  controls.maxDistance = Math.max(distance * 1.01, Math.min(distance * 4, limit));
  cameraMoving = true;
}
const studio = window.archiveStudio?.(THREE,scene,grid,stage,renderer,TEXT,camera,key,GLTFLoader,
  limit => zoomRange(fitDistance, limit),redraw);
controls.autoRotate = !studio || document.documentElement.dataset.motion !== "off";
controls.autoRotateSpeed = 1.2;
let home = { position: new THREE.Vector3(0, 1, 4), target: new THREE.Vector3(0, 0.9, 0) };

// WebKit can stop compositing a live WebGL canvas after its drawing buffer
// changes size, even though readPixels still returns the frame. Keep one
// surface there. CSS fits it to the pane and the camera follows its aspect.
const stableSurface = studio && navigator.vendor === "Apple Computer, Inc.";
let surfaceReady = false;
function resize() {
  const width = stage.clientWidth, height = stage.clientHeight;
  if (width < 1 || height < 1) return;
  if (!stableSurface || !surfaceReady) {
    const side = Math.min(800,Math.max(innerWidth,innerHeight));
    const w = stableSurface ? Math.max(width,.68*side) : width;
    const h = stableSurface ? Math.max(height,.47*side) : height;
    renderer.setSize(Math.round(w),Math.round(h),false);
    surfaceReady = true;
  }
  const before = fitAngle();
  camera.aspect = width / height;
  if (studio && current) {
    const factor = Math.sin(before) / Math.sin(fitAngle());
    camera.position.sub(controls.target).multiplyScalar(factor).add(controls.target);
    home.position.sub(home.target).multiplyScalar(factor).add(home.target);
    zoomRange(fitDistance * factor);
  }
  camera.updateProjectionMatrix();
  redraw();
}
function fitAngle() {
  const vertical = THREE.MathUtils.degToRad(camera.fov/2);
  return Math.min(vertical,Math.atan(Math.tan(vertical)*camera.aspect));
}

function capture() {
  studio?.();
  renderer.render(scene,camera);
  const source = renderer.domElement;
  if (!stableSurface) return source.toDataURL("image/png");
  // Export at the displayed aspect, including after a portrait rotation.
  const dest = document.createElement("canvas");
  dest.width = Math.round(stage.clientWidth*renderer.getPixelRatio());
  dest.height = Math.round(stage.clientHeight*renderer.getPixelRatio());
  dest.getContext("2d").drawImage(source,0,0,dest.width,dest.height);
  return dest.toDataURL("image/png");
}
new ResizeObserver(resize).observe(stage);

function frameModel(object) {
  frameBox(new THREE.Box3().setFromObject(object));
}

// The box the model fills in its current pose: skinned vertices, where the motion has put the bones.
function poseBox(object) {
  const box = new THREE.Box3();
  object.updateMatrixWorld(true);
  object.traverse((o) => {
    if (!o.isSkinnedMesh) return;
    o.skeleton.update();
    o.computeBoundingBox();
    box.union(o.boundingBox.clone().applyMatrix4(o.matrixWorld));
  });
  return box;
}

// A few enemies' motions carry them far from where they were modelled (mt043001 hovers 60 units up);
// once a motion has faded in, frame it again if the model has left the view.
function followPose(object) {
  const box = poseBox(object);
  if (box.isEmpty() || !home) return;
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const angle = fitAngle();
  const reach = home.position.distanceTo(home.target) * Math.sin(angle);
  if (sphere.center.distanceTo(home.target) + sphere.radius > reach * 1.05) frameBox(box);
}

function frameBox(box) {
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  // Fit the whole bounding sphere into the narrower view angle (a phone's width), so the model
  // stays in frame as it turns, with a margin; then allow zooming well in and well out.
  const distance = (size.length() / 2) / Math.sin(fitAngle()) * 1.15;
  home = { position: new THREE.Vector3(center.x, center.y + (studio ? distance*.093 : 0), center.z + distance), target: center };
  // Models come in very different units (mt043001 is 85 tall, a costume about 2): clip planes and
  // floor follow the model's size.
  camera.near = distance / 1000;
  camera.far = distance * 20;
  camera.updateProjectionMatrix();
  grid.scale.setScalar(Math.max(1, Math.max(size.x, size.y, size.z) / 2));
  zoomRange(distance);
  studio?.frame(box, distance);
  resetCamera();
}

// Weapons are modelled lying along their length; stand anything much longer than it is tall
// upright, then rest it on the grid. Costumes already stand and are left alone.
function standUp(object) {
  const size = new THREE.Box3().setFromObject(object).getSize(new THREE.Vector3());
  if (size.z > size.y * 1.5 && size.z >= size.x) object.rotation.x = -Math.PI / 2;
  else if (size.x > size.y * 1.5) object.rotation.z = Math.PI / 2;
  object.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(object);
  object.position.y -= box.min.y;
  object.position.x -= (box.min.x + box.max.x) / 2;
  object.position.z -= (box.min.z + box.max.z) / 2;
}

// Everything else stands as modelled: rest it on the grid, centred.
function ground(object) {
  object.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(object);
  object.position.y -= box.min.y;
  object.position.x -= (box.min.x + box.max.x) / 2;
  object.position.z -= (box.min.z + box.max.z) / 2;
}

function resetCamera() {
  camera.position.copy(home.position);
  controls.target.copy(home.target);
  controls.update(0);
  redraw();
}

let current = null, mixer = null, action = null, rest = [];
const motionCache = new Map();

let following = null; // a motion just started, to be framed once it has faded in
let wanted = null; // the latest choice: a slower, earlier fetch must not replace it

// The shared header also has a motion preference on <html>. Only the
// viewer buttons represent playable clips or the rest pose.
const motionButtons = Array.from(document.querySelectorAll("button[data-motion]"));
// Pause on a frame for the photo without stopping camera controls.
const scrub = document.querySelector(".af-scrub");
const pause = document.getElementById("af-pause");
const timeBar = document.getElementById("af-time");
const timeLabel = scrub?.querySelector("output");
function showTime() {
  if (!scrub || !action || scrub.hidden || scrub.parentElement.hidden) return;
  timeBar.value = action.time;
  const stamp = action.time.toFixed(2);
  if (timeLabel.value !== stamp) timeLabel.value = stamp;
}
function paused(value) {
  if (!action || !pause) return;
  action.paused = value;
  pause.textContent = value ? pause.dataset.play : pause.dataset.pause;
  showTime();
  redraw();
}
pause?.addEventListener("click", () => paused(!action?.paused));
timeBar?.addEventListener("input", () => {
  if (!action) return;
  // A loop ends at the duration. Keep its last individual frame selectable.
  action.time = Math.min(action.getClip().duration - .00001, +timeBar.value);
  paused(true);
  mixer.update(0);
});

async function playMotion(button) {
  wanted = button;
  motionButtons.forEach((b) => b.classList.toggle("on", b === button));
  if (!current) return;
  try {
    let clip = null;
    if (button.dataset.motion) {
      clip = motionCache.get(button.dataset.motion);
      if (!clip) {
        status.textContent = TEXT.preparingMotion; status.hidden = false;
        const response = await fetch(button.dataset.motion);
        if (!response.ok) throw new Error(await response.text());
        clip = THREE.AnimationClip.parse(await response.json());
        // parse() copies json.uuid, which these clips lack; the mixer keys actions by uuid.
        clip.uuid = THREE.MathUtils.generateUUID();
        motionCache.set(button.dataset.motion, clip);
      }
    }
    if (wanted !== button) return;
    status.hidden = true;
    redraw();
    if (action) { action.fadeOut(0.25); action = null; }
    if (scrub) scrub.hidden = !clip || !clip.duration;
    if (!clip) {
      mixer.stopAllAction(); restPose();
      following = null;
      if (studio) frameModel(current);
      return;
    }
    action = mixer.clipAction(clip);
    action.reset().fadeIn(0.25).play();
    following = action;
    if (scrub && clip.duration) {
      timeBar.max = Math.max(.01,clip.duration);
      paused(false);
    }
  } catch (error) {
    if (wanted === button) { status.textContent = TEXT.motionFailed; status.hidden = false; }
  }
}
motionButtons.forEach((b) => b.addEventListener("click", () => playMotion(b)));

// The pose the model was saved in. Not skeleton.pose(): the skins share bones, and Unity keeps stale bind
// matrices for bones a mesh does not use, so posing each skin from its own would scatter the others.
function restPose() {
  for (const [bone, position, quaternion, scale] of rest) {
    bone.position.copy(position); bone.quaternion.copy(quaternion); bone.scale.copy(scale);
  }
}
const loader = new GLTFLoader();
function load(url) {
  status.textContent = TEXT.preparingModel;
  status.hidden = false;
  loader.load(url, (gltf) => {
    if (current) scene.remove(current);
    current = gltf.scene;
    current.traverse((o) => {
      if (o.isSkinnedMesh) o.frustumCulled = false;
      if (studio && o.isMesh) o.castShadow = true;
    });
    rest = [];
    current.traverse((o) => { if (o.isBone) rest.push([o, o.position.clone(), o.quaternion.clone(), o.scale.clone()]); });
    scene.add(current);
    if ((stage.dataset.name || "").startsWith("wp")) standUp(current); else ground(current);
    frameModel(current);
    mixer = new THREE.AnimationMixer(current);
    status.hidden = true;
    // The first field motion; a family with only battle motions starts with its first of those.
    const first = motionButtons.find(b => b.classList.contains("on")) ||
      motionButtons.find(b => b.dataset.motion) || motionButtons[0];
    if (first) playMotion(first);
  }, undefined, () => { status.textContent = TEXT.modelFailed; });
}

document.getElementById("reset").addEventListener("click", resetCamera);
const spin = document.getElementById("spin");
function spinState() {
  spin.textContent = controls.autoRotate ? TEXT.turning : TEXT.still;
  spin.classList.toggle("on", controls.autoRotate);
  spin.setAttribute("aria-pressed", controls.autoRotate);
}
spin.addEventListener("click", () => {
  controls.autoRotate = !controls.autoRotate;
  spinState();
  redraw();
});
if (studio) {
  spinState();
  new MutationObserver(changes => {
    if (changes.some(change => change.attributeName === "data-motion")) {
      controls.autoRotate = document.documentElement.dataset.motion !== "off";
      spinState();
    }
    redraw();
  }).observe(document.documentElement,{attributes:true,attributeFilter:["data-motion","class"]});
}
document.getElementById("snapshot").addEventListener("click", () => {
  const picture = capture();
  const name = (stage.dataset.name || "costume") + ".png";
  // In the app, WebView ignores download links; the Bunker saves the picture where the user picks.
  if (window.bunkerFiles) { window.bunkerFiles.savePng(name, picture); return; }
  const link = document.createElement("a");
  link.href = picture;
  link.download = name;
  link.click();
});

// For checking the viewer from a debugger: the model, its mixer and the playing action.
window.archiveViewer = { get environment() { return studio?.environment; }, get model() { return current; }, get mixer() { return mixer; }, get action() { return action; } };

function draw(now) {
  frame = null;
  // Keep direct camera input at display speed. Pace hands-off previews
  // independently of refresh rate, without a timer on a stationary model.
  if (!dragging && now + 1 < nextPreview) return redraw();
  const delta = previousTime === null ? 0 : (now - previousTime) / 1000;
  if (mixer && action) mixer.update(delta);
  showTime();
  // Once a new motion is fully faded in (later on a slow phone), see whether it left the view.
  if (following && following === action && action.getEffectiveWeight() >= 1 && current) {
    following = null;
    if (studio) {
      const bounds = poseBox(current);
      if (!bounds.isEmpty()) frameBox(bounds);
    } else followPose(current);
  }
  // OrbitControls emits change until damping settles. Scrubbing a paused
  // clip must not advance the residual camera motion on every input.
  if (current && (controls.autoRotate || cameraMoving)) {
    cameraMoving = false;
    controls.update(delta);
  }
  const sceneryMoving = studio?.(delta);
  renderer.render(scene, camera);
  const playing = (action && !action.paused) || following || sceneryMoving;
  if (playing || (current && controls.autoRotate)) {
    const interval = 1000 / (playing ? 60 : 30);
    if (!nextPreview || now - nextPreview >= interval) nextPreview = now;
    nextPreview = dragging ? 0 : nextPreview + interval;
    redraw();
  } else nextPreview = 0;
  previousTime = frame === null ? null : now;
}
resize();
load(stage.dataset.model);
