// More costumes beside the one on the page: each with its own model, cloth, motion, weapon and face, placed by hand.
import * as THREE from "three";
import { faceLayers, loadMotion } from "./poses.js";
import { figures, objectView, poseBox } from "./figures.js";
import { springs } from "./springs.js";
import { attachWeapon } from "./weapons.js";

const MANY = 5; // each costume takes as much memory and drawing as the first, so a big group gets a warning
const LINE = 4; // how many stand in one row

async function json(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(response.status);
  return response.json();
}

function dispose(model) {
  const parts = new Set();
  model.traverse(o => {
    if (o.geometry) parts.add(o.geometry);
    if (o.skeleton) parts.add(o.skeleton);
    for (const m of [o.material].flat()) if (m) {
      parts.add(m);
      for (const value of Object.values(m)) if (value?.isTexture) parts.add(value);
    }
  });
  for (const part of parts) { part.dispose(); if (part.isTexture) part.image?.close?.(); }
}

export function company({scene, loader, quality, redraw, reframe, focusBody, ground}) {
  const panel = document.getElementById("af-company"), tab = document.querySelector('button[aria-controls="af-company"]');
  if (!panel || !tab) return null;
  const words = JSON.parse(panel.dataset.texts), $ = selector => panel.querySelector(selector);
  const who = $(".company-who"), row = $(".company-row"), more = $(".company-more"), tools = $(".company-tools");
  const list = $("#company-options"), note = $("#company-note"), find = $("#company-find"), search = $("#company-search");
  const sliders = [...panel.querySelectorAll("input[data-move]")], parts = [...panel.querySelectorAll("button[data-part]")];
  const clips = $("#company-motion"), take = $("#company-take"), speed = $("#company-speed"), hold = $("#company-pause"), time = $("#company-time");
  const outfit = $("#company-outfit"), weapon = $("#company-weapon"), shape = $("#company-figure"), look = $('[data-panel="look"]');
  const focus = $("#company-focus");
  const members = [], shelves = new Map(); // the weapons each costume can hold, by its asset
  const floor = new THREE.Vector3();
  let rows = null, chosen = null, main = null, serial = 0, adding = true, stale = false;

  const say = text => { note.textContent = text || ""; note.hidden = !text; };
  const here = member => members.includes(member);
  function options(select, items, value) {
    select.replaceChildren(...items.map(({group,items:some,label,url}) => {
      if (!some) return new Option(label,url);
      const part = document.createElement("optgroup");
      part.label = group;
      part.append(...some.map(item => new Option(item.label,item.url)));
      return part;
    }));
    select.value = value;
  }

  // Whom to add.
  async function open() {
    if (rows) return;
    rows = [];
    say(words.loading);
    try {
      rows = await json(panel.dataset.list);
      list.replaceChildren(...rows.map(costume => {
        const button = document.createElement("button"), name = document.createElement("span"), person = document.createElement("small");
        button.type = "button"; button.className = "chip"; button.dataset.asset = costume.asset;
        if (costume.art) {
          const picture = document.createElement("img");
          Object.assign(picture,{src:costume.art,alt:"",loading:"lazy",decoding:"async",width:52,height:52});
          button.append(picture);
        }
        person.textContent = costume.who;
        name.append(costume.name,person);
        button.append(name);
        button.addEventListener("click",() => add(costume,button));
        return button;
      }));
      say("");
      filter();
    } catch (error) {
      console.warn("Unable to list costumes",error);
      rows = null;
      say(words.failed);
    }
  }
  tab.addEventListener("click",open);

  function filter() {
    const text = search.value.trim().toLocaleLowerCase();
    let shown = 0;
    for (const button of list.children) {
      button.hidden = !(button.textContent + " " + button.dataset.asset).toLocaleLowerCase().includes(text);
      if (!button.hidden) shown++;
    }
    if (rows?.length) say(adding && !shown ? words.empty : members.length >= MANY ? words.many : "");
  }
  search.addEventListener("input",filter);
  more.addEventListener("click",() => { adding = true; show(); });

  // Either the chosen one is arranged or another is picked: a phone has no room for both.
  function show() {
    if (!members.length) adding = true;
    who.hidden = !members.length;
    tools.hidden = adding;
    list.hidden = find.hidden = !adding;
    if (!here(chosen)) chosen = members.at(-1) || null;
    row.replaceChildren(...members.map(member => {
      const holder = document.createElement("span"), name = document.createElement("button"), away = document.createElement("button");
      name.type = away.type = "button"; name.className = away.className = "chip";
      name.textContent = member.name;
      name.title = member.name;
      name.setAttribute("aria-pressed",String(!adding && member === chosen));
      name.addEventListener("click",() => { chosen = member; adding = false; show(); });
      away.textContent = "×";
      away.title = words.remove;
      away.setAttribute("aria-label",words.remove + ": " + member.name);
      away.addEventListener("click",() => remove(member));
      holder.append(name,away);
      return holder;
    }));
    more.setAttribute("aria-pressed",String(adding));
    const at = row.children[members.indexOf(chosen)];
    if (at) row.scrollTop = at.offsetTop - (row.clientHeight - at.offsetHeight)/2;
    if (chosen) for (const update of [showPlace,showMotion,showLook]) update();
    filter();
  }
  let part = "place";
  for (const button of parts) button.addEventListener("click",() => {
    part = button.dataset.part;
    for (const b of parts) b.setAttribute("aria-pressed",String(b === button));
    for (const p of panel.querySelectorAll("[data-panel]")) p.hidden = p.dataset.panel !== part;
    if (part === "look") arm();
  });

  // Place: where the chosen one stands, how big, and a camera on them.
  function write(slider) {
    const {move} = slider.dataset;
    slider.nextElementSibling.textContent = move === "turn" ? slider.value + "°" : move === "size" ? slider.value + "%" : (+slider.value).toFixed(2);
  }
  function showPlace() {
    for (const slider of sliders) {
      slider.value = chosen.at[slider.dataset.move];
      write(slider);
    }
  }
  let cost = 0; // of the last look at the ground, in ms
  function put(member, dragging = false) {
    const {x,y,z,turn,size} = member.at;
    member.stand.position.set(x,y,z).add(floor);
    // Sets are seldom flat: they stand on the ground at their own spot.
    const spot = member.stand.position.x + " " + member.stand.position.z;
    // In a set where that is slow to find, a drag waits for its end.
    if (member.spot !== spot && !(dragging && cost > 6)) {
      const from = performance.now();
      member.spot = spot;
      member.low = ground?.(member.stand.position.x,member.stand.position.z) ?? null;
      cost = performance.now() - from;
    }
    if (member.low != null) member.stand.position.y = member.low + y;
    member.stand.position.y += member.lift * size/100;
    member.stand.rotation.y = THREE.MathUtils.degToRad(turn);
    if (member.stand.scale.x !== size/100) {
      member.stand.scale.setScalar(size/100);
      member.cloth?.settle();
      member.weapon?.settle();
    }
    member.stand.updateMatrixWorld(true);
    member.box = null;
  }
  for (const slider of sliders) {
    slider.addEventListener("input",() => {
      if (!chosen) return;
      chosen.at[slider.dataset.move] = +slider.value;
      write(slider);
      put(chosen,true);
      redraw();
    });
    slider.addEventListener("change",() => { if (chosen) { put(chosen); reframe(); } });
  }
  focus.addEventListener("click",() => { if (chosen) focusBody(boxOf(chosen),chosen.stand.rotation.y); });
  function boxOf(member) { return member.box ||= poseBox(member.stand); }

  // Beside whoever is in the row already, on the emptier side. The first row is half a step behind the
  // figure on the page, and each further row stands behind the gaps of the one before.
  function seat(member) {
    const size = poseBox(member.model).getSize(new THREE.Vector3()), half = Math.min(size.x,size.y)/2;
    let left = 0, right = 0, line = 0;
    while (members.filter(m => m.line === line).length >= LINE) line++;
    member.line = line;
    for (const box of [!line && main && poseBox(main),...members.filter(m => m.line === line).map(boxOf)]) if (box && !box.isEmpty()) {
      left = Math.max(left,floor.x-box.min.x); right = Math.max(right,box.max.x-floor.x);
    }
    const side = right <= left ? 1 : -1;
    const x = left || right || !line ? side*((side > 0 ? right : left) + half*.85) : line % 2 ? .45 : 0;
    member.at = {x:+x.toFixed(2), y:0, z:+(-.3-line*1.1).toFixed(2), turn:-side*12, size:100};
    // The sliders cover any seat.
    for (const slider of sliders) if (/^[xz]$/.test(slider.dataset.move)) {
      const reach = Math.max(+slider.max,...[member,...members].map(m => Math.ceil(Math.abs(m.at[slider.dataset.move]))+1));
      slider.min = -reach; slider.max = reach;
    }
  }

  // Motion: a clip, its part, and its own playback.
  function showMotion() {
    options(clips,[{label:words.rest,url:""},...chosen.motions],chosen.motion);
    take.parentElement.hidden = chosen.takes.length < 2;
    options(take,chosen.takes.map((t,i) => ({label:t.title || "",url:i})),Math.max(0,chosen.takes.findIndex(t => t.clip === chosen.action?.getClip())));
    speed.value = chosen.speed;
    hold.disabled = time.disabled = !chosen.action?.getClip().duration;
    time.max = Math.max(.01,chosen.action?.getClip().duration || 0);
    showTime();
  }
  function showTime() {
    const {action} = chosen, state = !action || action.paused ? words.play : words.pause;
    if (hold.title !== state) {
      hold.title = state;
      hold.setAttribute("aria-label",state);
      hold.textContent = state === words.play ? "▶" : "❚❚";
    }
    const stamp = (action?.time || 0).toFixed(2);
    if (time.nextElementSibling.textContent === stamp) return;
    time.value = stamp;
    time.nextElementSibling.textContent = stamp;
  }
  clips.addEventListener("change",() => { if (chosen) play(chosen,clips.value); });
  take.addEventListener("change",() => { if (chosen) start(chosen,chosen.takes[take.value].clip); });
  speed.addEventListener("change",() => {
    if (!chosen) return;
    chosen.speed = +speed.value;
    if (chosen.action) chosen.action.timeScale = chosen.speed;
  });
  hold.addEventListener("click",() => {
    if (!chosen?.action) return;
    chosen.action.paused = !chosen.action.paused;
    chosen.held = false;
    showTime();
    redraw();
  });
  time.addEventListener("input",() => {
    const {action} = chosen || {};
    if (!action) return;
    // A loop ends at the duration. Keep its last individual frame selectable.
    action.time = Math.min(action.getClip().duration - .00001,+time.value);
    action.paused = true;
    chosen.held = false;
    refresh(chosen);
    showTime();
    redraw();
  });

  function restore(member) {
    member.face.restore();
    member.weapon?.restore();
    member.cloth?.restore();
  }
  function dress(member, delta) {
    member.cloth?.apply(delta);
    member.weapon?.apply(delta);
    member.face.apply();
  }
  // After a cut to another pose.
  function refresh(member) {
    restore(member);
    member.mixer.update(0);
    member.figure?.update(member.action?.time || 0);
    member.cloth?.settle();
    member.weapon?.settle();
    dress(member,0);
    member.box = null;
  }
  const fights = member => !!member.action?.getClip().name.startsWith("anim_bt_") && !member.figure?.solo;

  function start(member, clip, mode, at) {
    restore(member);
    member.mixer.stopAllAction();
    member.action = null;
    member.held = false;
    member.figure?.select(clip,mode);
    if (clip) {
      const action = member.action = member.mixer.clipAction(clip);
      action.reset().play();
      action.timeScale = member.speed;
      if (at != null) { action.time = at; action.paused = true; }
    } else for (const [bone,position,quaternion,scale] of member.rest) {
      bone.position.copy(position); bone.quaternion.copy(quaternion); bone.scale.copy(scale);
    }
    member.weapon?.pose(clip,fights(member));
    refresh(member);
    // Some motions float about the hips, with the feet under the floor. Raise those onto it.
    const {stand} = member, scale = stand.scale.y;
    let under = 0;
    member.model.traverse(o => { if (o.isBone && !member.weapon?.scene.getObjectById(o.id)) under = Math.min(under,(new THREE.Vector3().setFromMatrixPosition(o.matrixWorld).y-stand.position.y)/scale); });
    member.lift = under < -.15 ? -under : 0;
    put(member);
    refresh(member);
    if (member === chosen) { showMotion(); showLook(); }
    reframe();
  }
  async function play(member, url, {mode, time:at} = {}) {
    const request = member.request = ++serial;
    try {
      const takes = url ? await loadMotion(url) : [];
      if (member.request !== request || !here(member)) return;
      member.motion = url;
      member.takes = takes;
      start(member,takes[0]?.clip,mode,at);
    } catch (error) {
      console.warn("Unable to play motion",url,error);
      if (member.request !== request || !here(member)) return;
      if (member === chosen) showMotion();
      say(words.motionFailed);
    }
  }
  const clipLike = (member, pattern) => member.motions.flatMap(g => g.items).find(m => pattern.test(m.url))?.url;

  // Look: another costume of the same character, a weapon, a second figure and a face.
  function showLook() {
    const {costume, faces, figure} = chosen;
    options(outfit,rows.filter(r => r.who === costume.who).map(r => ({label:r.name,url:r.asset})),costume.asset);
    shape.parentElement.hidden = !figure || !clipLike(chosen,skillOf(figure));
    if (figure) shape.value = figure.mode;
    showArms();
    for (const old of look.querySelectorAll("[data-face-layer]")) old.remove();
    look.append(...faces.map(({key,title,items}) => {
      const label = document.createElement("label"), name = document.createElement("span"), select = document.createElement("select");
      label.dataset.faceLayer = key;
      name.textContent = title;
      options(select,[{label:words.natural,url:""},...items],chosen.wears[key] || "");
      select.disabled = !!figure?.solo; // the second figure has no such face
      select.addEventListener("change",() => wear(chosen,key,select.value));
      label.append(name,select);
      return label;
    }));
  }
  const skillOf = figure => new RegExp("/" + figure.skill + "\\.json");
  outfit.addEventListener("change",() => {
    const costume = rows.find(r => r.asset === outfit.value);
    if (chosen && costume) add(costume,outfit,chosen);
  });
  shape.addEventListener("change",() => {
    if (!chosen?.figure) return;
    if (shape.value === "character") play(chosen,chosen.idle);
    else play(chosen,clipLike(chosen,skillOf(chosen.figure)),{mode:shape.value,time:chosen.figure.still});
  });

  async function wear(member, key, url) {
    const request = (member.asked ||= {})[key] = {};
    try {
      await member.face.read(key,url);
      if (member.asked[key] !== request || !here(member)) return;
      member.wears[key] = url;
      member.face.restore();
      member.face.wear(key,url);
      member.face.apply();
      redraw();
    } catch (error) {
      console.warn("Unable to change face",url,error);
      if (member === chosen) showLook();
      say(words.motionFailed);
    }
  }

  // The list of weapons is long: it waits until someone is being dressed.
  const canHold = member => !!member.model.getObjectByName("right_hand_weapon") && !!member.model.getObjectByName("left_hand_weapon");
  async function shelf(member) {
    const {asset, weapons} = member.costume;
    if (!shelves.has(asset)) shelves.set(asset,json(weapons));
    try { return await shelves.get(asset); }
    catch (error) { shelves.delete(asset); throw error; }
  }
  async function arm() {
    const member = chosen;
    if (!member || member.arms || !canHold(member)) return;
    try {
      member.arms = await shelf(member);
      if (member === chosen) showArms();
    } catch (error) {
      console.warn("Unable to list weapons",error);
      say(words.weaponFailed);
    }
  }
  function showArms() {
    weapon.parentElement.hidden = !canHold(chosen);
    weapon.disabled = !chosen.arms;
    const held = chosen.weapon?.item;
    if (!chosen.arms) {
      options(weapon,[{label:held?.name || words.equip,url:""}],"");
      if (part === "look" && !adding) arm();
      return;
    }
    const {rows:all, types, preferred, paired} = chosen.arms, own = all.find(w => w.id === paired);
    const kinds = Object.keys(types).sort((a,b) => (+b === preferred) - (+a === preferred) || a-b);
    options(weapon,[{label:held ? words.unequip : words.equip,url:""},...(own ? [{group:words.paired,items:[{label:own.name,url:own.asset}]}] : []),
      ...kinds.map(kind => ({group:types[kind],items:all.filter(w => w.kind === +kind && w !== own).map(w => ({label:w.name + " " + "★".repeat(w.stars),url:w.asset}))}))],
      held?.asset || "");
  }
  weapon.addEventListener("change",() => { if (chosen?.arms) equip(chosen,chosen.arms.rows.find(w => w.asset === weapon.value)); });
  async function equip(member, item) {
    const request = member.arming = ++serial;
    let model = null, next = null;
    try {
      if (item) {
        const gltf = await loader.loadAsync(panel.dataset.weapon.replace("wp000000",item.asset));
        model = gltf.scene;
        if (member.arming !== request || !here(member)) return dispose(model);
        quality.refine(model);
        next = attachWeapon(member.model,model,item,gltf.parser);
      }
      restore(member);
      member.weapon?.release();
      member.weapon = next;
      next?.pose(member.action?.getClip(),fights(member));
      refresh(member);
      if (member === chosen) showArms();
      // It is only held in battle stance.
      if (next && !fights(member)) {
        const idle = clipLike(member,/\/anim_bt_[^/]*_idle_/) || clipLike(member,/\/anim_bt_/);
        if (idle) return await play(member,idle);
      }
      reframe();
    } catch (error) {
      console.warn("Unable to equip",item?.asset,error);
      if (model && !next) dispose(model);
      if (member.arming !== request || !here(member)) return;
      if (member === chosen) showArms();
      say(words.weaponFailed);
    }
  }

  // With `old`, the new costume takes that one's place.
  async function add(costume, button, old) {
    if (button.getAttribute("aria-busy")) return;
    button.setAttribute("aria-busy","true");
    say(words.loading);
    try {
      const [gltf,moves] = await Promise.all([loader.loadAsync(costume.model),json(costume.motions).catch(() => ({motions:[],faces:[]}))]);
      if (old && !here(old)) { dispose(gltf.scene); return say(""); }
      const model = gltf.scene, stand = new THREE.Group(), rest = [];
      model.traverse(o => {
        if (o.isSkinnedMesh) o.frustumCulled = false;
        if (o.isMesh) o.castShadow = true;
        if (o.isBone) rest.push([o,o.position.clone(),o.quaternion.clone(),o.scale.clone()]);
      });
      objectView(model,costume.asset);
      const figure = figures(model,costume.asset,[],() => {},true);
      quality.refine(model);
      const box = poseBox(model);
      model.position.y -= box.min.y;
      model.position.x -= (box.min.x+box.max.x)/2;
      model.position.z -= (box.min.z+box.max.z)/2;
      const {motions, faces} = moves;
      const idle = motions.flatMap(g => g.items).find(m => m.idle)?.url || "";
      const member = {name:costume.name, asset:costume.asset, costume, model, stand, rest, figure, motions, idle, motion:"", takes:[], lift:0, speed:old?.speed || 1,
        faces, wears:{}, face:faceLayers(model), mixer:new THREE.AnimationMixer(model), cloth:springs(model,gltf.parser)};
      stand.add(model);
      if (old) Object.assign(member,{at:old.at,line:old.line}); else seat(member);
      put(member);
      scene.add(stand);
      if (old) { members[members.indexOf(old)] = member; discard(old); } else members.push(member);
      if (!old || chosen === old) chosen = member;
      if (!old) adding = false;
      say("");
      show();
      await play(member,idle);
      if (!here(member)) return;
      if (old?.weapon) {
        const same = (await shelf(member)).rows.find(w => w.asset === old.weapon.item.asset);
        if (same) await equip(member,same);
      }
      if (!old) reframe(true);
    } catch (error) {
      console.warn("Unable to add",costume.asset,error);
      if (chosen) showLook();
      say(words.failed);
    } finally {
      button.removeAttribute("aria-busy");
    }
  }

  function discard(member) {
    member.request = member.arming = 0;
    member.mixer.stopAllAction();
    scene.remove(member.stand);
    member.weapon?.release();
    dispose(member.model);
  }
  function remove(member) {
    members.splice(members.indexOf(member),1);
    discard(member);
    show();
    reframe();
  }

  return {
    get size() { return members.length; },
    get members() { return members; },
    get moving() { return members.some(m => m.action && !m.action.paused); },
    // The page's own playback holds everyone, then lets go of those it stopped.
    pause(value) {
      for (const m of members) if (m.action && (value ? !m.action.paused : m.held)) { m.action.paused = value; m.held = value; }
      if (chosen) showTime();
    },
    // The floor and the first figure, which the others stand beside.
    around(model, box) {
      main = model;
      const [x,y,z] = [(box.min.x+box.max.x)/2,box.min.y,(box.min.z+box.max.z)/2];
      if (Math.abs(x-floor.x)+Math.abs(y-floor.y)+Math.abs(z-floor.z) < 1e-4) return;
      floor.set(x,y,z);
      members.forEach(m => put(m));
    },
    // Everyone in one box, and how far the furthest stands from the middle of the floor.
    extend(box) {
      const all = members.reduce((sum,m) => sum.union(boxOf(m)),box.clone());
      return {box:all, spread:members.length ? Math.hypot(Math.max(floor.x-all.min.x,all.max.x-floor.x),Math.max(floor.z-all.min.z,all.max.z-floor.z)) : 0};
    },
    refine() { for (const m of members) quality.refine(m.model); },
    // The set changed or turned under them.
    settle() { stale = members.length > 0; },
    move(delta) {
      if (stale) {
        stale = false;
        let moved = false;
        for (const member of members) {
          const before = member.stand.position.y;
          member.spot = null;
          put(member);
          if (Math.abs(member.stand.position.y-before) < .01) continue;
          moved = true;
          member.cloth?.settle();
          member.weapon?.settle();
        }
        if (moved) reframe();
      }
      for (const member of members) {
        const {mixer,action,figure} = member;
        restore(member);
        if (action) mixer.update(delta);
        if (figure?.update(action?.time || 0)) member.box = null;
        dress(member,action?.paused ? 0 : delta * (action?.timeScale ?? 1));
      }
      if (chosen && part === "motion" && !tools.hidden) showTime();
    }
  };
}
