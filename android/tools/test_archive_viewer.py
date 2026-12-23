"""Exercise the real viewer with a triangle, a short clip and a controlled 120 Hz display."""
import base64
from pathlib import Path
import struct
import unittest
from urllib.parse import urlparse

if __package__:
    from .web_test_browser import isolated_page
else:
    from web_test_browser import isolated_page

STATIC = Path(__file__).resolve().parents[2] / "android/app/src/main/python/archive/static"


def triangle():
    data = struct.pack("<9f", -1, 0, 0, 1, 0, 0, 0, 1, 0)
    uri = "data:application/octet-stream;base64," + base64.b64encode(data).decode()
    return dict(asset=dict(version="2.0"), nodes=[dict(mesh=0, name="Triangle")],
                scenes=[dict(nodes=[0])], scene=0, meshes=[dict(primitives=[dict(attributes=dict(POSITION=0))])],
                buffers=[dict(uri=uri, byteLength=len(data))], bufferViews=[dict(buffer=0, byteLength=len(data))],
                accessors=[dict(bufferView=0, type="VEC3", componentType=5126, count=3, min=[-1, 0, 0], max=[1, 1, 0])])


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


IMPORTS = PAGE[PAGE.index('<script type="importmap">'):PAGE.index('<script type="module"')]


class Viewer(unittest.TestCase):
    def test_render_only_while_needed(self):
        page = isolated_page(self)
        if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
            self.skipTest("WebGL 2 unavailable")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def serve(route):
            path = urlparse(route.request.url).path
            if path == "/":
                route.fulfill(body=PAGE, content_type="text/html")
            elif path == "/triangle":
                route.fulfill(json=triangle())
            elif path == "/clip":
                route.fulfill(json=dict(name="move", duration=3, tracks=[dict(name="Triangle.position",
                                   type="vector", times=[0, 3], values=[0, 0, 0, 1, 0, 0])]))
            elif path.startswith("/ui/test/archive-static/"):
                route.fulfill(path=STATIC / path.removeprefix("/ui/test/archive-static/"), content_type="text/javascript")
            else:
                route.fulfill(status=404)

        page.route("**/*", serve)
        page.goto("http://bunker.test/")
        page.wait_for_function("window.archiveViewer?.action", polling=25, timeout=8000)
        self.assertEqual(page.evaluate("frames(120)"), 60)
        self.assertAlmostEqual(page.evaluate("archiveViewer.action.time"), 1, delta=.03)
        page.evaluate("document.getElementById('af-pause').click()")
        self.assertEqual(page.evaluate("frames(120)"), 30)
        page.evaluate("document.getElementById('spin').click(); frames(240)")
        self.assertEqual(page.evaluate("[frames(120), queue.size]"), [0, 0])
        page.evaluate("""() => {
            const slider = document.getElementById('af-time');
            slider.value = 1.25;
            slider.dispatchEvent(new Event('input'));
        }""")
        self.assertEqual(page.evaluate("frames(120)"), 1)
        self.assertAlmostEqual(page.evaluate("archiveViewer.action.time"), 1.25)
        page.evaluate("""() => {
            document.getElementById('af-pause').click();
            Object.defineProperty(document, 'hidden', {value:true, configurable:true});
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        self.assertEqual(page.evaluate("[frames(1200), queue.size]"), [0, 0])
        page.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))")
        self.assertEqual(page.evaluate("frames(120)"), 60)
        self.assertAlmostEqual(page.evaluate("archiveViewer.action.time"), 2.25, delta=.03)
        self.assertEqual(errors, [])

    def test_springs(self):
        """A sideways strand hangs under gravity, rests on a collider and gives the motion its pose back."""
        page = isolated_page(self)
        page.route("**/*", lambda route: route.fulfill(
            path=STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/"),
            content_type="text/javascript") if "archive-static" in route.request.url else route.fulfill(
            body=IMPORTS, content_type="text/html"))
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
        self.assertLess(droop, .75)
        self.assertGreater(blocked, droop + .02)
        self.assertGreater(gap, .1)
        self.assertTrue(restored)

    def test_equipped_weapon_springs(self):
        """A tassel hangs from the hand holding it, on one weapon and on both of a pair, and rests again per clip."""
        page = isolated_page(self)
        page.route("**/*", lambda route: route.fulfill(
            path=STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/"),
            content_type="text/javascript") if "archive-static" in route.request.url else route.fulfill(
            body=IMPORTS, content_type="text/html"))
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
        for result, count in zip(results, (1, 2)):
            self.assertEqual(len(result["hanging"]), count)
            for drop in result["hanging"] + result["turned"]:
                self.assertGreater(drop, .05)
            self.assertTrue(result["named"])

    def test_open_hand_closes_on_weapon(self):
        """Only a hand that holds the weapon, in a clip that never closes it, takes the grip. It gives it back."""
        page = isolated_page(self)
        page.route("**/*", lambda route: route.fulfill(
            path=STATIC / urlparse(route.request.url).path.removeprefix("/ui/test/archive-static/"),
            content_type="text/javascript") if "archive-static" in route.request.url else route.fulfill(
            body=IMPORTS, content_type="text/html"))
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
        self.assertGreater(opened[0], 2)
        for value in (opened[1], *closed, *thrown, *removed):
            self.assertAlmostEqual(value, 0, places=5)

    def test_weapon_page_hangs_tassels(self):
        """Without a motion a weapon's tassel hangs, and the page still stops drawing once nothing moves."""
        page = isolated_page(self)
        if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
            self.skipTest("WebGL 2 unavailable")
        model = triangle()
        model["nodes"] += [dict(name="tassel", translation=[0, 1, 0], children=[2]), dict(name="tip", translation=[0, .5, 0])]
        model["scenes"][0]["nodes"].append(1)
        model["extras"] = dict(springs=[dict(rate=30, ratio=1, gravity=[0, -10, 0], bones=[
            dict(node=1, stiffness=1, drag=.4, force=[0, 0, 0], angular=0, radius=.01)])])
        html = PAGE.replace('id="stage"', 'id="stage" data-name="wp001001"').replace(
            '<button class="on" data-motion="/clip"></button>', "")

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
            const at = n => { const o = archiveViewer.model.getObjectByName(n); o.updateWorldMatrix(true, false); return o.matrixWorld.elements[13]; };
            return at("tassel") - at("tip");
        }"""
        page.evaluate("frames(30)")
        first = page.evaluate(drop)
        self.assertGreater(first, .4)
        page.evaluate("document.getElementById('spin').click(); frames(240)")
        self.assertEqual(page.evaluate("[frames(120), queue.size]"), [0, 0])
        self.assertAlmostEqual(page.evaluate(drop), first, places=6)
