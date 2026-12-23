// The last step of the game's own picture (Unity's Post Processing Stack v2): the set is drawn in more
// light than a screen can show, bright things glow, the edges darken, and one table turns light into the
// final colours. Each place in a set has its own profile (stage_light.go), in Unity's own numbers.
import * as THREE from "three";

const mul = (m,v) => [0,3,6].map(i => m[i]*v[0] + m[i+1]*v[1] + m[i+2]*v[2]);
const dot = (a,b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const mix = (a,b,t) => a + (b-a)*t;
const clamp = (v,low=0,high=1) => Math.min(high,Math.max(low,v));
const luminance = [.2126729,.7151522,.0721750];

export const toLinear = v => v <= .04045 ? v/12.92 : v < 1 ? ((v+.055)/1.055)**2.4 : v**2.2;
const toScreen = v => v <= .0031308 ? v*12.92 : 1.055*v**(1/2.4) - .055;

// Unity's custom tone curve: a straight middle with a bent toe and shoulder (John Hable, "Filmic Worlds").
function toneCurve(c) {
  const power = (x,p) => Math.max(0,x)**p, gamma = Math.max(1e-5,c.toneCurveGamma);
  const toeLength = clamp(c.toneCurveToeLength)**2.2, toeStrength = clamp(c.toneCurveToeStrength), angle = clamp(c.toneCurveShoulderAngle);
  const shoulderStrength = clamp(c.toneCurveShoulderStrength,1e-5,1-1e-5), shoulderLength = Math.max(0,c.toneCurveShoulderLength);
  let x0 = toeLength/2, y0 = (1-toeStrength)*x0;
  const left = 1-y0, across = (1-shoulderStrength)*left;
  let x1 = x0+across, y1 = y0+across;
  const white = x0 + left + 2**shoulderLength - 1;
  const overX = 2*angle*shoulderLength;
  let overY = .5*angle*shoulderLength;
  x0 /= white; x1 /= white;
  const slope = x1-x0 ? (y1-y0)/(x1-x0) : 1, start = y0 - x0*slope;
  const steep = x => gamma*slope*power(slope*x+start,gamma-1), toeSlope = steep(x0), shoulderSlope = steep(x1);
  y0 = Math.max(1e-5,power(y0,gamma)); y1 = Math.max(1e-5,power(y1,gamma));
  overY = (1+overY)**gamma - 1;
  const bend = (x,y,m) => { const b = m*x/y; return {log:Math.log(y) - b*Math.log(x), b}; };
  const parts = [
    {...x0 > 0 ? bend(x0,y0,toeSlope) : {log:0,b:1}, x:0, y:0, side:1},
    {log:gamma*Math.log(slope), b:gamma, x:-start/slope, y:0, side:1},
    {...bend(1+overX-x1,1+overY-y1,shoulderSlope), x:1+overX, y:1+overY, side:-1}];
  const at = ({log,b,x,y,side},v) => {
    const d = (v-x)*side;
    return (d > 0 ? Math.exp(log + b*Math.log(d)) : 0)*side + y;
  };
  const top = at(parts[2],1);
  return v => { const n = v/white; return at(parts[n < x0 ? 0 : n < x1 ? 1 : 2],n)/top; };
}

const toAces = [.4397010,.3829780,.1773350,.0897923,.8134230,.0967616,.0175440,.1115440,.8707040];
const acesToCg = [1.4514393161,-.2365107469,-.2149285693,-.0765537734,1.1762296998,-.0996759264,.0083161484,-.0060324498,.9977163014];
const cgToAces = [.6954522414,.1406786965,.1638690622,.0447945634,.8596711185,.0955343182,-.0055258826,.0040252103,1.0015006723];
const cgToXyz = [.6624541811,.1340042065,.1561876870,.2722287168,.6740817658,.0536895174,-.0055746495,.0040607335,1.0103391003];
const d60ToD65 = [.987224,-.00611327,.0159533,-.00759836,1.00186,.00533002,.00307257,-.00509595,1.08168];
const xyzToScreen = [3.2409699419,-1.5373831776,-.4986107603,-.9692436363,1.8759675015,.0415550574,.0556300797,-.2039769589,1.0569715142];
const cgLight = [.272229,.674082,.0536895];
// Unity's quick version of the ACES film curve.
function film(aces) {
  const high = Math.max(...aces), low = Math.min(...aces), [r,g,b] = aces;
  const saturation = (Math.max(high,1e-4) - Math.max(low,1e-4)) / Math.max(high,1e-2);
  const chroma = Math.sqrt(Math.max(0,b*(b-g) + g*(g-r) + r*(r-b))), brightness = (b+g+r + 1.75*chroma)/3;
  const s = (saturation-.4)/.2, t = Math.max(0,1-Math.abs(s/2)), shaped = (1 + Math.sign(s)*(1-t*t))/2, gain = .05*shaped, middle = .08;
  const added = brightness <= 2/3*middle ? gain : brightness >= 2*middle ? 0 : gain*(middle/brightness - .5);
  const lit = aces.map(v => v*(1+added));
  let hue = lit[0] === lit[1] && lit[1] === lit[2] ? 0 : Math.atan2(Math.sqrt(3)*(lit[1]-lit[2]),2*lit[0]-lit[1]-lit[2])*180/Math.PI;
  const near = clamp(1-Math.abs(2*hue/135)), weight = (near*near*(3-2*near))**2;
  lit[0] += weight*saturation*(.03-lit[0])*(1-.82);
  let c = mul(acesToCg,lit).map(v => Math.max(0,v));
  const grey = dot(c,cgLight);
  c = c.map(v => mix(grey,v,.96)).map(v => v*(278.5085*v+10.7772) / (v*(293.6045*v+88.7122)+80.6889));
  const light = Math.max(dot(c,cgLight),1e-6);
  c = c.map(v => v*light**(.9811-1));
  const dim = dot(c,cgLight);
  return mul(xyzToScreen,mul(d60ToD65,mul(cgToXyz,c.map(v => mix(dim,v,.93))))).map(v => clamp(v));
}

const usual = {tonemapper:0, toneCurveToeStrength:0, toneCurveToeLength:.5, toneCurveShoulderStrength:0, toneCurveShoulderLength:.5,
  toneCurveShoulderAngle:0, toneCurveGamma:1, temperature:0, tint:0, colorFilter:[1,1,1], hueShift:0, saturation:0, postExposure:0, contrast:0,
  mixerRedOutRedIn:100, mixerRedOutGreenIn:0, mixerRedOutBlueIn:0, mixerGreenOutRedIn:0, mixerGreenOutGreenIn:100, mixerGreenOutBlueIn:0,
  mixerBlueOutRedIn:0, mixerBlueOutGreenIn:0, mixerBlueOutBlueIn:100, lift:[1,1,1,0], gamma:[1,1,1,0], gain:[1,1,1,0]};

// The steps between light and screen, in the order Unity takes them.
export function grader(settings = {}) {
  const c = {...usual,...settings}, curve = c.tonemapper === 3 ? toneCurve(c) : null, aces = c.tonemapper === 2;
  const warm = c.temperature/60, x = .31271 - warm*(warm < 0 ? .1 : .05), y = 2.87*x - 3*x*x - .27509507 + c.tint/60*.05;
  const cone = mul([.7328,.4296,-.1624,-.7036,1.6975,.0061,.0030,.0136,.9834],[x/y,1,(1-x-y)/y]);
  const balance = [.949237/cone[0],1.03542/cone[1],1.08728/cone[2]];
  const filter = c.colorFilter.slice(0,3).map(toLinear);
  const channel = to => ["Red","Green","Blue"].map(from => c[`mixer${to}Out${from}In`]/100), mixer = [...channel("Red"),...channel("Green"),...channel("Blue")];
  // Unity takes only part of what its colour wheels say: a fifth for the shadows, four fifths for the rest.
  const wheel = v => { const grey = dot(v,[.2126,.7152,.0722]); return [0,1,2].map(i => v[i]-grey); };
  const part = (v,share) => v.map(x => x*share), low = part(c.lift,.2), middle = part(c.gamma,.8), high = part(c.gain,.8);
  const lift = wheel(low).map(v => v+low[3]), gain = wheel(high).map(v => v+high[3]+1);
  const gamma = wheel(middle).map(v => 1/Math.max(v+middle[3]+1,1e-3));
  const contrast = 1+c.contrast/100, saturation = 1+c.saturation/100, colour = new THREE.Color(), hsl = {};
  const toLog = v => .244161*Math.log10(5.555556*Math.max(v,0)+.047996)+.386036, fromLog = v => (10**((v-.386036)/.244161)-.047996)/5.555556;
  return rgb => {
    if (contrast !== 1) rgb = rgb.map(v => fromLog((toLog(v)-.4135884)*contrast+.4135884));
    if (aces) rgb = mul(acesToCg,mul(toAces,rgb));
    if (c.temperature || c.tint) {
      const lms = mul([.390405,.549941,.00892632,.0708416,.963172,.00135775,.0231082,.128021,.936245],rgb).map((v,i) => v*balance[i]);
      rgb = mul([2.85847,-1.62879,-.0248910,-.210182,1.15820,.000324281,-.0418120,-.118169,1.06867],lms);
    }
    rgb = mul(mixer,rgb.map((v,i) => v*filter[i])).map((v,i) => {
      v = v*gain[i]+lift[i];
      return Math.max(0,Math.sign(v)*Math.abs(v)**gamma[i]);
    });
    if (c.hueShift) {
      const most = Math.max(...rgb,1e-6);
      colour.setRGB(...rgb.map(v => v/most)).getHSL(hsl);
      colour.setHSL((hsl.h+c.hueShift/360+1)%1,hsl.s,hsl.l);
      rgb = [colour.r,colour.g,colour.b].map(v => v*most);
    }
    const grey = dot(rgb,luminance);
    rgb = rgb.map(v => grey+saturation*(v-grey));
    if (aces) return film(mul(cgToAces,rgb));
    return rgb.map(v => clamp(curve ? curve(Math.max(0,v)) : v));
  };
}

const side = 33;
function table(settings) {
  const grade = grader(settings), data = new Uint16Array(side**3*4), half = THREE.DataUtils.toHalfFloat;
  const light = Array.from({length:side},(_,i) => Math.max(0,(10**((i/(side-1)-.386036)/.244161)-.047996)/5.555556));
  let at = 0;
  for (let b=0;b<side;b++) for (let g=0;g<side;g++) for (let r=0;r<side;r++) {
    for (const v of grade([light[r],light[g],light[b]])) data[at++] = half(toScreen(clamp(v)));
    data[at++] = half(1);
  }
  const out = new THREE.Data3DTexture(data,side,side,side);
  out.format = THREE.RGBAFormat;
  out.type = THREE.HalfFloatType;
  out.minFilter = out.magFilter = THREE.LinearFilter;
  out.needsUpdate = true;
  return out;
}

const flat = `
  varying vec2 at;
  void main() { at = uv; gl_Position = vec4(position.xy,0.,1.); }`;
// Smoke and sparks are drawn apart from the solid things, at half size, and laid over them here.
const reading = `
  uniform sampler2D view, air;
  uniform bool hasAir;
  vec3 seen(vec2 p) {
    vec3 c = clamp(texture2D(view,p).rgb,0.,6e4);
    if (hasAir) { vec4 a = texture2D(air,p); c = c*(1.-clamp(a.a,0.,1.)) + clamp(a.rgb,0.,6e4); }
    return c;
  }`;

export function gradedView(renderer) {
  const lens = new THREE.OrthographicCamera(-1,1,1,-1,0,1), sheet = new THREE.Mesh(new THREE.PlaneGeometry(2,2)), page = new THREE.Scene();
  sheet.frustumCulled = false;
  page.add(sheet);
  const pass = (uniforms,fragmentShader,extra) => new THREE.ShaderMaterial({uniforms,fragmentShader,vertexShader:flat,depthTest:false,depthWrite:false,...extra});
  const box = `
    uniform vec2 texel;
    vec3 around(sampler2D image, vec2 p, float reach) {
      vec4 d = texel.xyxy * vec4(-reach,-reach,reach,reach);
      return (texture2D(image,p+d.xy).rgb + texture2D(image,p+d.zy).rgb + texture2D(image,p+d.xw).rgb + texture2D(image,p+d.zw).rgb) * .25;
    }`;
  const first = pass({view:{value:null},air:{value:null},hasAir:{value:false},texel:{value:new THREE.Vector2()},threshold:{value:new THREE.Vector4()},most:{value:65472}},`
    ${reading}
    uniform vec2 texel;
    uniform vec4 threshold;
    uniform float most;
    varying vec2 at;
    void main() {
      vec4 d = texel.xyxy * vec4(-1.,-1.,1.,1.);
      vec3 c = min((seen(at+d.xy)+seen(at+d.zy)+seen(at+d.xw)+seen(at+d.zw))*.25,vec3(most));
      float bright = max(c.r,max(c.g,c.b)), soft = clamp(bright-threshold.y,0.,threshold.z);
      gl_FragColor = vec4(c * max(threshold.w*soft*soft,bright-threshold.x) / max(bright,1e-4),1.);
    }`);
  const shrink = pass({image:{value:null},texel:{value:new THREE.Vector2()}},`
    uniform sampler2D image; varying vec2 at; ${box}
    void main() { gl_FragColor = vec4(around(image,at,1.),1.); }`);
  const spread = pass({image:{value:null},wide:{value:null},texel:{value:new THREE.Vector2()},reach:{value:1}},`
    uniform sampler2D image, wide; uniform float reach; varying vec2 at; ${box}
    void main() { gl_FragColor = vec4(texture2D(image,at).rgb + around(wide,at,reach*.5),1.); }`);
  const last = pass({view:{value:null},air:{value:null},hasAir:{value:false},texel:{value:new THREE.Vector2()},glow:{value:null},glowTint:{value:new THREE.Vector3()},reach:{value:1},
                     edge:{value:new THREE.Vector4()},edgeColour:{value:new THREE.Color(0)},power:{value:1},table:{value:null}},`
    precision highp sampler3D;
    ${reading}
    ${box}
    uniform sampler2D glow;
    uniform sampler3D table;
    uniform vec3 glowTint, edgeColour;
    uniform vec4 edge;
    uniform float reach, power;
    varying vec2 at;
    void main() {
      vec3 c = seen(at) + around(glow,at,reach*.5) * glowTint;
      vec2 d = abs(at-.5) * edge.x * vec2(edge.w,1.);
      d = pow(clamp(d,0.,1.),vec2(edge.z));
      c *= mix(edgeColour,vec3(1.),pow(clamp(1.-dot(d,d),0.,1.),edge.y));
      vec3 place = clamp(.244161*log2(5.555556*c*power+.047996)*.30103+.386036,0.,1.);
      c = texture(table,place*${((side-1)/side).toFixed(8)}+${(.5/side).toFixed(8)}).rgb;
      float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715)))) - .5;
      gl_FragColor = vec4(c + grain/255.,1.);
    }`);
  let whole, air, look, down = [], up = [];
  const picture = (w,h,options) => {
    const target = new THREE.WebGLRenderTarget(w,h,{type:THREE.HalfFloatType,depthBuffer:false,...options});
    target.texture.generateMipmaps = false;
    return target;
  };
  function run(material,target) {
    sheet.material = material;
    renderer.setRenderTarget(target);
    renderer.render(page,lens);
  }
  function drop() {
    [whole,air,...down,...up].forEach(t => t?.dispose());
    whole?.depthTexture?.dispose();
    whole = air = null; down = []; up = [];
  }
  function shape(w,h,samples,diffusion,sharp) {
    if (whole?.width === w && whole.height === h && whole.samples === samples && whole.diffusion === diffusion && whole.sharp === sharp) return;
    drop();
    const depthTexture = new THREE.DepthTexture(w,h,THREE.UnsignedIntType);
    whole = picture(w,h,{samples,depthBuffer:true,depthTexture});
    whole.diffusion = diffusion;
    whole.sharp = sharp;
    air = sharp ? picture(w,h) : picture(Math.max(1,w>>1),Math.max(1,h>>1));
    // The glow reaches as far as in the game whatever the pixels drawn: it starts from at most 960 across.
    let tw = w>>1, th = h>>1;
    while (Math.max(tw,th) > 1000) { tw >>= 1; th >>= 1; }
    const levels = Math.log2(Math.max(tw,th)) + Math.min(diffusion,10) - 10, count = clamp(Math.floor(levels),1,16);
    whole.reach = .5 + levels - Math.floor(levels);
    for (let i=0;i<count && tw && th;i++, tw >>= 1, th >>= 1) {
      down.push(picture(tw,th));
      if (i < count-1) up.push(picture(tw,th));
    }
    up.length = Math.max(0,down.length-1);
  }
  const profile = settings => {
    const bloom = settings.bloom || {}, edge = settings.vignette || {}, colour = settings.colour || {};
    const threshold = toLinear(bloom.threshold ?? 1), knee = threshold*(bloom.softKnee ?? .5) + 1e-5, amount = settings.bloom ? 2**((bloom.intensity ?? 0)/10)-1 : 0;
    const round = edge.roundness ?? 1;
    return {table:table(colour), power:2**(colour.postExposure ?? 0), diffusion:bloom.diffusion ?? 7, most:toLinear(Math.min(bloom.clamp ?? 65472,1e3)),
      threshold:[threshold,threshold-knee,knee*2,.25/knee], glow:(bloom.color || [1,1,1]).slice(0,3).map(v => toLinear(v)*amount),
      edge:[(settings.vignette ? edge.intensity ?? 0 : 0)*3,(edge.smoothness ?? .2)*5,(1-round)*6+round], edgeColour:(edge.color || [0,0,0]).slice(0,3).map(toLinear)};
  };
  return {
    // Particles are on their own layer, so that they can be drawn after everything solid.
    layer:3,
    get depth() { return whole?.depthTexture; },
    use(settings) { look?.table.dispose(); look = settings ? profile(settings) : null; if (!look) drop(); },
    look:profile, with(other,draw) { const own = look; look = other; try { draw(); } finally { look = own; } },
    get ready() { return !!look; },
    render(scene,camera,{particles,sharp = false,target = null,samples = 4,size:part = 1,prepare} = {}) {
      const size = target || renderer.getDrawingBufferSize(new THREE.Vector2()), w = target ? target.width : Math.ceil(size.x*part), h = target ? target.height : Math.ceil(size.y*part);
      const old = renderer.getRenderTarget(), background = scene.background, shadows = renderer.shadowMap.autoUpdate;
      shape(w,h,samples,look.diffusion,!!particles && sharp);
      renderer.setRenderTarget(whole);
      renderer.render(scene,camera);
      const airy = !!particles;
      if (airy) {
        prepare?.(whole.depthTexture,air,whole.texture);
        scene.background = null;
        renderer.shadowMap.autoUpdate = false;
        camera.layers.set(this.layer);
        renderer.setRenderTarget(air);
        const alpha = renderer.getClearAlpha();
        renderer.setClearAlpha(0);
        renderer.clear();
        renderer.render(scene,camera);
        renderer.setClearAlpha(alpha);
        camera.layers.set(0);
        renderer.shadowMap.autoUpdate = shadows;
        scene.background = background;
      }
      const u = first.uniforms;
      u.view.value = whole.texture; u.air.value = air.texture; u.hasAir.value = airy;
      u.texel.value.set(.5/down[0].width,.5/down[0].height);
      u.threshold.value.set(...look.threshold); u.most.value = look.most;
      run(first,down[0]);
      for (let i=1;i<down.length;i++) {
        shrink.uniforms.image.value = down[i-1].texture;
        shrink.uniforms.texel.value.set(1/down[i-1].width,1/down[i-1].height);
        run(shrink,down[i]);
      }
      let wide = down.at(-1);
      for (let i=down.length-2;i>=0;i--) {
        spread.uniforms.image.value = down[i].texture;
        spread.uniforms.wide.value = wide.texture;
        spread.uniforms.texel.value.set(1/wide.width,1/wide.height);
        spread.uniforms.reach.value = whole.reach;
        run(spread,up[i]);
        wide = up[i];
      }
      const v = last.uniforms;
      v.view.value = whole.texture; v.air.value = air.texture; v.hasAir.value = airy;
      v.glow.value = wide.texture; v.texel.value.set(1/wide.width,1/wide.height); v.reach.value = whole.reach; v.glowTint.value.set(...look.glow);
      v.edge.value.set(look.edge[0],look.edge[1],look.edge[2],1); v.edgeColour.value.setRGB(...look.edgeColour,THREE.LinearSRGBColorSpace);
      v.power.value = look.power; v.table.value = look.table;
      run(last,target);
      renderer.setRenderTarget(old);
    }
  };
}
