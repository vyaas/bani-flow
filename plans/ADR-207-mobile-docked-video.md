# ADR-207 — The mobile video is an extension of the Playlist Bar

**Status**: Accepted (user directive 2026-12-17)
**Date**: 2026-12-17
**Author**: pi (`player` skill)
**Depends on**: ADR-037 (mobile singleton player), ADR-043 (mobile mini strip),
ADR-175 (persistent Playlist Bar / bare content players), ADR-183 (fixed
docked player), ADR-194 (player chrome language), ADR-200 (mobile chrome line),
ADR-204 (Playlist Bar video toggle).
**Supersedes**: ADR-204 D2's "desktop only" clause — the whole-bar toggle now
applies on mobile too. The bottom-sheet placement of `.media-player.full-mobile`
is retired.
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/templates/media_player.js`, `carnatic/render/UIMAP.md` §5,
`test_mobile_docked_video.py`, `test_playlist_bar_layout.py`.

---

## Context

On desktop the content player is a fixed, docked surface that hangs directly
under the Playlist Bar, width-matched, with a top-right minimize/close cluster
(`.mp-player-controls`, ADR-183/ADR-194). Pressing the bar background toggles
the video (ADR-204).

On mobile the Playlist Bar sits at the top of the viewport, but the actual
video was a separate bottom sheet (`bottom: calc(56px + safe-area)`,
`height: calc(50vh - 56px)`) with its own drag handle and no window controls.
The bar and the video read as two unrelated surfaces, and the mobile player
lacked the desktop's minimize/close pair.

## Decision

### D1 — Mobile video docks directly under the Playlist Bar

`.media-player.full-mobile` is top-anchored at the bar's published bottom edge:

```
top: max(var(--chrome-top), var(--playlist-ui-bottom, 0px)) !important;
left: 8px; right: 8px; width: auto; min-width: 0;
bottom: auto; height: auto;
```

The player matches the bar's 8px side insets, squares its top corners and
rounds the bottom (`border-radius: 0 0 12px 12px`, `border-top: none`), while
`body:has(.media-player.full-mobile) #playlist-bar` squares the bar's bottom
corners and drops its shadow. The two read as one attached card.

`_repositionPlayers()` now calls `_syncViewTopInset()` before its mobile
early-return, so the published bar bottom stays current on resize as well as
on bar renders.

### D2 — Natural 16:9 video, flow order bar → video → tracklist

The shared `.mp-video-wrap` / `.mp-has-plyr` sizing rules own the video, exactly
as on desktop; the mobile-only `padding-top: 0 !important` and absolute-fill
Plyr overrides are removed, as is the inline `paddingTop = '56.25%'` in
`_openMobilePlayer`. The `.mp-full-handle` drag handle is hidden (retired with
the bottom sheet). The tracklist moves below the video instead of between the
bar and the video.

### D3 — Desktop-parity minimize/close controls

`_createMobilePlayer()` builds `.mp-player-controls` with the same two
top-right icon buttons as `createPlayer()`: the minimize chevron
(`_ICON_PLAYER_MIN`) and close ✕ (`_ICON_PLAYER_CLOSE`), 44px touch targets on
mobile. The chevron calls `_collapseMobilePlayer(false)` (minimize to the
Playlist Bar; audio continues); the ✕ calls `_pbStopCurrent()`. The cluster is
shown for bare content players and hidden for utility players, which keep
their own bar's controls. Because a phone-width 16:9 video is short, the
ADR-194 operator rail (external play / copy / permalink) would overlap the
top-right cluster at its desktop bottom-right anchor; on mobile it moves to
the video's top-left corner (`left: 6px; top: 6px; right: auto; bottom: auto`).

### D4 — The whole Playlist Bar toggles the video on mobile too

`_onPlaylistBarClick()` no longer returns early on `_isMobilePlayer()` — the
same ADR-204 non-control bar press calls `_toggleVideoVisibility()`, which
expands (`_pbExpandPlayer`) or collapses (`_collapseMobilePlayer(false)`) the
docked video. `_pbStopCurrent()` collapses through `_collapseMobilePlayer(false)`
so the `full-mobile` class is removed when playback stops.

## Consequences

- The mobile player reads as an extension of the Playlist Bar, uniform with
  desktop: docked video, top-right chevron + ✕, bar-background toggle.
- Minimizing leaves the Playlist Bar as the persistent face; the film-strip
  button or a bar press restores the video.
- The full player is content-height (16:9 video) rather than a fixed half-view
  sheet; an open tracklist sits below the video.
- Mobile drawers still layer above the bar (ADR-200) and trigger
  `_collapseMobilePlayer` when opened.
