/* A single Three.js scene for the figure, the room and the saved PNG.
   Only the selected room is decoded. Classic retains its original grid. */
window.archiveStudio = (THREE, scene, grid, stage, renderer, words, camera, keyLight, GLTFLoader, limitZoom, redraw, quality) => {
  "use strict";
  const {root,store,$,$$} = window.BunkerView;
  const presets = $$(".af-scenes:not(#af-skies) button"), light = $("#af-light"), meter = $(".af-brightness output");
  const tabs = $$(".af-controls button[aria-controls]"), warning = $(".af-studio-error",stage);
  const studio = presets.find(b => b.dataset.setting === "studio"), save = $("#snapshot");
  const original = scene.background;
  const loader = new GLTFLoader();
  const feet = new THREE.Vector3();
  const exposure = {value:1}, scale = {value:1}, subject = {value:true}, viewpoint = {value:new THREE.Vector3()};
  const {gradedView,grader,sunShadows,sunnyPlaces,surroundings,mirrored,effects} = quality;
  const view = gradedView(renderer), smallView = gradedView(renderer);
  const room = new THREE.Group();
  scene.add(room);
  let current, pending, request = 0, distance = 4, height = 2, wide = 0;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  keyLight.shadow.mapSize.set(512,512);
  keyLight.shadow.bias = -.0005;
  scene.add(keyLight.target);
  const rim = new THREE.DirectionalLight(0xffedcc,.87);
  rim.position.set(-2,1,-3);
  scene.add(rim);
  const looks = {
    // rotation, horizon, upper sky, indirect tint, haze distance, lightmap gain
    bg007001:[-0.12, 0xffe7c6, 0x7ca7ae, 0xfff0dc, 52, 1.52],
    fd002003:[3.14, 0x8f7664, 0x636477, 0xffddd2, 138, 2.3],
    bg002001:[0.36, 0xe5e2d1, 0x677984, 0xf8f1da, 160, 2.95],
    fd007004:[-0.2, 0xde8a5e, 0x622e41, 0xffe1cd, 73, 1.8],
    bg007004:[0.34, 0xc8d7e9, 0x586e8f, 0xc1d1e6, 55, 1.45],
    fd004002:[1.52, 0x61818b, 0x37565a, 0xd1f6ff, 64, 1.77],
    fd005003:[1.44, 0xd2ab7b, 0x726657, 0xffe0b8, 57, 1.64],
    fd900002:[1.78, 0x51467e, 0x080e2d, 0xe5ceff, 120, 1.66],
    bg007002:[-0.67, 0xffd597, 0xcc7a55, 0xffe0ba, 51, 1.76],
    fd007007:[0.65, 0xbfa782, 0x463f41, 0xffe6c2, 86, 1.8],
    bg005001:[0, 0x8b8baf, 0x2e3754, 0xd3cdfa, 61, 3.85],
    bg007003:[-0.33, 0x9ecbed, 0x417aa3, 0xd3e7fd, 51, 1.61],
    fd026001:[1.7, 0x8599bc, 0x293252, 0xdcecfa, 75, 2.3],
    bg007005:[0.53, 0xffc4ab, 0x664570, 0xffcdbd, 55, 1.95],
    studio:[0, 0xeee5cb, 0xc4b89e, 0xfff6e1, 36, 1.2],
  };
  const lightSets = {
    sun:      [0xf5debc, 0x6b92ac, 0xfff0dd,  95, 1.86],
    ivory:    [0xede3ce, 0x8b9b9d, 0xffedd5, 195, 2.1],
    snow:     [0xd8e4ef, 0x7282a4, 0xd8e4fa,  89, 1.8],
    sea:      [0xfbe1ad, 0x427ea0, 0xffebce, 122, 2.5],
    silver:   [0xb1bdc0, 0x6f869d, 0xd1dfdc, 310, 1.3],
    dust:     [0xdbc49b, 0x987b68, 0xffebcd,  90, 1.85],
    cool:     [0x81969f, 0x35496c, 0xd5f3ff,  83, 2.05],
    forest:   [0xc3d5ba, 0x607f85, 0xd8f1d8,  74, 1.8],
    dusk:     [0xd89872, 0x5f405c, 0xffcfbd,  82, 1.64],
    mist:     [0xbfc3c0, 0x696f7c, 0xd8e6ec,  67, 1.86],
    interior: [0x786451, 0x4b4351, 0xffdbc4,  96, 2.3],
    night:    [0x4b506b, 0x080b23, 0x93a9ed,  68, 1.36],
    moon:     [0x797baa, 0x171b47, 0xc0c9fd, 112, 2.85]
  };
  const places = new Map();
  for (const button of presets) {
    if (!button.dataset.place) continue;
    const [light,x,y,z,yaw] = JSON.parse(button.dataset.place);
    places.set(button.dataset.setting, new THREE.Vector3(-x,-y,-z));
    looks[button.dataset.setting] = [yaw,...lightSets[light]];
  }
  function activate(tab) {
    tabs.forEach(b => {
      b.setAttribute("aria-pressed",String(tab===b));
      document.getElementById(b.getAttribute("aria-controls")).hidden = tab !== b;
    });
    $(".af-controls").scrollTop = 0;
  }
  // On a phone held upright the choices sit in a drawer under the model
  // (folio.css has the same query). It starts closed, leaving the screen to the art.
  const phone = matchMedia("(max-width:760px) and (orientation:portrait),(max-width:539px)");
  const frame = $(".af-studio"), bar = $(".af-controls .af-tabs"), controls = $(".af-controls");
  const isOpen = () => frame.classList.contains("af-open");
  let settling, pull = null, dragged = false, quietUntil = 0;
  // While the drawer moves the viewer keeps its drawing buffer and only follows
  // the shape. It takes the final size, and thumbnails resume, once this ends.
  function settle() {
    clearTimeout(settling);
    if (!frame.classList.contains("af-moving")) return;
    frame.classList.remove("af-moving");
    stage.dispatchEvent(new Event("settled"));
  }
  function measure() {
    const height = bar.getBoundingClientRect().bottom - controls.getBoundingClientRect().top;
    if (height > 0) frame.style.setProperty("--bar",height + "px");
  }
  function drawer(open, moving = open !== isOpen()) {
    if (moving && phone.matches && root.dataset.motion !== "off") {
      frame.classList.add("af-moving");
      clearTimeout(settling);
      settling = setTimeout(settle,340);
    } else settle();
    frame.classList.toggle("af-open",open);
    for (const tab of tabs) {
      if (phone.matches) tab.setAttribute("aria-expanded",String(open && tab.getAttribute("aria-pressed") === "true"));
      else tab.removeAttribute("aria-expanded");
    }
    if (open) resumePreviews();
  }
  // Drawing thumbnails holds up the page, so let the movement finish first.
  function resumePreviews() {
    quietUntil = performance.now() + 380;
    setTimeout(() => nextPreview(),400);
  }
  controls.addEventListener("transitionend",event => {
    if (event.target === controls && event.propertyName === "margin-bottom") settle();
  });
  for (const tab of tabs) tab.addEventListener("click",event => {
    // Only a person's tap moves the drawer: the viewer also clicks tabs to change panel.
    const old = tabs.findIndex(b => b.getAttribute("aria-pressed") === "true"), next = tabs.indexOf(tab);
    controls.style.setProperty("--from",!isOpen() || old === next ? "0" : next > old ? "18px" : "-18px");
    bar.style.setProperty("--tab",next);
    activate(tab);
    drawer(event.isTrusted ? !(old === next && isOpen()) : isOpen());
  });
  bar.style.setProperty("--tabs",tabs.length);
  $("#clip-name")?.addEventListener("click",() => drawer(true));
  phone.addEventListener("change",() => { pull = null; frame.classList.remove("af-drag"); controls.style.marginBottom = ""; drawer(isOpen(),false); });
  const heights = new ResizeObserver(measure);
  for (const part of [bar,$(".figure-switch")]) if (part) heights.observe(part);
  measure();
  drawer(false);
  // The tab row is also the drawer's handle: the drawer follows the finger,
  // then goes the way it was flicked or to the nearer end.
  bar.addEventListener("pointerdown",event => {
    dragged = false;
    if (!phone.matches || !event.isPrimary || event.button !== 0) return;
    const travel = controls.offsetHeight - parseFloat(frame.style.getPropertyValue("--bar"));
    pull = {y:event.clientY, travel, base:isOpen() ? 0 : -travel, at:0, last:event.clientY, time:event.timeStamp, speed:0};
  });
  addEventListener("pointermove",event => {
    if (!pull || !event.isPrimary) return;
    const moved = event.clientY - pull.y;
    if (!dragged) {
      if (Math.abs(moved) < 8) return;
      dragged = true;
      settle();
      frame.classList.add("af-moving","af-drag");
    }
    const elapsed = event.timeStamp - pull.time;
    if (elapsed > 0) pull.speed = (event.clientY - pull.last) / elapsed;
    pull.last = event.clientY;
    pull.time = event.timeStamp;
    pull.at = Math.max(-pull.travel,Math.min(0,pull.base - moved));
    controls.style.marginBottom = pull.at + "px";
  });
  function release(event) {
    if (!pull || !event.isPrimary) return;
    const {at,travel,speed,time} = pull, flick = event.timeStamp - time < 90 && Math.abs(speed) > .35;
    pull = null;
    if (!dragged) return;
    const open = event.type === "pointercancel" ? isOpen() : flick ? speed < 0 : at > -travel/2;
    frame.classList.remove("af-drag");
    // Apply the resting style from the dragged position, so it glides the rest.
    void controls.offsetHeight;
    controls.style.marginBottom = "";
    drawer(open,true);
    // The release may also click whatever is now under the pointer. Ignore that one click.
    setTimeout(() => { dragged = false; });
  }
  addEventListener("pointerup",release);
  addEventListener("pointercancel",release);
  addEventListener("click",event => {
    if (!dragged) return;
    event.preventDefault();
    event.stopPropagation();
  },true);

  function dispose(group) {
    if (!group) return;
    const disposable = new Set(), bitmaps = new Set();
    group.traverse(o => {
      if (o.geometry) disposable.add(o.geometry);
      const mat = o.material;
      if (!mat) return;
      disposable.add(mat);
      for (const tex of [mat.map,mat.aoMap,...["albedo","atlas","skyBox","layer0","layer1","glowMap","relief","relief0","relief1","around","lives","inkMap","bendMap","maskMap","eatenMap","glassMap","holoMap","goneMap"]
                           .map(k => mat.uniforms?.[k]?.value),mat.userData.base?.bumps,...(mat.userData.layers || []).flatMap(l => [l.map,l.bumps]),mat.userData.glow?.map]) {
        if (!tex) continue;
        disposable.add(tex);
        for (const image of [tex.image].flat()) if (image?.close) bitmaps.add(image);
      }
    });
    for (const part of group.stage?.own || []) disposable.add(part);
    disposable.forEach(v => v.dispose());
    bitmaps.forEach(b => b.close());
  }

  // The set's own sky: six pictures, and the tint and turn its Unity material gives them. The figures' space
  // is Unity's with x mirrored.
  const readSky = `
    uniform samplerCube skyBox;
    uniform vec3 skyTint;
    uniform vec2 skyTurn;
    vec3 skyColour(vec3 d) {
      vec3 u = vec3(-d.x,d.y,d.z);
      vec3 c = texture(skyBox,vec3(skyTurn.x*u.x + skyTurn.y*u.z,u.y,skyTurn.x*u.z - skyTurn.y*u.x)).rgb * skyTint;
      return c;
    }`;
  const skyUniforms = sky => ({skyBox:{value:sky?.box || null}, skyTint:{value:new THREE.Vector3(...sky?.tint || [0,0,0])},
                               skyTurn:{value:new THREE.Vector2(Math.cos(sky?.turn || 0),Math.sin(sky?.turn || 0))}});
  async function ownSky(parser) {
    const {faces,tint,rotation} = parser.json.extras?.sky || {};
    if (!tint) return null;
    if (!faces) return {tint};
    const images = [];
    try {
      for (const face of faces) {
        const data = await parser.getDependency("bufferView",face);
        images.push(await createImageBitmap(new Blob([data],{type:"image/jpeg"}),{colorSpaceConversion:"none"}));
      }
    } catch (error) {
      images.forEach(image => image.close());
      throw error;
    }
    const box = new THREE.CubeTexture(images);
    box.colorSpace = THREE.SRGBColorSpace;
    box.generateMipmaps = true;
    box.minFilter = THREE.LinearMipmapLinearFilter;
    box.needsUpdate = true;
    return {box, tint, turn:THREE.MathUtils.degToRad(rotation)};
  }

  // GLTFLoader fetches only the textures glTF itself knows.
  async function layerMaps({scene,parser}) {
    const materials = new Set();
    scene.traverse(node => { if (node.isMesh) materials.add(node.material); });
    for (const {userData} of materials) for (const layer of [userData.base,...userData.layers || [],userData.glow]) {
      if (layer?.relief !== undefined) layer.bumps = await parser.getDependency("texture",layer.relief);
      if (layer?.texture === undefined || layer === userData.base) continue;
      layer.map = await parser.getDependency("texture",layer.texture);
      if (layer.map) layer.map.colorSpace = THREE.SRGBColorSpace;
    }
  }

  // Unity's two hazes: one thickens with distance, the other lies below a height.
  const hazeCode = `
    uniform vec3 hazeColour, lowColour;
    uniform vec4 low;
    uniform float hazeDensity;
    vec3 haze(vec3 rgb, float far, float height, float power) {
      float a = far * hazeDensity * power;
      rgb = mix(hazeColour,rgb,exp(-a*a));
      float b = clamp((height-low.x)/low.y*.01,0.,1.)*100.*low.w;
      return mix(lowColour,rgb,1. + clamp(far/low.z,0.,1.)*(exp2(-b*b)-1.));
    }
    vec3 haze(vec3 rgb, float far, float height) { return haze(rgb,far,height,1.); }`;

  const cutaway = `
          vec3 p = (point - feet) / unit;
          // Keep the full orbit, including low angles and close-ups. Cut
          // away only scenery between the camera and the subject.
          vec3 eye = (cameraPosition - feet) / unit;
          // The floor and rugs can fill the entire foreground at wide zoom.
          // Only cut through them when orbiting below the subject.
          vec3 n = normalize(direction);
          bool ground = eye.y >= 0. && p.y <= .12 && abs(n.y) > .6;
          vec3 view = eye - vec3(0.,1.,0.);
          if (!ground && dot(p - vec3(0.,1.,0.),view) > 1.35 * length(view)) discard;
          if (eye.y < 0. && p.y < .1 && length(p.xz) < 3.) discard;`;

  // The sets where a weak graphics chip spends much of its time painting surfaces that others then hide.
  const layered = new Set(["fd007004","fd011014"]);
  // Draws only how far away each surface is, before the set itself. What is hidden is then never painted, and the
  // picture stays the same. Set back a little, so that the surface itself always passes. Anything with holes or
  // sway is left out: it is painted as usual.
  function distances(meshes) {
    const made = new Map();
    for (const mesh of meshes) {
      const {uniforms:u,defines,transparent,side,userData} = mesh.material;
      if (transparent || defines.SKY_SURFACE || defines.DITHER || u.cut.value > 0 || userData.sways) continue;
      if (!made.has(side)) made.set(side,new THREE.ShaderMaterial({side, colorWrite:false, polygonOffset:true, polygonOffsetFactor:1, polygonOffsetUnits:2,
        uniforms:{feet:u.feet, unit:u.unit},
        vertexShader:`
          varying vec3 point, direction;
          void main() {
            direction = normal;
            vec4 worldPosition = modelMatrix * vec4(position,1.);
            point = worldPosition.xyz;
            gl_Position = projectionMatrix * viewMatrix * worldPosition;
          }`,
        fragmentShader:`
          uniform vec3 feet;
          uniform float unit;
          varying vec3 point, direction;
          void main() {
            ${cutaway}
            gl_FragColor = vec4(1.);
          }`}));
      const first = new THREE.Mesh(mesh.geometry,made.get(side));
      first.position.copy(mesh.position); first.quaternion.copy(mesh.quaternion); first.scale.copy(mesh.scale);
      first.renderOrder = -.5; // after the sky, before the set
      mesh.parent.add(first);
    }
  }

  // Combined surfaces carry colour in uv and the original baked lights
  // in uv1. Both sets of coordinates are part of the installed mesh.
  // The rest is the game's own scenery shader (stage_material.go reads its settings): up to two more textures
  // painted over the first by vertex colour, fine relief, the sun with its shadows, what the surface mirrors,
  // a glow, drifting water and clouds, swaying cloth, and the haze.
  function surface(material, light) {
    const {map,aoMap,alphaTest,transparent,userData} = material;
    const {base = {},layers = [],glow,dither,fog = 1,cloth,shine = 1,bump = 1,matt} = userData, maps = [base,...layers];
    for (const tex of [map,...layers.map(l => l.map),glow?.map,...maps.map(l => l.bumps)]) quality.filter(tex,4);
    const vector = (list,fallback) => ({value:new THREE.Vector4(...list || fallback)});
    // How a texture lies on the surface, and how far it drifts in a second.
    const lie = (name,layer) => ({[name + "Place"]:vector(layer?.place,[1,1,0,0]),
                                  [name + "Drift"]:{value:new THREE.Vector2(...layer?.drift || [0,0])},
                                  [name + "Tint"]:vector(layer?.tint,[1,1,1,1])});
    const coords = {0:"uv",2:"_uv2",3:"_uv3"}, spare = [...new Set(maps.map(l => l.coord).filter(Boolean))];
    const put = (name,layer) => `lie(${coords[layer?.coord || 0]},${name}Place,${name}Drift)`;
    const uniforms = name => `uniform vec4 ${name}Place; uniform vec2 ${name}Drift;`;
    const reliefs = maps.map((l,i) => ({map:l.bumps,name:i ? `relief${i-1}` : "relief",at:["st","overST.xy","overST.zw"][i]}));
    const bumpy = reliefs.some(l => l.map), painted = layers.length || cloth, number = v => v.toFixed(5);
    const sway = cloth ? `local += sin(6.2831853*fract(time*.05*${number(cloth.speed)} + fract(length(position)*${number(cloth.spread)})))
            * vec3(${number(-cloth.along[0])},${number(cloth.along[1])},${number(cloth.along[2])}) * _mix.b * ${number(cloth.power)};` : "";
    const made = new THREE.ShaderMaterial({
      side:userData.base ? material.side : THREE.DoubleSide, lights:true, transparent, depthWrite:!transparent,
      defines:{HAS_COLOUR:map?1:0,HAS_ATLAS:aoMap?1:0,SKY_SURFACE:/^mt_(universe|planet)/.test(material.name)?1:0,
               DITHER:dither?1:0,HAS_GLOW:glow?1:0,HAS_GLOW_MAP:glow?.map?1:0,MIRRORS:light.around.value && !matt?1:0},
      uniforms:{
        ...THREE.UniformsUtils.clone(THREE.UniformsLib.lights), ...light,
        albedo:{value:map}, atlas:{value:aoMap}, cut:{value:alphaTest || 0}, time,
        ...lie("base",base), ...lie("over0",layers[0]), ...lie("over1",layers[1]),
        layer0:{value:layers[0]?.map || null}, layer1:{value:layers[1]?.map || null},
        ...Object.fromEntries(reliefs.map(l => [l.name,{value:l.map || null}])),
        glowMap:{value:glow?.map || null}, glowTint:{value:new THREE.Vector3(...glow?.tint || [0,0,0])},
        feet:{value:feet}, unit:scale, viewpoint, exposure, subject, fine:quality.fine
      },
      vertexShader:`

        #include <common>
        #include <shadowmap_pars_vertex>
        varying vec2 st, lightST;
        varying vec3 point, direction, local;
        uniform float time;
        ${uniforms("base")}
        ${spare.map(n => `attribute vec2 _uv${n};`).join(" ")}
        ${painted ? "attribute vec4 _mix;" : ""}
        ${layers.length ? "varying vec4 paint; varying vec4 overST;" : ""}
        ${layers.map((_,i) => uniforms("over" + i)).join(" ")}
        #if HAS_ATLAS == 0
          attribute vec4 _light;
          varying vec3 lit;
        #endif
        // Unity counts v upwards.
        vec2 lie(vec2 at, vec4 place, vec2 drift) {
          vec2 p = vec2(at.x,1.-at.y) * place.xy + place.zw + fract(drift * time);
          return vec2(p.x,1.-p.y);
        }
        void main() {
          st = ${put("base",base)};
          ${layers.length ? `paint = _mix; overST = vec4(${put("over0",layers[0])},${layers[1] ? put("over1",layers[1]) : "vec2(0.)"});` : ""}
          #ifdef USE_UV1
            lightST = uv1;
          #else
            lightST = uv;
          #endif
          #if HAS_ATLAS == 0
            lit = _light.rgb * _light.rgb * 4.;
          #endif
          local = position;
          ${sway}
          direction = normal;
          vec4 worldPosition = modelMatrix * vec4(local,1.);
          vec3 transformedNormal = normalMatrix * normal;
          #include <shadowmap_vertex>
          point = worldPosition.xyz;
          gl_Position = projectionMatrix * viewMatrix * worldPosition;
        }`,
      fragmentShader:`
        #include <common>
        #include <packing>
        #include <shadowmap_pars_fragment>
        uniform bool receiveShadow;
        #include <shadowmask_pars_fragment>
        uniform sampler2D albedo, atlas, layer0, layer1, glowMap;
        ${bumpy ? `uniform sampler2D ${reliefs.map(l => l.name)};` : ""}
        ${quality.sharperTexture}
        ${sunnyPlaces}
        #if MIRRORS == 1
          ${mirrored}
        #endif
        ${hazeCode}
        uniform vec3 feet, glowTint, viewpoint, sunWay, sunColour;
        uniform vec4 baseTint, over0Tint, over1Tint;
        uniform bool subject;
        uniform float exposure, unit, cut, sunShade;
        varying vec2 st, lightST;
        varying vec3 point, direction, local;
        ${layers.length ? "varying vec4 paint, overST;" : ""}
        #if HAS_ATLAS == 0
          varying vec3 lit;
        #endif
        // The game's textures reach full opacity a little early.
        float solid(float a) { return min(a * 1.0666667,1.); }
        // Which way the texture runs across the surface, for its relief.
        vec3 bumped(vec3 n, vec2 at, vec2 slope) {
          vec3 dx = dFdx(local), dy = dFdy(local);
          vec2 a = dFdx(at)*vec2(1.,-1.), b = dFdy(at)*vec2(1.,-1.);
          vec3 up = cross(dy,n), across = cross(n,dx), t = up*a.x + across*b.x, u = up*a.y + across*b.y;
          float size = max(dot(t,t),dot(u,u));
          if (size < 1e-20) return n;
          return normalize((t*slope.x + u*slope.y) * inversesqrt(size) + n*sqrt(max(1.-dot(slope,slope),.05)));
        }
        void main() {
          ${cutaway}
          vec4 colour = vec4(.56, .52, .46, 1.);
          #if HAS_COLOUR == 1
            colour = sharperTexture(albedo,st);
            colour = vec4(colour.rgb * baseTint.rgb,solid(colour.a) * baseTint.a);
            if (colour.a < cut) discard;
            #if DITHER == 1
              if (colour.a < fract(52.9829189 * fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))) discard;
            #endif
          #endif
          // Its slope, its smoothness, and how much of it is metal.
          vec4 fineShape = ${base.bumps ? "texture2D(relief,st)" : "vec4(.5,.5,0.,0.)"};
          ${layers.map((l,i) => `{
            vec4 over = sharperTexture(layer${i},overST.${i ? "zw" : "xy"});
            float much = solid(over.a) * over${i}Tint.a * paint.${l.mix};
            colour.rgb = mix(colour.rgb,over.rgb * over${i}Tint.rgb,much);
            ${l.bumps ? `fineShape = mix(fineShape,texture2D(relief${i},overST.${i ? "zw" : "xy"}),much);` : ""}
          }`).join("\n")}
          #if SKY_SURFACE == 1
            gl_FragColor = vec4(colour.rgb * exposure,1.);
          #else
          ${bumpy ? `n = bumped(n,st,(fineShape.xy*255.-128.)/127.*${number(bump)});` : ""}
          vec3 v = normalize(viewpoint - local);
          float smoothness = fineShape.z, metal = fineShape.w, rough = 1.-smoothness, r2 = rough*rough, r4 = r2*r2;
          vec3 own = colour.rgb * .96*(1.-metal), glossy = mix(vec3(.04),colour.rgb,metal);
          #if HAS_ATLAS == 1
            vec3 rgb = own * texture2D(atlas,lightST).rgb * 4.59479380;
          #else
            vec3 rgb = own * lit;
          #endif
          #if MIRRORS == 1
            float edge = 1.-clamp(dot(n,v),0.,1.);
            rgb += mirror(reflect(-v,n),rough) / (r4+1.) * mix(glossy,vec3(min(1.,smoothness + 1.-.96*(1.-metal))),edge*edge*edge*edge);
          #endif
          float sun = clamp(dot(n,sunWay),0.,1.);
          if (sun > 0.) {
            vec3 h = normalize(sunWay + v);
            float nh = clamp(dot(n,h),0.,1.), lh = clamp(dot(sunWay,h),0.,1.), d = nh*nh*(r4-1.) + 1.00001;
            float spark = clamp(r4 / (d*d * max(.1,lh*lh) * (r2*4.+2.)) * ${number(shine)},0.,100.);
            rgb += (own + spark*glossy) * sunColour * sun * mix(1.,sunReaches(local),sunShade);
          }
          #if HAS_GLOW_MAP == 1
            rgb += sharperTexture(glowMap,st).rgb * glowTint;
          #elif HAS_GLOW == 1
            rgb += glowTint;
          #endif
          if (abs(p.y) < 2.) rgb *= .50 + .50 * getShadowMask();
          vec2 spread = (p.xz - vec2(.11,-.05)) * vec2(1.53, 2.64);
          float shade = .54 * exp(-dot(spread,spread)*1.2) + .24 * exp(-dot(spread,spread)*.29);
          if (subject) rgb *= 1. - shade * (1. - smoothstep(.04,.23,abs(p.y)));
          #if ${transparent ? 1 : 0} == 0
            colour.a = 1.;
          #endif
          gl_FragColor = vec4(haze(rgb,length(p-eye),local.y,${number(fog)}) * exposure,colour.a);
          #endif
          #include <colorspace_fragment>
        }`
    });
    made.userData.sways = !!cloth;
    made.userData.drifts = !!cloth || maps.some(l => l.drift?.some(Boolean));
    return made;
  }

  // Which of the set's profiles rule where the figure stands: those whose box holds it, the later over the
  // earlier. Between boxes, the nearest one does.
  function profile(grades = [], at) {
    const inside = [];
    let nearest = null, least = Infinity;
    for (const grade of grades) {
      let away = 0;
      if (grade.box) {
        const [a,b,c] = grade.box, m = new THREE.Matrix4().set(...a,...b,...c,0,0,0,1).invert(), p = at.clone().applyMatrix4(m);
        const held = p.clone().clampScalar(-.5,.5);
        away = p.distanceTo(held) < 1e-6 ? 0 : held.applyMatrix4(m.invert()).distanceTo(at);
      }
      if (!away) inside.push(grade);
      else if (away < least) { least = away; nearest = grade; }
    }
    const out = {};
    for (const grade of inside.some(g => g.colour) || !nearest ? inside : [...inside,nearest])
      for (const part of ["bloom","vignette","colour","light"]) if (grade[part]) out[part] = {...out[part],...grade[part]};
    return out;
  }
  const linear = c => new THREE.Vector3(...c.slice(0,3).map(quality.toLinear));

  // The light of one place: its sun, its haze and what shiny things mirror there.
  function lighting({sun,fog}, {light = {}}, around) {
    let from = new THREE.Vector3(...sun?.from || [0,1,0]), colour = sun?.colour || [1,1,1], power = sun?.power ?? 0;
    if (light.mainLightOverrideEnabled && light.mainLightRotation) {
      const [x,y] = light.mainLightRotation.map(THREE.MathUtils.degToRad);
      from.set(-Math.cos(x)*Math.sin(y),Math.sin(x),-Math.cos(x)*Math.cos(y));
      colour = light.mainLightColor || colour;
      power = light.mainLightIntensity ?? power;
    }
    from.x *= -1;
    const low = light.heightFogEnabled, start = light.heightFogStart ?? 0, value = v => ({value:v});
    return {
      sunWay:value(from.normalize()), sunColour:value(linear(colour).multiplyScalar(power)), sunShade:value(light.mainLightShadowStrength ?? 1),
      hazeColour:value(light.fogColor ? linear(light.fogColor) : new THREE.Vector3(...fog?.colour || [0,0,0])),
      hazeDensity:value(light.fogMode === 3 || light.fogMode === undefined ? light.fogDensity ?? fog?.density ?? 0 : 0),
      lowColour:value(linear(light.heightFogColor || [0,0,0])),
      low:value(new THREE.Vector4(start,(light.heightFogEnd ?? start-1)-start || -1e-3,Math.max(light.heightFogStartDistance ?? 1,1e-3),low ? light.heightFogDensity ?? 1 : 0)),
      around:value(around?.box || null), aroundLevels:value(around?.levels || new THREE.Vector2()), aroundPower:value(around?.power || 0),
      shadeNear:value(null), shadeFar:value(null), toNear:value(new THREE.Matrix4()), toFar:value(new THREE.Matrix4()), shadeSide:value(1)
    };
  }

  function sky(look, own) {
    const dome = new THREE.Mesh(new THREE.SphereGeometry(260,32,20),new THREE.ShaderMaterial({
      side:THREE.BackSide, depthWrite:false, defines:{HAS_SKY:own?.box?1:0,BLACK:own && !own.box?1:0},
      uniforms:{...skyUniforms(own),horizon:{value:new THREE.Color(look[1])}, zenith:{value:new THREE.Color(look[2])},exposure},
      vertexShader:`
        varying vec3 ray;
        void main() {
          ray = position;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
        }`,
      fragmentShader:`
        uniform vec3 horizon, zenith;
        uniform float exposure;
        varying vec3 ray;
        #if HAS_SKY == 1
          ${readSky}
        #endif
        void main() {
          vec3 d = normalize(ray);
          #if HAS_SKY == 1
            vec3 col = skyColour(d);
          #elif BLACK == 1
            vec3 col = vec3(0.);
          #else
          float glow = pow(max(0.,dot(d,normalize(vec3(-.5,.28,-1.)))),16.);
          vec3 col = mix(horizon,zenith,smoothstep(-.045,.53,d.y)) + .35 * glow;
          #endif
          gl_FragColor = vec4(col * exposure,1.);
          #include <colorspace_fragment>
        }`
    }));
    dome.renderOrder = -1;
    return dome;
  }

  // A place's profile also sets how strong the sky is.
  function skyPower(own, grade) {
    if (!own?.box || !grade.light?.skyboxTint) return;
    const power = quality.toLinear(grade.light.skyboxExposure ?? 1)*4.5947938;
    own.tint = linear(grade.light.skyboxTint).multiplyScalar(power).toArray();
  }

  const time = {value:0};
  async function arrange({scene:geometry,parser}, id, look, ownSky) {
    const meshes = [], replaces = new Map(), extras = parser.json.extras || {};
    geometry.traverse(node => { if (node.isMesh) meshes.push(node); });
    if (!meshes.length) throw new Error("Missing stage geometry");
    // The Cage's platform is 1000 world units from the scene origin.
    geometry.position.x = id === "bg002001" ? 1000 : 0;
    if (id === "fd026001") geometry.position.set(1.65,7.09,-.35);
    if (places.has(id)) {
      // The nearest surface from above may be a canopy, a ceiling, or another
      // floor of the same tower. Use the measured height at the route point.
      geometry.position.copy(places.get(id));
    } else {
      geometry.updateMatrixWorld(true);
      const ray = new THREE.Raycaster(new THREE.Vector3(0,2,0),new THREE.Vector3(0,-1,0),0,4);
      const floor = ray.intersectObjects(meshes,false)[0];
      if (floor) geometry.position.y -= floor.point.y;
    }
    // Where the figure stands, in the set's space and in Unity's.
    const centre = geometry.position.clone().negate(), at = new THREE.Vector3(-centre.x,centre.y,centre.z);
    const grade = profile(extras.grades,at), around = await surroundings(parser,extras.reflections,at);
    const light = lighting(extras,grade,around);
    for (const mesh of meshes) {
      const mat = mesh.material;
      if (!replaces.has(mat)) replaces.set(mat,surface(mat,light));
      mesh.material = replaces.get(mat);
      mesh.receiveShadow = true;
    }
    replaces.forEach((_,m) => m.dispose());
    if (layered.has(id)) distances(meshes);
    const side = quality.high ? 2048 : 1024, shades = sunShadows(renderer,meshes,light.sunWay.value,centre,side);
    for (const name of ["Near","Far"]) {
      light["shade"+name].value = shades["shade"+name].depthTexture;
      light["to"+name].value.copy(shades["to"+name]);
    }
    light.shadeSide.value = side;
    const group = new THREE.Group(), solid = {value:null}, solidSize = {value:new THREE.Vector2()}, lens = {value:new THREE.Vector4()};
    const {hazeColour,hazeDensity,lowColour,low,sunWay,sunColour} = light, behind = {value:null};
    const air = await effects(parser,extras.effects,at,{time,exposure,solid,solidSize,lens,view:behind,hazeColour,hazeDensity,lowColour,low,sunWay,sunColour},view.layer,quality.high ? 24000 : 9000,hazeCode);
    if (air) geometry.add(air);
    skyPower(ownSky,grade);
    group.add(geometry,sky(look,ownSky));
    // Some sets go on for a kilometre, and one has a moon at seventeen. See as far as they reach.
    const corner = new THREE.Vector3(), box = new THREE.Box3();
    let reach = 0;
    for (const mesh of meshes) {
      mesh.geometry.boundingBox || mesh.geometry.computeBoundingBox();
      box.copy(mesh.geometry.boundingBox);
      reach = Math.max(reach,corner.set(Math.max(centre.x-box.min.x,box.max.x-centre.x),Math.max(centre.y-box.min.y,box.max.y-centre.y),Math.max(centre.z-box.min.z,box.max.z-centre.z)).length());
    }
    group.rotation.y = look[0];
    // Not userData: three.js copies that with every clone.
    group.stage = {drifts:!!air || [...replaces.values()].some(m => m.userData.drifts), own:[shades.shadeNear,shades.shadeFar,shades.shadeNear.depthTexture,shades.shadeFar.depthTexture],
      grade, geometry, air, solid, solidSize, lens, behind, reach, particles:air?.userData.count || 0};
    return group;
  }

  // Draw the set through its profile, with the particles after everything solid.
  function paintSet(through, scene, camera, group, options = {}) {
    const {geometry,air,solid,solidSize,lens,behind} = group.stage, set = options.shot || geometry;
    set.updateWorldMatrix(true,false);
    camera.updateMatrixWorld();
    viewpoint.value.setFromMatrixPosition(camera.matrixWorld).applyMatrix4(set.matrixWorld.clone().invert());
    through.render(scene,camera,{...options,particles:!!air,sharp:!!air?.userData.sharp,prepare:(depth,small,view) => {
      const e = camera.projectionMatrix.elements;
      solid.value = depth;
      behind.value = view;
      solidSize.value.set(1/small.width,1/small.height);
      lens.value.set(e[14],e[10],1/scale.value,0);
    }});
    if (air) solid.value = behind.value = null;
  }
  // The studio lights on the figure are matched to the profile, so that its costume keeps its own colours.
  const lamps = scene.children.filter(l => l.isLight).map(l => [l,l.intensity]);
  // How much light a profile needs to show a middling one, against none at all.
  function need(grade) {
    if (!grade?.colour) return 1;
    const shown = grader(grade.colour), power = 2**(grade.colour.postExposure ?? 0), want = .3;
    let low = .02, high = 6;
    for (let i=0;i<24;i++) {
      const v = (low+high)/2, [r,g,b] = shown([v*power,v*power,v*power]);
      if (.2126*r+.7152*g+.0722*b < want) low = v; else high = v;
    }
    return Math.min(4,Math.max(.3,low/want));
  }
  function matchFigure(grade) {
    const gain = need(grade);
    for (const [lamp,power] of lamps) lamp.intensity = power*gain;
  }

  // This small, fully modelled turntable is also available on a partial install.
  function turntable() {
    const group = new THREE.Group(), look = looks.studio;
    const ivory = new THREE.MeshStandardMaterial({color:0xe0d8bc,roughness:.75});
    const brass = new THREE.MeshStandardMaterial({color:0x94794b,roughness:.5,metalness:.34});
    const floor = new THREE.Mesh(new THREE.CylinderGeometry(14,14,.16,96),new THREE.MeshStandardMaterial({color:0xc9c0ab,roughness:.9}));
    floor.receiveShadow = true;
    floor.position.y = -.08;
    group.add(floor,sky(look));
    for (const radius of [1.6,1.68,3.6,3.75,8.9]) {
      const circle = new THREE.Mesh(new THREE.TorusGeometry(radius,.013,6,108),brass);
      circle.rotation.x = Math.PI*.5;
      group.add(circle);
    }
    const column = new THREE.CylinderGeometry(.27,.32,7,12);
    const base = new THREE.CylinderGeometry(.4,.44,.27,12);
    for (let i=0;i<20;i++) {
      const a = Math.PI*(i+.5)/10;
      const upright = new THREE.Mesh(column,ivory), foot = new THREE.Mesh(base,brass);
      upright.position.set(9*Math.cos(a),3.5,9*Math.sin(a));
      foot.position.set(upright.position.x,.135,upright.position.z);
      group.add(upright,foot);
    }
    return group;
  }

  const sun = new THREE.Vector3(2.5,4.2,1.8);
  function fit() {
    room.position.copy(feet);
    keyLight.position.copy(feet).addScaledVector(sun, height);
    keyLight.target.position.copy(feet);
    const shadowCam = keyLight.shadow.camera, d = Math.max(height*1.38,wide*1.15);
    Object.assign(shadowCam,{left:-d,right:d,top:d,bottom:-d,near:height*.05-wide,far:height*9+wide});
    shadowCam.updateProjectionMatrix();
    scale.value = height / 2;
    room.scale.setScalar(scale.value);
    animate.settled?.();
    // The living room walls sit just under 10 units from the centre.
    // Leave room for the lower edge of the frustum before the floor ends.
    const reach = current?.id === "fd005003" ? 11.5 : current?.id === "studio" ? 14 : Infinity;
    limitZoom(reach * scale.value);
    camera.far = Math.max(distance*20, scale.value * Math.max(300,(current?.group?.stage?.reach || 0) + 20));
    camera.updateProjectionMatrix();
  }
  // Render each visible choice once, using the same WebGL context and
  // shaders as the main stage. Never keep a second gallery of rooms in RAM.
  const shots = $("#af-sets"), photos = $("#af-photos"), sources = $$("button[data-source]");
  const filters = $(".set-filter"), group = $("#set-group"), search = $("#set-search");
  const choices = $$("button", shots), skies = $("#af-skies"), skyChoices = skies ? $$("button",skies) : [];
  function filter() {
    const text = search.value.trim().toLocaleLowerCase();
    let count = 0;
    for (const b of choices) {
      const full = b.textContent + " " + b.dataset.setting;
      b.hidden = (!!group.value && group.value !== b.dataset.group) || !full.toLocaleLowerCase().includes(text);
      if (!b.hidden) count++;
    }
    shots.scrollTop = 0;
    $("#no-sets").hidden = count > 0;
  }
  if (filters) {
    for (const opt of Array.from(group.options)) {
      const count = choices.filter(b => !opt.value || b.dataset.group === opt.value).length;
      opt.textContent += " · " + count;
      opt.disabled = !count;
    }
    group.addEventListener("change",filter);
    search.addEventListener("input",filter);
  }
  const angle = $("#af-angle"), zoom = $("#af-zoom"), front = $(".af-angle"), crop = $(".af-zoom");
  // Fit complete thumbnail rows, including the captions, in both orientations.
  const layout = new ResizeObserver(entries => {
    for (const {target,contentRect} of entries) {
      const tile = $("button:not([hidden])",target);
      if (!tile || !contentRect.height || !tile.offsetWidth) continue;
      const gap = parseFloat(getComputedStyle(target).rowGap);
      const ideal = Math.max(tile.offsetWidth / 2.2 + 29,67);
      const rows = Math.max(1,Math.round((contentRect.height+gap)/(ideal+gap)));
      target.style.gridAutoRows = Math.max(54,(contentRect.height+gap)/rows-gap)+"px";
    }
  });
  [shots,photos,skies].filter(Boolean).forEach(section => layout.observe(section));
  const previews = new Set();
  let producing = false, previewTarget, gradedTarget;
  const width = 256, panelHeight = 116;
  const sample = new THREE.Scene(), still = new THREE.PerspectiveCamera(36,width/panelHeight,.1,20000);
  const sunlight = new THREE.DirectionalLight(0xfff6dd,1.6);
  sunlight.position.set(2,3,1);
  sample.add(new THREE.HemisphereLight(0xffffff,0x867962,2.2),sunlight);
  const picture = document.createElement("canvas");
  picture.width = width; picture.height = panelHeight;
  const brush = picture.getContext("2d");
  const pixels = new Uint8Array(width * panelHeight * 4);
  const miniature = brush.createImageData(width,panelHeight);
  const cacheKey = b => "set-preview-5-" + (b.dataset.sky ? "sky-" + b.dataset.sky : b.dataset.setting);
  function showPreview(button,data) {
    const holder = $("i",button);
    const image = new Image();
    image.alt = "";
    image.src = data;
    holder.replaceChildren(image);
    holder.classList.add("af-drawn");
    previews.delete(button);
  }
  function renderPreview(button,group) {
    if (!button.isConnected || $("i img",button)) return;
    const shot = group ? group.clone() : grid.clone();
    shot.visible = true;
    if (!group) {
      shot.position.y = 0;
      shot.scale.set(1.7,1,1.7);
    } else shot.rotation.y = looks[button.dataset.sky || button.dataset.setting][0];
    // Another sky may be in place. The picture of a set shows its own.
    if (group?.dress) {
      group.children.forEach((part,i) => { shot.children[i].visible = part !== group.dress; });
      shot.traverse(o => { if (o.material?.defines?.SKY_SURFACE) o.visible = true; });
    }
    still.position.set(0,group?1.8:2.6,4.5);
    still.lookAt(0,button.dataset.sky ? 3.05 : group ? 1.05 : .12,0);
    sample.background = original;
    sample.add(shot);
    const previous = renderer.getRenderTarget(), origin = feet.clone(), oldScale = scale.value, power = exposure.value;
    try {
      subject.value = false;
      feet.set(0,0,0); scale.value = 1; exposure.value = 1;
      previewTarget ||= new THREE.WebGLRenderTarget(width,panelHeight,{colorSpace:THREE.SRGBColorSpace});
      const {grade,geometry} = group?.stage || {};
      if (grade) {
        gradedTarget ||= new THREE.WebGLRenderTarget(width,panelHeight,{depthBuffer:false});
        smallView.use(grade);
        paintSet(smallView,sample,still,group,{target:gradedTarget,shot:shot.children[group.children.indexOf(geometry)]});
        renderer.setRenderTarget(gradedTarget);
      } else {
        renderer.setRenderTarget(previewTarget);
        renderer.render(sample,still);
      }
      renderer.readRenderTargetPixels(grade ? gradedTarget : previewTarget,0,0,width,panelHeight,pixels);
      const stride = width*4;
      for (let y=0;y<panelHeight;y++) {
        const row = (panelHeight-y-1)*stride;
        miniature.data.set(pixels.subarray(row,row+stride),y*stride);
      }
      brush.putImageData(miniature,0,0);
      const url = picture.toDataURL("image/jpeg",.87);
      showPreview(button,url);
      store(cacheKey(button),url);
    } finally {
      sample.remove(shot);
      renderer.setRenderTarget(previous);
      subject.value = true;
      feet.copy(origin);
      exposure.value = power;
      scale.value = oldScale;
    }
  }
  const dropSky = own => { own?.box?.dispose(); own?.box?.image.forEach(i => i.close()); };
  // One set's sky on its own, as it looks there: {own, grade}.
  async function fetchSky(button,signal) {
    const key = button.dataset.sky, response = await fetch(button.dataset.file,{signal});
    if (!response.ok) throw new Error("Sky not available");
    const {parser} = await loader.parseAsync(await response.arrayBuffer(),""), own = await ownSky(parser);
    const at = (places.get(key) || new THREE.Vector3()).clone().negate();
    at.x *= -1;
    const grade = profile(parser.json.extras.grades,at);
    skyPower(own,grade);
    return {own,grade};
  }
  // The sky behind the set in view: another set's, or with none, its own again. It keeps the side it shows
  // at home, and the brightness it has there.
  function dress(group,key,other) {
    if (group.dress) { group.remove(group.dress); dispose(group.dress); }
    group.dress = null;
    if (other) {
      const power = need(group.stage?.grade) / need(other.grade);
      other.own.tint = other.own.tint.map(v => v*power);
      group.dress = sky(looks[key],other.own);
      group.dress.rotation.y = looks[other.key][0] - looks[key][0];
      group.add(group.dress);
    }
    for (const part of group.children) if (part.renderOrder === -1) part.visible = !other || part === group.dress;
    group.traverse(o => { if (o.material?.defines?.SKY_SURFACE) o.visible = !other; });
  }
  let skyRequest = 0;
  const skyFor = key => skyChoices.find(b => b.dataset.sky && b.dataset.sky === store("sky-" + key));
  function showSky() {
    const chosen = current?.group && skyFor(current.id);
    for (const b of skyChoices) b.setAttribute("aria-pressed",String(chosen ? b === chosen : !b.dataset.sky && !!current?.group));
    // The first choice, the set's own sky, carries the picture of the set.
    const own = $("i",skyChoices[0]), picture = $("i img",presets.find(b => b.dataset.setting === current?.id));
    if (own && picture) { own.replaceChildren(picture.cloneNode()); own.classList.add("af-drawn"); }
  }
  async function wear(button) {
    if (!current?.group) {
      const last = choices.find(b => b.dataset.setting === store("stage-3d"));
      await select(last && last.dataset.setting !== "plain" ? last : choices[0],true);
    }
    const group = current?.group, key = current?.id, id = ++skyRequest;
    if (!group) return;
    warning.hidden = true;
    button.setAttribute("aria-busy","true");
    try {
      const other = button.dataset.sky ? {key:button.dataset.sky,...await fetchSky(button)} : null;
      if (id !== skyRequest || current?.group !== group) return dropSky(other?.own);
      store("sky-" + key,button.dataset.sky);
      dress(group,key,other);
      showSky();
      redraw();
    } catch (error) {
      console.warn("Unable to display sky",button.dataset.sky,error);
      warning.textContent = words.noSky;
      warning.hidden = false;
    } finally {
      button.removeAttribute("aria-busy");
    }
  }
  for (const b of skyChoices) b.addEventListener("click",() => wear(b));

  // The set in view can have its textures at full size. Thumbnails always use the small ones.
  async function loadSet(button,signal,full=false) {
    const key = button.dataset.setting, small = button.dataset.environment, url = small && full ? small + "&detail=full" : small;
    if (!url) return key === "studio" ? turntable() : null;
    const response = await fetch(url,{signal});
    if (!response.ok) throw new Error("Stage not available");
    const data = await response.arrayBuffer();
    if (signal?.aborted) return null;
    const result = await loader.parseAsync(data,"");
    let own;
    const drop = () => dropSky(own);
    try {
      await layerMaps(result);
      own = signal?.aborted ? null : await ownSky(result.parser);
      if (signal?.aborted) { dispose(result.scene); drop(); return null; }
      const group = await arrange(result,key,looks[key],own);
      if (signal?.aborted) { dispose(group); return null; }
      return group;
    } catch (error) {
      drop();
      dispose(result.scene);
      throw error;
    }
  }
  async function nextPreview() {
    if (producing || pending || shots.hidden && (!skies || skies.hidden) || document.hidden || !previews.size) return;
    if (phone.matches && (!isOpen() || frame.classList.contains("af-moving") || performance.now() < quietUntil)) return;
    const b = previews.values().next().value;
    previews.delete(b);
    producing = true;
    let spare;
    try {
      if (b.dataset.sky) {
        const {own,grade} = await fetchSky(b), empty = new THREE.Group();
        spare = new THREE.Group();
        spare.add(empty,sky(looks[b.dataset.sky],own));
        spare.stage = {grade,geometry:empty};
        renderPreview(b,spare);
      } else if (current?.id === b.dataset.setting) renderPreview(b,current.group);
      else {
        spare = await loadSet(b);
        renderPreview(b,spare);
      }
    } catch (_) {
      // A failed preview must not block the actual scene or the other choices.
      $("i",b).classList.add("af-failed");
    } finally {
      dispose(spare);
      producing = false;
      requestAnimationFrame(nextPreview);
    }
  }
  const watch = root => new IntersectionObserver(entries => {
    for (const e of entries) {
      if (e.isIntersecting && !$("img",e.target)) previews.add(e.target);
      else previews.delete(e.target);
    }
    nextPreview();
  },{root,rootMargin:"50px 0px"});
  for (const [section,list] of [[shots,choices],[skies,skyChoices.filter(b => b.dataset.sky)]]) {
    const visible = section && watch(section);
    for (const b of list) {
      const cached = store(cacheKey(b));
      if (cached?.startsWith("data:image/jpeg;base64,")) showPreview(b,cached);
      else visible.observe(b);
    }
  }
  document.addEventListener("visibilitychange",nextPreview);

  let source = "sets";
  function showSource(kind) {
    const photo = kind === "photos";
    source = kind;
    shots.hidden = kind !== "sets";
    if (filters) {
      filters.hidden = shots.hidden;
      $("#no-sets").hidden = shots.hidden || choices.some(b => !b.hidden);
    }
    if (photos) photos.hidden = !photo;
    if (skies) skies.hidden = kind !== "skies";
    front.hidden = photo;
    if (crop) crop.hidden = !photo;
    for (const tab of sources) tab.setAttribute("aria-pressed",String(tab.dataset.source === kind));
    if (kind === "skies") { showSky(); nextPreview(); }
  }
  for (const tab of sources) tab.addEventListener("click",() => {
    const photo = tab.dataset.source === "photos", section = photo?photos:shots;
    if (tab.dataset.source === "skies") return showSource("skies");
    if (!section.hidden) return;
    const key = store(photo?"stage-photo":"stage-3d");
    const button = $$("button",section).find(b=>b.dataset.setting===key) || $("button",section);
    select(button,true);
  });
  function adjust() {
    $(".af-angle output").textContent = angle.value+"°";
    if (zoom) $(".af-zoom output").textContent = zoom.value+"%";
    if (current?.group) current.group.rotation.y = looks[current.id][0]+THREE.MathUtils.degToRad(+angle.value);
    animate.settled?.();
    redraw();
  }
  for (const control of [angle,zoom]) if (control) {
    control.value = store(control.id) || control.defaultValue;
    control.addEventListener("input",() => {store(control.id,control.value);adjust();});
  }

  // A photograph is an explicit alternative, never a substitute for a
  // missing 3D scene. Crop in texture space so rotation and PNG capture agree.
  const imageLayer = new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.ShaderMaterial({
    depthWrite:false, depthTest:false, uniforms:{
      photo:{value:null}, offset:{value:new THREE.Vector2()}, repeat:{value:new THREE.Vector2(1,1)},
      report:{value:false}, exposure
    },
    vertexShader:`
      varying vec2 st;
      void main() {
        st = uv;
        gl_Position = vec4(position.xy,1.,1.);
      }`,
    fragmentShader:`
      uniform sampler2D photo;
      uniform vec2 offset, repeat;
      uniform bool report;
      uniform float exposure;
      varying vec2 st;
      void main() {
        vec3 rgb = texture2D(photo,st*repeat + offset).rgb;
        float glow = 1. - smoothstep(.02,.75,distance(st,vec2(.5,.56)));
        // Lift the black inks in Reports so dark costumes stay readable.
        rgb = mix(rgb,vec3(.87,.79,.63),report ? .13+.23*glow : .065*glow);
        gl_FragColor = vec4(rgb * (.68+.32*glow) * exposure,1.);
        #include <colorspace_fragment>
      }`
  }));
  imageLayer.renderOrder = -1;
  imageLayer.frustumCulled = false;
  imageLayer.visible = false;
  const photoStyle = imageLayer.material.uniforms;
  scene.add(imageLayer);
  const contact = new THREE.Mesh(new THREE.CircleGeometry(1,40),new THREE.ShaderMaterial({
    transparent:true,depthWrite:false,side:THREE.DoubleSide,
    vertexShader:`
      varying vec2 st;
      void main() {
        st=position.xy;
        gl_Position=projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec2 st;
      void main() {
        gl_FragColor=vec4(.018,.015,.012,.48*exp(-4.*dot(st,st)));
        #include <colorspace_fragment>
      }`
  }));
  contact.rotation.x = -Math.PI/2;
  contact.scale.set(.92,.54,1);
  contact.visible = false;
  room.add(contact);
  async function photograph(button) {
    const image = new Image();
    image.src = quality.high ? button.dataset.picture.replace("/image/view/","/image/full/") : button.dataset.picture;
    await image.decode();
    const tex = new THREE.Texture(image);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    return tex;
  }
  function framePhoto(tex) {
    const ratio = camera.aspect * tex.image.height / tex.image.width;
    const drift = root.dataset.motion !== "off";
    const amount = (drift ? .975 : 1) * 100 / +zoom.value;
    const w = Math.min(1,ratio) * amount, h = Math.min(1,1/ratio) * amount;
    const t = time.value * 1000;
    photoStyle.repeat.value.set(w,h);
    photoStyle.offset.value.set((1-w)*.5+(drift?Math.sin(t/11000)*.011:0),(1-h)*.5+(drift?Math.sin(t/14800)*.009:0));
  }

  function illuminate() {
    meter.textContent = light.value + "%";
    exposure.value = Math.pow(+light.value/100,2);
    if (current?.id === "plain") scene.background = original.clone().multiplyScalar(exposure.value);
    redraw();
  }
  function install(button,group,remember,picture=null) {
    const id = button.dataset.setting;
    if (current?.group) {
      room.remove(current.group);
      dispose(current.group);
    }
    current?.picture?.dispose();
    current = {id,group,picture};
    if (remember) window.BunkerView?.previewMotion();
    showSource(picture ? "photos" : source === "skies" ? source : "sets");
    angle.disabled = id === "plain";
    adjust();
    if (group) room.add(group);
    photoStyle.photo.value = picture;
    photoStyle.report.value = id === "report";
    imageLayer.visible = contact.visible = !!picture;
    scene.background = original;
    renderer.shadowMap.enabled = keyLight.castShadow = !!group;
    grid.visible = !group && !picture;
    rim.visible = !!group;
    if (group) rim.color.set(looks[id][1]);
    view.use(group?.stage?.grade);
    matchFigure(group?.stage?.grade);
    stage.dataset.environment = id;
    for (const b of presets) b.setAttribute("aria-pressed", String(button === b));
    if (remember) {
      store("stage",id);
      store(picture?"stage-photo":"stage-3d",id);
    }
    illuminate();
    fit();
    showSky();
  }
  async function select(button,remember,again=false) {
    const id = ++request, isPhoto = !!button.dataset.picture, key = button.dataset.setting;
    showSource(isPhoto ? "photos" : source === "skies" && again ? source : "sets");
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    warning.hidden = true;
    save.disabled = true;
    for (const b of presets) b.removeAttribute("aria-busy");
    button.setAttribute("aria-busy","true");
    const loading = setTimeout(() => {
      if (id === request) {
        warning.textContent = words.preparingStage;
        warning.hidden = false;
      }
    },300);
    try {
      if (key === current?.id && !again) return;
      const group = isPhoto ? null : await loadSet(button,controller.signal,quality.high);
      const chosen = group && skyFor(key);
      if (chosen) try {
        dress(group,key,{key:chosen.dataset.sky,...await fetchSky(chosen,controller.signal)});
      } catch (_) {} // the set's own sky then
      const picture = isPhoto ? await photograph(button) : null;
      if (id !== request) {
        dispose(group);
        picture?.dispose();
        return;
      }
      install(button,group,remember,picture);
      if (!picture) previews.add(button);
      warning.hidden = true;
    } catch (error) {
      if (id !== request) return;
      install(studio,turntable(),false);
      console.warn("Unable to display 3D stage",key,error);
      warning.textContent = words.unavailable;
      warning.hidden = false;
    } finally {
      clearTimeout(loading);
      if (id === request) {
        pending = null;
        button.removeAttribute("aria-busy");
        save.disabled = !window.archiveViewer?.model;
        requestAnimationFrame(nextPreview);
      }
    }
  }
  light.value = store("stage-light") || "100";
  light.addEventListener("input",() => {
    store("stage-light",light.value);
    illuminate();
  });
  for (const b of presets) b.addEventListener("click",() => select(b,true));
  const initial = presets.find(b=>b.dataset.setting === store("stage")) || presets[0];
  select(initial,false);

  function animate(delta = 0) {
    // A picture settles with the page after a moment. In a set, fire and cloth go on as the figure does.
    const quiet = current?.picture ? "v-rest" : "v-suspended";
    const moving = root.dataset.motion !== "off" && !root.classList.contains(quiet);
    if (moving) time.value += delta;
    if (current?.picture) { framePhoto(current.picture); return moving; }
    if (!current?.group) return false;
    // Keep the dome centred while panning. The set remains fixed in world space.
    for (const dome of current.group.children) if (dome.renderOrder === -1) {
      dome.position.copy(camera.position).sub(feet).divideScalar(scale.value);
      dome.position.applyAxisAngle(up,-current.group.rotation.y);
    }
    return moving && !!current.group.stage?.drifts;
  }
  const up = new THREE.Vector3(0,1,0);
  // After the detail changes, the set or picture in view is fetched again. The old one stays until then.
  animate.reload = () => {
    const button = presets.find(b => b.hasAttribute("aria-busy")) || presets.find(b => b.dataset.setting === current?.id);
    if (button?.dataset.environment || button?.dataset.picture) select(button,false,true);
  };
  // Nothing is ever drawn below the screen's own pixels to gain speed: that is the High detail button's to say.
  // Its extra pixels stop at what a graphics chip has memory for.
  const MOST = matchMedia("(pointer:coarse)").matches ? 4e6 : 8.5e6;
  const drawn = new THREE.Vector2();
  animate.paint = () => {
    const {stage} = current?.group || {};
    if (!stage?.grade) return renderer.render(scene,camera);
    renderer.getDrawingBufferSize(drawn);
    const own = Math.min(1,devicePixelRatio/renderer.getPixelRatio()), size = Math.max(own,Math.min(1,Math.sqrt(MOST/(drawn.x*drawn.y))));
    paintSet(view,scene,camera,current.group,{size,samples:renderer.getPixelRatio()*size > devicePixelRatio*1.4 ? 2 : 4});
  };
  // How high the set's ground is there, or null where it has none. From above, so that steps count.
  const drop = new THREE.Raycaster(), down = new THREE.Vector3(0,-1,0);
  animate.ground = (x,z) => {
    const {geometry} = current?.group?.stage || {}, solid = [];
    if (!geometry) return null;
    geometry.updateWorldMatrix(true,true);
    geometry.traverse(o => { if (o.isMesh && o.visible && o.material.colorWrite && !o.material.transparent && !o.material.defines?.SKY_SURFACE) solid.push(o); });
    drop.set(new THREE.Vector3(x,feet.y+1.5*scale.value,z),down);
    drop.far = 4.5*scale.value;
    return drop.intersectObjects(solid,false)[0]?.point.y ?? null;
  };
  Object.defineProperty(animate,"environment",{get:()=>current?.group});
  animate.frame = (box,range,spread = 0) => {
    if (!pending) save.disabled = false;
    const size = box.getSize(new THREE.Vector3());
    box.getCenter(feet);
    feet.y = box.min.y;
    height = Math.max(.001,size.y,Math.max(size.x,size.z)*.64);
    grid.position.y = feet.y;
    distance = range;
    wide = spread;
    fit();
  };
  return animate;
};
