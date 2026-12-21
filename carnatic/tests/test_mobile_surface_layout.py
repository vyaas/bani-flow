"""
test_mobile_surface_layout.py — regression guard for two mobile rendering bugs.

1. Panel withdrawal on the raga wheel. Tapping a wheel element opened a drawer
   (TRAIL/MUSICIAN) and a deferred view refit immediately closed it again: the
   refit ran ``syncRagaWheelToFilter`` -> ``_triggerMelaExpand``, which
   synthesized a mela click whose handler unconditionally called
   ``setPanelState('IDLE')`` on mobile. The handler must ignore programmatic
   sync clicks (``window._wheelPreviewNoPanel``).

2. The mobile chrome line. ADR-200 / ADR-219: the search bar's bottom edge is
   the line ridden by the Playlist Bar (top: var(--chrome-top)); the mobile bar
   sits below the drawers (z-index 210 vs 220) so an open panel draws over it.
   Both drawers span the inactive header band from the viewport top (top: 0)
   and drop to the chrome line only while the roll-down search drawer is open.
   The canvas alone is pushed clear of a live bar via --playlist-ui-bottom, so
   the view never runs under it.

Also pins a scope fix: ``switchView`` (defined outside the wheel IIFE) referenced
the IIFE-private ``_wdpData`` and threw a ReferenceError on raga-view entry.

Failure here means mobile layout/sync drifted; update base.html / mobile.js /
raga_wheel.js (and UIMAP.md §4/§5) in the same commit.
"""
from __future__ import annotations

import re
from pathlib import Path

TEMPLATES = (
    Path(__file__).parent.parent.parent
    / "carnatic" / "render" / "templates"
)
BASE = TEMPLATES / "base.html"
MOBILE = TEMPLATES / "mobile.js"
WHEEL = TEMPLATES / "raga_wheel.js"
EMPTY = TEMPLATES / "empty_tutorials.js"
BANI = TEMPLATES / "bani_flow.js"
PERMALINK = TEMPLATES / "permalink.js"
GRAPH = TEMPLATES / "graph_view.js"


def test_mobile_drawers_span_the_header_band_and_clear_an_open_search():
    """Mobile panels cover the inactive header band (top: 0) so their height
    reaches the viewport top; while body.search-open the roll-down search is
    active, so the drawers drop to the chrome line below it."""
    css = BASE.read_text(encoding="utf-8")
    for sel in ("#left-sidebar", "#right-sidebar"):
        blocks = re.findall(re.escape(sel) + r"\s*\{(.*?)\}", css, re.DOTALL)
        assert blocks, f"{sel} rule missing"
        mobile = [
            b for b in blocks
            if "position: fixed" in b and re.search(r"(?:^|;)\s*top:\s*0;", b)
        ]
        assert mobile, (
            f"{sel} must span the mobile header band (top: 0)"
        )
        assert all("bottom: calc(56px" in b for b in mobile), (
            f"{sel} must still stop above the mobile tab bar"
        )
        assert all("width: 100%;" in b for b in mobile), (
            f"{sel} must span the full mobile viewport width"
        )
        assert all("border-radius: 0;" in b for b in mobile), (
            f"{sel} must drop the inset radius now that it is a full-width sheet"
        )
    assert re.search(
        r"body\.search-open #left-sidebar,\s*"
        r"body\.search-open #right-sidebar\s*\{\s*"
        r"top:\s*var\(--chrome-top\);",
        css,
    ), "an open roll-down search must push the drawers to the chrome line"


