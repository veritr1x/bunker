/* Plays a story the game draws live. Each part has a timeline (scripts/live_scenes.py): pictures shown and faded,
   music and sounds, and cues where the timeline waits while its lines are read. One clock drives everything, so
   Pause holds the pictures, the words, the voice and the music together. */
(() => {
  "use strict";
  const stage = document.querySelector(".as-stage"), {icon, notify} = window.BunkerView || {};
  if (!stage || !icon) return;
  const $ = s => stage.querySelector(s), root = document.documentElement;
  const parts = JSON.parse(document.getElementById("reel").textContent);
  const frame = $(".as-frame"), board = $(".as-layers"), words = $(".as-words"), start = $(".as-start");
  const toggle = $("[data-toggle]"), seek = $("input"), count = $("output"), wide = $("[data-wide]");
  const list = [...document.querySelectorAll("[data-part]")];
  // Every line in order: which part and cue it belongs to.
  const lines = parts.flatMap((part, p) => part.cues.flatMap(([time, said], c) => said.map(line => ({...line, p, c, time}))));
  const first = parts.map((_, p) => lines.findIndex(line => line.p === p));
  const PAUSE = .45, SILENT = 1.2;  // seconds after a voice, and how much longer than reading time a silent line stays

  let part = -1, layers = [], time = 0, next = 0, speaking = false, wait = 0;
  let playing = false, begun = false, ending = false, busy = false, loading = 0, last = 0, songs = 0, noises = 0, quiet = 0;

  // ---- Sound -------------------------------------------------------------------
  // Two sets of loops: the music, and sounds that go on around it, such as rain. A sound played once is in neither.
  const voice = new Audio(), ahead = new Audio(), music = new Map(), around = new Map(), once = new Set();
  ahead.preload = "auto";
  let mixer, heard = 0, failed = 0;
  /** WebKit on iPhone ignores volume, so the level goes through a gain there. */
  function level(player, value) {
    player.volume = value;
    if (Math.abs(player.volume - value) < .01 && !player.gain) return;
    if (!player.gain) {
      mixer ||= new (window.AudioContext || window.webkitAudioContext)();
      player.gain = mixer.createGain();
      mixer.createMediaElementSource(player).connect(player.gain).connect(mixer.destination);
    }
    player.gain.gain.value = value;
  }
  const url = (player, path) => window.archiveAudio ? window.archiveAudio(player, path) : path;
  function aim(song, to, seconds) {
    song.to = to;
    song.speed = Math.abs(to - song.now) / seconds || 1;
  }
  /** Fades one of the two sets over to these tracks. */
  function listen(tracks, fade, set = music) {
    const wanted = new Map(tracks);
    for (const [path, song] of set) if (!wanted.has(path)) aim(song, 0, Math.max(fade, .9));
    for (const [path, volume] of wanted) {
      let song = set.get(path);
      if (!song) {
        song = {player: new Audio(), now: 0};
        song.player.loop = true;
        song.player.src = url(song.player, path);
        level(song.player, 0);
        set.set(path, song);
      }
      aim(song, volume, Math.max(fade, .3));
      if (playing) song.player.play().catch(() => {});
    }
  }
  const ONCE = 0, LOOP = 1;
  /** The loops around the music once a sound's signal has come: it starts, changes level, or stops. */
  function after(loops, [, path, kind, volume]) {
    if (kind !== ONCE) kind === LOOP || volume ? loops.set(path, volume) : loops.delete(path);
    return loops;
  }
  function noise(signal) {
    const [, path, kind, volume, fade] = signal;
    if (kind !== ONCE) {
      const now = new Map([...around].filter(([, song]) => song.to).map(([name, song]) => [name, song.to]));
      return listen(after(now, signal), fade, around);
    }
    const player = new Audio();
    player.src = url(player, path);
    level(player, volume);
    once.add(player);
    for (const over of ["ended", "error"]) player.addEventListener(over, () => once.delete(player));
    player.play().catch(() => {});
  }
  function mix(passed) {
    for (const set of [music, around]) for (const [path, song] of set) {
      if (song.now === song.to && song.to) continue;
      const step = passed * song.speed;
      song.now = song.now < song.to ? Math.min(song.to, song.now + step) : Math.max(song.to, song.now - step);
      level(song.player, song.now);
      if (!song.now && !song.to) { song.player.pause(); set.delete(path); }
    }
  }
  /** Called with playing already set: starts or holds every sound at once. */
  function sound() {
    if (playing) mixer?.resume();
    const others = [...music.values(), ...around.values()].map(song => song.player).concat(...once);
    for (const player of others) playing ? player.play().catch(() => {}) : player.pause();
    if (!playing) voice.pause();
    else if (speaking && !wait && voice.src) voice.play().catch(silent);
  }

  // ---- Pictures ----------------------------------------------------------------
  function open(p, then) {
    const turn = ++loading;
    part = p;
    list.forEach((item, i) => i === p ? item.setAttribute("aria-current", "true") : item.removeAttribute("aria-current"));
    layers = parts[p].layers.map(layer => {
      const el = document.createElement(layer.art ? "img" : "i");
      if (layer.art) {
        const [left, top, width, height] = layer.box;
        Object.assign(el.style, {left: left + "%", top: top + "%", width: width + "%", height: height + "%"});
        el.alt = "";
        el.src = layer.art;
      }
      if (layer.look) el.dataset.look = layer.look;
      return {...layer, el, shown: -1};
    });
    const ready = layers.filter(x => x.art).map(x => x.el.decode().catch(() => {}));
    // The first time, each picture is converted from the game's files. A broken one must not hold up the story.
    Promise.race([Promise.all(ready), new Promise(done => setTimeout(done, 9000))]).then(() => {
      if (turn !== loading) return;
      board.replaceChildren(...layers.map(x => x.el));
      frame.classList.remove("as-cut", "as-busy");
      then();
      draw();
      busy = false;
      // The next part's pictures are ready by the time it starts.
      for (const layer of parts[p + 1]?.layers || []) if (layer.art) new Image().src = layer.art;
    });
    busy = true;
    frame.classList.add("as-busy");
  }
  /** The value of [time, value] keys now, easing in and out between them. */
  function along(keys) {
    const coming = keys.findIndex(([when]) => when > time);
    if (coming === 0) return keys[0][1];
    if (coming < 0) return keys.at(-1)[1];
    const [[a, from], [b, to]] = [keys[coming - 1], keys[coming]], x = (time - a) / (b - a);
    return from + (to - from) * x * x * (3 - 2 * x);
  }
  function opacity(layer) {
    if (!layer.on.some(([from, to]) => time >= from && time <= to)) return 0;
    return layer.fade.length ? along(layer.fade) : 1;
  }
  function draw() {
    const {grey} = parts[part], lost = grey.length ? along(grey) : 0;  // flashbacks lose their colour
    board.style.filter = lost ? `grayscale(${lost})` : "";
    for (const layer of layers) {
      const value = opacity(layer);
      if (value === layer.shown) continue;
      layer.shown = value;
      layer.el.style.visibility = value ? "visible" : "hidden";
      layer.el.style.opacity = value;
    }
  }

  // ---- Words -------------------------------------------------------------------
  function clear() {
    speaking = false;
    voice.pause();
    voice.removeAttribute("src");
    words.dataset.empty = "";
  }
  /** Without a voice, a line stays as long as it takes to read. */
  function silent(error) {
    if (error?.name === "AbortError") return;
    voice.removeAttribute("src");
    wait = SILENT + words.textContent.length / 16;
    if (error && ++failed === 1 && !heard) notify?.(stage.dataset.error, "error");
  }
  function say(i) {
    const line = lines[i];
    next = i + 1;
    speaking = true;
    wait = 0;
    words.querySelector("strong").textContent = line.speaker;
    words.querySelector("p").innerHTML = line.text;
    delete words.dataset.empty;
    seek.value = i + 1;
    count.textContent = `${i + 1} / ${lines.length}`;
    if (!line.voice) return silent();
    voice.src = url(voice, line.voice);
    if (playing) voice.play().then(() => { heard++; }, silent);
    const coming = lines[i + 1]?.voice;
    if (coming) ahead.src = url(ahead, coming);
  }
  voice.addEventListener("ended", () => { wait = PAUSE; });
  voice.addEventListener("error", () => { if (voice.getAttribute("src")) silent(voice.error || {}); });

  // ---- The clock ---------------------------------------------------------------
  function tick(now) {
    if (!playing) return;
    const passed = Math.min(.1, (now - last) / 1000);
    last = now;
    mix(passed);
    if (quiet) {
      quiet = Math.max(0, quiet - passed);
      if (!quiet) follow();
    } else if (!busy) step(passed);
    if (playing) requestAnimationFrame(tick);
  }
  function step(passed) {
    if (speaking) {
      if (!wait) return;
      wait = Math.max(0, wait - passed);
      if (wait) return;
      const line = lines[next];
      if (line && line.p === part && line.c === lines[next - 1].c) return say(next);
      clear();
      return;
    }
    const line = lines[next], cue = line && line.p === part ? line.time : Infinity;
    time = Math.min(time + passed, cue, parts[part].end);
    const {music: played, sounds} = parts[part];
    while (songs < played.length && played[songs][0] <= time) listen(...played[songs++].slice(1));
    while (noises < sounds.length && sounds[noises][0] <= time) noise(sounds[noises++]);
    draw();
    if (time === cue) say(next);
    else if (time >= parts[part].end) {
      frame.classList.add("as-cut");
      quiet = .7;
    }
  }
  function follow() {
    listen([], 1.5, around);
    if (part + 1 < parts.length) return open(part + 1, () => { time = 0; songs = 0; noises = 0; });
    if (ending) return finish();
    ending = true;
    listen([], 1.5);
    quiet = 1.6;
  }
  function finish() {
    play(false);
    for (const set of [music, around]) {
      for (const song of set.values()) song.player.pause();
      set.clear();
    }
    begun = false;
    go(0, true);
    start.hidden = false;
  }

  // ---- Controls ----------------------------------------------------------------
  function play(on) {
    if (on === playing) return;
    playing = on;
    begun ||= on;
    start.hidden = begun;
    const label = on ? toggle.dataset.pause : toggle.dataset.play;
    toggle.title = label;
    toggle.setAttribute("aria-label", label);
    toggle.replaceChildren(icon(on ? "pause" : "play"));
    sound();
    if (on) { last = performance.now(); requestAnimationFrame(tick); }
  }
  /** Moves to a line; to the very start of its part when opening is set, so its pictures and music come in. */
  function go(i, opening = false) {
    i = Math.max(0, Math.min(lines.length - 1, i));
    const line = lines[i];
    quiet = 0;
    ending = false;
    clear();
    for (const player of once) player.pause();
    once.clear();
    const land = () => {
      time = opening ? 0 : line.time;
      songs = 0;
      const played = parts[line.p].music.filter(([when]) => when <= time);
      if (played.length && begun) listen(played.at(-1)[1], 1);
      songs = played.length && begun ? played.length : 0;
      const heard = begun ? parts[line.p].sounds.filter(([when]) => when <= time) : [];
      listen(heard.reduce(after, new Map()), .5, around);
      noises = heard.length;
      next = i;
      seek.value = i + 1;
      count.textContent = `${i + 1} / ${lines.length}`;
      if (!opening) say(i);
    };
    if (line.p === part && !busy) { frame.classList.remove("as-cut"); land(); draw(); }
    else open(line.p, land);
  }
  const at = () => speaking ? next - 1 : next;
  function move(by) {
    if (!begun) return play(true);
    if (by > 0 && at() + by >= lines.length) return;
    go(speaking || by < 0 ? at() + by : next);
  }
  start.addEventListener("click", event => { event.stopPropagation(); play(true); });
  frame.addEventListener("click", () => play(!playing));
  toggle.addEventListener("click", () => play(!playing));
  for (const button of stage.querySelectorAll("[data-move]")) button.addEventListener("click", () => move(+button.dataset.move));
  seek.addEventListener("change", () => { begun = true; start.hidden = true; go(seek.value - 1); });
  seek.addEventListener("input", () => { count.textContent = `${seek.value} / ${lines.length}`; });
  list.forEach((item, p) => item.addEventListener("click", () => { begun = true; go(first[p], true); play(true); }));
  document.addEventListener("keydown", event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.target.closest?.("input,select,textarea")) return;
    if (event.key === " " && !event.target.closest?.("button,a")) play(!playing);
    else if (event.key === "ArrowRight") move(1);
    else if (event.key === "ArrowLeft") move(-1);
    else return;
    event.preventDefault();
  });
  // Nothing plays in a page nobody sees.
  document.addEventListener("visibilitychange", () => { if (document.hidden) play(false); });
  window.addEventListener("pagehide", () => play(false));

  // ---- Full screen, as full.js does it for the 3D viewer --------------------------
  const isWide = () => stage.classList.contains("as-wide");
  function setWide(on) {
    if (on === isWide()) return;
    stage.classList.toggle("as-wide", on);
    root.classList.toggle("as-full", on);
    wide.setAttribute("aria-pressed", on);
    wide.title = on ? wide.dataset.exit : wide.dataset.enter;
    wide.setAttribute("aria-label", wide.title);
    wide.replaceChildren(icon(on ? "close" : "fit"));
    if (window.bunkerFiles?.fullScreen) window.bunkerFiles.fullScreen(on);
    else if (on) root.requestFullscreen?.()?.catch(() => {});
    else if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  function leave() {
    setWide(false);
    if (history.state?.stageFull) history.back();
  }
  wide.addEventListener("click", () => {
    if (isWide()) return leave();
    setWide(true);
    try { history.pushState({...history.state, stageFull: true}, ""); } catch (_) {}
  });
  addEventListener("popstate", () => { if (!history.state?.stageFull) setWide(false); });
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && isWide()) leave(); });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !isWide()) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    leave();
  }, true);
  if (history.state?.stageFull) history.back();

  go(0, true);
})();
