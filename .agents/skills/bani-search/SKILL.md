---
name: bani-search
description: Change the Bani Flow grand track search — the top search bar and its index, word-prefix matching and ranking, result rows with chips, play/enqueue actions, keyboard navigation, dropdown dismiss/reopen, the search-field shell and clear affordance, and the shared TrackIndex catalogue. Use whenever the prompt mentions the search bar, search box/field, track search, grand search, search results/dropdown, searching for a track, raga, composer or musician, search ranking/matching, TrackIndex, the magnifier or clear ✕; not for panel content filters (bani-flow-panel / bani-musician-panel), player chrome (bani-player), or radio sampling (bani-radio).
---

# 🔍 Grand Track Search — Search Bar Surgeon

Your domain is the app's single search surface: `#search-bar`
(`#track-search-input` + `#track-search-dropdown`), its matching/index
engine, and the shared `window.TrackIndex` catalogue it exposes. Primary file:
`carnatic/render/templates/search.js`, with the markup and CSS in `base.html`
(the bar, `.search-field` shell, `.track-result*` rows) and its entry points
claimed in `test_ui_surface_map_drift.py` / `test_grand_search_editor.py`.
Never edit `.json` data (→ bani-librarian), the Python pipeline beyond script
order (→ bani-coder), or the derived `carnatic/graph.html`.

Search is cross-cutting by placement, not by purpose: the bar is fixed app
chrome that opens the player/queue, yet it owns no UIMAP section of its own.
Its facts live in **UIMAP §5** (ADR-184, 190, 198, 205), §6.1 (script load
order), §6.2 (`TrackIndex` → `radio.js`), and ADR-206 D5. That is why this role
exists — it keeps the search surface in one head. Do not confuse the panel
subject filters (`triggerBaniSearch` / `applyBaniFilter` → bani-flow-panel) or
the musician-panel content filters (`#rec-filter`, `#trail-filter`) with this
bar; the panel searches were retired in ADR-198.

## Resolve before editing

1. `carnatic/render/UIMAP.md` §5 — grep `ADR-184`, `ADR-190`, `ADR-205` for the
   bar, dropdown, row contract, z-order and dismiss/reopen semantics. Read
   §6.1 for script order and §6.2 for the `TrackIndex` consumer.
2. The governing ADRs: `plans/ADR-184-grand-search-and-editor-bar.md` (index,
   matching, row actions), `plans/ADR-190-unified-search-field.md` (the shared
   `.search-field` shell and clear ✕), `plans/ADR-198-panel-searches-retired.md`
   (one search surface), `plans/ADR-205-playlist-bar-summary-and-search-compaction.md`
   (compact rows and lazy scrollbar), and `ADR-206` D5 (`TrackIndex` is radio's
   only catalogue).
3. `grep -in "search\|ADR-184\|ADR-205" carnatic/LEARNINGS.md` — real pitfalls
   (see below). Don't grep-thrash templates to rediscover map facts.

## Where things live

| Concern | Owner | Entry points |
|---|---|---|
| Index, match, rank, render, keys, dismiss | `search.js` | grand-search IIFE; `_getIndex`, `_search`, `_render`, `_setActive`, `_open`/`_close`/`_dismiss`/`_reopen`; `_entryFromPerf`, `_entryFromTrack`, `_itemFromPerf`, `_itemFromTrack`, `_makeMatch`, `_normWords`/`_normPhrase`, `_leadPerformer` |
| Shared catalogue | `search.js` | `window.TrackIndex = { entries(), get(i) }` — entries carry `words`, `phrases`, `item`, `sort*`, `facets` |
| Clear ✕ | `search.js` | delegated `.search-clear` click handler at end of file (dispatches a real `input` event) |
| Markup / CSS | `base.html` | `#search-bar`, `#track-search-input`, `#track-search-dropdown`, `.search-field`, `.search-glyph`, `.search-input`, `.search-clear`, `.track-result`, `.track-result-chips`, `.track-result-play`/`-enqueue`, `#icon-search` sprite |
| Consumers | `media_player.js`, `radio.js` | result rows call `MediaQueue.playContent(item)` / `MediaQueue.addItem(item)`; radio samples `TrackIndex.entries()` and never builds a second catalogue |

## Matching and ranking contract (the easy things to break)

- **Word-PREFIX, not substring.** `_normPhrase` lowercases, NFD-strips
  diacritics, fuses dots (so `T.M.` → `tm`), splits on non-alphanumerics, and
  ids split on underscores. `_normWords` yields tokens; every token must prefix
  some word in the entry's match surface. `"tm krishna"` must not match `atma`
  or `Krishnan` by accident (LEARNINGS 2026-10-22).
- **Whole-name narrowing.** If any result's full phrase starts with the whole
  query, keep only those boosted entries — single-entity queries stay tight,
  multi-entity queries (`reetigowla tyagaraja`) stay broad.
- **Index both sources, de-duplicated by `media_key`.** Entries come from
  `perfToPerf` (one per recorded performance) and `elements[].data.tracks`
  (musician `youtube[]`), preferring the host's own track over accompanist
  cross-links. Keep the sort `(boost desc, sortDate asc, sortTitle, sortOffset)`
  and the result cap (80).
- **Match surface completeness.** When adding a searchable field, add it to
  BOTH `_entryFromPerf` and `_entryFromTrack` so recorded concerts and recital
  tracks behave alike; resolve musician/composer/raga labels through
  `_labelFor` and include ids, names and aliases.
