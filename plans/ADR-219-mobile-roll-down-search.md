# ADR-219 — Mobile roll-down grand search

**Status**: Superseded by ADR-223 (was Accepted, user directive 2026-12-20)
**Date**: 2026-12-20
**Author**: pi (`bani-search` skill)
**Depends on**: ADR-184 (grand track search), ADR-190 (shared search-field
shell), ADR-200 (mobile chrome line).
**Amends**: ADR-200's mobile chrome line — the 52 + search-height + 8 line now
applies only while the search drawer is open; closed, the chrome line is the
52px header band.
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/templates/search.js`, `carnatic/render/UIMAP.md` §5 / §6.4,
`test_grand_search_editor.py`, `test_mobile_surface_layout.py`,
`test_ui_surface_map_drift.py`, `js/search_behaviour.js`.

---

## Context

On mobile `#search-bar` occupied a permanent 32px band below the header
(`top: 52px`), and `--chrome-top` reserved `52 + 32 + 8` (≈92px) for the
Playlist Bar and both drawers. The row was always visible even though search is
an occasional gesture on a phone, and the header had no search affordance of
its own.

## Decision

### D1 — Collapsed by default; header magnifier toggles it

`#search-toggle` (`.search-toggle-btn`, the shared `#icon-search` sprite) joins
`#app-title-float` in the header as the last compact control. It is hidden on
desktop (where the inline search bar stays permanent). The mobile right cluster
tightens its gaps/box sizes (and keeps 44px off-layout hit areas; view-selector
padding compresses below 361px) so this last control fits a 360px phone without
colliding with the view selector. On mobile the search bar
is a roll-down drawer: translated above the viewport + `visibility: hidden` at
rest, and `body.search-open` slides it to `translateY(0)` with the same ~0.22s
ease the drawers use. The toggle sets `aria-expanded` and focuses the input on
open, recalling any preserved query through `_reopen`.

### D2 — Commits retract the bar

Every commit gesture that dismissed the result overlay also collapses the
drawer (`_dismiss` → `_closeBar`): play, enqueue, chip follow-through, Escape,
and outside press. The outside-press listener ignores `#search-toggle` so its
mousedown cannot collapse the bar immediately before the toggle click reopens
it. The query is preserved on dismissal as in ADR-184; play still clears it.

### D3 — The closed chrome line is the header band

Mobile `--chrome-top` defaults to `52px` (the header band). While
`body.search-open` is set it returns to ADR-200's
`calc(52px + var(--search-height) + 8px)`, so the Playlist Bar and drawers ride
below the open field instead of being occluded by it. Opening/closing also
requests `refitViewWindow()` so the canvas/wheel re-fit the re-inset view. The
bar's fixed slot, `.search-field` shell, dropdown, row contract and desktop
header-cell behaviour are unchanged.

## Consequences

- The mobile search row is reclaimed at rest; the header carries the entry
  point instead.
- Opening search temporarily pushes the chrome line down; closing restores the
  reclaimed row and the query-results contract.
- Desktop is unchanged: the search bar remains the centre cell of `#app-header`
  and `#search-toggle` is not displayed.
