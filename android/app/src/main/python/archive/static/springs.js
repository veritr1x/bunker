// Hair, skirts and ribbons. The game moves them with UTJ spring bones on top of
// each motion. The model carries the same settings (springs.go), simulated here.
import * as THREE from "three";

const V = () => new THREE.Vector3();
const head = V(), aim = V(), force = V(), moved = V(), side = V(), up = V(), ahead = V(), offset = V(), normal = V(), middle = V();
const world = new THREE.Quaternion(), turn = new THREE.Quaternion(), blend = new THREE.Quaternion();
const RADIANS = Math.PI / 180;
const FASTEST = 1350 * RADIANS; // per second, for one bone

// Push a tip out of a sphere while keeping its bone's length, if the bone's head is outside.
function outside(tip, from, length, center, radius) {
  offset.subVectors(tip, center);
  if (offset.lengthSq() >= radius * radius) return false;
  normal.subVectors(center, from);
  const distance = normal.length();
  if (distance > radius) {
    normal.divideScalar(distance);
    const along = (distance * distance + length * length - radius * radius) / (2 * distance);
    const ring = length * length - along * along;
    if (ring > 0) {
      offset.subVectors(tip, from).addScaledVector(normal, -offset.dot(normal));
      if (offset.lengthSq() > 1e-12) {
        tip.copy(from).addScaledVector(normal, along).addScaledVector(offset.setLength(1), Math.sqrt(ring));
        return true;
      }
    }
    offset.subVectors(tip, center);
  }
  if (offset.lengthSq() < 1e-12) offset.set(0, 1, 0);
  tip.copy(center).add(offset.setLength(radius));
  return true;
}

