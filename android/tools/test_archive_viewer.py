"""Exercise the real viewer with a triangle, a short clip and a controlled 120 Hz display."""

import base64
import struct
import time
from itertools import pairwise
from pathlib import Path
from urllib.parse import urlparse

import jinja2
import pytest

STATIC = Path(__file__).resolve().parents[2] / "android/app/src/main/python/archive/static"


def triangle():
    data = struct.pack("<9f", -1, 0, 0, 1, 0, 0, 0, 1, 0)
    uri = "data:application/octet-stream;base64," + base64.b64encode(data).decode()
    return {
        "asset": {"version": "2.0"},
        "nodes": [{"mesh": 0, "name": "Triangle"}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "buffers": [{"uri": uri, "byteLength": len(data)}],
        "bufferViews": [{"buffer": 0, "byteLength": len(data)}],
        "accessors": [{"bufferView": 0, "type": "VEC3", "componentType": 5126, "count": 3, "min": [-1, 0, 0], "max": [1, 1, 0]}],
    }


PAGE = """
<div id="stage" data-model="/triangle" style="width:128px;height:128px"></div>
<p id="stage-status"></p><button id="spin"></button><button id="reset"></button><button id="snapshot"></button>
<button class="on" data-motion="/clip"></button><button id="af-pause"></button>
<div class="af-scrub"><input id="af-time" type="range" step=".01"><output></output></div>
<script>
let clock = 0, next = 0, calls = 0;
const queue = new Map();
window.requestAnimationFrame = fn => { queue.set(++next, fn); return next };
window.cancelAnimationFrame = id => queue.delete(id);
const draw = WebGL2RenderingContext.prototype.drawArrays;
WebGL2RenderingContext.prototype.drawArrays = function(...args) {
  calls++;
  return draw.apply(this, args);
};
function frames(count) {
  let rendered = 0;
  while (count--) {
    const work = [...queue.values()], before = calls;
    queue.clear();
    clock += 1000 / 120;
    for (const f of work) f(clock);
    if (calls > before) rendered++;
  }
  return rendered;
}
</script>
<script type="importmap">{"imports":{"three":"/ui/test/archive-static/vendor/three/three.module.min.js"}}</script>
<script type="module" src="/ui/test/archive-static/viewer.js"></script>
"""

IMPORTS = PAGE[PAGE.index('<script type="importmap">') : PAGE.index('<script type="module"')]


class TestViewer:
    def test_render_only_while_needed(self, page_factory):
        page = page_factory()
        if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
            pytest.skip("WebGL 2 unavailable")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def serve(route):
            path = urlparse(route.request.url).path
            if path == "/":
                route.fulfill(body=PAGE, content_type="text/html")
            elif path == "/triangle":
                route.fulfill(json=triangle())
            elif path == "/clip":
                route.fulfill(
                    json={
                        "name": "move",
                        "duration": 3,
                        "tracks": [{"name": "Triangle.position", "type": "vector", "times": [0, 3], "values": [0, 0, 0, 1, 0, 0]}],
                    }
                )
            elif path.startswith("/ui/test/archive-static/"):
                route.fulfill(path=STATIC / path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript")
            else:
                route.fulfill(status=404)

        page.route("**/*", serve)
        page.goto("http://bunker.test/")
        page.wait_for_function("window.archiveViewer?.action", polling=25, timeout=8000)
        assert page.evaluate("frames(120)") == 60
        assert page.evaluate("archiveViewer.action.time") == pytest.approx(1, abs=0.03)
        page.evaluate("document.getElementById('af-pause').click()")
        assert page.evaluate("frames(120)") == 30
        page.evaluate("document.getElementById('spin').click(); frames(240)")
        assert page.evaluate("[frames(120), queue.size]") == [0, 0]
        page.evaluate("""() => {
            const slider = document.getElementById('af-time');
            slider.value = 1.25;
            slider.dispatchEvent(new Event('input'));
        }""")
        assert page.evaluate("frames(120)") == 1
        assert page.evaluate("archiveViewer.action.time") == pytest.approx(1.25, rel=0, abs=5e-8)
        page.evaluate("""() => {
            document.getElementById('af-pause').click();
            Object.defineProperty(document, 'hidden', {value:true, configurable:true});
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        assert page.evaluate("[frames(1200), queue.size]") == [0, 0]
        page.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))")
        assert page.evaluate("frames(120)") == 60
        assert page.evaluate("archiveViewer.action.time") == pytest.approx(2.25, abs=0.03)
        assert errors == []

    def test_springs(self, page_factory):
        """A sideways strand hangs under gravity, rests on a collider and gives the motion its pose back."""
        page = page_factory()
        page.route(
            "**/*",
            lambda route: (
                route.fulfill(
                    path=STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript"
                )
                if "archive-static" in route.request.url
                else route.fulfill(body=IMPORTS, content_type="text/html")
            ),
        )
        page.goto("http://bunker.test/")
        droop, blocked, gap, restored = page.evaluate("""async () => {
            const THREE = await import("three");
            const {springs} = await import("/ui/test/archive-static/springs.js");
            function hang(colliders) {
                const model = new THREE.Group(), associations = new Map();
                const bones = [0, 1, 2].map(i => {
                    const bone = new THREE.Bone();
                    bone.position.set(i ? .2 : 0, i ? 0 : 1, 0);
                    associations.set(bone, {nodes: i});
                    return bone;
                });
                model.add(bones[0]); bones[0].add(bones[1]); bones[1].add(bones[2]);
                const settings = {rate: 30, ratio: 1, gravity: [0, -10, 0], collide: true, limits: true, colliders,
                    bones: [0, 1].map(node => ({node, stiffness: 5, drag: .4, force: [0, 0, 0], angular: 0,
                        radius: .01, y: null, z: null, colliders: colliders.map((_, i) => i)}))};
                const cloth = springs(model, {json: {extras: {springs: [settings]}}, associations});
                for (let i = 0; i < 300; i++) { cloth.restore(); cloth.apply(1 / 60); }
                model.updateMatrixWorld(true);
                const tip = bones[2].getWorldPosition(new THREE.Vector3());
                cloth.restore();
                return {tip, restored: bones.every(b => b.quaternion.angleTo(new THREE.Quaternion()) < 1e-6)};
            }
            const free = hang([]), ball = new THREE.Vector3(.1, .85, 0);
            const held = hang([{node: 0, radius: .1, matrix: new THREE.Matrix4().makeTranslation(.1, -.15, 0).elements}]);
            return [free.tip.y, held.tip.y, held.tip.distanceTo(ball), free.restored && held.restored];
        }""")
        assert droop < 0.75
        assert blocked > droop + 0.02
        assert gap > 0.1
        assert restored

    def test_springs_follow_the_body(self, page_factory):
        """A strand no motion keys hangs fully at half ratio, and below the model's floor when the body is there."""
        page = page_factory()
        page.route(
            "**/*",
            lambda route: (
                route.fulfill(
                    path=STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript"
                )
                if "archive-static" in route.request.url
                else route.fulfill(body=IMPORTS, content_type="text/html")
            ),
        )
        page.goto("http://bunker.test/")
        full, half, keyed, sunk, low = page.evaluate("""async () => {
            const THREE = await import("three");
            const {springs} = await import("/ui/test/archive-static/springs.js");
            function hang(ratio, height, keyed) {
                const model = new THREE.Group(), associations = new Map();
                const bones = [0, 1, 2].map(i => {
                    const bone = new THREE.Bone();
                    bone.position.set(i ? .2 : 0, i ? 0 : height, 0);
                    associations.set(bone, {nodes: i});
                    return bone;
                });
                model.add(bones[0]); bones[0].add(bones[1]); bones[1].add(bones[2]);
                const foot = new THREE.Bone();
                foot.position.y = height > 0 ? -height : -1; // on the floor, or wherever the body has sunk to
                bones[0].add(foot);
                const settings = {rate: 30, ratio, gravity: [0, -10, 0], ground: 0,
                    bones: [1].map(node => ({node, stiffness: 5, drag: .4, force: [0, 0, 0], angular: 0, radius: .01, colliders: []}))};
                const cloth = springs(model, {json: {extras: {springs: [settings]}}, associations});
                for (let i = 0; i < 300; i++) {
                    cloth.restore();
                    // A motion that keys the bone writes a new pose every frame.
                    if (keyed) bones[1].quaternion.setFromAxisAngle(new THREE.Vector3(1, 0, 0), i % 2 ? 1e-3 : 0);
                    cloth.apply(1 / 60);
                }
                model.updateMatrixWorld(true);
                return bones[2].getWorldPosition(new THREE.Vector3()).y - height;
            }
            return [hang(1, 1), hang(.5, 1), hang(.5, 1, true), hang(1, -1.5), hang(1, .1)];
        }""")
        assert full < -0.15
        assert abs(half - full) < 0.01
        assert full * 0.3 > keyed > full * 0.8
        assert sunk < -0.15
        assert abs(low + 0.09) < 0.005  # the strand lies on the floor, not under it

    def test_equipped_weapon_springs(self, page_factory):
        """A tassel hangs from the hand holding it, on one weapon and on both of a pair, and rests again per clip."""
        page = page_factory()
        page.route(
            "**/*",
            lambda route: (
                route.fulfill(
                    path=STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript"
                )
                if "archive-static" in route.request.url
                else route.fulfill(body=IMPORTS, content_type="text/html")
            ),
        )
        page.goto("http://bunker.test/")
        results = page.evaluate("""async () => {
            const THREE = await import("three");
            const {attachWeapon} = await import("/ui/test/archive-static/weapons.js");
            const bone = (parent, name, x) => {
                const b = new THREE.Bone();
                b.name = name; b.position.x = x; parent.add(b);
                return b;
            };
            return [1, 4].map(kind => {
                const actor = new THREE.Group(), scene = new THREE.Group(), associations = new Map();
                const hands = ["right", "left"].map((side, i) => {
                    const hand = bone(actor, side + "_hand_weapon", i ? 1 : -1);
                    hand.position.y = 2;
                    return hand;
                });
                const bones = [], tips = [];
                for (const root of kind === 4 ? ["root_r", "root_l"] : ["root"]) {
                    const tassel = bone(bone(scene, root, 0), "tassel", .1);
                    associations.set(tassel, {nodes: bones.length});
                    bones.push({node: bones.length, stiffness: 5, drag: .4, force: [0, 0, 0], angular: 0, radius: .01});
                    tips.push([tassel, bone(tassel, "tip", .2)]);
                }
                const parser = {associations, json: {extras: {springs: [{rate: 30, ratio: 1, gravity: [0, -10, 0], bones}]}}};
                const held = attachWeapon(actor, scene, {asset: "wp000001", kind}, parser);
                const drops = () => tips.map(([a, b]) => {
                    actor.updateMatrixWorld(true);
                    return a.getWorldPosition(new THREE.Vector3()).y - b.getWorldPosition(new THREE.Vector3()).y;
                });
                const play = n => { while (n--) { held.restore(); held.apply(1 / 60); } };
                held.pose(null, true);
                play(300);
                const hanging = drops();
                // Turned over, a tassel must still fall towards the floor.
                hands.forEach(h => h.rotation.x = Math.PI);
                held.restore();
                held.pose(null, true);
                play(1);
                return {hanging, turned: drops(), named: scene.getObjectByName("root") === undefined};
            });
        }""")
        for result, count in zip(results, (1, 2), strict=True):
            assert len(result["hanging"]) == count
            for drop in result["hanging"] + result["turned"]:
                assert drop > 0.05
            assert result["named"]

    def test_open_hand_closes_on_weapon(self, page_factory):
        """Only a hand that holds the weapon, in a clip that never closes it, takes the grip. It gives it back."""
        page = page_factory()
        page.route(
            "**/*",
            lambda route: (
                route.fulfill(
                    path=STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript"
                )
                if "archive-static" in route.request.url
                else route.fulfill(body=IMPORTS, content_type="text/html")
            ),
        )
        page.goto("http://bunker.test/")
        opened, closed, thrown, removed = page.evaluate("""async () => {
            const THREE = await import("three");
            const {attachWeapon} = await import("/ui/test/archive-static/weapons.js");
            const actor = new THREE.Group(), fingers = {};
            for (const side of ["right", "left"]) {
                const palm = new THREE.Bone();
                palm.name = side + "_hand_weapon"; palm.position.x = side === "left" ? 1 : -1; actor.add(palm);
                for (const i of [2, 3, 4]) {
                    const f = fingers[side + i] = new THREE.Bone();
                    f.name = side + "_hand_middle" + i; actor.add(f);
                }
            }
            const slot = new THREE.Bone(); slot.name = "pos_weapon_01"; slot.position.y = 5; actor.add(slot);
            const bend = a => new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), a).toArray();
            const clip = (angle, extra = []) => new THREE.AnimationClip("anim_bt_test", 1, [...[2, 3, 4].map(i =>
                new THREE.QuaternionKeyframeTrack("right_hand_middle" + i + ".quaternion", [0, 1],
                    [...bend(0), ...bend(angle)])), ...extra]);
            const held = attachWeapon(actor, new THREE.Group(), {asset: "wp000001", kind: 1}, null);
            const curl = side => [2, 3, 4].reduce((n, i) => n + fingers[side + i].quaternion.angleTo(new THREE.Quaternion()), 0);
            const show = c => { held.restore(); held.pose(c, true); held.apply(0); return [curl("right"), curl("left")]; };
            const open = show(clip(.2)), closed = show(clip(1));
            const thrown = show(clip(.2, [new THREE.VectorKeyframeTrack("pos_weapon_01.position", [0], [0, 5, 0])]));
            show(clip(.2));
            held.release();
            return [open, closed, thrown, [curl("right"), curl("left")]];
        }""")
        assert opened[0] > 2
        for value in (opened[1], *closed, *thrown, *removed):
            assert value == pytest.approx(0, rel=0, abs=5e-6)

    def test_weapon_page_hangs_tassels(self, page_factory):
        """Without a motion a weapon's tassel hangs, and the page still stops drawing once nothing moves."""
        page = page_factory()
        if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
            pytest.skip("WebGL 2 unavailable")
        model = triangle()
        model["nodes"] += [{"name": "tassel", "translation": [0, 1, 0], "children": [2]}, {"name": "tip", "translation": [0, 0.5, 0]}]
        model["scenes"][0]["nodes"].append(1)
        model["extras"] = {
            "springs": [
                {
                    "rate": 30,
                    "ratio": 1,
                    "gravity": [0, -10, 0],
                    "bones": [{"node": 1, "stiffness": 1, "drag": 0.4, "force": [0, 0, 0], "angular": 0, "radius": 0.01}],
                }
            ]
        }
        html = PAGE.replace('id="stage"', 'id="stage" data-name="wp001001"').replace('<button class="on" data-motion="/clip"></button>', "")

        def serve(route):
            path = urlparse(route.request.url).path
            if path == "/":
                route.fulfill(body=html, content_type="text/html")
            elif path == "/triangle":
                route.fulfill(json=model)
            elif path.startswith("/ui/test/archive-static/"):
                route.fulfill(path=STATIC / path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript")
            else:
                route.fulfill(status=404)

        page.route("**/*", serve)
        page.goto("http://bunker.test/")
        page.wait_for_function("window.archiveViewer?.model", polling=25, timeout=8000)
        drop = """() => {
            const at = n => { const o = archiveViewer.model.getObjectByName(n); o.updateWorldMatrix(true, false);
              return o.matrixWorld.elements[13]; };
            return at("tassel") - at("tip");
        }"""
        page.evaluate("frames(30)")
        first = page.evaluate(drop)
        assert first > 0.4
        page.evaluate("document.getElementById('spin').click(); frames(240)")
        assert page.evaluate("[frames(120), queue.size]") == [0, 0]
        assert page.evaluate(drop) == pytest.approx(first, rel=0, abs=5e-7)

    @pytest.mark.parametrize("app", [True, False], ids=("app", "browser"))
    @pytest.mark.parametrize(("width", "height"), [(960, 540), (844, 390), (390, 844)])
    @pytest.mark.parametrize("kind", ["", " af-actor"], ids=("model", "actor"))
    def test_touched_tools_and_full_screen(self, page_factory, kind, width, height, app):
        """A touched button only looks on while it is. Full screen covers the page until the button, Escape or Back."""
        css = ":root {--ink:#222; --paper:#eee; --soft:#ccc; --tint:#ddd}" + "".join(
            (STATIC / n).read_text(encoding="utf-8") for n in ("folio.css", "studio.css")
        )
        script = (STATIC / "full.js").read_text(encoding="utf-8")
        page = page_factory(viewport={"width": width, "height": height}, has_touch=True)
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body=f"""<!DOCTYPE html>
          <html data-design="visual" data-view="viewer"><style>{css}</style><body><nav>Tabs</nav><main><div class="af-studio{kind}">
          <section class="af-model-stage"><div class="stage" id="stage"></div>
          <div class="af-model-tools{" actor-camera" if kind else ""}"><button id="detail" aria-pressed="false"
            onclick="this.setAttribute('aria-pressed',this.ariaPressed !== 'true')">HD</button>
          <button id="full" aria-pressed="false" data-exit="Exit"><span>Full</span></button></div><div
          class="actor-player">Playback</div></section>
          <section class="af-controls">Choices</section></div></main>
          <script>window.calls = []; if ({str(app).lower()}) window.bunkerFiles = {{fullScreen: on => calls.push(on)}}</script>
          <script>{script}</script>""",
            ),
        )
        page.goto("http://viewer.test/before")
        page.goto("http://viewer.test/")
        look = "getComputedStyle(document.getElementById('detail')).backgroundColor"
        page.tap("#detail")
        page.wait_for_timeout(250)
        on = page.evaluate(look)
        page.tap("#detail")
        page.wait_for_timeout(250)
        assert page.evaluate(look) != on
        area = """() => { const r = document.querySelector('.af-model-stage').getBoundingClientRect();
          return [r.left, r.top, r.width, r.height, innerWidth, innerHeight] }"""
        before = page.evaluate(area)
        # Without the app the browser's own full screen ends itself on Escape.
        exits = {
            "button": lambda: page.tap("#full"),
            "back": lambda: page.evaluate("history.back()"),
            "escape": lambda: page.keyboard.press("Escape") if app else page.evaluate("document.exitFullscreen()"),
        }
        for way, leave in exits.items():
            page.tap("#full")
            page.wait_for_function(f"{str(app).lower()} || document.fullscreenElement", timeout=5000)
            x, y, w, h, wide, tall = page.evaluate(area)
            assert (x, y, w, h) == (0, 0, wide, tall), way
            assert page.get_attribute("#full", "title") == "Exit"
            assert not (page.is_visible("nav") or page.is_visible(".af-controls") or (kind and page.is_visible(".actor-player")))
            leave()
            page.wait_for_function(
                "!document.querySelector('.af-wide') && !document.fullscreenElement && !history.state?.viewerFull", timeout=5000
            )
            page.wait_for_function("size => innerWidth === size", arg=before[4], timeout=5000)
            assert page.evaluate(area) == before, way
            assert page.url == "http://viewer.test/"
        assert page.evaluate("calls") == ([True, False] * 3 if app else [])

    def test_high_detail(self, page_factory):
        """On until switched off, which is remembered. It draws twice the pixels, and enlarges a texture with crisper edges but no halo."""
        page = page_factory()
        if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
            pytest.skip("WebGL 2 unavailable")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Shader" in m.text else None)

        def serve(route):
            path = urlparse(route.request.url).path
            if path == "/":
                route.fulfill(
                    body=PAGE.replace('<button id="reset">', '<button id="detail"></button><button id="reset">'), content_type="text/html"
                )
            elif path == "/sampling":
                route.fulfill(body=IMPORTS, content_type="text/html")
            elif path == "/triangle":
                route.fulfill(json=triangle())
            elif path == "/clip":
                route.fulfill(json={"name": "move", "duration": 3, "tracks": []})
            elif path.startswith("/ui/test/archive-static/"):
                route.fulfill(path=str(STATIC / path.removeprefix("/ui/test/archive-static/")), content_type="text/javascript")
            else:
                route.fulfill(status=404)

        page.route("**/*", serve)
        page.goto("http://viewer.test/")
        page.wait_for_function("window.archiveViewer?.model", polling=25, timeout=8000)
        size = "() => { frames(8); return document.querySelector('canvas').width }"
        for width, pressed in ((256, "true"), (128, "false")):
            assert (page.evaluate(size), page.get_attribute("#detail", "aria-pressed")) == (width, pressed)
            page.click("#detail")
        assert page.evaluate(size) == 256
        page.click("#detail")
        # A new session on another port, as after a restart, still has it off.
        page.goto("http://viewer.test:81/")
        page.wait_for_function("window.archiveViewer?.model", polling=25, timeout=8000)
        assert (page.evaluate("sessionStorage.length"), page.evaluate(size)) == (0, 128)
        cookie = next(c for c in page.context.cookies() if c["name"] == "archive_detail")
        assert cookie["expires"] > time.time() + 300 * 86400

        page.goto("http://viewer.test/sampling")
        rows = page.evaluate("""async () => {
          const THREE = await import("three"), {detail} = await import("/ui/test/archive-static/detail.js");
          const renderer = new THREE.WebGLRenderer({preserveDrawingBuffer:true});
          renderer.setSize(128,8,false);
          const texels = new Uint8Array(8*4);
          for (let i=0;i<8;i++) texels.set(i < 4 ? [64,64,64,255] : [192,192,192,255],i*4);
          const map = new THREE.DataTexture(texels,8,1);
          map.magFilter = THREE.LinearFilter; map.needsUpdate = true;
          const quality = detail(renderer);
          quality.high = false;
          const quad = new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.MeshBasicMaterial({map}));
          const scene = new THREE.Scene(), camera = new THREE.OrthographicCamera(-1,1,1,-1,-1,1);
          scene.add(quad); quality.refine(quad);
          renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
          const read = () => {
            renderer.render(scene,camera);
            const gl = renderer.getContext(), row = new Uint8Array(128*4);
            gl.readPixels(0,4,128,1,gl.RGBA,gl.UNSIGNED_BYTE,row);
            return [...row].filter((_,i) => i % 4 === 0);
          };
          const usual = read(), ratio = quality.ratio(400,300);
          quality.high = true;
          return {usual, fine:read(), again:(quality.high = false, read()),
            ratios:[ratio,(quality.high = true, quality.ratio(400,300)),quality.ratio(5000,4000)]};
        }""")

        def steepest(row):
            return max(b - a for a, b in pairwise(row))

        assert steepest(rows["fine"]) > steepest(rows["usual"])
        assert rows["again"] == rows["usual"]
        assert min(rows["fine"]) >= 64 - 17
        assert max(rows["fine"]) <= 192 + 17
        assert rows["ratios"] == [1, 2, 1]
        assert errors == []

    def test_buttons_fade(self, page_factory):
        """The buttons over the model fade when left alone, and come back with a touch, the mouse or a key."""
        css = "".join((STATIC / n).read_text(encoding="utf-8") for n in ("folio.css", "studio.css"))
        script = (STATIC / "full.js").read_text(encoding="utf-8")
        page = page_factory(viewport={"width": 960, "height": 540}, has_touch=True)
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body=f"""<!DOCTYPE html>
          <html data-design="visual" data-view="viewer"><style>{css}</style><body><main><div class="af-studio af-actor">
          <section class="af-model-stage" style="position:relative;height:400px;width:600px"><div class="stage" id="stage"></div>
          <div class="af-model-tools actor-camera"><button id="detail">HD</button>
          <button id="full" aria-pressed="false" data-exit="Exit"><span>Full</span></button></div></section>
          <section class="af-controls"><button id="other">Choices</button></section></div></main><script>{script}</script>""",
            ),
        )
        page.goto("http://viewer.test/")
        shown = "() => getComputedStyle(document.querySelector('.af-model-tools')).opacity"
        faded = lambda: page.wait_for_function(f"({shown})() === '0'", timeout=6000)
        back = lambda: page.wait_for_function(f"({shown})() === '1'", timeout=1500)
        faded()
        page.touchscreen.tap(300, 300)
        back()
        faded()
        page.mouse.move(200, 200)
        back()
        page.hover("#detail")
        page.wait_for_timeout(3600)
        assert page.evaluate(shown) == "1"  # the mouse rests on them
        page.mouse.move(900, 530)
        faded()
        page.focus("#other")
        page.keyboard.press("Shift+Tab")
        back()
        page.wait_for_timeout(3600)
        assert page.evaluate(shown) == "1"  # the keyboard is on them

    def test_company(self, page_factory):
        """Others stand clear of the first and of each other, in rows, can be moved, and leave nothing behind."""
        page = page_factory()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        views = jinja2.Environment(loader=jinja2.FileSystemLoader(STATIC.parent / "templates"), autoescape=True)
        views.globals.update(t=lambda key, **_: key.rsplit(".", 1)[-1], mdl=lambda asset: "/hands/" + asset)
        body = IMPORTS + '<button aria-controls="af-company"></button>' + views.get_template("_company.html").render()

        def serve(route):
            path = urlparse(route.request.url).path
            if "archive-static" in path:
                route.fulfill(path=STATIC / path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript")
            elif path == "/viewer/company":
                route.fulfill(
                    json=[
                        {
                            "asset": f"ch00{i}001",
                            "name": f"Costume {i}",
                            "who": "Someone",
                            "art": None,
                            "model": "/hands",
                            "motions": "/motions",
                            "weapons": "/weapons",
                        }
                        for i in range(1, 6)
                    ]
                )
            elif path.startswith("/hands"):
                model = triangle()
                if path == "/hands":
                    # The hands that hold a weapon, and a face with one bone.
                    model["nodes"] += [{"name": n} for n in ("right_hand_weapon", "left_hand_weapon", "fc_c_jaw")]
                    model["scenes"][0]["nodes"] = [0, 1, 2, 3]
                route.fulfill(json=model)
            elif path == "/motions":
                clip = lambda name, idle=False: {"label": name, "url": f"/clip/{name}.json", "idle": idle}
                route.fulfill(
                    json={
                        "motions": [
                            {"group": "Field", "items": [clip("anim_tw_ch_idle_lp", True)]},
                            {"group": "Battle", "items": [clip("anim_bt_ch_attack"), clip("anim_bt_ch_idle_lp")]},
                        ],
                        "faces": [{"key": "mouth", "title": "Mouth", "items": [clip("mouth_a")]}],
                    }
                )
            elif path.startswith("/clip/"):
                name = path.removeprefix("/clip/").removesuffix(".json")
                bone = "fc_c_jaw" if name == "mouth_a" else "Triangle"
                route.fulfill(
                    json={
                        "name": name,
                        "duration": 1,
                        "tracks": [{"name": bone + ".position", "type": "vector", "times": [0, 1], "values": [0, 0, 0, 0, 0.25, 0]}],
                    }
                )
            elif path == "/weapons":
                route.fulfill(
                    json={
                        "paired": 7,
                        "preferred": 2,
                        "types": {"1": "Sword", "2": "Spear"},
                        "rows": [
                            {"id": 7, "asset": "wp001007", "name": "Own", "kind": 1, "stars": 4},
                            {"id": 8, "asset": "wp002008", "name": "Other", "kind": 2, "stars": 3},
                        ],
                    }
                )
            else:
                route.fulfill(body=body, content_type="text/html")

        page.route("**/*", serve)
        page.goto("http://viewer.test/")
        page.evaluate("""async () => {
          const at = "/ui/test/archive-static/", THREE = await import("three");
          const [{company},{GLTFLoader}] = await Promise.all([import(at+"company.js"),
            import(at+"vendor/three/addons/loaders/GLTFLoader.js")]);
          const scene = new THREE.Scene(), main = new THREE.Mesh(new THREE.BoxGeometry(1,2,1));
          main.position.y = 1; scene.add(main); main.updateMatrixWorld(true);
          window.scene = scene; window.fits = 0; window.views = 0; window.hill = .5;
          window.friends = company({scene,loader:new GLTFLoader(),quality:{refine() {}},redraw() {},reframe() { fits++; },
            focusBody() { views++; }, ground:x => x > 2.5 ? window.hill : null});
          window.first = new THREE.Box3().setFromObject(main);
          friends.around(main,first);
          window.THREE = THREE;
        }""")
        page.evaluate("document.getElementById('af-company').hidden = false")
        page.click("[aria-controls]")
        page.wait_for_selector("#company-options button")
        page.fill("#company-search", "costume 2")
        assert page.locator("#company-options button:visible").count() == 1
        page.fill("#company-search", "")
        for i in range(5):
            if i:
                page.click(".company-more")
            page.locator("#company-options button").nth(i).click()
            page.wait_for_function("count => friends.size === count", arg=i + 1)
        spans = page.evaluate("friends.members.map(m => { const b = new THREE.Box3().setFromObject(m.stand); return [b.min.x,b.max.x]; })")
        middles = [(a + b) / 2 for a, b in spans]
        assert min(middles) < 0 < max(middles), spans  # on both sides
        assert all(abs(m) > 0.7 for m in page.evaluate("friends.members.slice(0,4).map(m => m.at.x)"))
        depths = page.evaluate("friends.members.map(m => m.at.z)")
        assert (len(set(depths[:4])), depths[4] < depths[0]) == (1, True)  # the fifth starts a row behind
        assert page.inner_text("#company-note") == "company_many"
        page.evaluate("""() => { const s = document.querySelector('[data-move=x]'); s.value = 3;
          s.dispatchEvent(new Event('input')); s.dispatchEvent(new Event('change')) }""")
        assert page.evaluate("friends.members.at(-1).stand.position.x") == pytest.approx(3, rel=0, abs=5e-3)
        assert page.evaluate("friends.extend(first).spread") > 3
        # They stand on the ground at their own spot, also after the set under them changes.
        assert page.evaluate("friends.members.at(-1).stand.position.y") == 0.5
        page.evaluate("hill = .75, friends.settle(), friends.move(0)")
        assert page.evaluate("friends.members.at(-1).stand.position.y") == 0.75
        slide = """([move,value]) => { const s = document.querySelector(`[data-move=${move}]`); s.value = value;
          s.dispatchEvent(new Event('input')); s.dispatchEvent(new Event('change')) }"""
        page.evaluate(slide, ["size", 150])
        page.evaluate(slide, ["y", 1])
        assert page.evaluate("[one.stand.scale.x, one.stand.position.y]".replace("one", "friends.members.at(-1)")) == [1.5, 1.75]
        page.click("#company-focus")
        assert page.evaluate("views") == 1

        # A weapon is held in battle stance, a face stays on over the motion, and playback is their own.
        page.evaluate("window.one = friends.members.at(-1)")
        page.click("[data-part=look]")
        page.wait_for_selector("#company-weapon:enabled")
        page.select_option("#company-weapon", "wp001007")
        page.wait_for_function("one.weapon && one.motion.includes('anim_bt_ch_idle')")
        assert page.evaluate("one.weapon.scene.visible && !!one.model.getObjectByName('right_hand_weapon').children.length")
        page.select_option("[data-face-layer=mouth] select", "/clip/mouth_a.json")
        page.wait_for_function("one.wears.mouth")
        page.evaluate("friends.move(.3)")
        assert page.evaluate("one.model.getObjectByName('fc_c_jaw').position.y") == pytest.approx(0.25, rel=0, abs=5e-5)
        page.click("[data-part=motion]")
        page.select_option("#company-speed", "2")
        before = page.evaluate("[one.action.time, friends.members[0].action.time]")
        after = page.evaluate("friends.move(.1), [one.action.time, friends.members[0].action.time]")
        assert (after[0] - before[0]) % 1 == pytest.approx(0.2, rel=0, abs=5e-4)
        assert (after[1] - before[1]) % 1 == pytest.approx(0.1, rel=0, abs=5e-4)
        page.click("#company-pause")
        assert page.evaluate("friends.move(.1), one.action.time") == after[0]
        # The page's own pause holds everyone, and only lets go of those it stopped.
        page.evaluate("friends.pause(true)")
        assert not page.evaluate("friends.moving")
        page.evaluate("friends.pause(false)")
        assert page.evaluate("friends.members.map(m => m.action.paused)") == [False] * 4 + [True]

        # Another outfit takes the same place and keeps the weapon.
        page.click("[data-part=look]")
        page.select_option("#company-outfit", "ch002001")
        page.wait_for_function("friends.members.at(-1) !== one && friends.members.at(-1).weapon")
        assert page.evaluate("(m => [m.asset, m.at.size, m.at.y, m.speed, friends.size])(friends.members.at(-1))") == [
            "ch002001",
            150,
            1,
            2,
            5,
        ]
        for _ in range(5):
            page.locator('.company-row [aria-label^="remove_character"]').first.click()
        assert page.evaluate("[friends.size,scene.children.length,friends.extend(first).spread]") == [0, 1, 0]
        assert errors == []

    def test_scenery_effects(self, page_factory):
        """The game's grading curve, particles that solid things hide, and the shadow a set throws on itself."""
        page = page_factory()
        if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
            pytest.skip("WebGL 2 unavailable")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "404" not in m.text else None)
        page.route(
            "**/*",
            lambda route: (
                route.fulfill(
                    path=str(STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/")),
                    content_type="text/javascript",
                )
                if "archive-static" in route.request.url
                else route.fulfill(body=IMPORTS, content_type="text/html")
            ),
        )
        page.goto("http://viewer.test/")
        got = page.evaluate("""async () => {
          const at = "/ui/test/archive-static/", THREE = await import("three");
          const [{gradedView,grader},{effects},{sunShadows,sunnyPlaces}] = await Promise.all(
            ["grade","effects","sunlight"].map(n => import(at + n + ".js")));
          const renderer = new THREE.WebGLRenderer({preserveDrawingBuffer:true}), gl = renderer.getContext();
          renderer.setSize(64,64,false);
          const read = (x,y) => { const p = new Uint8Array(4); gl.readPixels(x,y,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p);
            return [...p].slice(0,3); };
          const curve = grader({tonemapper:3,toneCurveToeStrength:1,toneCurveToeLength:.3,toneCurveShoulderStrength:.4,
            toneCurveShoulderLength:1});
          const out = {plain:grader({})([.2,.5,.9]), curve:[.1,.5,1,4].map(v => curve([v,v,v])[1]),
            grey:grader({saturation:-100})([.5,.1,.1])};

          // One still square particle, two units wide, five units ahead.
          const kind = {duration:1,pace:1,rate:[1,1],life:[10,10],speed:[0,0],colour:[[[1,.2,.2,1]]],weight:[0,0],most:10,turned:0,
                        size:[[2,2]],turn:[[0,0]],paint:0,mode:0,facing:0,pivot:[0,0,0]};
          const paint = {colour:[1,1,1,1],bright:1,brightBy:-1,glowBy:-1,cull:0};
          const data = {kinds:[kind],paints:[paint],shapes:[],places:[[0,1,0,0,0,0,1,0,0,0,0,1,0,1,1,1]]};
          const view = gradedView(renderer), solid = {value:null}, solidSize = {value:new THREE.Vector2()},
            lens = {value:new THREE.Vector4()};
          const group = await effects({},data,{x:0,y:0,z:0},{time:{value:30.5},exposure:{value:1},solid,solidSize,lens},view.layer,
            100,"vec3 haze(vec3 c, float a, float b) { return c; }");
          const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(50,1,.1,100);
          scene.background = new THREE.Color(0,0,.5);
          camera.position.z = 5; camera.updateMatrixWorld();
          scene.add(group);
          const wall = new THREE.Mesh(new THREE.PlaneGeometry(4,4),new THREE.MeshBasicMaterial({color:0x00ff00}));
          scene.add(wall);
          const paintIt = (z,settings,size = 1) => {
            wall.position.set(2,0,z); // the right half
            view.use(settings);
            view.render(scene,camera,{size,particles:true,prepare(depth,air) {
              solid.value = depth; solidSize.value.set(1/air.width,1/air.height);
              lens.value.set(camera.projectionMatrix.elements[14],camera.projectionMatrix.elements[10],1,0);
            }});
            solid.value = null;
            return [read(26,32),read(38,32),read(4,32)];
          };
          out.behind = paintIt(-1,{});
          out.front = paintIt(1,{});
          out.dimmed = paintIt(-1,{colour:{postExposure:-2}});
          out.smaller = paintIt(-1,{},.5); // drawn smaller, it still fills the page
          out.count = group.userData.count;

          // Glass shows what is beside it, a hologram colours what is behind it. Both cover the left half's edge.
          const flat8 = (...c) => { const t = new THREE.DataTexture(new Uint8Array(c),1,1); t.needsUpdate = true; return t; };
          const map = {texture:0,place:[1,1,0,0],u:-1,v:-1,by:-1,clamp:[false,false],picture:false}, seen = {value:null};
          const extra = async (paint,texel) => {
            const more = await effects({getDependency:async () => flat8(...texel)},{...data,paints:[{...{colour:[1,1,1,1],bright:1,
              brightBy:-1,glowBy:-1,cull:0},...paint}]},
              {x:0,y:0,z:0},{time:{value:30.5},exposure:{value:1},solid,solidSize,lens,view:seen},view.layer,100,
                "vec3 haze(vec3 c, float a, float b) { return c; }");
            group.visible = false; scene.add(more);
            wall.position.set(2,0,-1); view.use({});
            view.render(scene,camera,{size:1,sharp:more.userData.sharp,particles:true,prepare(depth,air,picture) {
              solid.value = depth; seen.value = picture; solidSize.value.set(1/air.width,1/air.height);
              lens.value.set(camera.projectionMatrix.elements[14],camera.projectionMatrix.elements[10],1,0);
            }});
            solid.value = seen.value = null; scene.remove(more); group.visible = true;
            return [more.userData.sharp,read(28,32),read(4,32)];
          };
          out.glass = await extra({glass:{...map,power:.2}},[255,128,128,255]);
          out.holo = await extra({holo:{...map,ink:[1,0,0,1],glow:[1,0,0,1],lines:[10,10,1],depth:[1,50,100,1],tilt:0,swell:0,
            jump:0,often:1,jumpBy:-1}},[128,128,128,255]);

          // A lid over the right half of the floor, with the sun straight above.
          const lid = new THREE.Mesh(new THREE.BoxGeometry(4,.2,8),{uuid:"a",uniforms:{cut:{value:0}},defines:{HAS_COLOUR:0},
            transparent:false});
          lid.geometry.translate(2,2,0);
          const shades = sunShadows(renderer,[lid],new THREE.Vector3(0,1,0),new THREE.Vector3(),512);
          const u = {shadeNear:{value:shades.shadeNear.depthTexture},shadeFar:{value:shades.shadeFar.depthTexture},
            toNear:{value:shades.toNear},toFar:{value:shades.toFar},shadeSide:{value:512}};
          const floor = new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.ShaderMaterial({uniforms:u,
            vertexShader:"varying vec2 p; void main() { p = position.xy; gl_Position = vec4(position.xy,0.,1.); }",
            fragmentShader:sunnyPlaces +
              "varying vec2 p; void main() { gl_FragColor = vec4(vec3(sunReaches(vec3(p.x*3.,0.,p.y))),1.); }"}));
          const flat = new THREE.Scene(); flat.add(floor);
          renderer.setRenderTarget(null);
          renderer.render(flat,camera);
          out.sun = [read(8,32)[0],read(56,32)[0]];
          return out;
        }""")
        assert errors == []
        for value, want in zip(got["plain"], (0.2, 0.5, 0.9), strict=True):
            assert value == pytest.approx(want, abs=0.02)
        assert got["curve"] == sorted(got["curve"])
        assert got["curve"][-1] <= 1.001
        assert max(got["grey"]) - min(got["grey"]) < 0.01
        for left, right, sky in (got["behind"], got["smaller"]):
            assert left[0] > 240
            assert right[0] > 240
            assert sky[0] < 8
        assert got["front"][0][0] > 240
        assert got["front"][1][0] < 60  # the wall hides that half
        assert got["dimmed"][0][0] < 160
        assert got["count"] == 10
        assert (got["glass"][0], got["holo"][0]) == (True, True)
        assert got["glass"][1][1] > 200  # the green wall from further right
        assert got["holo"][1][0] > 60
        for kind in ("glass", "holo"):
            assert got[kind][2][0] < 8
        assert got["sun"] == [255, 0]
