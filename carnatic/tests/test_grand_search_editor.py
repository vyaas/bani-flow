"""
test_grand_search_editor.py — ADR-184 guard for the grand track search, the
thin editor bar, and the now-playing overlay.

Pins the architecture the ADR introduces:

* `#search-bar` (`#track-search-input` + `#track-search-dropdown`) is the top
  band on desktop; on mobile it is a roll-down drawer toggled from the header
  and retracted on commit (ADR-219); `#playlist-bar` is the thin editor band
  BELOW it.
* `search.js` indexes both `perfToPerf` (recorded concerts) and
  `musician.youtube[]` tracks; word-prefix matching with a whole-name boost.
* Only the playing playlist row owns copy/permalink/watch (ADR-197 retires
  ADR-184's per-row clause); no row carries a self-enqueue `+`, and the
  retired per-row chevron / "Up Next" head are gone.
* `#pb-now-playing` paints the current item/chapter into the persistent bar;
  `_syncPlaylistStack()` splits the top chrome around the video (ADR-209).

Failure means the surface drifted; update UIMAP §5 in the same commit.
"""
from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMPLATES = PROJECT_ROOT / "carnatic" / "render" / "templates"
GRAPH_HTML = PROJECT_ROOT / "carnatic" / "graph.html"
BASE = TEMPLATES / "base.html"
MP = TEMPLATES / "media_player.js"
SEARCH = TEMPLATES / "search.js"


def _base() -> str:
    return BASE.read_text(encoding="utf-8")


def _mp() -> str:
    return MP.read_text(encoding="utf-8")


def _search() -> str:
    return SEARCH.read_text(encoding="utf-8")


# ── the two fixed top bands ───────────────────────────────────────────────────


def test_search_bar_and_editor_bar_are_stacked():
    css = _base()
    assert 'id="search-bar"' in css
    assert 'id="track-search-input"' in css
    assert 'id="track-search-dropdown"' in css
    bar = re.search(r"#playlist-bar\s*\{([^}]*)\}", css, re.DOTALL).group(1)
    assert "top: 56px" in bar, "the editor bar must sit below the search bar"
    assert "left:" in bar and "right:" in bar and "width: auto" in bar


def test_both_bands_are_desktop_shell_cells():
    """ADR-217 (supersedes the ADR-184 drawer clamps on desktop): the search
    is the centre cell of #app-header and the editor bar the centre cell of
    #app-footer. Both grids reuse #main's column track list, so each band is
    exactly as wide as the view frame without any sidebar clamp rule."""
    css = _base()
    for band in ("#search-bar", "#playlist-bar"):
        assert not re.search(
            r"body:has\(#(left|right)-sidebar\.drawer-open\)\s*" + re.escape(band) + r"\s*\{",
            css,
        ), f"{band}: the desktop drawer clamp is retired (ADR-217)"
    assert re.search(r"#app-header #search-bar\s*\{[^}]*grid-area: search", css)
    assert re.search(r"#app-footer #playlist-bar\s*\{[^}]*grid-area: player", css)


def test_mobile_chrome_line_is_the_header_plus_history():
    """ADR-223 (supersedes ADR-219): the field lives in the 52px header row, so
    the chrome line is the header, plus the 36px strip once a history exists.
    Opening search must not move it."""
    css = _base()
    assert re.search(
        r":root \{ --chrome-top: 52px; \}\s*body\.has-history \{ --chrome-top: 88px; \}", css
    )
    assert not re.search(r"body\.search-open\s*\{[^}]*--chrome-top", css), (
        "opening search must not move the view behind it"
    )
    assert re.search(
        r"#playlist-bar\s*\{[^}]*top: var\(--chrome-top\)", css, re.DOTALL
    ), "the mobile bar must ride the chrome line, not a fixed offset"


def test_search_is_the_only_accent_filled_header_control():
    """ADR-223 D1: accent frame + solid cap on every viewport; the cap is a
    label, so pressing it focuses the field."""
    css = _base()
    cap = re.search(r"#search-bar \.search-glyph \{([^}]*)\}", css).group(1)
    assert "background: var(--accent)" in cap and "color: var(--on-comp)" in cap
    assert '<label class="search-glyph" for="track-search-input"' in css
    active = re.search(r"#view-selector-float \.view-btn\.active \{\s*color: var\(--fg\);([^}]*)\}", css)
    assert active and "var(--accent)" not in active.group(1)