// Once a weapon is in hand, its joints move with the actor holding it: that is the root to update.
export function springs(model, parser, root = model) {
  const settings = parser?.json?.extras?.springs || [];
  const nodes = new Map();
  model.traverse(o => {
    const index = parser?.associations?.get(o)?.nodes;
    if (index !== undefined && !nodes.has(index)) nodes.set(index, o);
  });
  model.updateWorldMatrix(true, true);
  // Lengths are measured at this size. A model resized or raised later takes its cloth along.
  const born = model.getWorldScale(V()).x || 1;
  let grow = 1, base = 0;
  const depth = o => { let n = 0; while ((o = o.parent)) n++; return n; };
  const groups = settings.map(s => {
    const colliders = s.colliders?.map(c => ({...c, bone: nodes.get(c.node), local: new THREE.Matrix4().fromArray(c.matrix),
      matrix: new THREE.Matrix4(), inverse: new THREE.Matrix4(), scale: 1})) || [];
    const pick = list => (list || []).map(i => colliders[i]).filter(c => c?.bone);
    const bones = s.bones.map(b => {
      const bone = nodes.get(b.node);
      if (!bone?.parent) return null;
      // A bone points at its child, or between several; the last one has a short stub.
      const start = bone.getWorldPosition(V()), end = V();
      const children = bone.children.filter(c => !c.isMesh);
      if (!children.length) end.set(.1, 0, 0).applyQuaternion(bone.getWorldQuaternion(new THREE.Quaternion())).add(start);
      else {
        let reach = 0;
        for (const child of children) {
          child.getWorldPosition(moved);
          end.addScaledVector(moved, 1 / children.length);
          reach += moved.distanceTo(start) / children.length;
        }
        if (children.length > 1) end.sub(start).setLength(reach).add(start);
      }
      const length = end.distanceTo(start);
      if (length < 1e-5) return null;
      const axis = end.sub(start).applyQuaternion(bone.getWorldQuaternion(new THREE.Quaternion()).invert()).normalize();
      return {...b, bone, length, axis, pivot: nodes.get(b.pivot) || bone.parent, colliders: pick(b.colliders),
        initial: bone.quaternion.clone(), animated: bone.quaternion.clone(),
        before: new THREE.Quaternion(), now: new THREE.Quaternion(), tip: V(), last: V()};
    }).filter(Boolean).sort((a, b) => depth(a.bone) - depth(b.bone));
    const links = (s.links || []).map(l => ({...l, colliders: pick(l.colliders),
      a: bones.find(b => b.node === l.a), b: bones.find(b => b.node === l.b)})).filter(l => l.a && l.b);
    return {...s, bones, links, used: colliders.filter(c => c.bone), step: 1 / (s.rate || 30), spare: 0};
  }).filter(g => g.bones.length);
  if (!groups.length) return null;
  // Some motions carry the body far below where the model stands (a landing ends 1.5 m down), and the
  // floor is shown under its feet. Hair must be able to hang as low as the body goes.
  const sprung = new Set(groups.flatMap(g => g.bones.map(b => b.bone))), body = [];
  const loose = o => { for (; o; o = o.parent) if (sprung.has(o)) return true; return false; };
  root.traverse(o => { if (o.isBone && !loose(o)) body.push(o); });

  // Every tip goes back to where the motion alone would put it.
  function rewind(group) {
    root.updateWorldMatrix(true, true);
    for (const b of group.bones) {
      b.bone.parent.getWorldQuaternion(world).multiply(b.initial);
      b.tip.copy(b.axis).applyQuaternion(world).multiplyScalar(b.length * grow).add(b.bone.getWorldPosition(head));
      b.last.copy(b.tip);
      b.before.copy(b.now.identity());
    }
    group.spare = 0;
  }

  function touch(tip, from, length, radius, list) {
    let hit = false;
    for (const c of list) {
      if (c.width !== undefined) {
        // A panel stops what comes through it from its front.
        moved.copy(tip).applyMatrix4(c.inverse);
        const r = radius / c.scale;
        if (moved.z >= r || moved.z < -length / c.scale || Math.abs(moved.x) > c.width / 2 || Math.abs(moved.y) > c.height / 2) continue;
        moved.z = r;
        tip.copy(moved.applyMatrix4(c.matrix));
        hit = true;
        continue;
      }
      middle.set(0, 0, 0);
      // A capsule runs from its origin up its own Y axis.
      if (c.height) middle.y = Math.max(0, Math.min(c.height, moved.copy(tip).applyMatrix4(c.inverse).y));
      if (outside(tip, from, length, middle.applyMatrix4(c.matrix), c.radius * c.scale + radius)) hit = true;
    }
    return hit;
  }

  // Swing the vector towards the pivot's plane, then stop it at the limit.
  function limit(vector, range, stiffness, dt) {
    const rise = vector.dot(up);
    moved.copy(vector).addScaledVector(up, -rise);
    const size = moved.length();
    if (size < 1e-6) return;
    let angle = Math.asin(Math.max(-1, Math.min(1, moved.dot(side) / size))) / RADIANS;
    angle = Math.max(range[0], Math.min(range[1], angle * (1 - Math.min(1, stiffness * dt * dt)))) * RADIANS;
    vector.copy(up).multiplyScalar(rise).addScaledVector(side, Math.sin(angle) * size).addScaledVector(ahead, Math.cos(angle) * size);
  }

  function simulate(group) {
    const dt = group.step;
    for (const b of group.bones) b.bone.quaternion.copy(b.animated);
    root.updateMatrixWorld(true);
    for (const c of group.used) {
      c.matrix.multiplyMatrices(c.bone.matrixWorld, c.local);
      c.inverse.copy(c.matrix).invert();
      c.scale = c.matrix.getMaxScaleOnAxis();
    }
    let floor = base + (group.ground || 0) * grow;
    if (group.ground !== undefined) for (const o of body) floor = Math.min(floor, o.matrixWorld.elements[13]);
    for (const b of group.bones) {
      const {bone, tip, last} = b, length = b.length * grow, radius = b.radius * grow;
      head.setFromMatrixPosition(bone.matrixWorld);
      bone.parent.getWorldQuaternion(world).multiply(b.initial);
      aim.copy(b.axis).applyQuaternion(world).multiplyScalar(length).add(head);
      force.subVectors(aim, tip).multiplyScalar(b.stiffness);
      force.x += (b.force[0] + group.gravity[0]) * grow;
      force.y += (b.force[1] + group.gravity[1]) * grow;
      force.z += (b.force[2] + group.gravity[2]) * grow;
      force.multiplyScalar(.5 * dt * dt);
      moved.subVectors(tip, last).multiplyScalar(1 - b.drag);
      last.copy(tip);
      tip.add(force).add(moved).sub(head);
      if (tip.lengthSq() < 1e-6) tip.subVectors(aim, head);
      tip.setLength(length).add(head);

      let hit = false;
      if (group.ground !== undefined && tip.y < floor + radius) { tip.y = floor + radius; hit = true; }
      if (group.collide && !hit) hit = touch(tip, head, length, radius, b.colliders);
      if (group.limits && (b.y || b.z)) {
        const e = b.pivot.matrixWorld.elements;
        // Unity's X axis is mirrored in the model, so its "-right" is +X here.
        const x = force.set(e[0], e[1], e[2]).normalize();
        ahead.copy(x);
        tip.sub(head);
        const y = middle.set(-e[4], -e[5], -e[6]).normalize(), z = aim.set(-e[8], -e[9], -e[10]).normalize();
        if (b.y) { side.copy(y); up.copy(z); limit(tip, b.y, b.angular, dt); }
        if (b.z) { side.copy(z); up.copy(y); limit(tip, b.z, b.angular, dt); }
        tip.add(head);
      }
      // No bounce and full friction. Taken after the limits, or the two push a resting tip back and forth.
      if (hit) last.copy(tip);
      // Aim the bone from its rest direction to the tip, and keep part of that as a turn away from the motion.
      // Opposite the motion that turn could go either way round, so it swings across instead of snapping.
      aim.subVectors(tip, head).applyQuaternion(world.invert()).normalize();
      b.before.copy(b.now);
      blend.copy(b.animated).invert().multiply(b.initial).multiply(turn.setFromUnitVectors(b.axis, aim));
      // The game blends from the pose the bone already has. A motion that keys the bone gives it a new
      // pose each frame, so the swing stays partial; almost none do, and there each step closes part of
      // what is left until the bone lies where its tip is, clear of the body.
      if (b.keyed > 0) { b.keyed -= dt; turn.identity(); } else turn.copy(b.now);
      b.now.rotateTowards(turn.slerp(blend, group.ratio), FASTEST * dt);
      bone.quaternion.copy(b.animated).multiply(b.now);
      bone.updateMatrixWorld(true);
    }
    // Neighbouring strips of a skirt keep the cloth between them off the legs.
    for (const {a, b, radius, colliders} of group.links) {
      force.addVectors(a.tip, b.tip).multiplyScalar(.5);
      ahead.copy(force);
      a.bone.getWorldPosition(head).add(b.bone.getWorldPosition(side)).multiplyScalar(.5);
      if (group.collide && touch(force, head, head.distanceTo(force), radius * grow, colliders)) {
        force.sub(ahead).multiplyScalar(.25); // ease out over a few steps, without overshooting
        a.tip.add(force); a.last.add(force);
        b.tip.add(force); b.last.add(force);
      }
    }
  }

  let shown = false, given = false, fresh = 1;
  return {
    // The mixer only writes a bone when its motion changes it. Give each bone
    // back its own pose before the mixer runs, or the two add up.
    restore() {
      if (!shown) return;
      shown = false;
      given = true;
      for (const {bones} of groups) for (const b of bones) b.bone.quaternion.copy(b.animated);
    },
    // After a cut to another pose, start from cloth that has had this many seconds to come to rest.
    settle(seconds = 1) { fresh = seconds; },
    apply(delta) {
      root.updateWorldMatrix(true, false);
      grow = root.getWorldScale(moved).x / born;
      base = root.parent?.matrixWorld.elements[13] || 0;
      // Two groups can share a bone, so note every pose before moving any.
      for (const {bones} of groups) for (const b of bones) {
        if (given && !b.animated.equals(b.bone.quaternion)) b.keyed = .5; // the motion moved it; a held key may repeat
        b.animated.copy(b.bone.quaternion);
      }
      for (const group of groups) {
        let steps;
        if (fresh) { rewind(group); steps = Math.round(fresh / group.step); }
        else {
          group.spare += Math.min(delta, .15);
          steps = Math.floor(group.spare / group.step + 1e-6);
          group.spare = Math.max(0, group.spare - steps * group.step);
        }
        while (steps-- > 0) simulate(group);
        // The game steps at 30 Hz. Glide between steps on a faster display.
        const between = fresh ? 1 : group.spare / group.step;
        if (fresh) for (const b of group.bones) b.before.copy(b.now);
        for (const b of group.bones) {
          b.bone.quaternion.copy(b.animated).multiply(blend.copy(b.before).slerp(b.now, between));
        }
      }
      fresh = 0;
      given = false;
      shown = true;
    }
  };
}
