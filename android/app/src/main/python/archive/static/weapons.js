import * as THREE from "three";
import { springs } from "./springs.js";

// The closed right hand that 2B, A2 and others share in the game's own battle clips. The left mirrors it.
const GRIP = {
  thumb1: [0.4, 0.075, 0.073, 0.91], thumb2: [0, 0.161, 0, 0.987], thumb3: [0, -0.137, 0, 0.991],
  index1: [0.038, 0.003, -0.063, 0.997], index2: [-0.017, 0.003, 0.116, 0.993], index3: [0, 0, 0.407, 0.913],
  index4: [0, 0, 0.089, 0.996], middle1: [0, 0, -0.089, 0.996], middle2: [-0.008, 0.001, 0.161, 0.987],
  middle3: [0, 0, 0.501, 0.865], middle4: [0, 0, 0.503, 0.864], ring1: [-0.064, -0.003, -0.087, 0.994],
  ring2: [-0.003, 0.001, 0.205, 0.979], ring3: [0, 0, 0.415, 0.91], ring4: [0, 0, 0.513, 0.858],
  pinky1: [-0.061, -0.014, -0.036, 0.997], pinky2: [-0.023, -0.003, 0.143, 0.989],
  pinky3: [0, 0, 0.307, 0.952], pinky4: [0, 0, 0.516, 0.857]
};
const REACH = .08; // a weapon's origin is this close to the palm while it is held

// Many battle idles leave the fingers open. If a clip never closes a hand, close it while it holds a weapon.
function grips(actor, roots) {
  const here = new THREE.Vector3(), there = new THREE.Vector3();
  const hands = ["right", "left"].map(side => {
    const sign = side === "right" ? 1 : -1;
    const fingers = Object.entries(GRIP).map(([joint, [x, y, z, w]]) => ({
      bone: actor.getObjectByName(side + "_hand_" + joint), own: new THREE.Quaternion(),
      closed: new THREE.Quaternion(x, y * sign, z * sign, w).normalize()})).filter(f => f.bone);
    return {side, fingers, palm: actor.getObjectByName(side + "_hand_weapon"), open: false, shown: false};
  });
  return {
    select(clip) {
      for (const hand of hands) {
        let curl = 0;
        for (const joint of [2, 3, 4]) {
          const track = clip?.tracks.find(t => t.name === hand.side + "_hand_middle" + joint + ".quaternion");
          let most = 0;
          for (let i = 3; i < (track?.values.length || 0); i += 4) {
            most = Math.max(most, 2 * Math.acos(Math.min(1, Math.abs(track.values[i]))));
          }
          curl += most;
        }
        hand.open = !!clip && curl < 100 * Math.PI / 180;
      }
    },
    restore() {
      for (const hand of hands) {
        if (hand.shown) for (const f of hand.fingers) f.bone.quaternion.copy(f.own);
        hand.shown = false;
      }
    },
    apply() {
      for (const hand of hands) {
        if (!hand.open || !hand.palm) continue;
        hand.palm.getWorldPosition(here);
        if (!roots.some(root => root.getWorldPosition(there).distanceTo(here) < REACH)) continue;
        for (const f of hand.fingers) { f.own.copy(f.bone.quaternion); f.bone.quaternion.copy(f.closed); }
        hand.shown = true;
      }
    },
  };
}

// Weapon models already share the character's units and axes. Preserve the
// authored origin at the grip, including during a throw or a hand change.
function socket(actor, clip, index) {
  const slot = "pos_weapon_0" + index;
  const position = clip?.tracks.find(track => track.name === slot + ".position");
  // Some clips include a constant zero channel at the actor's feet. Others
  // omit the channel altogether and animate the hand grip directly.
  if (position?.values.some(value => Math.abs(value) > .0001)) {
    const target = actor.getObjectByName(slot);
    if (target) return target;
  }
  return actor.getObjectByName((index === 1 ? "right" : "left") + "_hand_weapon");
}

