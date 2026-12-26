// The Archive's 3D viewer: one costume as glTF, lit like a studio, turned by touch.
import * as THREE from "three";
import { expressions, loadMotion, motionParts } from "./poses.js";
import { figures, objectView, poseBox } from "./figures.js";
import { weapons } from "./weapons.js";
import { battleFrame } from "./battle.js";
import { springs } from "./springs.js";
import { detail, sharperTexture } from "./detail.js";
import { gradedView, grader, toLinear } from "./grade.js";
import { mirrored, sunnyPlaces, sunShadows, surroundings } from "./sunlight.js";
import { effects } from "./effects.js";
import { company } from "./company.js";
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
const quality = detail(renderer);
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

// In the studio the lens is wide enough to take in the set, and nearly level, as in the game's own viewer.
const LEVEL = .045;
const camera = new THREE.PerspectiveCamera(window.archiveStudio ? 38 : 30, 1, 0.05, 50);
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
let fitDistance = 4, roomLimit = Infinity, nearFace = false;
function zoomRange(distance, limit = roomLimit) {
  fitDistance = distance;
  roomLimit = limit;
  controls.minDistance = nearFace ? Math.min(.18,distance*.1) : distance*.1;
  const range = current?.userData.cabinHeight ? 10 : 4;
  controls.maxDistance = Math.max(distance * 1.01, Math.min(distance * range, limit));
  // A bounds change within the current zoom must not restart orbit damping.
  const radius = camera.position.distanceTo(controls.target);
  if (radius < controls.minDistance || radius > controls.maxDistance) cameraMoving = true;
}
const studio = window.archiveStudio?.(THREE,scene,grid,stage,renderer,TEXT,camera,key,GLTFLoader,
  limit => zoomRange(fitDistance, limit),redraw,{...quality,sharperTexture,gradedView,grader,toLinear,mirrored,sunnyPlaces,sunShadows,surroundings,effects,get high() { return quality.high; }});
// A set is drawn through the game's own final colours; everything else goes straight to the page.
const show = () => studio ? studio.paint() : renderer.render(scene,camera);
controls.autoRotate = !studio || document.documentElement.dataset.motion !== "off";
controls.autoRotateSpeed = 1.2;
let home = { position: new THREE.Vector3(0, 1, 4), target: new THREE.Vector3(0, 0.9, 0) };

// WebKit can stop compositing a live WebGL canvas after its drawing buffer
// changes size, even though readPixels still returns the frame. Keep one
// surface there. CSS fits it to the pane and the camera follows its aspect.
const stableSurface = studio && navigator.vendor === "Apple Computer, Inc.";
const upright = matchMedia("(max-width:760px) and (orientation:portrait),(max-width:539px)");
let surfaceReady = false, clear = 1;
const moving = () => surfaceReady && !!stage.closest(".af-moving");
function resize() {
  // While the phone's drawer slides, draw() follows the stage once per frame.
  if (moving()) return redraw();
  if (!reshape()) return;
  // Resizing clears the canvas. Draw now, or the drawer blinks as it opens.
  if (studio && current) {
    studio();
    show();
  }
  redraw();
}
function reshape() {
  const width = stage.clientWidth, height = stage.clientHeight;
  if (width < 1 || height < 1) return false;
  if (!moving() && (!stableSurface || !surfaceReady)) {
    const side = Math.min(800,Math.max(innerWidth,innerHeight));
    const w = stableSurface ? Math.max(width,.68*side) : width;
    const h = stableSurface ? Math.max(height,.78*side) : height;
    renderer.setPixelRatio(quality.ratio(w,h));
    renderer.setSize(Math.round(w),Math.round(h),false);
    surfaceReady = true;
  }
  const before = fitAngle();
  camera.aspect = width / height;
  // Playback covers the foot of the picture: frame the figure in what is left above it.
  const covered = upright.matches && document.querySelector(".actor-player")?.offsetHeight ? 46 : 0;
  clear = 1 - Math.min(.4, covered / height);
  if (covered) camera.setViewOffset(width, height, 0, height * (1 - clear) / 2, width, height);
  else camera.clearViewOffset();
  if (studio && current && home.reach) {
    const factor = home.reach() / fitDistance;
    // A face close-up is sized from the view angle, not from the whole body.
    const zoom = nearFace ? Math.tan(before) / Math.tan(fitAngle()) : factor;
    camera.position.sub(controls.target).multiplyScalar(zoom).add(controls.target);
    home.position.sub(home.target).multiplyScalar(factor).add(home.target);
    zoomRange(fitDistance * factor);
  }
  camera.updateProjectionMatrix();
  return true;
}
// The camera as if it only had the uncovered part of the stage.
function lens() {
  const slope = Math.tan(THREE.MathUtils.degToRad(camera.fov/2)) * clear;
  return {slope, fov:THREE.MathUtils.radToDeg(Math.atan(slope))*2, aspect:camera.aspect/clear};
}
function fitAngle() {
  const {slope,aspect} = lens();
  return Math.atan(slope * Math.min(1,aspect));
}

