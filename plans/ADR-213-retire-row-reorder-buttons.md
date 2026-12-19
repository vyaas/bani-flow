# ADR-213 — Retire the per-row ▴/▾ reorder buttons

**Status**: Accepted (user directive)
**Date**: 2026-12-20
**Author**: pi (`player` skill)
**Depends on**: ADR-195 (draggable editor rows), ADR-212 (non-current mobile
rows).
**Supersedes**: the ▴/▾ keyboard/touch reorder path in ADR-195.

---

## Decision

The Playlist Editor row's `.mp-queue-reorder` up/down button pair is removed
from `_renderQueuePanel` and its CSS is retired. Dragging the row (`.mp-queue-grip`
plus the row's native HTML5 drag-and-drop → `MediaQueue.move`) is the sole
reorder affordance.

The mobile non-current grid drops its `reorder` column, becoming
`"grip chips ."` / `"play chips remove"` with three columns
(`auto minmax(0, 1fr) auto`), which gives chip rows slightly more width on
phones.

## Consequences

- Rows are cleaner and the mobile right gutter is narrower.
- Touch reordering relies on drag support; the current-row and desktop rows
  keep identical icon contracts otherwise.
