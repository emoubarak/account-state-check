"""Does the page fit the screen? Things a model reading text cannot see.

The agent reads what the page says and offers; it cannot tell that a language menu opens
half outside a 390 px phone, or that a fixed cookie banner sits on top of the menu's last
button. Both are real, both ship in green builds. After the agent has finished, this module
reads the geometry of the page it ended on (open popups included, since that is the state a
user is in) and reports:

* offscreen: a visible control or popup that sticks out of the viewport (left or right; also
  top or bottom when it is fixed to the screen). A popup that a container clips counts (that
  is the bug: half a menu). An in-flow control inside a carousel or a scrolling panel does not.
* covered: a visible control whose centre is painted over by something else that is not a
  modal dialog the control sits outside of: a cookie banner, a floating chat button, a
  sticky bar. One exception: a control in the flow of a scrolling container that passes under
  a fixed or sticky BAR (full width, glued to the top or bottom edge of the screen or of its
  scroller: tab bar, action bar, sticky title) is reachable by scrolling, so it is not
  reported while the container can still scroll far enough to clear it. It is reported once
  no scroll is left (the page is at its end and the control is still under the bar), and
  always when the cover is not a bar (floating button, card, popup) or the control itself
  is fixed or sticky.
* hscroll: the page itself scrolls sideways, with the widest elements responsible.
* clipped-text: a visible text element (h1-h6, p, li, a, button, span with its own text) whose box
  sticks out of the window on the left or right while the document does NOT scroll sideways
  (nothing overflows, or html/body clip it, for instance `body { overflow-x: clip }` hides the overflow: the text is cut off and no
  scrollbar tells). Elements inside a horizontally scrolling container (carousel), hidden ones
  and boxes wholly off-screen (closed drawer) are ignored.

    account-state-check ask --viewport phone --goal "Open the menu, then the language picker, then stop."
    account-state-check ask --viewport phone --no-seed …        # first visit: the consent banner is shown

Findings are facts about pixels at one viewport and one moment. Look at the `--shot` before
reporting one: a decorative element that is meant to bleed off the edge is a false positive.
"""

VIEWPORTS = {
    "phone": (390, 844),
    "small-phone": (360, 740),
    "tablet": (768, 1024),
    "laptop": (1280, 800),
}


def parse_viewport(value):
    """'phone', '390x844' or '390x844@3' -> (width, height, device_scale_factor)."""
    if not value:
        return None
    text = value.strip().lower()
    scale = 2
    if "@" in text:
        text, _, dpr = text.partition("@")
        scale = float(dpr)
    if text in VIEWPORTS:
        width, height = VIEWPORTS[text]
    else:
        try:
            width, height = (int(n) for n in text.split("x"))
        except ValueError:
            raise SystemExit(f"bad viewport {value!r}: use {', '.join(VIEWPORTS)}, or WIDTHxHEIGHT[@DPR] like 390x844@3")
    return width, height, scale


def apply_viewport(session, viewport):
    """Emulate a phone-sized screen on the agent's tab. jev sets its own 1120x780 window when
    it starts, so this runs after the Agent exists and is repeated on every navigation by Chrome."""
    from browser_harness.helpers import cdp

    width, height, scale = viewport
    cdp("Emulation.setDeviceMetricsOverride", session_id=session, width=width, height=height,
        deviceScaleFactor=scale, mobile=width < 800, screenWidth=width, screenHeight=height)
    # A phone has a touch screen: without this, (pointer: coarse) and (hover: none) never match and every
    # touch-only layout (bigger targets, a key bar, no hover menus) stays hidden from the probe.
    cdp("Emulation.setTouchEmulationEnabled", session_id=session, enabled=width < 800, maxTouchPoints=5)


