"""Background taps restore canonical canvas focus without emptying the panel."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
RUNNER = PROJECT_ROOT / "carnatic" / "tests" / "js" / "graph_background_tap_behaviour.js"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_background_tap_preserves_panel_and_restores_canonical_focus() -> None:
    """Only the four anchors stay lit; the last picked musician stays in the panel."""
    assert RUNNER.exists(), f"missing JS runner: {RUNNER}"
    proc = subprocess.run(
        [NODE, str(RUNNER)],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"background-tap regression:\n{output}"
