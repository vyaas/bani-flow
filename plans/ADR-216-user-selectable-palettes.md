# ADR-216 — User-selectable colour palettes (TiddlyWiki palette import)

**Status**: Proposed
**Date**: 2026-12-19
**Author**: pi (`bani-coder` skill, with graph-view / wheel / player surfaces)
**Depends on**: ADR-028 (design-token single source of truth), ADR-054 (era-tinted
chips), ADR-063 (uniform chip appearance), ADR-079 (lecdem chips), ADR-114
(Hindustani chips), ADR-126 (swara colours), ADR-129 (floating chrome), ADR-036
(mobile choreography), ADR-182 (meta badges), ADR-190 (search field).
**Sketch**: `plans/sketches/palette-theme-sketches.html` (self-contained; runs the
algorithm below live on all 20 TiddlyWiki palettes, with interactive picker variants
A/B/C, a 21-palette gallery, and a contrast/distinctness audit).

---

## Context

### What "colour" carries in Bani Flow (facts, from the code)

Colour already has meaning in Bani Flow, and every surface uses the same meanings:

| Meaning | Today's token | House value |
|---|---|---|
| Composition chip / section | `--accent` (`P.yellow`) | `#d79921` |
| Raga chip / section | `--accent-match` (`P.blue_bright`) | `#83a598` |
| Era of a musician (node fill, chip tint) | `ERA_COLORS` / `THEME.era` (6 hues) | yellow, orange, blue, aqua, purple, green |
| Swara on the wheel rings (ADR-126) | `SWARA_COLORS` / `THEME.swara` (14) | hue = family, brightness = variant |
| Lecdem chip (ADR-079) | literal `--lecdem-*` in `base.html` | `#6f5a8a` family |
| Hindustani chip (ADR-114) | literal `--her-chip-*` in `theme.py css_vars()` | `#5a7da3` / `#8fb4d8` |
| Playing / selection | `accentSub`, `accentSelect`, literal `#c89a18` | aqua, bright yellow, "active amber" |

`theme.py` and `theme.js` already split this into Level 0 (primitive Gruvbox
ramp `_P`/`P`) → Level 1/2 (semantic and vocabulary mappings) (ADR-028). **This
ADR keeps that split and lets the user swap out Level 0.**

### What a TiddlyWiki palette is (facts, extracted from `empty_tw.html`, TW 5.4.1)

- 20 palettes in `$:/core`, each an `application/x-tiddler-dictionary` of
  `key: value` lines. 104 keys are common to all 20; the union is 228.
- The keys describe **TW's anatomy**: `page-background` (backdrop),
  `background`/`foreground` (tiddler cards), `sidebar-*`, `tab-*`,
  `tiddler-editor-*`, `primary`, `alert-*`, `diff-*`, `stability-*`, ….
- Only **SolarFlare** (named hue keys) and **Flexoki Dark/Light** (`flexoki-*`)
  define a categorical hue ramp. The other 17 have none.
- Values include `<<colour other-key>>` references, `rgba()`, `rgb()`,
  `transparent`, `inherit`, 3-digit hex and empty strings. Missing keys fall
  back to Vanilla (the core `colour` macro does: palette → `$:/palettes/Vanilla`
  → `$:/config/DefaultColourMappings/*`; this file has no DefaultColourMappings).
- Licence: TiddlyWiki core is BSD-3-Clause (`$:/core/copyright.txt`). Vendoring
  the palette data is permitted if the notice is kept. *Confidence: high.*

### Correction to the starting premise

Using the TW palettes "wholesale" works for **chrome** (surfaces, inks,
borders). It does **not** work for our **vocabulary**. Measured in the sketch
(WCAG 2 contrast, "vocab min" = worst of the six era hues, composition, raga,
playing and lecdem against canvas and panel):

- **Naive mapping** (copy chrome, keep the house hues, `primary` → accent):
  vocab min drops below 3.0:1 on **19 of 20** palettes (e.g. Blue 1.87,
  DesertSand 1.67, Nord 1.68, DarkPhotos 1.16). Chip types also collapse:
  composition↔raga reaches ΔE 0.028 and 0.033 on ContrastLight and
  ContrastDark, where TW's `primary` and link colours are both blue.
  Composition↔golden-age reaches 0.034 on FlexokiLight. The house amber is 2.48:1 on white;
  the house selection yellow is 1.70:1.
