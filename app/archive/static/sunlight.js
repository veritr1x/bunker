// What the set's sun reaches, and what its shiny surfaces mirror. The sun and the set stand still, so its
// shadows are drawn once when the set opens: finely around the figure, coarsely for the rest.
import * as THREE from "three";

export const sunnyPlaces = `
  uniform highp sampler2DShadow shadeNear, shadeFar;
  uniform mat4 toNear, toFar;
  uniform float shadeSide;
  float sunny(highp sampler2DShadow map, vec3 p, float size) {
    vec2 e = vec2(.75,-.75) / size;
    return (texture(map,vec3(p.xy+e.xx,p.z)) + texture(map,vec3(p.xy+e.xy,p.z)) + texture(map,vec3(p.xy+e.yx,p.z)) + texture(map,vec3(p.xy+e.yy,p.z))) * .25;
  }
  float sunReaches(vec3 p) {
    vec3 a = (toNear * vec4(p,1.)).xyz, b = (toFar * vec4(p,1.)).xyz;
    vec3 da = abs(a-.5), db = abs(b-.5);
    float wide = max(db.x,max(db.y,db.z)) < .49 ? sunny(shadeFar,b,shadeSide) : 1.;
    float edge = max(da.x,max(da.y,da.z));
    return edge < .49 ? mix(sunny(shadeNear,a,shadeSide),wide,smoothstep(.44,.49,edge)) : wide;
  }`;

const NEAR = 14, FAR = 110, DEEP = 260;

// meshes: the set's own, in its own space; from: the direction the light comes from; centre: where the figure stands.
export function sunShadows(renderer, meshes, from, centre, side) {
  const scene = new THREE.Scene(), made = new Set(), plain = new Map();
  scene.matrixWorldAutoUpdate = false;
  const caster = look => {
    const u = look.uniforms, cut = look.defines.HAS_COLOUR && u.cut.value > 0;
    const key = cut ? look.uuid : "solid";
    if (!plain.has(key)) {
      const material = new THREE.ShaderMaterial({side:THREE.DoubleSide, colorWrite:false, polygonOffset:true, polygonOffsetFactor:1.8, polygonOffsetUnits:3,
        uniforms:cut ? {albedo:u.albedo, cut:u.cut, basePlace:u.basePlace, baseTint:u.baseTint} : {},
        vertexShader:cut ? `
          uniform vec4 basePlace;
          varying vec2 st;
          void main() {
            vec2 p = vec2(uv.x,1.-uv.y)*basePlace.xy + basePlace.zw;
            st = vec2(p.x,1.-p.y);
            gl_Position = projectionMatrix * viewMatrix * vec4(position,1.);
          }` : "void main() { gl_Position = projectionMatrix * viewMatrix * vec4(position,1.); }",
        fragmentShader:cut ? `
          uniform sampler2D albedo; uniform float cut; uniform vec4 baseTint; varying vec2 st;
          void main() { if (min(texture2D(albedo,st).a*1.0666667,1.)*baseTint.a < cut) discard; gl_FragColor = vec4(1.); }` : "void main() { gl_FragColor = vec4(1.); }"});
      made.add(material);
      plain.set(key,material);
    }
    return plain.get(key);
  };
  for (const mesh of meshes) {
    const count = mesh.geometry.userData.casting ?? Infinity;
    if (!count || mesh.material.transparent) continue;
    const shape = new THREE.BufferGeometry();
    shape.setIndex(mesh.geometry.index);
    shape.setAttribute("position",mesh.geometry.attributes.position);
    if (mesh.geometry.attributes.uv) shape.setAttribute("uv",mesh.geometry.attributes.uv);
    shape.boundingSphere = mesh.geometry.boundingSphere;
    shape.setDrawRange(0,count);
    scene.add(new THREE.Mesh(shape,caster(mesh.material)));
  }
  const old = renderer.getRenderTarget(), out = {};
  const turn = new THREE.Matrix4().set(.5,0,0,.5, 0,.5,0,.5, 0,0,.5,.5, 0,0,0,1);
  const shadows = renderer.shadowMap.autoUpdate;
  renderer.shadowMap.autoUpdate = false;
  for (const [name,reach] of [["Near",NEAR],["Far",FAR]]) {
    const lens = new THREE.OrthographicCamera(-reach,reach,reach,-reach,0,DEEP*2);
    lens.position.copy(centre).addScaledVector(from,DEEP);
    lens.up.set(0,Math.abs(from.y) > .95 ? 0 : 1,Math.abs(from.y) > .95 ? 1 : 0);
    lens.lookAt(centre);
    lens.updateMatrixWorld();
    const depthTexture = new THREE.DepthTexture(side,side,THREE.UnsignedIntType);
    depthTexture.compareFunction = THREE.LessEqualCompare;
    depthTexture.minFilter = depthTexture.magFilter = THREE.LinearFilter;
    const target = new THREE.WebGLRenderTarget(side,side,{depthTexture});
    renderer.setRenderTarget(target);
    renderer.clear();
    renderer.render(scene,lens);
    out["shade"+name] = target;
    out["to"+name] = turn.clone().multiply(lens.projectionMatrix).multiply(lens.matrixWorldInverse);
  }
  renderer.setRenderTarget(old);
  renderer.shadowMap.autoUpdate = shadows;
  made.forEach(m => m.dispose());
  // Frees what was sent for this alone. Pieces that come into view later are sent again.
  scene.children.forEach(mesh => mesh.geometry.dispose());
  return out;
}

export const mirrored = `
  uniform samplerCube around;
  uniform vec2 aroundLevels;
  uniform float aroundPower;
  // How the game's shader softens what a surface mirrors by its roughness.
  vec3 mirror(vec3 d, float rough) {
    float level = rough*(1.7-.7*rough)*6. - aroundLevels.x;
    return textureLod(around,vec3(-d.x,d.yz),clamp(level,0.,aroundLevels.y)).rgb * aroundPower;
  }`;

// The baked surroundings of the place, with the blurred copies Unity made for rough surfaces.
export async function surroundings(parser, list = [], at) {
  let best = null, nearest = Infinity;
  for (const probe of list) {
    const off = Math.max(...["x","y","z"].map((axis,i) => Math.abs(at[axis]-probe.centre[i]) - probe.size[i]/2));
    // Inside a box the smaller one is the closer description.
    const rank = off > 0 ? 1e6 + off : Math.max(...probe.size) - probe.importance*1e3;
    if (rank < nearest) { nearest = rank; best = probe; }
  }
  if (!best) return null;
  const data = new Uint8Array(await parser.getDependency("bufferView",best.view)), levels = [];
  let from = 0;
  for (let mip=0;mip<best.mips;mip++) {
    const side = Math.max(1,best.side >> mip), size = side*side*4, faces = [];
    for (let face=0;face<6;face++, from += size) faces.push(new THREE.DataTexture(data.slice(from,from+size),side,side));
    levels.push(faces);
  }
  const box = new THREE.CubeTexture(levels[0]);
  box.format = THREE.RGBAFormat;
  box.colorSpace = THREE.SRGBColorSpace;
  box.mipmaps = levels.slice(1).map(image => ({image}));
  box.minFilter = THREE.LinearMipmapLinearFilter;
  box.magFilter = THREE.LinearFilter;
  box.generateMipmaps = false;
  box.flipY = false;
  box.needsUpdate = true;
  return {box, levels:new THREE.Vector2(best.skipped,best.mips-1), power:best.gain*best.power};
}
