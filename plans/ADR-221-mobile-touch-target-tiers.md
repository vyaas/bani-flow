# ADR-221 — Mobile touch-target tiers (fat-finger pass)

**Status**: Accepted (user directive 2026-12-21: option A, search-row
background keeps playing, Stop becomes a long-press on Pause)
**Date**: 2026-12-21
**Author**: pi (`bani-coder` + `bani-player` / `bani-search` /
`bani-flow-panel` / `bani-musician-panel` / `bani-graph-view`)
**Amends**: ADR-179/181 (row action column sizes on mobile), ADR-188 (Stop
button on mobile), ADR-205 (compact search rows on mobile), ADR-032 (mobile
44px floor — kept, but no longer the only mechanism).
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/templates/media_player.js`, `carnatic/render/UIMAP.md`,
`carnatic/tests/test_mobile_touch_targets.py`.

---

## Context

A Playwright audit of the rendered `graph.html` at 390×844 and 360×780
measured *effective* hit regions (`elementFromPoint` sampled on a 2px grid, so
`::after` extensions and occlusion are accounted for). Findings:

- Every playable panel row was a 28px pitch on both axes: ▶ 26×28 and + 34×28
  effective, abutting each other and (≈0–1px) the chips. The `::after { inset:
  -9px/-10px }` extensions documented as "44px" cannot exceed the pitch — the
  overlap is won by whichever neighbour paints later.
- The mobile floor `button { min-height: 44px }` carries 23 `:not()`
  exclusions covering exactly the compact controls; chips (spans) were never
  covered.
- Search results: ▶/+ 28×26 at a 27px pitch.
- Playlist Bar: Prev/Next 26 wide, Stop 28 wide and 1.8px from Next.
- Playlist Editor: ✕ Remove 16×44, operators 20×44, Pause and Stop abutting.
- Panel header: lineage popup touching the external (new-tab) link.
- Graph toolbar buttons 24px tall at 1.5–2px gaps; header palette squeezed to
  20×24 by the help button's extension.
- Section ▶ and concert ▶ ("Play from here") replace the queue with no Undo;
  queue Remove has no Undo.

## Decision

### D1 — Two tiers and one gutter (mobile, ≤768px)

| Token | Value | Applies to |
|---|---|---|
| `--tap-min` | 44px | **Tier A** — playback-changing, destructive or leave-the-app controls: row/section ▶ and +, search ▶/+, Playlist Bar buttons, Playlist Editor row actions, the panel-header external link. |
| `--tap-min-b` | 36px | **Tier B** — benign chrome: header search/history/palette/help, lineage popup, graph toolbar. Effective boxes must not overlap. |
| `--tap-gutter` | 8px | Inert space between a chip strip and its action column, between a filter field and its ▶, and before queue Remove. |

Effective (measured) sizes are the contract, not layout boxes.

### D2 — Option A for rows (panels, wheel rec panel, search results)

On mobile `--row-act-size` = `--tap-min` and `--row-act-gap` = 0: ▶ and + are
two abutting 44×44 cells (centre distance 44px), so a playable row's pitch is
44px. Chips keep their 20–24px visual height; the row padding, not the chip,
absorbs the extra height. The `::after` extensions are reset to `inset: 0`
(the box is the target). The action column is preceded by the
`--tap-gutter`. Rows without actions keep `--row-height` (28px).

Accepted cost: playable lists grow ≈57% in length (9 rows: 252 → 396px); the
chip strip loses ≈40px of width (it already scrolls sideways).

### D3 — Search rows keep play-on-background

`.track-result` background still plays (ADR-184 unchanged, user decision). The
gutter between the chip strip and ▶ therefore resolves to play, as before; the
44px cells reduce how often a + tap falls short.

### D4 — Stop is a long-press on Pause (mobile)

`#pb-stop` and the editor's `.mp-queue-stop` are hidden on mobile. A
touch/pen press held ≥550ms (moving <10px) on `#pb-play` or the current row's
`.mp-queue-play` stops playback (`_pbStopCurrent`), vibrates briefly where
supported and toasts "Stopped"; the click that follows the long-press is
swallowed so it cannot restart playback. Mouse presses are ignored, and desktop
keeps its Stop buttons. The buttons' labels name the gesture
("… · hold to stop").

### D5 — Undo for queue replacement and removal

`window.startMediaQueue` snapshots a non-empty queue before replacing it and
offers "Queue replaced · Undo" (`MediaQueue.restore`, ADR-206 D10). Editor
Remove offers "Removed · Undo"; when the removal emptied the queue, Undo
restarts it from the snapshot (playback position is not restored).

### D6 — Playlist Bar and Editor geometry

Bar buttons are `min(--tap-min, (100vw − 32px) / 8)` wide and 44px tall with
no gap, so the eight remaining controls fit a 360px phone (≈41px each) and
reach 44px at ≥384px. The Editor's row actions are 44×44 with no gap; Remove
sits after the gutter.

## Consequences

- The mobile floor's exclusion list stays (to limit blast radius); each
  excluded class in scope now has an explicit tier rule.
- `carnatic/tests/test_mobile_touch_targets.py` pins the CSS/JS contract
  statically and, when a Chromium and the Cytoscape CDN are reachable, measures
  effective hit sizes in the trail, musician, search, bar and editor states.
- Out of scope (low cost of error, recoverable): WDP raga list (26px rows),
  wheel mela nodes and graph canvas labels (pinch-zoom and the 44px nav rail
  mitigate).
