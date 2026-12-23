// High detail for the 3D viewer: more drawn pixels, the sets' full-size textures (scenery.js)
// and a sharper enlargement of any texture seen closer than its own size.
import * as THREE from "three";

// Catmull-Rom instead of the usual straight blend between texels, only where a texel covers
// more than a pixel. The four corner reads barely count, so they are left out.
export const sharperTexture = `
  uniform bool fine;
  vec4 sharperTexture(sampler2D image, vec2 at) {
    vec2 size = vec2(textureSize(image,0)), spot = at * size;
    float span = max(length(dFdx(spot)),length(dFdy(spot)));
    vec4 plain = texture2D(image,at);
    if (!fine || span >= .8) return plain;
    vec2 base = floor(spot - .5) + .5, f = spot - base;
    vec2 w0 = f*(-.5 + f*(1. - .5*f)), w2 = f*(.5 + f*(2. - 1.5*f)), w3 = f*f*(.5*f - .5);
    vec2 middle = 1. - w0 - w3, p1 = (base + w2/middle) / size;
    vec2 p0 = (base - 1.) / size, p2 = (base + 2.) / size;
    vec4 sharp = textureLod(image,p1,0.) * middle.x*middle.y
      + textureLod(image,vec2(p1.x,p0.y),0.) * middle.x*w0.y + textureLod(image,vec2(p1.x,p2.y),0.) * middle.x*w3.y
      + textureLod(image,vec2(p0.x,p1.y),0.) * w0.x*middle.y + textureLod(image,vec2(p2.x,p1.y),0.) * w3.x*middle.y;
    sharp /= middle.x + middle.y - middle.x*middle.y;
    return mix(clamp(sharp,0.,1.),plain,smoothstep(.5,.8,span));
  }`;

// The most pixels High detail draws, whatever the window: about a 4K screen and a half.
const LARGEST = 12e6;

// On unless the player turned it off. A cookie keeps that past this session, whichever port the Archive opens on.
const choice = {
  read: () => !/(?:^|;\s*)archive_detail=standard(?:;|$)/.test(document.cookie),
  write: on => { document.cookie = "archive_detail=" + (on ? "high" : "standard") + "; Path=/; SameSite=Strict; Max-Age=31536000"; }
};

export function detail(renderer) {
  const fine = {value:choice.read()}, most = renderer.capabilities.getMaxAnisotropy();
  const seen = new WeakSet();
  function filter(texture, usual = 1) {
    const wanted = fine.value ? most : Math.min(usual,most);
    if (!texture || texture.anisotropy === wanted) return;
    texture.anisotropy = wanted;
    if (texture.image) texture.needsUpdate = true;
  }
  return {
    fine, filter,
    get high() { return fine.value; },
    set high(on) { fine.value = on; choice.write(on); },
    // Pixels drawn for each CSS pixel of a stage this size.
    ratio(width, height) {
      const usual = Math.min(devicePixelRatio,2);
      if (!fine.value) return usual;
      return Math.max(usual,Math.min(3,2*devicePixelRatio,Math.sqrt(LARGEST/(width*height))));
    },
    // A figure's or weapon's materials take the sharper sampling; the switch then needs no new shaders.
    refine(object) {
      object?.traverse(o => {
        for (const material of [o.material].flat()) {
          if (!material?.map) continue;
          filter(material.map);
          if (seen.has(material)) continue;
          seen.add(material);
          material.onBeforeCompile = shader => {
            shader.uniforms.fine = fine;
            shader.fragmentShader = shader.fragmentShader.replace("#include <common>","#include <common>\n" + sharperTexture)
              .replace("#include <map_fragment>",THREE.ShaderChunk.map_fragment.replace("texture2D( map, vMapUv )","sharperTexture( map, vMapUv )"));
          };
          material.customProgramCacheKey = () => "sharper";
          material.needsUpdate = true;
        }
      });
    }
  };
}
