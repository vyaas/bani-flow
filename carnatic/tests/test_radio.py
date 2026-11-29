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


def test_radio_mode_never_restyles_the_graph() -> None:
    """Radio on must leave the canvas looking exactly as it does with radio off.

    The only canvas mark radio owns is the queue-driven playing halo (D9.3).
    """
    src = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "graph_view.js").read_text(encoding="utf-8")
    for cls in ("radio-pool", "radio-out", "radio-reach"):
        assert cls not in src, f"graph_view.js must not style {cls}: radio mode leaves the graph alone"
    assert "radio-playing" in src
