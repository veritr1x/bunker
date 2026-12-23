import * as THREE from "three";

function parse(data) {
  const clip = THREE.AnimationClip.parse(data);
  // The converter supplies no UUID. Three keys actions by UUID.
  clip.uuid = THREE.MathUtils.generateUUID();
  return clip;
}

// A story take can contain its start, loop and ending in separate clips.
// Join one pass of each named phase. Extra takes stay individually playable.
function sequence(name, parts) {
  const tracks = new Map();
  let offset = 0;
  for (const clip of parts) {
    for (const track of clip.tracks) {
      let output = tracks.get(track.name);
      if (!output) {
        output = {type:track.constructor, times:[], values:[]};
        tracks.set(track.name, output);
      }
      const size = track.getValueSize();
      for (let i=0; i<track.times.length; i++) {
        const stamp = Math.fround(offset + track.times[i]);
        if (output.times.length && output.times[output.times.length-1] >= stamp) {
          output.times.pop();
          output.values.length -= size;
        }
        output.times.push(stamp);
        for (let j=0; j<size; j++) output.values.push(track.values[i*size+j]);
      }
    }
    offset += clip.duration;
  }
  return new THREE.AnimationClip(name,offset,Array.from(tracks,([key, track]) =>
    new track.type(key,track.times,track.values)));
}

const picker = document.getElementById("clip-part");
export async function loadMotion(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("Missing clip");
  const data = await response.json();
  const first = parse(data);
  if (!data.parts?.length) return [{clip:first}];
  // The envelope is named after the whole bundle. Give its first playable
  // part its own name, just like each following part and the joined sequence.
  first.name = data.first || data.name;
  const clips = [first,...data.parts.map(parse)];
  const main = new Map(), counts = new Map();
  const options = clips.map(clip => {
    const key = clip.name.match(/_(st|lp|en)$/)?.[1] || "take";
    if (key !== "take" && !main.has(key)) main.set(key,clip);
    const n = (counts.get(key) || 0) + 1;
    counts.set(key,n);
    const title = picker.dataset[key] || key;
    return {clip, title: title.charAt(0).toUpperCase() + title.slice(1) + (n > 1 ? " " + n : "")};
  });
  if (main.size > 1) options.unshift({clip:sequence(data.name,main.values()), title:picker.dataset.full});
  return options;
}

export function motionParts(options, onSelect) {
  if (!picker) return;
  picker.parentElement.hidden = options.length < 2;
  picker.replaceChildren(...options.map((p,i) => new Option(p.title || "",i)));
  picker.onchange = () => onSelect(options[picker.selectedIndex].clip);
}

const search = document.getElementById("story-search");
search?.addEventListener("input", () => {
  const query = search.value.trim().toLocaleLowerCase();
  const buttons = document.querySelectorAll(".story-clips button");
  let visible = 0;
  for (const b of buttons) {
    b.hidden = !(b.textContent + " " + b.title).toLocaleLowerCase().includes(query);
    if (!b.hidden) visible++;
  }
  document.getElementById("no-clips").hidden = visible > 0;
});

// A facial file is a one-frame pose. Restore the body's values before the
// mixer advances and overlay only the requested facial channels afterwards.
// This keeps expressions independent of the body, including pause and seek.
export function faceLayers(model) {
  const values = new Map(), cache = new Map(), applied = [];
  function restore() {
    while (applied.length) {
      const {prop,base} = applied.pop();
      prop.copy(base);
    }
  }
  function apply() {
    for (const key of ["face","eyes","mouth"]) {
      for (const change of values.get(key) || []) {
        change.base.copy(change.prop);
        change.prop.copy(change.pose);
        applied.push(change);
      }
    }
  }
  async function read(key, url) {
    if (!url || cache.has(url)) return;
    const response = await fetch(url);
    if (!response.ok) throw new Error("Missing expression");
    const data = await response.json(), changes = [];
    for (const track of data.tracks) {
      const match = /^(fc_[\w]+)\.(position|scale|quaternion)$/.exec(track.name);
      if (!match) continue;
      const [,name,kind] = match;
      if (key === "eyes" && !/_eye(lid)?$/.test(name)) continue;
      if (key === "mouth" && !/_(lip|jaw)$/.test(name)) continue;
      const prop = model.getObjectByName(name)?.[kind];
      if (!prop) continue; // some costumes omit eyelids
      const pose = prop.clone().fromArray(track.values,track.values.length-(kind === "quaternion" ? 4 : 3));
      changes.push({prop,base:prop.clone(),pose});
    }
    if (!changes.length) throw new Error("No matching facial bones");
    cache.set(url,changes);
  }
  return {restore, apply, read, wear(key, url) { values.set(key,cache.get(url)); }};
}

