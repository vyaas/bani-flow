# ADR-214 — Mobile playlist row action alignment

**Status**: Accepted (user directive)
**Date**: 2026-12-20
**Author**: pi (`player` skill)
**Depends on**: ADR-212 (mobile non-current chip rows), ADR-213 (reorder
buttons retired).
**Supersedes**: ADR-212 D2's left-indent play placement.

---

## Decision

- **Non-playing mobile rows:** the two-row grid becomes
  `"grip chips . ."` / `". chips play remove"` — the grip stays in the left
  indent, the two chip rows still span both lines, and the play button moves
  right-justified immediately to the left of remove.
- **Currently playing mobile row:** the grip stays at the left edge and the
  action buttons are right-justified. With `.mp-queue-meta` /
  `.mp-queue-actions` lifted by `display: contents`,
  `.mp-queue-current .mp-queue-play { margin-left: auto }` creates the spacer
  and `.mp-queue-current .mp-queue-remove { margin-left: 0 }` keeps the whole
  action group flush right.

## Consequences

- Row controls read consistently: grip left, destructive/transport actions
  clustered right; chips keep both rows on non-playing items.
