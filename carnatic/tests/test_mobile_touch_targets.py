"""
test_mobile_touch_targets.py — ADR-221 mobile touch-target tiers.

Static half (always runs): pins the CSS tokens, the option-A row geometry, the
hidden mobile Stop buttons, the long-press-to-stop wiring and the Undo paths.

Geometric half (runs when Playwright, a Chromium build and the Cytoscape CDN
are reachable): renders the built ``carnatic/graph.html`` at phone widths and
measures *effective* hit regions — ``elementFromPoint`` sampled on a grid, so
``::after`` extensions and neighbour occlusion are accounted for. A layout box
or an ``::after`` inset is not a hit area: dense neighbours split the space
between them, so only the measured region counts.

Failure means a mobile control shrank below its tier, or the Stop / Undo
contract drifted; fix base.html / media_player.js and UIMAP.md §5 together.
"""
from __future__ import annotations

import glob
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent.parent
TEMPLATES = ROOT / "carnatic" / "render" / "templates"
BASE = TEMPLATES / "base.html"
PLAYER = TEMPLATES / "media_player.js"
GRAPH_HTML = ROOT / "carnatic" / "graph.html"

TAP_MIN = 44      # tier A
TAP_MIN_B = 36    # tier B
SAMPLE_STEP = 2   # px grid of the hit-region sampler (measurement tolerance)


def _adr221_block() -> str:
    css = BASE.read_text(encoding="utf-8")
    start = css.index("ADR-221: mobile touch-target tiers")
    return css[start: css.index("</style>", start)]


# ── Static contract ─────────────────────────────────────────────────────────

def test_tier_tokens_are_defined():
    block = _adr221_block()
    assert re.search(r"--tap-min:\s*44px;", block)
    assert re.search(r"--tap-min-b:\s*36px;", block)
    assert re.search(r"--tap-gutter:\s*8px;", block)


def test_mobile_rows_use_option_a_cells():
    """D2: on phones ▶ and + are two abutting 44px cells (row pitch 44)."""
    block = _adr221_block()
    mobile = block[block.index("@media (max-width: 768px)"):]
    assert re.search(r"--row-act-size:\s*var\(--tap-min\);", mobile)
    assert re.search(r"--row-act-gap:\s*0px;", mobile)
    # The ::after extensions are reset — the box is the target.
    for sel in (".rec-play-btn::after", ".mp-plus-btn::after",
                ".section-play-btn::after", ".section-enqueue-btn::after",
                ".track-result-play::after", ".track-result-enqueue::after"):
        assert sel in mobile, f"{sel} must be reset on mobile"
    assert "padding-left: var(--tap-gutter)" in mobile, \
        "the row action column must carry the inert gutter"


def test_mobile_hides_stop_buttons():
    """D4: Stop is a long-press on Pause on phones; no Stop button is shown."""
    mobile = _adr221_block()
    assert re.search(r"#pb-stop,\s*\.mp-queue-stop\s*\{\s*display:\s*none", mobile)


def test_long_press_stop_is_wired_to_both_pause_toggles():
    js = PLAYER.read_text(encoding="utf-8")
    assert "function _bindLongPressStop(btn)" in js
    assert "_bindLongPressStop(play);" in js, "Playlist Bar ▶/❚❚ must stop on long-press"
    assert "if (isCurrent) _bindLongPressStop(playBtn);" in js, \
        "the editor's current-row toggle must stop on long-press"
    assert "e.pointerType === 'mouse'" in js, "a held mouse button must not stop"
    # The click that trails a fired long-press must not restart playback.
    assert js.count("_consumeLongPress()") >= 3


def test_queue_replace_and_remove_offer_undo():
    """D5: replacing a live queue and removing an item are undoable."""
    js = PLAYER.read_text(encoding="utf-8")
    m = re.search(r"window\.startMediaQueue = function[\s\S]*?\n\};", js)
    assert m, "window.startMediaQueue missing"
    body = m.group(0)
    assert "MediaQueue.snapshot()" in body and "'Queue replaced'" in body
    assert "MediaQueue.restore(prev)" in body
    assert "_removeQueueItemWithUndo(i)" in js
    assert re.search(r"function _removeQueueItemWithUndo\(i\)[\s\S]*?'Removed'", js)


