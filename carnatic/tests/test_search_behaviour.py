"""ADR-208 grand-search row ordering and composer-chip behaviour guard.

Runs ``js/search_behaviour.js``, which executes the real ``search.js`` under a
small DOM/chip-factory stub and inspects the rendered chip rows for each query
intent, plus the unchanged ``TrackIndex`` entry contract.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
RUNNER = PROJECT_ROOT / "carnatic" / "tests" / "js" / "search_behaviour.js"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_search_scenarios_pass() -> None:
    assert RUNNER.exists(), f"missing JS runner: {RUNNER}"
    proc = subprocess.run(
        [NODE, str(RUNNER)], cwd=str(PROJECT_ROOT),
        capture_output=True, text=True, timeout=60,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"search behaviour regression:\n{output}"
