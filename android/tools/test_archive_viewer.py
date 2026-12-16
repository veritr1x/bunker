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
