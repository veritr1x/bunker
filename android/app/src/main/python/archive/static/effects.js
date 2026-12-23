// Plays a set's own smoke, fire, snow and dust (stage_effects.go). The particles have no memory: each one's
// place, size and colour follow from the clock alone, so the graphics chip works them out and the page has
// nothing to do per frame. A particle that dies is born again in the same way, as many times as needed.
import * as THREE from "three";

const STEPS = 33, ROWS = 16;

function random(seed) { // the same set always opens alike
  return () => {
    seed = seed + 0x6d2b79f5 | 0;
    let t = Math.imul(seed ^ seed >>> 15,1|seed);
    t = t + Math.imul(t ^ t >>> 7,61|t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
const between = ([low,high],t) => low + (high-low)*t;
const step = (list,i) => list.length > 1 ? list[i] : list[0];

// When particles are born within one round of the system, and how long that round is.
function births(kind) {
  const longest = Math.max(.02,...kind.life), rate = (kind.rate[0]+kind.rate[1])/2, out = [];
  if (!kind.bursts) {
    if (rate <= 0) return null;
    const count = Math.max(1,Math.round(rate*Math.max(longest,1/rate)));
    for (let i=0;i<count;i++) out.push(i/rate);
    return {times:out,round:count/rate};
  }
  const rounds = Math.max(1,Math.ceil(longest/kind.duration)), round = rounds*kind.duration;
  for (let i=0;i<Math.floor(rate*round);i++) out.push(i/rate);
  for (let r=0;r<rounds;r++) for (const [time,count,cycles,gap] of kind.bursts) {
    const again = cycles || Math.ceil((kind.duration-time)/Math.max(gap,.01));
    for (let c=0;c<Math.min(again,500) && time+c*gap < kind.duration;c++) for (let i=0;i<Math.round(count);i++) out.push(r*kind.duration+time+c*gap);
  }
  return out.length ? {times:out,round} : null;
}

const turnBy = ([x,y,z]) => new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(x,y,z,"YXZ"));
const RADIANS = Math.PI/180;

// Where a particle starts and which way it heads, for the shapes the sets use.
function starts(shape) {
  if (!shape) return () => [new THREE.Vector3(),new THREE.Vector3(0,0,1)];
  const placed = new THREE.Matrix4().compose(new THREE.Vector3(...shape.at),new THREE.Quaternion().setFromRotationMatrix(turnBy(shape.turn.map(v => v*RADIANS))),new THREE.Vector3(...shape.scale));
  const turned = turnBy(shape.turn.map(v => v*RADIANS)), {type,radius} = shape;
  return next => {
    const at = new THREE.Vector3(), way = new THREE.Vector3(0,0,1), angle = next()*shape.arc*RADIANS;
    const inner = 1-shape.thick, rim = (power) => radius*(inner**power + (1-inner**power)*next())**(1/power);
    const ball = () => { const z = next()*2-1, a = next()*Math.PI*2, r = Math.sqrt(1-z*z); return new THREE.Vector3(r*Math.cos(a),r*Math.sin(a),z); };
    if (shape.points) {
      const p = shape.points[Math.floor(next()*shape.points.length)];
      at.fromArray(p); way.fromArray(p,3);
    } else if (type <= 3) {
      way.copy(ball());
      if (type >= 2) way.z = Math.abs(way.z);
      at.copy(way).multiplyScalar(type % 2 ? radius : rim(3));
    } else if (type === 4 || type === 7 || type === 8 || type === 9) {
      const r = type === 7 || type === 9 ? radius : rim(2), lean = Math.sin(shape.angle*RADIANS)*(radius ? r/radius : 0);
      at.set(Math.cos(angle)*r,Math.sin(angle)*r,0);
      way.set(Math.cos(angle)*lean,Math.sin(angle)*lean,Math.cos(shape.angle*RADIANS)).normalize();
      if (type > 7) at.addScaledVector(way,next()*shape.length);
    } else if (type === 5 || type === 15 || type === 16 || type === 18) {
      at.set(next()-.5,next()-.5,type === 18 ? 0 : next()-.5);
    } else if (type === 12) {
      at.set((next()*2-1)*radius,0,0);
      way.set(0,1,0);
    } else {
      const r = type === 11 ? radius : rim(2);
      way.set(Math.cos(angle),Math.sin(angle),0);
      at.copy(way).multiplyScalar(r);
      if (type === 17) {
        const a = next()*Math.PI*2;
        at.copy(way).multiplyScalar(radius + Math.cos(a)*shape.ring).setZ(Math.sin(a)*shape.ring);
      }
    }
    if (shape.shift) at.addScaledVector(ball(),shape.shift*next());
    if (shape.outward && at.lengthSq()) way.lerp(at.clone().normalize(),shape.outward).normalize();
    if (shape.stray) way.lerp(ball(),shape.stray).normalize();
    return [at.applyMatrix4(placed),way.applyMatrix4(turned)];
  };
}

// Everything that changes over a life, as rows of a small picture. Paths and turns are already added up.
function lives(kind) {
  const data = new Float32Array(STEPS*ROWS*4), put = (row,i,part,v) => { data[(row*STEPS+i)*4+part] = v; };
  const sum = (list,read) => { // from birth to each step
    let total = 0;
    return Array.from({length:STEPS},(_,i) => i ? total += (read(list,i)+read(list,i-1))/2/(STEPS-1) : 0);
  };
  const custom = kind.custom || [];
  const slow = kind.slow, pace = Math.max(1e-3,Math.abs((kind.speed[0]+kind.speed[1])/2)), life = Math.max(.02,(kind.life[0]+kind.life[1])/2);
  // How far a push or a drag lets it get, worked out for a middling particle.
  let speed = 1, gone = 0, push = 0, pushed = 0;
  const travel = [], shoved = [], fine = 8;
  for (let i=0;i<STEPS;i++) {
    travel.push(gone); shoved.push(pushed);
    for (let k=0;k<fine;k++) {
      const du = 1/(STEPS-1)/fine, dt = du*life;
      gone += speed*du; push += du; pushed += push*du;
      if (slow) {
        const drag = Math.exp(-(slow.drag[0]+slow.drag[1])/2*dt), limit = (slow.limit[0]+slow.limit[1])/2/pace;
        speed *= drag; push *= drag;
        if (speed > limit && slow.dampen) speed = limit + (speed-limit)*(1-Math.min(.999,slow.dampen))**(dt*30);
      }
    }
  }
  const drift = kind.drift, spin = kind.spin && (kind.spin.length === 3 ? kind.spin : [null,null,kind.spin[0]]);
  const paths = [0,1].map(side => [0,1,2].map(a => drift ? sum(drift.move[a][side],step) : null));
  const away = [0,1].map(side => drift?.away ? sum(drift.away[side],step) : null);
  const turns = [0,1].map(side => [0,1,2].map(a => spin?.[a] ? sum(spin[a][side],step) : null));
  const orbits = [0,1].map(side => ["orbitX","orbitY","orbitZ"].map(a => drift?.[a] ? sum(drift[a][side],step) : null));
  for (let i=0;i<STEPS;i++) {
    for (let side=0;side<2;side++) {
      const fade = kind.fade ? kind.fade[Math.min(side,kind.fade.length-1)] : null;
      for (let c=0;c<4;c++) put(side,i,c,fade ? step(fade,i)[c] : 1);
      for (let a=0;a<3;a++) {
        const grow = kind.grow && kind.grow[Math.min(a,kind.grow.length-1)];
        put(2+side,i,a,grow ? step(grow[side],i) : 1);
        put(4+side,i,a,paths[side][a]?.[i] || 0);
        put(7+side,i,a,turns[side][a]?.[i] || 0);
        put(14+side,i,a,orbits[side][a]?.[i] || 0);
      }
      put(4+side,i,3,away[side]?.[i] || 0);
      for (let set=0;set<2;set++) for (let part=0;part<4;part++) put(9+set*2+side,i,part,custom[set] ? step(custom[set][part][side],i) : 0);
      put(13,i,side,kind.frames ? step(kind.frames.at[side],i) : 0);
    }
    put(6,i,0,travel[i]); put(6,i,1,shoved[i]);
  }
  const out = new THREE.DataTexture(data,STEPS,ROWS,THREE.RGBAFormat,THREE.FloatType);
  out.needsUpdate = true;
  return out;
}

const number = v => { const text = String(v || 0); return /[.e]/.test(text) ? text : text + "."; };

// The game's projections: the scenery behind is drawn again in the hologram's colour, with fine lines, noise by
// the way each surface faces, and columns that jump.
const hologram = h => `
        {
          float far = deep*lens.z, aspect = solidSize.y/solidSize.x;
          float steps = clamp(floor((far-${number(h.depth[0])})/${number(Math.floor((h.depth[1]-h.depth[0])/Math.max(h.lines[2],1)) || 1)}),0.,${number(h.lines[2])});
          vec2 lines = seat / (${number(Math.trunc(h.lines[1]/Math.max(h.lines[2],1)))}*steps + ${number(h.lines[0])});
          const float tilt = ${number(-Math.tan(Math.max(h.tilt,.01)*RADIANS))};
          float wave = max(sin(6.2831853*fract(sin((lines.x*aspect + lines.y*tilt)/sqrt(1.+tilt*tilt)/aspect)*1024.)),-.5);
          float jump = takes.x * (floor(fract(sin(seat.x/${number(h.often || 1)})*1000.)+.5)*2.-1.);
          vec3 back = clamp(texture2D(view,vec2(seat.x,clamp(seat.y+jump,0.,1.))).rgb,0.,1e4) / exposure;
          float noise = texture2D(holoMap,flip(normalize(side.xy+1e-5) + vec2(0.,jump),vec2(0.))).r;
          float near = far/${number(h.depth[2])}; near = max(1.-near*near*near*near,0.);
          float strong = max(near,${number(h.depth[3])}); near = near*.5+1.;
          vec3 inked = mix(1.-2.*(1.-back)*(1.-holoInk*strong),2.*back*holoInk*strong,lessThan(back,vec3(.5)));
          inked = mix(inked,holoGlow*strong + dot(back,vec3(.0396819,.4580218,.0060965)),noise) * near;
          gl_FragColor = vec4(clamp(wave*(back-inked)+inked,0.,1e4)*exposure,clamp(shade.a,0.,1.));
          return;
        }`;

function material(kind, paint, shared, maps, hazeCode) {
  const takes = by => by < 0 || by === undefined ? "0." : `own${by >> 2}.${"xyzw"[by & 3]}`;
  const lay = (name,m) => m ? `${name} = at*${name}Place.xy + ${name}Place.zw + vec2(${takes(m.u)},${takes(m.v)});` : "";
  const read = (name,m,p) => `texture2D(${name}Map,flip(${p},vec2(${m.clamp.map(on => on ? "1." : "0.")})))`;
  const {main:ink,bend,mask,eaten,rim,glass,holo,gone} = paint, uniforms = {...shared, lives:{value:lives(kind)}, colour:{value:new THREE.Vector4(...paint.colour)}};
  const used = Object.entries({ink,bend,mask,eaten,glass,holo,gone}).filter(([,m]) => m), behind = glass || holo;
  if (paint.lit) uniforms.around = {value:new THREE.Vector3(...kind.light || [.5,.5,.5])};
  if (holo) Object.assign(uniforms,{holoInk:{value:new THREE.Vector3(...holo.ink).multiplyScalar(holo.ink[3])},holoGlow:{value:new THREE.Vector3(...holo.glow).multiplyScalar(holo.glow[3])}});
  for (const [name,m] of used) {
    uniforms[name + "Map"] = {value:maps.get(m.texture)};
    uniforms[name + "Place"] = {value:new THREE.Vector4(...m.place)};
  }
  const mesh = kind.mode === 4, tiles = kind.frames?.tiles || [1,1];
  const out = new THREE.ShaderMaterial({
    transparent:true, depthTest:false, depthWrite:false,
    side:mesh && paint.cull === 2 ? THREE.FrontSide : mesh && paint.cull === 1 ? THREE.BackSide : THREE.DoubleSide,
    blending:THREE.CustomBlending, blendSrc:THREE.SrcAlphaFactor, blendDst:THREE.OneMinusSrcAlphaFactor, blendSrcAlpha:THREE.OneFactor, blendDstAlpha:THREE.OneMinusSrcAlphaFactor,
    uniforms,
    vertexShader:`
      attribute vec4 rowA, rowB, rowC, birth, from, heading, bulk, pose, tone, dice;
      attribute vec3 grown;
      ${mesh ? "attribute vec4 tinge;" : ""}
      uniform highp sampler2D lives;
      uniform float time;
      uniform vec4 colour;
      ${used.map(([n]) => `uniform vec4 ${n}Place; varying vec2 ${n};`).join("\n")}
      varying vec4 shade, takes;
      varying vec3 side;
      ${paint.lit ? "uniform vec3 sunWay, sunColour, around;" : ""}
      varying vec3 place;
      varying float deep, brim;
      const float ROUND = ${number(kind.round)};
      vec4 row(int r, float u) {
        float x = clamp(u,0.,1.)*${number(STEPS-1)}; int i = min(int(x),${STEPS-2});
        return mix(texelFetch(lives,ivec2(i,r),0),texelFetch(lives,ivec2(i+1,r),0),x-float(i));
      }
      mat3 turn(vec3 a) { // Unity's order: z, then x, then y
        vec3 s = sin(a), c = cos(a);
        return mat3(c.y,0.,-s.y, 0.,1.,0., s.y,0.,c.y) * mat3(1.,0.,0., 0.,c.x,s.x, 0.,-s.x,c.x) * mat3(c.z,s.z,0., -s.z,c.z,0., 0.,0.,1.);
      }
      vec3 toWorld(vec3 p) { vec4 q = vec4(p,1.); return vec3(dot(rowA,q),dot(rowB,q),dot(rowC,q)); }
      vec3 wayToWorld(vec3 p) { return vec3(dot(rowA.xyz,p),dot(rowB.xyz,p),dot(rowC.xyz,p)); }
      vec3 whereAt(float u, float life) {
        vec4 way = mix(row(4,u),row(5,u),vec4(dice.xyz,dice.x)) * life, gone = row(6,u);
        vec3 p = from.xyz + heading.xyz*life*gone.x, extra = vec3(0.);
        ${kind.drift?.away ? "p += normalize(from.xyz + heading.xyz*1e-3 + 1e-6) * way.w;" : ""}
        ${kind.drift ? kind.drift.world ? "extra += way.xyz;" : "p += way.xyz;" : ""}
        ${kind.push ? `vec3 f = mix(vec3(${kind.push.move.map(v => number(v[0]))}),vec3(${kind.push.move.map(v => number(v[1]))}),dice.yzw) * life*life*gone.y; ${kind.push.world ? "extra += f;" : "p += f;"}` : ""}
        ${kind.drift?.orbitX || kind.drift?.orbitY || kind.drift?.orbitZ ? "p = turn(mix(row(14,u),row(15,u),dice.x).xyz * life) * p;" : ""}
        return toWorld(p) + extra + vec3(0.,-9.81*heading.w*life*life*gone.y,0.);
      }
      void main() {
        float age = mod(time*${number(kind.pace)} - birth.x,ROUND), life = birth.y, u = age/life;
        if (u >= 1.) { gl_Position = vec4(2.,2.,2.,1.); return; }
        vec3 p = whereAt(u,life);
        vec3 size = bulk.xyz * mix(row(2,u),row(3,u),dice.w).xyz * grown;
        vec3 spun = pose.xyz + mix(row(7,u),row(8,u),dice.z).xyz * life * pose.w;
        float unit = length(modelMatrix[0].xyz);
        vec2 at = uv;
        vec3 n = vec3(0.,0.,1.), o;
        vec4 view;
        #define SEEN(w) (modelViewMatrix * vec4(-(w).x,(w).yz,1.))
        ${mesh ? `
          at.y = 1.-at.y;
          mat3 r = turn(spun);
          o = r * (vec3(-position.x,position.yz) * size + vec3(${kind.pivot.map(number)}) * size);
          n = r * (vec3(-normal.x,normal.yz) / max(abs(size),1e-4));
          ${holo ? `o += normalize(n)*${number(holo.swell)};` : ""}
          vec3 lit = vec3(1.);
          ${paint.lit ? "vec3 out3 = normalize(vec3(-n.x,n.yz)); lit = .96*(around + sunColour*max(dot(out3,sunWay),0.));" : ""}
          ${kind.facing === 0 || kind.facing === 3 ? "view = SEEN(p); view.xyz += o*unit*vec3(1.,1.,-1.); n = normalize(n*vec3(1.,1.,-1.));" : `
          ${kind.facing === 2 ? "vec3 g = max(vec3(length(vec3(rowA.x,rowB.x,rowC.x)),length(vec3(rowA.y,rowB.y,rowC.y)),length(vec3(rowA.z,rowB.z,rowC.z))),1e-5); o = wayToWorld(o/g); n = wayToWorld(n/g);" : ""}
          view = SEEN(p+o);
          n = normalize(mat3(modelViewMatrix) * vec3(-n.x,n.yz));`}` : kind.mode === 1 ? `
          view = SEEN(p);
          vec3 ahead = whereAt(min(u+.01,1.01),life) - p;
          float speed = length(ahead)/(.01*life);
          vec3 way = (modelViewMatrix * vec4(-ahead.x,ahead.yz,0.)).xyz;
          way = length(way) > 1e-7 ? normalize(way) : vec3(0.,1.,0.);
          vec3 across = normalize(cross(way,normalize(view.xyz)) + vec3(1e-6,0.,0.));
          float along = size.y*${number(kind.stretch?.[0])} + speed*${number(kind.stretch?.[1])};
          view.xyz += (across*(at.y-.5)*size.x - way*(1.-at.x)*along) * unit;` : kind.mode === 2 || kind.facing === 1 || kind.facing === 2 && kind.mode === 0 ? `
          o = turn(spun) * vec3((at-.5 + vec2(${kind.pivot.slice(0,2).map(number)}))*size.xy,0.);
          ${kind.mode === 2 ? "o = vec3(o.x,0.,o.y);" : kind.facing === 2 ? "vec3 g = max(vec3(length(vec3(rowA.x,rowB.x,rowC.x)),length(vec3(rowA.y,rowB.y,rowC.y)),length(vec3(rowA.z,rowB.z,rowC.z))),1e-5); o = wayToWorld(o/g);" : ""}
          view = SEEN(p+o);` : `
          view = SEEN(p);
          o = turn(spun*vec3(1.,1.,-1.)) * vec3((at-.5 + vec2(${kind.pivot.slice(0,2).map(number)}))*size.xy,0.);
          ${kind.mode === 3 ? "vec3 up = normalize(mat3(viewMatrix) * vec3(0.,1.,0.)); view.xyz += (normalize(cross(up,vec3(0.,0.,1.)))*o.x + up*o.y)*unit;" : "view.xyz += o*unit;"}`}
        ${kind.frames ? `
          vec2 tiles = vec2(${tiles.map(number)});
          float count = ${kind.frames.row ? "tiles.x" : "tiles.x*tiles.y"}, f = floor(min(fract(mix(row(13,u).x,row(13,u).y,dice.y)*${number(kind.frames.cycles)}*.99999 + from.w)*count,count-1.));
          vec2 cell = ${kind.frames.row ? "vec2(f,floor(dice.x*tiles.y))" : "vec2(mod(f,tiles.x),floor(f/tiles.x))"};
          at = (at + vec2(cell.x,tiles.y-1.-cell.y)) / tiles;` : ""}
        vec4 own0 = mix(row(9,u),row(10,u),dice), own1 = mix(row(11,u),row(12,u),dice.wzyx);
        ${used.map(([n,m]) => lay(n,m)).join(" ")}
        shade = tone * mix(row(0,u),row(1,u),dice.y) * colour ${mesh ? "* tinge" : ""};
        shade.rgb *= exp2(${takes(paint.glowBy)}) * (${number(paint.bright)} + ${takes(paint.brightBy)})${mesh ? " * lit" : ""};
        side = n;
        takes = vec4(${holo ? `${takes(holo.jumpBy)}*${number(holo.jump)}` : `${takes((bend || glass)?.by)} + ${number((bend || glass)?.power)}`},${takes(mask?.by)} + ${number(mask?.power)},${takes(rim?.by)} + ${number(rim?.power)},${takes(eaten?.by)} + ${number(eaten?.power)});
        float facing = abs(dot(n,normalize(view.xyz)));
        brim = ${rim?.inverse ? "facing" : "1.-facing"};
        deep = -view.z;
        place = (inverse(modelMatrix) * inverse(viewMatrix) * view).xyz;
        gl_Position = projectionMatrix * view;
      }`,
    fragmentShader:`
      ${used.map(([n]) => `uniform sampler2D ${n}Map; varying vec2 ${n};`).join("\n")}
      ${behind ? "uniform sampler2D view;" : ""}
      ${holo ? "uniform vec3 holoInk, holoGlow;" : ""}
      varying vec3 side;
      uniform highp sampler2D solid;
      uniform vec2 solidSize;
      uniform vec4 lens;
      uniform float exposure;
      ${hazeCode}
      varying vec4 shade, takes;
      varying vec3 place;
      varying float deep, brim;
      vec2 flip(vec2 p, vec2 held) { p = mix(p,clamp(p,.002,.998),held); return vec2(p.x,1.-p.y); }
      void main() {
        // Behind something solid? The picture of it was just drawn.
        float z = texture2D(solid,gl_FragCoord.xy*solidSize).x*2.-1.;
        float gap = (lens.x/(z+lens.y) - deep) * lens.z;
        if (gap < 0.) discard;
        vec2 seat = gl_FragCoord.xy*solidSize;
        ${glass ? `
          vec3 lean = normalize(${read("glass",glass,"glass")}.xyz*2.-1.);
          vec2 moved = lean.xy * takes.x * shade.a ${mask ? `* ${read("mask",mask,"mask")}.r` : ""};
          // What is not moved keeps its own sharp pixels.
          float much = smoothstep(.2,1.,length(moved/solidSize));
          if (much <= 0.) discard;
          gl_FragColor = vec4(clamp(texture2D(view,clamp(seat+moved,0.,1.)).rgb,0.,1e4),much);
          return;` : ""}
        ${holo ? hologram(holo) : ""}
        vec4 c = shade;
        ${ink ? `
          vec2 p = ink;
          ${bend ? `p += ${read("bend",bend,"bend")}.r * takes.x;` : ""}
          vec4 t = ${read("ink",ink,"p")};
          ${eaten ? "c.rgb *= t.rgb; c.a *= t.a;" : paint.fromColour ? "c.a *= (t.r+t.g+t.b)/3.;" : "c *= t;"}` : ""}
        ${mask ? `c.a *= pow(max(${read("mask",mask,"mask")}.r,1e-5),max(takes.y,0.));` : ""}
        ${eaten ? `
          float edge = ${number(Math.max(eaten.edge,1e-3))}, d = smoothstep(-edge,edge,takes.w - ${read("eaten",eaten,"eaten")}.r);
          c.a *= ${eaten.inverse ? "1.-d" : "d"};` : ""}
        ${gone ? `if (${read("gone",gone,"gone")}.r > ${number(gone.below)}) discard;` : ""}
        ${rim ? "c.a *= pow(max(brim,1e-4),takes.z);" : ""}
        ${paint.soft ? `c.a *= clamp(gap*${number(paint.soft)},0.,1.);` : ""}
        ${paint.dither ? "if (c.a < fract(52.9829189 * fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))) discard;" : ""}
        if (c.a <= .0005) discard;
        ${paint.solid ? "c.a = 1.;" : ""}
        c.rgb = haze(c.rgb,deep*lens.z,place.y);
        gl_FragColor = vec4(clamp(c.rgb,0.,1e4)*exposure,min(c.a,1.));
      }`
  });
  return out;
}

const corner = () => {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position",new THREE.Float32BufferAttribute([0,0,0,1,0,0,1,1,0,0,1,0],3));
  g.setAttribute("normal",new THREE.Float32BufferAttribute([0,0,1,0,0,1,0,0,1,0,0,1],3));
  g.setAttribute("uv",new THREE.Float32BufferAttribute([0,0,1,0,1,1,0,1],2));
  g.setIndex([0,1,2,0,2,3]);
  return g;
};

// data: what the set carries; at: where the figure stands, in Unity's space; most: how many particles to draw.
export async function effects(parser, data, at, shared, layer, most, hazeCode) {
  if (!data) return null;
  const near = data.places.map(entry => {
    const [kind,...m] = entry, away = Math.hypot(m[3]-at.x,m[7]-at.y,m[11]-at.z);
    return {kind,m,away};
  }).sort((a,b) => a.away-b.away);
  const chosen = new Map();
  let total = 0;
  for (const place of near) {
    const kind = data.kinds[place.kind];
    kind.born ??= births(kind) || {times:[]};
    const shape = kind.shape, reach = Math.max(...kind.size.flat().map(Math.abs))*Math.max(...place.m.slice(12))*(data.shapes?.[kind.mesh]?.reach ?? 1) + (shape ? shape.radius*Math.max(...shape.scale)+shape.length : 0);
    if (!kind.born.times.length || place.away-reach > 160) continue;
    // Past the most a system may have alive at once, no more are born.
    const alive = kind.born.times.length*Math.min(1,(kind.life[0]+kind.life[1])/2/kind.born.round);
    const share = Math.min(1,kind.most/Math.max(1,alive)), count = Math.max(1,Math.round(kind.born.times.length*share));
    if (total+count > most && total) continue;
    total += Math.min(count,most);
    if (!chosen.has(place.kind)) chosen.set(place.kind,{count:Math.min(count,most),places:[]});
    chosen.get(place.kind).places.push(place.m);
  }
  if (!chosen.size) return null;
  const maps = new Map();
  await Promise.all([...chosen.keys()].flatMap(k => {
    const paint = data.paints[data.kinds[k].paint];
    return [paint.main,paint.bend,paint.mask,paint.eaten,paint.glass,paint.holo,paint.gone].filter(Boolean).map(async m => {
      if (maps.has(m.texture)) return;
      maps.set(m.texture,null);
      const map = await parser.getDependency("texture",m.texture);
      if (map && m.picture) map.colorSpace = THREE.SRGBColorSpace;
      maps.set(m.texture,map);
    });
  }));
  const group = new THREE.Group();
  for (const [index,{count,places}] of chosen) {
    const kind = {...data.kinds[index]}, paint = data.paints[kind.paint], next = random(index*7919+17), start = starts(kind.shape);
    kind.round = kind.born.round;
    let base;
    if (kind.mode === 4) {
      const parts = data.shapes[kind.mesh];
      base = new THREE.BufferGeometry();
      for (const name of ["position","normal","uv","tinge"]) base.setAttribute(name,await parser.getDependency("accessor",parts[name]));
      base.setIndex(await parser.getDependency("accessor",parts.index));
    } else base = corner();
    const g = new THREE.InstancedBufferGeometry(), all = count*places.length, sizes = {rowA:4,rowB:4,rowC:4,grown:3,birth:4,from:4,heading:4,bulk:4,pose:4,tone:4,dice:4};
    g.index = base.index;
    for (const name in base.attributes) g.setAttribute(name,base.attributes[name]);
    const list = Object.fromEntries(Object.entries(sizes).map(([name,size]) => [name,new Float32Array(all*size)]));
    let i = 0;
    for (const m of places) for (let k=0;k<count;k++,i++) {
      const [p,way] = start(next), speed = between(kind.speed,next()), s = next(), put = (name,values) => list[name].set(values,i*sizes[name]);
      const wide = between(kind.size[0],s), shades = kind.colour, tint = next(), when = Math.floor(next()*STEPS);
      const colour = step(shades[0],Math.min(when,shades[0].length-1)), other = step(shades.at(-1),Math.min(when,shades.at(-1).length-1));
      put("rowA",m.slice(0,4)); put("rowB",m.slice(4,8)); put("rowC",m.slice(8,12)); put("grown",m.slice(12,15));
      put("birth",[kind.born.times[Math.floor(k*kind.born.times.length/count)],Math.max(.02,between(kind.life,next())),0,0]);
      put("from",[p.x,p.y,p.z,kind.frames ? between(kind.frames.from,next()) : 0]);
      put("heading",[way.x*speed,way.y*speed,way.z*speed,between(kind.weight,next())]);
      put("bulk",[wide,kind.size[1] ? between(kind.size[1],s) : wide,kind.size[2] ? between(kind.size[2],s) : wide,0]);
      const turned = kind.turn.length === 3 ? kind.turn.map(t => between(t,next())) : [0,0,between(kind.turn[0],next())];
      put("pose",[...turned,next() < kind.turned ? -1 : 1]);
      put("tone",colour.map((v,c) => v + (other[c]-v)*tint));
      put("dice",[next(),next(),next(),next()]);
    }
    for (const name in sizes) g.setAttribute(name,new THREE.InstancedBufferAttribute(list[name],sizes[name]));
    g.instanceCount = all;
    const mesh = new THREE.Mesh(g,material(kind,paint,shared,maps,hazeCode));
    mesh.frustumCulled = false;
    mesh.renderOrder = -(kind.order || 0);
    mesh.layers.set(layer);
    group.add(mesh);
  }
  // Seen through glass or a hologram, the scenery must keep its full size.
  group.userData = {count:total, sharp:[...chosen.keys()].some(k => { const {glass,holo} = data.paints[data.kinds[k].paint]; return glass || holo; }), maps:[...maps.values()].filter(Boolean)};
  return group;
}
