# ADR-218 — Parent-concert disclosure rides its own compact sub-row

**Status**: Accepted (user directive)
**Date**: 2026-12-20
**Author**: pi (`player` skill)
**Depends on**: ADR-195 (Playlist Editor modal rows), ADR-196 (two-line row
ceiling), ADR-212 (mobile non-current chip rows), ADR-215 (parent-concert
disclosure).

---

## Context

ADR-215 mounted the `.mp-concert-toggle` (the parent-concert listing chip)
inside `.mp-queue-meta`, alongside the drag grip and the identity chip strip.
On the mobile playing row that put the concert chip on line 2 next to the
right-justified action buttons, squeezing the intended two-line playing row
(chips on line 1, grip + actions on line 2) and taking width from the tools.
On desktop the chip sat inside the single meta line, competing with the chips
for horizontal room.

## Decision

The parent-concert chip is relocated out of the meta group into a dedicated
`.mp-queue-concert` row element — a direct child of `.mp-queue-item` placed
after the actions group and before an expanded `.mp-concert-tree`.

- **Desktop:** `.mp-queue-concert` is a full-width flex line (`flex: 0 0 100%`)
  below the metadata + actions line, indented to align under the chip strip
  past the drag grip.
- **Mobile current row:** `.mp-queue-concert` takes `order: -1` with
  `flex: 0 0 100%`, so the row reads chips → concert chip → grip/actions. The
  old `margin-left: auto` placement left of the actions (and the
  `:has(.mp-concert-toggle) .mp-queue-play { margin-left: 0 }` override) is
  retired; the play button keeps its line-2 auto spacer.
- **Mobile non-playing rows:** the concert grid cell moves from the tools line
  into a third `concert` grid row beneath the two chip rows; the expanded tree
  moves to grid row 4.
- **De-emphasis:** `.mp-concert-toggle` is quieter than the identity chips:
  `var(--fg-muted)` text, reduced font size
  (`calc(var(--chip-size-secondary) * 0.9)`), `font-weight: 500`, tighter
  padding (`1px 5px`) and gap, while keeping the shared border, radius, caret
  and hover/expanded accent states. It is still excluded from the mobile 44px
  touch floor and carries the off-layout hit expansion on phones.

## Consequences

- The playing row keeps its two-line identity + tools layout even for concert
  tracks; the concert chip adds a compact third line instead of disrupting it.
- Desktop rows likewise read chips/actions on line 1 and the concert chip as a
  smaller item below the main chip row.
- No data/schema changes; a row without a parent concert renders unchanged.
