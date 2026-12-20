"""
test_playlist_bar_layout.py — regression guard for the ADR-175 Playlist Bar
look-and-feel.

Pins three layout contracts that a previous revision got wrong:

1. The bar stretches gas-like between the floating view selector and help
   button (`left`/`right` anchors) — it is not a centred fixed-width pill.
2. On desktop the bar is the centre cell of the ADR-217 footer, so the bar
   (and the docked player that inherits its width) never occlude the
   bani-flow or musician panel.
3. The current track's chips occupy a flexible rail between fixed controls;
   the rail scrolls horizontally on desktop and becomes a second row on mobile.

ADR-195 adds the modal-editor contract: #pb-count is the only editor control
(the chevron is retired) and the editor rows are draggable. ADR-196 caps a row
at two lines: chips scroll on one line and the row is split into a metadata
group and an action group.

The on-screen "Carnatic Music Explorer" title is retired; only the help button
remains in the top-right cluster.

Failure here means the layout drifted; update base.html (and UIMAP.md §5) in the
same commit.
"""
from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
BASE = PROJECT_ROOT / "carnatic" / "render" / "templates" / "base.html"


def _base() -> str:
    return BASE.read_text(encoding="utf-8")


def _rule(css: str, selector: str) -> str:
    """Return the declaration block for a top-level CSS rule (best effort)."""
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.DOTALL)
    assert match, f"rule not found: {selector}"
    return match.group(1)


def test_title_retired_help_button_remains():
    css = _base()
    assert "<h1>Carnatic Music Explorer</h1>" not in css, (
        "the on-screen title was retired — only the help button remains"
    )
    assert 'id="app-title-float"' in css and 'id="help-btn"' in css


def test_bar_stretches_between_chrome_anchors():
    block = _rule(_base(), "#playlist-bar")
    assert "left:" in block and "right:" in block
    assert "translateX(-50%)" not in block, "bar must not be a centred pill"
    assert "width: auto" in block


def test_bar_is_the_footer_centre_cell_on_desktop():
    """ADR-217: on desktop the bar is the centre cell of #app-footer, whose
    grid shares #main's column track list, so the bar (and the docked player
    that inherits its width) spans exactly the view frame and never occludes
    the bani-flow or musician panel."""
    css = _base()
    footer = _rule(css, "\n    #app-footer")
    assert "grid-template-columns: var(--shell-columns)" in footer
    assert 'grid-template-areas: "radio player patch"' in footer
    bar = _rule(css, "#app-footer #playlist-bar")
    assert "grid-area: player" in bar
    assert "position: relative" in bar


def test_now_playing_rail_is_a_persistent_separate_row():
    """The current item stays identifiable while its video is hidden. The
    now-playing rail is always its own fixed row beneath the play bar (and
    beneath the video while shown), so control positions never shift when the
    video is minimized; on a phone it stays a full-width attached row."""
    css = _base()
    assert 'id="pb-now-playing"' in css
    assert "pb-empty-hint" not in css
    bar = _rule(css, "#playlist-bar")
    assert "justify-content: flex-start" in bar
    assert re.search(
        r'class="pb-transport"[\s\S]*?id="pb-now-playing"[\s\S]*?id="pb-copy"',
        css,
    ), "transport and operators must flank the identity rail"
    rails = re.findall(
        r"#playlist-bar #pb-now-playing\s*\{(.*?)\}", css, re.DOTALL
    )
    assert rails and "overflow-x: scroll" in rails[0]
    assert "position: fixed" in rails[0], (
        "the info rail must persist as its own row even with the video minimized"
    )
    assert any(
        "border-radius: 0 0 12px 12px" in block for block in rails
    ), "mobile keeps the info rail as a full-width attached row below the bar"
    assert "flex-wrap: wrap" not in _rule(css, "#playlist-bar")
    mp = (
        PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js"
    ).read_text(encoding="utf-8")
    assert "_buildQueueRowChips(item, chapter)" in mp


