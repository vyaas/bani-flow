"""ADR-206 radio mode — behaviour guard.

Runs ``js/radio_behaviour.js``, which executes the real template code (the
wheel's ``melasForFacet``, the grand-search ``TrackIndex``, and ``radio.js`` as
it lands) under stubs. Each scenario prints ``ok``/``FAIL`` by name.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
RUNNER = PROJECT_ROOT / "carnatic" / "tests" / "js" / "radio_behaviour.js"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_radio_scenarios_pass() -> None:
    assert RUNNER.exists(), f"missing JS runner: {RUNNER}"
    proc = subprocess.run(
        [NODE, str(RUNNER)], cwd=str(PROJECT_ROOT),
        capture_output=True, text=True, timeout=60,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"radio regression:\n{output}"


BASE = PROJECT_ROOT / "carnatic" / "render" / "templates" / "base.html"


def test_radio_chrome_contract() -> None:
    """ADR-206 D2: the strip lives in the bay, the sheet sits between scrim and drawers."""
    html = BASE.read_text(encoding="utf-8")
    bay = html[html.index('<div id="canvas-wrap">'):html.index("<!-- ADR-046: Desktop drawer handles")]
    assert 'id="radio-strip"' in bay and 'id="radio-toggle"' in bay, (
        "the strip must be a child of #canvas-wrap so ADR-176 non-overlap holds by construction"
    )
    assert "#radio-sheet {\n      position: fixed; left: 0; right: 0; z-index: 215;" in html
    tabs = html[html.index('<nav id="mobile-tab-bar"'):html.index("</nav>", html.index('<nav id="mobile-tab-bar"'))]
    assert tabs.index('id="tab-trail"') < tabs.index('id="tab-radio"') < tabs.index('id="tab-musician"'), (
        "tab order is Bani Flow · Radio · Musician"
    )
    assert "--radio-strip-h" in html, "the Patch button lifts by the published strip height"
    assert "--radio-sheet-h" in html, "the mobile toast lifts by the published sheet height"
    sheet = html[html.index('<div id="radio-sheet"'):html.index("<!-- ADR-027:", html.index('<div id="radio-sheet"'))]
    assert 'radio-sheet-handle' not in sheet and 'radio-intro' not in sheet, (
        "the mobile radio sheet opens straight to the station controls; #tab-radio is the only minimize affordance"
    )
    assert 'radio-sheet-handle' not in html and 'radio-intro' not in html


def test_action_toast_does_not_shield_radio_controls() -> None:
    """Only the toast's action may intercept input, including after it hides."""
    html = BASE.read_text(encoding="utf-8")
    assert "#mp-copy-toast.has-action { pointer-events: none; }" in html
    action = html[html.index(".mp-toast-action {"):html.index("}", html.index(".mp-toast-action {"))]
    assert "pointer-events: auto" in action, "Undo remains clickable inside the click-through toast"
    assert (
        "bottom: calc(72px + env(safe-area-inset-bottom, 0px) + var(--radio-sheet-h, 0px));"
        in html
    ), "mobile toasts must sit above the measured open radio sheet"


def test_radio_sheet_suppresses_selection_driven_panels() -> None:
    """ADR-206: while radio is on, selection clicks retune the station instead of
    drawing a drawer over it. Turning radio off restores normal panels; the
    bottom tab bar can still force its own panel open."""
    mobile = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "mobile.js").read_text(encoding="utf-8")
    assert "function setPanelState(newState, opts)" in mobile
    assert "window.Radio.suppressesPanels()" in mobile, (
        "setPanelState must consult Radio.suppressesPanels() before opening a drawer"
    )
    assert "setPanelState('TRAIL', { force: true })" in mobile
    assert "setPanelState('MUSICIAN', { force: true })" in mobile, (
        "the mobile tab bar is the explicit escape hatch out of radio mode"
    )


def test_radio_mode_canvas_marks_are_halo_and_flow_boundary() -> None:
    """ADR-206 D4.5 (withdrawn) / D14: radio's only canvas marks are the
    playing halo and the marching selection boundary flow — no pool rim, no
    out-of-pool fade, no accent-edge class."""
    src = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "graph_view.js").read_text(encoding="utf-8")
    for cls in ("radio-pool", "radio-out", "radio-reach"):
        assert cls not in src, f"graph_view.js must not style {cls}: radio mode keeps the canvas clean"
    assert "radio-playing" in src
    assert "window.renderRadioGraphFlow" in src
    assert "radio-flow-dash" in src
    assert "Radio.flowScope" in src
    # lineage reach animates the downstream edges; flowScope returns edgeNodes for it.
    radio = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "radio.js").read_text(encoding="utf-8")
    assert "Radio.flowScope" in radio and "Radio.melaRuns" in radio


