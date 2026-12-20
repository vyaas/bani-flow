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
    "listing-track-builds-a-queue-item-with-boundary-and-recording",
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
    tree_start = src.index("function _buildConcertListingTree(rec, item, isCurrent)")
    tree_body = src[tree_start:src.index("function _buildConcertToggle(", tree_start)]
    assert "MediaQueue.playContent(qItem)" in tree_body, (
        "the listing play button must start that concert track immediately"
    )
    assert "MediaQueue.insertAfterCurrent(qItem)" in tree_body, (
        "the listing + button must insert directly after the currently playing item"
    )
    assert "mp-concert-track-play" in tree_body and "mp-concert-track-add" in tree_body
    assert "function _concertQueueItemFor(rec, track, sourceItem)" in src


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


def test_concert_listing_uses_the_musician_panel_chip_vocabulary():
    src = _mp()
    assert "function _buildConcertPerfChips(perf)" in src, (
        "concert rows must share one chip builder so the listing and the musician panel cannot drift"
    )
    tree_start = src.index("function _buildConcertListingTree(rec, item, isCurrent)")
    tree_body = src[tree_start:src.index("function _buildConcertToggle(", tree_start)]
    assert "_buildConcertPerfChips(row)" in tree_body, (
        "each concert listing track must render the shared chips, not custom text spans"
    )
    assert "mp-concert-tree-chips" in tree_body
    bracket_start = src.index("function buildConcertBracket(")
    bracket_body = src[bracket_start:src.index("// ── ADR-064", bracket_start)]
    assert "perfMain.appendChild(_buildConcertPerfChips(p))" in bracket_body, (
        "the musician panel concert bracket must use the same chip builder"
    )
    css = _base()
    chips = re.search(r"\.mp-concert-tree-chips\s*\{(.*?)\}", css, re.DOTALL)
    assert chips and "flex-wrap: nowrap" in chips.group(1), (
        "the listing chip strip keeps the panel's single-line ribbon vocabulary"
    )
    assert ".mp-concert-tree-chips .yt-label-chip" in css
    assert ".mp-concert-tree-time" not in css and ".mp-concert-tree-raga" not in css, (
        "the retired text-span track rendering must be gone"
    )
    override = re.search(
        r"#hd-body \.playlist-editor \.musician-chip,[\s\S]*?"
        r"#hd-body \.playlist-editor \.composer-chip\s*\{(.*?)\}",
        css, re.DOTALL,
    )
    assert override, "the editor must override the preface's help-body chip sizing"
    for decl in ("var(--chip-padding-primary)", "var(--chip-size-primary)", "white-space: nowrap"):
        assert decl in override.group(1), f"editor chip override missing: {decl}"


def test_concert_listing_is_indented_like_a_tree():
    css = _base()
    tree = re.search(r"\.mp-concert-tree\s*\{(.*?)\}", css, re.DOTALL)
    assert tree, "missing the concert listing tree surface"
    block = tree.group(1)
    assert "var(--hier-indent-step)" in block, (
        "the listing must be indented like a tree using the shared hierarchy token"
    )
    assert "border-left" in block, "the tree gets a visual parent rail"
    assert re.search(
        r"flex:\s*0 0 calc\(100% - var\(--hier-indent-step\) \* 2\)",
        block,
    ), "the tree flex basis must subtract its left indent so row buttons stay inside the card"
    assert ".mp-concert-tree-track.is-playing" in css
    assert ".mp-concert-tree-track.is-next" in css
    assert ".mp-concert-tree-flag" in css


def test_concert_chip_rides_its_own_compact_row():
    """ADR-218: the parent-concert disclosure is a smaller chip on its own row
    beneath the main chip line, on desktop and mobile, so the two-row playing
    row (chips + tools) is not squeezed by it."""
    css = _base()
    # JS mounts the toggle inside a dedicated row child of the queue item.
    mp = _mp()
    start = mp.index("function _renderQueuePanel(panel)")
    body = mp[start:mp.index("function buildQueuePanel()", start)]
    assert "concertRow.className = 'mp-queue-concert'" in body, (
        "the concert toggle must render in its own row wrapper"
    )
    assert "concertRow.appendChild(_buildConcertToggle(itemConcert, item, panel))" in body
    assert "li.appendChild(concertRow)" in body, (
        "the concert row is a direct child of the queue item, not of the meta group"
    )
    assert "meta.appendChild(_buildConcertToggle" not in body, (
        "the concert toggle must not share the main chip line"
    )
    # Desktop: full-width sub-row aligned under the chip strip, not the grip.
    row = re.search(r"\.mp-queue-concert\s*\{(.*?)\}", css, re.DOTALL)
    assert row, "missing the concert sub-row rule"
    assert "flex: 0 0 100%" in row.group(1), (
        "the concert row must own a full line beneath the main chip row"
    )
    assert "padding-left" in row.group(1)
    # The toggle itself is smaller / quieter than the identity chips.
    toggle = re.search(r"\.mp-concert-toggle\s*\{(.*?)\}", css, re.DOTALL)
    assert toggle, "missing the concert toggle rule"
    tblock = toggle.group(1)
    assert "var(--chip-size-secondary" in tblock and "calc(" in tblock, (
        "the concert chip must be de-emphasized below secondary chip size"
    )
    assert "var(--fg-muted)" in tblock
    assert "padding: 1px 5px" in tblock
    # Mobile: the current row adds the concert row as a third full line after
    # the chips (line 1) and before the right-justified tools (line 2's old
    # role). The old left-of-actions placement is gone.
    assert not re.search(
        r"\.playlist-editor \.mp-queue-current \.mp-concert-toggle\s*\{[^}]*margin-left:\s*auto",
        css,
        re.DOTALL,
    ), "the concert toggle no longer steals a line-2 spacer on the current row"
    assert re.search(
        r"\.playlist-editor \.mp-queue-current \.mp-queue-concert\s*\{[^}]*order:\s*-1;"
        r"[^}]*flex:\s*0 0 100%",
        css,
        re.DOTALL,
    ), "on a phone the current row gives the concert disclosure its own line"
    assert re.search(
        r"\.playlist-editor \.mp-queue-current \.mp-queue-play\s*\{\s*margin-left:\s*auto;\s*\}",
        css,
    ), "the current row's play button keeps the line-2 auto spacer"
    # Non-playing mobile rows move the concert cell to its own third grid row
    # beneath the two chip rows, with the tree on the row below that.
    assert re.search(
        r"\.playlist-editor \.mp-queue-item:not\(\.mp-queue-current\):has\(\.mp-concert-toggle\)",
        css,
    ), "non-playing mobile rows reserve a concert row"
    assert re.search(
        r'grid-template-areas:\s*"grip chips \. \."\s*"\. chips play remove"'
        r'\s*"\. concert concert concert"',
        css,
        re.DOTALL,
    ), "the concert cell spans a third row beneath the chip rows"
    assert re.search(
        r"\.playlist-editor \.mp-queue-item:not\(\.mp-queue-current\) \.mp-queue-concert\s*\{"
        r"[^}]*grid-area:\s*concert",
        css,
        re.DOTALL,
    )
    assert re.search(
        r"\.playlist-editor \.mp-queue-item:not\(\.mp-queue-current\) \.mp-concert-tree\s*\{"
        r"[^}]*grid-row:\s*4",
        css,
        re.DOTALL,
    ), "the non-current mobile tree spans a new grid row beneath the concert row"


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
        "mp-queue-concert",
    ):
        assert symbol in html, f"rendered graph.html missing {symbol}"