def test_mobile_chrome_line_is_the_search_bar_bottom():
    """ADR-200 / ADR-219: mobile --chrome-top collapses to the header band
    (52px) while the roll-down search drawer is closed, and expands to the
    search bar's bottom edge + gap (ADR-200's original line) while it is open.
    The Playlist Bar and both drawers share that line; the canvas alone clears
    a live bar."""
    css = BASE.read_text(encoding="utf-8")
    block = re.search(
        r"@media \(max-width: 768px\) \{\s*(?:/\*[\s\S]*?\*/\s*)?"
        r":root \{ --chrome-top: 52px; \}",
        css,
    )
    assert block, (
        "collapsed mobile --chrome-top must reclaim the old search row "
        "(the 52px header band)"
    )
    assert re.search(
        r"body\.search-open\s*\{\s*--chrome-top:\s*"
        r"calc\(52px \+ var\(--search-height, 32px\) \+ 8px\);",
        css,
    ), "opening the mobile search drawer must restore the ADR-200 chrome line"
    # The bar and the drawers share that line; the bar drops below the drawers.
    assert re.search(
        r"#playlist-bar \{[^}]*top: var\(--chrome-top\);[^}]*z-index: 210;",
        css, re.DOTALL,
    ), "the mobile bar must ride the chrome line and sit below the drawers (220)"
    # The canvas still never runs under a live bar.
    assert re.search(
        r"#main \{[^}]*padding-top:\s*max\(var\(--chrome-top\),\s*"
        r"calc\(var\(--playlist-ui-bottom, 0px\) \+ 8px\)\)",
        css, re.DOTALL,
    ), "the mobile canvas must clear a live Playlist Bar via --playlist-ui-bottom"


def test_mela_click_ignores_programmatic_sync_when_dismissing_panels():
    js = WHEEL.read_text(encoding="utf-8")
    pattern = re.compile(
        r"if \(window\.matchMedia\('\(max-width: 768px\)'\)\.matches &&\s*"
        r"typeof window\.setPanelState === 'function' &&\s*"
        r"!window\._wheelPreviewNoPanel\) \{\s*"
        r"window\.setPanelState\('IDLE'\);",
        re.DOTALL,
    )
    assert pattern.search(js), (
        "the mela click's mobile panel dismissal must be gated on "
        "!window._wheelPreviewNoPanel so a programmatic _triggerMelaExpand "
        "(sync/refit) cannot withdraw the panel that just opened"
    )


def test_mobile_first_visit_lands_on_the_wheel_with_both_drawers_withdrawn():
    """First-visit hello-world boot must not draw a panel out on mobile.

    ``_bootHelloWorld`` populates the Reetigowla / Ramnad Krishnan demo
    subjects, but on mobile the page must land on the bare Mela-Janya wheel —
    both drawers withdrawn. The panel-open side effects are suppressed:
    ``triggerBaniSearch`` skips the TRAIL drawer when ``suppressPanelOpen`` is
    set, and ``selectNode`` is called with ``revealPanel: false``. Both boot
    calls also pass ``fromHistory: true`` so the demo does not pollute the
    unified PanelNav history (ADR-201) — Back stays disabled on first load.
    """
    js = EMPTY.read_text(encoding="utf-8")
    assert "const isMobile = window.matchMedia('(max-width: 768px)').matches;" in js
    assert "{ suppressPanelOpen: isMobile }" in js, (
        "the boot's bani search must suppress the TRAIL drawer on mobile"
    )
    assert "selectNode(n, { revealPanel: !isMobile, fromHistory: true })" in js, (
        "the boot's musician select must not reveal the drawer nor record history"
    )
    assert "triggerBaniSearch(baniSubject.kind || 'raga', baniSubject.id, true," in js, (
        "the boot's bani search must be history-suppressed (ADR-201)"
    )

    bani = BANI.read_text(encoding="utf-8")
    assert re.search(
        r"typeof window\.setPanelState === 'function' && !opts\.suppressPanelOpen",
        bani,
    ), "triggerBaniSearch must honour the suppressPanelOpen option"