def test_now_playing_info_rail_adds_composer_as_fourth_chip():
    """A composed track's info rail reads performer · raga · composition ·
    composer; the composer chip links to the composer's other works."""
    mp = (
        PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js"
    ).read_text(encoding="utf-8")
    start = mp.index("function _buildQueueRowChips(item, activeChapter)")
    body = mp[start:mp.index("\n}", start)]
    subj_at = body.index("subj.forEach(c => frag.appendChild(c));")
    composer_at = body.index("buildComposerChip(m.compositionId || null, m.composerId || null)")
    assert subj_at < composer_at, "composer must follow performer · raga · composition"
    assert "frag.appendChild(composerChip)" in body


def test_playlist_rows_are_capped_at_two_lines():
    """ADR-196: a row is exactly two non-wrapping groups (metadata + actions),
    so it can never exceed two lines. Chips scroll on one line in the modal too
    (this supersedes ADR-195's chip-wrap clause). On mobile the desktop groups
    dissolve so the chips own the first line and the tools share the second."""
    css = _base()
    # Shared chip base keeps its single-line scroll.
    row = _rule(css, ".mp-queue-chips")
    assert "flex-wrap: nowrap" in row, "the shared row base still scrolls"
    assert re.search(
        r"\.mp-queue-chips\s*>\s*\*\s*\{[^}]*flex-shrink:\s*0", css, re.DOTALL
    ), "chips keep their natural width so the strip scrolls, not squashes"
    # The modal chip override is now a single-line scroll too (ADR-196).
    # (On desktop the modal widens instead of wrapping the chips.)
    editor = re.search(
        r"#hd-body \.playlist-editor \.mp-queue-chips\s*\{(.*?)\}",
        css, re.DOTALL,
    )
    assert editor, "missing the modal chip override"
    block = editor.group(1)
    assert "flex-wrap: nowrap" in block, "the modal editor chips must not wrap"
    # `scroll`, not `auto`: the reserved bar keeps every row on a uniform pitch
    # (ADR-180 scrollbar affordance) instead of overflowing rows growing taller.
    assert "overflow-x: scroll" in block, "the modal editor chips must scroll"
    # The two groups each stay on one line.
    meta = _rule(css, ".mp-queue-meta")
    actions = _rule(css, ".mp-queue-actions")
    assert "nowrap" in meta or "flex-wrap" not in meta
    assert "nowrap" in actions, "the action group must never wrap"
    # Mobile: chips span the full row; grip/actions share line two.
    mobile = re.search(
        r"@media \(max-width: 768px\)\s*\{(.*?\.playlist-editor \.mp-queue-remove\s*\{[^}]*\})",
        css,
        re.DOTALL,
    )
    assert mobile, "missing the mobile playlist-editor row rules"
    mblock = mobile.group(1)
    assert re.search(
        r"\.playlist-editor \.mp-queue-meta,\s*"
        r"\.playlist-editor \.mp-queue-actions\s*\{\s*display: contents;\s*\}",
        mblock,
    ), "mobile lifts the desktop groups so the row can reflow"
    assert re.search(
        r"#hd-body \.playlist-editor \.mp-queue-chips\s*\{\s*order: -1;\s*flex: 0 0 100%;\s*\}",
        mblock,
    ), "mobile chips must occupy the full first line"
    assert re.search(
        r"\.playlist-editor \.mp-queue-remove\s*\{\s*margin-left: auto;\s*\}",
        mblock,
    ), "remove stays pinned right on the mobile tools line"
    # JS builds both groups.
    mp = (
        PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js"
    ).read_text(encoding="utf-8")
    assert "meta.className = 'mp-queue-meta'" in mp
    assert "actions.className = 'mp-queue-actions'" in mp


def test_playlist_editor_widens_on_desktop_and_has_no_volume_slider():
    """The editor modal widens to fit the identity chips on desktop, and
    volume lives only on the Playlist Bar (no editor row slider)."""
    css = _base()
    assert re.search(
        r"#help-dialog:has\(\.playlist-editor\)\s*\{[^}]*"
        r"width:\s*min\(1200px,\s*94vw\)",
        css,
        re.DOTALL,
    ), "the Playlist Editor modal must widen on desktop"
    assert ".mp-queue-vol" not in css, "editor rows no longer carry a volume slider"
    mp = (
        PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js"
    ).read_text(encoding="utf-8")
    assert "mp-queue-vol" not in mp, "the editor must not build a volume slider"
    start = mp.index("function _syncVolumeControls()")
    body = mp[start:mp.index("\n}", start)]
    assert "#pb-volume" in body and ".mp-queue-vol" not in body, (
        "volume sync targets the Playlist Bar slider alone"
    )