def test_mobile_search_fills_the_header_row_and_retracts_on_commit():
    """ADR-223 D2: focus opens; play / enqueue / chip / outside press / Escape /
    the close button all return the field to rest through _dismiss."""
    css, src = _base(), _search()
    assert "search-toggle" not in css + src, "the ADR-219 magnifier toggle is retired"
    assert 'id="search-close"' in css
    assert "input.addEventListener('focus', () => { _openBar(); _reopen(); });" in src
    assert "document.body.classList.add('search-open')" in src
    assert "document.body.classList.remove('search-open')" in src
    assert re.search(r"MediaQueue\.addItem\(item\);\s*input\.value = '';\s*_dismiss\(\)", src)
    assert re.search(r"MediaQueue\.playContent\(item\);\s*input\.value = '';\s*_dismiss\(\)", src)
    assert "closest('#search-close')" in src, "the outside-press listener must spare the close button"
    assert re.search(r"#search-bar \.search-input \{ font-size: 16px;", css), (
        "below 16px iOS Safari zooms the page on focus"
    )


# ── the playlist row contract ─────────────────────────────────────────────────


def test_row_chevron_and_up_next_head_are_retired():
    src = _mp()
    assert "mp-queue-collapse" not in src, "the per-row chevron was retired"
    assert "mp-queue-op-phantom" not in src, "rows no longer reserve phantom columns"
    assert "buildQueuePanel" in src
    assert "mp-queue-head" not in src, "the Up Next head was retired"
    assert "mp-queue-save" not in src, "save-queue-as-playlist was retired"


def test_only_the_playing_row_owns_the_operator_set():
    """ADR-197: copy/permalink/watch live on the current row only, and no row
    carries the self-enqueue `+`."""
    src = _mp()
    start = src.index("function _renderQueuePanel(panel)")
    body = src[start:src.index("function _refreshQueuePanels", start)]
    assert re.search(
        r"if \(isCurrent\) \{\s*const mkOp[\s\S]*?_openMediaOnYouTube\(item\)",
        body,
    ), "copy/permalink/watch must sit inside an `if (isCurrent)` guard (ADR-197)"
    assert "_buildPlusBtn" not in body, (
        "a queue row must not carry the + (it would add to self — ADR-197)"
    )
    # The old phantoms stay retired.
    assert "mp-queue-op-phantom" not in src


# ── now-playing identity and video operators ──────────────────────────────────


def test_now_playing_is_in_the_bar_and_the_video_placard_is_retired():
    css = _base()
    src = _mp()
    assert 'id="pb-now-playing"' in css
    assert "function _syncPlaylistStack" in src
    assert "mp-player-ops" not in src, "video overlay operators are retired (ADR-209)"
    assert ".mp-now-playing" not in css
    assert ".mp-now-playing" not in src
    assert re.search(
        r"function _renderPlaylistBar\(\)[\s\S]*?_syncPlaylistStack\(\)", src
    ), "_renderPlaylistBar must keep the split top-chrome stack in step"


# ── the grand search ──────────────────────────────────────────────────────────


def test_search_indexes_recordings_and_youtube_tracks():
    src = _search()
    assert "function _getIndex" in src
    assert "perfToPerf" in src, "must index recorded concerts"
    assert "d.tracks" in src and "elements" in src, "must index musician.youtube[] tracks"
    # Whole-name boost keeps 'tm krishna' precise; word-prefix keeps it safe.
    assert "startsWith(qp)" in src
    assert "startsWith(t)" in src


def test_search_rows_have_play_and_enqueue():
    src = _search()
    assert "MediaQueue.playContent(item)" in src
    assert "MediaQueue.addItem(item)" in src
    assert "track-result-play" in src and "track-result-enqueue" in src


def test_search_rows_order_chips_by_intent_and_show_composer():
    """ADR-208: role-scoped match surfaces drive an intent-ordered chip strip
    and every result with a composer shows a composer chip; the shared queue
    chip helper stays untouched."""
    src = _search()
    assert "function _makeRoleFields" in src
    assert "_roleSurfaces = new WeakMap()" in src, (
        "role surfaces must stay outside the public TrackIndex entry shape"
    )
    assert "function _intentOrder" in src
    assert "function _buildSearchRowChips" in src
    assert "function _buildComposerResultChip" in src
    assert "buildComposerChip" in src
    assert "facets.composerId" in src
    assert "_buildQueueRowChips" not in src, (
        "search rows must not change the shared queue/player chip order"
    )
    for order in (
        "['musician', 'raga', 'composition', 'composer']",
        "['raga', 'composition', 'composer', 'musician']",
        "['composition', 'raga', 'composer', 'musician']",
        "['composer', 'composition', 'raga', 'musician']",
    ):
        assert order in src, f"missing intent order {order}"


