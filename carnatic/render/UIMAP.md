# UIMAP — Bani Flow UI Surface Map

**The vocabulary → code Rosetta stone.** Resolves the five graphical elements
(bani-flow panel, musician panel, guru-shishya view, mela-janya view, media
player) to their DOM roots, owning modules, entry points, state globals, and
the logic that connects them.

**How to use (context hygiene — hard rule):** never read this file wholesale at
session start. Grep or read the one element section your task touches, plus the
sync graph if the task crosses elements:

```bash
grep -n "^## " carnatic/render/UIMAP.md          # section index
```

**Maintenance contract:** `carnatic/tests/test_ui_surface_map_drift.py` greps
the templates for the DOM ids and function names claimed here and fails on
rename/removal. A red drift test means *update this file in the same commit*.
Governing decision: ADR-174.

---

## Section index

| § | Element | DOM root | Owning module(s) |
|---|---|---|---|
| 1 | Bani-flow panel (left sidebar) | `#bani-flow-panel` | `bani_flow.js` |
| 2 | Musician panel (right sidebar) | `#musician-panel` + `#recordings-panel` | `graph_view.js` + `media_player.js` |
| 3 | Guru-shishya view | `#cy` | `graph_view.js` + `timeline_view.js` |
| 4 | Mela-janya view (raga wheel) | `#raga-wheel` | `raga_wheel.js` |
| 5 | Media player (+ queue/playlist) | dynamic `.media-player` | `media_player.js` |
| 6 | Cross-cutting: load order, sync graph, theme, panel state, chips | — | — |
| 7 | Recipes | — | — |

---

## 1. Bani-flow panel (left sidebar)

**Aliases:** bani flow panel, left panel, left sidebar, trail panel, listening
trail, "her trail".

**DOM:** `#left-sidebar` → `#bani-flow-panel`. Sticky zone `#bani-sticky`:
`#bani-info` → subject chip row (`#bani-subject-header`, `#bani-subject-name`,
`#bani-subject-popup-btn` → popup `#bani-subject-popup`) whose right-justified
anchor is the add (`#bani-add-btn`, single-click raga-or-composition picker,
ADR-202; hidden on mobile, where editing is blocked).
Below it the content filter row `#trail-filter-row` = `#trail-filter` (placeholder
"Filter content…", ADR-178) wrapped in the shared `.search-field.filter-field`
shell — accent frame, `#icon-filter` funnel glyph cap, `.search-clear` ✕ —
plus the play/enqueue pair. The filter/transport hide when empty
(`.panel-empty`), the add remains on the chip row (desktop only). The panel
search is retired — the grand track search (§5, ADR-184) is the lookup surface.
The old BANI FLOW title banner is also retired.
Scroll zone `#bani-scroll`: `#bani-tutorial`, `#bani-playlists`,
`#bani-lecdem-strip`, `#listening-trail`. Mobile controls only (ADR-203): the
`#left-panel-toggle` / `#desktop-left-handle` toggles are retired on desktop
(where the panel is a permanent bay) and the scrim `#left-drawer-scrim` is
mobile-only.

**Owns:** `templates/bani_flow.js` (~2000 ln) — filter + trail. Supporting:
`empty_tutorials.js` (`#bani-tutorial`
tutorial deck + category help cards), `mobile.js` (drawer open/close). The
**content-filter engine** (`applyPanelContentFilter`, `CONTENT_FILTER_ZONES`)
lives in `panel_components.js` and is shared with the musician panel (ADR-178).

**Entry points:**
- `applyBaniFilter(type, id)` — **the funnel**; every bani subject (raga, comp,
  perf, yt) enters here. `type ∈ {'comp','raga','perf','yt'}`.
- `clearBaniFilter(opts)` — reset; clears `activeBaniFilter`.
- `triggerBaniSearch(type, id, fromHistory)` — search-driven entry.
- `buildListeningTrail(type, id, matchedNodeIds)` — renders the trail;
  delegates to `buildTreeRaga` / `buildTreeComp` / `buildTreeLeaf`,
  `buildTrailItem(row, …)`, `buildArtistSpan`.
- `_renderBaniFlowPlaylists(type, id)`, `_renderBaniFlowLecdemStrip(type, id)`
  — secondary strips. `_renderBaniFlowPlaylists` passes `{type, id}` to
  `buildPlaylistsSection` so each playlist row shows only the items matching
  the subject (ADR-189).
- `window.PanelNav` (defined in graph_view.js, ADR-201) — the single unified
  back/forward history spanning both panels; `record({kind:'bani',type,id})`
  is called from `triggerBaniSearch`. `window.getBaniTrail()` projects the
  bani entries for permalink serialization.
- `window.getBaniTrail()` — read current trail for permalink serialization.
- `window.openCategoryHelp(slot, kind)` (empty_tutorials.js) — ADR-177: opens
  the category help card in `#help-dialog`; wired from `.section-help-btn` on
  every section header (buildSection, panel_components.js).
- `applyPanelContentFilter('bani', q)` (panel_components.js, ADR-178) — the
  textContent filter bound to `#trail-filter`; filters `#trail-list`, the
  `#bani-lecdem-strip`, and `#bani-playlists`.

**State globals:** `activeBaniFilter = {type, id} | null` — **the shared state
bus** read by the wheel and view-switcher. `_currentBaniSubject = {type, id}`.

**CSS hooks:** `--left-panel-width` (derived from data in `html_generator.py`,
ADR-128 D7 — never hardcode); `.trail-*` classes; `.panel` base class; chip
classes (`.raga-chip`, `.comp-chip`, `.musician-chip`); `.section-help-btn`
(ADR-177 category help trigger — ADR-045/181: the bare `ⓘ` info mark, no
container, sized by `--info-icon-size`; ADR-199: the only affordance beside a
category label). **ADR-180:** fixed `--row-height` ribbons —
`.row-accordion-scroll` / `.tree-header-text` / `.trail-chips` are the
horizontal-scroll surfaces; `.trail-acts` / `.tree-comp-acts` are the pinned
two-slot action column; fold chevrons are retired. The subject chip row
follows the same pattern: `#bani-subject-name` is itself the nowrap
horizontal-scroll surface, with `#bani-subject-popup-btn` and the `↗`
affordances pinned.

**Connects to:** sets `activeBaniFilter` → `switchView` (in raga_wheel.js)
re-applies it to the wheel via `syncRagaWheelToFilter`; reverse direction
`window.syncWheelFromBaniSubject`. Trail rows register as queue items via
`registerQueueItem` (media_player.js); `#trail-enqueue-btn` →
`startMediaQueue`. Subject popup per ADR-149.

**ADRs:** 020, 022 (bani flow), 025 (wheel-sync gap), 086 (empty-panel
tutorials), 128 (panel components), 138, 142/144 (chip interactions), 148,
149 (subject popup), 150, 151 (permalink), 154/156 (media spans), 157
(play-all), 163 (playlists), 165, 167, 177 (category help dialog), 178
(unified content filter), 180 (ribbon rows), 181 (transport buttons + meta chips),
182 (themeable meta badges), 189 (context-scoped playlist rows + ⓘ info dialog),
190 (shared search-field shell, now grand-only), 191 (panel top row — banners
retired, square nav + add), 198 (panel searches retired), 201 (unified panel
history; single nav pair in the top-right chrome), 202 (panel add anchors the
subject chip row).

---

## 2. Musician panel (right sidebar)

**Aliases:** musician panel, right panel, right sidebar, node panel,
recordings panel.

**DOM:** `#right-sidebar` → sticky zone `#right-sticky` → `#musician-panel`
header: `#node-info` → `#node-header` → `#node-name`, `#node-shape-icon`,
`#node-wiki-link`, `#lineage-popup-btn`, whose right-justified anchor is the add
(`#panel-add-btn`, single-click add-musician form, ADR-202; hidden on mobile,
where editing is blocked). Below it the content
filter row `#rec-filter-row` = `#rec-filter` (placeholder "Filter content…",
ADR-178) wrapped in the shared `.search-field.filter-field` shell — accent
frame, `#icon-filter` funnel glyph cap, `.search-clear` ✕ — plus
`#rec-play-all-btn`, `#rec-enqueue-btn`. Filter/transport hide when a node is
not selected (`.panel-empty`), the add remains on the chip row (desktop only).
The panel search is retired — the grand track search (§5, ADR-184) is the
lookup surface. The old MUSICIAN title banner is also retired.
Scroll zone `#right-scroll` → `#recordings-panel` →
`#recordings-list`; `#edge-info` (selected-edge readout); `#musician-tutorial`.
Mobile controls only (ADR-203): `#right-panel-toggle` / `#desktop-right-handle`
are retired on desktop (the panel is a permanent bay). Popup:
`#lineage-popup` (ADR-137).

