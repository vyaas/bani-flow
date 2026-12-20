# ADR-211 — Playlist editor breathing room & Plyr overlay refinements

**Status**: Accepted (user directive)
**Date**: 2026-12-20
**Author**: pi (`player` skill)
**Depends on**: ADR-175 (Playlist Bar volume), ADR-195 (modal Playlist Editor),
ADR-196 (two-line queue rows), ADR-209 (split top chrome / Plyr overlay).
**Supersedes**: ADR-196's mobile current-row clause (`.mp-queue-current
.mp-queue-meta { flex-basis: 100% }`), the editor-row volume slider, and
ADR-209 D3's fullscreen-top-right/settings-bottom-right arrangement.
**Scope**: `carnatic/render/templates/base.html`,
`carnatic/render/templates/media_player.js`, `carnatic/render/UIMAP.md` §5,
`test_playlist_bar_layout.py`, `test_fixed_dock_player.py`.

---

## Decision

### D1 — The desktop Playlist Editor modal widens for the chip strip

The shared `#help-dialog` stays `min(600px, 94vw)` for help/category cards, but
`#help-dialog:has(.playlist-editor)` widens to `min(1200px, 94vw)` (max-height
86vh) while the Playlist Editor is hosted. Desktop has the real estate to show
the full identity strip (musician · raga · composition · composer) on the
existing single-line chip rail (ADR-196) without scrolling. On a phone the
dialog remains 94vw.

### D2 — Volume lives on the Playlist Bar only

The per-row `.mp-queue-vol` slider is removed from `_renderQueuePanel` and its
CSS is retired. The Playlist Bar's `#pb-volume` is the sole in-app volume
control; `_syncVolumeControls` mirrors the persisted `_volumeLevel` on that
slider alone. (Mobile still hides `#pb-volume` at phone width; volume is
directly controllable in the Plyr video overlay.)

### D3 — Mobile editor rows give the chips the whole first line

At ≤768px the desktop row groups (`.mp-queue-meta`, `.mp-queue-actions`) lift
with `display: contents`; `#hd-body .playlist-editor .mp-queue-chips` takes
`order: -1; flex: 0 0 100%` so chips span the full card width. The grip, the
flat `.mp-queue-reorder` pair, and all action buttons flow together on a
second tools line, with `.mp-queue-remove { margin-left: auto }`. This wins
back the horizontal room previously lost to the grip/reorder column and keeps
every row at the same two-line pitch.

### D4 — Plyr overlay: settings top-right, fullscreen bottom-right, taller volume

`[data-plyr="fullscreen"]` moves from top-right to the bottom-right corner;
`.plyr__menu` (settings) takes its top-right slot with the dark translucent
pill background. The bottom-right `.plyr__volume` stack stays at `bottom: 44px`
above fullscreen, and the vertical slider grows: 140px desktop (190px group),
100px ≤768px (146px group), 76px ≤360px (120px group). The bottom-up fill
gradient is unchanged.

**Amended by ADR-220**: `.plyr__menu` (settings) has since moved from the
top-right slot to the bottom-left, just above `[data-plyr="play"]`, so the
right vertical rail belongs to the volume group alone. The bottom-right
fullscreen corner and the taller volume stack are unchanged.

## Consequences

- Rows no longer consume volume real estate; the Playlist Bar is the single
  desktop volume surface.
- Phone rows show more identity chips immediately, with reorder/actions in a
  predictable second line.
- The Plyr volume slider has ~1.5× more vertical travel on desktop and phone,
  and the settings/fullscreen corners now match the expected hierarchy.