def test_desktop_editor_modal_fits_between_the_panels():
    """ADR-212: the Playlist Editor is anchored between the two permanent
    desktop bays (left + right panel widths) instead of a viewport-centred
    pill, so it snugly fills the main panel column and infringes neither."""
    css = _base()
    m = re.search(
        r"@media \(min-width: 769px\)\s*\{\s*"
        r"#help-dialog:has\(\.playlist-editor\)\s*\{(.*?)\}",
        css,
        re.DOTALL,
    )
    assert m, "missing the desktop panel-fit rule for the Playlist Editor"
    block = m.group(1)
    assert "left: var(--left-panel-width" in block
    assert "right: var(--right-panel-width" in block
    assert "width: auto" in block
    assert "translateY(-50%)" in block, "keep vertical centring without X shift"
    assert "translate(-50%" not in block


def test_mobile_non_current_rows_split_chips_across_two_indented_rows():
    """ADR-212/213/214: a non-playing mobile row uses two stacked chip rows
    inside a left indent holding the grip; play sits right-justified just left
    of remove on the lower line. Desktop/current rows dissolve the wrappers."""
    css = _base()
    assert ".mp-queue-chip-row { display: contents; }" in css, (
        "wide/current rows merge the two chip wrappers into one strip"
    )
    m = re.search(
        r"\.playlist-editor \.mp-queue-item:not\(\.mp-queue-current\)\s*\{(.*?)\}",
        css,
        re.DOTALL,
    )
    assert m, "missing the mobile non-current grid rule"
    block = m.group(1)
    assert "display: grid" in block
    assert '"grip chips . ."' in block and '". chips play remove"' in block, (
        "grip marks the left indent; chips span both rows with play beside remove"
    )
    cur = re.search(
        r"\.playlist-editor \.mp-queue-current \.mp-queue-play\s*\{(.*?)\}",
        css,
        re.DOTALL,
    )
    assert cur and "margin-left: auto" in cur.group(1), (
        "current-row action buttons are right-justified"
    )
    row = re.search(
        r"\.playlist-editor \.mp-queue-item:not\(\.mp-queue-current\) "
        r"\.mp-queue-chip-row\s*\{(.*?)\}",
        css,
        re.DOTALL,
    )
    assert row and "display: flex" in row.group(1) and "overflow-x: scroll" in row.group(1), (
        "each mobile non-current chip row is its own single-line scroller"
    )
    mp = (
        PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js"
    ).read_text(encoding="utf-8")
    assert "row.className = 'mp-queue-chip-row';" in mp
    assert "const split = Math.ceil(nodes.length / 2);" in mp
    assert "if (isCurrent) {\n      chips.appendChild(chipFrag);" in mp
    assert "mp-queue-reorder" not in mp and "mp-queue-reorder" not in css, (
        "ADR-213: the redundant up/down reorder buttons are retired"
    )
    assert "mp-queue-up" not in mp and "mp-queue-down" not in mp


def test_bar_count_is_the_only_editor_control():
    """ADR-195: the chevron is retired; the x / y count button toggles the
    Playlist Editor modal."""
    css = _base()
    assert 'id="pb-count"' in css and 'id="pb-editor-toggle"' not in css
    mp = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js").read_text(
        encoding="utf-8"
    )
    assert "count.addEventListener('click', _togglePlaylistEditor)" in mp
    assert "function _togglePlaylistEditor" in mp


def test_editor_is_a_modal_with_draggable_rows():
    """ADR-195: the editor is hosted by the shared help dialog and its rows
    reorder by native drag-and-drop through MediaQueue.move()."""
    mp = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js").read_text(
        encoding="utf-8"
    )
    assert "playlist-editor" in mp
    assert "openHelpDialog('Playlist'" in mp, "editor must open as a dialog"
    assert "helpdialogclosed" in mp, "the dialog close must sync MediaQueue.panelOpen"
    assert "draggable = true" in mp, "editor rows must be draggable entities"
    assert "MediaQueue.move(from, to)" in mp, "drop must reuse the queue move()"
    assert "mp-queue-grip" in mp, "the row keeps its drag affordance"
    assert "mp-queue-pos" not in mp, "rows no longer carry a numeric ordinal badge"


