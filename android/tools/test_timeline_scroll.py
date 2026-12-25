"""The Schedule's chart in a real browser (headless Chromium, via Playwright): moving sideways through time.

The chart shows a few weeks, and the only ways on were its buttons and the arrow keys. A sideways wheel, Shift
and the wheel, and a drag with the mouse now move it by days. The up-and-down wheel still scrolls the rows, and
where the chart is wider than its frame, as on a phone, the frame scrolls first.

Needs a browser; skipped without one.
"""

from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "overlays/python/web/static"
PAGE = """<!doctype html><style>{css} html,body{{margin:0}} #chart{{height:600px;display:flex;flex-direction:column}}</style>
<div id="chart"></div>
<script>window.BunkerView={{make:(tag,name,text)=>{{const e=document.createElement(tag);if(name)e.className=name;
  if(text)e.textContent=text;return e}},icon:()=>document.createElement("i"),count:n=>String(n)}}</script>
<script>{js}</script>
<script>
const DAY=86400000,first=Date.UTC(2021,6,28),events=[];
for(let i=0;i<120;i++)events.push({{key:"e"+i,kind:i%2?"event":"summon",title:"Run "+i,start:first+i*5*DAY,end:first+(i*5+12)*DAY}});
window.state={{days:42}};
BunkerTimeline(document.getElementById("chart"),{{state,events,now:null,hidden:new Set(),link:()=>null,
  kinds:[["summon","Summons"],["event","Events"]],
  words:{{zoom:["2 weeks","6 weeks","3 months"],month:"Month",origin:"Launch",timeline:"Timeline",prev:"Previous",
    next:"Next",empty:"Empty",range:"Range",filters:"Filters",open:"Open",all:"All",list:"List",soon:"{{n}} ending"}}}});
</script>"""


class TestTimelineScroll:
    @pytest.fixture
    def chart(self, page_factory):
        def open_chart(width):
            page = page_factory(viewport={"width": width, "height": 700})
            page.set_content(
                PAGE.format(
                    css=(STATIC / "css/run-timeline.css").read_text(encoding="utf-8"),
                    js=(STATIC / "js/run-timeline.js").read_text(encoding="utf-8"),
                )
            )
            box = page.locator(".rt-board").bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            return page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

        return open_chart

    @staticmethod
    def starts(page):
        page.wait_for_timeout(150)
        return page.evaluate("state.anchor")

    def test_wheel_and_drag_move_through_time(self, chart):
        page, x, y = chart(1400)
        start = self.starts(page)
        shown = page.inner_text(".rt-interval")
        page.keyboard.down("Shift")
        page.mouse.wheel(0, 300)
        page.keyboard.up("Shift")
        shifted = self.starts(page)
        assert shifted > start
        page.mouse.wheel(400, 0)
        later = self.starts(page)
        assert later > shifted
        # Up and down is the rows', as before.
        page.mouse.wheel(0, 100)
        assert self.starts(page) == later
        # A drag to the right brings earlier days in, and its end is not a click on what lies under it.
        chosen = page.evaluate("state.active")
        page.mouse.down()
        page.mouse.move(x + 300, y, steps=10)
        page.mouse.up()
        assert self.starts(page) < later
        assert page.evaluate("state.active") == chosen
        assert "rt-dragging" not in page.locator(".rt-board").get_attribute("class")
        # It stops at the first day, where the button back is off too.
        for _ in range(40):
            page.mouse.wheel(-3000, 0)
        page.wait_for_timeout(150)
        assert page.inner_text(".rt-interval") == shown
        assert page.locator(".rt-steps button").first.is_disabled()
        # A plain click still chooses.
        other = page.locator(".rt-run[aria-pressed=false]").first
        key = other.get_attribute("data-key")
        other.click()
        assert page.evaluate("state.active") == key

    def test_phone_frame_scrolls_first(self, chart):
        page, _, _ = chart(390)
        start = self.starts(page)
        page.mouse.wheel(200, 0)
        assert self.starts(page) == start
        assert page.evaluate("document.querySelector('.rt-board').scrollLeft") == 200
        # At the frame's end the days move on.
        for _ in range(6):
            page.mouse.wheel(400, 0)
        assert self.starts(page) > start
