"""
test_wheel_navigation_hub.py — global mela-wheel operator rail guard.

The ring walk keys (``▲`` up, ``⇄`` opposite / ``n±36``, ``▼`` down) no longer
live inside the raga panel (``#wheel-detail-panel``): they are promoted to
global mela-wheel operators and docked in a fixed canvas-frame (``#wheel-nav-frame``)
outside the detail cards, so navigation never moves with the panel or the wheel
pan/zoom. The raga panel's close ``×`` stays retired — clicking outside the
wheel closes the chain.

Failure here means the frame drifted: the keys crept back into the mela box, a
walk key stopped re-firing the mela's own click handler, or the ring arithmetic
(wrap + opposite) changed. Update raga_wheel.js / base.html (and UIMAP.md §4)
in the same commit.
"""
from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).parent.parent.parent / "carnatic" / "render" / "templates"
BASE = TEMPLATES / "base.html"
WHEEL = TEMPLATES / "raga_wheel.js"


def _wheel_src() -> str:
    return WHEEL.read_text(encoding="utf-8")


def _fn(src: str, name: str) -> str:
    """Return the source of a top-level ``function name`` up to the next one."""
    marker = f"function {name}("
    a = src.index(marker)
    b = src.find("\nfunction ", a + 1)
    if b == -1:
        b = len(src)
    return src[a:b]


def test_nav_frame_lives_outside_the_raga_panel():
    src = _wheel_src()
    body = _fn(src, "_openWheelDetailPanel")
    assert "_buildWdpNav" not in body, (
        "the nav keys must be mounted in the global frame, not inside the mela box"
    )
    assert "_renderWheelNav(raga.melakarta)" in body, (
        "opening a melakarta must refresh the global operator frame"
    )
    assert "wdp-close" not in body, (
        "the raga panel's × is retired — clicking outside the wheel closes the chain"
    )


def test_nav_frame_is_a_sibling_of_the_wdp_cards_in_the_canvas_frame():
    html = BASE.read_text(encoding="utf-8")
    assert 'id="wheel-nav-frame"' in html
    rec = html.index('id="wheel-rec-panel"')
    frame = html.index('id="wheel-nav-frame"')
    radio = html.index('id="radio-strip"')
    assert rec < frame < radio, (
        "the operator frame belongs to #cy-wrap beside the WDP cards, not inside one"
    )


def test_frame_stays_put_and_is_shown_only_in_the_wheel_view():
    html = BASE.read_text(encoding="utf-8")
    assert "#wheel-nav-frame {" in html
    assert "#wheel-nav-frame.wheel-nav-visible { display: block; }" in html
    assert "position: absolute;" in html
    assert "right: 12px; top: 50%;" in html, (
        "the operator rail must be pinned to the canvas frame, not the wheel"
    )
    src = _wheel_src()
    show = _fn(src, "showRagaWheel")
    hide = _fn(src, "hideRagaWheel")
    assert "navFrame.classList.add('wheel-nav-visible')" in show
    assert "navFrame.classList.remove('wheel-nav-visible')" in hide
    assert "window._renderWheelNav = _renderWheelNav" in src


def test_frame_remembers_the_last_melakarta_after_the_panel_closes():
    src = _wheel_src()
    render = _fn(src, "_renderWheelNav")
    assert "if (melaNum === undefined) melaNum = _wheelNavMela;" in render, (
        "the fixed rail must keep walking from the last selected melakarta"
    )
    close = _fn(src, "_closeWheelDetailPanel")
    assert "_wheelNavMela = null" not in close, (
        "closing the content box must not erase the navigation context"
    )


def test_child_cards_keep_their_close_affordance():
    src = _wheel_src()
    # The composition and recordings cards are sub-panels, not ring navigators:
    # they keep their own × (only the raga panel's is replaced).
    for name in ("_openCompPanel", "_openRecPanel"):
        assert "wdp-close" in _fn(src, name), f"{name} must keep its close button"


def test_nav_hub_renders_up_opposite_down():
    nav = _fn(_wheel_src(), "_buildWdpNav")
    assert "wdp-nav" in nav, "the hub needs its container class for styling"
    for kind in ("up", "opposite", "down"):
        assert f"'{kind}'" in nav, f"the hub is missing its {kind} key"


