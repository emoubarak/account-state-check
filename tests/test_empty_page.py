"""The model is never asked to decide on a page with no text and no control.

Observed on a phone: the first observation was taken before the app had rendered anything
(`text == ""`, no element), jev's model answered `blocked`, and the check stopped with 0 actions.
`run_goal` now waits and observes again before every decision. The browser tests run a real
headless Chrome against a local page whose content only appears after a delay (no model, no
network: jev's `choose` is replaced). Skipped when no Chrome/Chromium/Brave is installed.
"""

import http.server
import os
import threading
import time

import pytest

from account_state_check import agent, chrome

# browser_harness reads its daemon name when it is first imported: a name of our own keeps these tests away from
# the daemon (and the Chrome) of a real run happening at the same time. Set here, at collection, before any import.
os.environ.setdefault("BU_NAME", "account-state-check-tests")

FILLED = {"text": "Add to favorites", "actions": [{"kind": "click", "label": "Add"}, {"kind": "wait"}]}
BLANK = {"text": "", "actions": [{"kind": "wait"}, {"kind": "scroll"}]}
SKELETON = {"text": "", "actions": [{"kind": "click", "label": "Back"}, {"kind": "wait"}]}  # app bar only


def test_is_empty():
    assert agent.is_empty(BLANK)
    assert agent.is_empty({"text": "  \n", "actions": []})
    assert not agent.is_empty(FILLED)
    assert not agent.is_empty({"text": "", "actions": [{"kind": "fill"}]})  # a control is enough
    assert not agent.is_empty({"text": "Hello", "actions": []})  # so is a text


class FakeAgent:
    screenshots = False

    def __init__(self, pages):
        self.pages, self.reads = list(pages), 0
        self.state = {"page": self.pages[0]}
        self.browser = self

    def observe(self, screenshot=False):
        self.reads += 1
        return self.pages[min(self.reads, len(self.pages) - 1)]


def test_await_content_observes_again_until_the_page_fills():
    fake = FakeAgent([BLANK, BLANK, FILLED])
    agent.await_content(fake, time.monotonic() + 5, pause=0.01, echo=lambda *_: None)
    assert fake.state["page"] is FILLED and fake.reads == 2


def test_await_content_waits_while_only_an_app_bar_is_there():
    fake = FakeAgent([SKELETON, SKELETON, FILLED])
    agent.await_content(fake, time.monotonic() + 5, pause=0.01, echo=lambda *_: None)
    assert fake.state["page"] is FILLED


def test_await_content_lets_an_icon_only_page_through_at_the_limit():
    fake = FakeAgent([SKELETON])
    agent.await_content(fake, time.monotonic() + 0.2, pause=0.05, echo=lambda *_: None)  # no raise
    assert fake.reads >= 1


def test_await_content_does_not_read_a_page_that_has_content():
    fake = FakeAgent([FILLED])
    agent.await_content(fake, time.monotonic() + 5, pause=0.01)
    assert fake.reads == 0


def test_await_content_gives_up_at_the_limit():
    fake = FakeAgent([BLANK])
    with pytest.raises(agent.EmptyPage):
        agent.await_content(fake, time.monotonic() + 0.2, pause=0.05, echo=lambda *_: None)


# ---- a real browser, a local app that renders late -------------------------------------------

# `bar`: the app bar is there at once, like a back button with an icon and no text. A control alone is not a loaded page.
LATE = """<!doctype html><meta name=viewport content='width=device-width'><title>App</title>
%(bar)s<div id=root></div>
<script>setTimeout(() => { document.getElementById('root').innerHTML =
  '<h1>Phone listing</h1><button>Add to favorites</button>'; }, %(delay)d)</script>"""
BAR = "<header><button aria-label=Back><svg width=16 height=16></svg></button></header>"


@pytest.fixture
def app():
    servers = []

    def serve(delay_ms, bar=True):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = (LATE % {"bar": BAR if bar else "", "delay": delay_ms}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/"

    yield serve
    for server in servers:
        server.shutdown()


@pytest.fixture
def browser(tmp_path, monkeypatch):
    pytest.importorskip("jev_ultrafast")
    try:
        chrome.find_chrome()
    except RuntimeError:
        pytest.skip("no Chrome/Chromium/Brave installed")
    proc = agent.start_browser(chrome, tmp_path, headed=False)
    seen = []

    def choose(page, goal, history):
        seen.append(page)
        return {"choice": "DONE", "operation": "DONE", "target": None, "confidence": 1.0,
                "probabilities": {"DONE": 1.0}, "usage": {}, "latency_ms": 0}

    monkeypatch.setattr("jev_ultrafast.agent.choose", choose)
    try:
        yield seen
    finally:
        chrome.stop(proc)


def test_the_model_decides_on_the_page_once_it_has_rendered(app, browser):
    state, error = agent.run_goal(app(2500), "add it to the favorites", budget=60, viewport=(390, 844, 2),
                                  echo=lambda *_: None)
    assert error is None and state["status"] == "done"
    assert len(browser) == 1  # one decision, taken on a page that has its content
    assert "Phone listing" in browser[0]["text"]


def test_a_page_that_stays_empty_says_so_and_the_model_is_not_asked(app, browser):
    state, error = agent.run_goal(app(600_000, bar=False), "add it to the favorites", budget=60, viewport=(390, 844, 2),
                                  echo=lambda *_: None, empty_wait=1.5)
    assert error.startswith("page stayed empty")
    assert browser == [] and state["decisions"] == [] and state["history"] == []
