# ADR-206 — Radio mode: tune the wheel and the parampara into a queue

**Status**: Implemented — design choices confirmed by user 2026-11-29; built on
branch `adr/206-radio-mode` in phases P1–P7 (see *Implementation notes* below).
**Date**: 2026-11-29
**Author**: pi (`frontend-design` + `bani-wheel` + `bani-graph-view` brainstorm)
**Depends on**: ADR-023 (view selector), ADR-025 (bani ↔ wheel sync), ADR-055
(content-bearing set), ADR-068 (era/instrument dropdowns), ADR-078 (lecdems
indexed separately), ADR-126 (swara-ring decode colours), ADR-161 (toggle
primitive), ADR-164 (queue permalinks + provenance), ADR-169 (sruti seed at the
wheel hub), ADR-175 / ADR-185 (Playlist Bar, ephemeral when empty), ADR-176
(non-overlap contract + view refits), ADR-184 (grand track search index),
ADR-195 (Playlist Editor is a modal), ADR-200 (mobile chrome line), ADR-203
(frozen desktop bays + framed central view).
**Amends**: the da-ni cell light-up in `raga_wheel.js` (lights 12 melas instead of
2, matching what `applyBaniFilter('dani', …)` already selects).
**Scope**: new `carnatic/render/templates/radio.js`;
`carnatic/render/templates/search.js` (expose the track index);
`carnatic/render/templates/raga_wheel.js` (facet hooks, dial layer, needle,
da-ni light-up); `carnatic/render/templates/graph_view.js` (node/background
hooks, playing halo); `carnatic/render/templates/media_player.js`
(`MediaQueue.shuffle`, provenance tags, editor command row, queue-change hook);
`carnatic/render/templates/permalink.js` (`r` block);
`carnatic/render/templates/base.html` (markup + CSS); `carnatic/render/html_generator.py`
(script order); `carnatic/render/UIMAP.md` §3 / §4 / §5 / §6.1 / §6.2; new tests.
**Sketch**: `plans/sketches/radio-mode-sketches.html` — interactive mock on the
real library. Every number below was measured there or in the rendered
`graph.html` on 2026-11-29.
**Branch**: `adr/206-radio-mode`.

---

## Context

Today a queue is built one track at a time with `+` (trail rows, recording rows,
grand search, tracklist), or all at once from a section's play-all. Both assume
the listener already knows what they want. Nothing supports the opposite way of
listening: *hear something first, then get curious enough to look it up*.

The two views are already selection machines. Every wheel ring and every graph
node narrows the library. What's missing is a way to **turn a selection into
sound**: sample it, queue it, play it.

### What the codebase already provides

| Need | Existing machinery | Gap |
|---|---|---|
| A catalogue of every playable track | `search.js` `_getIndex()` (ADR-184): **1,355 entries**, made of 872 structured performances (`perfToPerf`) and 483 `musician.youtube[]` tracks, deduplicated by `media_key` with the host's entry preferred. Each entry carries a ready `MediaQueue` item with `meta.ragaId` / `compositionId` / `nodeId`. | Private to the search IIFE; no performer list or concert key on the entry. |
| Wheel selections | Every ring calls `applyBaniFilter(type, id)`: `madhyama`, `cakra`, `riga`, `dani`, `raga`, `comp`, `perf`, `yt`. Each lights the matching melas via `_lightUpMelas`. | Each click **replaces** the last; nothing intersects. For the four swara types, `_collectTrailRows` returns nothing, so the bani panel shows a bare id ("1") and an empty trail. |
| da-ni semantics | `applyBaniFilter('dani', idx)` selects all 12 melas with that da-ni pair. | The cell's light-up shows only 2 melas (`n`, `n±36`). The two disagree. |
| Graph narrowing | `activeFilters.era` / `.instrument` (AND across groups, OR within) in `applyChipFilters`; `shishyasOf` / `gurusOf`; `selectNode`; background tap restores the canonical anchors (Trinity + Veenai Dhanammal). | Chip filters clear the bani filter (mutual exclusion), so a station can't live on `activeBaniFilter`. |
| Queue | `MediaQueue.start / addItem / addItems / playContent`; `_refreshQueuePanels`; ADR-164 provenance (`playlistId`, dropped on edit); UIMAP recipe R1 sketches `MediaQueue.shuffle()`. | No shuffle, no sampler, no record of where a queue came from beyond saved playlists. |
| Sharing | Permalink `q` block: `{pl, i}` or `{items, i}`, items capped at `QUEUE_PERMALINK_CAP` = 20. | A 100-track radio queue can't travel as items. |
| Lecdems | `graph_builder.py` skips `kind: lecdem` tracks (ADR-078). | None: radio excludes lecdems by construction. |

### What the library looks like (measured)

- 1,217 of the 1,355 tracks resolve to a mela. 99 have no raga, and 39 have a raga
  with no mela. Those 138 are reachable only through graph stations.
- **Skew:** melas 28, 22, 29 and 20 hold 769 of the 1,217 (63%). Only 207 tracks
  are prati-madhyama.
