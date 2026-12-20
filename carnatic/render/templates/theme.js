// carnatic/render/templates/theme.js
// ── Bani Flow Design Tokens ────────────────────────────────────────────────
// Geometry and typography tokens live here.
// Colour tokens are compiled by carnatic/render/palettes.py and injected below
// as PALETTES (ADR-216). THEME builds its colour tokens from the active palette
// and can switch palettes live via THEME.applyPalette(id).
//
// Implements ADR-028 (Design Token Single Source of Truth) and ADR-216.

/* INJECT_PALETTES */

const THEME = (() => {
  // ── Geometry / typography tokens (palette-independent) ───────────────────
  const G = {
    labelBgOpacity:  0.65,
    opacityFaded: 0.12,             // faded elements during bani filter
    opacityEdge:  0,                // default edge opacity — invisible until node click

    // VS Code uses proportional sans-serif for UI chrome,
    // monospace only for code/data content.
    fontUi:       "'Inter', 'Segoe UI', system-ui, sans-serif",
    fontMono:     "'Courier New', monospace",
    fontSizeBase: '0.78rem',
    fontSizeSm:   '0.72rem',
    fontSizeXs:   '0.68rem',
    fontSizeLg:   '0.85rem',
    fontSizeH3:   '0.70rem',        // panel section headers (uppercase)

    // Row action geometry — one square size for play / enqueue / count badges.
    // Every row reserves two action slots, so play and enqueue stay in the same
    // vertical column across all panels (ADR-179).
    rowActSize:   '24px',
    rowActGap:    '4px',
    // ADR-180: fixed ribbon height — one line per entry, never wraps.
    rowHeight:    '28px',
    // ADR-180: uniform minimum gap between chips on a row's scroll line.
    chipGap:      '6px',
    // ADR-045/177/189: the bare ⓘ info affordance — one containerless glyph.
    infoIconSize: '0.95rem',
    // ADR-190: shared search-field geometry.
    searchFieldRadius: '8px',
    searchFieldHeight: '32px',
  };

  // ── Colour tokens from a compiled palette ────────────────────────────────
  function buildTokens(pal) {
    const c = pal.chrome, v = pal.vocab;
    return {
      bgDeep:       c.canvas,        // deepest: graph canvas, editor area
      bg:           c.bg,            // main page background
      bgPanel:      c.panel,         // sidebar, panel background
      bgInput:      c.input,         // input fields, subtle inset
      bgHover:      c.hover,         // hover state background
      bgActive:     c.active,        // active/pressed state

      fg:           c.fg,            // primary text
      fgSub:        c.fgSub,         // secondary text
      fgDim:        c.fgDim,         // dimmed text (metadata)
      fgMuted:      c.fgMuted,       // muted / placeholder text
      canvasFg:     c.canvasFg,      // ink on the graph/wheel canvas

      border:       c.border,        // panel borders, separators
      borderStrong: c.borderStrong,  // stronger border (node default border)
      borderMuted:  c.borderMuted,   // very subtle separator
      borderFaint:  c.borderFaint,   // faintest structural line

      accent:       v.accent,        // composition amber (same meaning everywhere)
      accentSub:    v.accentSub,     // playing state / bani match
      accentLink:   v.link,          // hyperlinks
      accentWarn:   v.warn,          // warnings, edge notes
      accentDanger: v.danger,        // close buttons, errors
      accentSelect: v.accentSelect,  // selected node border, active track
      accentMatch:  v.raga,          // raga chip / bani-match colour

      nodeDefault:   v.nodeBorder,
      nodeHasTracks: v.accentSub,
      nodeHovered:   v.accent,
      nodeSelected:  c.fg,
      nodeBaniMatch: v.raga,

      edgeLine:      v.edge,
      edgeArrow:     c.borderStrong,
      edgeHighlight: v.accent,

      labelColor:      c.canvasFg,
      labelOutline:    c.canvas,

      lecdem:          v.lecdem,
      lecdemBg:        v.lecdemBg,
      lecdemText:      v.lecdemText,
      lecdemGlyph:     v.lecdemGlyph,
      lecdemHoverBg:   v.lecdemHoverBg,
      herBg:           v.herBg,
      herAccent:       v.herAccent,
      herText:         v.herText,

      onSelect:        v.onSelect,
      onComp:          v.onComp,
      onRaga:          v.onRaga,
      onDanger:        v.onDanger,

      chipMetaBg:     c.chipMetaBg,
      chipMetaFg:     c.chipMetaFg,
      chipMetaBorder: c.chipMetaBorder,

      searchFieldBg:     c.searchBg,
      searchFieldBorder: c.borderStrong,
      searchFieldRing:   `color-mix(in srgb, ${v.accent} 20%, transparent)`,

      era:  Object.assign({}, v.era),
      swara: Object.assign({}, v.swara),

      _paletteId: pal.id,
      _isDark: pal.isDark,
    };
  }

  // ── Initial palette (head bootstrap already set data-palette) ────────────
  const initialId = (document.documentElement.dataset.palette || PALETTES.default);
  const initialPal = PALETTES.palettes[initialId] || PALETTES.palettes[PALETTES.default];
  document.documentElement.dataset.palette = initialPal.id;
  const tokens = Object.assign({}, G, buildTokens(initialPal));

  // ── ADR-054: era tint helpers ─────────────────────────────────────────────
  // hexToRgba('#rrggbb', alpha) → 'rgba(r,g,b,alpha)'
  function hexToRgba(hex, alpha) {
    const h = hex.replace('#', '');
    const r = parseInt(h.substring(0, 2), 16);
    const g = parseInt(h.substring(2, 4), 16);
    const b = parseInt(h.substring(4, 6), 16);
    return `rgba(${r},${g},${b},${alpha})`;
  }

  // eraTintCss(eraId) → { bg: '...', border: '...' }
  // Uses the live CSS variables so inline chip tints repaint on palette switch.
  function eraTintCss(eraId) {
    if (eraId && tokens.era[eraId]) {
      return {
        bg:     `color-mix(in srgb, var(--era-${eraId}) 13%, transparent)`,
        border: `var(--era-${eraId})`,
      };
    }
    return {
      bg:     hexToRgba(tokens.borderStrong, 0.13),
      border: tokens.borderStrong,
    };
  }

  // ── WCAG helpers for inks on fills (ADR-216 D5.6) ─────────────────────────
  function _lum(hex) {
    const h = hex.replace('#', '');
    const v = [0, 2, 4].map(i => parseInt(h.substring(i, i + 2), 16) / 255);
    const lin = u => u <= 0.04045 ? u / 12.92 : Math.pow((u + 0.055) / 1.055, 2.4);
    return 0.2126 * lin(v[0]) + 0.7152 * lin(v[1]) + 0.0722 * lin(v[2]);
  }
  function contrast(a, b) {
    const la = _lum(a), lb = _lum(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }
  // inkOn(fill) → whichever of panel ink / fg has the higher contrast with fill.
  function inkOn(fill) {
    return contrast(fill, tokens.bgPanel) >= contrast(fill, tokens.fg)
      ? tokens.bgPanel : tokens.fg;
  }

  // ── Live palette switching (ADR-216 D9) ───────────────────────────────────
  function applyPalette(id, opts) {
    opts = opts || {};
    let pal = PALETTES.palettes[id];
    if (!pal || !pal.offered) {
      id = PALETTES.default;
      pal = PALETTES.palettes[id];
    }
    const built = buildTokens(pal);
    Object.keys(built).forEach(function (k) {
      if (k === 'era' || k === 'swara') {
        if (!tokens[k]) tokens[k] = {};
        Object.keys(built[k]).forEach(function (kk) { tokens[k][kk] = built[k][kk]; });
      } else {
        tokens[k] = built[k];
      }
    });
    document.documentElement.dataset.palette = id;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', pal.chrome.canvas);
    if (opts.persist !== false) {
      try { localStorage.setItem('bani.palette', id); } catch (e) { /* storage unavailable */ }
    }
    if (opts.announce !== false) {
      try {
        window.dispatchEvent(new CustomEvent('bani:palette', {
          detail: { id: id, palette: pal, preview: !!opts.preview },
        }));
      } catch (e) { /* CustomEvent unavailable */ }
    }
    return id;
  }

  function paletteList() {
    return Object.keys(PALETTES.palettes).map(function (id) {
      return PALETTES.palettes[id];
    });
  }

  // ── get / set API ─────────────────────────────────────────────────────────
  const api = {
    get(key)        { return tokens[key]; },
    set(key, value) { tokens[key] = value; },
    // ADR-126: cakra ring is retired as a colour surface — always returns bgPanel.
    getCakraColor(_n) { return tokens.bgPanel; },
    hexToRgba,
    eraTintCss,
    inkOn,
    applyPalette,
    palettes: paletteList,
    currentPalette() { return tokens._paletteId; },
    // Convenience: dump all tokens as CSS custom properties string.
    toCSSVars() {
      const map = {
        '--bg-deep':       tokens.bgDeep,
        '--bg':            tokens.bg,
        '--bg-panel':      tokens.bgPanel,
        '--bg-input':      tokens.bgInput,
        '--bg-hover':      tokens.bgHover,
        '--bg-active':     tokens.bgActive,
        '--fg':            tokens.fg,
        '--fg-sub':        tokens.fgSub,
        '--fg-dim':        tokens.fgDim,
        '--fg-muted':      tokens.fgMuted,
        '--canvas-fg':     tokens.canvasFg,
        '--border':        tokens.border,
        '--border-strong': tokens.borderStrong,
        '--border-muted':  tokens.borderMuted,
        '--border-faint':  tokens.borderFaint,
        '--accent':        tokens.accent,
        '--accent-sub':    tokens.accentSub,
        '--accent-link':   tokens.accentLink,
        '--accent-warn':   tokens.accentWarn,
        '--accent-danger': tokens.accentDanger,
        '--accent-select': tokens.accentSelect,
        '--accent-match':  tokens.accentMatch,
        '--font-ui':       tokens.fontUi,
        '--font-mono':     tokens.fontMono,
        '--row-act-size':  tokens.rowActSize,
        '--row-act-gap':   tokens.rowActGap,
        '--row-height':    tokens.rowHeight,
        '--chip-gap':      tokens.chipGap,
        '--chip-meta-bg':     tokens.chipMetaBg,
        '--chip-meta-fg':     tokens.chipMetaFg,
        '--chip-meta-border': tokens.chipMetaBorder,
        '--info-icon-size':   tokens.infoIconSize,
        '--search-bg':        tokens.searchFieldBg,
        '--search-border':    tokens.searchFieldBorder,
        '--search-radius':    tokens.searchFieldRadius,
        '--search-height':    tokens.searchFieldHeight,
        '--search-ring':      tokens.searchFieldRing,
      };
      return Object.entries(map)
        .map(([k, v]) => `  ${k}: ${v};`)
        .join('\n');
    }
  };
  // Expose every token as a live getter/setter on THEME.
  Object.keys(tokens).forEach(function (k) {
    Object.defineProperty(api, k, {
      get() { return tokens[k]; },
      set(v) { tokens[k] = v; },
      enumerable: true,
      configurable: true,
    });
  });

  // Make sure the meta theme-colour matches the restored palette.
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', initialPal.chrome.canvas);

  return api;
})();
