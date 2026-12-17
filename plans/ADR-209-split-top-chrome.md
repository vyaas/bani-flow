# ADR-209 — Split top chrome: play bar · video · info rail

**Status**: Accepted (user directive 2026-12-20)
**Date**: 2026-12-20
**Author**: pi (`player` skill)
**Depends on**: ADR-175 (persistent Playlist Bar / bare content players),
ADR-183 (fixed docked player), ADR-194 (player overlay chrome), ADR-207
(mobile docked video).
**Supersedes**: ADR-194's `.mp-player-ops` operator rail and
`.mp-player-controls` window cluster; ADR-207's mobile dock under the whole bar
and its mobile controls; the ADR-155 default Plyr control-bar layout.
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/templates/media_player.js`, `carnatic/render/UIMAP.md` §5,
`test_playlist_bar_layout.py`, `test_fixed_dock_player.py`,
`test_mobile_docked_video.py`, `test_grand_search_editor.py`,
`test_ui_surface_map_drift.py`.

---

## Decision

### D1 — Play bar (top) → video (mid) → info rail (bottom)

`#playlist-bar` (the **play bar**: transport + operators + volume) always
persists at the top, and `#pb-now-playing` (the **info rail**) always persists
as its own row beneath it. While a content video is visible, the docked player
hangs between them: play bar → video → info. `_syncPlaylistStack()` toggles the
body class `video-docked` and positions the video and info rail;
`_playlistInfoRect()` supplies the stack's bottom edge to `_syncViewTopInset()`.
Minimizing hides **only** the video: the play bar and info rail remain two
separate rows (play bar → info), so no control or chip changes its relative
position when the video is toggled.

Play-bar controls use the full row: count + transport stay left, operators
(`#pb-copy` / `#pb-share` / `#pb-watch` / `#pb-volume`) sit right, and the
video-toggle chevron `#pb-video-toggle` is the rightmost control.

Desktop uses an 8px gap between the three bands; mobile stacks them flush as
one card. The canvas's published top wall (`--playlist-ui-bottom`) is the info
rail's bottom edge, so the view never sits behind the stack.

### D2 — Player overlay buttons are retired

The video no longer carries its own chevron, close, external-play, copy-link
or copy-permalink buttons: every one of them already exists on the Playlist Bar
(`#pb-video-toggle`, `#pb-stop`, `#pb-watch`, `#pb-copy`, `#pb-share`).
`.mp-player-controls`, `.mp-player-ops`, `_buildPlayerOps`, `_syncPlayerOps`,
`_syncPlayerControls`, `_syncPlayerOverlayInset` and
`_pollPlayerOverlayInset` are removed from both desktop and mobile paths.

### D3 — Plyr controls: bottom play + seek row, bottom-right volume/settings

Plyr remains the player's only chrome, restyled via CSS overrides in
`base.html`: `.plyr__controls` overlays the full frame. The play button,
current-time and seek bar run horizontally along the bottom edge. At the
bottom-right, the mute toggle and a taller vertical volume slider
(`writing-mode: vertical-lr`, bottom-up fill gradient) are stacked with an
explicit gap, and the
settings button sits below the volume group. The fullscreen button stays at
the top-right corner. Mobile hides the current-time readout and compacts the
volume slider so the stack clears the fullscreen corner and bottom row.

## Consequences

- The bar's video toggle and stop are the single show/hide and close surfaces.
- Player width/height stays matched to the bar column; the video slots
  between the play bar and the info rail, so the canvas inset grows and
  shrinks with the stack.
- Utility players (sruti/tanpura) keep their own `.mp-bar` and drag/resize.