def test_search_rows_are_compact_and_the_scrollbar_waits_for_inquiry():
    """ADR-205: a result row is a compact single line — the play/enqueue pair
    is excluded from the blanket mobile 44px touch floor (its hit area is
    expanded off-layout) — and the strip's horizontal scrollbar is transparent
    at rest, revealed on hover / while `.is-scrolling` (toggled by search.js)."""
    css = _base()
    row = re.search(r"\.track-result\s*\{([^}]*)\}", css, re.DOTALL).group(1)
    assert "padding: 2px 8px" in row, "the row must be vertically tight"
    assert ":not(.track-result-play):not(.track-result-enqueue)" in css, (
        "the search icon buttons must not take the mobile 44px touch floor"
    )
    assert re.search(
        r"\.track-result-play::after,\s*\.track-result-enqueue::after", css
    ), "the icon buttons need an off-layout hit expansion"
    strip = re.search(r"\.track-result-chips\s*\{([^}]*)\}", css, re.DOTALL).group(1)
    assert "scrollbar-color: transparent transparent" in strip, (
        "the strip scrollbar must be invisible at rest"
    )
    assert ".track-result-chips.is-scrolling" in css
    src = _search()
    assert "classList.add('is-scrolling')" in src
    assert "classList.remove('is-scrolling')" in src
    assert re.search(r"addEventListener\('scroll'[\s\S]*?\}, true\)", src), (
        "the scroll marker must be toggled by a capture-phase listener"
    )


def test_grand_results_are_ephemeral():
    """The result list dismisses on commit and never strands itself over the
    surface it just revealed. Guards the dismiss contract:

    * play / enqueue / chip click each dismiss the overlay (`_dismiss`);
    * a press outside `#search-bar` dismisses even when the pressed element
      calls `preventDefault()` on mousedown to hold focus (capture phase);
    * committing a result clears the query; an outside press preserves it so
      re-focusing recalls the same results.
    """
    src = _search()
    assert "function _dismiss" in src
    assert "function _reopen" in src
    # Enqueue clears + dismisses (play already does); _dismiss is invoked from a handler.
    assert re.search(r"MediaQueue\.addItem\(item\);\s*input\.value = '';\s*_dismiss\(\)", src)
    # Outside press: capture-phase mousedown, filtered by the search shell.
    assert re.search(
        r"document\.addEventListener\('mousedown', e => \{[\s\S]*?"
        r"closest\('#search-bar'\)[\s\S]*?\}, true\)",
        src,
    )
    # Result chips stop propagation, so their clear+dismissal is captured too.
    assert re.search(
        r"dropdown\.addEventListener\('click',[\s\S]*?\.musician-chip[\s\S]*?"
        r"input\.value = '';[\s\S]*?_dismiss\(\)[\s\S]*?\}, true\)",
        src,
    )


# ── rendered output ───────────────────────────────────────────────────────────


def test_rendered_graph_contains_the_new_surface():
    if not GRAPH_HTML.exists():
        return  # render gate runs bani-render before the suite in CI
    html = GRAPH_HTML.read_text(encoding="utf-8")
    for needle in (
        'id="search-bar"', 'id="track-search-input"', 'id="track-search-dropdown"',
        'id="search-close"', 'id="pb-now-playing"', "function _syncPlaylistStack",
        "function _getIndex", "function _entryFromTrack",
        "function _intentOrder", "function _buildSearchRowChips",
    ):
        assert needle in html, f"rendered graph.html missing {needle!r}"


# ── ADR-190 / ADR-198: the grand search is the only search shell ────────────


