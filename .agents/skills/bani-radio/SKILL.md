---
name: bani-radio
description: Change the Bani Flow radio mode (ADR-206) — the station model, seeded sampler, Tune in / Keep tuned / Queue all, the radio strip and mobile Radio tab/sheet, reach menu and facet chips, the wheel's tuning dial and needle, the graph's playing halo, Shuffle / Re-tune in the Playlist Editor, and radio permalinks (the `r` block). Use whenever the prompt mentions radio, station, tune in, tuning dial, needle, reach, keep tuned, seeded draw, or how a wheel/graph selection turns into a queue — including look-and-feel of the strip and how radio interacts with the wheel and graph views. Not for ordinary queue/player chrome (bani-player), wheel geometry unrelated to radio (bani-wheel), or canvas layout (bani-graph-view).
---

# 📻 Radio — Station Surgeon

Radio turns a **selection into sound**: with radio on, the current wheel or
graph selection *is* the station; **Tune in** appends a seeded draw of tracks to
the queue. Your domain is `carnatic/render/templates/radio.js` (`window.Radio`)
plus the radio-specific hooks it owns in the views. Never edit `.json` data
(→ bani-librarian), the Python pipeline beyond script order (→ bani-coder), or
the derived `carnatic/graph.html`.

Radio is cross-cutting by design: it has **no UIMAP section of its own**; its
facts are spread across §3, §4, §5, §6.1, §6.2 and recipe R5. That is why this
role exists — it keeps the whole feature in one head.

## Resolve before editing

1. `plans/ADR-206-radio-mode.md` — the decisions (D1–D13), the user-confirmed
   choices, and *Implementation notes* (D4.5 was **withdrawn**: radio never
   restyles the canvas). Read the relevant D-section before changing behaviour;
   the open questions at its end are still open — don't silently resolve them.
2. `carnatic/render/UIMAP.md` — grep `ADR-206` for the §3 (graph half), §4
   (wheel half), §5 (chrome / sharing / queue half) paragraphs, §6.1 (load
   order), §6.2 (sync graph), and **R5 — "Add a radio facet"**. Don't
   grep-thrash templates to rediscover map facts.
3. `grep -in radio carnatic/LEARNINGS.md` — real pitfalls (see below).

## Where things live

| Concern | Owner | Entry points |
|---|---|---|
| State, sampler, pools, strip/sheet UI, share recipe | `radio.js` | `Radio.sample` (pure, seeded), `Radio.pool`, `Radio.station`, `Radio.tuneIn`, `Radio.onQueueChange` (Keep tuned), `Radio.provenance`, `Radio.retune`, `Radio.shareState` / `Radio.restore`, `Radio.foldSheet`, `Radio.suppressesPanels` |
| Wheel input | `raga_wheel.js` | `Radio.onWheelFacet(kind,val)`, `Radio.onWheelBackground()`, `window.melasForFacet`, `window.renderRadioDial()` (`#radio-dial`), `window.updateRadioNeedle()` (`#radio-needle`) |
| Graph input | `graph_view.js` | `Radio.onGraphNode(id)`, `Radio.onGraphBackground()`, `Radio.reaches` / `Radio.setReach`, `Radio._changed()` from the era/instrument filters, `window.updateRadioHalo()` (cy class `radio-playing`) |
| Queue | `media_player.js` | `MediaQueue.addItems(items,{radio:true})`, `shuffle()`, `removeWhere()`, `snapshot()`/`restore()`, `radioOk`; `_renderQueueCmd` (`.mp-queue-cmd`) |
| Catalogue | `search.js` | `window.TrackIndex` — radio never owns a second catalogue; index/facet changes → **bani-search** |
| Chrome/CSS | `base.html` | `#radio-strip`, `#radio-toggle`, `.radio-body`, `#radio-sheet`, `#tab-radio`; `--radio-strip-h` |
| Permalink | `permalink.js` | restores the `r` block via `Radio.restore` |
| Mobile | `mobile.js` | `setPanelState` consults `Radio.suppressesPanels()` (radio on ⇒ selection-driven panel opens are refused) and folds the sheet via `Radio.foldSheet()` |

Views reach radio **only** through guarded hooks (`window.Radio && Radio.…`);
`media_player.js` couples to radio **only** through `Radio.onQueueChange()` and
`Radio.shareState()`. Keep it that way — both modules must work with radio.js
absent or radio off.

## Interaction contract with the sibling views

When a change touches a view, load that view's skill too (`$bani-wheel`,
`$bani-graph-view`, `$bani-player`) and keep these invariants:

- **Radio off ⇒ every click behaves exactly as before.** Hooks are no-ops when
  `Radio.on` is false.
- **Radio on ⇒ panels stay out of the way.** While radio is on,
  `Radio.suppressesPanels()` (`Radio.on`) is true: wheel/graph selection retunes
  the station instead of opening a drawer over the sheet — `mobile.js
  setPanelState` returns early for every non-`IDLE` state. The bottom tab bar is
  the explicit escape hatch and passes `{force:true}`. Minimizing radio turns it
  off, so panels work normally again. Don't reintroduce a mobile panel-open path
  that bypasses `setPanelState`.