PROBE = r"""
(() => {
  const vw = document.documentElement.clientWidth, vh = innerHeight, TOL = 1.5;
  const INTERACTIVE = 'a[href],button,input:not([type=hidden]),select,textarea,summary,'
    + '[role=button],[role=link],[role=option],[role=menuitem],[role=tab],[role=checkbox],'
    + '[role=switch],[tabindex]:not([tabindex="-1"])';
  const POPUP = '[role=listbox],[role=menu],[role=dialog],[role=alertdialog],[role=tooltip],[popover]';
  const visible = el => el.checkVisibility
    ? el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})
    : !!(el.offsetWidth || el.offsetHeight);
  const describe = el => {
    const role = el.getAttribute('role');
    const text = (el.getAttribute('aria-label') || el.innerText || el.value || el.title || '')
      .replace(/\s+/g, ' ').trim().slice(0, 40);
    const id = el.id ? '#' + el.id : '';
    return el.tagName.toLowerCase() + id + (role ? '[role=' + role + ']' : '') + (text ? ' "' + text + '"' : '');
  };
  // The part of the element a user could see: its box cut by every scrolling or clipping ancestor.
  const shown = el => {
    const r = el.getBoundingClientRect();
    let l = r.left, t = r.top, rr = r.right, b = r.bottom, fixed = false;
    for (let a = el; a && a.nodeType === 1; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.position === 'fixed') fixed = true;
      if (a === el || a === document.documentElement || a === document.body) continue;
      if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') {
        const ar = a.getBoundingClientRect();
        if (cs.overflowX !== 'visible') { l = Math.max(l, ar.left); rr = Math.min(rr, ar.right); }
        if (cs.overflowY !== 'visible') { t = Math.max(t, ar.top); b = Math.min(b, ar.bottom); }
      }
    }
    return {l, t, r: rr, b, fixed, w: rr - l, h: b - t};
  };
  const inert = el => !!el.closest('[inert],[aria-hidden=true]');
  // How far a user can still scroll to move `el` (in flow) up (down) or down (up): the room left in every
  // scrolling ancestor, then in the page. A fixed or sticky ancestor stops the walk (the page does not move it).
  const scrollRoom = el => {
    const room = {down: 0, up: 0, pinned: false};
    let page = true;
    for (let a = el; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (a !== el && ['auto', 'scroll', 'overlay'].includes(cs.overflowY) && a.scrollHeight > a.clientHeight + 1) {
        room.down += Math.max(0, a.scrollHeight - a.clientHeight - a.scrollTop);
        room.up += Math.max(0, a.scrollTop);
      }
      if (cs.position === 'fixed' || cs.position === 'sticky') { page = false; room.pinned = a === el; break; }
    }
    if (page && !['hidden', 'clip'].includes(getComputedStyle(document.documentElement).overflowY)) {
      const root = document.scrollingElement || document.documentElement;
      room.down += Math.max(0, root.scrollHeight - root.clientHeight - root.scrollTop);
      room.up += Math.max(0, root.scrollTop);
    }
    return room;
  };
  // 'top' or 'bottom' when `cover` is a bar: fixed or sticky, nearly as wide as the screen (or the scroller it
  // sticks in), at most half as tall, glued to that edge. Null for a floating button, a card, a popup.
  const barEdge = cover => {
    const cs = getComputedStyle(cover);
    if (cs.position !== 'fixed' && cs.position !== 'sticky') return null;
    let ref = {l: 0, t: 0, r: vw, b: vh};
    if (cs.position === 'sticky') {
      for (let a = cover.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
        const o = getComputedStyle(a);
        if (o.overflowX !== 'visible' || o.overflowY !== 'visible') {
          const ar = a.getBoundingClientRect();
          ref = {l: Math.max(0, ar.left), t: Math.max(0, ar.top), r: Math.min(vw, ar.right), b: Math.min(vh, ar.bottom)};
          break;
        }
      }
    }
    const r = cover.getBoundingClientRect();
    if (r.width < 0.9 * (ref.r - ref.l) || r.height > 0.5 * (ref.b - ref.t)) return null;
    const gapTop = Math.abs(r.top - ref.t), gapBottom = Math.abs(ref.b - r.bottom);
    if (Math.min(gapTop, gapBottom) > 24) return null;
    return gapBottom <= gapTop ? 'bottom' : 'top';
  };
  const out = {viewport: [vw, vh], offscreen: [], covered: [], hscroll: null, clipped: []};
  const seen = new Set();
  const nodes = [...document.querySelectorAll(INTERACTIVE + ',' + POPUP)];

  for (const el of nodes) {
    if (!visible(el) || inert(el)) continue;
    const s = shown(el);
    if (s.w < 2 || s.h < 2) continue;
    // A popup (menu, listbox, dialog, anything absolutely positioned) is not content that scrolls
    // into view: a container that clips it sideways hides part of it, which is the bug. So its
    // raw box is judged against the screen. In-flow controls in a carousel use the clipped box.
    const raw = el.getBoundingClientRect(), pos = getComputedStyle(el).position;
    const popupLike = el.matches(POPUP) || pos === 'absolute' || pos === 'fixed';
    const L = popupLike ? raw.left : s.l, R = popupLike ? raw.right : s.r;
    const sides = [];
    if (L < -TOL) sides.push('left by ' + Math.round(-L) + 'px');
    if (R > vw + TOL) sides.push('right by ' + Math.round(R - vw) + 'px');
    if (s.fixed && s.t < -TOL) sides.push('top by ' + Math.round(-s.t) + 'px');
    if (s.fixed && s.b > vh + TOL) sides.push('bottom by ' + Math.round(s.b - vh) + 'px');
    if (sides.length && !seen.has(el)) {
      seen.add(el);
      out.offscreen.push({what: describe(el), where: sides.join(', ')});
    }
  }

  for (const el of nodes.filter(n => n.matches(INTERACTIVE))) {
    if (!visible(el) || inert(el) || getComputedStyle(el).pointerEvents === 'none') continue;
    const s = shown(el);
    const l = Math.max(s.l, 0), r = Math.min(s.r, vw), t = Math.max(s.t, 0), b = Math.min(s.b, vh);
    if (r - l < 2 || b - t < 2) continue;   // not on screen: scrolled away, not covered
    const top = document.elementFromPoint((l + r) / 2, (t + b) / 2);
    if (!top || el.contains(top) || top.contains(el)) continue;
    if (el.labels && [...el.labels].some(x => x.contains(top))) continue;
    if (top.closest('nextjs-portal,vite-error-overlay,#webpack-dev-server-client-overlay')) continue;   // dev-server tooling, not the app
    // a modal covering the page is its job; the point may land on the dialog itself or on a backdrop that wraps it
    const MODAL = '[aria-modal=true],dialog[open]';
    const modal = top.closest(MODAL) || top.querySelector(MODAL);
    if (modal && !modal.contains(el)) continue;
    let cover = top;
    for (let a = top; a && a !== document.body; a = a.parentElement) {
      const p = getComputedStyle(a).position;
      if (p === 'fixed' || p === 'sticky') { cover = a; break; }
    }
    // a bar over content that scrolls under it is not a defect when scrolling clears the control
    const edge = barEdge(cover);
    let note = '';
    if (edge) {
      const cr = cover.getBoundingClientRect(), cy = (t + b) / 2;
      const room = scrollRoom(el);
      const need = edge === 'bottom' ? cy - cr.top + 1 : cr.bottom - cy + 1;
      const have = edge === 'bottom' ? room.down : room.up;
      if (have >= need - 1) continue;
      if (!room.pinned) note = 'no scroll left to clear it, ' + Math.ceil(need - have) + 'px short';
    }
    out.covered.push({what: describe(el), by: describe(cover), note});
  }

  const doc = document.documentElement;
  // html/body with overflow-x hidden or clip: the page cannot scroll sideways, whatever scrollWidth says
  const rootClips = [document.documentElement, document.body].some(e => ['hidden', 'clip'].includes(getComputedStyle(e).overflowX));
  if (!rootClips && doc.scrollWidth > vw + TOL) {
    const wide = [];
    for (const el of document.body.querySelectorAll('*')) {
      if (!visible(el)) continue;
      const s = shown(el);
      if (s.w >= 2 && s.r > vw + TOL) wide.push({what: describe(el), by: Math.round(s.r - vw)});
    }
    wide.sort((x, y) => y.by - x.by);
    out.hscroll = {scrollWidth: doc.scrollWidth, widest: wide.slice(0, 5)};
  }
  // the document cannot be scrolled sideways: nothing overflows, or html/body clip it
  if (!out.hscroll || rootClips) {
    const TEXT = 'h1,h2,h3,h4,h5,h6,p,li,a,button,span';
    const W = innerWidth, CT = 1;
    const hasOwnText = el => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    const inHScroller = el => {
      for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
        if (['auto', 'scroll', 'overlay'].includes(getComputedStyle(a).overflowX) && a.scrollWidth > a.clientWidth + 1) return true;
      }
      return false;
    };
    for (const el of document.body.querySelectorAll(TEXT)) {
      if (!visible(el) || inert(el)) continue;
      if (el.tagName === 'SPAN' && !hasOwnText(el)) continue;
      if (!(el.innerText || '').trim()) continue;
      if (inHScroller(el)) continue;
      const s = shown(el);
      if (s.w < 2 || s.h < 2) continue;
      if (s.r <= 0 || s.l >= W) continue;   // wholly off-screen: a closed drawer, not cut text
      const sides = [];
      if (s.l < -CT) sides.push('left by ' + Math.round(-s.l) + 'px');
      if (s.r > W + CT) sides.push('right by ' + Math.round(s.r - W) + 'px');
      if (sides.length) out.clipped.push({what: describe(el), where: sides.join(', ')});
    }
    out.clipped = out.clipped.slice(0, 20);
  }
  out.offscreen = out.offscreen.slice(0, 20);
  out.covered = out.covered.slice(0, 20);
  return out;
})()
"""


