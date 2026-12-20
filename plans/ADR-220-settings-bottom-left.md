# ADR-220 — Plyr settings button docks bottom-left

**Status**: Accepted (user directive 2026-12-20)
**Date**: 2026-12-20
**Author**: pi (`bani-player` skill)
**Depends on**: ADR-209 (Plyr overlay controls), ADR-211 (Plyr volume/settings
arrangement).
**Amends**: ADR-211 D4 — the settings button no longer occupies the top-right
slot.
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/UIMAP.md` §5, `test_fixed_dock_player.py`.

---

## Context

ADR-211 D4 placed settings (`.plyr__menu`) at the top-right corner and
fullscreen at the bottom-right, with the mute + vertical volume stack above
fullscreen. That split the right vertical between the settings pill at the top
and the volume rail below it. The settings button has no affinities with the
right edge, whereas the volume group is the right rail's sole owner.

## Decision

### D1 — Settings docks bottom-left, just above play

`.mp-video-wrap.mp-has-plyr .plyr .plyr__controls .plyr__menu` is positioned
`left: 8px; bottom: 44px` — the same bottom offset as the volume stack, placing
it directly above `[data-plyr="play"]` with the pill background unchanged.
The right vertical now holds only `.plyr__volume` (mute + vertical slider) and
`[data-plyr="fullscreen"]` below it.

### D2 — Popup and tooltip anchor to the left edge

Plyr's `.plyr__menu__container` defaults to `right: -3px`, which would push the
menu off the left side of the frame from the new position. It is pinned to
`left: 0; right: auto` with its arrow at `left: 14px; right: auto`. The settings
tooltip is left-aligned (`left: 0; transform-origin: 0 100%`) so it does not
clip against the frame edge. The menu still opens upward (Plyr's default
`bottom: 100%`), which now has the whole frame above it.

## Consequences

- The right vertical is exclusively the volume rail plus fullscreen.
- Settings mirrors the play button's left alignment at the bottom-left.
- Applies to both desktop and mobile, since both share the Plyr overlay CSS.