**Owns — THE SPLIT (the #1 gotcha):** the panel is built by *two* modules.
`graph_view.js` owns selection and the header/lineage zone; `media_player.js`
owns the recordings body. A "musician panel" task usually touches both.

**Entry points:**
- `selectNode(node, {fromHistory, revealPanel})` (graph_view.js) — **the
  funnel** for showing a musician: canvas tap, chip click, wheel expansion, and
  permalink all call it. Sets `_currentPanelNodeId`, calls
  `buildLineagePanel(nodeId)` (header) and `buildRecordingsList(nodeId,
  nodeData)` (body).
- `buildRecordingsList` (media_player.js) → `buildRagaTree` →
  `buildConcertBracket` / `buildCompNode` / `buildMiscLeaf` /
  `buildPlaylistsSection` (context-scoped, ADR-189) / `_buildLecdemBracket`.
- `window.clearMusicianPanel()` — reset (also hides `#recordings-panel`).
- `panelBack()` / `panelForward()` — thin wrappers over `window.PanelNav`
  (ADR-201); the single top-right chrome pair binds to them. **ADR-223:**
  `PanelNav.update()` names each destination (`.panel-nav-label`, tooltip,
  `aria-label`) and toggles `body.has-history`, which on phones draws the pair
  as a 36px strip under the header; a side with no target is hidden.
  `window.getCurrentPanelNode()`.
- `gurusOf(nodeId)` / `shishyasOf(nodeId)` / `_makeLineageChip(d)` —
  lineage chips; `_setupLineagePopupBtn` → `#lineage-popup`.
- `_openMusicianPanelForTransit(transitId)` — cross-view open (defined in
  graph_view.js; called from bani_flow.js and media_player.js).
- `applyPanelContentFilter('musician', q)` (panel_components.js, ADR-178) — the
  textContent filter bound to `#rec-filter`; searches lecdems + segment names,
  subject chips, misc recordings, raga/composition groups, playlists, notes.

**State globals:** `_currentPanelNodeId` (graph_view.js); the unified history
stack `window.PanelNav` (ADR-201); `_focusedGraphNode`.

**CSS hooks:** `--right-panel-width` (derived, ADR-128 D7); `.panel`;
`.section-collapse-btn` (ADR-180: retired); `.section-play-acts` (play-all/enqueue pair);
`.section-help-btn` (ADR-177 category help trigger — ADR-045/181: the bare `ⓘ`
info mark grouped with the section label; ADR-199: the only affordance beside a
category label);
`#recordings-panel { padding-top: 0 }` (ADR-011). **ADR-179:** all row action
groups (`.trail-acts`, `.tree-comp-acts`) reserve a fixed two-slot column and
section headers (`.section-hdr-right`) two; play/enqueue badges share
`--row-act-size`, and row labels are single-line horizontal-scroll surfaces.
**ADR-221 (mobile):** `--row-act-size` = `--tap-min` (44px) and
`--row-act-gap` = 0, so ▶ / + are two abutting 44×44 cells (playable rows are a
44px pitch) behind an inert `--tap-gutter` (8px) on the column's leading edge.
**ADR-180:** every row is a fixed-height ribbon — the composer chip is inlined
on the composition line, multi-recording lists are always visible, and the
perf/bracket fold chevrons are retired. **ADR-199:** panel category
enumeration is retired — `.section-help-btn` is the only meta chip beside a
category label, while play + enqueue (the bare `▶` / `+`) occupy
`.section-hdr-right` and are disabled (dimmed) when the category has zero
items. The subject chip row
reuses the ADR-180 mechanism: `#node-name` is the nowrap horizontal-scroll
surface, with `#lineage-popup-btn` / `#node-wiki-link` pinned.

**Connects to:** invoked from cy canvas tap (§3), WDP/ wheel musician
expansion (§4), bani trail chips (§1), permalink restore. Recording rows →
`openOrFocusPlayer` / `registerQueueItem` (§5). Panel open/close state
machine: `mobile.js setPanelState`.

**ADRs:** 018 (concert bracket), 036/039 (mobile sheet), 041 (close-button
removal), 046 (drawer handles), 086 (empty tutorial), 128 (panel components +
D7 width), 129 (floating toggles), 137 (lineage popup), 163 (playlists
section), 177 (category help dialog), 178 (unified content filter), 179
(single-line rows + shared action column), 180 (ribbon rows, chevrons retired),
181 (transport buttons + left-aligned meta chips), 182 (themeable meta badges),
189 (context-scoped playlist rows + ⓘ info dialog), 190 (shared search-field
shell, now grand-only), 191 (panel top row — banners retired, square nav +
add), 198 (panel searches retired), 201 (unified panel history; single nav pair
in the top-right chrome), 202 (panel add anchors the subject chip row).

---

## 3. Guru-shishya view

**Aliases:** graph view, lineage graph, guru-shishya graph, the canvas,
cytoscape view.

**DOM:** `#cy` (Cytoscape canvas) inside `#cy-wrap` / `#canvas-wrap`;
`#cy-radio-flow` (ADR-206 D14 radio flow SVG overlay);
`#cy-labels` (DOM overlay chips). Toolbar: `#layout-controls-float` →
`#btn-relayout`, `#btn-timeline`; filter dropdowns `#era-dropdown-*`,
`#instr-dropdown-*`; `#hover-popover` (`#hp-name`, `#hp-sub`).

**Owns:** `graph_view.js` (~2060 ln) — cy init, filters, selection, labels.
`timeline_view.js` — timeline layout + decade ruler (`#timeline-ruler`).

**Entry points:**
- `const cy = cytoscape({...})` (graph_view.js:160) — instance created at
  load; node/edge styling, instrument glyphs (ADR-172/173), era colors.
- `selectNode(node)` — canvas tap handler → §2.
- `orientToNode(nodeId)` / `focusNode(node)` — camera control.
- Layouts: `applyTrinityTriangleLayout()` (**base layout**, `currentLayout =
  'trinity'`); `applyTimelineLayout()` + ruler (timeline_view.js);
  `relayout()`; `vpToggleTimeline()` (raga_wheel.js) flips between them.
- Filters: `buildFilterDropdowns()` / `applyChipFilters()` /
  `clearAllChipFilters()`; content-bearing dimming via `_contentBearingIds`
  (ADR-055).
- Overlay chips: `scheduleCyChipSync()` / `_syncOverlayChipPositions()`
  (ADR-074); zoom-scaled labels `applyZoomLabels()`.
- Meta inspector: `openMetaInspector(type, dataObj)`.

**ADR-206 radio (graph half):** with radio on, a canvas node tap also calls
`Radio.onGraphNode(id)` — the station becomes that person with a default *reach*
(`recordings` / `bani` = them + direct `shishyasOf` / `lineage` = transitive /
`compositions` for a composer); `Radio.reaches(id)` lists the applicable reaches
with live counts and `Radio.setReach(r)` switches. With no node the station is the
Trinity's compositions plus Veenai Dhanammal's bani. Era / Instrument
(`activeFilters`) AND in and match the **lead** performer; `toggleFilterItem`,
`clearGroupFilter` and `clearAllChipFilters` call `Radio._changed()`; a background
tap calls `Radio.onGraphBackground()` (the station never touches
`activeBaniFilter`). **Radio mode never dims or fades the canvas** — the retired
pool rim / out-of-pool fade / accent-edge classes stay gone; the only radio
marks are the playing halo and the selection flow boundary. The halo is
`window.updateRadioHalo()` (`radio-playing`: pulsing `accentSub` underlay on the
current item's lead node, a forced label, static under reduced motion), driven
by the queue, radio on or off. The flow boundary is `window.renderRadioGraphFlow()`
into `#cy-radio-flow` (z 39, above `#cy`, below `#cy-labels`; rebuilt on
`Radio._changed`, synced on cy pan/zoom/position/layoutstop): marching
`.radio-flow-dash` rings around the primary/secondary nodes from
`Radio.flowScope()` and the same marching dash along the station edges whose
endpoints are in `edgeNodes` — the whole downstream tree for `lineage`, the
direct shishya edges for `bani`, Dhanammal's bani for the default station, and
no edges for `recordings` / `compositions`. Radio off or the wheel view clears
the overlay; reduced motion freezes the dashes.

**State globals:** `cy`; `currentLayout` ('trinity'|'timeline', declared in
timeline_view.js, read by raga_wheel.js's `switchView`);
`_connectedNodeIds` / `_visiblyConnectedIds`; `_canvasFocusNodeId` (canvas-only
focus, cleared on background tap to restore the Trinity + Vina Dhanammal while
`_currentPanelNodeId` keeps the musician panel populated).

**CSS hooks:** canvas colors come from `THEME`/Python `graph_builder.py`
(`ERA_COLORS`, `INSTRUMENT_SHAPES`, `NODE_SIZES`) — change them in Python, not
JS. Overlay chips use chip classes. **View window (ADR-203):** the desktop layout is frozen — both sidebars are
permanent grid columns and `#canvas-wrap` is a bordered, rounded central bay
(`--frame-border-width` / `--frame-radius`, color `--border-strong`) that
fills the height between the top chrome and the viewport bottom. ADR-176 still
governs the dynamic top wall (`max(--chrome-top, --playlist-ui-bottom + gap)`),
so `media_player.js` `_syncViewTopInset()` publishes the playlist UI's live
bottom and a deepening editor pushes the view (and `#layout-controls-float`)
lower.
**(ADR-185:** the static `--chrome-top` now clears only the grand search bar
(desktop `56px`), and the ephemeral Playlist Bar is `display:none` when empty,
so `_playlistUiRect()` collapses to `null` and the view reclaims the second
band; `_renderPlaylistBar()` re-publishes the wall on every queue render.)
`mobile.js` `_refitViews()`/`window.refitViewWindow` re-run `cy.resize()`/
`cy.fit()` and `window.refitRagaWheel()` when a panel or the editor re-insets
it (the wheel's state-preserving redraw, so the open WDP survives).
**ADR-217 (desktop supersedes the dynamic top wall):** the frame runs from the
in-flow `#app-header` row to the in-flow `#app-footer` row (`margin-top: 0`);
its *bottom* wall rises by `--view-bottom-inset` (the docked video above the
footer bar), published by `_syncDesktopShellInsets()`. `--playlist-ui-bottom`
and the top wall above are mobile-only.

**Connects to:** shown/hidden by `switchView('graph')` in raga_wheel.js
(re-runs `applyTrinityTriangleLayout` on re-entry, calls `cy.resize()`); node
tap → `selectNode` → §2. Bani filter dims non-matching nodes.

**ADRs:** 018, 027, 028 (theme), 033/034, 044, 046, 055 (content-bearing),
058, 064/066, 068/069/070, 074 (DOM label chips), 078 (lecdem), 080/081, 086,
110 (composers as musicians), 114, 134, 137, 151, 163, 165/166, 172
(instrument glyphs), 173 (scholar cap), 176 (inset view window), 203 (frozen
desktop bays + framed central view).

---

## 4. Mela-janya view (raga wheel)

**Aliases:** raga wheel, mela wheel, melakarta wheel, mela-janya wheel, chakra
wheel, the wheel.

**DOM:** `#raga-wheel` (container; SVG built imperatively by `svgEl()`);
`#wheel-detail-panel` (**WDP** — the raga panel: mela chip + its janya chips);
`#wheel-comp-panel` (**composition branch card**, ADR-192/193 — the selected
raga's compositions as composition+composer pair rows, opened by clicking a raga
chip and placed beside that chip: outside the WDP's outward edge, vertically
centred on the chip's row); `#wheel-rec-panel` (**recordings leaf card**,
ADR-193 — the selected composition's recordings, placed outside the composition
card and centred on the selected pair row, opened by clicking a pair row); all
three child cards are **desktop-only** — on ≤768px a raga tap draws the
bani-flow panel instead; tooltip group. Permanent outer annotation: the
**mala** `#mela-mala` (population sketch D) — four bead orbits strung along
each mela spoke beyond the name chip (`janyas` · `compositions` · `recordings` ·
`lecdems`), each orbit log-scaled to its own largest count with a hollow ring for
none; the mela slot stays dark so the radio boundary keeps its contrast. The
existing mela hover gives the exact total plus the four counts. The WDP header's
close × is **retired**:
clicking outside the wheel closes the chain. Ring navigation is promoted out of
the card to a fixed canvas-frame dock, `#wheel-nav-frame` (`.wdp-nav` — up /
opposite / down), a sibling of the WDP cards inside `#cy-wrap` that never pans
with the wheel or travels with the WDP; it shows only in raga view and stays
live from the last selected melakarta after the panel closes (disabled keys
until one is selected). The header's top grid row carries the selected
melakarta's **arohana strip** (`.wdp-swaras`, grid row 1): interactive facet
buttons (`.wdp-swara`) grouped as |S|R2G2|M1|P|D2N2|, mirroring the wheel's
own rings — the R/G and D/N pairs are split-colour cells, M₁/M₂ is the
madhyama facet, and achala S/P are inert. Each part is tinted with the wheel's
own decode colour (`THEME.swara`), so the strip legends the lit rings; achala
S/P take the neutral chrome token. Clicking an active cell runs the same
action as clicking that facet on the wheel
(`_applyWdpSwaraFacet`: close the WDP chain, light the mela set, write the
Bani filter, tune radio, clear per-mela selection). Permanent centre
annotation: the 12-sector sruti pie (ADR-131 R3).

**Owns:** `raga_wheel.js` (~2890 ln) — **also owns view switching for the
whole app** (`switchView`, `_updateViewportToolbar`, `vpFit`, `vpRelayout`,
`vpToggleTimeline`).

**Entry points:**
- `window.drawRagaWheel()` — full redraw; computes `_wdpData =
  {janyasByMela, compsByRaga, melaByNum, populationByMela}`.
- **Population mala (sketch D):** `_buildMelaPopulation(...)` rolls each mela's
  janyas, canonical compositions, structured + media-track recordings, and
  deduplicated lecdems into its parent mela; `_melaPopulationFraction(count,
  maxCount)` applies the logarithmic scale and 12% non-zero floor;
  `_malaOrbitMaxima`, `_malaOrbitRadii`, `_malaBeadRadius` and
  `_renderMalaLayer` draw the four bead orbits (`.mala-strand`, `.mala-bead`
  with `data-mala-mela`, `data-mala-kind`, `data-mala-orbit`, `data-mala-count`,
  `.mala-bead-empty` hollow rings) in `#mela-mala`, in the outer garland beyond
  the chip tips, using
  `THEME.accentMatch` / `THEME.accent` / `THEME.swara.D1` / `--lecdem-glyph`.
  The decoding/mela radii were scaled down (madhyama 0.061 → mela 0.256, orbits
  0.434 → 0.491 of `minDim`) to fit the garland, and the inner ring label fonts
  (madhyama / cakra / ri-ga / da-ni) scaled down with them so cakra names stay
  inside their wedges; phone floors keep the swara labels legible (mad 7,
  cakra 5.5, ri-ga 7, da-ni 6, mela number 5.5) and the da-ni labels always
  render (no narrow-viewport gate); `_applyMalaFocus` dims non-selected strands
  in step with light-up/selection. On phones `_wheelInnerLayout(minDim,
  maxMelaChars)` returns a `< 1` compact `wheelScale` (1 on desktop) applied as
  one unit to the inner radii, `MELA_LABEL_GAP`, and all inner label fonts
  (including the mela chip `melaFontBase * wheelScale`) so the longest mela
  title clears the first bead orbit instead of crossing the population
  garland. The existing mela hover shows the total and all four exact counts.
- **Geometry core:** `polar(cx,cy,r,deg)`, `polarRad`, `sectorPath(cx,cy,r1,
  r2,start,end)` (annular sector), `solveRingLayout(opts)` — reuse these; never
  hand-roll wheel math.
- **Labels:** `_labelWithBg(layer, text, cx, cy, fontSize, extraAttrs,
  clickHandler)` — all text goes in `_labelLayer` (top-most `<g>`);
  `_bringLabelsToFront(vp)` after draws. The swara ring labels live in their own
  sibling groups (`data-ring="riga-label"`, `data-ring="dani-label"`, keyed
  `data-cakra` / `data-mela`, `data-orig-opacity: 1`), decoupled from the dimmed
  band groups (`riga` 0.62 / `dani` 0.50), so their cream `THEME.fg` fill is
  never multiplied by band opacity; each wears a `THEME.bgDeep` halo
  (`paint-order: stroke`, 0.25em) like the mela numbers.
- **Mela-ring navigation frame:** `_buildWdpNav(melaNum)` renders the gamepad
  cluster (`▲` up, `▼` down, `⇄` `_melaOpposite` n±36 — same ri-ga/da-ni, other
  madhyama) and `_renderWheelNav(melaNum)` mounts it in the fixed
  `#wheel-nav-frame` dock outside the raga panel; `_wheelNavMela` remembers the
  last selected melakarta so the keys stay live after the WDP closes, and render
  idle disabled keys before any selection. The up/down keys are
  **screen-relative**, not ring-relative: the ring runs clockwise from the top,
  so melas 1–36 (right half) walk `_melaPrev` on ▲ and `_melaNext` on ▼, while
  37–72 (left half) invert that — ▲ always lifts, ▼ always drops. Each key calls
  `_navigateToMela(n)`, which re-fires that mela's own `.mela-node[data-mela]`
  click so highlight, spine light-up and the bani filter stay in step with a
  pointer tap; a target with no raga disables the key. The raga panel header is
  a full-width 3-row grid (`#wheel-detail-panel .wdp-header`: arohana strip,
  mela chip, mela info) with no nav column.
- **Arohana strip:** `_buildWdpSwaras(melaNum)` renders the header-top group of
  `.wdp-swara` facet buttons (`wdp-swara-facet` active / `wdp-swara-achala`
  disabled); `_melaArohana(melaNum)` derives the five grouped cells (|S|R-G|M|P|
  D-N|) from the mela tuple (`_melaToTuple`, ADR-124), resolving the R/G and
  D/N pair indices via `_PAIRS` and colours from `THEME.swara`. Both are called
  from `_openWheelDetailPanel` for a melakarta raga only. Active buttons call
  `_applyWdpSwaraFacet(cell, melaNum)`, which mirrors the wheel's ring click
  handlers for `riga`, `madhyama` and `dani` (`_closeWheelDetailPanel`,
  `_lightUpMelas`, `applyBaniFilter`, `Radio.onWheelFacet`,
  `_litMelaId = null`) and then calls `_zoomWheelToFacet(kind, val, melaNum)` to
  animate pan/zoom onto the highlighted selection: `_facetZoomRegion` returns
  every lit sector — the selected hemisphere for madhyama, both 30° cakra
  wedges (one per hemisphere) for riga, and all twelve 5° spokes (one per cakra
  wedge) for dani (radial extent to `rMela * 1.04`); `_sectorBounds` samples
  each annular sector's bounding box and the union is fitted, so paired facets
  frame both halves of the wheel. The fit is clamped by `_clampScale()`,
  centred in the SVG viewport, honours reduced motion, and reuses the shared
  `_animRafId` slot. `RagaWheel._geometry` carries
  `rMadhyama` / `rCakra` / `rRiga` alongside `rMela` / `rDani` / `rHub`.
  Achala S/P are disabled because they have no ring facet. Each `.wdp-swara-part` carries the
  wheel's solid swara fill at the ring's own band opacity (ri-ga 0.62, da-ni
  0.50, madhyama 0.80/0.40) while the glyph stays cream `THEME.fg` with a
  `THEME.bgDeep` text-shadow halo, matching the wheel's ring labels; achala
  S/P keep the neutral `THEME.fgMuted` hue at low opacity.
- **Expansion chain:** `_expandMela(vp, svg, raga, melaAngle, …)` →
  `_expandComps(vp, svg, janya, …)` → `_expandMusicians(vp, svg, comp, …)`;
  `_collapseAll(vp, melaByNum)`.
- **WDP (telescoping three-card chain, ADR-192/193):** `_openWheelDetailPanel(raga)`
  builds the raga panel (mela + janyas, no comps); `_wdpSelectJanya(raga, chipEl,
  suppressFilter, activeCompId)` opens/closes the composition card and populates
  the bani filter; `_openCompPanel(raga, activeCompId)` renders composition+composer
  pair rows via `_wdpRenderCompRows` (opening the recordings leaf for a permalink
  `activeCompId`); `_wdpToggleCompItem` → `_openRecPanel(item, ragaId, rowEl)`
  builds the recordings leaf by re-representing the §1 Bani-flow trail
  (`_wdpBaniTargetFor` → `window.buildRecordingsTrail(type, id)` → the shared
  `_collectTrailRows` pipeline, rendered into `<ul class="trail-list">`), so the
  leaf's musician/composer chips and play/enqueue controls are the panel's own; the
  composition chip in the leaf header opens the subject in Bani Flow;
  `window._closeWheelCompPanel()` clears the composition card + leaf;
  `window._closeWheelRecPanel()` clears the leaf;
  `window._positionCompPanel()` / `window._positionRecPanel()` anchor each child
  beside the previous card's selected chip/row (outward edge + `_WDP_COMP_GAP` /
  `_WDP_REC_GAP`, vertically centred on the measured screen row, clamped to the
  view window; re-run on list/panel scroll; no-op on ≤768px);
  `_panChainIntoView()` nudges the wheel pan so the whole open chain stays
  inside the visible window between the two sidebars;
  `window._closeWheelDetailPanel()` clears all three;
  `_positionWdpAtMela(melaNum)`, `_animateWheelToMela(melaNum, ms)` — on
  ≤768px the latter reserves the docked nav rail's footprint so the centred
  WDP lands just left of the operator frame instead of under it.
- **Light-up API:** `_lightUpMelas(melaNumbers, strokeHint)`,
  `_lightUpSpineForMela(M)`, `window.lightUpSpine(ragaId)`,
  `window.clearWheelLightUp()`. The label groups are dimmed with the bands by
  the `[data-ring]` sweep and restored alongside them (`riga-label` /
  `dani-label` → opacity 1); `_clearWheelLightUp` restores them from
  `data-orig-opacity`.
- **Sync:** `syncRagaWheelToFilter(type, id)` (reads bani filter),
  `window.syncWheelFromBaniSubject(type, id)`, `orientRagaWheel(type, id)`,
  `window.refitRagaWheel()` (state-preserving redraw for the ADR-176 refit).
  `_triggerMelaExpand` flags `window._wheelPreviewNoPanel` around its
  synthesized mela click, so the mela handler's mobile panel-dismissal
  (`setPanelState('IDLE')`) is skipped for programmatic sync/refit clicks —
  otherwise a refit would withdraw the panel that just opened.
- **ADR-206 radio (wheel half):** `window.melasForFacet(kind, val)` is the one
  mela-set helper (madhyama / cakra / riga / dani / mela) shared by the ring
  handlers, `applyBaniFilter`'s swara branches and radio; a da-ni cell lights the
  **12** melas it selects. Each user click (ring, mela slot, WDP mela/raga chip,
  composition row, background) calls `Radio.onWheelFacet(kind, val)` /
  `Radio.onWheelBackground()` — a no-op with radio off or under
  `_wheelPreviewNoPanel` (programmatic expands never edit the station). Radio
  facets narrow if the intersection is non-empty, else restart (`Radio.applyFacet`);
  with radio on the light-up shows the station's mela set. Layers in the viewport
  between the mela ring and `_labelLayer`, above `#mela-mala`:
  `window.renderRadioDial()` (`#radio-dial` — accent arc + log-scaled tick per
  station mela), `window.updateRadioNeedle(immediate)` (`#radio-needle` —
  hairline from the hub to the current queue item's mela, `.radio-current-slot`
  outline; shown radio on *or* off, dims to 45% when not playing, no glide under
  reduced motion), and `window.renderRadioWheelFlow()` (`#radio-flow` — a
  `THEME.bgDeep` casing under the marching `.radio-flow-dash` boundary around
  the station's mela runs from `Radio.melaRuns(Radio.facetMelas())`, tightened to
  just outside `R_MELA`; the Whole wheel station animates both rims of the mela
  ring; radio off clears it; frozen under reduced motion). A fourth layer,
  `window.renderRadioWheelBoxFlow()` (`#wheel-radio-flow`, an SVG overlay inside
  `#cy-wrap`, z 69 above the WDP chain and below the sruti modal), extends the
  same marching casing + dash wire onto the live selection chain that actually
  feeds the filter (`Radio.wheelBoxScope`): the whole `#wheel-detail-panel` for a
  mela facet, the selected `.wdp-chip.wdp-raga.wdp-selected` raga chip plus
  `#wheel-comp-panel` for a raga facet, and the active `.wdp-comp-row.wdp-active`
  row plus `#wheel-rec-panel` for a composition facet; recomputed on every
  open/close/select hook, scroll, pan/zoom frame and resize. All four are rebuilt
  by every `drawRagaWheel` and on `Radio._changed`; `RagaWheel._geometry` carries
  `rHub` / `rDani` for them.
- **View switching:** `switchView('graph'|'raga')`, `showRagaWheel(skipDraw)`,
  `hideRagaWheel()`, `wheelFit()`.

**State globals:** `currentView` ('graph'|'raga'); `_wdpData`, `_wdpMelaNum`,
`_wheelNavMela` (last selected melakarta for the global operator frame),
`_wdpCorner`, `_wdpCompRaga` (ADR-192: raga id whose child comp panel is open),
`_wdpRecComp` (ADR-193: composition id whose recordings leaf is open);
`_expandedMela/_expandedJanya/_expandedComp`; `_litMelaId`;
pan/zoom transform state (`_dragging`, `_gestureMode`, `_pinchStartScale`) —
mutated only via `_applyTransform()` (`window._wheelApplyTransform`).

**Navigation frame DOM/CSS:** `#wheel-nav-frame` (absolute, right-edge
vertically centred on `#cy-wrap`, z 68 — above the WDP chain 65–67, below the
sruti modal 70; `.wheel-nav-visible` toggled by `showRagaWheel`/`hideRagaWheel`)
contains `.wdp-nav` + `.wdp-nav-btn` (`.wdp-nav-up` / `.wdp-nav-opposite` /
`.wdp-nav-down`), built by `_buildWdpNav` through `_renderWheelNav`, which
preserves focus across re-renders. Idle frame carries `.wdp-nav-idle`. The
`.wdp-close` class survives for the composition and recordings child cards only.
The arohana strip is `.wdp-swaras` (header grid row 1) + `.wdp-swara`
buttons + `.wdp-swara-part` split halves — layout in `base.html`, swara hue
set inline from `THEME.swara`. The raga-panel
header is a **uniform 1×3 grid**; the three rows (arohana strip, mela chip, mela
info) take one shared height, `--wdp-head-row` (26px), on desktop and mobile
alike. The mobile 44px `button` touch-floor includes `.wdp-nav-btn`, with
`#wheel-nav-frame .wdp-nav-btn` explicitly 44×44, and excludes `.wdp-swara` so
the dense arohana cells keep the 26px row instead of overflowing onto the mela
chip. `_computeWheelZoomMax()` gives phones a `minDim / 120` cap (clamped
2.5–4×) for deep swara-ring zoom; `_wdpVisualScale()` holds the WDP at natural
size on ≤768px so a fixed card always leaves canvas real estate to pinch back
out from. Desktop keeps the WDP-width cap.

**CSS hooks:** SVG colors from `THEME` (e.g. `THEME.bgPanel` via
`getCakraColor`) and chip tokens via `_readChipTokens()` /
`_readChipSpacingK()` — never hardcode hex in wheel code. The permanent
`#mela-mala` uses `THEME.borderStrong` for the spoke threads and hollow rings,
four kind colours from `THEME`/`--lecdem-glyph`, and `pointer-events:none` so the
existing mela hit target owns hover/click. The wheel is drawn
into the same inset view window (ADR-176); `mobile.js` `_refitViews()` calls
`window.refitRagaWheel()` after a panel re-insets the SVG. ADR-193: the
recordings leaf tree carries `class="trail-list"`, and `#wheel-rec-panel` is
added to the ADR-180 `:is(#left-sidebar, #right-sidebar, …)` ribbon rules, so
leaf rows inherit the panel's per-row horizontal scroll with the play/enqueue
column pinned; detail-panel `.wdp-body`s set `overflow-x: hidden` so the scroll
lives on the row, not the card.

**Connects to:** `switchView('raga')` re-applies `activeBaniFilter` (§1) via
`syncRagaWheelToFilter`, resolves `window._pendingWheelSubject`, and draws so
`window._pendingWdpPlayback` (permalink) can restore. `_expandMusicians` opens
the musician panel (§2). Sruti pie plays drone via `openPlayer`/`closePlayer`
(§5).

**ADRs:** 023 (three-view selector), 025 (bani↔wheel sync), 030, 035, 073,
093, 096, 123/124/126, 131 (sruti pie, R3), 132, 140 (WDP anchoring), 151
(permalink), 169 (tanpura glyph), 176 (inset view window), 192 (telescoping
raga panel + composition child panel), 193 (composition composer pair +
recordings leaf card).

---

## 5. Media player (+ queue / playlist)

**Aliases:** media player, the player, now playing, playlist, queue,
"Up Next", mini player.

**DOM:** players are **dynamically created** — no static root. Desktop: fixed,
docked `.media-player` (spawned at `nextSpawnPosition()`, z-order via
`bringToFront`/`topZ`; ADR-183: not draggable or resizable). Mobile:
docked `.media-player.full-mobile` (ADR-207; the ADR-043 `.mini` strip is
**retired** — ADR-175). **ADR-217 (desktop):** the Playlist Bar is the centre cell of the
`#app-footer` row and `#pb-now-playing` rides inline in it; the content video
docks at the foot of the centre column, directly above the bar
(`_dockPlayer`: `top = pr.bottom - ph` when `_desktopShell()`), and the view's
bottom wall rises by its height (`--view-bottom-inset`). The desktop bar carries
**no vertical padding** (`padding-top/bottom: 0`) so the now-playing rail spans
the whole 30px inner box: the 3px hover scrollbar reserved by `overflow-x: scroll`
plus a 20px chip would otherwise overflow the 22px padded rail and `overflow-y:
hidden` would clip the chip's bottom border. The rail also rides `overflow-x:
auto` (the single-row pitch reservation is unnecessary there), so the chips are
centred exactly when they fit and the slim hover bar appears only on overflow.
The ADR-209 stack
below is now **mobile-only**. **ADR-209:** the Playlist Bar always persists at the top
and `#pb-now-playing` (the info rail) always persists as its own row beneath it.
While a content video is shown it hangs between them: play bar → video → info.
Minimizing hides only the video, leaving both rows in place so controls never
shift: play bar → info. The player itself carries no overlay controls. Chrome: bar
(`buildPlayerBar`), chip rail (`buildPlayerRail`), tracklist (`.mp-tracklist`,
opens upward `bottom:100%`), the Playlist Editor modal
(`.mp-queue.playlist-editor`, hosted by `#help-dialog` — ADR-195), video wrap
(`.mp-video-wrap`), copy toast
`#mp-copy-toast`. **Now-playing:** `#pb-now-playing` is the live chip rail in
the persistent Playlist Bar; the retired `.mp-now-playing` video placard is
gone. The grand search is the static
`#search-bar` (`#track-search-input` + `#track-search-dropdown`) at the top of
the viewport.

**ADR-175 / ADR-183 / ADR-195 — the playlist row is king:** content players are
**bare** (`.media-player.bare`: the video surface only; **no** `.mp-bar`, drag
handle, resize grip, identity rail, ✕, minimize or fold-cue). Identity lives in
the Playlist Editor row; the current row owns the transport (`.mp-queue-play`;
play↔stop via `_pbStopCurrent`). Volume lives on the Playlist Bar alone
(`#pb-volume` → `_setPlayerVolume`); editor rows carry no slider. **ADR-197 (supersedes ADR-184's per-row operator
clause):** only the **playing row** owns the operator set (`.mp-queue-op` copy
/ permalink / watch → `_copyMediaLink` / `_copyMediaPermalink` /
`_openMediaOnYouTube`, the row's own track); a non-playing row is play · remove
only, so the playlist contents stay readable on a phone. No queue row carries a
`+` — the row already *is* a queue item, so enqueue-into-self is retired
(`_buildPlusBtn` remains on the not-yet-queued lists: trail, recordings,
grand search, tracklist). Copy's tooltip reads **Copy YouTube link**; permalink
is the TiddlyWiki-style **#** glyph (still `Copy permalink`). The bar's operator glyphs are shared with the queue row
verbatim: YouTube sprite (`_ICON_PLAYER_WATCH`), copy (`_ICON_PLAYER_COPY`), and
`#` permalink. **ADR-188:** `#pb-play`
is a play/pause toggle (`❚❚` while the current item sounds, `▶` otherwise,
`_pbPlayPauseCurrent`) and `#pb-stop` is a dedicated, non-toggling stop; the
current row carries the same toggle plus an `mp-queue-stop` button (styled by
the bar's `.pb-btn`, so both stops read identically). `_applyPlayPauseButton()`
renders the glyph/aria/title for every toggle; controller `play` / `playing` /
`pause` events call `_syncPlaybackState()` so autoplay and Plyr's own controls
(not only the bar button) keep `#pb-play` and the current editor row in sync. **ADR-221 (mobile):**
both Stop buttons are hidden; a touch/pen hold (≥550ms) on `#pb-play` or the
current row's `.mp-queue-play` stops (`_bindLongPressStop` → `_pbStopCurrent`,
"Stopped" toast; the trailing click is swallowed by `_consumeLongPress()`), and
their titles end "· hold to stop". Bar buttons are gapless cells
`min(44px, (100vw − 32px) / 8)` wide; editor row actions are 44×44 with Remove
after the gutter. **ADR-209:** the player's own overlay controls (chevron, close, external-play,
copy, permalink) are **retired** — all of them live on the Playlist Bar
(`#pb-video-toggle`, `#pb-stop`, `#pb-watch`, `#pb-copy`, `#pb-share`).
**ADR-195:** the bar is
a passive face — it shows the current item's operators (`#pb-copy` / `#pb-share`
/ `#pb-watch` / `#pb-video-toggle` / `#pb-volume`, `#pb-play` / `#pb-stop`)
whenever the queue is non-empty; the ADR-175 parent-inherits rule is retired
(editor and bar no longer share a band). `.mp-queue-collapse` (per-row) and
`#pb-editor-toggle` (bar chevron) are both retired. Utility players
(sruti/tanpura) keep `.mp-bar` and their own drag/resize. `_dockPlayer`
magnetically rests a player **under the persistent `#playlist-bar`**
(`_playlistUiRect` = the bar alone — the modal editor no longer unions in) —
and is the only placement path
for content players (ADR-183; `_snapPlayerIfNearBar` still serves the utility
players' drag release). `_syncPlaylistStack()` toggles `body.video-docked`,
keeps the play bar at the top, docks the player below it while shown, and
places the info rail beneath the video (or directly beneath the play bar when
the video is minimized). **ADR-176 (non-overlap
contract):** the four app-level surfaces — left
sidebar, right sidebar, playlist UI, and every floating player — must never
overlap. `_uiObstacleRects()` unions the two open sidebars (`_openSidebarRects`)
with `_playlistUiRect()`; `_resolveNonOverlap()` is the pure nearest-free-spot
solver; `_avoidUIOverlap()` clamps a drag; `_repositionPlayers()` re-runs on
viewport resize, drawer class flips, transform settle, and bar resize (guards
installed by `_installPlacementGuards`); `_clampPlayerWidthToColumn()` caps the
width-matched player to the free column via `max-width`. **The player observes the
Playlist Bar's left inset on both sides** — `_columnBounds()` intersects the
parent box with `_playlistUiRect()`, then mirrors the left (view-selector) inset
on the right. That protects the withdrawn musician panel and its bottom-right
toggle just as the left inset protects the bani-flow toggle; the help button's
narrower top-right inset is deliberately not the player's limit. `_playerMatchWidth`
always keeps the player flush with the playlist UI width (ADR-183: no user
resize). z-order: players `≤700`, `#playlist-bar` `750`, modals
`1000+` — the geometric constraints, not z, are what guarantee non-overlap.
The `.mp-tracklist-toggle` (burger) is retired — the Playlist Bar editor owns
list navigation.

**ADR-190 / ADR-198: the search field is ONE component, one shell.**
`#search-bar` is now the app's only search surface (the panel searches were
retired in ADR-198). It keeps the `.search-field` contract: raised
`--search-bg` surface, `--search-border` hairline, `--search-radius` (8px),
`--search-height` (32px), accent ring on `:focus-within` (`--search-ring`),
the shared `#icon-search` sprite glyph (`.search-glyph`, accent on focus), and
a `.search-clear` ✕ revealed by `:has(.search-input:not(:placeholder-shown))`
(delegated handler at the end of `search.js`). The inner `.search-input` is
borderless and transparent — the shell is the field. `#search-bar` overrides
only reach (fixed placement, drop shadow, taller dropdown). The two panel
content filters reuse the same shell as `.search-field.filter-field` (accent
frame, solid accent glyph cap holding the `#icon-filter` funnel, shared
`.search-clear`); only the glyph and the panel-reach type scale differ. A new
search surface must adopt the same three parts.

**ADR-184: the grand track search.** `#search-bar` occupies the old top slot
(mobile `52px` / `112px`; **ADR-217 desktop:** the centre cell of the in-flow
`#app-header` row, flush with the view frame's edges; the editor bar moved to
the `#app-footer` row). `search.js`'s grand-search IIFE indexes every recorded performance
(`perfToPerf`) **and** every `musician.youtube[]` recital track (host entry
preferred; accompanist cross-links dropped by `media_key`). Matching is
word-prefix over dots-fused initials (so `tm krishna` matches T.M. Krishna but
not the `tm` inside `atma`); when the whole query is a prefix of one entity name
the results narrow to that name (`_getIndex`, `_entryFromPerf`,
`_entryFromTrack`). Each result row (`.track-result`) is the shared chip strip +
**play** (`MediaQueue.playContent`) + **enqueue** (`MediaQueue.addItem`).
**ADR-205:** a row is a compact single line — the play/enqueue pair is icon-
sized on desktop (**ADR-221:** 44×44 cells on mobile, a 44px row pitch; the row
background still plays) — and the strip's horizontal scrollbar stays invisible until the
pointer is over it or it is being thumbed (`.is-scrolling`, set by
`search.js`).
**ADR-208:** the row's chip order follows the query intent, classified from
role-scoped match surfaces (`musician` / `raga` / `composition` / `composer`)
kept outside the public `TrackIndex` entry shape: musician queries order
musician → raga → composition → composer; raga queries raga → composition →
composer → musician; composition queries composition → raga → composer →
musician; composer queries composer → composition → raga → musician; unrelated
queries fall back to the default order. `search.js`'s `_buildSearchRowChips`
emits the present chips in that order (using `_buildComposerResultChip` /
`buildComposerChip`), so every row with a composer shows a `.composer-chip`.
The shared `_buildQueueRowChips` and queue/player rows are unchanged.
`#track-search-dropdown` is scrollable and sits above players (bar `750`,
search `751`, dropdown `10` inside it). ADR-190: the dropdown anchors to the
`.search-field` shell (4px below it, same `--search-radius`).

**ADR-184 (ephemeral results):** the dropdown is a temporary overlay, never
chrome. It dismisses on every commit — **play**, **enqueue**, any **chip**
follow-through, and any press outside `#search-bar` (`_dismiss` / `_close`;
the outside listener is capture-phase so it fires even when the pressed element
calls `preventDefault()` on mousedown to hold focus). Committing a result
(play, enqueue, Enter, or a chip follow-through) clears the field before
dismissing, so navigating away leaves no leftover query; only an outside press
keeps the query and re-focusing/clicking the field recalls the same results
(`_reopen`). The list must never stay open over the panel, wheel or graph it
just revealed.

**ADR-223 (search-first header):** `#search-bar` wears an accent frame and a
solid accent cap (`.search-glyph`, a `<label>`, inked `--on-comp`) on every
viewport; solid accent fill in the header belongs to search alone. On phones the
field sits permanently in the 52px `#app-header` row. Focus adds
`body.search-open`: the view selector, palette and info hide, the field fills
the row and `#search-close` (`.search-close`) appears; results open from the
header's bottom edge. `_openBar` / `_closeBar` never touch `--chrome-top`, so
the view behind does not move. `_dismiss` calls `_closeBar`, so play, enqueue,
chip follow-through, Escape and outside press all return the field to rest
(query kept only after an outside press; cleared after any result commit,
Escape and `#search-close`). `_syncPrompt` swaps
the short resting placeholder for a fuller one. The input is 16px on phones
(iOS zooms below that). Palette dial and info ring are both 24px outside.

**ADR-175 / ADR-195: the persistent Playlist Bar** is the thin band below the
search bar (**ADR-185: ephemeral — `display:none` when the queue is empty, so
the second band is reclaimed; it appears only with ≥ 1 item**):
`#playlist-bar` (app chrome; **ADR-217 desktop:** the `player` cell of the
`#app-footer` grid, which reuses `#main`'s `--shell-columns`, so it and the
width-matched docked player span exactly the view frame and never occlude a
sidebar — the old `body:has(... .drawer-open)` clamps are retired; **ADR-200:** on mobile it
rides the chrome line under the search bar (`top: var(--chrome-top)`) at
`z-index: 210`, below the drawers (220) so an open panel draws over it — the
"nothing occludes the bar" guarantee is desktop-only, and the bar stays above
the mobile player (205) and the scrim (199))
with `#pb-prev` / `#pb-play` / `#pb-next` / `#pb-stop` (`#pb-transport`),
**`#pb-count`** (`x / y`, a `<button>` that toggles the Playlist Editor modal —
the only editor control; the chevron `#pb-editor-toggle` is retired), and the
current item's operators `#pb-copy` / `#pb-share` / `#pb-watch` /
`#pb-video-toggle` / `#pb-volume`. **`#pb-now-playing`** carries the current
item's chips between the fixed transport and operator groups. It is the only
flexible child, uses a single-line horizontal scrollbar, and leaves every
button statically placed. On mobile it wraps into a thin, full-width second
row below the controls. `_renderPlaylistBar()` rebuilds it from
`_buildQueueRowChips(item, activeChapter)` only when the item/chapter changes,
so unrelated refreshes preserve the reader's scroll position. The old
`#pb-summary` and video chip placard remain retired. The Playlist Bar's
volume slider is the only in-app volume surface: it sets the current player's
output level via `_setPlayerVolume` and is persisted across queue items
(`_volumeLevel`); `_syncVolumeControls` mirrors it on that slider and disables
it for volume-less (iframe) providers. The track's filled (left) portion is
painted accent via the `--vol-fill` custom property set by `_syncVolumeControls`.
**Mobile:** the bar drops `#pb-volume` (no room at phone width; volume stays
controllable in the video itself). **ADR-184:** the ADR-162 "Up Next" head
(`.mp-queue-head`) is retired — the editor is the list alone. **Chip geometry:**
the editor rows keep the single-line scroll (`#hd-body .playlist-editor .mp-queue-chips`
— ADR-196 supersedes ADR-195's chip-wrap clause). The bare-label fallback
(`_buildQueueRowChips`'s `.yt-label-chip`) is overridden in the queue-row and
search-result contexts to the same natural-width, centred chip contract, so a
label item never balloons a row/bar height.

**ADR-196: a playlist row is capped at two lines.** `_renderQueuePanel` builds
each row as exactly two non-wrapping flex groups — `.mp-queue-meta`
(grip · reorder · chips) and `.mp-queue-actions` (play · stop · operators ·
video-toggle · remove, with the copy / permalink / watch trio present only on
the current row — ADR-197). The outer `.mp-queue-item` (`flex-wrap: wrap`) can
wrap only *between* the groups, so the row is at most `metadata + actions`.
Desktop: `.mp-queue-meta { flex: 1 1 0 }` yields width so the current row
collapses to the non-current single-line form, and the Playlist Editor modal is
anchored between the two permanent bays (`#help-dialog:has(.playlist-editor)`:
`left: var(--left-panel-width)`, `right: var(--right-panel-width)`,
`width: auto`) so it snugly fills the main panel column without infringing
either panel. Mobile (≤ 768px): the two desktop groups are lifted with
`display: contents`. The current row keeps chips on line one
(`#hd-body .playlist-editor .mp-queue-chips` order `-1`, `flex: 0 0 100%`)
and grip · right-justified actions on line two (`.mp-queue-current
.mp-queue-play { margin-left: auto }`). A non-playing row becomes a two-row
grid: `.mp-queue-item:not(.mp-queue-current)` puts `grip` in a left indent and
`.mp-queue-chips` spanning both rows as two `.mp-queue-chip-row` scrollers (JS
splits the chip fragment in half for non-current rows; `.mp-queue-chip-row {
display: contents }` otherwise), while `play` sits right-justified immediately
left of `remove` on the lower line. The per-row ▴/▾ reorder buttons are retired
(ADR-213); dragging the row is the sole reorder path.

**Now-playing identity (supersedes ADR-205's bar-summary retirement).**
`#pb-now-playing` names the sounding track even when the docked video is
minimized. It shares the queue row's chip builder and follows
`MediaQueue.activeChapter`; desktop keeps it inline and scrollable, while
mobile places it below the controls. Identity chips are no longer mounted on
the video surface. `_buildQueueRowChips` appends the composition's
`.composer-chip` (`buildComposerChip`) after raga and composition, so a
composed track's identity rail reads performer · raga · composition · composer
and the composer chip opens the composer's other works.

**ADR-222: offline archive source swap.** `templates/archive.js` owns
`window.Archive` (initialised on load, reads `?offline=1` set by
`bani-serve --offline`, fetches `/archive/manifest.json` once with
`cache:no-store`). `media_player.js` `mountPlayer()` is the single choke point:
in offline mode it calls `Archive.resolvePlayback(media)` and mounts a local
HTML5 `video` source (`provider:'video'`, url `/archive/media/...`) when a
verified entry exists, adds the non-flow `.archive-badge` ("offline copy"), and
otherwise (or on local `error` event, memoised via `Archive.markFailed`) shows
the `.archive-unavailable` notice and returns null — **strict mode never mounts
a YouTube source**. The logical MediaRef / `mediaKey()` stay `youtube:<id>`, so
queue identity, radio, search, playlists, permalinks, chapters, `startSeconds`,
and copy/share/watch links are unchanged (share/copy still point at YouTube).
The HTML5 `<video>` has a real volume API, so `#pb-volume` stays enabled
(`_syncVolumeControls` already keys off `controller.getVolume()`). Native
`<video>` fallback exists if Plyr is absent; raw-iframe fallback uses the
resolved playback source only.

**ADR-209: Plyr-only controls — bottom play/seek row, bottom-right volume stack.**
The retired ADR-194 operator rail (`.mp-player-ops`) and window controls
(`.mp-player-controls`) are replaced by the Playlist Bar operators above. The
player's only chrome is Plyr: `.mp-video-wrap.mp-has-plyr .plyr__controls`
overlays the whole frame; `[data-plyr="play"]`, `.plyr__time` and
`.plyr__progress__container` run horizontally along the bottom edge. At the
bottom-right, `.plyr__volume` stacks the mute toggle above a taller vertical
volume slider (`writing-mode: vertical-lr`, bottom-up fill gradient; 140px
desktop, 100px phone, 76px ≤360px) with a gap between them, and
`[data-plyr="fullscreen"]` sits below it at the bottom-right corner.
`.plyr__menu` (settings) sits at the bottom-left corner just above play
(ADR-220), leaving the right vertical exclusively to the volume group; its
popup opens upward anchored to the button's left edge. The operator glyphs
remain the queue row's (`_ICON_PLAYER_WATCH` / `_ICON_PLAYER_COPY` /
`_ICON_PLAYER_PERMALINK`).

**ADR-186: the chevron video toggle.** Minimizing a content player hides the
whole docked window (`display:none`); the Playlist Bar's `#pb-video-toggle` and
the current row's `.mp-video-toggle` are the always-reachable way back, placed
next to the play / copy / share / watch operators (bar inherits the row's set,
per ADR-175). `_videoVisible()` reads the current instance's display state;
`_toggleVideoVisibility()` calls `_toggleMinimized` (desktop) or the mobile
expand/collapse pair, then `_refreshQueuePanels()` re-renders both faces. Pressed
(`aria-pressed="true"`) = video shown. Minimize and maximize share ONE chevron
icon: the player controls' `_ICON_PLAYER_MIN` points down while the player is
shown and flips to `_ICON_PLAYER_MAX` (rotated 180°) while it is hidden;
`#pb-video-toggle` and `.mp-video-toggle` use the same two constants. The old
film-strip glyph is retired. `.mp-toggle-btn` supplies the depressed state
(ADR-161).

**ADR-204 / ADR-207: the bar is a large video toggle.** On desktop and mobile
a press anywhere on `#playlist-bar` that is not a control (button, range input,
link, chip) calls the same `_toggleVideoVisibility()` primitive, so the whole
bar is the show/hide hit target — useful for clearing the video to read behind
it and restoring it without finding the film-strip button. `_onPlaylistBarClick`
applies on both platforms; controls keep their own handlers. The bar's
`cursor: pointer` signals the non-control surface; accessible activation
remains the `#pb-video-toggle` chevron button.

**ADR-207 / ADR-209: the mobile video is docked to the Playlist Bar stack.**
The mobile `.media-player.full-mobile` is no longer a bottom sheet: it mirrors
ADR-183's desktop docked player, and ADR-209 places it below the persistent
play bar (`#playlist-bar`) and above the info rail (`#pb-now-playing`, flush
below). It matches the bars' 8px side insets and lets
the video take its natural 16:9 height through the shared `.mp-video-wrap` /
`.mp-has-plyr` rules instead of flex-filling a fixed sheet. Flow order is play bar → video → info rail → tracklist; the `.mp-full-handle`
drag handle and the desktop-parity `.mp-player-controls` / `.mp-player-ops`
overlays are retired.
Show/hide is the bar's `#pb-video-toggle` (chevron flips with
`_expandMobilePlayer` / `_collapseMobilePlayer`) or a non-control bar press.

**Owns:** `media_player.js` (~4740 ln) + `media_providers.js` (provider
registry: `parseMediaUrl`, `mediaKey`, `embedSource`, `resolveMedia` — ADR-154)
+ vendored Plyr (ADR-155: `window.Plyr`, local sprite).

**Entry points:**
- `openOrFocusPlayer(mediaArg, trackLabel, artistName, startSeconds,
  concertTitle, tracks, meta)` — **main desktop entry**; mobile funnels to
  `_openMobilePlayer(...)`.
- `createPlayer(...)` — builds the window; `mountPlayer(videoWrap, media,
  startSeconds, markerPoints)` — Plyr wiring, segment markers
  (`markerPointsFromTracks`, `segmentsToTracks`).
- `openPlayer(videoId, title, playerId, anchorRect)` / `closePlayer(playerId)`
  — *embedded* players (e.g. wheel sruti drone).
- **`MediaQueue`** (`window.MediaQueue`): `{items, index, active, currentKey,
  panelOpen, playlistId}` (ADR-164: source-playlist id for share-by-reference,
  dropped on any queue edit; `_pendingSeek` = one-shot permalink restore seek);
  `start(items, startIndex, opts)` (also `window.startMediaQueue`, which
  **ADR-221** wraps with a "Queue replaced · Undo" toast via
  `snapshot()`/`restore()` when a live, different queue is replaced; editor
  Remove goes through `_removeQueueItemWithUndo(i)`),
  `advance`, `jumpTo`/`previous`/`next`, `removeAt(i)`, `move(from,to)`
  (recomputes `index` from `currentKey` — the reorder precedent), `isCurrent`,
  `setPanelOpen`. **Invariant:** items' `media` must be MediaRef-normalised
  (`_normalize`) or `currentKey` silently breaks. The **ADR-195 editor
  entry points** are `_openPlaylistEditor()` / `_closePlaylistEditor()` /
  `_togglePlaylistEditor()` (host `buildQueuePanel()` in `#help-dialog`).
  (`_normalize`) or `currentKey` silently breaks.
- Queue UI: `buildQueuePanel()` / `_renderQueuePanel(panel)` /
  `_refreshQueuePanels()` (two-way binding — call after every mutation).
- **ADR-209 split chrome:** `_syncPlaylistStack()` (toggles body
  `video-docked`, positions the play bar / player / persistent info rail) and
  `_playlistInfoRect()` (the fixed bottom info rail's rect when split). ADR-194's
  `_syncPlayerOps` / `_buildPlayerOps` / `_syncPlayerOverlayInset` /
  `_pollPlayerOverlayInset` and `.mp-player-ops` / `.mp-player-controls` are
  retired.
- **ADR-175 Playlist Bar:** `_initPlaylistBar()` (mounts the bar, wires
  transport + `#pb-count`), `_renderPlaylistBar()` (mirrors MediaQueue into
  `#playlist-bar`),
  `_pbPlayPauseCurrent()` / `_pbStopCurrent()` / `_pbExpandPlayer()` (control
  handlers; ADR-188 makes the bar transport a play/pause toggle + a dedicated
  stop; `_syncPlaybackState()` mirrors live controller play/pause events onto
  the bar and current row). Content play routes through `Playlist.playContent` (alias of
  `MediaQueue`), so `openOrFocusPlayer` is the window primitive again.
- **ADR-186 video toggle:** `_currentPlayerInst()` / `_videoVisible()` /
  `_toggleVideoVisibility()` (bar `#pb-video-toggle`, current row
  `.mp-video-toggle`). ADR-204 routes non-control `#playlist-bar` presses
  through `_onPlaylistBarClick()` / `_isPlaylistBarControl()`.
- **ADR-176 advance/retarget (always know what is playing):** consecutive queue
  items that share one source video (every track of a concert) must NOT spawn a
  second window — `MediaQueue._open` detects an already-mounted same-`mediaKey`
  player and calls `_retarget(inst, item, ss)` (seek + adopt tracks/meta) in
  place. `_queueItemBoundary(instance, item)` = explicit `meta.end_seconds` or the
  item's next chapter; `_shouldAdvanceQueue(instance, sec)` makes the boundary
  **compulsory only when another item follows** (the last item runs on into the
  concert). While a last item runs past its own start, `_updateActiveSegment`
  publishes `MediaQueue.activeChapter`, which `_buildQueueRowChips(item,
  activeChapter)` renders into each editor row and `#pb-now-playing`.
- Row registration: `window.registerQueueItem(rowEl, getItem)` — how bani
  trail and recording rows become queueable; `collectQueueItems(rootEl)`.
- Chrome: `buildPlayerBar(...)` (transport buttons — new buttons go here),
  `buildPlayerRail(meta)` / `updatePlayerRail(...)` / `reflowRail(rail)`
  (now-playing raga/comp chips), `buildPlayerTrackList(...)`.
- Mobile: `_openMobilePlayer`, `_expandMobilePlayer`,
  `window._collapseMobilePlayer`, `showMiniPlayer`/`hideMiniPlayer`,
  `_swipeMobileTrack(direction)`; ADR-207/ADR-209 dock the video between the
  info bar and the play bar (`_syncPlaylistStack`).

**State globals:** `MediaQueue` (above); spawn/z state `nextSpawnPosition()`,
`topZ`; per-instance `instance.mediaKey`.

**CSS hooks:** `.mp-*` classes; `.mp-toggle-btn[aria-pressed="true"]` — the
reusable depressed-toggle primitive (ADR-161) for any state-holding button;
upward-surface pattern (`bottom:100%`, flip-down near viewport top);
`.mp-queue.playlist-editor` (the modal form rows) with `.mp-queue-grip` (a
compact six-dot handle; rows carry no ordinal badge) / `.mp-queue-dragging` /
`.mp-queue-drop-before/-after`.
**ADR-179:**
playlist-track chips are a single non-wrapping scroll line; a playlist row's
`.trail-acts` column stays pinned right.
**ADR-180:** a playlist is a header ribbon plus one track ribbon per entry
(the fold is retired); each track's `.mp-playlist-track-chips` scrolls and its
`.trail-acts` pins. **ADR-189:** a playlist row is scoped to the panel's
subject — `buildPlaylistRow(pl, context)` filters items by raga / composition /
musician; the row ▶ plays the subset while `+` enqueues the whole list, and
both are dimmed when their respective set is empty (ADR-199). The name reads
as a `.concert-title` (no pill),
tracks indent by `--hier-indent-step`, and the bare `ⓘ` (`.mp-playlist-info-btn`,
same glyph as every other info affordance) opens the full playlist in
`#help-dialog` as a `.playlist-info-card` with a **Play
all** `▶` / enqueue-all `+`.

**Connects to:** everything plays through here — trail play-acts (§1),
recording rows (§2), WDP playbacks (§4), sruti drone, tanpura (ADR-029).
`onEnded` → `MediaQueue.advance()`. `refreshPlayingIndicators()` syncs ▶
state across panels. Permalink (permalink.js) restores the open player **and
the queue** (ADR-164): `encodePermalink` emits an optional `q` block on the
v:2 state — `{pl, i}` for a saved playlist (id + cursor; reader rehydrates
from `playlists` via `_playlistToQueueItems`, degrades to single item on
missing id) or `{items, i}` for an ephemeral queue (compact refs,
hard-capped at `QUEUE_PERMALINK_CAP` = 20 with a surfaced truncation toast).
Playlist rows start the queue with `{playlistId}` so share-by-reference
kicks in; `t` stays top-level and seeks mid-item via `_pendingSeek`.

**Gotchas (from LEARNINGS):** queue UI only appears when `MediaQueue.active`
(correct-by-design, reads as broken); transformed ancestors break
`position:fixed` menus in the mini player (reparent to `<body>` — ADR-161);
desktop tracklist and queue are mutually exclusive (both open upward).

**ADRs:** 154 (providers), 155 (Plyr), 156 (spans), 157 (window reuse, queue
phase A), 158–160, 161 (toggle primitive, upward surfaces), 162 (visible
queue), 163 (playlists), 164 (queue permalinks), 165, 168, 170 (permalink),
176 (app-level non-overlap contract), 179 (single-line rows + shared action
column), 180 (ribbon rows, chevrons retired), 181 (transport buttons + left-aligned meta chips),
182 (themeable meta badges), 183 (fixed docked player; no drag/resize, editor
height cap), 184 (grand track search, thin editor bar),
185 (ephemeral Playlist Bar — hidden when empty, second band reclaimed),
189 (context-scoped playlist rows + ⓘ info dialog), 190 (shared search-field
shell, now grand-only), 194 (vertical operator rail on the video surface), 195 (Playlist Editor is a modal form — bar chevron
retired, `#pb-count` opens it; draggable rows), 196 (playlist rows capped at two
lines — meta + actions groups, chips scroll, mobile current wraps), 198 (panel
searches retired; nav/add move into the content-filter command row), 200
(mobile chrome line — drawers and the Playlist Bar ride the search bar's bottom
edge; a drawer covers the bar; the canvas still clears a live bar), 205
(compact search rows + scrollbar on inquiry), 207 (mobile docked video),
219 (mobile roll-down search drawer + header magnifier),
209 (split top chrome: info bar · video · play bar; player overlay buttons
retired; Plyr seek full-width with a taller vertical volume rail, bottom-right
fullscreen and top-right settings), 211 (wide desktop Playlist Editor modal,
mobile full-width chip row, bar-only volume, Plyr settings/fullscreen swap and
taller volume bar), 220 (settings button docks bottom-left above play, freeing
the right rail for volume alone), 212 (Playlist Editor fits the desktop main panel between
the bays; non-current mobile rows split chips across two indented rows), 213
(row ▴/▾ reorder buttons retired — drag is the sole reorder affordance), 214
(mobile row actions: play right-justified beside remove, current-row actions
right-justified), 215 (parent-concert disclosure in Playlist Editor rows —
clickable parent, indented concert tree, live playing/up-next flags), 218
(concert disclosure chip rides its own compact sub-row below the main chip line
on desktop and mobile instead of sharing the row / line 2).
AUDITs: 013 (chip pencil
leak), 014 (player-source coupling), 015 (mute click-pause), 016 (playlist
overlay), 018 (concert queue end boundary), 019 (trail end-seconds).

**ADR-215: parent-concert disclosure in the Playlist Editor rows.** A queued
item belonging to a concert recording resolves its parent (`meta.recId`, else a
media-key match against `recordings`) and renders `.mp-concert-toggle` as a
clickable parent entity. Pressing it toggles `.mp-concert-tree` under the row:
the full offset-sorted concert programme (all sessions), indented via
`--hier-indent-step` with a tree rail. Each track row renders the musician-panel
chip vocabulary through the shared `_buildConcertPerfChips` builder (raga ◈ ·
composition ♩/fallback label · composer ♯, also used by `buildConcertBracket`),
followed by the row's play (`MediaQueue.playContent` — starts that track
immediately) and `+` (`.mp-concert-track-add` → `MediaQueue.insertAfterCurrent`
— inserts it directly after the currently playing item without switching
playback). Rows mark the row's own track, queued tracks, and — on the current
row — the sounding track and the next track ("Up next", meta-badge flag) from
the live playhead, so a last-in-queue concert track running on into later
chapters shows what is coming. Open state lives in
`_openConcertTrees` keyed by recording + item media/offset and is cleared when
the editor opens fresh; live `_refreshQueuePanels()` re-renders preserve it.
Entry points: `_concertForQueueItem`, `_concertProgrammeFor`,
`_concertListingRows`, `_concertQueueItemFor`, `_concertLiveOffset`,
`_buildConcertPerfChips`, `_buildConcertListingTree`, `_buildConcertToggle`,
`_concertTreeKey`; queue mutation `MediaQueue.insertAfterCurrent(item)`. **ADR-218:**
every concert-backed row mounts the toggle inside a direct `.mp-queue-concert`
child of `.mp-queue-item` — a full-width (`flex: 0 0 100%`) compact sub-row
under the main chip line (desktop aligned under the chips past the grip). The
toggle is smaller/quieter than the identity chips (`--fg-muted`, reduced
secondary chip size). On phones the current row gives it its own `order: -1`
full-width line (chips → concert chip → grip/actions), and non-playing rows put
it in a third `concert` grid row beneath the two chip rows (tree on grid row 4),
so the two-line row contract stays intact. Queue producers
fill `meta.recId`; `+` playlist saves keep `recording_id`. The editor overrides
the preface's `#hd-body .raga-chip` / `.comp-chip` / `.musician-chip` sizing so
its app chips keep the exact panel geometry.

---

**ADR-206 (radio mode, chrome):** desktop — `#radio-strip` (**ADR-217:** a
child of the in-flow `#app-footer`, `display: contents` there — the pill sits in
the footer's `radio` cell and `.radio-body` becomes a full-width row above it, so
ADR-176 non-overlap holds by construction) holds the pill `#radio-toggle` (`.mp-toggle-btn`,
`aria-pressed`; D14: larger/bolder/brighter — 0.84rem, weight 700, `--fg` text,
1.5px border, 20px glyph, pill radius; when pressed the solid border turns
transparent and a `.radio-march-ring` dashed SVG rect occupies the same border
track — one outline, not two — and mobile `#tab-radio.radio-active` swaps its
top accent for the same ring); turning radio on expands it into the **station
strip**
(`.radio-body`: `.radio-chips` ribbon · `.radio-count` (`aria-live`) ·
`.radio-size` · `.radio-replace` (the persisted **Replace** checkbox, default on)
· `.radio-tune`, **Tune in** / **Queue all N**).
Chips: wheel facets (`×` → `Radio.removeFacet`), or the graph node chip (`▾`
opens the `.radio-reach-menu` listbox from `Radio.reaches`, `×` → default
station) plus era / instrument chips (`×` toggles the canvas dropdown item).
`body.radio-on` lifts `#mp-copy-toast` by `--radio-strip-h` on mobile; on
desktop (ADR-217) the toast and `.pc-notice` clear `--app-footer-h` and the
patch button is a footer cell. The toast message
is click-through even with `.has-action`; only `.mp-toast-action` accepts pointer
input, so a hidden action toast cannot leave an invisible input shield. Mobile (≤768px)
— the bay control is hidden; `#tab-radio` is the centre of `#mobile-tab-bar`
(Bani Flow · Radio · Musician): first tap = radio on + `#radio-sheet` (z 215,
between scrim 199 and drawers 220; the same `.radio-body`, stacked, re-mounted by
`mountBody`; no handle or intro — the sheet opens straight to the controls). The
tab is the sole maximize/minimize affordance: a tap with the sheet open minimizes
radio — folds the sheet **and turns radio off**; a tap on a folded (off) sheet
turns radio on and reopens it. `#mp-copy-toast` lifts above the open sheet by the measured
`--radio-sheet-h`, published on open/fold/remount/resize. A drawer opening (via
`mobile.js setPanelState`) also folds it with `Radio.foldSheet()`, but that fold
leaves radio on. Radio is a mode — on or
off. While it is on, `Radio.suppressesPanels()` is true, so a wheel raga / graph
node tap retunes the station instead of opening a drawer over the sheet; turning
radio off restores normal panels, and the bottom tab bar forces its own panel
open (folding the sheet, radio stays on). The
**Tune in** minimizes radio after it starts the draw (radio off: the strip hides,
the mobile sheet folds, panels return while the queue keeps playing).
Playlist Editor gains `.mp-queue-cmd` (`_renderQueueCmd`): provenance chips from
`Radio.provenance()` (else "Built by hand"), **Shuffle** (`MediaQueue.shuffle()`
→ undo) and, for a radio queue, **Re-tune** (`Radio.retune()`: redraws only the
upcoming items tagged with the last station; `MediaQueue.snapshot()` /
`restore()` back the Undo toast).

**ADR-206 (radio mode, sharing):** `encodePermalink` emits an optional `r` block on
v:2 **instead of** `q` when `Radio.shareState()` returns a recipe — i.e.
`MediaQueue.radioOk` (the queue is exactly one station's output: the first or
replaced tune-in started it, no append / edit / shuffle / re-tune since) *and*
replaying the seeded draws reproduces the queue key-for-key. `r = {v:'w',
f:[[kind,val]…], s, n, k, i}` (wheel) or `{v:'g', node, reach, era, instr, s, n,
k, i}` (graph). `permalink.js` calls `Radio.restore(r)`, which rebuilds the pool
from the current library, replays the initial draw plus any legacy `k` rounds
(Replace never emits `k` > 0) and starts the queue at `i` (a changed library may
change the queue —
the share toast says "rebuilds this station"). An ineligible queue falls back to
the capped `q` block unchanged.

**ADR-206 (radio mode, queue half):** `radio.js`'s `window.Radio` tunes seeded
draws into the queue — `Radio.tuneIn` → `Radio.sample` (the D6 hierarchy walk
over `TrackIndex` entries). With **Replace** on (`Radio.replace`, default, `opts`
override) it calls `MediaQueue.start(items, 0, {radio:true})` (discard + play the
new head; Undo restores the snapshot), otherwise `MediaQueue.addItems(items,
{radio:false})` (append; Undo removes just that draw). Each item is tagged
`meta.radio` (station id) and `meta.radioDraw` (undo handle). The queue gains
`MediaQueue.shuffle()` (current item moves to the front and keeps playing),
`MediaQueue.removeWhere(pred)` (the append Undo path) and `MediaQueue.radioOk`
(true while the queue is exactly one station's output; every edit drops it, like
`playlistId`). `_refreshQueuePanels` calls `Radio.onQueueChange()` — the only
coupling from `media_player.js` to `radio.js` (it refreshes the needle and graph
halo).
`showCopyLinkToast(msg, {action})` renders an inline **Undo** button.

## 6. Cross-cutting

### 6.1 Script load order (contract — enforced by `html_generator.py`)

```
theme.js          FIRST — defines THEME global
instruments registry (js_registry())
data_js           injected consts: elements, ragas, compositions, recordings,
                  musicianToPerformances, perfToPerf, playlists*, graphData…
plyr.min.js       vendored; defines window.Plyr
graph_view.js     defines cy (loads before data consumers? no — after data_js)
media_providers.js  parseMediaUrl / mediaKey / resolveMedia
archive.js        ADR-222: window.Archive offline resolver (after providers, before player)
panel_components.js  MUST precede media_player.js + bani_flow.js (ADR-128)
media_player.js
timeline_view.js
raga_wheel.js     needs openPlayer/closePlayer from media_player.js
bani_flow.js
search.js         exposes window.TrackIndex (ADR-206)
radio.js          ADR-206: window.Radio — needs TrackIndex, MediaQueue, melasForFacet
roles.js → edit_form_spec.js → entry_forms.js  (needs graphData + wireDrag/topZ)
patch_cart.js → chip_dblclick.js → empty_tutorials.js
palette_picker.js  ADR-216: palette dial + shared-dialog picker — after theme.js, before mobile.js
mobile.js
permalink.js    LAST — restores state using every global above
```

### 6.2 The sync graph (how the five elements talk)

```
                 activeBaniFilter (state bus, §1)
                 │                    ▲
   §1 Bani-flow ─┼── syncRagaWheelToFilter ──► §4 Wheel
     panel       │                    │
                 └── ◄── syncWheelFromBaniSubject ──┘
   §4 Wheel ── _expandMusicians ──► §2 Musician panel
   §3 Graph  ── tap → selectNode ─► §2 Musician panel
   §1, §2, §4 ── registerQueueItem / openOrFocusPlayer ─► §5 Player+Queue
   permalink.js ── restores ──► §1 filter, §2 panel, §4 WDP, §5 player
   mobile.js setPanelState ── shows/hides ──► §1, §2 drawers
   §3 tap / §4 click ── Radio.onGraphNode / onWheelFacet ──► radio.js station
   radio.js ── Radio.tuneIn → MediaQueue.addItems(meta.radio) ──► §5 queue
   §5 _refreshQueuePanels ── Radio.onQueueChange ──► needle (§4), halo (§3), keep tuned
   §5 mountPlayer ── Archive.resolvePlayback (offline only) ──► /archive/manifest.json
```
radio.js never owns a second catalogue (`TrackIndex`, search.js) or a second queue
(`MediaQueue`); the views reach it only through guarded `window.Radio && …` hooks.
`Archive` likewise only supplies a playback source at `mountPlayer()`; it never
owns a queue, catalogue, or changed media identity. `carnatic/serve.py` serves
`/archive/manifest.json` (no-store) and Range-capable `/archive/media/...` from
the relocatable archive root (`--archive-dir` / `$BANI_ARCHIVE_HOME` /
`<repo>/archive`).

### 6.3 Theme & look-and-feel (single sources, ADR-028 + ADR-216)

- **Colour is compiled in Python.** `render/palettes.py` reads the vendored
  TiddlyWiki palettes (`render/vendor/tiddlywiki/palettes.json`, BSD-3), maps
  chrome (`resolve`/`chrome`), fits the nine-hue vocabulary ramp in OKLCH
  (`fit_ramp`/`vocabulary`), and emits:
  - `palette_css()` → the house `:root` block + one `:root[data-palette="<id>"]`
    block per offered palette (~45 vars each: chrome, `--era-*`, `--swara-*`,
    lecdem/Hindustani, `--on-*` inks). House is always first and default;
    offered = all 20 TW palettes minus `DarkPhotos` and `Muted`.
  - `palettes_json()` → `PALETTES` injected into `theme.js`; `THEME` builds its
    colour tokens from the active palette. `THEME.applyPalette(id, opts)` sets
    `data-palette`, rebuilds tokens in place, updates `meta[theme-color]`,
    persists `localStorage['bani.palette']` (unless preview) and dispatches
    `window` event `bani:palette`. Listeners: `graph_view.js` (Cytoscape
    `buildCyStyle()` restyle), `raga_wheel.js` (redraw), `timeline_view.js`
    (ruler), `radio.js` (strip/needle/halo). The graph's node fill reads
    `THEME.era[data(era)]`; `graph_builder.py` keeps `data(color)` only as the
    house fallback.
  - `head_bootstrap_js()` → inline `<head>` script before the first `<style>`
    that restores the saved palette before first paint.
  - `audit()` / `validate_palettes()` → render-gate contract (ink ≥ 4.5,
    vocab ≥ 3.0, era/type ΔE ≥ 0.06); enforced by `cli.py validate` and
    `bani-render`. The house palette's lecdem violet (2.74:1) is reported, not
    gated (ADR-216 Context).
- `render/theme.py` `TOKENS` remains the house reference palette and the
  geometry/typography source: `css_vars()` emits palette-independent vars
  (fonts, row geometry, search radius/height). **Change house colours/rules in
  `theme.py` + `palettes.py` together; never hard-code colour literals in
  templates.** ADR-179/180/182 tokens live here. New `--canvas-fg`,
  `--on-select/-comp/-raga/-danger`, `--lecdem-*`, `--her-chip-*`.
- Palette picker lives in `templates/palette_picker.js` (`window.PalettePicker`):
  dial `#palette-btn` in `#app-title-float` on all viewports opens the shared
  modal dialog (`#help-dialog`, ADR-195) titled *Palette* with contents
  `#palette-dialog`: static header `#hd-bar`, scrollable `#hd-body` palette list
  (hover/↑↓ preview, click/Enter commit, Esc/scrim/✕ revert, Reset).
- Panel widths `--left-panel-width` / `--right-panel-width` are **derived from
  data** in `html_generator.py` (ADR-128 D7).
- Canvas node geometry (sizes/shapes) lives in Python `graph_builder.py`;
  node fill is the era token via `THEME.era`.

### 6.4 Panel/drawer state machine

`mobile.js`: `setPanelState(newState)` — opens/closes `#left-sidebar` /
`#right-sidebar` via `.drawer-open`; `peekBottomSheet()` /
`dismissBottomSheet()` exposed as globals. **ADR-203:** the desktop bays are
frozen — `mobile.js` forces both panels pinned (`leftPinned`/`rightPinned`
true, ignoring any stale stored value), the `#left-panel-toggle` /
`#right-panel-toggle` buttons are hidden on desktop, and the panels are static
grid bays, so `setPanelState` no longer changes the desktop layout. Panel
switching lives in the mobile bottom tab bar (`#mobile-tab-bar`). **Desktop shell
(ADR-217):** `<body>` is a flex column of three in-flow rows — `#app-header`
(view selector · `#search-bar` · `#app-title-float`), `#main`, `#app-footer`
(`#radio-strip` · `#playlist-bar` · `#bundle-download-btn`). Header, main and
footer are grids on one track list (`--shell-columns`), each row
`--shell-row-h` (= `--search-height` + 16px) tall, every header/footer control
`--search-height` tall. Radio on: `#radio-strip` is `display: contents`, the
pill stays in the `radio` cell and `.radio-body` takes a full-width `rbody` row
above (the footer hairline turns accent); `#main` shrinks and the
`#app-footer` ResizeObserver re-seats the docked player. `_syncDesktopShellInsets()`
publishes `--view-bottom-inset` and `--app-footer-h` (toasts / `.pc-notice`
clear it). Below 769px `#app-footer` is `display: contents`. **Mobile geometry
(ADR-200 / ADR-223):** `#app-header` is a fixed 52px flex row at `z-index: 221`,
above the drawers (220) and below the tab bar (230). `--chrome-top` is 52px, or
88px under `body.has-history`; the drawers are `position:fixed` from that line,
so search and history stay reachable while a panel is open. A view button
pressed over an open drawer closes it (`mobile.js`). The full-width
Playlist Bar still rides that line at `z-index: 210`, so an open drawer draws
**over** the bar (ADR-175's "never occluded" guarantee is desktop-only). The canvas alone
is pushed clear of a live bar: mobile `#main` `padding-top` is
`max(var(--chrome-top), calc(var(--playlist-ui-bottom) + 8px))`, the same top
wall the desktop `#canvas-wrap` uses. **ADR-195:** opening a panel no longer folds
anything — the Playlist Editor is a modal above the drawers. **View refit
(ADR-176):** `_refitViews()` re-publishes the playlist top wall
(`_syncViewTopInset`) then `cy.resize()`/`cy.fit()` and
`window.refitRagaWheel()` — the wheel's state-preserving redraw (a bare
`drawRagaWheel()` would clear the open WDP); rAF-debounced as
`window.refitViewWindow`, which `media_player.js` calls when the bar's box
changes. `setPanelState` only schedules a refit when a drawer
actually opened or closed. **ADR-206:** while radio is on (`Radio.on`;
`Radio.suppressesPanels()`), a non-`IDLE` `setPanelState` returns early before
folding the sheet or opening a drawer — the wheel/graph selection retunes the
station instead. `setPanelState(state, {force:true})` (used by the bottom tab
bar) bypasses the gate to leave radio into a panel; `IDLE` is never suppressed.
**First visit (mobile):** `empty_tutorials.js`
`_bootHelloWorld()` populates both demo subjects (Reetigowla / Ramnad Krishnan)
but suppresses the auto-open — `triggerBaniSearch(..., {suppressPanelOpen:true})`
and `selectNode(n, {revealPanel:false})` — so mobile lands on the bare
Mela-Janya wheel with both drawers withdrawn. Desktop starts on its
frozen-open bays (ADR-203; `mobile.js` forces both panels pinned). The boot's
`_hasPermalinkHash()` guard stands down for **both** permalink transports
(`#s=` and compressed `#z=`, ADR-170) so the demo cannot clobber a restored
state.

**Permalink landing (mobile, ADR-151/ADR-170):** `permalink.js`
`restoreStateFromHash()` is *player-first*: it populates the trail
(`triggerBaniSearch(..., {suppressPanelOpen: isMobile})`) and the musician
(`selectNode(n, {revealPanel: !isMobile})` / `_openMusicianPanelForTransit(id,
{revealPanel: !isMobile})`) but never draws a drawer, then forces
`setPanelState('IDLE')` after opening the player. Opening a shared track link
must show what is playing and where it came from, not a panel covering the
video. Desktop is unchanged (both bays stay pinned).

### 6.5 Chips (the shared atom)

`panel_components.js`: `buildPanelHeader`, `buildSection({playable, helpKind,
helpSlot, …})` (the play-acts pair comes free with `playable:true`; `helpKind` +
`helpSlot` add the `.section-help-btn`; ADR-045/177: the `ⓘ` is the
containerless info mark inside `.rec-section-hdr-label-wrap` — the SAME glyph,
size (`--info-icon-size`) and colour (fg-muted → accent on hover) as the
floating `#help-btn` and `.mp-playlist-info-btn`, so info is uniform
platform-wide; ADR-199: it is the only affordance beside the category label —
`[CHIP] [ⓘ] ······ [▶ +]` — leaving `.section-hdr-right` with only the
transport pair. `syncSectionTransportStates(root)` dims that pair whenever the
section's filter-visible harvest is empty. `.trail-version` remains the only
`.trail-*` badge on `--chip-meta-*`),
`buildSubjectGroup`,
`buildRowAccordion` (ADR-180: no longer folds — its body chips lay inline on
one `.row-accordion-scroll` line), `tagUntaggedChips` / `applyChipRole`. Also the unified
panel **content-filter engine** `applyPanelContentFilter(panelKey, q)` +
`CONTENT_FILTER_ZONES` (ADR-178) — a textContent matcher that keeps the ADR-165
§3 inline-`display`-only exclusion channel. Double-click
dispatch: `chip_dblclick.js` → `openEditForm` (entry_forms.js) per
`edit_form_spec.js` (ADR-142/143).

### 6.6 Help dialog & category cards (ADR-177)

`#help-dialog` / `#help-scrim` / `#hd-body` / `#hd-title` (base.html) is the
shared modal. Its inline script exposes `window.openHelpDialog(title, node)` and
`window.closeHelpDialog()`. The floating `#help-btn` shows the preface home
content; each panel section header's `.section-help-btn` (buildSection) calls
`window.openCategoryHelp(slot, kind)` (empty_tutorials.js), which borrows the
matching `.pt-v5-section` node from the hidden tutorial deck and restores it on
close via `window._onHelpDialogClosed`. The retired panel-wide `?` buttons
(`#bani-reset-btn`, `#musician-reset-btn`) and the `togglePanelHelp` overlay no
longer exist.

---

## 7. Recipes

### R1 — "Add a randomize play button to the media player"

1. Model: add `MediaQueue.shuffle()` in `media_player.js` — precedent is
   `move(from,to)`: reorder `items`, recompute `index` from `currentKey` so the
   current track keeps playing, then `_refreshQueuePanels()`.
2. Chrome: add the button in `buildPlayerBar` (`.mp-bar-right`); if it holds
   state use the `.mp-toggle-btn` primitive (ADR-161).
3. Mirror in `_openMobilePlayer`'s bar (mobile chrome changes go in the
   `_openMobilePlayer` branch, not only `buildPlayerBar`).
4. Style in `base.html` using THEME vars only.
5. Gate: `bani-render` → `pytest carnatic/tests/` (queue invariants:
   `test_trail_queue_item_invariants.py`).

### R2 — "Numerical total at the periphery of the mela-janya wheel (items per mela)"

1. Counts already exist: `_wdpData.janyasByMela` / `compsByRaga` computed in
   `drawRagaWheel` — do not recompute.
2. Draw labels into `_labelLayer` via `_labelWithBg(...)` at a radius beyond
   the outermost ring; position with `polar()` (never hand-rolled trig).
3. Respect the transform: labels land in the panned/zoomed `<g>`; call
   `_bringLabelsToFront(vp)`; clear them wherever `_clearWheelLightUp` /
   `_collapseAll` clear transient layers.
4. Colors from `THEME` / `_readChipTokens()`. Precedent for permanent wheel
   annotations: the ADR-131 R3 sruti pie.
5. Gate: render + drift tests.

### R3 — "Add a section to a panel"

Use `buildSection({headerChip, count, playable:true})` from
`panel_components.js` — `playable:true` yields the ▶/+ play-acts pair and
`count` is the empty-state signal (it is not rendered, ADR-199); register rows
with `registerQueueItem` so they enqueue like everything else.

### R5 — "Add a radio facet" (ADR-206)

1. Mela set: add the kind to `window.melasForFacet` (`raga_wheel.js`) — the one
   helper the ring handlers, `applyBaniFilter` and radio share.
2. Facet: add a branch to `makeFacet` and a slot in `SLOT` (`radio.js`) — kinds
   that refine each other share a slot (`mrc`); a disjoint intersection restarts.
3. Hook: call `window.Radio && Radio.onWheelFacet(kind, val)` from the click
   handler (user clicks only — never from code that runs under
   `_wheelPreviewNoPanel`).
4. Pool restriction (like `ragaId` / `compId`): extend `wheelPool`; the share
   recipe (`r.f`) then round-trips for free.
5. Gate: `bani-render` → `pytest carnatic/tests/` (`test_radio.py`,
   `test_queue_permalink.py`, `test_ui_surface_map_drift.py`).

### R6 — "Offline archive playback / server routes" (ADR-222)

1. `carnatic/archive/` owns syncing, SQLite catalog, fetching, verification, and
   `manifest.json`; `bani-archive run` regenerates the manifest (no `bani-render`
   needed after a download).
2. `archive.js` reads `?offline=1` and fetches `/archive/manifest.json` once;
   `Archive.resolvePlayback()` maps `youtube:<id>` → local `video` MediaRef but
   never mutates logical media or `mediaKey`.
3. `mountPlayer()` is the only mount choke point: swap `playback` source there,
   show `.archive-unavailable` and return null when strict offline has no entry
   or playback fails (no YouTube fallback), keep `media` for identity/links.
4. `serve.py` implements `/archive/manifest.json` no-store + `/archive/media/...`
   Range 200/206/416/HEAD with path-traversal protection; root is relocatable
   via `--archive-dir`/`$BANI_ARCHIVE_HOME`.
5. Gate: `bani-render`, `pytest carnatic/tests/` (`test_archive_*`,
   `test_ui_surface_map_drift.py`), server Range/traversal tests.

### R4 — "Change the look and feel"

House colours/vocabulary → `render/theme.py` `TOKENS` **and** the matching
house overrides in `render/palettes.py` (keep `test_palettes.py`'s parity check
green). Import a new TiddlyWiki palette → re-run
`render/vendor/tiddlywiki/extract_palettes.py <empty_tw.html>`, then let
`compile_all()` + `validate_palettes()` decide if it is offered; never hand-tune
per-palette hexes. Live palette switching → `THEME.applyPalette` /
`bani:palette` listeners (`graph_view.js`, `raga_wheel.js`,
`timeline_view.js`, `radio.js`) and `palette_picker.js`. Typography/spacing →
`theme.py` `css_vars()` + `theme.js` `G` together. Panel widths → derived
(ADR-128 D7); adjust the formula in `html_generator.py`, not CSS. Literal guard:
no colour literals in templates outside `:root` blocks (see `test_palettes.py`).
