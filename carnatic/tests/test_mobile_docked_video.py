"""
test_mobile_docked_video.py — ADR-207 guard for the mobile docked video.

The mobile full player is no longer a bottom sheet: it is an extension of the
Playlist Bar — docked directly under it, width-matched, natural 16:9, with the
desktop-parity top-right minimize/close cluster and the whole-bar toggle.

Failure here means mobile player geometry / chrome drifted; update base.html /
media_player.js (and UIMAP.md §5) in the same commit.
"""
from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMPLATES = PROJECT_ROOT / "carnatic" / "render" / "templates"
BASE = TEMPLATES / "base.html"
MP = TEMPLATES / "media_player.js"


def _base() -> str:
    return BASE.read_text(encoding="utf-8")


def _mp() -> str:
    return MP.read_text(encoding="utf-8")


def _rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.DOTALL)
    assert match, f"rule not found: {selector}"
    return match.group(1)


def _function_body(src: str, name: str) -> str:
    start = src.index(f"function {name}(")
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


def test_mobile_full_player_docks_between_the_play_bar_and_info():
    block = _rule(_base(), ".media-player.full-mobile")
    assert "top: var(--pb-player-top" in block, (
        "the mobile video hangs under the persistent play bar (ADR-209)"
    )
    assert "bottom: auto" in block, "the mobile player is no longer a bottom sheet"
    assert "height: auto" in block, "the video owns its natural 16:9 height"
    assert "left: 8px" in block and "right: 8px" in block, (
        "the player must match the bar's 8px side insets so it reads attached"
    )
    assert "border-radius: 0" in block, "the middle band is square on both seams"
    assert "border-top: none" in block and "border-bottom: none" in block, (
        "the attached player shares the info/play bar seams"
    )
    css = _base()
    assert re.search(
        r"body\.video-docked #playlist-bar #pb-now-playing\s*\{",
        css,
    ), "the mobile info rail must dock below the video"
    assert re.search(
        r"body\.video-docked #playlist-bar\s*\{",
        css,
    ), "the mobile play bar must square its seam above the video"


def test_mobile_video_is_attached_to_the_bar_not_stretched():
    css = _base()
    video = _rule(css, ".media-player.full-mobile .mp-video-wrap")
    assert "flex: 0 0 auto" in video
    assert "padding-top: 0 !important" not in video, (
        "the mobile video must keep the shared 16:9 wrap sizing"
    )
    assert ".media-player.full-mobile .mp-video-wrap.mp-has-plyr .plyr" not in css, (
        "the mobile Plyr must size itself responsively like desktop"
    )
    orders = re.search(
        r"\.media-player\.full-mobile \.mp-video-wrap\s*\{\s*order:\s*(\d+)",
        css,
    )
    assert orders and orders.group(1) == "2", "video comes directly after the bar"
    handle = _rule(css, ".media-player.full-mobile .mp-full-handle")
    assert "display: none" in handle, (
        "the bottom-sheet drag handle is retired on the attached player"
    )
    mp = _mp()
    assert "mp.videoWrap.style.paddingTop = '56.25%'" not in mp, (
        "the mobile path must not force an inline ratio over .mp-has-plyr"
    )


def test_mobile_player_overlay_controls_are_retired():
    """ADR-209: mobile uses the Playlist Bar's controls like desktop; the
    mobile player carries no own minimize/close or operator overlay."""
    src = _mp()
    create = _function_body(src, "_createMobilePlayer")
    assert "mp-player-controls" not in create
    assert "mp-player-min" not in create and "mp-player-close" not in create
    open_body = _function_body(src, "_openMobilePlayer")
    assert "mp.controls" not in open_body and "mp-player-ops" not in open_body
    assert "mp-player-controls" not in _base() and "mp-player-ops" not in _base()


def test_mobile_bar_surface_is_a_video_toggle():
    body = _function_body(_mp(), "_onPlaylistBarClick")
    assert "_isMobilePlayer()" not in body, (
        "the whole-bar video toggle must not be desktop-only (ADR-207)"
    )
    assert "_toggleVideoVisibility()" in body


def test_mobile_collapse_and_expand_keep_the_bar_chevron_in_sync():
    src = _mp()
    for name in ("_collapseMobilePlayer", "_expandMobilePlayer"):
        body = _function_body(src, name)
        assert "_refreshQueuePanels()" in body, (
            f"{name} must refresh the Playlist Bar chevron/stack when the video is auto-minimized/restored"
        )