def test_mobile_wheel_zoom_cap_and_natural_size_wdp():
    """Phones need a deeper wheel zoom cap than the WDP-width formula gave
    (~1.2–1.4×), while the WDP stays at natural size so the card leaves canvas
    real estate to pinch back out from."""
    js = WHEEL.read_text(encoding="utf-8")
    zoom = _wheel_src_fn(js, "_computeWheelZoomMax")
    assert "window.matchMedia('(max-width: 768px)').matches" in zoom
    assert "Math.max(2.5, Math.min(4.0, minDim / 120))" in zoom
    assert "minDim / 120" in zoom, (
        "mobile zoom must scale with viewport real estate, not just WDP width"
    )
    assert "function _wdpVisualScale()" in js
    assert "Math.min(s, 1)" in js, "phones keep the WDP at natural size"
    pos = _wheel_src_fn(js, "_positionWdpAtMela")
    assert "_wdpVisualScale()" in pos
    assert "'scale(' + s.scale + ')'" not in pos
    anim = _wheel_src_fn(js, "_animateWheelToMela")
    assert "const pScale = _wdpVisualScale();" in anim
    assert "panel.offsetWidth  || 0) * pScale" in anim


def _wheel_src_fn(src: str, name: str) -> str:
    marker = f"function {name}("
    a = src.index(marker)
    b = src.find("\nfunction ", a + 1)
    if b == -1:
        b = len(src)
    return src[a:b]


def test_mobile_wheel_centering_clears_the_nav_rail():
    """On narrow phones a full-width centring of the WDP tucks its right edge
    under the docked mela operator rail. The mela pan animation must reserve
    the rail's footprint on the right so the card centres in the clear area."""
    js = WHEEL.read_text(encoding="utf-8")
    anim = _wheel_src_fn(js, "_animateWheelToMela")
    assert "wheel-nav-frame" in anim, (
        "centring must account for the docked mela navigation rail"
    )
    assert "window.matchMedia('(max-width: 768px)').matches" in anim, (
        "the rail reserve is a phone layout rule"
    )
    assert "wheel-nav-visible" in anim, "only a visible rail consumes gutter space"
    assert "railInset = Math.max(0, svgRect.right - frameRect.left) + 8" in anim
    assert "centerX = (W - railInset) / 2" in anim, (
        "centre the WDP in the canvas width left of the nav rail, not the full width"
    )
    assert "let targetPanX = centerX - rx * targetScale;" in anim


def test_mobile_wheel_compacts_inner_rings_to_clear_the_mala():
    """On phones the mela-chip font floor makes the longest mela title wider
    than the radial band before the first bead orbit. drawRagaWheel must apply
    the compact scale to every inner ring, gap and inner label font so the
    chip tips stay clear of the population garland; desktop scale is 1."""
    js = WHEEL.read_text(encoding="utf-8")
    assert "function _wheelInnerLayout(minDim, maxMelaChars)" in js
    start = js.index("window.drawRagaWheel = function()")
    end = js.index("// ── ADR-206 D9", start)
    draw = js[start:end]
    for fragment in (
        "const { scale: wheelScale, fontBase: melaFontBase } = _wheelInnerLayout(minDim, maxMelaChars);",
        "const R_MADHYAMA = minDim * 0.061 * wheelScale;",
        "const R_CAKRA    = minDim * 0.110 * wheelScale;",
        "const R_RIGA     = minDim * 0.159 * wheelScale;",
        "const R_DANI     = minDim * 0.207 * wheelScale;",
        "const R_MELA     = minDim * 0.256 * wheelScale;",
        "const MELA_LABEL_GAP = minDim * 0.003 * wheelScale;",
        "const melaFontSize = melaFontBase * wheelScale;",
        "const madFontSize = Math.max(7, minDim * 0.011) * wheelScale;",
        "const rigaFontSize = Math.max(7, minDim * 0.0122) * wheelScale;",
        "const daniFontSize = Math.max(6, minDim * 0.0092) * wheelScale;",
        "Math.max(5.5, minDim * 0.0104) * wheelScale",
        "const numFontSize = Math.max(5.5, minDim * 0.0105) * wheelScale;",
    ):
        assert fragment in draw, f"drawRagaWheel is missing compact scale wiring: {fragment}"


def test_wheel_switchview_does_not_touch_iife_private_cache():
    js = WHEEL.read_text(encoding="utf-8")
    assert "if (!_wdpData) drawRagaWheel();" not in js, (
        "switchView is outside the wheel IIFE; _wdpData is not in scope there. "
        "Use the window._wdpDataReady flag"
    )
    assert "if (!window._wdpDataReady) drawRagaWheel();" in js
    assert "window._wdpDataReady = true;" in js


