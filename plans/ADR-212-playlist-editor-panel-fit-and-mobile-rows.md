# ADR-212 — Playlist Editor fits the desktop main panel; mobile non-current rows split chips

**Status**: Accepted (user directive)
**Date**: 2026-12-20
**Author**: pi (`player` skill)
**Depends on**: ADR-195 (modal Playlist Editor), ADR-196 (two-line queue rows),
ADR-203 (frozen desktop bays), ADR-211 (wide modal, mobile chip row).
**Supersedes**: ADR-211 D1's viewport-centred `min(1200px, 94vw)` desktop
width and ADR-211 D3's single tools line for non-current mobile rows.
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/templates/media_player.js`, `carnatic/render/UIMAP.md` §5,
`test_playlist_bar_layout.py`.

---

## Decision

### D1 — Desktop Playlist Editor is anchored between the two bays

On desktop (`min-width: 769px`) the editor modal is no longer a centred
`min(1200px, 94vw)` box. `#help-dialog:has(.playlist-editor)` sets
`left: var(--left-panel-width, 280px)`, `right: var(--right-panel-width,
280px)`, `width: auto` and `transform: translateY(-50%)`, so it spans exactly
the main panel column (`#canvas-wrap`) and never covers the Bani Flow or
Musician bay. Phone keeps the 94vw centred modal.

### D2 — Mobile non-current rows split their chips across two indented rows

The mobile editor still lifts `.mp-queue-meta` / `.mp-queue-actions` with
`display: contents`.

- **Current row:** chips on line one (full width, single-line scroll), all
  actions on line two.
- **Non-current rows:** a two-row grid —
  `"grip chips ."` / `"play chips remove"`. `grip` sits above `play` in the
  left indent; `remove` rides the lower line on the right. The chip strip
  spans both rows. (The ▴/▾ reorder buttons were retired in ADR-213.)

`_renderQueuePanel` splits a non-current row's chip fragment in half into two
`.mp-queue-chip-row` spans. Base CSS keeps `.mp-queue-chip-row { display:
contents }`, so desktop and the current row still render one scrolling strip;
at ≤768px each row is a single-line `overflow-x: scroll` scroller, letting
both rows show chips instead of leaving line two as an empty tools row.

## Consequences

- Desktop editor box width equals the central view column at every desktop
  viewport, never overlapping either sidebar.
- Non-current phone rows keep their compact two-line height while surfacing
  chips on both lines; grip and play mark the two lines in the indentation.
- Row reordering is drag-only after ADR-213 retired the ▴/▾ buttons.
