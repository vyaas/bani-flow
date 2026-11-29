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