def test_grand_search_owns_the_shared_search_shell():
    """ADR-198 retired both panel searches; the grand bar keeps the shell and
    the two panel content filters reuse it with a funnel glyph."""
    css = _base()
    for needle in (
        ".search-field {", ".search-field:focus-within", ".search-glyph",
        ".search-clear", "var(--search-radius", "var(--search-height",
        "var(--search-bg", "var(--search-ring",
    ):
        assert needle in css, f"shared search-field contract missing {needle!r}"
    assert 'id="search-bar" class="search-field"' in css
    assert css.count('class="search-field filter-field"') == 2, (
        "both panel content filters must reuse the search-field shell"
    )
    assert css.count('class="search-glyph"') == 3
    assert css.count('class="search-clear"') == 3
    for retired in (
        "bani-search-wrap", "musician-search-wrap",
        "bani-search-input", "musician-search-input",
    ):
        assert retired not in css, f"retired panel search still present: {retired}"
    # Two glyphs: the magnifier for the grand bar, a funnel for the filters.
    assert 'id="icon-search"' in css and 'id="icon-filter"' in css
    assert css.count('href="#icon-filter"') == 2
    assert re.search(
        r"\.filter-field \.search-glyph\s*\{[^}]*background: var\(--accent\)",
        css, re.DOTALL,
    ), "panel filters must carry the search bar's accent glyph cap"
    assert "&#128269;" not in css
    # The inner input is no longer a bordered box — the shell is the field.
    field = re.search(r"\.search-input\s*\{([^}]*)\}", css, re.DOTALL).group(1)
    assert "border: none" in field
    # Clear is delegated once in search.js, dispatching a real input event.
    src = _search()
    assert src.count("closest('.search-clear')") == 1
    assert "dispatchEvent(new Event('input'" in src


def test_nav_in_top_chrome_and_add_anchors_the_chip_row():
    """ADR-201/202: one unified nav pair sits in the top-right chrome, left of
    help; each panel's add is the right-justified anchor of its chip row, and
    the filter rows hold only content-filter controls."""
    css = _base()
    for needle in (
        'id="trail-filter-row"', 'id="rec-filter-row"',
        'id="panel-back-btn"', 'id="panel-fwd-btn"',
        'id="bani-add-btn"', 'id="panel-add-btn"',
        'class="panel panel-empty"',
    ):
        assert needle in css
    # The old bani-specific nav ids are retired in favour of the shared pair.
    assert 'id="bani-back-btn"' not in css
    assert 'id="bani-fwd-btn"' not in css
    assert 'class="panel-chip-actions"' not in css
    # The single nav pair lives in #app-title-float, immediately left of help.
    chrome = css[css.index('id="app-title-float"'):css.index('id="help-btn"')]
    for needle in ('id="panel-back-btn"', 'id="panel-fwd-btn"'):
        assert needle in chrome
    assert chrome.index('id="panel-back-btn"') < chrome.index('id="panel-fwd-btn"')
    # ADR-223: visual order is DOM order — views, search, then the cluster.
    header = css[css.index('<header id="app-header">'):css.index('</header>')]
    assert header.index('id="view-selector"') < header.index('id="search-bar"') \
        < header.index('id="app-title-float"')
    # Each chip row carries its add as the last child; neither carries nav.
    left_chip = css[css.index('id="bani-subject-name-row"'):css.index('id="trail-filter-row"')]
    right_chip = css[css.index('id="node-header-chip-row"'):css.index('id="rec-filter-row"')]
    assert 'id="bani-add-btn"' in left_chip
    assert 'id="panel-add-btn"' in right_chip
    for needle in ('id="panel-back-btn"', 'id="panel-fwd-btn"'):
        assert needle not in left_chip
        assert needle not in right_chip
    # Add is the last control in each chip row (after the subject chip/name).
    assert left_chip.index('id="bani-subject-name"') < left_chip.index('id="bani-add-btn"')
    assert right_chip.index('id="node-name"') < right_chip.index('id="panel-add-btn"')
    # The add is right-justified by its rule.
    add_rule = re.search(r"\.panel-add-btn\s*\{([^}]*)\}", css, re.DOTALL).group(1)
    assert "margin-left: auto" in add_rule
    # The filter rows keep the content filter and transport, but no add.
    left_filter = css[css.index('id="trail-filter-row"'):css.index('id="bani-scroll"')]
    right_filter = css[css.index('id="rec-filter-row"'):css.index('id="right-scroll"')]
    assert 'id="bani-add-btn"' not in left_filter
    assert 'id="panel-add-btn"' not in right_filter
    assert 'id="trail-filter"' in left_filter and 'id="rec-filter"' in right_filter
    for needle in ('id="trail-play-acts"', 'id="rec-play-acts"'):
        assert needle in left_filter or needle in right_filter
    # No standalone top row, and no retired panel search chrome.
    assert 'class="panel-top-row"' not in css
    for retired in ("bani-search-dropdown", "musician-search-dropdown",
                    "bani-scope-label", "musician-scope-label"):
        assert retired not in css
