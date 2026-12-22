"""
test_player_state_sync.py — ADR-188 playback-state sync regression guard.

The Playlist Bar (#pb-play) and the current Playlist Editor row toggle must
mirror the live controller: starting a track opens the video via autoplay, and
pausing/playing can happen from Plyr's own chrome, tap zones or keyboard — not
only from the bar. Controller `play` / `playing` / `pause` events must sync the
glyphs so the bar never sits on ▶ while the video is actually playing.

Two layers:
1. Behavioural — drives carnatic/tests/js/player_state_sync_behaviour.js through
   node against the shipped media_player.js helpers.
2. Presence — the event wiring must be in media_player.js and rendered graph.html.
"""
from __future__ import annotations

import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
import re

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
RUNNER = PROJECT_ROOT / "carnatic" / "tests" / "js" / "player_state_sync_behaviour.js"
MP = PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js"
GRAPH_HTML = PROJECT_ROOT / "carnatic" / "graph.html"

NODE = shutil.which("node")

SCENARIOS = [
    "controller-state-syncs-bar-and-current-row",
    "apply-button-carries-optional-hold-suffix",
]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_player_state_sync_scenario(scenario: str) -> None:
    assert RUNNER.exists(), f"missing JS runner: {RUNNER}"
    proc = subprocess.run(
        [NODE, str(RUNNER), scenario],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"state-sync scenario '{scenario}' failed:\n{output}"


@lru_cache(maxsize=1)
def _mp() -> str:
    return MP.read_text(encoding="utf-8")


def test_controller_play_pause_events_sync_the_bar():
    src = _mp()
    # Both controller paths (Plyr and native HTML5) subscribe to state events
    # and route them to _syncPlaybackState.
    assert re.search(
        r"const _notifyPlaybackState = \(\) => \{[\s\S]*?_syncPlaybackState\(\)",
        src,
    ), "controller state events must call _syncPlaybackState"
    plyr = src[src.index("const player = new Plyr("):src.index("return {\n      kind: 'plyr'")]
    assert "['play', 'playing', 'pause']" in plyr
    assert "player.on(evt, _notifyPlaybackState)" in plyr
    native = src[src.index("kind: 'native'") - 3500:src.index("kind: 'native'")]
    assert "['play', 'playing', 'pause']" in native
    assert "el.addEventListener(evt, _notifyPlaybackState)" in native


def test_render_playlist_bar_uses_shared_glyph_helper():
    src = _mp()
    assert "function _applyPlayPauseButton" in src
    assert "_applyPlayPauseButton(play, _isCurrentPlaying(), 'Play / resume')" in src
    assert "function _syncPlaybackState" in src


@lru_cache(maxsize=1)
def _html() -> str:
    if not GRAPH_HTML.exists():
        pytest.skip("graph.html not rendered; run bani-render first")
    return GRAPH_HTML.read_text(encoding="utf-8")


def test_sync_wiring_is_in_rendered_graph():
    html = _html()
    assert "function _syncPlaybackState" in html
    assert "_notifyPlaybackState" in html
    assert "['play', 'playing', 'pause']" in html