# ── Geometric audit (optional: needs Playwright + Chromium + CDN) ───────────

_HIT_JS = r"""
(sel) => {
  const STEP = %d, PAD = 14;
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    // Only fully on-screen, unclipped targets: skip rows scrolled to an edge.
    const probe = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (!probe || !(probe === el || el.contains(probe))) continue;
    let cut = false;
    for (let p = el.parentElement; p && !cut; p = p.parentElement) {
      if (!/auto|scroll/.test(getComputedStyle(p).overflowY) || p.scrollHeight <= p.clientHeight) continue;
      const pr = p.getBoundingClientRect(), top = pr.top + p.clientTop;
      cut = r.top < top || r.bottom > top + p.clientHeight;
    }
    if (cut) continue;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9, n = 0;
    for (let y = Math.max(0, r.top - PAD); y <= Math.min(innerHeight - 1, r.bottom + PAD); y += STEP)
      for (let x = Math.max(0, r.left - PAD); x <= Math.min(innerWidth - 1, r.right + PAD); x += STEP) {
        const h = document.elementFromPoint(x, y);
        if (h && (h === el || el.contains(h))) { n++; x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
      }
    if (!n) continue;
    out.push({ w: x1 - x0 + STEP, h: y1 - y0 + STEP,
               label: (el.getAttribute('aria-label') || el.title || el.textContent || '').trim().slice(0, 30) });
  }
  return out;
}
""" % SAMPLE_STEP


def _chromium_path():
    hits = sorted(glob.glob(os.path.expanduser(
        "~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome")))
    return hits[-1] if hits else None


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    if not GRAPH_HTML.exists():
        pytest.skip("graph.html not rendered — run bani-render")
    pw = sync_api.sync_playwright().start()
    try:
        try:
            b = pw.chromium.launch()
        except Exception:
            exe = _chromium_path()
            if not exe:
                pytest.skip("no Chromium build available for Playwright")
            b = pw.chromium.launch(executable_path=exe)
    except Exception as exc:   # pragma: no cover — environment-dependent
        pw.stop()
        pytest.skip(f"Chromium unavailable: {exc}")
    yield b
    b.close()
    pw.stop()


def _page(browser, width, height):
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              is_mobile=True, has_touch=True)
    ctx.route("**/*", lambda r: r.continue_()
              if r.request.url.startswith(("file:", "data:")) or "cdnjs.cloudflare.com" in r.request.url
              else r.abort())
    pg = ctx.new_page()
    pg.goto(GRAPH_HTML.as_uri())
    pg.wait_for_timeout(2500)
    if not pg.evaluate("typeof cytoscape !== 'undefined'"):
        ctx.close()
        pytest.skip("Cytoscape CDN unreachable — app cannot boot offline")
    return ctx, pg


def _hits(pg, sel):
    return pg.evaluate(_HIT_JS, sel)


def _assert_min(hits, minimum, what):
    assert hits, f"no measurable {what}"
    small = [h for h in hits if min(h["w"], h["h"]) < minimum - SAMPLE_STEP]
    assert not small, f"{what} below {minimum}px: {small[:3]}"


def _play_first_trail_row(pg):
    pg.evaluate("setPanelState('TRAIL',{force:true})")
    pg.wait_for_timeout(600)
    pg.locator("#left-sidebar .rec-play-btn").filter(visible=True).nth(2).tap()
    pg.wait_for_timeout(1200)


@pytest.mark.parametrize("width,height", [(390, 844), (360, 780)])
def test_panel_row_actions_are_tier_a(browser, width, height):
    ctx, pg = _page(browser, width, height)
    try:
        for state, panel in (("TRAIL", "#left-sidebar"), ("MUSICIAN", "#right-sidebar")):
            pg.evaluate(f"setPanelState('{state}',{{force:true}})")
            pg.wait_for_timeout(700)
            for sel in (f"{panel} .rec-play-btn", f"{panel} .mp-plus-btn",
                        f"{panel} .section-play-btn", f"{panel} .section-enqueue-btn"):
                _assert_min(_hits(pg, sel), TAP_MIN, f"{state} {sel}")
    finally:
        ctx.close()


