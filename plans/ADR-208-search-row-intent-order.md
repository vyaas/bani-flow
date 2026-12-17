# ADR-208 — Grand-search rows order chips by query intent and always show the composer

**Status**: Accepted (user directive 2026-12-17)
**Date**: 2026-12-17
**Author**: pi (`search` skill)
**Depends on**: ADR-184 (grand track search index, matching, row contract,
ephemeral overlay), ADR-190 (unified search field), ADR-198 (panel searches
retired), ADR-205 (compact search rows and lazy scrollbar), ADR-206 (D5 —
`TrackIndex` is radio's only catalogue).
**Scope**: `carnatic/render/templates/search.js`, `base.html` only if a
scoped alignment rule proves necessary, `carnatic/render/UIMAP.md` §5,
`carnatic/tests/js/search_behaviour.js` (new) plus its pytest wrapper,
`test_grand_search_editor.py`, `test_ui_surface_map_drift.py`.

---

## Context

Every grand-search result row renders the shared queue chip strip
(`_buildQueueRowChips` → `_buildSubjectChips`), which emits chips in a fixed
order: **lead musician → raga → composition**. Two problems make the row hard
to scan as a query-aware search result:

1. **The order ignores what the user typed.** Typing `TM Krishna` leads with
   the right entity by accident, but typing `Surutti` still leads with the
   artist, and `Janani Ninnuvina` still leads with the artist. The chip that
   answers the query is buried in the middle or at the end.
2. **The composer chip is absent.** `_buildSubjectChips` has no composer
   branch, and the queue item's `meta` does not carry a composer id even
   though the frozen `TrackIndex` facets already do
   (`facets.composerId`). A search for `Tyagaraja` therefore returns rows that
   never visibly name Tyagaraja as the composer.

The search index currently flattens every searchable string — musician
labels/ids, raga name/id/aliases, composition title/id, composer, recording
title, venue, date, tala — into one `words`/`phrases` surface. Matching
therefore has no field provenance to drive an order, and `_render` has no
choice but to call the shared fixed-order chip builder.

## Decision

### D1 — Role-scoped match surfaces, additive to the existing match surface

`search.js` computes four additional role-scoped surfaces — `musician`,
`raga`, `composition`, `composer` — alongside the existing flat
`words`/`phrases`, in **both** `_entryFromPerf` and `_entryFromTrack`:

- **musician**: host/lead/all performer ids and labels, unmatched names.
- **raga**: raga name, id, aliases.
- **composition**: composition title and id, plus performance `display_title` /
  track `label` **only when a `composition_id` is present** (so
  `"Surutti — Alapana"` is not treated as a composition match).
- **composer**: composer id, resolved label, and the `composers` lookup name.

The flat surface keeps every existing searchable field and the matching rules
(AND-ed word-prefix, dots-fused initials, whole-name narrowing, de-dupe, sort,
80-result cap) are unchanged. Role surfaces are stored **outside** the public
`TrackIndex` entry shape (for example a `WeakMap` keyed by entry) so entries
keep the same `words`, `phrases`, `sort*`, `item`, and frozen `facets` contract
and radio determinism is untouched.

### D2 — Query intent chooses one chip order per render

`search.js` classifies the query against the matched entries' role surfaces
and computes one order for the whole render (not per row). Match quality is
ranked **exact phrase > phrase prefix > token prefix**; the role with the
strongest aggregate signals the intent. The intent templates are:

| Intent | Chip order |
|---|---|
| musician | musician → raga → composition → composer |
| raga | raga → composition → composer → musician |
| composition | composition → raga → composer → musician |
| composer | composer → composition → raga → musician |
| none of the four (venue, date, tala, recording title, …) | musician → raga → composition → composer |

For a multi-entity query (`surutti tyagaraja`), a non-primary role is promoted
ahead of the remaining roles only when it explains a query token the primary
role does not cover (ordered by match score, ties by first query-token
occurrence); the rest follow the primary role's template. Incidental token
matches inside another role (e.g. a composition containing `krishna` for the
query `TM Krishna`) do not displace the primary template.

### D3 — Search rows build their chips in that order and include the composer

`_render` stops calling the shared fixed-order `_buildQueueRowChips` and uses
a search-local chip builder that emits only the roles present on the row, in
the resolved order, reusing the existing chip factories and classes:

- musician → `_buildMusicianChipForFooter`
- raga → `_buildSubjectChips` with `raga_ids`
- composition → `_buildSubjectChips` with `composition_ids`
- composer → `buildComposerChip(compositionId, composerId)` using
  `entry.facets.composerId`, with a fallback `.composer-chip` built from the
  resolved composer label if `buildComposerChip` (which looks the composer up
  in `composers`) returns null.

The composer chip is shown whenever a composer id resolves, even when the row
has no `composition_id` (for example a performance carrying only
`composer_id`). The `.yt-label-chip` fallback survives for rows with no
composition and no role chips.

The shared `_buildQueueRowChips` helper is **not** changed: queue rows,
Playlist Bar and now-playing placards keep their existing order and no
composer chip. The existing click-stop selector lists in `search.js` already
name `.composer-chip`, so row-click suppression and capture-phase dismissal
work without new interaction rules.

### D4 — Row identity and interaction contracts stay intact

`_items` remains the array of queue items consumed by keyboard `Enter`; the
matched entries travel alongside it only for rendering. Each row stays a
`.track-result` with `.track-result-chips` + play + enqueue, the ADR-205
compact single line is preserved, and `TrackIndex` order/keys/facets are
unchanged. The musician chip continues to display the lead performer even when
the query matched an accompanist; ordering changes placement, not chip
identity.

## Consequences

- A musician query leads with the artist, a raga query with the raga, a
  composition query with the composition, and a composer query with the
  composer; the remaining chips follow the musical chain.
- The composer is visible on every result row that has one, making
  `Tyagaraja` legible as a search target rather than an invisible index field.
- Rows gain a fourth chip in the common case; horizontal scrolling already
  owns overflow and the ADR-205 lazy scrollbar is unaffected.
- Queue/player/playlist rows are unchanged; radio consumes the identical
  `TrackIndex` entries and needs no changes.
- New coverage pairs the matching-intent classification, composer chip
  presence/absence, role-surface completeness in both entry builders, and the
  unchanged `TrackIndex` contract.