def test_radio_toggle_prominence_and_marching_flow_contract() -> None:
    """D14: the desktop pill is larger/bolder/brighter; the flow and the radio
    button's own ring use the marching dash animation and honour reduced motion."""
    html = BASE.read_text(encoding="utf-8")
    toggle = html[html.index("#radio-toggle {"):html.index("}", html.index("#radio-toggle {"))]
    assert "font-size: 0.84rem" in toggle
    assert "font-weight: 700" in toggle
    assert "color: var(--fg)" in toggle
    assert "padding: 7px 15px 7px 11px" in toggle
    assert "#radio-toggle svg { width: 20px; height: 20px; }" in html
    assert 'id="cy-radio-flow"' in html, "graph flow overlay lives inside #cy-wrap"
    assert "@keyframes radio-march" in html
    assert ".radio-flow-dash" in html
    assert "stroke-dasharray: 6 6" in html
    assert html.count('class="radio-march-ring"') == 2, (
        "both the desktop pill and the mobile radio tab echo the marching boundary"
    )
    assert '#radio-toggle[aria-pressed="true"] .radio-march-ring' in html
    assert "#tab-radio.radio-active .radio-march-ring" in html
    pressed = html[html.index('#radio-toggle[aria-pressed="true"] {'):]
    pressed = pressed[:pressed.index("}")]
    assert "border-color: transparent;" in pressed, (
        "the animated ring replaces the solid border — one outline, not two"
    )
    assert "#radio-toggle .radio-march-ring {\n    inset: 0; width: 100%; height: 100%;" in html
    assert "#tab-radio.radio-active { color: var(--accent); border-top-color: transparent; }" in html
    reduced = html[html.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".radio-flow-dash { animation: none; stroke-dashoffset: 0; }" in reduced
    assert "#radio-toggle .radio-march-ring rect," in reduced
    assert "#tab-radio .radio-march-ring rect { animation: none; stroke-dashoffset: 0; }" in reduced


def test_wheel_flow_has_a_dark_casing_and_mala_keeps_slots_clear() -> None:
    """The population mala leaves mela slots dark; the wheel flow adds a bgDeep
    casing so the marching accent stays sharp over rings and beads."""
    wheel = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "raga_wheel.js").read_text(encoding="utf-8")
    assert "mela-population-fill" not in wheel
    flow = wheel[wheel.index("window.renderRadioWheelFlow = function"):]
    assert "const dashW = 1.8;" in flow
    assert "stroke: THEME.bgDeep, 'stroke-width': casingW" in flow
    assert "stroke: THEME.accentSelect, 'stroke-width': dashW" in flow


def test_wheel_flow_bounds_the_selected_wdp_boxes_and_chips() -> None:
    """D14 follow-up: the marching wire extends beyond the ring radii onto the
    WDP selection chain — mela card, selected raga chip + composition card,
    active composition row + recordings card — and clears with radio off."""
    wheel = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "raga_wheel.js").read_text(encoding="utf-8")
    radio = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "radio.js").read_text(encoding="utf-8")
    html = BASE.read_text(encoding="utf-8")

    assert "Radio.wheelBoxScope = function" in radio
    for key in ("'detail-panel'", "'raga-chip'", "'comp-panel'", "'comp-row'", "'rec-panel'"):
        assert key in radio, f"wheel box scope must name {key}"
    assert "window.renderRadioWheelBoxFlow" in radio, (
        "Radio._changed must redraw the box flow with the dial/ring flow"
    )

    box = wheel[wheel.index("window.renderRadioWheelBoxFlow = function"):]
    assert "radio-flow-dash" in box, "the box boundary reuses the marching dash class"
    assert "stroke: THEME.bgDeep" in box and "stroke: THEME.accentSelect" in box, (
        "the box wire carries the same dark casing + accent dash as the ring flow"
    )
    assert "getBoundingClientRect()" in box, "boxes track the live HTML panel/chip rects"
    assert "wdp-chip.wdp-raga.wdp-selected" in box
    assert "wdp-comp-row.wdp-active" in box
    for hook in ("_positionWdpAtMela", "_positionCompPanel", "_positionRecPanel",
                 "_closeWheelDetailPanel", "_closeWheelCompPanel", "_closeWheelRecPanel"):
        fn = wheel[wheel.index("function " + hook):]
        fn = fn[:fn.index("\n}") + 2]
        assert "_refreshRadioWheelBoxFlow" in fn or "renderRadioWheelBoxFlow" in fn, (
            f"{hook} must keep the box flow in step with the DOM")
    # WDP list scrolls must rebuild the wire even when the child panel/leaf is
    # closed (the positioning helpers return early in that case).
    scroll_handlers = wheel.count("addEventListener('scroll', () => {")
    assert scroll_handlers >= 2, "detail + composition WDP bodies must wire scroll handlers"
    for marker in ("wdpBody.addEventListener('scroll', () => {",
                   "body.addEventListener('scroll', () => {"):
        scope = wheel[wheel.index(marker):]
        scope = scope[:scope.index("}, { passive: true });") + 22]
        assert "_refreshRadioWheelBoxFlow()" in scope, (
            f"{marker.split('.')[0]} scroll must re-anchor the radio box flow")
    flow = wheel[wheel.index("window.renderRadioWheelFlow = function"):]
    assert "window.renderRadioWheelBoxFlow()" in flow or "window.renderRadioWheelBoxFlow();" in wheel
    assert 'id="wheel-radio-flow"' in html
    css = html[html.index("#wheel-radio-flow {"):]
    css = css[:css.index("}")]
    assert "z-index: 69" in css and "pointer-events: none" in css
    assert '<svg id="wheel-radio-flow" aria-hidden="true"></svg>' in html