// On a phone held upright the bounding sphere wastes the height: its width is
// what must fit. Fit the body's height and its turning circle separately.
function bodyDistance(size) {
  const sphere = (size.length() / 2) / Math.sin(fitAngle()) * (figure ? 1.05 : 1.15);
  if (!studio || !upright.matches || camera.aspect >= 1) return sphere;
  const {slope,aspect} = lens(), across = Math.atan(slope*aspect);
  const radius = Math.hypot(size.x, size.z) / 2;
  return Math.min(sphere, 1.08 * Math.max(size.y/2 / slope + radius, radius / Math.sin(across)));
}

function capture() {
  studio?.();
  show();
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
stage.addEventListener("settled",resize);

function frameModel(object, keepView = false) {
  if (gear?.showing && action && !figure?.paired) {
    const battle = battleFrame(object, action.getClip());
    if (battle) return frameBox(battle.box, battle, keepView);
  }
  const box = poseBox(object);
  if (!box.isEmpty()) frameBox(box, null, keepView);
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

function frameBox(figureBox, battle, keepView = false) {
  // With others beside it, everyone must fit.
  friends?.around(current, keepView && home.sceneBox || figureBox);
  const {box, spread} = friends?.extend(figureBox) || {box:figureBox, spread:0};
  if (spread) battle = null;
  // While comparing weapons, keep a hand-composed shot fixed. The default
  // view still fits the new reach without turning the model back to front.
  const view = keepView && !nearFace ? camera.position.clone().sub(controls.target) : null;
  const refit = view && Math.abs(view.length() / fitDistance - 1) < .001 &&
    controls.target.distanceToSquared(home.target) < 1e-8;
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  // Fit the whole bounding sphere into the narrower view angle (a phone's width), so the model
  // stays in frame as it turns, with a margin; then allow zooming well in and well out.
  const pitch = current.userData.pitch || (studio ? LEVEL : 0);
  const extent = size.clone();
  const reach = () => battle ? battle.distance(lens(), pitch) : bodyDistance(extent);
  const distance = reach();
  const yaw = figure?.angle || 0;
  const offset = new THREE.Vector3().setFromSphericalCoords(distance, Math.PI/2-pitch, yaw);
  // Changing a blade's reach can change the camera fit, but it shouldn't
  // move the floor, resize the set or shift the lights under a paused pose.
  const sceneBox = keepView && home.sceneBox ? home.sceneBox : figureBox;
  home = {position:offset.add(center), target:center, reach, pitch, sceneBox};
  // Models come in very different units (mt043001 is 85 tall, a costume about 2): clip planes and
  // floor follow the model's size.
  camera.near = distance / (studio ? 250 : 1000); // a set reaches far: nearer than this would cost it depth
  camera.far = distance * 20;
  camera.updateProjectionMatrix();
  sceneBox.getSize(size);
  grid.scale.setScalar(Math.max(1, Math.max(size.x, size.y, size.z) / 2));
  zoomRange(distance);
  studio?.frame(sceneBox, distance, spread);
  if (nearFace) focusFace(face.center());
  else if (!view) resetCamera();
  else {
    if (refit) {
      controls.target.copy(center);
      camera.position.copy(center).add(view.setLength(distance));
      controls.update(0);
    }
    redraw();
  }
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

// A weapon on its own page has no motion. Let its tassels hang from it once, then rest it on the grid again.
const alone = /^wp/.test(stage.dataset.name || "");
function hang(object) {
  if (!cloth) return;
  cloth.settle(10);
  cloth.apply(0);
  object.position.y -= poseBox(object).min.y;
}

// Everything else stands as modelled: rest it on the grid, centred.
function ground(object) {
  const box = poseBox(object);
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

let friends = null; // the costumes standing beside this one
let current = null, mixer = null, action = null, rest = [], figure = null, gear = null;
const motionCache = new Map();
let face, cloth, turnBeforeFocus = false;
const lastCenter = new THREE.Vector3(), displacement = new THREE.Vector3();
function focusFace(target) {
  face?.close.setAttribute("aria-pressed", String(!!target));
  if (!target) {
    if (nearFace) controls.autoRotate = turnBeforeFocus;
    nearFace = false;
    zoomRange(fitDistance);
    resetCamera();
  } else {
    const inspect = !nearFace && action?.paused && gear?.showing;
    if (!nearFace) turnBeforeFocus = controls.autoRotate;
    nearFace = true;
    zoomRange(fitDistance);
    controls.autoRotate = false;
    controls.target.copy(target);
    lastCenter.copy(target);
    // A long coat, weapon or second figure can dwarf the face. Size this
    // shot from the eye spacing instead of the bounds of the entire model.
    const {direction,gap} = face.view();
    const range = gap ? gap * 3.35 / Math.tan(fitAngle()) : Math.min(fitDistance*.17,1.1);
    const angle = inspect && gap ? face.portraitAngle(target,direction,gap,range) : direction;
    camera.position.copy(target).addScaledVector(angle,range);
    controls.update(0);
    redraw();
  }
  spinState();
}

// All of one figure, from the front, until the view is reset.
function focusBody(box, yaw) {
  if (nearFace) focusFace(null);
  const size = box.getSize(new THREE.Vector3());
  box.getCenter(controls.target);
  camera.position.setFromSphericalCoords(bodyDistance(size), Math.PI/2-LEVEL, yaw).add(controls.target);
  controls.update(0);
  redraw();
}

// What moves on top of the motion: the model's own cloth, then the weapon's and the hands holding it.
function swing(step, delta) {
  cloth?.[step](delta);
  gear?.held?.[step](delta);
}

let following = null, blended = 0; // a motion just started, to be framed once it has faded in and the last one out
let wanted = null; // the latest choice: a slower, earlier fetch must not replace it

// The shared header also has a motion preference on <html>. Only the
// viewer buttons represent playable clips or the rest pose.
const motionButtons = Array.from(document.querySelectorAll("button[data-motion]"));
// Pause on a frame for the photo without stopping camera controls.
const scrub = document.querySelector(".af-scrub");
const pause = document.getElementById("af-pause");
const timeBar = document.getElementById("af-time");
const timeLabel = scrub?.querySelector("output");
const speed = document.getElementById("battle-speed");
const transport = document.querySelector(".actor-player");
let timedClip;
speed?.addEventListener("change", () => {
  if (action) action.timeScale = Number(speed.value);
});
function showTime() {
  if (!scrub || !action || scrub.hidden || scrub.parentElement.hidden) return;
  const stamp = action.time.toFixed(2);
  const clip = action.getClip();
  if (timeLabel.value === stamp && timedClip === clip) return;
  timedClip = clip;
  timeBar.value = action.time;
  if (transport) {
    const percent = Math.min(100, action.time / +timeBar.max * 100);
    timeBar.style.setProperty("--played", percent.toFixed(2) + "%");
    const duration = clip.duration.toFixed(2);
    if (timeLabel.dataset.duration !== duration) timeLabel.dataset.duration = duration;
    timeBar.setAttribute("aria-valuetext", stamp + " / " + duration);
  }
  if (timeLabel.value !== stamp) timeLabel.value = stamp;
}
function paused(value) {
  if (!action) return;
  action.paused = value;
  if (pause) {
    pause.textContent = value ? pause.dataset.play : pause.dataset.pause;
    pause.title = pause.textContent;
    pause.classList.toggle("paused", value);
  }
  showTime();
  redraw();
}
// This button and the timeline hold the whole picture. Each of the others can also be paused alone.
pause?.addEventListener("click", () => { paused(!action?.paused); friends?.pause(!!action?.paused); });
timeBar?.addEventListener("input", () => {
  if (!action) return;
  // A loop ends at the duration. Keep its last individual frame selectable.
  action.time = Math.min(action.getClip().duration - .00001, +timeBar.value);
  paused(true);
  friends?.pause(true);
  face?.restore();
  swing("restore");
  mixer.update(0);
  swing("settle");
  swing("apply", 0);
  face?.apply();
  if (figure?.update(action.time)) frameModel(current);
});

async function playMotion(button, {mode, time} = {}) {
  const request = wanted = {};
  motionButtons.forEach((b) => b.classList.toggle("on", b === button));
  if (!current) return;
  try {
    const url = button.dataset.motion;
    let options = motionCache.get(url) || [];
    if (url && !options.length) {
      status.textContent = TEXT.preparingMotion; status.hidden = false;
      options = await loadMotion(url);
      if (wanted !== request) return;
      motionCache.set(url, options);
      if (motionCache.size > 16) {
        const oldest = motionCache.keys().next().value;
        for (const part of motionCache.get(oldest)) mixer.uncacheClip(part.clip);
        motionCache.delete(oldest);
      }
    }
    if (wanted !== request) return;
    status.hidden = true;
    motionParts(options, part => startMotion(part));
    startMotion(options[0]?.clip, mode, time);
  } catch (error) {
    if (wanted === request) { status.textContent = TEXT.motionFailed; status.hidden = false; }
  }
}

function startMotion(clip, mode, time) {
  redraw();
  face?.restore();
  swing("restore");
  if (!action || figure || gear?.equipped || time != null) swing("settle");
  if (figure) {
    if (nearFace && mode === "persona") focusFace(null);
    mixer.stopAllAction();
    figure.select(clip, mode);
    figure.update(time || 0);
  } else if (gear?.equipped) {
    // The old clip may leave the next grip at the feet during a crossfade.
    mixer.stopAllAction();
  } else if (action) { action.fadeOut(.25); blended = mixer.time + .25; }
  gear?.pose(clip, figure?.solo);
  action = null;
  if (scrub) scrub.hidden = !clip || !clip.duration;
  if (!clip) {
    mixer.stopAllAction();
    restPose();
    face?.apply();
    following = null;
    if (studio || figure) frameModel(current);
    return;
  }
  action = mixer.clipAction(clip);
  action.reset();
  if (speed) action.timeScale = Number(speed.value);
  if (!figure && !gear?.equipped && clip.duration > .25) action.fadeIn(.25);
  action.play();
  if (time != null) action.time = time;
  following = action;
  if (scrub && clip.duration) timeBar.max = Math.max(.01,clip.duration);
  paused(time != null);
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
    cloth = springs(current, gltf.parser);
    current.traverse((o) => {
      if (o.isSkinnedMesh) o.frustumCulled = false;
      if (studio && o.isMesh) o.castShadow = true;
    });
    rest = [];
    current.traverse((o) => { if (o.isBone) rest.push([o, o.position.clone(), o.quaternion.clone(), o.scale.clone()]); });
    scene.add(current);
    objectView(current, stage.dataset.name);
    figure = figures(current, stage.dataset.name, motionButtons, playMotion);
    quality.refine(current);
    face = expressions(current, redraw, focusFace);
    if (/^(wp|scenery-to)/.test(stage.dataset.name || "")) standUp(current); else ground(current);
    if (alone) hang(current);
    frameModel(current);
    mixer = new THREE.AnimationMixer(current);
    gear = weapons(current, loader, playMotion, () => frameModel(current, true), quality.refine);
    if (studio) friends = company({scene, loader, quality, redraw, focusBody, ground:studio.ground,
      // Someone new must be seen. Any other change leaves a view set by hand alone.
      reframe(all) { if (all && nearFace) focusFace(null); frameModel(current,!all); }});
    if (studio) studio.settled = friends?.settle;
    status.hidden = true;
    // The first field motion; a family with only battle motions starts with its first of those.
    const first = motionButtons.find(b => b.classList.contains("on")) ||
      motionButtons.find(b => b.dataset.motion) || motionButtons[0];
    if (first) playMotion(first);
  }, undefined, () => { status.textContent = TEXT.modelFailed; });
}

document.getElementById("reset").addEventListener("click", () => focusFace(null));
const spin = document.getElementById("spin");
function spinState() {
  (spin.querySelector("span") || spin).textContent = controls.autoRotate ? TEXT.turning : TEXT.still;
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
const finer = document.getElementById("detail");
finer?.setAttribute("aria-pressed", quality.high);
finer?.addEventListener("click", () => {
  quality.high = !quality.high;
  finer.setAttribute("aria-pressed", quality.high);
  quality.refine(current);
  friends?.refine();
  // Where the drawing surface keeps its size (stableSurface), its share of this waits for the next page.
  resize();
  studio?.reload();
});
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
window.archiveViewer = {
  get environment() { return studio?.environment; }, get model() { return current; },
  get mixer() { return mixer; }, get action() { return action; }, get weapon() { return gear?.equipped?.asset; },
  get company() { return friends?.members; }, get camera() { return camera; }
};

function draw(now) {
  frame = null;
  // Keep direct camera input at display speed. Pace hands-off previews
  // independently of refresh rate, without a timer on a stationary model.
  const sliding = moving();
  if (!dragging && !sliding && now + 1 < nextPreview) return redraw();
  if (sliding) reshape();
  const delta = previousTime === null ? 0 : (now - previousTime) / 1000;
  face?.restore();
  swing("restore");
  if (mixer && action) {
    mixer.update(delta);
    swing("apply", action.paused ? 0 : delta * action.timeScale);
    if (figure?.update(action.time)) frameModel(current);
  } else if (alone) cloth?.apply(0);
  face?.apply();
  friends?.move(delta * (action?.timeScale ?? 1));
  if (nearFace) {
    const center = face.center();
    displacement.subVectors(center,lastCenter);
    camera.position.add(displacement);
    controls.target.add(displacement);
    lastCenter.copy(center);
  }
  showTime();
  // Once a new motion is fully faded in (later on a slow phone), see whether it left the view.
  if (following && following === action && action.getEffectiveWeight() >= 1 && mixer.time >= blended && current) {
    following = null;
    if (studio || figure || gear?.showing) frameModel(current);
    else followPose(current);
  }
  // OrbitControls emits change until damping settles. Scrubbing a paused
  // clip must not advance the residual camera motion on every input.
  if (current && (controls.autoRotate || cameraMoving)) {
    cameraMoving = false;
    controls.update(delta);
  }
  const sceneryMoving = studio?.(delta);
  show();
  const playing = (action && !action.paused) || following || sceneryMoving || sliding || friends?.moving;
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