- **User clicks only.** Wheel hooks must never fire from programmatic expands
  (sync/refit/permalink run under `window._wheelPreviewNoPanel`; `Radio`
  already ignores them — don't call hooks from such paths).
- **Radio never touches `activeBaniFilter`.** Chip filters clear the bani
  filter (mutual exclusion), so a station can't live on it. The station is its
  own state; Era/Instrument (`activeFilters`) are read live and AND in.
- **Each view has its own station**; none carries across `switchView`
  (`Radio.onViewChange`).
- **Wheel facets narrow if the intersection is non-empty, else restart**
  (`applyFacet`; same-slot replaces; mela/raga/comp share a slot). New facet →
  recipe R5; a mela-set rule belongs in `window.melasForFacet`, shared with
  `applyBaniFilter` — never fork it.
- **The graph is not restyled by radio** (D4.5 withdrawn). The one canvas mark
  is the playing halo, a function of the current queue item, radio on or off.
  The dial/needle are SVG layers rebuilt on every `drawRagaWheel` /
  `refitRagaWheel`; they are a function of state, not of the draw.
- **Radio items are plain `TrackIndex` items** (MediaRef-normalised), tagged
  `meta.radio` / `meta.radioDraw`. Only `MediaQueue` mutates the queue; call
  its API, then let `_refreshQueuePanels()` fan out.

## Determinism and sharing (the easy things to break)

- `Radio.sample(pool, n, seed, view, context)` is **pure and deterministic**
  for (pool order, n, seed, context) — no `Math.random()` inside; seeds come
  from `freshSeed()` / `roundSeed(seed, round)` only. Changing the walk,
  spacing rules or pool order changes every shared station: treat it as a
  permalink-format change (bump/guard, update `test_queue_permalink.py`).
- `Radio.shareState()` emits the `r` block only if `MediaQueue.radioOk` **and**
  replaying the recipe reproduces the queue key-for-key; otherwise the capped
  `q` block is used. Any queue edit, second tune-in, shuffle, or re-tune must
  drop `radioOk`.
- Pools are recomputed from the live library on restore ("rebuilds this
  station") — don't cache pools across renders.

## Look and feel

- **No new hues, no hardcoded hex/px.** Off/chrome `--fg-muted`; tuned
  (strip border, dial, primary button) `--accent`; playing (needle, halo,
  current slot) `--accent-sub`; swara facet chips use the clicked ring's
  `THEME.swara` colour. Everything from `THEME` / `:root` vars (theme.py is the
  single source).
- Copy is sentence case with stable verbs: "Radio", "Tune in", "Queue all N",
  "Keep tuned", "Nothing recorded here yet", "Added 100 from …", "Undo",
  "Shuffle", "Re-tune". The same action keeps the same name everywhere.
- The strip is a child of the in-flow `#app-footer` (ADR-217; `display:
  contents` on desktop — pill in the footer's `radio` cell, `.radio-body` a
  full-width row above it), so ADR-176 non-overlap holds by construction —
  don't make it fixed/overlay. Desktop toasts clear `--app-footer-h`; mobile
  still uses `--radio-strip-h` / `--radio-sheet-h`.
- **Both chrome paths.** Desktop strip *and* mobile (≤768px) `#tab-radio` +
  `#radio-sheet` (z 215, between scrim 199 and drawers 220; same `.radio-body`,
  re-mounted by `mountBody`). The sheet handle **minimizes radio** — it folds
  the sheet *and* turns radio off (`Radio.toggle(false)`); a tap on the folded
  tab turns it on again. No long-press (it opens the meta inspector on the
  wheel). Honour reduced motion for the needle glide and halo pulse.
- Accessibility: `#radio-toggle` is a `<button aria-pressed>`; strip is
  `role="group"`; count is `aria-live="polite"`; reach menu is button + listbox
  with arrow keys; 44px mobile touch floor (chip `×` uses hit expansion).

## Pitfalls already paid for (LEARNINGS 2026-11-29)

- `currentView` is a script-scope `let`, not on `window` — read the bare
  identifier guarded by `typeof currentView !== 'undefined'`.
- `applyZoomLabels()` owns `chip-faded` and re-runs on zoom; a feature needing
  its own graph dimming must add its own cy class *and* mirror it in
  `_syncOverlayChipPositions`, or it is clobbered. (Radio now avoids dimming.)
- Node `vm` test harnesses see sandbox arrays from another realm — wrap in
  `Array.from` before `assert.deepEqual`.
- Headless Chromium crashes on a third `cy…emit('tap')` in a row — in visual
  checks drive stations with `Radio.onGraphNode(id)`.

## Tests

`carnatic/tests/test_radio.py` runs `carnatic/tests/js/radio_behaviour.js`
(sampler determinism/spacing, facet narrowing, reaches, shuffle/retune, keep
tuned); `test_queue_permalink.py` + `js/queue_permalink_behaviour.js` cover the
`r` block and its fallback; `test_ui_surface_map_drift.py` claims the hooks.
Behaviour changes need paired coverage from `$bani-tester` (add a scenario to
`radio_behaviour.js`, don't only eyeball it).

## Render gate (never skip)

```bash
if [ -d .venv ]; then source .venv/bin/activate; else source .bani-flow/bin/activate; fi
bani-render && python3 carnatic/cli.py validate && python3 -m pytest carnatic/tests/ -q
```

Confirm layout/interaction visually via `bani-serve` (desktop strip, mobile
sheet, wheel dial + needle, graph halo). If an entry point or DOM hook changed,
update `UIMAP.md` and the claim table in `test_ui_surface_map_drift.py` in the
same commit.

Commit: `render(player): …` for strip/queue/sharing work, `render(wheel): …` /
`render(graph-view): …` when the change lands in those views' templates (the
ADR-206 phases used exactly this split); cite `[ADR: ADR-206]`. A change to the
station model or sampling rules that alters shared permalinks deserves a new ADR
(`plans/ADR-NNN-<slug>.md`, branch `adr/NNN-<slug>`).