function dispose(scene) {
  const resources = new Set();
  scene.removeFromParent();
  scene.traverse(o => {
    if (o.geometry) resources.add(o.geometry);
    if (o.skeleton) resources.add(o.skeleton);
    if (!o.material) return;
    resources.add(o.material);
    for (const value of Object.values(o.material)) if (value?.isTexture) resources.add(value);
  });
  for (const resource of resources) {
    resource.dispose();
    if (resource.isTexture) resource.image?.close?.();
  }
}

export function attachWeapon(actor, scene, item, parser) {
  // Both gauntlet meshes share a skin. Move the two joint trees, leaving
  // the renderers and their bind matrices together in the scene.
  const right = scene.getObjectByName("root_r"), left = scene.getObjectByName("root_l");
  const pair = item.kind === 4;
  if (pair && (!right || !left)) throw new Error("Missing gauntlet joint");
  scene.traverse(o => {
    // Never let the character mixer bind a later 'root' or 'center' track
    // to the identically named bone inside the weapon.
    if (o.name) o.name = item.asset + "_" + o.name;
    if (o.isMesh) { o.frustumCulled = false; o.castShadow = true; }
  });
  scene.userData.weapon = item.asset;
  const cloth = springs(scene, parser, actor), hands = grips(actor, pair ? [right, left] : [scene]);
  if (pair) actor.add(scene);
  return {
    item, scene,
    restore() { cloth?.restore(); hands.restore(); },
    settle() { cloth?.settle(); },
    apply(delta) { hands.apply(); cloth?.apply(delta); },
    pose(clip, visible) {
      scene.visible = visible;
      hands.restore();
      if (!visible) return;
      hands.select(clip);
      socket(actor, clip, 1).add(pair ? right : scene);
      if (pair) socket(actor, clip, 2).add(left);
      cloth?.settle();
    },
    release() {
      hands.restore();
      if (pair) { right.removeFromParent(); left.removeFromParent(); }
      dispose(scene);
    },
  };
}

// Motion choices share one source with the transport below the canvas.
// The controls remain usable even if the equipment list is still loading.
function motionBrowser(play) {
  const get = id => document.getElementById(id);
  const battle = get("battle-clips");
  const idle = battle.querySelector('[data-motion*="_idle_"]') || battle.querySelector("button");
  const steps = document.querySelector(".battle-stepper"), menu = get("battle-motion");
  const name = get("clip-name"), panel = get("af-poses"), search = get("motion-search");
  const rank = b => b === idle ? 0 : /_skill_\d/.test(b.dataset.motion) && !b.dataset.motion.includes("common_skill") ? 1 : 2;
  const clips = [...battle.querySelectorAll("button[data-motion]")].sort((a,b) => rank(a)-rank(b));
  const loop = " (" + get("clip-part").dataset.lp + ")";
  const shortName = b => b?.textContent.replace(loop, " ↻") || "";
  for (const [i,b] of clips.entries()) menu.add(new Option(name ? shortName(b) : b.textContent,i));
  function step(offset) {
    const i = (menu.selectedIndex + offset + clips.length) % clips.length;
    menu.selectedIndex = i;
    play(clips[i]);
  }
  get("battle-prev").addEventListener("click", () => step(-1));
  get("battle-next").addEventListener("click", () => step(1));
  menu.addEventListener("change", () => step(0));

  const groups = [...panel.querySelectorAll("button[data-clips]")];
  const group = button => get(button.dataset.clips + "-clips");
  function filter() {
    const active = groups.find(b => b.getAttribute("aria-pressed") === "true");
    const words = search.value.trim().toLocaleLowerCase().split(/\s+/);
    let count = 0;
    for (const button of group(active).querySelectorAll("button[data-motion]")) {
      const key = (button.textContent + " " + button.dataset.motion).toLocaleLowerCase();
      button.hidden = !words.every(w => key.includes(w));
      if (!button.hidden) count++;
    }
    get("motion-empty").hidden = !!count;
    group(active).scrollTop = 0;
  }
  function switchGroup(next) {
    if (!next || !group(next).hidden) return;
    for (const b of groups) {
      b.setAttribute("aria-pressed",String(next === b));
      group(b).hidden = next !== b;
    }
    search.value = "";
    filter();
  }
  if (search) {
    battle.querySelector(".chips").append(...clips);
    for (const b of groups) b.addEventListener("click", () => switchGroup(b));
    search.addEventListener("input",filter);
    name.addEventListener("click", () => document.querySelector('button[aria-controls="af-poses"]').click());
  }
  function display(visible, equipped) {
    const on = panel.querySelector("button.on[data-motion]");
    const selected = clips.indexOf(on);
    if (selected >= 0) menu.selectedIndex = selected;
    steps.hidden = !visible || (!name && !equipped);
    if (name) {
      name.hidden = !steps.hidden;
      name.textContent = shortName(on);
      name.title = on?.textContent || "";
      menu.title = on?.textContent || "";
      switchGroup(groups.find(b => group(b).contains(on)));
    }
    get("weapon-return").hidden = !equipped || visible;
  }
  return {idle, display};
}