- **Composers:** Tyagaraja 443 tracks, Muthuswami Dikshitar 143, Shyama Shastri 41.
- **Reach matters:** Veenai Dhanammal has 16 tracks of her own, 152 with her 7
  direct shishyas, and 737 across her 36-musician lineage (more than half the
  library).
- **Picker comparison** (whole wheel, 100 tracks, same seed): walking the
  hierarchy covers 58 melas and the busiest four take 18%. Uniform-over-tracks
  covers 18 melas and the busiest four take 70%.

---

## Decision

### D1 — Radio is a mode of the view; the station is what you're looking at

Radio is not a new screen. When it is on, the current wheel or graph selection
*is* the station, and editing the selection retunes the station's preview. With
radio off, every click behaves exactly as it does today.

State lives in one global, `window.Radio`, owned by `radio.js`:

```
Radio = {
  on: boolean,
  wheel: { facets: Facet[] },                       // D3
  graph: { node: id|null, reach: Reach|null },      // D4 (era/instrument read live from activeFilters)
  size: 25|50|100|200,                              // D7, default 100, localStorage 'bf.radio.size'
  replace: boolean,                                 // Amendment, default on, localStorage 'bf.radio.replace'
  lastStation: StationRef|null,                     // provenance of the last tune-in (D10, D11)
}
```

Each view keeps its own station. Switching views doesn't carry a wheel station
onto the graph or the other way round. The strip shows the station of the view
you're in.

### D2 — Placement: inside the view bay (sketch option B)

**Desktop.** A pill toggle `#radio-toggle` (glyph: a point with two broadcast arcs,
label "Radio") sits in the **bottom-left corner of `#canvas-wrap`**, the same spot
in both views. It uses the `.mp-toggle-btn[aria-pressed]` primitive (ADR-161).

Turning it on expands the pill into the **station strip** `#radio-strip`, which
runs along the bottom edge of the bay (12px inset left/right/bottom):

```
┌ #canvas-wrap ───────────────────────────────────────────────────────────────┐
│                                                                              │
│                         wheel  /  graph                                      │
│                                                                              │
│ ┌──────────────────────────────────────────────────────────────────────────┐ │
│ │ ((•)) Radio  [M₂ ×] [R₁G₃ ×] [D₁N₃ ×]      16 tracks  [Queue 100 ▾] ☑ Replace  [Queue all 16] │ │
│ └──────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
```

Strip anatomy, left to right:

1. The pressed toggle; pressing it turns radio off.
2. A horizontally scrolling chip row (ADR-180 ribbon behaviour) with the station's
   facets, each with `×`. An empty station shows one neutral chip: "Whole wheel"
   or "Trinity and Veenai Dhanammal".
3. A live count: "N tracks", or "Nothing recorded here yet" when the pool is
   empty (D7).
4. Queue size select: "Queue 25 / 50 / 100 / 200".
5. "Replace" checkbox (Amendment; D8's slot, default on).
6. The primary action: **Tune in**, or **Queue all N** when the pool is no bigger
   than the size. It is disabled when the pool is empty.

Geometry:

- The strip is a child of `#canvas-wrap`, so ADR-176 non-overlap holds by
  construction. It doesn't move the top wall or trigger `refitViewWindow`.
- It never overlaps `#layout-controls-float`, which sits at the top.
- `#bundle-download-btn` (Patch, fixed bottom-centre, desktop) lifts above the
  strip while `body.radio-on` is set. Offset = `--radio-strip-h`, published by
  `radio.js` from the strip's measured height. This matters only when ops > 0;
  the offset applies regardless.
- The strip covers the lowest band of the wheel's mela names. Accepted cost: it
  is translucent (`--bg-deep` at ~96%) and one row tall.

**Mobile (≤768px).** The bay control is hidden. `#mobile-tab-bar` gains a centre
tab, `#tab-radio`, giving **Bani Flow · Radio · Musician**:

- The first tap turns radio on and opens `#radio-sheet`: a short bottom sheet
  above the tab bar holding the strip in a stacked layout (chips; count + size +
  Keep tuned + action; one-line hint).
- **Amended 2026-12-01 (user):** the sheet has no handle or intro — it opens
  straight to the station controls. The tab is the sole maximize/minimize
  affordance: a tap with the sheet open minimizes radio (folds the sheet **and
  turns radio off**; "minimized" means inactive) and the tab loses its accent;
  a tap on the tab with the sheet folded turns radio on and reopens it.
- **Amended 2026-11-30 (user):** while radio is on, the view's selection clicks
  retune the station instead of opening a panel over the sheet
  (`Radio.suppressesPanels()` = `Radio.on`); `mobile.js setPanelState` honours
  it for every non-`IDLE` state, and the bottom tab bar passes `{force:true}` to
  leave radio into a panel. Minimizing radio (the tab) or turning it off
  restores normal panels.
- The sheet sits at `z-index` between the scrim (199) and the drawers (220), per
  ADR-200. Opening a drawer closes the sheet.
- Long-press is **not** used anywhere. It already opens the meta inspector on the
  wheel (`_startTapHoldTimer`).

### D3 — Wheel stations: facets that narrow if they fit, restart if they don't

A **facet** is `{kind, val, label, color, melas: Set<1..72>, ragaId?, compId?}`.
Kinds and their mela sets:

| Kind | Clicked element | `val` | Mela set |
|---|---|---|---|
| `madhyama` | M₁ / M₂ half (`[data-ring="madhyama"]`) | 1 \| 2 | 1–36 \| 37–72 |
| `cakra` | cakra wedge | 1–12 | its 6 melas |
| `riga` | ri-ga arc | rigaIdx 0–5 | the 12 melas sharing that ri-ga |
| `dani` | da-ni cell | daniIdx 0–5 | **the 12 melas sharing that da-ni pair** (user decision; see D3.4) |
| `mela` | mela slot / WDP mela chip / nav hub | 1–72 | {n} |
| `raga` | WDP janya chip | raga id | {mela of raga}, plus `ragaId` restriction |
| `comp` | composition card pair row (`_wdpToggleCompItem`) | composition id | {mela of its raga}, plus `compId` restriction |

**D3.1 — The rule.** On a user click with radio on:

1. Remove any facet in the same **slot** as the new one. The slots are
   `madhyama`, `cakra`, `riga`, `dani`, and one shared slot `mrc` for
   `mela` / `raga` / `comp`, which form a refinement chain where a raga refines
   its mela and a composition refines its raga.
2. Append the new facet.
3. If the intersection of all facets' mela sets is empty (or a `raga` / `comp`
   restriction contradicts a remaining facet), **start over** with just the new
   facet.

