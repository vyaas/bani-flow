"""
test_playlist_concert_listing.py — ADR-215 guard for the Playlist Editor's
parent-concert disclosure.

Two layers, mirroring the other player tests:

1. Behavioural — drives carnatic/tests/js/concert_listing_behaviour.js through
   node against the shipped media_player.js helpers, so parent resolution and
   the listing's playing/up-next flags are tested as semantics, not strings.
2. Presence — the toggle/tree wiring, indented-tree CSS, and mobile placement
   (left of the current row's right-justified actions) must exist in the
   shipped templates and rendered graph.html.

Failure means the concert listing surface drifted; update media_player.js /
base.html (and UIMAP.md §5) in the same commit.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMPLATES = PROJECT_ROOT / "carnatic" / "render" / "templates"
MP = TEMPLATES / "media_player.js"
BASE = TEMPLATES / "base.html"
GRAPH_HTML = PROJECT_ROOT / "carnatic" / "graph.html"
RUNNER = PROJECT_ROOT / "carnatic" / "tests" / "js" / "concert_listing_behaviour.js"

NODE = shutil.which("node")

SCENARIOS = [
    "parent-resolves-by-rec-id",
    "parent-resolves-by-media-without-rec-id",
    "non-concert-item-yields-no-parent",
    "concert-programme-flattens-and-sorts",
    "listing-marks-queued-and-own",
    "listing-marks-playing-and-up-next-from-live-playhead",
]


def _mp() -> str:
    return MP.read_text(encoding="utf-8")


def _base() -> str:
    return BASE.read_text(encoding="utf-8")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_concert_listing_scenario(scenario: str) -> None:
    assert RUNNER.exists(), f"missing JS runner: {RUNNER}"
    proc = subprocess.run(
        [NODE, str(RUNNER), scenario],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"concert-listing scenario '{scenario}' failed:\n{output}"


def test_editor_rows_expose_a_clickable_concert_parent_and_tree():
    src = _mp()
    start = src.index("function _renderQueuePanel(panel)")
    body = src[start:src.index("function buildQueuePanel()", start)]
    assert "_concertForQueueItem(item)" in body, (
        "each queued row must resolve its parent concert"
    )
    assert "_buildConcertToggle(itemConcert, item, panel)" in body, (
        "a concert-backed row must render the clickable parent entity"
    )
    assert "_buildConcertListingTree(itemConcert, item, isCurrent)" in body, (
        "the expanded row must render the full concert listing beneath it"
    )
    assert "_openConcertTrees.has(concertKey)" in body, (
        "the listing must be openable/collapsible per row"
    )


def test_toggle_is_accessible_and_state_survives_rerenders():
    src = _mp()
    start = src.index("function _buildConcertToggle(rec, item, panel)")
    body = src[start:src.index("function _renderQueuePanel(panel)", start)]
    assert "aria-expanded" in body, "the parent entity must expose disclosure state"
    assert "_openConcertTrees.add(key)" in body and "_openConcertTrees.delete(key)" in body
    assert "_renderQueuePanel(panel)" in body, (
        "toggling must re-render the editor while re-reading the persisted open state"
    )
    # Live chapter updates call _refreshQueuePanels -> _renderQueuePanel; the
    # open set is module-level so the tree stays open across those re-renders.
    assert "const _openConcertTrees = new Set();" in src
    assert "_openConcertTrees.clear()" in src, (
        "a fresh Playlist Editor opens with all concert listings collapsed"
    )


def test_playlist_saves_preserve_the_parent_concert_link():
    src = _mp()
    start = src.index("function _buildOp(resolvedMedia, item)")
    body = src[start:src.index("// Order (top → bottom", start)]
    assert "if (m.recId) it.recording_id = m.recId;" in body, (
        "playlist items saved via + must keep recording_id so the parent survives restore"
    )


def test_concert_listing_is_indented_like_a_tree():
    css = _base()
    tree = re.search(r"\.mp-concert-tree\s*\{(.*?)\}", css, re.DOTALL)
    assert tree, "missing the concert listing tree surface"
    block = tree.group(1)
    assert "var(--hier-indent-step)" in block, (
        "the listing must be indented like a tree using the shared hierarchy token"
    )
    assert "border-left" in block, "the tree gets a visual parent rail"
    assert ".mp-concert-tree-track.is-playing" in css
    assert ".mp-concert-tree-track.is-next" in css
    assert ".mp-concert-tree-flag" in css


def test_mobile_current_row_uses_the_space_left_of_actions():
    css = _base()
    assert re.search(
        r"\.playlist-editor \.mp-queue-current \.mp-concert-toggle\s*\{[^}]*margin-left:\s*auto",
        css,
        re.DOTALL,
    ), "on a phone the current row's concert listing button sits left of the actions"
    assert re.search(
        r"\.playlist-editor \.mp-queue-current:has\(\.mp-concert-toggle\) "
        r"\.mp-queue-play\s*\{[^}]*margin-left:\s*0",
        css,
        re.DOTALL,
    ), "with the concert button present, the play button stops claiming the auto spacer"
    assert re.search(
        r"\.playlist-editor \.mp-queue-item:not\(\.mp-queue-current\):has\(\.mp-concert-toggle\)",
        css,
    ), "non-playing mobile rows reserve a concert cell on the lower line"
    assert re.search(
        r'grid-template-areas:\s*"grip chips \. \. \."\s*"\. chips concert play remove"',
        css,
        re.DOTALL,
    ), "all three action entities share the lower line, concert left of play/remove"
    assert re.search(
        r"\.playlist-editor \.mp-queue-item:not\(\.mp-queue-current\) \.mp-concert-tree\s*\{"
        r"[^}]*grid-row:\s*3",
        css,
        re.DOTALL,
    ), "the non-current mobile tree spans a new grid row beneath the chip rows"


@lru_cache(maxsize=1)
def _html() -> str:
    if not GRAPH_HTML.exists():
        pytest.skip("graph.html not rendered; run bani-render first")
    return GRAPH_HTML.read_text(encoding="utf-8")


def test_rendered_graph_carries_the_concert_listing_engine():
    html = _html()
    for symbol in (
        "function _concertForQueueItem",
        "function _concertListingRows",
        "function _buildConcertListingTree",
        "function _buildConcertToggle",
        "mp-concert-toggle",
        "mp-concert-tree",
    ):
        assert symbol in html, f"rendered graph.html missing {symbol}"
