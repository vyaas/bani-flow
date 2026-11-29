"""
test_wheel_navigation_hub.py — mela-ring navigation hub guard.

The raga panel (``#wheel-detail-panel``) no longer carries a close ``×``: the
chain is closed by clicking outside the wheel. In its place the panel header
holds a gamepad-style hub that walks the 72-slot melakarta ring — ``▲``
previous, ``⇄`` the diametrically opposite (``n±36``) slot, ``▼`` next.

Failure here means the hub drifted: the ``×`` crept back into the raga panel, a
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


def test_raga_panel_header_replaces_close_with_the_nav_hub():
    body = _fn(_wheel_src(), "_openWheelDetailPanel")
    assert "_buildWdpNav" in body, "the raga panel header must carry the navigation hub"
    assert "wdp-close" not in body, (
        "the raga panel's × is retired — clicking outside the wheel closes the chain"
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


def test_nav_hub_has_styles():
    html = BASE.read_text(encoding="utf-8")
    assert ".wdp-nav {" in html
    assert ".wdp-nav-btn" in html
    assert ".wdp-nav-btn:disabled" in html, "disabled walk keys must read as inert"


def test_wdp_header_is_a_uniform_grid():
    """All six header cells — arohana strip, mela chip, mela info and the three
    nav keys — share one row height so the header reads as a 2×3 grid on desktop
    and mobile alike. If this goes red, the nav keys have begun sizing
    themselves again (the mobile 44px button floor is the usual culprit)."""
    html = BASE.read_text(encoding="utf-8")
    assert "#wheel-detail-panel .wdp-header" in html
    assert "grid-template-rows: repeat(3, var(--wdp-head-row));" in html, (
        "the header's three rows must take the shared --wdp-head-row"
    )
    assert "#wheel-detail-panel { --wdp-head-row:" in html, (
        "--wdp-head-row is the single source of truth for the header grid"
    )
    assert "grid-column: 1; grid-row: 2;" in html, (
        "the chip must sit in the middle grid row, flush with the opposite key"
    )
    assert "grid-template-rows: repeat(3, 1fr);" in html, (
        "the nav hub must be a nested 3-row grid so each key == one header row"
    )
    assert "height: var(--wdp-head-row, 26px);" in html, (
        "the nav key and the arohana cell must take the shared row height"
    )
    # The mobile blanket 44px button floor must exclude the nav keys, or it
    # re-inflates the whole header on phones.
    assert "not(.wdp-nav-btn)" in html, (
        "the mobile 44px touch-target rule must exclude .wdp-nav-btn"
    )
    # The subtitle is a direct header child so the grid can drop it to the last row.
    body = _fn(_wheel_src(), "_openWheelDetailPanel")
    assert "header.appendChild(sub)" in body
