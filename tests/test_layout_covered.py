"""The `covered` probe must not flag content that scrolls under a fixed or sticky bar.

Runs the real PROBE in a headless Chrome on small local pages (no model, no network). Skipped
when no Chrome/Chromium/Brave is installed.
"""

import itertools
import json
import urllib.parse

import pytest
from websockets.sync.client import connect

from account_state_check import chrome, layout

PHONE = (390, 844)

BASE_CSS = """
body{margin:0;font:16px sans-serif}
.bar{position:fixed;left:0;right:0;height:60px;background:#0a7;z-index:10}
.bar.bottom{bottom:0}.bar.top{top:0}
.filler{height:%dpx}
button,textarea,a.link{display:block;height:48px;width:200px}
"""


def page(body, css="", filler=1500):
    return f"<!doctype html><meta name=viewport content='width=device-width'><style>{BASE_CSS % filler}{css}</style>{body}"


class Tab:
    def __init__(self, ws, session):
        self.ws, self.session, self.ids = ws, session, itertools.count(1)

    def cdp(self, method, **params):
        msg_id = next(self.ids)
        message = {"id": msg_id, "method": method, "params": params}
        if self.session:
            message["sessionId"] = self.session
        self.ws.send(json.dumps(message))
        while True:
            msg = json.loads(self.ws.recv(timeout=20))
            if msg.get("id") == msg_id:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg["result"]

    def load(self, html):
        self.cdp("Page.navigate", url="data:text/html;charset=utf-8," + urllib.parse.quote(html))
        self.cdp("Runtime.evaluate", expression="new Promise(r => requestAnimationFrame(() => r(1)))", awaitPromise=True)

    def run(self, expression):
        return self.cdp("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)["result"].get("value")

    def covered(self, scroll_to=None):
        if scroll_to is not None:
            self.run(f"scrollTo(0, {scroll_to})")
            self.run("new Promise(r => requestAnimationFrame(() => r(1)))")
        return self.run(layout.PROBE)["covered"]


@pytest.fixture(scope="module")
def tab(tmp_path_factory):
    try:
        chrome.find_chrome()
    except RuntimeError:
        pytest.skip("no Chrome/Chromium/Brave installed")
    profile = tmp_path_factory.mktemp("profile")
    proc = chrome.launch(profile, 0, headless=True)
    try:
        _, ws_url = chrome.wait_ready(0, proc, timeout=30, profile_dir=profile)
        with connect(ws_url, max_size=None) as ws:
            browser = Tab(ws, None)
            target = browser.cdp("Target.createTarget", url="about:blank")["targetId"]
            session = browser.cdp("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            tab = Tab(ws, session)
            tab.cdp("Page.enable")
            tab.cdp("Emulation.setDeviceMetricsOverride", width=PHONE[0], height=PHONE[1], deviceScaleFactor=1, mobile=True)
            yield tab
    finally:
        chrome.stop(proc)


def under_bottom_bar_page(trailing_margin):
    # a long page: a textarea sits under the fixed bottom bar at the top of the page; a button ends the page
    return page(
        f"<div style='height:{PHONE[1] - 80}px'></div><textarea>t</textarea><div class=filler></div>"
        f"<button id=last style='margin-bottom:{trailing_margin}px'>Se déconnecter</button>"
        "<nav class='bar bottom' aria-label=Navigation>Navigation</nav>"
    )


def test_control_that_scrolls_under_a_bottom_bar_is_not_covered(tab):
    tab.load(under_bottom_bar_page(trailing_margin=100))
    assert tab.covered(scroll_to=0) == []


def test_control_still_under_the_bar_at_the_end_of_the_page_is_covered(tab):
    tab.load(under_bottom_bar_page(trailing_margin=0))
    covered = tab.covered(scroll_to=100000)
    assert [c["what"] for c in covered] == ['button#last "Se déconnecter"']
    assert 'nav "Navigation"' in covered[0]["by"] and "no scroll left" in covered[0]["note"]
    assert any("is under nav" in line for line in layout.findings({"layout": {"covered": covered, "offscreen": [], "viewport": PHONE}}))


def test_a_bar_with_a_margin_at_the_end_of_the_page_is_clean(tab):
    tab.load(under_bottom_bar_page(trailing_margin=100))
    assert tab.covered(scroll_to=100000) == []


def test_content_under_a_sticky_top_bar_is_not_covered_but_the_first_line_under_a_fixed_one_is(tab):
    body = ("<header class='bar top' style='position:sticky'>Annonces</header><div style='height:150px'></div>"
            "<a class=link href=#x id=l>Annonce</a><div class=filler></div>")
    tab.load(page(body))
    # scrolled 200 px: the link passes under the sticky title and can be scrolled back up
    assert tab.covered(scroll_to=200) == []
    fixed = ("<div class=filler style='height:0'></div><header class='bar top'>Annonces</header>"
             "<a class=link href=#x id=l style='margin-top:10px'>Annonce</a><div class=filler></div>")
    tab.load(page(fixed))
    # nothing above to scroll back to: the first link is under the fixed title for good
    assert [c["what"] for c in tab.covered(scroll_to=0)] == ['a#l "Annonce"']


def test_cookie_banner_on_a_page_that_does_not_scroll_is_covered(tab):
    body = ("<div style='position:absolute;bottom:10px;left:10px'><button id=accept style='height:40px'>Continuer</button></div>"
            "<div class='bar bottom' role=region aria-label=Cookies style='height:90px'>Nous utilisons des cookies</div>")
    tab.load(page(body, css="html,body{height:100%;overflow:hidden}"))
    assert [c["what"] for c in tab.covered()] == ['button#accept "Continuer"']


def test_floating_button_is_not_a_bar(tab):
    body = ("<div style='height:700px'></div><button id=x>Valider</button><div class=filler></div>"
            "<div style='position:fixed;left:72px;bottom:100px;width:56px;height:56px;border-radius:28px;background:#333;z-index:10'"
            " role=button aria-label=Chat></div>")
    tab.load(page(body))
    covered = tab.covered(scroll_to=0)
    assert [c["what"] for c in covered] == ['button#x "Valider"'] and covered[0]["note"] == ""


def clipped(tab, html):
    tab.load(html)
    return tab.run(layout.PROBE)["clipped"]


def test_text_cut_by_the_screen_edge_under_overflow_clip_is_reported(tab):
    body = "<section style='width:420px;margin-left:-15px'><h1>Titre trop large pour le telephone</h1></section>"
    found = clipped(tab, page(body, css="body{overflow-x:clip}", filler=0))
    assert [c["what"].split(" ")[0] for c in found] == ["h1"] and "left by" in found[0]["where"]
    assert any(line.startswith("clipped-text:") for line in layout.findings({"layout": {"clipped": found, "viewport": PHONE}}))
    assert not layout.layout_clean({"layout": {"clipped": found, "viewport": PHONE, "offscreen": [], "covered": []}})


def test_text_in_a_carousel_or_hidden_or_in_a_closed_drawer_is_not_clipped(tab):
    body = ("<div style='overflow-x:auto;width:390px'><div style='display:flex;width:1200px'><p style='width:500px'>Carte</p></div></div>"
            "<p style='display:none'>cache</p>"
            "<nav style='position:fixed;top:0;left:-300px;width:280px'><a href=#x>Menu</a></nav>"
            "<p>Texte normal</p>")
    assert clipped(tab, page(body, css="body{overflow-x:clip}", filler=0)) == []


def test_text_is_not_reported_as_clipped_when_the_page_scrolls_sideways(tab):
    body = "<p style='width:600px'>Trop large</p>"
    state = tab.load(page(body, filler=0)) or tab.run(layout.PROBE)
    assert state["clipped"] == [] and state["hscroll"]


def test_no_hscroll_when_body_or_html_clips_overflow_x(tab):
    for css in ("body{overflow-x:clip}", "body{overflow-x:hidden}", "html{overflow-x:clip}"):
        state = tab.load(page("<div style='width:405px;height:20px'>x</div>", css=css, filler=0)) or tab.run(layout.PROBE)
        assert state["hscroll"] is None, css
