"""
test_desktop_app_shell.py — regression guard for ADR-217 (desktop app shell).

Desktop (≥ 769px) is one header row, three bays, one footer row:

* `#app-header` wraps the view selector, grand search and history / palette /
  help cluster; `#app-footer` wraps the radio pill, Playlist Bar and patch
  button. Both are in-flow grids that reuse `#main`'s column track list, so
  every cell sits over / under its bay.
* Both wrappers are `display: contents` by default (mobile), so the mobile
  chrome keeps its fixed placement untouched.
* The bays share the header's bottom and the footer's top; the docked video
  sits above the footer bar and lifts the view's bottom wall
  (`--view-bottom-inset`).

Failure here means the shell drifted; update base.html / media_player.js and
UIMAP.md §5 / §6.4 in the same commit.
"""
from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMPLATES = PROJECT_ROOT / "carnatic" / "render" / "templates"
BASE = TEMPLATES / "base.html"
MEDIA = TEMPLATES / "media_player.js"


def _base() -> str:
    return BASE.read_text(encoding="utf-8")


def _media() -> str:
    return MEDIA.read_text(encoding="utf-8")


def _markup(html: str, tag: str) -> str:
    start = html.index(f'<{tag} id="app-{tag}">')
    return html[start:html.index(f"</{tag}>", start)]


def _desktop_shell_css(html: str) -> str:
    start = html.index("── ADR-217: desktop app shell")
    return html[start:html.index("@keyframes bundle-pulse-cell", start)]


def _function_body(src: str, name: str) -> str:
    start = src.index(f"function {name}(")
    return src[start:src.index("\n}\n", start)]


# ── markup ────────────────────────────────────────────────────────────────────


def test_header_wraps_the_top_chrome():
    header = _markup(_base(), "header")
    for el in ('id="view-selector-float"', 'id="search-bar"', 'id="app-title-float"'):
        assert el in header, f"{el} belongs to #app-header"


def test_footer_wraps_radio_playlist_bar_and_patch():
    html = _base()
    footer = _markup(html, "footer")
    for el in ('id="radio-strip"', 'id="radio-toggle"', 'id="playlist-bar"',
               'id="pb-now-playing"', 'id="bundle-download-btn"'):
        assert el in footer, f"{el} belongs to #app-footer"
    # The radio pill no longer floats over the view.
    cy_wrap = html[html.index('<div id="cy-wrap">'):html.index('<div id="hover-popover">')]
    assert 'id="radio-strip"' not in cy_wrap
    # The footer follows #main so it is the last in-flow row of <body>.
    assert html.index('<div id="main">') < html.index('<footer id="app-footer">')
    assert html.index('</header>') < html.index('<div id="main">')


# ── CSS ───────────────────────────────────────────────────────────────────────


def test_wrappers_are_transparent_on_mobile():
    html = _base()
    assert "#app-header, #app-footer { display: contents; }" in html
    shell = _desktop_shell_css(html)
    assert shell.index("#app-header, #app-footer { display: contents; }") < \
        shell.index("@media (min-width: 769px)"), "the default (mobile) rule precedes the desktop block"


def test_header_main_footer_share_one_column_track_list():
    shell = _desktop_shell_css(_base())
    assert "--shell-columns: var(--left-panel-width, 280px) minmax(200px, 1fr) var(--right-panel-width, 280px)" in shell
    assert "#main { min-height: 0; grid-template-columns: var(--shell-columns); }" in shell
    for sel in ("#app-header {", "#app-footer {"):
        block = shell[shell.index("    " + sel):]
        block = block[:block.index("}")]
        assert "display: grid" in block
        assert "grid-template-columns: var(--shell-columns)" in block
        assert "grid-template-rows: var(--shell-row-h)" in block
        assert "flex-shrink: 0" in block


def test_header_controls_are_one_height():
    shell = _desktop_shell_css(_base())
    assert "--shell-row-h: calc(var(--search-height, 32px) + 16px)" in shell
    assert re.search(r"#app-header \.view-btn \{[^}]*height: var\(--search-height, 32px\)", shell)
    assert re.search(r"#app-header \.palette-btn \{[^}]*height: var\(--search-height, 32px\)", shell)
    assert re.search(r"#app-header #search-bar \{[^}]*height: var\(--search-height, 32px\)", shell)


def test_bays_share_header_and_footer_walls():
    shell = _desktop_shell_css(_base())
    assert re.search(r"#left-sidebar,\s*#right-sidebar \{ margin-top: 0; \}", shell)
    canvas = shell[shell.index("    #canvas-wrap {"):]
    canvas = canvas[:canvas.index("}")]
    assert "margin-top: 0" in canvas
    assert "margin-bottom: var(--view-bottom-inset, 0px)" in canvas


def test_now_playing_rail_is_inline_in_the_footer_bar():
    shell = _desktop_shell_css(_base())
    rail = re.search(r"#app-footer #playlist-bar #pb-now-playing \{([^}]*)\}", shell).group(1)
    assert "position: static" in rail
    assert "flex: 1 1 auto" in rail


def test_now_playing_rail_has_room_for_chips_and_the_hover_scrollbar():
    # The bar height is pinned at --search-height (32px: 30px inner). Its 4px
    # vertical padding would leave the stretched rail only 22px, and the 3px
    # hover scrollbar reserved by `overflow-x: scroll` leaves 19px — less than
    # a 20px chip, so `overflow-y: hidden` clipped the chip's bottom border.
    shell = _desktop_shell_css(_base())
    bar = re.search(r"#app-footer #playlist-bar \{([^}]*)\}", shell).group(1)
    assert "padding-top: 0" in bar and "padding-bottom: 0" in bar
    assert "padding: 0" not in bar, "bar keeps its horizontal gutter; only the vertical padding is zero"
    rail = re.search(r"#app-footer #playlist-bar #pb-now-playing \{([^}]*)\}", shell).group(1)
    assert "align-self: stretch" in rail


def test_radio_body_is_a_full_width_footer_row():
    shell = _desktop_shell_css(_base())
    assert "#app-footer #radio-strip { display: contents; }" in shell
    on = re.search(r"body\.radio-on #app-footer \{([^}]*)\}", shell).group(1)
    assert '"rbody rbody rbody" "radio player patch"' in on
    assert re.search(r"#app-footer \.radio-body \{[^}]*grid-area: rbody", shell)


# ── JS ────────────────────────────────────────────────────────────────────────


def test_desktop_dock_sits_above_the_footer_bar():
    dock = _function_body(_media(), "_dockPlayer")
    assert "_desktopShell() ? pr.bottom - ph : ui.bottom + gap" in dock


def test_desktop_insets_are_published():
    src = _media()
    assert "if (_desktopShell()) { _syncDesktopShellInsets(); return; }" in \
        _function_body(src, "_syncViewTopInset")
    body = _function_body(src, "_syncDesktopShellInsets")
    for var in ("--view-bottom-inset", "--app-footer-h", "--playlist-ui-bottom"):
        assert var in body
    # _desktopShell is a hoisted declaration (load-time callers precede
    # the `_isMobilePlayer` const).
    assert "function _desktopShell()" in src


def test_footer_resize_reseats_the_player():
    guards = _function_body(_media(), "_installPlacementGuards")
    assert "getElementById('app-footer')" in guards
    assert "ro.observe(footer)" in guards