- **Two palettes cannot carry the vocabulary at all** (DarkPhotos, Muted). Their
  page backdrop is mid-tone (green `#336438`, grey `#6f6f70`) while their cards
  are white. No lightness reaches 3:1 against both except near-black, so every
  hue collapses toward black (Muted: era min ΔE 0.049, max lightness move 0.71;
  DarkPhotos: unmet).

The house palette itself also misses the 3:1 floor in one place: lecdem `#6f5a8a`
on `#1d2021` is 2.74:1. This ADR does not change the house palette; the audit
reports it.

### Token debt that blocks theming (measured by grep)

`base.html` has 61 hex and 49 `rgba()` literals outside `:root`; `raga_wheel.js`
has 26 hex literals (8× `#c89a18`, sruti keys `#ebdbb2/#3c3836/#1d2021/#bdae93`,
borders `#504945/#7c6f64`); `graph_view.js` 7; `entry_forms.js` and
`empty_tutorials.js` 2 each. Other problems:
`.wdp-chip.wdp-raga.wdp-selected { color: var(--bg-deep) }` puts dark-surface
text on a fill, which fails on light palettes. Node fill colours are baked into
`graph.json` as `data(color)` by `graph_builder.py`. The Cytoscape stylesheet is
built once at `cytoscape({...})` time.

---

## Decision

### D1 — Two layers: the palette sets chrome; the vocabulary keeps its meanings

A palette provides **(a)** Level-1 chrome (canvas, panel, inks, borders,
inputs, hover/active, link, danger) and **(b)** a fitted **Level-0 hue ramp**.
The Level-1/2 vocabulary mappings (`era.trinity = yellow`, `swara.R2 = orange`,
composition = yellow, raga = blue-bright, …) are **identical for every
palette** and stay where they are in `theme.py`. A palette can adjust a hue's
lightness or snap it to a nearby native hue, but it cannot change which hue
stands for which meaning.

`--accent` stays the vocabulary amber in every palette. TW `primary` only
drives links (`--accent-link`). The alternative was to split `--accent` (202
call sites) into a chrome accent and a composition accent. That would let
palettes recolour the view selector and focus ring, but the audit shows it
collides with raga teal on three palettes. Deferred (Open question 4).

### D2 — Level-0 hue ramp gains two hues