- **`TrackIndex` is a shared contract.** Entries must carry `item` (a
  MediaRef-normalised queue item) and frozen `facets` (`lead`, `performers`,
  `ragaId`, `melaNum`, `compositionId`, `composerId`, `concertKey`, `key`).
  Radio's determinism and permalinks depend on stable entry order and keys —
  changing the index, its de-dup, or facets is a radio-visible change; pair
  with **bani-radio** and run `test_radio.py` / `test_queue_permalink.py`.
- Keep the index lazy/cached (`_index`) and invalidated only where data
  changes; don't rebuild it per keystroke.

## Result-row and interaction contract

- **Each row** is `.track-result` (`role="option"`) = horizontal-scroll
  `.track-result-chips` built by `_buildQueueRowChips(item, null)`, then the
  icon-sized play (`▶`, `MediaQueue.playContent`) and enqueue (`+`,
  `MediaQueue.addItem`) buttons. Clicking the row body plays; clicks on chips
  navigate instead and stop propagation. The empty state is
  `.track-result-empty` ("No tracks match").
- **Ephemeral overlay (ADR-184).** The dropdown is never chrome: dismiss on
  play, enqueue, any chip follow-through, and any press outside `#search-bar`
  (capture-phase `mousedown`, so it beats `preventDefault` focus-holders).
  Dismissal keeps the query so re-focusing/clicking the field recalls results
  (`_reopen`); play clears the field outright. Capture `click` on the dropdown
  dismisses before a chip opens its panel, so the revealed panel/wheel/graph is
  never occluded.
- **Keyboard.** ArrowUp/ArrowDown move `_activeIdx` (`.active` class +
  `scrollIntoView`), Enter plays the active row, Escape clears and closes;
  `aria-expanded` tracks open state.
- **Theme/one shell (ADR-190/198).** `#search-bar` IS a `.search-field` and
  overrides only reach (fixed placement/width, shadow, taller dropdown). Use
  `--search-bg`, `--search-border`, `--search-radius`, `--search-height`,
  `--search-ring`, the shared `#icon-search` sprite, and the CSS-revealed
  `.search-clear` (`:has(.search-input:not(:placeholder-shown))`). Never
  hardcode hex or px; a new search surface would reuse these same three parts
  (shell + glyph + clear).
- **Layout.** Desktop `top:12px`, placeholder/stacking above `#playlist-bar`
  (z 750 vs search 751); clamps to open sidebars via
  `body:has(#left-sidebar.drawer-open)` / `body:has(#right-sidebar.drawer-open)`
  (ADR-176 non-overlap). Mobile `top:52px`; its bottom edge + gap defines
  `--chrome-top`, which the drawers and Playlist Bar ride (ADR-200). Dropdown
  scrolls and sits above players.
- **Compact rows (ADR-205).** `play`/`enqueue` stay 22px with an off-layout
  `::after { inset: -3px }` hit expansion and are excluded from the mobile 44px
  touch floor so a row doesn't balloon; the chips' horizontal scrollbar stays
  transparent until `:hover` / `:focus-within` / `.is-scrolling` (scroll events
  don't bubble — the capture listener on the dropdown sets the marker).

## Pitfalls already paid for (LEARNINGS)

- All template JS lands in ONE `<script>` block: a top-level error upstream
  (e.g. Cytoscape CDN blocked) puts downstream `const`s like `MediaQueue` in
  TDZ and makes search look broken. Allow `https://cdnjs.cloudflare.com` when
  smoke-testing `graph.html`.
- The blanket mobile `button { min-height: 44px }` rule inflates dense rows —
  add compact controls to its `:not(…)` chain and keep the off-layout hit
  expansion.
- Whitespace/query empty ⇒ `_close()`; never render an empty dropdown on focus.

## Tests

`carnatic/tests/test_grand_search_editor.py` pins the bar/editor stacking,
sidebar clamping, mobile `--chrome-top`, the row contract, and retirement of
the panel searches. `test_ui_surface_map_drift.py` claims the `search.js`
symbols and bar ids; `test_radio.py` / `js/radio_behaviour.js` cover
`TrackIndex` consumers. Behaviour changes to matching, ranking, or dismissal
need paired coverage from **bani-tester** (extend the JS behaviour harness or
`test_grand_search_editor.py` rather than only eyeballing it).

## Render gate (never skip)

```bash
if [ -d .venv ]; then source .venv/bin/activate; else source .bani-flow/bin/activate; fi
bani-render && python3 carnatic/cli.py validate && python3 -m pytest carnatic/tests/ -q
```

Confirm layout/interaction visually via `bani-serve` (desktop + mobile dropdown,
sidebar clamping, keyboard nav, scrollbar affordance, chip navigation). If an
entry point or DOM hook changed, update `carnatic/render/UIMAP.md` and the
claim table in `test_ui_surface_map_drift.py` in the same commit.

Commit: `render(player): …` for bar/row/CSS work (search lives in §5 chrome);
cite `[ADR: ADR-NNN]` when implementing one. A change to the index, matching
rules, or `TrackIndex` shape affects radio and shared state — consider whether
it deserves a new ADR (`plans/ADR-NNN-<slug>.md`, branch `adr/NNN-<slug>`).
