import * as THREE from "three";

// At the start of a battle move, frame its reach as well as its starting
// pose. Work on a small copy of the joint hierarchy so measuring a jump
// never seeks the real mixer, changes a face pose or advances a paused clip.
const volumes = new WeakMap();
function bounds(mesh) {
  if (volumes.has(mesh)) return volumes.get(mesh);
  const {position, skinIndex, skinWeight} = mesh.geometry.attributes;
  const parts = new Map(), p = new THREE.Vector3();
  for (let i = 0; i < position.count; i++) {
    p.fromBufferAttribute(position, i);
    let joint = mesh;
    if (mesh.isSkinnedMesh) {
      // Use the joint with the most influence. Small weights on a distant
      // joint would otherwise stretch the shot far beyond the model.
      let k = 0;
      for (let j = 1; j < 4; j++) {
        if (skinWeight.getComponent(i,j) > skinWeight.getComponent(i,k)) k = j;
      }
      const index = skinIndex.getComponent(i,k);
      joint = mesh.skeleton.bones[index];
      p.applyMatrix4(mesh.bindMatrix).applyMatrix4(mesh.skeleton.boneInverses[index]);
    }
    if (!parts.has(joint)) parts.set(joint, new THREE.Box3());
    parts.get(joint).expandByPoint(p);
  }
  volumes.set(mesh,parts);
  return parts;
}

export function battleFrame(actor, clip) {
  const nodes = new Map(), byName = new Map(), corners = [];
  function copy(node) {
    if (!nodes.has(node)) {
      const joint = new THREE.Object3D();
      joint.position.copy(node.position);
      joint.quaternion.copy(node.quaternion);
      joint.scale.copy(node.scale);
      nodes.set(node,joint);
      byName.set(node.name,joint);
      if (node !== actor) copy(node.parent).add(joint);
    }
    return nodes.get(node);
  }
  const root = copy(actor);
  actor.traverseVisible(o => {
    if (!o.isMesh) return;
    for (const [joint, box] of bounds(o)) {
      const bone = copy(joint), {min, max} = box;
      for (let i = 0; i < 8; i++) {
        const point = new THREE.Vector3(i & 1 ? min.x : max.x, i & 2 ? min.y : max.y, i & 4 ? min.z : max.z);
        corners.push({bone,point});
      }
    }
  });
  if (!corners.length) return;
  const tracks = [];
  for (const track of clip.tracks) {
    const [name, property] = track.name.split(".");
    const target = byName.get(name)?.[property];
    if (target?.fromArray) tracks.push({target, curve:track.createInterpolant()});
  }
  const steps = Math.min(72, Math.max(12, Math.ceil(clip.duration * 20)));
  const points = new Float32Array((steps + 1) * corners.length * 3);
  const box = new THREE.Box3(), p = new THREE.Vector3();
  let offset = 0;
  for (let i = 0; i <= steps; i++) {
    const time = clip.duration * i / steps;
    for (const {target,curve} of tracks) target.fromArray(curve.evaluate(time));
    root.updateMatrixWorld(true);
    for (const {bone,point} of corners) {
      p.copy(point).applyMatrix4(bone.matrixWorld);
      box.expandByPoint(p);
      p.toArray(points,offset);
      offset += 3;
    }
  }
  const center = box.getCenter(new THREE.Vector3());
  if (!Number.isFinite(center.length())) return;
  return {
    box,
    // Fit every sample at the default camera elevation for any orbit yaw.
    // A long horizontal spear on a wide screen need not shrink the actor to
    // the diameter of a sphere enclosing every pose of the entire move.
    distance(camera, pitch) {
      const cot = 1 / Math.tan(THREE.MathUtils.degToRad(camera.fov/2));
      const sin = Math.sin(pitch), cos = Math.cos(pitch);
      const horizontal = Math.hypot(cos, cot / camera.aspect);
      let range = 0;
      for (let i = 0; i < points.length; i += 3) {
        const x = points[i]-center.x, y = points[i+1]-center.y, z = points[i+2]-center.z;
        const radius = Math.sqrt(x*x + z*z);
        const height = y*cos - radius*sin;
        range = Math.max(range, radius*horizontal + y*sin, radius*cos + y*sin + Math.abs(height)*cot);
      }
      return range * 1.09;
    }
  };
}