def probe(session):
    """Run the geometry probe on the agent's tab. Never raises: a probe that fails is a note."""
    try:
        from browser_harness.helpers import cdp

        response = cdp("Runtime.evaluate", session_id=session, expression=PROBE, returnByValue=True)
        if response.get("exceptionDetails"):
            return {"error": response["exceptionDetails"].get("text", "probe failed")}
        return response.get("result", {}).get("value") or {"error": "probe returned nothing"}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def findings(state):
    """Every layout problem found, one readable line each. Empty when the page fits."""
    found = (state or {}).get("layout") or {}
    lines = [f"offscreen: {o['what']} sticks out {o['where']}" for o in found.get("offscreen", [])]
    lines += [f"covered: {c['what']} is under {c['by']}" + (f" ({c['note']})" if c.get("note") else "")
              for c in found.get("covered", [])]
    lines += [f"clipped-text: {c['what']} is cut off by the screen edge ({c['where']}), the page does not scroll sideways"
              for c in found.get("clipped", [])]
    if found.get("hscroll"):
        wide = "; ".join(f"{w['what']} (+{w['by']}px)" for w in found["hscroll"]["widest"])
        lines.append(f"hscroll: the page scrolls sideways (scrollWidth {found['hscroll']['scrollWidth']}"
                     f" > {found['viewport'][0]}px). Widest: {wide or 'none found'}")
    return lines


def layout_clean(state):
    """For a Check: True when the page the agent ended on fits the screen and nothing covers a control.

    A probe that could not run is not a pass: it returns False, so a silent failure never
    reads as a clean layout."""
    found = (state or {}).get("layout")
    if not found or found.get("error"):
        return False
    return not findings(state)
