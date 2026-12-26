import * as THREE from "three";

// ActorAnimationRendererGroup 1 means a Persona on these four costumes only.
// Seconds from each specialskill01 timeline (renderer dither and mask tracks).
const summons = {
  ch044001: {start: 6/30, end: 4, fade: .2, mask: [7/30, 4], pose: .94, angle: -.65},
  ch045001: {start: 17/30, end: 4, fade: .3, mask: [.6, 119/30], pose: 3.24, angle: -.45},
  ch046001: {start: 6/30, end: 4, fade: .2, mask: [7/30, 4], pose: .94, angle: -.5},
  ch047001: {start: 7/30, end: 3, fade: .2, mask: [7/30, 3], pose: 1.4, angle: -.85},
};

// Floor panels read edge-on from the front. On lifts, aim at the cabin and
// leave the full length of cable or shaft accessible by zooming out.
export function objectView(model, id) {
  if (id === "scenery-oa050001") model.userData.cabinHeight = 6.5;
  if (/^scenery-oa07400[12]$/.test(id)) model.userData.cabinHeight = 3.7;
  if (/^scenery-oa(035|078|093|059)001$/.test(id)) model.userData.pitch = .75;
}

export function poseBox(model) {
  const box = new THREE.Box3();
  model.updateMatrixWorld(true);
  model.traverseVisible(o => {
    if (!o.isMesh) return;
    if (o.isSkinnedMesh) {
      o.skeleton.update();
      o.computeBoundingBox();
      box.union(o.boundingBox.clone().applyMatrix4(o.matrixWorld));
    } else {
      if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
      box.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld));
    }
  });
  const height = model.userData.cabinHeight;
  if (height) box.max.y = Math.min(box.max.y, box.min.y + height);
  return box;
}

// With `beside`, the figure is an extra one: the page's own buttons are not its to change.
export function figures(model, id, buttons = [], play, beside = false) {
  const cue = summons[id];
  if (!cue) return;
  const persona = [], masks = [], body = [];
  model.traverse(o => {
    if (!o.isMesh) return;
    if (o.userData.rendererGroup === 1) persona.push(o);
    else if (/^geo_(mask|kamen)(_\d+)?$/i.test(o.name)) masks.push(o);
    else body.push(o);
  });
  if (!persona.length) return;
  // Keep the main actor opaque even when the two figures share a material.
  const materials = new Map();
  for (const o of persona) {
    o.visible = false;
    if (!play) continue;
    if (!materials.has(o.material)) materials.set(o.material, o.material.clone());
    o.material = materials.get(o.material);
  }
  if (!play) return;
  const skillName = "anim_bt_" + id.slice(0,5) + "_" + id + "_skill_009";
  const skill = buttons.find(b => b.dataset.motion.includes("/" + skillName + ".json"));
  const idle = buttons.find(b => b.classList.contains("on")) || buttons.find(b => !b.dataset.motion);
  const row = beside ? null : document.querySelector(".figure-switch");
  const facePanel = beside ? null : document.getElementById("af-face");
  const faceTab = beside ? null : document.querySelector('button[aria-controls="af-face"]');
  const choices = row ? [...row.querySelectorAll("button")] : [];
  if (row && skill && idle) {
    row.hidden = false;
    for (const button of choices) button.addEventListener("click", () => {
      const mode = button.dataset.figure;
      if (mode === "character") play(idle);
      else play(skill, {mode, time: cue.pose});
    });
  }
  let mode = "character", previous = 0;
  return {
    skill: skillName, still: cue.pose,
    get mode() { return mode; },
    get angle() { return mode === "character" ? 0 : cue.angle; },
    get solo() { return mode === "persona"; },
    get paired() { return mode === "pair"; },
    select(clip, selection) {
      mode = selection || (clip?.name === skillName ? "pair" : "character");
      // The face bones live on the character. Focusing them when only the
      // Persona is visible would leave the camera looking at an empty set.
      if (faceTab) {
        faceTab.disabled = mode === "persona";
        if (faceTab.disabled && !facePanel.hidden) {
          document.querySelector('button[aria-controls="af-poses"]')?.click();
        }
      } else if (facePanel) facePanel.hidden = mode === "persona";
      for (const button of choices) {
        button.setAttribute("aria-pressed", button.dataset.figure === mode);
      }
    },
    update(time) {
      const solo = mode === "persona", together = mode === "pair";
      let amount = solo ? 1 : 0;
      if (together) {
        amount = Math.max(0, Math.min(1, (time - cue.start) / cue.fade, (cue.end - time) / .2));
      }
      for (const o of body) o.visible = !solo;
      const unmasked = together && time >= cue.mask[0] && time < cue.mask[1];
      for (const o of masks) o.visible = !solo && !unmasked;
      for (const o of persona) o.visible = amount > 0;
      if (previous === amount) return false;
      for (const material of materials.values()) {
        const fade = amount > 0 && amount < 1;
        if (material.transparent !== fade) {
          material.transparent = fade;
          material.depthWrite = !fade;
          material.needsUpdate = true;
        }
        material.opacity = amount;
      }
      const changed = !previous !== !amount;
      previous = amount;
      return changed;
    }
  };
}