The rings run from coarse at the centre to fine at the rim, so clicking outward
drills down (M₂ → R₁G₃ → D₁N₃ = 2 melas). No modifier keys are needed, so it
behaves the same under a thumb. Chip `×` removes a facet. A click on the wheel
background (`bg` rect, after the existing mobile-player guard) clears all facets
back to "Whole wheel", alongside today's `_closeWheelDetailPanel()` /
`_clearWheelLightUp()`.

**D3.2 — What existing click handlers keep doing.** The handlers keep their
current effects: light-up, WDP and child cards, `applyBaniFilter`. Each also
calls `window.Radio && Radio.onWheelFacet(kind, val)`, which does nothing when
radio is off. With radio on, the light-up shows the **station's** effective mela
set (the intersection), not just the last-clicked ring. `_lightUpMelas` receives
the intersection, and the clicked ring's colour remains the stroke hint.

**D3.3 — Programmatic clicks never edit the station.** `_triggerMelaExpand`
(sync/refit/permalink) synthesizes mela clicks under
`window._wheelPreviewNoPanel`. `Radio.onWheelFacet` must ignore calls while that
flag (or `window.refitRagaWheel`'s redraw) is active. The nav hub
(`_navigateToMela`) is a user action and does edit the station.

**D3.4 — da-ni means the pair, everywhere.** A da-ni cell selects all 12 melas
with that pair. The cell's light-up changes from `[n, n±36]` to the same 12
melas, so what lights is what's selected and what `applyBaniFilter('dani', …)`
already filters. This is the one behaviour change for radio-off users.

**D3.5 — Pool.** The wheel pool is the set of TrackIndex entries (D5) with
`melaNum ∈ ∩facets.melas`, `ragaId` matching any `raga` restriction, and
`compositionId` matching any `comp` restriction. An empty station means every
entry with a mela (1,217 today).

**D3.6 — Shared mela-set helper.** The mela-set loops are currently duplicated
across four ring handlers and four `applyBaniFilter` branches. They move into one
helper, `window.melasForFacet(kind, val)` in `raga_wheel.js`. `radio.js` uses it,
and `applyBaniFilter`'s swara branches should call it in the same change
(bani-flow-panel pairing). Behaviour is identical apart from D3.4.

### D4 — Graph stations: a person, their reach, and the canvas filters

**D4.1 — Node.** With radio on, a canvas node tap (`cy.on('tap', 'node')` →
`selectNode`) also calls `Radio.onGraphNode(id)`. The station becomes that person
with a default **reach**:

| Reach | Meaning | Default when |
|---|---|---|
| `recordings` | tracks where they appear among the performers | they have no shishyas and aren't a composer |
| `bani` | them and their **direct** shishyas (one generation, `shishyasOf`) | performer with ≥ 1 shishya |
| `lineage` | them and every musician downstream (transitive) | never the default; shown when the lineage is larger than the direct shishyas |
| `compositions` | tracks of their compositions, by any performer | `is_composer` |

The node's chip in the strip is a menu (`▾`) listing the reaches that apply, each
with its live count. For example:

```
[ Veenai Dhanammal's bani ▾ ]
   ○ Their own recordings                         16
   ● Their bani: them and 7 direct shishyas      152
   ○ Whole lineage: 36 musicians downstream      737
```

`bani` defaults to direct shishyas because the transitive lineage quickly
swallows the library (737 of 1,355 for Dhanammal). `lineage` stays one tap away.

**D4.2 — Filters.** Era and Instrument read `activeFilters` live and AND with
the node reach:

- Era matches the **lead performer's** era.
- **Instrument matches the lead performer's instrument** (user decision), not
  any accompanist's. "Lead" is `search.js` `_leadPerformer` for structured
  performances, and the host (`nodeId`) for YouTube tracks.
- Active filters appear as chips in the strip (era chips with their dot); `×`
  clears that value by toggling its dropdown item (`toggleFilterItem`), so the
  dropdowns stay in sync.

**D4.3 — Default station: Trinity and Veenai Dhanammal.** With no node, the pool
is the union of:

- tracks of compositions by `tyagaraja`, `muthuswami_dikshitar` and
  `shyama_shastri`, by any performer;
- `vina_dhanammal`'s **bani** (her and her direct shishyas).

All of this is still filtered by Era/Instrument. A canvas background tap returns
to the default, matching the existing restore-canonical-anchors behaviour
(`_canvasFocusNodeId = null`). Composers with no recordings of their own still
make good stations, through `compositions` reach.

**D4.4 — Bani-filter independence.** The graph station never reads or writes
`activeBaniFilter`. The existing chip-filter ↔ bani-filter mutual exclusion is
unchanged.

**D4.5 — No on-canvas feedback (revised after review).** Radio mode does not
restyle the graph: no pool rim, no fading of out-of-pool nodes, no accent edges.
The strip carries the station; the canvas looks the same with radio on or off.
The only canvas mark is the D9.3 playing halo.

### D5 — One catalogue: `window.TrackIndex`

`search.js` exposes its lazily built index as
`window.TrackIndex = { entries(), get(i) }`: the same entries, in the same order,
with the same `media_key` deduplication. Each entry gains a frozen `facets`
record, computed once:

```
facets = {
  lead:          musicianId|null,       // _leadPerformer / host
  performers:    musicianId[],          // all matched performers (lead first)
  ragaId:        string|null,
  melaNum:       1..72|0,               // raga.melakarta, else parent_raga's melakarta
  compositionId: string|null,
  composerId:    musicianId|null,
  concertKey:    'rec:<recording_id>' | 'vid:<media_key>',
  key:           mediaKey(item.media) + '@' + (item.startSeconds||0),   // queue identity
}
```

Radio and search share this one source. There is no second index, and grand
search behaviour is unchanged. Lecdems are absent by construction (ADR-078).

### D6 — Picking tracks: walk the hierarchy, seeded

**User decision: walk the wheel.** The sampler, `Radio.sample(pool, n, seed, view,
context)`, is a pure function. It is deterministic for a given (pool order, n,
seed, context).

- **PRNG:** mulberry32 seeded with a 32-bit integer.
- **Wheel walk:** pick a mela uniformly among the melas still holding tracks,
  then a raga within it, then a composition within that raga (tracks with no
  composition are their own leaf), then one rendition. Remove the track and prune
  empty branches. A thinly recorded mela gets the same chance as a crowded one.
- **Graph walk:** lead artist → composition → rendition, so prolific artists don't
  dominate a lineage station.
- **Spacing rules,** tried up to 25 draws per slot and then relaxed:
  - no composition repeats within the last 10 tracks;
  - the lead artist never plays twice in a row;
  - at most 2 tracks from one `concertKey` per tune-in.
- **No duplicates:** entries whose `key` is already in the queue are excluded
  from the pool.
- **Seamless append:** `context` = the current queue's last 10 composition ids
  and last lead, so the spacing rules hold across the join.
- **Short pools:** if the pool holds no more than `n` tracks, every track is
  queued, in walk order.

### D7 — Tune in adds to the end *(amended 2026-11-29 — see Amendment)*

**User decision: append.** Tune in:

1. Snapshots the queue for Undo.
2. Draws `size` tracks with a fresh seed (D6).
3. Tags each item with `meta.radio = stationId`, then appends with
   `MediaQueue.addItems(items)`. `addItems` already starts the queue when it is
   inactive.
4. If the queue was active but stopped, it doesn't auto-play; the bar shows the
   new count.
5. Shows a toast: "Added 100 from M₂ ∩ R₁G₃" (or "Tuned in to Whole wheel: 100
   tracks" when the queue was empty), with **Undo**, which restores the snapshot.

Labels:

- The button reads **Tune in** when the pool is bigger than the size, and
  **Queue all N** otherwise.
- With an empty pool: count "Nothing recorded here yet", button disabled, hint
  "Widen the selection: remove a chip or click a coarser ring."
- `size` means *tracks added per tune-in*, not a cap on queue length.

### D8 — Keep tuned *(withdrawn 2026-11-29 — see Amendment)*

When "Keep tuned" is checked and the queue advances to fewer than 10 remaining
items, radio appends 20 more from `Radio.lastStation`. It uses the same pool
definition, recomputed from the stored facets/node, and the deterministic seed
`hash(lastStation.seed, round)`, then shows a passive toast "Kept tuned: added 20
from …". It is driven by the queue-change hook (D9.4) and is off by default.

### D9 — The signature: the wheel is a tuning dial

This is the one bold element. Everything else stays quiet.

**D9.1 — Dial scale (radio on, wheel view).** A dedicated `<g id="radio-dial">`
sits above the mela ring and below `_labelLayer`. It holds:

- a 2px `THEME.accent` arc just outside the mela-slot ring for every mela in the
  station's mela set (`THEME.border` when that mela has 0 tracks in the pool);
- a radial tick per mela, with length proportional to
  `log(1 + tracks in pool) / log(1 + max)`.

The layer is drawn with `polar` / `sectorPath`, cleared and redrawn on every
station change, and kept across `refitRagaWheel` (it is a function of state, not
of the draw).

**D9.2 — The needle.** A `<g id="radio-needle">` holds a hairline from the hub's
edge to just past the dial, plus a small arrowhead, in `THEME.accentSub` (the
app's "playing" hue). It rotates about the wheel centre to the mela of the
**current queue item**:

- angle `(mela − 1) × 5 + 2.5`, taking the shortest path;
- 0.9s ease, **no transition** under `prefers-reduced-motion`.

The current mela slot gets an `accentSub` outline. The needle shows **whenever
the current item resolves to a mela, radio on or off**: the point is to answer
"what am I hearing?" spatially for every queue. It dims to ~45% while paused or
stopped and hides when the queue is empty or the item has no mela.

**D9.3 — Graph counterpart.** The current item's lead node gets a pulsing
`accentSub` halo (cy class `radio-playing`; pulse disabled under reduced motion)
and a forced label.

**D9.4 — Queue-change hook.** `_refreshQueuePanels()` calls
`window.Radio && Radio.onQueueChange()`. That refreshes the needle and the graph
halo. It is the only coupling from `media_player.js` to `radio.js` (the Keep
Tuned top-up was withdrawn — see Amendment).

### D10 — Playlist Editor: Shuffle and Re-tune

The ADR-195 editor gains a one-line command row, `.mp-queue-cmd`, above the
rows. This is a command row, not the retired ADR-184 "Up Next" head:

```
Radio: [M₂] [R₁G₃]            100 tracks   [⤮ Shuffle]  [↻ Re-tune]
```

- **Provenance chips:** shown when any queue item carries `meta.radio`; they show
  `lastStation`. A purely hand-built queue reads "Built by hand".
- **`MediaQueue.shuffle()`** (UIMAP recipe R1): the current item moves to index 0
  and keeps playing; the rest are shuffled (unseeded); `index` is recomputed from
  `currentKey`; `_refreshQueuePanels()` runs. It clears `playlistId` and
  `Radio.lastStation`'s permalink eligibility (D11). Undo toast.
- **Re-tune** (shown only with radio provenance): replaces the *upcoming* items
  tagged with `lastStation`'s id with a fresh draw of the same size and a new
  seed. The current item, earlier items, and untagged hand-added items stay in
  place. Undo toast.

Both are plain `.mp-queue-cmd` buttons in the editor's existing button language.
They don't hold state, so they don't use the toggle primitive.

### D11 — Sharing a station

`permalink.js` gains an optional `r` block on the v:2 state, emitted **instead
of** `q` when the queue is exactly one station's output. That means:

- every item carries the same `meta.radio`;
- the first tune-in started from an empty queue;
- the only additions since are Keep-tuned rounds;
- there have been no manual edits, removals, moves or shuffles.

`MediaQueue` drops this eligibility on any edit, mirroring ADR-164's
`playlistId`.

```
r: { v:'w', f:[['madhyama',2],['riga',2],['dani',2]], s:<seed>, n:100, k:<keepTunedRounds>, i:<cursor> }
r: { v:'g', node:'vina_dhanammal', reach:'bani', era:['golden_age'], instr:['vocal'], s, n, k, i }
```

The reader rebuilds the pool from the current library, replays the seeded draws
(initial plus `k` rounds), and seeks to `i`. If the library has changed, the queue
may differ; that is accepted and documented in the share toast ("rebuilds this
station"). If the queue is not eligible, the existing `q` block (cap 20) applies
unchanged.

### D12 — Tokens, copy and accessibility

**Colours: no new hues.**

| Use | Token |
|---|---|
| Off / chrome | `--fg-muted` |
| Tuned (strip border, dial, primary button) | `--accent` (#d79921) |
| Playing (needle, halo, current slot) | `--accent-sub` (#689d6a) |
| Station rim on the graph | `--accent-match` |
| Swara facet chips | the clicked ring's `THEME.swara` colour |

All colours come from `THEME` / CSS vars; nothing is hardcoded.

**Copy:** sentence case, plain verbs: "Radio", "Tune in", "Queue all 16",
"Replace", "Nothing recorded here yet", "Added 100 from …", "Undo",
"Shuffle", "Re-tune". The same action keeps the same name through the flow.

**Accessibility:**
- The toggle is a `<button aria-pressed>`.
- The strip is a `role="group"` labelled "Radio station".
- Ring sectors are already focusable (`tabindex="0"`); they gain Enter/Space
  activation where missing.
- The reach menu is a button + listbox with arrow-key navigation.
- The live count is `aria-live="polite"`.
- Mobile touch targets keep the 44px floor, except chip `×` (explicit hit
  expansion, ADR-205 precedent).

### D13 — Module and load order

- New `templates/radio.js` loads **after `search.js`** and before
  `roles.js` / `edit_form_spec.js` (`html_generator.py`, UIMAP §6.1).
- `radio.js` consumes `TrackIndex`, `MediaQueue`, `cy`, `activeFilters`,
  `shishyasOf`, `ragas`, `compositions`, `melasForFacet`, `THEME`.
- `raga_wheel.js` and `graph_view.js` call into it only through guarded runtime
  hooks (`window.Radio && …`), so they keep working without it.
- `permalink.js`, still last, reads and writes `Radio`.

Entry points (all claimed in UIMAP, guarded by the drift test):

- `Radio.toggle(on?)`, `Radio.station()`, `Radio.pool()`, `Radio.tuneIn()`,
  `Radio.retune()`, `Radio.sample(...)`
- `Radio.onWheelFacet(kind, val)`, `Radio.onGraphNode(id)`,
  `Radio.onQueueChange()`
- `window.melasForFacet`, `window.TrackIndex`, `MediaQueue.shuffle()`

New DOM hooks: `#radio-toggle`, `#radio-strip`, `#radio-sheet`, `#tab-radio`,
`#radio-dial`, `#radio-needle`, `.mp-queue-cmd`.

---

## Consequences

**Positive**
- Every selection in both views becomes playable in one press. The four
  swara-ring subjects, which today show an empty trail, finally lead to music.
- A thinly recorded mela gets as many turns as a crowded one, so the library
  sounds as varied as the wheel looks (58 melas vs 18 in the whole-wheel
  comparison).
- The needle ties sound to place for every queue, not only radio ones. That
  serves "listen first, look up after".
- One catalogue (`TrackIndex`) and one mela-set helper remove duplicated logic.
- Station links share a 100-track queue in a few dozen characters.

**Negative / costs**
- The strip covers the lowest band of mela names while radio is on (desktop).
- The da-ni light-up change (D3.4) changes what radio-off users see: 12 melas
  light instead of 2.
- Station links are reproducible only while the library is unchanged.
- One more module in the load order, and one more hook in `_refreshQueuePanels`.
- Appending means repeated Tune-ins grow the queue without bound. Mitigations:
  Undo, the editor's remove, and the visible count. Revisit if it bites.

---

## Alternatives considered

| Option | Why not |
|---|---|
| **A — toggle beside the view selector** (top chrome) | It needs room the search bar occupies (search shifts right), and its station card covers the top of the Bani Flow panel, far from the rings/nodes being clicked. Phones have no room in the top row. |
| **C — radio on the Playlist Bar** | Reverses ADR-185 (an empty queue would cost a band), and the strip pushes the view down and forces wheel refits. Keeps radio far from the selection. |
| **da-ni cell = its 2 melas** | Matches the old light-up but not the filter or the music: D₁N₃ is a property of 12 melas. |
| **Uniform over tracks** | Reproduces the library's skew; whole-wheel radio would mostly play four melas (70%). |
| **Instrument = any performer** | "Violin" would surface every vocal concert with a violin accompanist; the filter would stop meaning what the graph's dropdown means. |
| **Tune in replaces upcoming tracks** | Destroys hand-built queues; appending plus Undo is safer and composes stations ("some Kalyani, then some Dhanammal bani"). |
| **Modifier-click / long-press to combine facets** | No discoverable touch equivalent; long-press is taken by the meta inspector. Narrow-or-restart needs no modifiers. |
| **Store the station on `activeBaniFilter`** | Chip filters clear it, and it holds one subject, not an intersection. |
| **Transitive lineage as default bani** | Swallows half the library for central figures. Kept as the explicit `lineage` reach. |

---

## Implementation plan (branch `adr/206-radio-mode`)

Each phase ends with `bani-render && python3 carnatic/cli.py validate && pytest
carnatic/tests/` and its own commit.

| Phase | Skill | Work | Commit |
|---|---|---|---|
| P1 Catalogue + helper | bani-coder | `window.TrackIndex` + `facets` (D5); `window.melasForFacet` (D3.6), adopted by ring handlers and `applyBaniFilter` swara branches; da-ni light-up = 12 melas (D3.4). | `tool(toolchain): expose TrackIndex and melasForFacet` |
| P2 Sampler + queue | bani-player | `radio.js` skeleton with `Radio.sample` (D6) and `Radio.tuneIn` append (D7); `MediaQueue.shuffle()` (D10); `meta.radio` tags; provenance flag dropped on edit; `_refreshQueuePanels` → `Radio.onQueueChange` (D9.4). | `render(player): add radio sampler, append tune-in and shuffle` |
| P3 Wheel station | bani-wheel | Facet hooks + narrow-or-restart (D3); background clear; programmatic-click guard (D3.3); `#radio-dial` (D9.1); `#radio-needle` (D9.2). | `render(wheel): tune wheel selections into radio stations` |
| P4 Graph station | bani-graph-view | Node hook, reach menu, default canonical station, filter chips (D4); `radio-playing` cy class (D9.3). | `render(graph-view): tune nodes and filters into radio stations` |
| P5 Chrome | bani-player + bani-wheel | `#radio-toggle` / `#radio-strip` in `#canvas-wrap` (D2); Patch-button lift; mobile `#tab-radio` + `#radio-sheet`; editor `.mp-queue-cmd` with Shuffle / Re-tune (D10); Replace checkbox (Amendment). | `render(player): add radio strip, mobile tab and editor commands` |
| P6 Sharing | bani-coder | Permalink `r` block (D11) + reader. | `render(player): share radio stations as seeded permalinks` |
| P7 Docs | — | UIMAP §3 / §4 / §5 / §6.1 / §6.2 entries + a recipe "R5 — add a radio facet"; status → Accepted / Implemented; LEARNINGS line if a pitfall surfaces. | `chore(plans): document radio mode in UIMAP` |

### Tests (bani-tester)

Node runner `carnatic/tests/js/radio_behaviour.js`, driven by
`carnatic/tests/test_radio.py`. Scenarios:

- `sample-is-deterministic-for-seed`
- `walk-spreads-melas-more-than-uniform` (whole-wheel fixture: distinct melas(walk) > distinct melas(uniform))
- `spacing-no-comp-repeat-within-10`, `spacing-no-back-to-back-lead`, `spacing-max-two-per-concert`
- `short-pool-queues-everything`
- `append-excludes-tracks-already-queued`, `append-honours-tail-context`
- `facet-narrows-when-intersection-nonempty`, `facet-restarts-when-empty`, `same-slot-replaces`, `mela-raga-comp-share-slot`
- `dani-selects-twelve-melas`
- `graph-default-is-trio-compositions-plus-dhanammal-bani`
- `bani-reach-is-direct-shishyas`, `lineage-reach-is-transitive`
- `instrument-filter-matches-lead-only`
- `programmatic-mela-click-does-not-edit-station`
- `shuffle-keeps-current-first-and-index-consistent`
- `retune-replaces-only-upcoming-station-items`
- `keep-tuned-tops-up-below-ten` *(removed with D8; replaced by
  `replace-on-starts-a-new-queue-at-the-first-item`, `replace-off-appends`,
  `queue-change-no-longer-tops-up`)*

Plus:
- extend `test_queue_permalink.py` with `r`-block round-trip and the fallback to
  `q` after an edit;
- `test_trail_queue_item_invariants.py` stays green (radio items are TrackIndex
  items, already MediaRef-normalised);
- `test_ui_surface_map_drift.py` claims the new hooks;
- `test_non_overlap_geometry.py` / `test_view_window_layout.py` confirm the strip
  doesn't move the view wall.

---

## Open questions (to settle during implementation)

1. **Swara subjects in the Bani Flow panel.** Should the panel list the station
   pool (sorted) when the subject is a swara facet, closing the empty-trail gap
   for radio-off users too? Out of scope here; a §1 follow-up.
2. **Composition facet entry point.** D3 lets a composition-card row narrow a
   wheel station. Confirm in P3 that the row's existing toggle (open the
   recordings leaf) and the facet edit don't fight.
3. **Panel chips as graph input.** Should musician chips in the panels (not only
   canvas nodes) retune a graph station? Default: no. Canvas only, to keep one
   input surface per view.
4. **Queue growth.** Should repeated appends ever trim played history? Default:
   no; revisit with real use.
5. **Weighting knob.** Is a "weight by library" (uniform) setting worth exposing
   later as an advanced option? Not in this ADR.

---

## Implementation notes (2026-11-29)

Built as planned, with these deviations and findings:

- **P4 / P5 split.** The graph station's *logic* (reach menu data
  `Radio.reaches`, `Radio.setReach`, filter reading) landed in P4; the strip's
  *rendering* of the node chip, reach listbox and era/instrument chips landed
  with the rest of the chrome in P5, since there is no strip before then.
- **Eligibility.** A second tune-in passes `{radio:false}` to `addItems`, so it
  drops `MediaQueue.radioOk` (D11: one `(seed, size)` cannot describe two
  draws). `Radio.shareState()` also replays the recipe and compares it
  key-for-key with the live queue before emitting `r`; a mismatch falls back to
  `q`.
- **Undo.** Tune-in's Undo removes its draw by `meta.radioDraw`
  (`MediaQueue.removeWhere`); Shuffle and Re-tune restore through
  `MediaQueue.snapshot()` / `restore()`. `MediaQueue.shuffle()` returns the undo
  function.
- **D4.5 is withdrawn (user, post-review).** Radio mode no longer restyles the
  graph at all: the pool rim (`radio-pool`), out-of-pool fade (`radio-out`) and
  accent edges (`radio-reach`) were removed. Only the D9.3 playing halo remains.
- **Panel suppression while radio is on (user, post-review).** D2's mobile
  minimize affordance (now the tab, after the handle was removed) folds the
  sheet **and** turns radio off, so "minimized" means inactive. While radio is on, `Radio.suppressesPanels()`
  (`Radio.on`) makes `mobile.js setPanelState` ignore every non-`IDLE` open, so
  the wheel/graph selection retunes the station instead of drawing a drawer
  over the sheet; the bottom tab bar passes `{force:true}` to leave radio into a
  panel. A drawer fold (`Radio.foldSheet`, e.g. a forced tab open) still leaves
  radio on. Guarded by `test_radio.py` +
  `radio_behaviour.js`'s `radio-mode-suppresses-selection-driven-panels` and the
  handle scenario.
- **Open question 2** (composition facet vs the row's leaf toggle): confirmed in
  a browser — opening the leaf and editing the facet do not fight.
  Questions 1, 3, 4 and 5 stay open as written.
- **Tests:** `carnatic/tests/js/radio_behaviour.js` (45 scenarios, run by
  `test_radio.py`), four `r`-block scenarios in `queue_permalink_behaviour.js`,
  and the UIMAP drift claims.

### Amendment — Replace mode (2026-11-29)

The **Keep tuned** auto-top-up (D8) is withdrawn and its strip checkbox
repurposed. A persisted **Replace** checkbox (`Radio.replace`, localStorage
`bf.radio.replace`, default on) now governs `Radio.tuneIn` (D7):

- **on** (default) — Tune in discards the queue and plays the new draw from its
  first item; Undo restores the pre-replace queue via `MediaQueue.snapshot()` /
  `restore()`, which now retargets playback when the current item changed.
- **off** — Tune in appends (the pre-amendment behaviour), with the existing
  per-draw Undo.

**Tune in minimizes radio (user, post-review).** After a successful draw starts the player, `Radio.tuneIn` toggles radio off (`Radio.toggle(false)`): the desktop strip hides, the mobile sheet folds, and normal selection-driven panels work again while the queue keeps playing. Undo / Re-tune / provenance stay available from the Playlist Editor.

The sampler uses an empty context for a replaced (or first) draw so the `r`
recipe replays key-for-key; an append keeps the tail context and stays
ineligible for `r` (falls back to `q`). `Radio.onQueueChange` now only refreshes
the needle and the graph halo. Legacy `r` blocks with `k` > 0 still decode via
`replayShare` (the round size is now `LEGACY_ROUND_ADD`), but no new queue emits
`k` > 0. This reverses the "Tune in replaces upcoming tracks" line in the
alternatives table; the guards are the checkbox default and Undo.

### Amendment — Flow boundary and prominent toggle (2026-12-18)

Radio mode needed a visible "different mode" cue beyond retuning clicks.
User chose the **marching** option from the animated sketches
(`plans/sketches/radio-mode-flow-sketches.html`), and confirmed:

- **Desktop toggle prominence:** `#radio-toggle` is slightly larger than a chip
  (0.84rem, weight 700, brighter `--fg` text), has a 1.5px border and a 20px
  glyph. Off/tuned colours remain `--fg` / `--accent` (no new hues).
- **Marching boundary flow (D14):** radio on draws a marching dashed boundary
  (`stroke-dasharray: 6 6`, `@keyframes radio-march`; frozen under reduced
  motion) around the selection. The wheel layer `#radio-flow` (drawn by
  `window.renderRadioWheelFlow()` in the viewport, using `Radio.melaRuns`) traces
  each contiguous mela run from `R_DANI` to just outside `R_MELA`; the **Whole
  wheel** station (no facets) animates both rims of the mela ring. On the graph,
  the SVG overlay `#cy-radio-flow` (draw above `#cy`, below `#cy-labels`, z 39;
  `window.renderRadioGraphFlow()`) rings the primary/secondary nodes from
  `Radio.flowScope()` and animates the station edges whose endpoints lie in
  `edgeNodes`: the downstream tree for **lineage**, direct-shishya edges for
  **bani**, Dhanammal's bani for the default station, and no edges for
  **recordings** / **compositions**. Radio off clears both layers.
- **D4.5 amended, not reversed:** radio still does not dim or fade out-of-pool
  nodes/edges (the retired `radio-pool` / `radio-out` / `radio-reach` classes
  stay gone). The only radio marks on the canvas are the playing halo and the
  marching selection boundary.
- **Follow-up (2026-12-19) — mala population and toggle ring:** the wheel's
  cream slot histogram (population sketch A) was replaced by the **mala**
  (sketch D): four bead orbits per mela spoke in the outer garland, leaving the
  mela slots dark. The wheel flow also gains a `THEME.bgDeep` casing under the
  marching dash and tightens its outer rim to just past `R_MELA`. `#radio-toggle`
  (and the mobile `#tab-radio` when active) now carries a marching dashed
  `.radio-march-ring` rect, using the same `radio-march` keyframes, so the
  control and the boundary read as the same mode (frozen under reduced motion).
- **Follow-up (2026-12-20) — the wire bounds the selected WDP chain:** the
  wheel's marching boundary no longer stops at the ring radii. `Radio.wheelBoxScope`
  names the live selection that feeds the filter and `window.renderRadioWheelBoxFlow`
  (`#wheel-radio-flow`, an SVG overlay in `#cy-wrap`, z 69) wraps it with the same
  `THEME.bgDeep` casing + `.radio-flow-dash` wire: the whole
  `#wheel-detail-panel` when a mela facet is selected, the selected raga chip +
  `#wheel-comp-panel` when a raga facet is selected, and the active composition
  row + `#wheel-rec-panel` when a composition facet is selected. Rects are
  recomputed from the live HTML boxes on every WDP open/close/select hook, scroll,
  pan/zoom frame and resize; radio off / graph view / a swara-only station clears
  the box layer (the ring flow still traces the mela runs).
- **Still open for a later change:** the independent-add facet mode (clicking a
  second ring/raga adds a facet instead of replacing the same slot). The flow
  layer consumes `Radio.facetMelas()` so it will follow that change for free.
