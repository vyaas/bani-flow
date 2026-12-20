# ADR-217 — Desktop app shell: one header row, one footer row

**Status**: Accepted (user directive 2026-12-20: "commit together and push")
**Date**: 2026-12-20
**Author**: pi (`bani-coder` skill, with player / radio / search surfaces)
**Depends on**: ADR-129 (floating chrome), ADR-175 / ADR-185 / ADR-195 (Playlist
Bar), ADR-176 (view window + non-overlap contract), ADR-183 (docked player),
ADR-184 (grand search slot), ADR-203 (frozen desktop bays), ADR-206 (radio),
ADR-209 (split play bar / info rail), ADR-216 (palette dial).
**Supersedes (desktop only)**: ADR-129 D1/D2 floating clusters and floating patch
button; ADR-184's "search in the top slot, editor bar below it"; ADR-209 D1's
top play bar → video → info rail stack; ADR-176's dynamic *top* wall; ADR-206's
in-canvas radio pill. Mobile (≤ 768px) is unchanged.
**Sketch**: `plans/sketches/palette-theme-sketches.html`, preview A (top row,
two wings + framed view, full-width bottom bar).
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/templates/media_player.js`, `carnatic/render/UIMAP.md`
§5 / §6.4, layout tests.

---

## Context

The desktop chrome is a set of independently `position: fixed` clusters:
the view selector (top-left), the grand search (`top: 12px`), the history /
palette / ⓘ cluster (top-right), the Playlist Bar (`top: 56px`), the
now-playing rail (placed by JS under the docked video), the radio pill (inside
the canvas, bottom-left) and the patch button (floating bottom-centre).

Measured at 1600×900 before this change (house palette, 4-item queue):

| Surface | top–bottom (px) |
|---|---|
| view selector | 10–37 |
| search | 12–44 |
| ← / → / ⓘ | 10–42 |
| sidebars | 56–900 |
| Playlist Bar | 56–87 |
| docked video | 95–586 |
| now-playing rail | 594–624 |
| canvas frame | 634–900 |
| radio pill | 747–783 (over the canvas) |
| patch button | 784–824 (over the canvas) |

Two costs follow. (1) The top row does not read as a row: three heights
(27 / 32 / 32 px) and a 56 px chrome band whose lower 12 px is empty above both
panels. (2) A queue inserts two more bands (bar, info rail) and a video into the
*central column only*, so the central frame's top edge drops below the panel
tops and the three columns no longer share a top line. The radio pill and patch
button overlay the view.

## Decision

### D1 — Header: one in-flow row, three cells aligned to the bays

`<header id="app-header">` wraps `#view-selector-float`, `#search-bar` and
`#app-title-float`. On desktop it is an in-flow grid row of height
`--shell-row-h` (`--search-height` + 16 px) using the same column template as
`#main` (`--left-panel-width | 1fr | --right-panel-width`): view selector in the
left cell, search spanning the centre cell (flush with the view frame's edges),
history / palette / ⓘ right-aligned in the right cell. Every control is
`--search-height` tall. The header carries the panel surface and a bottom
hairline.

### D2 — Footer: one in-flow row, same three cells

`<footer id="app-footer">` wraps `#radio-strip`, `#playlist-bar` and
`#bundle-download-btn`. On desktop it is an in-flow grid row of the same height
and column template: radio pill (left cell), Playlist Bar (centre cell, exactly
the view frame's width), patch button (right cell). The footer row has a fixed
height whether or not the queue is empty (the bar stays ADR-185-ephemeral inside
it), so queueing a track never moves a column edge.

The now-playing rail (`#pb-now-playing`) is inline in the Playlist Bar again —
the single flexible child between transport and operators. ADR-209's separate
info row is mobile-only.

Radio on: `#radio-strip` is `display: contents` in the footer, so the pill and
the station body are separate grid items. The body takes a full-width row above
the footer row and the footer's top hairline turns accent (the strip's former
accent frame). The reach menu opens upward from the footer.

### D3 — The docked video sits above the footer; the view's bottom wall rises

`_dockPlayer` (desktop) places the content video at the bottom of the centre
column, directly above the Playlist Bar, width-matched to it as before.
`_syncViewTopInset` publishes `--view-bottom-inset` (video height + 8 px gap, 0
when hidden or idle) and `#canvas-wrap` takes it as `margin-bottom`. The view's
top wall is now fixed at the header; `--playlist-ui-bottom` stays a mobile-only
variable. ADR-176 (no app surface overlaps another) holds by construction.

### D4 — Columns share both walls

Both sidebars and the view frame run from the header's bottom edge to the
footer's top edge (`margin-top: 0`). `#main` is `flex: 1; min-height: 0` between
the two in-flow rows, so a radio row in the footer shrinks all three bays
equally.

### D5 — Mobile is untouched

`#app-header` / `#app-footer` are `display: contents` below 769 px, so their
children keep their existing fixed positioning, z-order and JS placement
(ADR-200 / ADR-207 / ADR-209).

## Consequences

- One header line and one footer line; three columns with common top and bottom
  edges in every queue / video / radio state.
- The radio pill and patch button no longer cover the view.
- Toasts / patch notice on desktop clear the published footer height
  (`--app-footer-h`).
- Docking the video at the bottom moves it next to the transport that controls
  it; the view loses the same height it lost before, now from the bottom.
- Tests that pinned the old fixed `top:` geometry on desktop are rewritten;
  mobile assertions are unchanged.

## Open

- Video height is still the full 16:9 of the centre column (unchanged from
  ADR-183). A cap relative to `#main` height is a separate decision.
- Mobile shell (header/footer equivalent) is the next round.