def test_idle_frame_renders_disabled_keys_until_a_mela_is_selected():
    nav = _fn(_wheel_src(), "_buildWdpNav")
    assert "wdp-nav-idle" in nav
    assert "Select a melakarta on the wheel to navigate" in nav


def test_ring_arithmetic_wraps_and_crosses():
    src = _wheel_src()
    assert "function _melaPrev(n) { return n === 1 ? 72 : n - 1; }" in src
    assert "function _melaNext(n) { return n === 72 ? 1 : n + 1; }" in src
    assert "function _melaOpposite(n) { return n <= 36 ? n + 36 : n - 36; }" in src


def test_up_down_keys_are_screen_relative_not_ring_relative():
    """The ring runs clockwise from the top, so n+1 walks down the right half and
    up the left half. ▲/▼ must track the screen, not the melakarta number."""
    nav = _fn(_wheel_src(), "_buildWdpNav")
    assert "const leftHalf = melaNum > 36;" in nav
    assert "upTarget   = leftHalf ? _melaNext(melaNum) : _melaPrev(melaNum);" in nav
    assert "downTarget = leftHalf ? _melaPrev(melaNum) : _melaNext(melaNum);" in nav


def test_nav_key_reuses_the_mela_click_handler():
    body = _fn(_wheel_src(), "_navigateToMela")
    assert ".mela-node[data-mela=" in body, (
        "navigation must target the mela node, not re-implement the expand path"
    )
    assert "dispatchEvent" in body and "MouseEvent" in body, (
        "navigation must re-fire the mela's own click so highlight/light-up/filter stay in step"
    )


def test_nav_button_disables_when_the_target_mela_has_no_raga():
    body = _fn(_wheel_src(), "_wdpNavBtn")
    assert "melaByNum[targetNum]" in body, "the key must resolve its target raga"
    assert "btn.disabled = !target" in body, (
        "a walk key whose target slot has no raga must be disabled, not a dead end"
    )


def test_nav_frame_has_styles():
    html = BASE.read_text(encoding="utf-8")
    assert ".wdp-nav {" in html
    assert ".wdp-nav-btn" in html
    assert ".wdp-nav-btn:disabled" in html, "disabled walk keys must read as inert"


def test_wdp_header_is_a_uniform_grid_without_the_nav():
    """With the rocker docked outside the card, the raga panel header is a clean
    1×3 grid — arohana strip, mela chip, mela info — on desktop and mobile alike."""
    html = BASE.read_text(encoding="utf-8")
    assert "#wheel-detail-panel .wdp-header" in html
    assert "grid-template-columns: 1fr;" in html, (
        "the header is single-column now that the nav column is gone"
    )
    assert "grid-template-rows: repeat(3, var(--wdp-head-row));" in html, (
        "the header's three rows must take the shared --wdp-head-row"
    )
    assert "#wheel-detail-panel { --wdp-head-row:" in html, (
        "--wdp-head-row is the single source of truth for the header grid"
    )
    assert "grid-column: 1; grid-row: 2;" in html, (
        "the chip must sit in the middle header row"
    )
    assert "#wheel-detail-panel .wdp-nav" not in html, (
        "the nav rocker must not be styled inside the raga panel"
    )
    assert "height: var(--wdp-head-row, 26px);" in html, (
        "the arohana cell must take the shared row height"
    )
    # The subtitle is a direct header child so the grid can drop it to the last row.
    body = _fn(_wheel_src(), "_openWheelDetailPanel")
    assert "header.appendChild(sub)" in body


def test_nav_frame_keys_honor_the_mobile_touch_floor():
    html = BASE.read_text(encoding="utf-8")
    assert "#wheel-nav-frame .wdp-nav-btn { width: 44px; height: 44px; min-height: 44px; }" in html
    assert "#wheel-nav-frame { right: 0; padding: 0; border-right: none; border-radius: 10px 0 0 10px; }" in html, (
        "on phones the rail docks flush to the edge so it stays clear of the WDP cards"
    )
    assert "not(.wdp-nav-btn)" not in html, (
        "the old WDP-header exclusion is gone; the docked frame can take 44px keys"
    )
