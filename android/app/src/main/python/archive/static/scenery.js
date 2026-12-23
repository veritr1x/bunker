/* A single Three.js scene for the figure, the room and the saved PNG.
   Only the selected room is decoded. Classic retains its original grid. */
window.archiveStudio = (THREE, scene, grid, stage, renderer, words, camera, keyLight, GLTFLoader, limitZoom, redraw) => {
  "use strict";
  const {root,store,$,$$} = window.BunkerView;
  const presets = $$(".af-scenes button"), light = $("#af-light"), meter = $(".af-brightness output");
  const tabs = $$(".af-controls button[aria-controls]"), warning = $(".af-studio-error",stage);
  const studio = presets.find(b => b.dataset.setting === "studio"), save = $("#snapshot");
  const original = scene.background;
  const loader = new GLTFLoader();
  const feet = new THREE.Vector3();
  const exposure = {value:1}, scale = {value:1}, subject = {value:true};
  const room = new THREE.Group();
  scene.add(room);
  let current, pending, request = 0, distance = 4, height = 2;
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
      for (const tex of [mat.map,mat.aoMap,mat.uniforms?.albedo?.value,mat.uniforms?.atlas?.value]) {
        if (!tex) continue;
        disposable.add(tex);
        if (tex.image?.close) bitmaps.add(tex.image);
      }
    });
    disposable.forEach(v => v.dispose());
    bitmaps.forEach(b => b.close());
  }

  // Combined surfaces carry colour in uv and the original baked lights
  // in uv1. Both sets of coordinates are part of the installed mesh.
  function surface(material, look) {
    const {map,aoMap,alphaTest} = material;
    if (map) map.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
    return new THREE.ShaderMaterial({
      side:THREE.DoubleSide, lights:true,
      defines:{HAS_COLOUR:map?1:0,HAS_ATLAS:aoMap?1:0,SKY_SURFACE:/^mt_(universe|planet)/.test(material.name)?1:0},
      uniforms:{
        ...THREE.UniformsUtils.clone(THREE.UniformsLib.lights),
        albedo:{value:map}, atlas:{value:aoMap}, cut:{value:alphaTest || 0},
        horizon:{value:new THREE.Color(look[1])}, tint:{value:new THREE.Color(look[3])},
        depthRange:{value:look[4]}, bounce:{value:look[5]}, feet:{value:feet}, unit:scale, exposure, subject
      },
      vertexShader:`

        #include <common>
        #include <shadowmap_pars_vertex>
        varying vec2 st, lightST;
        varying vec3 point, direction;
        void main() {
          st = uv;
          #ifdef USE_UV1
            lightST = uv1;
          #else
            lightST = uv;
          #endif
          direction = normalize(mat3(modelMatrix) * normal);
          vec4 worldPosition = modelMatrix * vec4(position,1.);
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
        uniform sampler2D albedo, atlas;
        uniform vec3 horizon, tint, feet;
        uniform bool subject;
        uniform float exposure, unit, depthRange, bounce, cut;
        varying vec2 st, lightST;
        varying vec3 point, direction;
        void main() {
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
          if (eye.y < 0. && p.y < .1 && length(p.xz) < 3.) discard;
          vec4 colour = vec4(.56, .52, .46, 1.);
          #if HAS_COLOUR == 1
            colour = texture2D(albedo,st);
            if (colour.a < cut) discard;
          #endif
          #if SKY_SURFACE == 1
            gl_FragColor = vec4(colour.rgb * exposure,1.);
          #else
          float sun = max(dot(n, normalize(vec3(.6, .8, .3))), 0.);
          float sky = n.y * .5 + .5;
          vec3 fill = vec3(.66);
          #if HAS_ATLAS == 1
            fill = texture2D(atlas,lightST).rgb * bounce;
          #endif
          vec3 rgb = colour.rgb * (tint * (.28 + .48 * sky + .26 * sun) + fill);
          // Preserve detail in sunlit stone, snow and white fittings.
          rgb /= 1. + .48 * rgb;
          if (abs(p.y) < 2.) rgb *= .50 + .50 * getShadowMask();
          vec2 spread = (p.xz - vec2(.11,-.05)) * vec2(1.53, 2.64);
          float shade = .54 * exp(-dot(spread,spread)*1.2) + .24 * exp(-dot(spread,spread)*.29);
          if (subject) rgb *= 1. - shade * (1. - smoothstep(.04,.23,abs(p.y)));
          float fog = 1. - exp(-1.15 * pow(max(0.,length(p-eye)-1.) / depthRange,1.55));
          gl_FragColor = vec4(mix(rgb, horizon, fog) * exposure, 1.);
          #endif
          #include <colorspace_fragment>
        }`
    });
  }

  function sky(look) {
    const dome = new THREE.Mesh(new THREE.SphereGeometry(260,32,20),new THREE.ShaderMaterial({
      side:THREE.BackSide, depthWrite:false,
      uniforms:{horizon:{value:new THREE.Color(look[1])}, zenith:{value:new THREE.Color(look[2])},exposure},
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
        void main() {
          vec3 d = normalize(ray);
          float glow = pow(max(0.,dot(d,normalize(vec3(-.5,.28,-1.)))),16.);
          vec3 col = mix(horizon,zenith,smoothstep(-.045,.53,d.y)) + .35 * glow;
          gl_FragColor = vec4(col * exposure,1.);
          #include <colorspace_fragment>
        }`
    }));
    dome.renderOrder = -1;
    return dome;
  }

  // Drift is in scene units. Orbiting moves the particles in perspective
  // and the figure can pass in front of them.
  const time = {value:0};
  function atmosphere(id) {
    const snow = id === "bg007004", ash = id === "fd007004";
    const count = snow ? 780 : ash ? 350 : 190;
    const positions = new Float32Array(count*3);
    for (let i=0;i<count;i++) {
      const angle = 2*Math.PI*i*.618034;
      const r = 1.8 + ((i * .395081) % 1)*9;
      positions.set([r*Math.cos(angle),((i*.571211) % 1)*6,r*Math.sin(angle)],i*3);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position",new THREE.BufferAttribute(positions,3));
    const particles = new THREE.Points(geo,new THREE.ShaderMaterial({
      transparent:true, depthWrite:false,
      uniforms:{time, fall:{value:snow?-.42:ash ? .24 : .06},
                colour:{value:new THREE.Color(snow?0xffffff:ash?0xffbf66:0xffeabe)},
                size:{value:snow?3.6:2.8}},
      vertexShader:`
        uniform float time,fall,size;
        varying float alpha;
        void main() {
          vec3 point = position;
          point.y = mod(point.y + time * fall * (1. + .33*sin(point.x)),6.);
          point.x += sin(time*.65 + point.z) * .31;
          vec4 view = modelViewMatrix * vec4(point,1.);
          float depth = -view.z / length(modelMatrix[0].xyz);
          alpha = smoothstep(.07,.4,point.y) * smoothstep(1.6,3.9,depth)
                * (1.-smoothstep(7.,14.,depth)) * (.55 + .19*sin(position.x*3. + time));
          gl_Position = projectionMatrix * view;
          gl_PointSize = clamp(5.*size / max(depth,1.),1.,5.);
        }`,
      fragmentShader:`
        varying float alpha;
        uniform vec3 colour;
        void main() {
          float glow = 1. - smoothstep(.05,.5,distance(vec2(.5),gl_PointCoord));
          gl_FragColor = vec4(colour,alpha*glow);
          #include <colorspace_fragment>
        }`
    }));
    return particles;
  }

  function arrange(geometry, id, look) {
    const meshes = [], replaces = new Map();
    geometry.traverse(node => { if (node.isMesh) meshes.push(node); });
    if (!meshes.length) throw new Error("Missing stage geometry");
    // The Cage's platform is 1000 world units from the scene origin.
    geometry.position.x = id === "bg002001" ? 1000 : 0;
    if (id === "fd026001") geometry.position.set(-12.3,7.1,5.6);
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
    for (const mesh of meshes) {
      const mat = mesh.material;
      if (!replaces.has(mat)) replaces.set(mat,surface(mat,look));
      mesh.material = replaces.get(mat);
      mesh.receiveShadow = true;
    }
    replaces.forEach((_,m) => m.dispose());
    const group = new THREE.Group();
    group.add(geometry,sky(look));
    if (["bg007004","fd007004","bg007001","bg007002","bg007005","fd900002"].includes(id)) {
      group.add(atmosphere(id));
    }
    group.rotation.y = look[0];
    return group;
  }

  // This small, fully modelled turntable is also available on a partial install.
  function turntable() {
    const group = new THREE.Group(), look = looks.studio;
    const ivory = new THREE.MeshStandardMaterial({color:0xe0d8bc,roughness:.75});
    const brass = new THREE.MeshStandardMaterial({color:0x94794b,roughness:.5,metalness:.34});
    const floor = new THREE.Mesh(new THREE.CylinderGeometry(14,14,.16,96),surface({},look));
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
    const shadowCam = keyLight.shadow.camera, d = height * 1.38;
    Object.assign(shadowCam,{left:-d,right:d,top:d,bottom:-d,near:height*.05,far:height*9});
    shadowCam.updateProjectionMatrix();
    scale.value = height / 2;
    room.scale.setScalar(scale.value);
    // The living room walls sit just under 10 units from the centre.
    // Leave room for the lower edge of the frustum before the floor ends.
    const reach = current?.id === "fd005003" ? 11.5 : current?.id === "studio" ? 14 : Infinity;
    limitZoom(reach * scale.value);
    camera.far = Math.max(distance*20, scale.value * (current?.id === 'fd900002' || current?.id.startsWith("tw") ? 2100 : 300));
    camera.updateProjectionMatrix();
  }
  // Render each visible choice once, using the same WebGL context and
  // shaders as the main stage. Never keep a second gallery of rooms in RAM.
  const shots = $("#af-sets"), photos = $("#af-photos"), sources = $$("button[data-source]");
  const filters = $(".set-filter"), group = $("#set-group"), search = $("#set-search");
  const choices = $$("button", shots);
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
  [shots,photos].filter(Boolean).forEach(section => layout.observe(section));
  const previews = new Set();
  let producing = false, previewTarget;
  const width = 256, panelHeight = 116;
  const sample = new THREE.Scene(), still = new THREE.PerspectiveCamera(36,width/panelHeight,.04,2200);
  const sunlight = new THREE.DirectionalLight(0xfff6dd,1.6);
  sunlight.position.set(2,3,1);
  sample.add(new THREE.HemisphereLight(0xffffff,0x867962,2.2),sunlight);
  const picture = document.createElement("canvas");
  picture.width = width; picture.height = panelHeight;
  const brush = picture.getContext("2d");
  const pixels = new Uint8Array(width * panelHeight * 4);
  const miniature = brush.createImageData(width,panelHeight);
  const cacheKey = b => "set-preview-2-" + b.dataset.setting;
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
    } else shot.rotation.y = looks[button.dataset.setting][0];
    still.position.set(0,group?1.8:2.6,4.5);
    still.lookAt(0,group?1.05:.12,0);
    sample.background = original;
    sample.add(shot);
    const previous = renderer.getRenderTarget(), origin = feet.clone(), oldScale = scale.value, power = exposure.value;
    try {
      subject.value = false;
      feet.set(0,0,0); scale.value = 1; exposure.value = 1;
      previewTarget ||= new THREE.WebGLRenderTarget(width,panelHeight,{colorSpace:THREE.SRGBColorSpace});
      renderer.setRenderTarget(previewTarget);
      renderer.render(sample,still);
      renderer.readRenderTargetPixels(previewTarget,0,0,width,panelHeight,pixels);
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
  async function loadSet(button,signal) {
    const key = button.dataset.setting, url = button.dataset.environment;
    if (!url) return key === "studio" ? turntable() : null;
    const response = await fetch(url,{signal});
    if (!response.ok) throw new Error("Stage not available");
    const data = await response.arrayBuffer();
    if (signal?.aborted) return null;
    const result = await loader.parseAsync(data,"");
    if (signal?.aborted) { dispose(result.scene); return null; }
    try {
      return arrange(result.scene,key,looks[key]);
    } catch (error) {
      dispose(result.scene);
      throw error;
    }
  }
  async function nextPreview() {
    if (producing || pending || shots.hidden || document.hidden || !previews.size) return;
    if (phone.matches && (!isOpen() || frame.classList.contains("af-moving") || performance.now() < quietUntil)) return;
    const b = previews.values().next().value;
    previews.delete(b);
    producing = true;
    let spare;
    try {
      if (current?.id === b.dataset.setting) renderPreview(b,current.group);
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
  const visible = new IntersectionObserver(entries => {
    for (const e of entries) {
      if (e.isIntersecting && !$("img",e.target)) previews.add(e.target);
      else previews.delete(e.target);
    }
    nextPreview();
  },{root:shots,rootMargin:"50px 0px"});
  for (const b of $$("button",shots)) {
    const cached = store(cacheKey(b));
    if (cached?.startsWith("data:image/jpeg;base64,")) showPreview(b,cached);
    else visible.observe(b);
  }
  document.addEventListener("visibilitychange",nextPreview);

  function showSource(photo) {
    shots.hidden = photo;
    if (filters) {
      filters.hidden = photo;
      $("#no-sets").hidden = photo || choices.some(b => !b.hidden);
    }
    if (photos) photos.hidden = !photo;
    front.hidden = photo;
    if (crop) crop.hidden = !photo;
    for (const tab of sources) tab.setAttribute("aria-pressed",String((tab.dataset.source==="photos")===photo));
  }
  for (const tab of sources) tab.addEventListener("click",() => {
    const photo = tab.dataset.source === "photos", section = photo?photos:shots;
    if (!section.hidden) return;
    const key = store(photo?"stage-photo":"stage-3d");
    const button = $$("button",section).find(b=>b.dataset.setting===key) || $("button",section);
    select(button,true);
  });
  function adjust() {
    $(".af-angle output").textContent = angle.value+"°";
    if (zoom) $(".af-zoom output").textContent = zoom.value+"%";
    if (current?.group) current.group.rotation.y = looks[current.id][0]+THREE.MathUtils.degToRad(+angle.value);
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
    image.src = button.dataset.picture;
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
    showSource(!!picture);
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
    stage.dataset.environment = id;
    for (const b of presets) b.setAttribute("aria-pressed", String(button === b));
    if (remember) {
      store("stage",id);
      store(picture?"stage-photo":"stage-3d",id);
    }
    illuminate();
    fit();
  }
  async function select(button,remember) {
    const id = ++request, isPhoto = !!button.dataset.picture, key = button.dataset.setting;
    showSource(isPhoto);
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
      if (key === current?.id) return;
      const group = isPhoto ? null : await loadSet(button,controller.signal);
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
    const moving = root.dataset.motion !== "off" && !root.classList.contains("v-rest");
    if (moving) time.value += delta;
    if (current?.picture) { framePhoto(current.picture); return moving; }
    if (!current?.group) return false;
    // Keep the dome centred while panning. The set remains fixed in world space.
    const dome = current.group.children.find(obj=>obj.renderOrder === -1);
    if (dome) {
      dome.position.copy(camera.position).sub(feet).divideScalar(scale.value);
      dome.position.applyAxisAngle(up,-current.group.rotation.y);
    }
    return moving && current.group.children.some(obj => obj.isPoints);
  }
  const up = new THREE.Vector3(0,1,0);
  Object.defineProperty(animate,"environment",{get:()=>current?.group});
  animate.frame = (box,range) => {
    if (!pending) save.disabled = false;
    const size = box.getSize(new THREE.Vector3());
    box.getCenter(feet);
    feet.y = box.min.y;
    height = Math.max(.001,size.y,Math.max(size.x,size.z)*.64);
    grid.position.y = feet.y;
    distance = range;
    fit();
  };
  return animate;
};