export function expressions(model, redraw, focus) {
  const panel = document.getElementById("af-face");
  if (!panel) return;
  const layers = [...panel.querySelectorAll("[data-layer]")];
  const buttons = panel.querySelectorAll("button[data-face]");
  const error = document.getElementById("face-error");
  const pending = new Map(), {restore, apply, read, wear} = faceLayers(model);
  async function choose(button) {
    const layer = button.closest("[data-layer]"), key = layer.dataset.layer;
    const request = {}, url = button.dataset.face;
    pending.set(layer, request);
    layer.setAttribute("aria-busy","true");
    error.hidden = true;
    try {
      await read(key,url);
      if (pending.get(layer) !== request) return;
      wear(key,url);
      for (const b of layer.querySelectorAll("button")) {
        b.classList.toggle("on",b === button);
        b.setAttribute("aria-pressed",b === button);
      }
      redraw();
    } catch (_) {
      if (pending.get(layer) === request) error.hidden = false;
    } finally {
      if (pending.get(layer) === request) layer.removeAttribute("aria-busy");
    }
  }
  for (const b of buttons) b.addEventListener("click",()=>choose(b));
  document.getElementById("face-clear").addEventListener("click",()=>{
    for (const layer of layers) choose(layer.querySelector('button[data-face=""]'));
  });
  const close = document.getElementById("face-focus");
  const eyes = ["fc_l_eye","fc_r_eye"].map(name=>model.getObjectByName(name));
  // ch008014 has a jaw and eyes but no lip bones.
  const target = model.getObjectByName("fc_c_upper_lip") || model.getObjectByName("fc_c_jaw");
  close.hidden = !target;
  const a = new THREE.Vector3(), b = new THREE.Vector3();
  function view() {
    // Aim along the face when entering close-up. While playing, follow only
    // the centre so a head turn cannot undo the user's camera rotation.
    const direction = new THREE.Vector3(0,0,1);
    if (!eyes.every(Boolean)) return {direction};
    eyes[0].parent.getWorldDirection(direction);
    direction.y = THREE.MathUtils.clamp(direction.y, -.45, .45);
    const gap = eyes[0].getWorldPosition(new THREE.Vector3()).distanceTo(eyes[1].getWorldPosition(b));
    return {direction:direction.normalize(),gap};
  }
  function center() {
    target.getWorldPosition(a);
    if (eyes.every(Boolean)) {
      eyes[0].getWorldPosition(b);
      a.lerp(b,.25);
      eyes[1].getWorldPosition(b);
      a.lerp(b,.2);
    }
    return a;
  }
  // A raised hand or weapon can cover both eyes during an attack. Only
  // inspect the frozen pose on entering close-up, never on the render loop.
  function portraitAngle(origin, straight, gap, distance) {
    const anchors = [...eyes, target].map(bone => bone.getWorldPosition(new THREE.Vector3()));
    const meshes = [];
    model.updateMatrixWorld(true);
    model.traverseVisible(mesh => {
      if (!mesh.isMesh) return;
      if (mesh.isSkinnedMesh) {
        mesh.skeleton.update();
        mesh.computeBoundingBox();
        mesh.computeBoundingSphere();
      }
      meshes.push(mesh);
    });
    const ray = new THREE.Raycaster(), axis = new THREE.Vector3(0,1,0);
    const position = new THREE.Vector3(), toward = new THREE.Vector3();
    function blocked(direction) {
      position.copy(origin).addScaledVector(direction,distance);
      return anchors.reduce((score, anchor, i) => {
        toward.subVectors(anchor,position);
        // Ignore the skin immediately in front of the eye and lip bones.
        ray.far = toward.length() - gap * .85;
        ray.set(position,toward.normalize());
        return score + (ray.intersectObjects(meshes,false).length ? (i < 2 ? 2 : 1) : 0);
      },0);
    }
    let best = straight, score = blocked(straight);
    for (const [yaw, lift] of [[0,.32],[-.4,.22],[.4,.22],[-.57,.36],[.57,.36],[-.44,.54],[.44,.54]]) {
      if (!score) break;
      const angle = straight.clone().setY(lift).normalize().applyAxisAngle(axis,yaw);
      const next = blocked(angle);
      if (next < score) { score = next; best = angle; }
    }
    return best;
  }
  close.addEventListener("click",()=>focus(close.getAttribute("aria-pressed") !== "true" ? center() : null));
  return {apply,restore,center,view,portraitAngle,close};
}