@pytest.mark.parametrize("width,height", [(390, 844), (360, 780)])
def test_search_row_actions_are_tier_a(browser, width, height):
    ctx, pg = _page(browser, width, height)
    try:
        pg.locator("#track-search-input").tap()
        pg.wait_for_timeout(400)
        pg.locator("#track-search-input").fill("kalyani")
        pg.wait_for_timeout(900)
        for sel in (".track-result-play", ".track-result-enqueue"):
            _assert_min(_hits(pg, sel), TAP_MIN, sel)
    finally:
        ctx.close()


@pytest.mark.parametrize("width,height", [(390, 844), (360, 780)])
def test_playlist_bar_and_editor(browser, width, height):
    ctx, pg = _page(browser, width, height)
    try:
        _play_first_trail_row(pg)
        pg.evaluate("setPanelState('IDLE')")
        pg.wait_for_timeout(600)
        # D6: gapless cells, 44px where the phone allows (≈41px at 360).
        bar_min = min(TAP_MIN, (width - 32) // 8)
        _assert_min(_hits(pg, "#playlist-bar > .pb-btn, #playlist-bar .pb-transport > .pb-btn"),
                    bar_min, "Playlist Bar buttons")
        assert pg.evaluate("getComputedStyle(document.getElementById('pb-stop')).display") == "none"
        assert "hold to stop" in pg.get_attribute("#pb-play", "title")
        pg.locator("#pb-count").tap()
        pg.wait_for_timeout(700)
        _assert_min(_hits(pg, ".mp-queue-play, .mp-queue-op, .mp-queue-remove"),
                    TAP_MIN, "Playlist Editor row actions")
    finally:
        ctx.close()


def test_header_icons_keep_tier_b_after_neighbours(browser):
    """Measured regions are exclusive, so an overlap with a neighbour shows
    up as a shrunken region (the old palette button measured 20×24)."""
    ctx, pg = _page(browser, 360, 780)
    try:
        # ADR-223: the history pills are drawn only once they lead somewhere.
        for raga in ("kapi", "reetigowla", "mukhari"):
            pg.evaluate("r => triggerBaniSearch('raga', r)", raga)
            pg.wait_for_timeout(300)
        pg.evaluate("panelBack()")
        pg.wait_for_timeout(500)
        for sel in ("#view-selector .view-btn", "#search-bar", "#palette-btn", "#help-btn",
                    "#panel-back-btn", "#panel-fwd-btn"):
            _assert_min(_hits(pg, sel), TAP_MIN_B, f"header {sel}")
        pg.locator("#track-search-input").tap()
        pg.wait_for_timeout(300)
        _assert_min(_hits(pg, "#search-close"), TAP_MIN_B, "header #search-close")
    finally:
        ctx.close()


def test_touch_long_press_on_pause_stops_and_swallows_click(browser):
    ctx, pg = _page(browser, 390, 844)
    try:
        _play_first_trail_row(pg)
        pg.evaluate("setPanelState('IDLE')")
        pg.wait_for_timeout(500)
        assert pg.evaluate("MediaQueue.currentKey") is not None
        # A held mouse button never stops.
        pg.evaluate("""() => document.getElementById('pb-play').dispatchEvent(
            new PointerEvent('pointerdown', {pointerType: 'mouse', bubbles: true}))""")
        pg.wait_for_timeout(800)
        pg.evaluate("""() => document.getElementById('pb-play').dispatchEvent(
            new PointerEvent('pointerup', {pointerType: 'mouse', bubbles: true}))""")
        assert pg.evaluate("MediaQueue.currentKey") is not None
        # A touch hold stops; the click that follows must not restart playback.
        pg.evaluate("""() => document.getElementById('pb-play').dispatchEvent(
            new PointerEvent('pointerdown', {pointerType: 'touch', bubbles: true}))""")
        pg.wait_for_timeout(800)
        pg.evaluate("""() => { const b = document.getElementById('pb-play');
            b.dispatchEvent(new PointerEvent('pointerup', {pointerType: 'touch', bubbles: true}));
            b.click(); }""")
        pg.wait_for_timeout(500)
        assert pg.evaluate("MediaQueue.currentKey") is None
        assert pg.evaluate("MediaQueue.items.length") >= 1, "Stop keeps the list"
    finally:
        ctx.close()
