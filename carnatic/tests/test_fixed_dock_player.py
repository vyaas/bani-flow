"""
test_fixed_dock_player.py — ADR-183 guard for the fixed, docked content player.

The video player is no longer a floating window: it cannot be dragged or
resized, it always rests magnetically beneath the Playlist Bar, and (ADR-195)
the editor is a modal — there is no bar-docked popdown to height-cap and no
surface beneath the editor to reserve room for.

Failure here means the fixed-dock contract drifted; update media_player.js /
base.html (and UIMAP.md §5) in the same commit.
"""
from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMPLATES = PROJECT_ROOT / "carnatic" / "render" / "templates"
MP = TEMPLATES / "media_player.js"
BASE = TEMPLATES / "base.html"


def _mp() -> str:
    return MP.read_text(encoding="utf-8")


def _function_body(src: str, name: str) -> str:
    """Return the body of a top-level `function <name>(...) { ... }` block."""
    start = src.index(f"function {name}(")
    # Walk braces so nested blocks don't terminate early.
    depth = 0
    i = src.index("{", start)
    begin = i
    while i < len(src):
        ch = src[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[begin:i + 1]
        i += 1
    raise AssertionError(f"unterminated function body: {name}")


def test_content_player_has_no_drag_or_resize_grips():
    body = _function_body(_mp(), "createPlayer")
    assert "mp-drag-handle" not in body, (
        "content player must not build a drag handle (ADR-183)"
    )
    assert "mp-resize" not in body, (
        "content player must not build a resize grip (ADR-183)"
    )
    assert "wireDrag(" not in body, "content player must not be draggable"
    assert "wireResize(" not in body, "content player must not be resizable"


def test_player_width_always_matches_the_playlist_ui():
    body = _function_body(_mp(), "_playerMatchWidth")
    assert "_userResized" not in body, (
        "the fixed player must always take the Playlist UI width"
    )
    assert "el.style.width" in body


def test_player_overlay_controls_are_retired():
    """ADR-209: the video carries no chevron/close/operator overlay — every
    action already lives on the Playlist Bar."""
    src = _mp()
    css = BASE.read_text(encoding="utf-8")
    for gone in (
        "mp-player-controls", "mp-player-ops", "_syncPlayerControls",
        "_syncPlayerOverlayInset", "_pollPlayerOverlayInset",
        "_buildPlayerOps", "_syncPlayerOps",
    ):
        assert gone not in src, f"{gone} should be retired (ADR-209)"
        assert gone not in css, f"{gone} should be retired (ADR-209)"
    create = _function_body(src, "createPlayer")
    assert "mp-player-min" not in create and "mp-player-close" not in create
    assert "mp-player-op" not in create


def test_split_chrome_docks_between_play_bar_and_info():
    """ADR-209: the Playlist Bar persists at the top, the video slots between it
    and the now-playing info rail, and minimizing hides only the video — the
    play bar and info rail remain two separate rows."""
    src = _mp()
    css = BASE.read_text(encoding="utf-8")
    body = _function_body(src, "_syncPlaylistStack")
    assert "video-docked" in body, "stack must toggle body.video-docked"
    assert "_dockPlayer(inst.el)" in body
    assert "info.style.top" in body and "pr.bottom" in body, (
        "the info rail is placed below the video"
    )
    assert "ui.bottom + gap" in body, (
        "with the video hidden the info rail sits below the play bar"
    )
    assert "bar.style.top" not in body, "the play bar must stay pinned at the top"
    info_rule = re.search(
        r"#playlist-bar #pb-now-playing\s*\{(.*?)\}",
        css, re.DOTALL,
    )
    assert info_rule and "position: fixed" in info_rule.group(1), (
        "the info rail is always its own fixed row"
    )
    info_fn = _function_body(src, "_playlistInfoRect")
    assert "video-docked" not in info_fn, (
        "the info rail rect must not depend on the video being shown"
    )
    dock = _function_body(src, "_dockPlayer")
    assert "ui.bottom" in dock, "the video hangs directly under the persistent bar"
    assert "_playlistInfoRect()" not in dock, (
        "the info rail sits below the video and must not displace the dock target"
    )


def test_play_bar_uses_full_row_with_chevron_rightmost():
    """The play bar spreads transport left / operators right and keeps the
    video-toggle chevron as the rightmost control."""
    css = BASE.read_text(encoding="utf-8")
    assert re.search(r"#playlist-bar #pb-copy\s*\{[^}]*margin-left:\s*auto", css)
    start = css.index('id="playlist-bar"')
    end = css.index('id="bundle-download-btn"', start)   # ADR-217: next footer cell
    ids = re.findall(r'id="(pb-[^"]+)"', css[start:end])
    assert ids, "missing Playlist Bar markup"
    controls = [i for i in ids if i not in ("pb-now-playing",)]
    assert controls[-1] == "pb-video-toggle", (
        "the minimize/show chevron must be the rightmost control in the bar"
    )


def test_plyr_controls_use_bottom_row_and_bottom_right_volume_stack():
    """ADR-209 (amended by ADR-220): play + seek run horizontally along the
    bottom; settings sits bottom-left just above play, freeing the right rail;
    a spaced mute + tall vertical volume group and fullscreen stack at the
    bottom-right."""
    css = BASE.read_text(encoding="utf-8")
    controls = re.search(
        r"\.mp-video-wrap\.mp-has-plyr \.plyr \.plyr__controls\s*\{(.*?)\}",
        css, re.DOTALL,
    )
    assert controls, "missing custom Plyr controls rule"
    block = controls.group(1)
    assert "position: absolute" in block and "inset: 0" in block

    def decl(selector_regex):
        m = re.search(
            r"\.mp-video-wrap\.mp-has-plyr \.plyr \.plyr__controls "
            + selector_regex + r"\s*\{(.*?)\}",
            css, re.DOTALL,
        )
        assert m, f"missing control rule: {selector_regex}"
        return m.group(1)

    play = decl(r'\[data-plyr="play"\]')
    assert "bottom:" in play and "left:" in play
    progress = decl(r"\.plyr__progress__container")
    assert "left:" in progress and "right:" in progress and "bottom:" in progress, (
        "seek bar sits horizontally along the bottom row"
    )
    full = decl(r'\[data-plyr="fullscreen"\]')
    assert "bottom:" in full and "right:" in full, (
        "fullscreen sits bottom-right, swapped with settings"
    )
    menu = decl(r"\.plyr__menu")
    assert "bottom:" in menu and "left:" in menu, (
        "settings sits bottom-left, just above play"
    )
    assert "top:" not in menu and "right:" not in menu, (
        "settings must vacate the right rail for the volume group"
    )
    menu_container = decl(r"\.plyr__menu \.plyr__menu__container")
    assert "left:" in menu_container and "right: auto" in menu_container, (
        "the settings popup anchors to the button's left edge"
    )
    volume = decl(r"\.plyr__volume")
    assert "flex-direction: column" in volume
    assert "gap:" in volume, "mute toggle and volume slider must be spaced apart"
    assert "bottom: 44px" in volume, "volume group sits above fullscreen (not on it)"
    vol_input = decl(r"\.plyr__volume input\[type=range\]")
    assert "writing-mode: vertical-lr" in vol_input, "volume bar is vertical"
    assert "height: 140px" in vol_input, "the vertical volume bar is taller"
    # The phone breakpoints grow the slider too, not shrink it.
    assert re.search(
        r"@media \(max-width: 768px\)\s*\{\s*"
        r"\.mp-video-wrap\.mp-has-plyr \.plyr \.plyr__controls \.plyr__time\s*\{[^}]*\}.*?"
        r"\.plyr__volume input\[type=range\]\s*\{[^}]*height: 100px",
        css,
        re.DOTALL,
    ), "mobile volume slider gets more vertical travel"
    assert re.search(
        r"@media \(max-width: 360px\)\s*\{\s*"
        r"\.mp-video-wrap\.mp-has-plyr \.plyr \.plyr__controls \.plyr__volume\s*\{[^}]*\}.*?"
        r"\.plyr__volume input\[type=range\]\s*\{[^}]*height: 76px",
        css,
        re.DOTALL,
    ), "narrow-phone volume slider gets more vertical travel"
    vol_track = decl(
        r"\.plyr__volume input\[type=range\]::-webkit-slider-runnable-track"
    )
    assert "to top" in vol_track and "var(--value" in vol_track, (
        "the vertical volume fill must run bottom-up, not horizontally"
    )
    # Player chrome is not re-introduced in template JS.
    assert "mp-player-controls" not in _mp()


def test_editor_height_cap_and_popdown_are_retired():
    """ADR-195: the editor is a modal, so the bar-docked popdown and its
    runtime height cap are gone — the dialog body owns the scroll."""
    src = _mp()
    assert "function _clampPlaylistEditorHeight" not in src
    assert "mp-queue-bar" not in src, "the bar-docked editor is retired"
    css = BASE.read_text(encoding="utf-8")
    assert ".mp-queue-bar" not in css, "the popdown CSS is retired"
    assert re.search(r"#hd-body\s*\{[^}]*overflow-y:\s*auto", css, re.DOTALL), (
        "the modal body must own the vertical scroll"
    )


def test_dock_target_is_the_bar_alone():
    """The player docks under the Playlist Bar; the editor no longer unions in."""
    body = _function_body(_mp(), "_playlistUiRect")
    assert "mp-queue" not in body, (
        "ADR-195: the editor is a modal, so _playlistUiRect must not merge it"
    )


def test_wdp_adjacent_positioning_is_retired():
    src = _mp()
    assert "_wdpAdjacentPosition" not in src, (
        "the video must stay docked to the playlist UI, never jump beside the WDP"
    )