export function weapons(actor, loader, play, reframe, refine) {
  const get = id => document.getElementById(id);
  const picker = get("weapon-picker");
  if (!picker || !actor.getObjectByName("right_hand_weapon") || !actor.getObjectByName("left_hand_weapon")) return;
  const text = picker.dataset, launch = get("weapon-launch"), layout = get("weapon-layout");
  const choose = get("choose-weapon"), remove = get("remove-weapon"), back = get("weapon-back");
  const search = get("weapon-search"), type = get("weapon-type"), options = get("weapon-options");
  const status = get("weapon-status"), more = get("weapon-more"), count = get("weapon-count");
  const panel = get("af-poses"), results = launch ? get("weapon-results") : panel;
  const tab = document.querySelector('button[aria-controls="af-poses"]');
  const stance = get("weapon-return"), title = choose.querySelector("strong");
  const description = choose.querySelector("small"), icon = choose.querySelector("img"), equip = title.textContent;
  const prompt = search.placeholder, go = choose.querySelector(".weapon-go");
  const original = new URL(location.href).searchParams.get("weapon");
  const player = motionBrowser(play);
  const duplicates = new Set();
  let active, data, source, motion, visible = false, request = 0, matches = [], scroll = 0, paired;

  function photo(img, item) {
    img.hidden = !text.photo || !item;
    if (img.hidden) return img.removeAttribute("src");
    img.onerror = () => { img.hidden = true; };
    img.src = text.photo.replaceAll("wp000000", item.asset);
  }
  function note(value) {
    status.textContent = value;
    status.hidden = !value;
  }
  function hint() {
    note(type.value && +type.value !== data.preferred ? text.other : "");
  }
  function link(asset) {
    const update = url => {
      if (asset) url.searchParams.set("weapon", asset);
      else url.searchParams.delete("weapon");
      return url;
    };
    const url = update(new URL(location.href));
    if (url.href !== location.href) history.replaceState(history.state, "", url);
    for (const a of document.querySelectorAll('#af-siblings a, a.chip[href^="/viewer/ch"]')) {
      a.href = update(new URL(a.href));
    }
  }
  function pose(clip, solo) {
    motion = clip;
    visible = !!clip?.name.startsWith("anim_bt_") && !solo;
    active?.pose(clip, visible);
    player.display(visible, !!active);
  }
  function summary() {
    const item = active?.item || (launch && paired);
    remove.hidden = !active;
    description.hidden = !item;
    title.textContent = item?.name || equip;
    if (item) {
      const label = active ? text.current : text.paired;
      const kind = data.types[item.kind];
      description.textContent = label + " · ";
      if (duplicates.has(item.name)) {
        // Some models share both name and rarity. Keep the same identifier
        // as the selected tile even after filtering it out of the results.
        const category = document.createElement("span");
        category.className = "variant-kind";
        category.textContent = kind + " · ";
        description.append(category, item.asset);
      } else description.append(kind);
    }
    if (launch) {
      launch.classList.toggle("armed", !!active);
      choose.title = active ? text.find : equip;
      go.textContent = active || !item ? "›" : text.equip;
      go.hidden = !!active;
    } else {
      const battle = get("battle-clips");
      battle.open = false;
      panel.classList.toggle("armed", !!active);
      if (active) panel.querySelector(".clip-parts").after(battle);
      else panel.append(battle);
    }
    photo(icon,item);
  }
  function show() {
    summary();
    link(active?.item.asset);
    player.display(visible, !!active);
    for (const b of options.children) b.setAttribute("aria-pressed",String(b.dataset.weapon === active?.item.asset));
  }
  function close() {
    if (launch) return tab.click();
    scroll = results.scrollTop;
    picker.hidden = true;
    panel.classList.remove("choosing");
    panel.scrollTop = 0;
    choose.focus({preventScroll:true});
  }
  function clearPending() {
    picker.removeAttribute("aria-busy");
    for (const b of options.children) b.classList.remove("pending");
  }
  async function select(item, initial = false) {
    const wanted = ++request;
    picker.setAttribute("aria-busy","true");
    for (const b of options.children) b.classList.toggle("pending", b.dataset.weapon === item.asset);
    try {
      if (item !== active?.item) {
        const {scene, parser} = await loader.loadAsync(text.model.replace("wp000000", item.asset));
        if (wanted !== request) return dispose(scene);
        let next;
        try {
          refine?.(scene);
          next = attachWeapon(actor, scene, item, parser);
          next.pose(motion, visible);
        } catch (error) {
          if (next) next.release(); else dispose(scene);
          throw error;
        }
        active?.release();
        active = next;
      }
      hint();
      show();
      if (initial && !launch) close();
      // Browsing never restarts a current attack or replaces the scrollable list.
      if (!visible) play(player.idle);
      else reframe();
    } catch (error) {
      if (wanted === request) note(text.failed);
    } finally {
      if (wanted === request) clearPending();
    }
  }
  function drawRows(start = 0, limit = start + 24) {
    if (!start) options.replaceChildren();
    const fragment = document.createDocumentFragment();
    for (const item of matches.slice(start,limit)) {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.weapon = item.asset;
      button.title = item.name + " · " + data.types[item.kind] + " · " + item.asset;
      button.setAttribute("aria-label", button.title + " · " + "★".repeat(item.stars));
      button.setAttribute("aria-pressed", String(item === active?.item));
      const name = document.createElement("strong"), label = document.createElement("small");
      name.textContent = item.name;
      const prefix = item === paired ? text.paired : data.types[item.kind];
      if (item === paired) button.classList.add("paired");
      const kind = document.createElement("span"), stars = document.createElement("span");
      kind.textContent = prefix;
      stars.textContent = "★".repeat(item.stars);
      label.append(kind,stars);
      if (duplicates.has(item.name)) {
        const variant = document.createElement("span");
        variant.className = "weapon-id";
        variant.textContent = item.asset;
        label.append(variant);
      }
      const img = new Image(64,64);
      img.alt = "";
      img.loading = "lazy";
      photo(img,item);
      button.append(img,name,label);
      button.addEventListener("click", () => select(item));
      fragment.append(button);
    }
    options.append(fragment);
    more.hidden = options.childElementCount >= matches.length;
  }
  function filter() {
    if (!data) return;
    const words = search.value.toLocaleLowerCase().trim().split(/\s+/);
    matches = data.rows.filter(item => (!type.value || item.kind === +type.value) && words.every(word =>
      (item.name + " " + item.asset + " " + item.id + " " + data.types[item.kind]).toLocaleLowerCase().includes(word)));
    count.value = matches.length;
    if (launch) search.placeholder = prompt + " · " + matches.length;
    get("weapon-empty").hidden = !!matches.length;
    hint();
    drawRows();
    results.scrollTop = 0;
  }
  function locate(item) {
    if (!matches.includes(item)) {
      type.value = search.value = "";
      filter();
    }
    const index = matches.indexOf(item), shown = options.childElementCount;
    if (index >= shown) drawRows(shown,Math.ceil((index+1)/24)*24);
    const b = options.children[index];
    if (!b) return;
    results.scrollTop += b.getBoundingClientRect().top - results.getBoundingClientRect().top;
    b.focus({preventScroll:true});
  }
  async function open(initial) {
    if (!launch) {
      if (!picker.hidden) return close();
      picker.hidden = false;
      panel.classList.add("choosing");
      back.focus({preventScroll:true});
    }
    if (data) {
      if (!launch) results.scrollTop = scroll;
      return;
    }
    note(text.loading);
    try {
      source ||= fetch(text.list).then(response => {
        if (!response.ok) throw new Error("Missing catalog");
        return response.json();
      });
      const catalogue = await source;
      if (data) return;
      data = catalogue;
      const names = new Set();
      for (const {name} of data.rows) {
        if (names.has(name)) duplicates.add(name);
        names.add(name);
      }
      const rank = item => item.id === data.paired ? 0 : item.kind === data.preferred ? 1 : 2;
      data.rows.sort((a,b) => rank(a)-rank(b));
      paired = data.rows.find(item => item.id === data.paired);
      // A direct link can name a weapon far down the catalog. Pin it
      // beside the paired item on first load without stealing focus.
      const at = initial ? data.rows.findIndex(item => item.asset === initial) : -1;
      if (at > 0) data.rows.splice(paired ? 1 : 0,0,data.rows.splice(at,1)[0]);
      for (const [id, name] of Object.entries(data.types)) type.add(new Option(name,id));
      if (launch) summary();
      filter();
      if (initial) {
        const item = data.rows.find(r => r.asset === initial);
        if (item) await select(item,true);
        else { link(); note(text.failed); }
      }
    } catch (error) {
      source = null;
      note(text.failed);
    }
  }
  if (launch) {
    const {store} = window.BunkerView;
    function layoutMode(list) {
      picker.dataset.layout = list ? "list" : "grid";
      layout.title = list ? text.viewGrid : text.viewList;
      layout.setAttribute("aria-label",layout.title);
    }
    const preferred = store("weapon-layout");
    layoutMode(preferred ? preferred === "list" : innerWidth > 960);
    layout.addEventListener("click", () => {
      const top = results.getBoundingClientRect().top;
      const anchor = [...options.children].find(b => b.getBoundingClientRect().bottom > top + 1);
      layoutMode(picker.dataset.layout !== "list");
      store("weapon-layout",picker.dataset.layout);
      if (anchor) results.scrollTop += anchor.getBoundingClientRect().top - results.getBoundingClientRect().top;
    });
    launch.disabled = false;
    let linkWeapon = /^wp00[1-6]\d{3}$/.test(original) ? original : null;
    launch.addEventListener("click", event => {
      open(linkWeapon);
      linkWeapon = null;
      const stage = get("stage");
      if (event.isTrusted && picker.getBoundingClientRect().top > stage.getBoundingClientRect().bottom &&
          picker.getBoundingClientRect().bottom > innerHeight) stage.scrollIntoView({block:"start"});
    });
    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver(entries => {
        if (!more.hidden && entries.some(e => e.isIntersecting)) drawRows(options.childElementCount);
      },{root:results,rootMargin:"140px 0px"});
      observer.observe(more);
    }
  }
  choose.disabled = false;
  choose.addEventListener("click", () => {
    if (!launch) open();
    else if (active) locate(active.item);
    else if (paired) select(paired);
    else search.focus();
  });
  remove.addEventListener("click", () => {
    ++request;
    clearPending();
    active?.release();
    active = null;
    show();
    reframe();
    choose.focus({preventScroll:true});
  });
  search.addEventListener("input", filter);
  type.addEventListener("change", filter);
  more.addEventListener("click", () => {
    const start = options.childElementCount;
    drawRows(start);
    options.children[start]?.focus({preventScroll:true});
  });
  stance.addEventListener("click", () => play(player.idle));
  back?.addEventListener("click",close);
  picker.addEventListener("keydown", event => {
    if (event.key === "Escape" && !(event.target === search && search.value)) {
      event.stopPropagation();
      close();
      if (launch) tab.focus({preventScroll:true});
    }
  });
  if (/^wp00[1-6]\d{3}$/.test(original)) {
    if (launch) launch.click();
    else open(original);
  }
  return {pose, get held() { return visible ? active : null; }, get showing() { return !!active && visible; }, get equipped() { return active?.item; }};
}