The ramp is `red, orange, yellow, green, aqua, blue, purple` (today's) plus
**`violet`** (lecdem, replacing `--lecdem-*` literals) and **`slate`**
(Hindustani, replacing `--her-chip-*` literals). Each hue has `base` and
`bright`. "Active amber" `#c89a18` becomes `yellow` (base), so there is one amber.

### D3 — Vendoring

`carnatic/render/vendor/tiddlywiki/` holds `palettes.json`, extracted once by
`carnatic/render/vendor/tiddlywiki/extract_palettes.py` from a TiddlyWiki HTML
file (input path argument). The vendored data is unmodified: each palette's own
key/value dictionary plus `name`, `description` and `color-scheme`. A
`LICENSE` file carries the TW BSD-3 notice. `empty_tw.html` (2.5 MB) is **not**
committed. Resolving `<<colour>>` references, Vanilla fallback and alpha
flattening happens in the render pipeline, not in the vendored data.

### D4 — Chrome adapter (TW keys → Level-1 chrome)

TW's backdrop corresponds to our canvas. TW's tiddler card, where body text is
read, corresponds to our chip-dense panels. TW's sidebar ink is the ink TW
designs for text on the backdrop, so it becomes our ink on the canvas.

| Bani token | TW source | Rule |
|---|---|---|
| `canvas` (`--bg-deep`) | `page-background` | flattened |
| `panel` (`--bg-panel`) | `background` | flattened over canvas |
| `fg` | `foreground` | flattened over panel |
| `canvasFg` (**new** `--canvas-fg`) | `sidebar-foreground` | if < 4.5:1 on canvas, best of fg/white/near-black |
| `fgSub` / `fgDim` | — | `mix(fg, panel, .16 / .30)` |
| `fgMuted` | `muted-foreground` | kept if ≥ 3.0:1, else fg→panel mix pulled up to 3.0 |
| `bgInput` | `tiddler-editor-background` | if indistinct from panel (< 1.06:1), `mix(panel, fg, .06)` |
| `bgHover` / `bgActive` | — | `mix(panel, fg, .08 / .17)` |
| `border` / `borderStrong` | `table-border` / `tab-border` | **own** key kept only if 1.25–2.6:1 / 1.6–3.6:1 against panel, else `mix(panel, fg, .18 / .32)` |
| `searchFieldBg` | — | `mix(canvas, canvasFg, .05)` |
| `accentLink` | `primary` | lightness-fitted to ≥ 4.5:1 on panel |
| `accentDanger` | `alert-background` | fitted to ≥ 3.0:1 |
| `<meta name="theme-color">` | `page-background` | updated live |

"Own" means set by that palette, not inherited from Vanilla. Without this rule
Vanilla's light `#dddddd` border leaks into dark palettes. Light/dark is decided
from the **panel's** luminance, not the `color-scheme` field, because DarkPhotos
is tagged `light`.

### D5 — Vocabulary adapter (house ramp → palette ramp), in OKLCH

For each of the 9 hues:

1. **Harvest** colours the palette sets itself: own keys only, excluding utility
   keys (`stability-*`, `highlight-*`, `diff-*`, `testcase-*`, `download-*`,
   `wikilist-*`, `network-*`, `toolbar-*`, `dropzone*`, `notification-*`), and
   keeping only colours with 0.06 ≤ C ≤ 0.24 and 0.30 ≤ L ≤ 0.93. The first
   sketch had no exclusions, and Nord's aqua and blue snapped to the neon
   `stability-*` badges.
2. **Snap (Voronoi)**: a native colour can only be claimed by the ramp hue it is
   nearest to, within 15°. Each ramp hue takes its nearest claimant, adopting
   that colour's L, C and h. `violet`/`slate` never snap. One-to-one pairing
   within 20° was tried first and rejected: it gave one of Vanilla's two yellows
   to *green*, which merged trinity and contemporary (ΔE 0.004).
3. **Fit**: move each hue's L by the **smallest** amount that reaches ≥ 3.0:1
   against both canvas and panel (WCAG 1.4.11 non-text). Gamut-map by reducing
   C. A single shared shift was tried first and rejected: on white, yellow needs
   the largest drop, and a shared shift dragged blue and purple nearly to black.
4. **Repair distinctness**: for any pair of snappable hues with ΔE_OK < 0.06,
   move either member lighter or darker. Keep the smallest move that restores
   the gap and still clears 3.0:1. (Yellow and olive collide on white without
   this.)
5. **Bright = more emphatic**: on dark palettes, base L plus the house ΔL
   (≥ 0.06). On light palettes, base L − max(0.05, 0.6·house ΔL) with C × ≥ 1.2,
   because a lighter tint would wash out on white.
6. **Inks on fills** (`--on-select`, `--on-raga`, `--her-chip-text`, wheel
   chip text): whichever of panel / fg has the higher contrast with the fill.
   This replaces `color: var(--bg-deep)` on fills.

Parameters (3.0, 0.06, 15°, chroma window) are judgement calls. The house
palette measures 0.082 for era ΔE. *Confidence that these settings generalise
to future palettes: moderate.* The render gate (D6) enforces them.

Outcome on the 18 offered TW palettes (sketch audit, measured): vocab min
3.00–3.51; era min ΔE 0.060–0.133; chip-type min ΔE 0.080–0.130; snapped hues
1–7 per palette (e.g. SolarizedLight resolves to the canonical Solarized
accents, and Nord to its aurora).

### D6 — Compile in Python at render time; validate in the render gate

New `carnatic/render/palettes.py` (pure functions; no I/O except reading the
vendored JSON):

- `resolve(palette, key)`: `<<colour>>` references and Vanilla fallback.
- `chrome(palette)`, `fit_ramp(palette, chrome)`: D4/D5.
- `compile_all() -> list[CompiledPalette]`: the house palette first, then the
  offered TW palettes.
- `audit(compiled) -> list[Finding]`.

`html_generator.py` emits:

- `:root { … }`: the house palette (unchanged default), plus one
  `:root[data-palette="<id>"] { … }` block per palette, holding chrome vars and
  the vocabulary vars derived from the ramp (`--era-*`, `--swara-*`, lecdem,
  Hindustani, inks). About 45 vars × 19 palettes ≈ 30 KB. *Estimate.*
- A `PALETTES` JSON object (Level-0 ramp + chrome per id) injected **into
  `theme.js`**. `THEME` builds its tokens from the active palette. This also
  ends the hand-maintained `theme.py` ↔ `theme.js` mirror for colour: Python is
  the only colour source; `theme.js` keeps the geometry and typography tokens.
- `python3 carnatic/cli.py validate` (or `bani-render`) **fails** if any offered
  palette misses ink ≥ 4.5:1, vocab ≥ 3.0:1, or era/type ΔE ≥ 0.06. A future
  TW import that can't satisfy the vocabulary is therefore never offered.

### D7 — Curation

Offered: **Gruvbox Hard (house, default)** + 18 TW palettes. **Excluded:
DarkPhotos, Muted** (mid-tone canvas; see Context). TW's own "Gruvbox Dark" is
kept alongside the house "Gruvbox Hard"; they differ (TW uses `#282828` page and
`#3c3836` cards).

### D8 — Persistence and first paint

- Stored in `localStorage['bani.palette']` (palette id). If it is unknown or
  missing, the house palette is used. `try/catch` covers storage being disabled,
  as `radio.js` already does.
- A ~10-line inline `<script>` in `<head>`, before the stylesheet, sets
  `document.documentElement.dataset.palette` from storage. That means the first
  paint is already correct, with no flash of the house palette. CSS does the
  rest.
- **Not in permalinks.** A palette is a personal preference, not shared
  state; opening someone's link must not repaint the recipient's app.
- No `prefers-color-scheme` auto-switch in this ADR (Open question 2).

### D9 — Live switching (no reload)

`THEME.applyPalette(id)` sets `data-palette` (all CSS chrome and chips repaint
instantly), rebuilds `THEME` tokens, updates `meta[name=theme-color]`, saves
the choice, and dispatches `window` event `bani:palette`. Listeners:

- **graph_view.js**: the stylesheet moves into `buildCyStyle()`; on the event,
  `cy.style(buildCyStyle()).update()`. Node fill comes from
  `THEME.era[data(era)]` via a style function, not baked `data(color)`
  (`graph_builder.py` keeps writing `color` only as the house fallback).
- **raga_wheel.js**: redraw. The wheel reads `THEME.swara` and
  `getComputedStyle` vars inside its draw functions. This was spot-checked,
  not audited exhaustively (*confidence: moderate*). The 26 literals go first
  (Phase 0).
- **timeline / overlay labels / radio needle & halo**: refresh on the event.
- Playback is never interrupted. The player chrome is CSS-only.

The favicon stays the house wheel (brand mark).

### D10 — Picker interface (sketch variants A/B/C)

- **A — Desktop (primary):** a palette dial `◐` in `#app-title-float`, between
  the panel-history pair and ⓘ. It is drawn as a small conic swatch of the
  current palette (canvas, panel and four era hues), so it shows the current
  choice. A popover `role="listbox"` lists *Dark* then *Light*. Each row has a
  check mark, a swatch strip (canvas · panel · ink · six era dots) and the name.
  **Hover / ↑↓ previews live** on the whole app; **click / Enter commits** and
  saves; **Esc / outside-click reverts**. A footer has the keyboard hint and
  *Reset*.
- **B — Mobile:** a *Palette* row in the ⓘ sheet opens a bottom sheet of
  two-column cards (canvas field with era dots, panel strip, name), grouped
  Dark/Light. Tap applies immediately (no hover on touch), and the sheet stays
  open for comparison. It follows ADR-036: one sheet at a time, and it closes
  the drawers.
- **C — Secondary:** an *Appearance* strip in the help dialog, using the same
  component.

One component, `PalettePicker` (new `palette_picker.js`, loaded after
`theme.js` and before `mobile.js`), renders all three.

---

## Consequences

**Positive**
- Users who find Gruvbox jarring get 18 alternatives, 9 of them light, without
  changing what any colour means.
- The vocabulary gains an enforced contract (render-gate audit) that it never
  had. The house lecdem 2.74:1 shortfall becomes visible.
- The ~150 colour literals get audited, and every non-shadow one becomes a
  token (most `rgba(0,0,0,·)` box-shadows can stay). `theme.js` stops
  mirroring colour by hand.

**Negative / costs**
- On light palettes, yellow must darken to dark gold, so
  "trinity" and "composition" read as mustard, not glowing amber. That is how
  yellow behaves on white, not a bug. Users who need a bright amber should pick
  a dark palette.
- Body ink is kept as given: Solarized Dark/Light and SolarFlare body text
  measures 4.11, 3.64 and 4.13:1 (< 4.5). See Open question 1.
- Cytoscape restyle on switch costs time proportional to the number of nodes.
  *Unmeasured.*
- Each future colour literal is a regression risk. A test guards it (below).

---

## Alternatives considered

1. **Naive wholesale** (copy chrome, keep the house hues): rejected. 19/20
   palettes fail vocab ≥ 3.0:1 (sketch toggle "Naive wholesale").
2. **`primary` → `--accent`**: rejected. Composition collapses onto raga or
   golden-age (ΔE < 0.035) on 3 palettes, and an amber-meaning token would become blue on most palettes.
3. **Hand-curated ramps per palette**: rejected as the default; it doesn't scale
   and re-imports would drift. Snapping (D5.2) gets most of the "native" look
   automatically. A per-palette override table stays possible later.
4. **Shared lightness shift per set**: rejected (D5.3).
5. **CSS-only theming, canvas/wheel stay house**: rejected. The canvas is most
   of the screen, and a Gruvbox canvas inside light panels contradicts the
   choice.
6. **Reload on switch**: rejected. It interrupts playback; live preview is the
   main affordance of variant A.

---

## Implementation plan (branch `adr/216-palettes`)

| Phase | Work | Skill |
|---|---|---|
| 0 | Token debt: tokenise the literals listed in Context; add `--canvas-fg`, `--on-*` inks, `--era-*`/`--swara-*` vars; `violet`/`slate` ramp hues; one amber. **House output must look identical before and after** (screenshot diff). | bani-coder + per-surface skills |
| 1 | Vendor `palettes.json` + extractor + LICENSE; `palettes.py` (D4–D6); emit CSS blocks + `PALETTES`; render-gate audit | bani-coder |
| 2 | `THEME.applyPalette`, `bani:palette` event; graph restyle, wheel redraw, timeline/radio listeners | bani-graph-view, bani-wheel, bani-radio |
| 3 | `PalettePicker` A/B/C, head bootstrap, persistence | bani-coder, bani-musician-panel (ⓘ sheet) |
| 4 | UIMAP §6.3 + R4 update; LEARNINGS line on light-palette yellow | — |

### Tests (bani-tester)
- `palettes.resolve`: macro chains, Vanilla fallback, `rgba` / `transparent` / 3-digit hex.
- `audit` passes for every offered palette and fails for DarkPhotos/Muted (guards the exclusion rule).
- House compiled palette equals today's `TOKENS` exactly (no regression).
- Literal guard: no `#rrggbb` / `rgba(` colour literals outside `:root`/`theme.py`
  in templates (allow-list for `rgba(0,0,0,·)` shadows).
- Render integration: `graph.html` contains 19 `data-palette` blocks and the head bootstrap precedes the first `<style>`.

---

## Open questions

1. **Ink floor.** Should body ink be nudged to ≥ 4.5:1 (Solarized ×2,
   SolarFlare), which changes Solarized's well-known low-contrast look slightly,
   or kept exactly as the palette gives it? Recommendation: nudge. Panel text
   is 11–12 px, smaller than TW's body text.
2. **Follow system.** Add "Auto" (dark/light pair following
   `prefers-color-scheme`)? Which light palette would pair with Gruvbox Hard?
3. **Rocker.** Black canvas with white panels passes the audit (vocab 3.02, era
   ΔE 0.061) but looks stark. Offer it or not?
4. **Chrome accent.** Revisit splitting `--accent` into chrome vs composition
   once Phase 0 has classified the 202 call sites.
5. **Hindustani slate vs golden-age blue** are close in hue in the house
   palette too (`#5a7da3` vs `#458588`). Out of scope here, but the audit could
   add the pair.
