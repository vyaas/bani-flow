"""ADR-222 P4: offline playback resolver JS behaviour + rendered script order."""
from __future__ import annotations

import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
RUNNER = PROJECT_ROOT / "carnatic" / "tests" / "js" / "archive_behaviour.js"
GRAPH_HTML = PROJECT_ROOT / "carnatic" / "graph.html"
NODE = shutil.which("node")

SCENARIOS = [
    "offline-resolver-local-source",
    "missing-entry-strict-unavailable",
    "local-mount-preserves-identity",
    "playback-failure-no-fallback",
    "offline-off-behaves-normally",
]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_archive_behaviour_scenario(scenario: str) -> None:
    assert RUNNER.exists(), f"missing JS runner: {RUNNER}"
    proc = subprocess.run(
        [NODE, str(RUNNER), scenario],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"archive scenario '{scenario}' failed:\n{out}"


@lru_cache(maxsize=1)
def _html() -> str:
    if not GRAPH_HTML.exists():
        pytest.skip("graph.html not rendered; run bani-render first")
    return GRAPH_HTML.read_text(encoding="utf-8")


class TestArchiveInRenderedOutput:
    def test_archive_module_present(self):
        html = _html()
        assert "window.Archive" in html
        assert "Archive.resolvePlayback" in html
        assert "Archive.isOffline" in html

    def test_script_order_archive_before_player(self):
        html = _html()
        a = html.find("window.Archive")
        p = html.find("function mountPlayer(videoWrap")
        assert a > -1 and p > -1
        assert a < p, "archive.js must load before media_player.js"

    def test_mount_has_strict_offline_guard(self):
        html = _html()
        assert "Archive.resolvePlayback(media)" in html
        assert "Offline copy unavailable" in html
