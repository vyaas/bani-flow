# ADR-223 — Search-first header

**Status**: Accepted (user directive 2026-12-22; option A of
`plans/sketches/mobile-header-sketches.html`)
**Date**: 2026-12-22
**Author**: pi (`bani-search` skill)
**Depends on**: ADR-184 (grand search), ADR-190 (search shell), ADR-201
(unified history), ADR-217 (desktop app shell), ADR-221 (touch tiers).
**Supersedes**: ADR-219 (mobile roll-down search and `#search-toggle`).
**Amends**: ADR-075 (mobile drawers no longer cover the header), ADR-200
(mobile chrome line), ADR-201 D2 (mobile placement of the history pair).
**Scope**: `base.html`, `search.js`, `graph_view.js`, `mobile.js`, UIMAP §5 /
§6.4, header tests. No schema or data change.

---

## Context

Measured on a 390px phone, the header worked against its own priorities:

- Search, the entry point to the whole archive, was a 12px glyph in the muted
  ink: the smallest mark in the row. The active view tab was the largest item
  and the only gold one.
- Back and Forward said nothing about where they lead. Tapping Back opened a
  drawer that covered the header, so a second step needed the drawer closed.
- The info ring (20px) nearly matched the palette dial (21.3px) but sat 2px
  lower with a hairline stroke, so it read as smaller.
- Seven controls sat on four different vertical centres.

## Decision

### D1 — Search is a permanent, gold-capped field on every viewport

`#search-bar` carries an accent frame and a solid accent cap holding the
magnifier, inked with `--on-comp`. Solid accent fill in the header belongs to
search alone. On phones the field sits in the header row; `#search-toggle` and the
roll-down are retired.

### D2 — Focusing search fills the header row (mobile)

Focus sets `body.search-open`: the view selector, palette and info hide, the
field takes the row, and `#search-close` appears. Results open under the
header. `--chrome-top` does not change, so nothing behind the search moves.
Closing clears the query, like Escape; pressing elsewhere keeps it. The input
is 16px on phones because iOS Safari zooms the page for smaller inputs.

### D3 — History is a named strip (mobile)

The pair keeps its ids and place in the DOM but is drawn as a 36px strip under
the header, only while `body.has-history` is set. Each pill names its
destination ("‹ Kapi"). A side with nowhere to go is not drawn. On desktop the
pair stays as two icon buttons and the destination is in the tooltip.

### D4 — The header stays above open drawers (mobile)

`#app-header` is a real fixed bar at z 221 (drawers 220, tab bar 230). Drawers
start at `--chrome-top`: 52px, or 88px with a history. This costs panels that
height and keeps search and history reachable. Tapping a view button closes an
open drawer so the chosen view is visible.

### D5 — One optical size and one centre line

Palette dial and info are both 24px outside with a 1.6px `--fg-sub` ring. On
phones every header control centres on 26px.

## Consequences

- The first visit keeps the 52px header. The canvas moves down 36px once, when
  the first history entry appears.
- At rest a phone field only has room for "Search"; the longer prompt appears
  when it opens.

## Alternatives considered

- **Address bar** (history beside a field naming the current subject, views as
  tabs below) — rejected: 36px more header at all times.
- **Same parts, restyled** — rejected: the most crowded row, and the arrows
  still do not say where they lead.