def test_opening_a_panel_no_longer_folds_the_playlist_editor():
    # ADR-195: the Playlist Editor is a modal above the drawers, so the ADR-175
    # mobile fold (which existed only for the full-width popdown) is retired.
    js = MOBILE.read_text(encoding="utf-8")
    assert "MediaQueue.setPanelOpen(false)" not in js, (
        "ADR-195 removed the mobile editor fold from setPanelState"
    )


def test_mobile_hides_the_chip_row_add_buttons():
    """Mobile editing is blocked (showMobileEditBlockedMessage shows the blocked
    overlay), so the chip-row add anchors are dead weight and must be hidden on
    mobile — both panels share the ``.panel-add-btn`` class, so one rule covers
    them."""
    css = BASE.read_text(encoding="utf-8")
    # Both panel add anchors carry the class the hide rule targets.
    assert css.count('class="panel-nav-btn panel-add-btn"') == 2, (
        "both chip-row add anchors must share the .panel-add-btn class"
    )
    # The hide rule must live inside a ≤768px media block, matching the
    # matchMedia('(max-width: 768px)') guard that blocks mobile editing.
    blocks = re.findall(
        r"@media \(max-width: 768px\) \{(.*?)\n  \}", css, re.DOTALL
    )
    assert any(
        re.search(r"\.panel-add-btn\s*\{[^}]*display:\s*none", b, re.DOTALL)
        for b in blocks
    ), (
        "the chip-row add must be display:none inside a mobile media query"
    )


def test_mobile_permalink_restore_lands_player_first():
    """A shared permalink opened on mobile must show the player, not a drawer.

    ``restoreStateFromHash`` fills both panels but must not reveal either on
    mobile: the bani trail's deferred TRAIL open is suppressed
    (``suppressPanelOpen``) and both musician paths pass ``revealPanel: false``.
    A final ``setPanelState('IDLE')`` makes the guarantee independent of the
    order in which the player expands.
    """
    js = PERMALINK.read_text(encoding="utf-8")
    assert "var isMobile = window.matchMedia('(max-width: 768px)').matches;" in js
    assert "triggerBaniSearch(entry.tp, entry.id, true, { suppressPanelOpen: isMobile })" in js, (
        "the permalink trail replay must suppress the mobile TRAIL drawer"
    )
    assert "selectNode(n, { revealPanel: !isMobile })" in js, (
        "the permalink musician select must not reveal the mobile drawer"
    )
    assert "_openMusicianPanelForTransit(state.panel, { revealPanel: !isMobile })" in js, (
        "the transit-panel fallback must not reveal the mobile drawer"
    )
    assert re.search(
        r"if \(isMobile && typeof window\.setPanelState === 'function'\) \{\s*"
        r"window\.setPanelState\('IDLE'\);\s*\}",
        js,
    ), "mobile permalink restore must withdraw any panel after the player opens"

    graph = GRAPH.read_text(encoding="utf-8")
    assert "function _openMusicianPanelForTransit(transitId, { revealPanel = true } = {})" in graph
    assert "if (revealPanel && typeof window.setPanelState === 'function') window.setPanelState('MUSICIAN');" in graph, (
        "the transit-panel builder must honour revealPanel"
    )


def test_demo_boot_stands_down_for_both_permalink_transports():
    """ADR-170 added the compressed ``#z=`` transport but the demo-boot guard
    only recognised legacy ``#s=``, so a compressed share was clobbered by the
    Reetigowla/Ramnad Krishnan demo. Both transports must be treated as a
    permalink."""
    js = EMPTY.read_text(encoding="utf-8")
    assert "function _hasPermalinkHash()" in js, (
        "the permalink guard must be shared by the boot function and the cy poll"
    )
    assert "h.startsWith('#s=') || h.startsWith('#z=')" in js, (
        "the boot must stand down for compressed (#z=) permalinks too"
    )
    assert js.count("if (_hasPermalinkHash()) return;") == 2, (
        "both the synchronous boot and the cy-ready poll must use the guard"
    )