def test_queue_label_chips_follow_the_same_chip_contract():
    """A bare-label item must not balloon the row: the fallback
    .yt-label-chip is overridden in the queue row and search result to the same
    single-line, natural-width, centred contract as every other chip."""
    css = _base()
    match = re.search(
        r"\.mp-queue-chips \.yt-label-chip,\s*"
        r"\.track-result-chips \.yt-label-chip\s*\{(.*?)\}",
        css, re.DOTALL,
    )
    assert match, "missing queue-context override for the fallback label chip"
    assert 'id="pb-now-playing"' in css
    block = match.group(1)
    for decl in (
        "white-space: nowrap", "max-width: none",
        "align-self: center", "margin-top: 0",
    ):
        assert decl in block, f"label chip override missing: {decl}"


def test_empty_playlist_bar_is_hidden_not_faded():
    """ADR-185: the bar is ephemeral chrome. With an empty queue it must be
    gone entirely (display:none), not a dimmed "Playlist empty" hint."""
    css = _base()
    block = _rule(css, "#playlist-bar.pb-empty")
    assert "display: none" in block, "an empty Playlist Bar must be hidden"
    assert "opacity" not in block, "the old faded-empty state is retired"


def test_bar_surface_toggles_the_video_without_stealing_controls():
    """ADR-204 / ADR-207: a press on a non-control part of the Playlist Bar
    toggles the docked video through the ADR-186 primitive on desktop AND
    mobile (the mobile video is an extension of the bar). Controls and chips
    keep their own actions."""
    mp = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js").read_text(
        encoding="utf-8"
    )
    assert "bar.addEventListener('click', _onPlaylistBarClick)" in mp
    start = mp.index("function _onPlaylistBarClick(e)")
    body = mp[start:start + 500]
    assert "_isMobilePlayer()" not in body, "the whole-bar toggle is unified across desktop and mobile"
    assert "_isPlaylistBarControl(e.target)" in body, (
        "buttons, chips and the volume slider must not toggle the video"
    )
    assert "_toggleVideoVisibility()" in body, (
        "the bar must reuse the ADR-186 show/hide primitive"
    )
    assert re.search(
        r"button, input, select, textarea, a, \[role=\"button\"\], \[class\*=\"chip\"\]",
        mp,
    ), "control exclusion must cover buttons, inputs, links and chips"
    css = _base()
    assert "cursor: pointer" in _rule(css, "#playlist-bar"), (
        "the non-control bar surface should read as clickable"
    )


def test_render_playlist_bar_publishes_the_view_wall():
    """The bar's own appear/disappear changes the view's top wall, but the
    editor ResizeObserver only fires on editor-box changes — so every bar
    render must publish the inset and request a refit (ADR-185 D3)."""
    mp = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js").read_text(
        encoding="utf-8"
    )
    start = mp.index("function _renderPlaylistBar()")
    body = mp[start:start + 4000]
    assert "_syncPlaylistStack()" in body, (
        "_renderPlaylistBar must keep the split chrome stack (and its view wall) current"
    )
    stack = mp[mp.index("function _syncPlaylistStack()"):]
    stack = stack[:stack.index("\n}")]
    assert "_syncViewTopInset()" in stack, (
        "_syncPlaylistStack must re-publish --playlist-ui-bottom"
    )
    assert "refitViewWindow" in stack, (
        "_syncPlaylistStack must request a view refit when the chrome toggles"
    )


def test_hidden_bar_collapses_the_playlist_ui_wall():
    """_playlistUiRect must report a hidden (display:none, zero-size) bar as
    absent so the dynamic wall collapses to --chrome-top."""
    mp = (PROJECT_ROOT / "carnatic" / "render" / "templates" / "media_player.js").read_text(
        encoding="utf-8"
    )
    start = mp.index("function _playlistUiRect()")
    body = mp[start:start + 600]
    assert "return null" in body, (
        "a display:none Playlist Bar must yield no playlist-UI rect"
    )
