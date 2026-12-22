// ── Two-view selector (ADR-030) ───────────────────────────────────────────────
// currentView: primary view — 'graph' (Guru-Shishya) | 'raga' (Mela-Janya)
// currentLayout: sub-mode within graph view — 'trinity' | 'timeline'
//   declared in timeline_view.js (loaded before this file); do not re-declare here.
//   Default is 'trinity' — the trinity layout is always the base graph state.
let currentView = 'graph'; // 'graph' | 'raga'

// ── _updateViewportToolbar: show/hide toolbar buttons based on view/layout ────
// | Button      | graph (trinity)     | graph (timeline)    | raga   |
// | btn-relayout| 'Re-layout', on     | 'Fit', on           | hidden |
// | btn-timeline| visible, off        | visible, active     | hidden |
function _updateViewportToolbar(view, layout) {
  const btnRelayout = document.getElementById('btn-relayout');
  const btnTimeline = document.getElementById('btn-timeline');
  if (view === 'raga') {
    if (btnRelayout) btnRelayout.style.display = 'none';
    if (btnTimeline) btnTimeline.style.display = 'none';
  } else {
    if (btnRelayout) {
      btnRelayout.style.display = '';
      btnRelayout.disabled = false;
      if (layout === 'timeline') {
        btnRelayout.innerHTML = '<i class="vp-icon">&#10021;</i> Fit';
        btnRelayout.title = 'Fit all nodes into view';
      } else {
        btnRelayout.innerHTML = '<i class="vp-icon">&#10227;</i> Re-layout';
        btnRelayout.title = 'Re-run Trinity layout';
      }
    }
    if (btnTimeline) {
      btnTimeline.style.display = '';
      btnTimeline.classList.toggle('active', layout === 'timeline');
    }
  }
}

function switchView(name) {
  if (name === currentView) return;

  currentView = name;

  // Keep every view button in sync (header + inline tutorial buttons).
  document.querySelectorAll('.view-btn').forEach(btn => {
    const explicit = btn.dataset ? btn.dataset.view : null;
    const legacy = (btn.id && btn.id.indexOf('view-btn-') === 0)
      ? btn.id.slice('view-btn-'.length)
      : null;
    const view = explicit || legacy;
    if (view === 'graph' || view === 'raga') {
      btn.classList.toggle('active', view === name);
    }
  });

  _updateViewportToolbar(name, currentLayout);

  const layoutControls = document.getElementById('layout-controls-float');
  const cyLabels  = document.getElementById('cy-labels');
  if (name === 'graph') {
    hideTimelineRuler();
    hideRagaWheel();
    if (typeof window._closeWheelDetailPanel === 'function') window._closeWheelDetailPanel();
    document.getElementById('cy').style.display = '';
    if (cyLabels) cyLabels.style.display = '';
    if (layoutControls) layoutControls.style.display = '';
    if (typeof cy !== 'undefined' && cy) cy.resize();
    // Restore the sub-layout that was active when the user left.
    // Trinity is always the base — re-run it fresh (viewport-normalised).
    if (currentLayout === 'timeline') {
      applyTimelineLayout();
    } else {
      currentLayout = 'trinity';
      applyTrinityTriangleLayout();
    }
    if (typeof cy !== 'undefined' && cy) {
      requestAnimationFrame(() => cy.resize());
    }
    if (typeof scheduleCyChipSync === 'function') scheduleCyChipSync();
  } else if (name === 'raga') {
    hideTimelineRuler();
    document.getElementById('cy').style.display = 'none';
    if (cyLabels) cyLabels.style.display = 'none';
    if (layoutControls) layoutControls.style.display = 'none';
    showRagaWheel(/* skipDraw when sync will redraw */ !!(typeof activeBaniFilter !== 'undefined' && activeBaniFilter));
    // Re-apply the current Bani filter to the wheel (ADR-025 sync gap)
    if (typeof activeBaniFilter !== 'undefined' && activeBaniFilter &&
        typeof syncRagaWheelToFilter === 'function') {
      syncRagaWheelToFilter(activeBaniFilter.type, activeBaniFilter.id);
    }
    // Canonical fallback: if the global trigger staged a pending raga/comp
    // subject while not in raga view, resolve it now on first entry.
    if ((!activeBaniFilter || (activeBaniFilter.type !== 'raga' && activeBaniFilter.type !== 'comp')) &&
        window._pendingWheelSubject && typeof syncRagaWheelToFilter === 'function') {
      syncRagaWheelToFilter(window._pendingWheelSubject.type, window._pendingWheelSubject.id);
      window._pendingWheelSubject = null;
    }
    // ADR-151: if syncRagaWheelToFilter returned early (non-raga/comp filter type or
    // no filter at all), the wheel was made visible but no data cache exists yet.
    // Draw now so the pending WDP restore (window._pendingWdpPlayback) has data to work with.
    // The cache is IIFE-private, so readiness is published as a window flag.
    if (!window._wdpDataReady) drawRagaWheel();
  }
  // ADR-206: each view keeps its own station; redraw the strip for this one.
  if (window.Radio) Radio.onViewChange();
}

// ── vpToggleTimeline: toggle between timeline and trinity layouts ─────────────
function vpToggleTimeline() {
  if (currentView !== 'graph') return;
  if (currentLayout === 'timeline') {
    // Return to trinity (the base graph state)
    hideTimelineRuler();
    currentLayout = 'trinity';
    applyTrinityTriangleLayout();
  } else {
    // Leaving trinity mode: unlock nodes before applying timeline
    cy.nodes().unlock();
    currentLayout = 'timeline';
    applyTimelineLayout();
  }
  _updateViewportToolbar(currentView, currentLayout);
}

// ── Viewport dispatcher functions (ADR-030) ───────────────────────────────────
// These are called by the #viewport-toolbar buttons and dispatch to the
// appropriate implementation depending on the active view.

function vpFit() {
  if (currentView === 'raga') {
    if (window.RagaWheel && typeof window.RagaWheel.fit === 'function') {
      window.RagaWheel.fit();
    } else {
      wheelFit();
    }
  } else {
    cy.fit();
  }
}

function vpRelayout() {
  if (currentView !== 'graph') return;
  // When timeline is active the button is repurposed as Fit.
  if (currentLayout === 'timeline') { cy.fit(undefined, 60); return; }
  relayout();
}

// ── Wheel viewport stub (ADR-030) ─────────────────────────────────────────────
// wheelFit: reset pan/zoom so the full wheel is centred and fits the SVG canvas.
function wheelFit() {
  if (window.RagaWheel && typeof window.RagaWheel.fit === 'function') {
    window.RagaWheel.fit();
  } else {
    if (typeof window.clearWheelLightUp === 'function') window.clearWheelLightUp();
  }
}

// Backward-compatible wrapper (used by bani_flow.js and other callers)
function toggleLayout() {
  vpToggleTimeline();
}

// ── Raga Wheel — show / hide ───────────────────────────────────────────────────
function showRagaWheel(skipDraw) {
  const wheel = document.getElementById('raga-wheel');
  wheel.style.display = '';
  const overlay = document.getElementById('sruti-overlay');
  if (overlay) overlay.style.display = '';
  const navFrame = document.getElementById('wheel-nav-frame');
  if (navFrame) {
    navFrame.classList.add('wheel-nav-visible');
    if (typeof window._renderWheelNav === 'function') window._renderWheelNav();
  }
  if (!skipDraw) drawRagaWheel();
}

function hideRagaWheel() {
  const wheel = document.getElementById('raga-wheel');
  wheel.style.display = 'none';
  wheel.innerHTML = '';
  const navFrame = document.getElementById('wheel-nav-frame');
  if (navFrame) navFrame.classList.remove('wheel-nav-visible');
  if (typeof _svgAbortFromOutside === 'function') _svgAbortFromOutside();
  const overlay = document.getElementById('sruti-overlay');
  if (overlay) {
    overlay.classList.remove('sruti-expanded');
    overlay.setAttribute('aria-hidden', 'true');
    overlay.style.display = 'none';
  }
  if (window.RagaWheel && window.RagaWheel._sruti) window.RagaWheel._sruti.expanded = false;
}

// ── Raga Wheel — SVG rendering (ADR-023) ──────────────────────────────────────
(function() {

// ADR-126: cakra ring is retired as a colour surface — always returns bgPanel.
// Shim retained so call-site change is minimal and future ADRs can re-introduce cakra colour.
function getCakraColor(_n) { return THEME.bgPanel; }

// ── Viewport-responsive zoom cap ──────────────────────────────────────────────
// Phones can zoom deep (3–4×) to read the inner swara rings; the WDP is held
// at natural visual size on phones (see _wdpVisualScale) so a fixed-size card
// always leaves enough SVG real estate to pinch/scroll back out from. Desktops
// keep the WDP-width cap: at ZOOM_MAX the 228px WDP occupies (viewport_min −
// 80px), leaving ≥80px of accessible SVG even with the panel open.
function _computeWheelZoomMax() {
  const minDim = Math.min(window.innerWidth, window.innerHeight);
  if (window.matchMedia('(max-width: 768px)').matches) {
    return Math.max(2.5, Math.min(4.0, minDim / 120));
  }
  const WDP_WIDTH = 228;    // CSS fixed width of #wheel-detail-panel
  const ACCESSIBLE_PX = 80; // min SVG strip to keep reachable
  return Math.max(1.2, Math.min(4.0, (minDim - ACCESSIBLE_PX) / WDP_WIDTH));
}
window.addEventListener('resize', () => {
  const maxScale = _computeWheelZoomMax();
  if (RagaWheel._state.scale > maxScale) {
    RagaWheel._state.scale = maxScale;
    const wheelEl = document.getElementById('raga-wheel');
    if (wheelEl && wheelEl.style.display !== 'none') RagaWheel._applyTransform();
  }
  if (typeof window.renderRadioWheelBoxFlow === 'function') window.renderRadioWheelBoxFlow();
}, { passive: true });

function svgEl(tag, attrs) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

// Read chip design tokens from CSS custom properties once per call.
// Uses the solid border colour as SVG fill base (avoids color-mix() SVG attr issues).
// ADR-073: mela labels remain on the legacy dark pill; only janya + comp use chip tokens.
function _readChipTokens() {
  const cs = getComputedStyle(document.documentElement);
  return {
    ragaBorder: cs.getPropertyValue('--chip-raga-border').trim() || THEME.accentMatch,
    compBorder: cs.getPropertyValue('--chip-comp-border').trim() || THEME.accent,
    radius:     parseFloat(cs.getPropertyValue('--chip-border-radius')) || 4,
  };
}

function _readChipSpacingK() {
  const cs = getComputedStyle(document.documentElement);
  const v = parseFloat(cs.getPropertyValue('--wheel-chip-spacing-k'));
  return Number.isFinite(v) && v > 0 ? v : 1.15;
}

// Append a text label with a background pill to `layer`.
// cx, cy: centre of the label. extraAttrs: additional SVG text attributes (e.g. class).
// clickHandler: optional fn(e) — when provided the pill background <rect> becomes a
//   pointer-events hit target (pointer-events: all) and the handler fires on click.
//   This makes the entire pill area tappable on mobile, not just the circle node.
//   class and data-* attrs are hoisted onto the wrapper <g> so querySelectorAll works.
// chipVariant (in extraAttrs): 'raga' | 'comp' — token-driven chip styling matching
//   the panel chips (ADR-073). Omit for the legacy dark pill.
// rotate (in extraAttrs): SVG rotate() arg string (e.g. '45, 100, 200') — applied to
//   the wrapper <g> as transform:rotate(...). Used by mela rim labels.
// wrapOpacity (in extraAttrs): envelope opacity applied to the wrapper <g>. Supports
//   dimming effects; multiplies with per-rect fill opacity.
// Returns the <text> element.
function _labelWithBg(layer, text, cx, cy, fontSize, extraAttrs, clickHandler) {
  const PAD_X = 3, PAD_Y = 1.5;
  const variant = extraAttrs && extraAttrs.chipVariant;
  const glyph = variant === 'raga' ? '\u25c8\u00a0' : variant === 'comp' ? '\u266a\u00a0' : '';
  const displayText = glyph + text;
  // Estimate text width from character count (monospace approximation).
  // Include glyph prefix in width calculation when chip variant is active.
  const charW = fontSize * 0.55;
  const tw = displayText.length * charW + PAD_X * 2;
  const th = fontSize + PAD_Y * 2;

  // Wrapper group: carries class/data-* attrs for querySelectorAll selectors.
  // The group itself is never a hit target (no fill/stroke geometry).
  const wrapAttrs = { 'pointer-events': 'none' };
  if (extraAttrs) {
    if (extraAttrs.class) wrapAttrs.class = extraAttrs.class;
    if (extraAttrs.rotate !== undefined) wrapAttrs.transform = 'rotate(' + extraAttrs.rotate + ')';
    if (extraAttrs.wrapOpacity !== undefined) wrapAttrs.opacity = extraAttrs.wrapOpacity;
    for (const [k, v] of Object.entries(extraAttrs)) {
      if (k.startsWith('data-')) wrapAttrs[k] = v;
    }
  }
  const wrap = svgEl('g', wrapAttrs);

  // Chip variant: dark substrate with token-coloured border and text (ADR-073).
  // Using THEME.bgDeep as fill keeps the chip legible over any cakra-sector colour.
  // Mela/janya/comp labels all use chipVariant now; legacy dark-only pill is unused.
  let fillColor = THEME.labelOutline, fillOpacity = 0.72;
  let strokeColor = 'none', strokeWidth = 0;
  let textColor = (extraAttrs && extraAttrs.fill) || THEME.fg;
  const chipRadius = variant ? _readChipTokens().radius : 2;
  if (variant === 'raga' || variant === 'comp') {
    const tok = _readChipTokens();
    const base = variant === 'raga' ? tok.ragaBorder : tok.compBorder;
    fillColor   = THEME.bgDeep;  // near-opaque dark bg — legible over any cakra colour
    fillOpacity = 0.92;
    strokeColor = base;
    strokeWidth = 1;
    textColor   = base;
  }

  // The rect is the actual hit target when a clickHandler is provided.
  // pointer-events: all makes it respond even when fill is semi-transparent.
  const rectAttrs = {
    x: cx - tw / 2, y: cy - th / 2,
    width: tw, height: th, rx: chipRadius, ry: chipRadius,
    fill: fillColor, opacity: fillOpacity,
    'pointer-events': clickHandler ? 'all' : 'none'
  };
  if (strokeWidth) {
    rectAttrs.stroke = strokeColor;
    rectAttrs['stroke-width'] = strokeWidth;
  }
  const rectEl = svgEl('rect', rectAttrs);
  if (clickHandler) {
    rectEl.style.cursor = 'pointer';
    rectEl.addEventListener('click', (e) => { e.stopPropagation(); clickHandler(e); });
  }
  wrap.appendChild(rectEl);

  // Build text attrs — strip class, data-*, chipVariant, rotate, wrapOpacity (handled above).
  const _SKIP = new Set(['class', 'chipVariant', 'rotate', 'wrapOpacity']);
  const textAttrs = {};
  if (extraAttrs) {
    for (const [k, v] of Object.entries(extraAttrs)) {
      if (!_SKIP.has(k) && !k.startsWith('data-')) textAttrs[k] = v;
    }
  }
  // Override fill with chip colour when variant is active.
  if (variant === 'raga' || variant === 'comp') textAttrs.fill = textColor;
  const t = svgEl('text', Object.assign({
    x: cx, y: cy,
    'text-anchor': 'middle', 'dominant-baseline': 'middle',
    'pointer-events': 'none'
  }, textAttrs));
  t.textContent = displayText;
  wrap.appendChild(t);

  layer.appendChild(wrap);
  return t;
}

function polar(cx, cy, r, angleDeg) {
  const rad = (angleDeg - 90) * Math.PI / 180;
  return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
}

function polarRad(cx, cy, r, angleRad) {
  const rad = angleRad - Math.PI / 2;
  return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
}

// ADR-093: deterministic ring/fan solver based on minimum arc-length spacing.
function solveRingLayout(opts) {
  if (!opts || !opts.n || opts.n < 1) return { radius: 0, spread: 0, angles: [] };
  const padX = opts.fontSize * 0.6;
  const chipWidth = Math.max(1, opts.maxLabelChars || 1) * opts.fontSize * 0.55 + padX * 2;
  const sMin = opts.k * chipWidth;

  if (opts.closedRim) {
    const rRequired = opts.n * sMin / (2 * Math.PI);
    const radius = Math.max(opts.closedRim.rBaseline, rRequired);
    const angles = Array.from({ length: opts.n }, (_, i) => i * 2 * Math.PI / opts.n);
    return { radius, spread: 2 * Math.PI, angles };
  }

  if (opts.openFan) {
    const { anchorAngle, maxSpread, rBaseline } = opts.openFan;
    const spreadAtBaseline = opts.n === 1 ? 0 : ((opts.n - 1) * sMin) / Math.max(1e-6, rBaseline);
    let spread, radius;
    if (spreadAtBaseline <= maxSpread) {
      spread = spreadAtBaseline;
      radius = rBaseline;
    } else {
      spread = maxSpread;
      radius = opts.n === 1 ? rBaseline : ((opts.n - 1) * sMin) / Math.max(1e-6, maxSpread);
    }
    const angles = opts.n === 1
      ? [anchorAngle]
      : Array.from({ length: opts.n }, (_, i) =>
          anchorAngle - spread / 2 + (spread / (opts.n - 1)) * i
        );
    return { radius, spread, angles };
  }

  throw new Error('solveRingLayout: must specify closedRim or openFan');
}

function sectorPath(cx, cy, r1, r2, startDeg, endDeg) {
  const s1 = polar(cx, cy, r1, startDeg), e1 = polar(cx, cy, r1, endDeg);
  const s2 = polar(cx, cy, r2, startDeg), e2 = polar(cx, cy, r2, endDeg);
  const large = (endDeg - startDeg) > 180 ? 1 : 0;
  return [
    `M ${s1.x} ${s1.y}`,
    `A ${r1} ${r1} 0 ${large} 1 ${e1.x} ${e1.y}`,
    `L ${e2.x} ${e2.y}`,
    `A ${r2} ${r2} 0 ${large} 0 ${s2.x} ${s2.y}`,
    'Z'
  ].join(' ');
}

function abbrev(name, maxLen) {
  if (!name) return '';
  if (name.length <= maxLen) return name;
  const parts = name.match(/[A-Z][a-z]*/g);
  if (parts && parts.length >= 2) return parts.map(p => p[0]).join('');
  return name.slice(0, maxLen - 1) + '\u2026';
}

// Extract a short display title from a YouTube label.
// Labels follow the pattern: "<piece> · <raga> - <artist>, <venue> <year>"
// We want just the piece name (before the first ' · ' or ' - ').
// Falls back to the full label truncated to 28 chars.
function _ytShortTitle(label) {
  if (!label) return '';
  // Try ' · ' separator first (most common in this dataset)
  const dotIdx = label.indexOf(' \u00b7 ');
  if (dotIdx > 0) return label.slice(0, dotIdx).trim();
  // Try ' - ' separator
  const dashIdx = label.indexOf(' - ');
  if (dashIdx > 0) return label.slice(0, dashIdx).trim();
  // Fallback: truncate
  return label.length > 28 ? label.slice(0, 27) + '\u2026' : label;
}

// Population lens: aggregate each mela and its janyas once per draw.
// Recordings include structured performances and non-lecdem media tracks;
// lecdems are deduplicated when both a raga and one of its compositions point
// to the same media item. All counts roll up to the parent melakarta.
function _buildMelaPopulation(melaByNum, janyasByMela, compositions,
    ragaToPerf, elements, lecdemsAboutRaga, lecdemsAboutComposition) {
  const compRagaById = {};
  compositions.forEach(c => { if (c.id) compRagaById[c.id] = c.raga_id || null; });

  const recordingsByRaga = {};
  Object.entries(ragaToPerf || {}).forEach(([ragaId, perfs]) => {
    recordingsByRaga[ragaId] = (perfs || []).length;
  });
  (elements || []).forEach(el => {
    if (!el.data || el.data.source !== undefined) return;
    (el.data.tracks || []).forEach(tr => {
      if (tr.kind === 'lecdem') return;
      const ragaId = tr.raga_id || compRagaById[tr.composition_id];
      if (!ragaId) return;
      recordingsByRaga[ragaId] = (recordingsByRaga[ragaId] || 0) + 1;
    });
  });

  const populationByMela = {};
  Object.keys(melaByNum || {}).forEach(n => {
    const mela = melaByNum[n];
    if (!mela) return;
    const janyas = janyasByMela[mela.id] || [];
    const ragaIds = [mela.id].concat(janyas.map(j => j.id));
    const ragaIdSet = new Set(ragaIds);
    const compIds = compositions.filter(c => ragaIdSet.has(c.raga_id)).map(c => c.id);
    const lecdemKeys = new Set();
    const collectLecdem = ref => {
      const key = ref.media_key || ref.video_id || (ref.lecturer_id + '::' + (ref.label || ''));
      if (key) lecdemKeys.add(key);
    };
    ragaIds.forEach(ragaId => ((lecdemsAboutRaga || {})[ragaId] || []).forEach(collectLecdem));
    compIds.forEach(compId => ((lecdemsAboutComposition || {})[compId] || []).forEach(collectLecdem));
    const recordings = ragaIds.reduce((sum, ragaId) => sum + (recordingsByRaga[ragaId] || 0), 0);
    const stats = {
      janyas: janyas.length,
      compositions: compIds.length,
      recordings,
      lecdems: lecdemKeys.size,
    };
    stats.total = stats.janyas + stats.compositions + stats.recordings + stats.lecdems;
    populationByMela[mela.id] = stats;
  });
  return populationByMela;
}

// Logarithmic scale from the population sketches: zero stays empty, every
// populated mark has a visible 12% stub, and the largest mela fills its orbit.
function _melaPopulationFraction(total, maxTotal) {
  if (!Number.isFinite(total) || total <= 0) return 0;
  if (!Number.isFinite(maxTotal) || maxTotal <= total) return 1;
  return Math.min(1, Math.max(0.12, Math.log2(total + 1) / Math.log2(maxTotal + 1)));
}

// Sketch D (mala): four bead orbits per mela spoke — janyas, compositions,
// recordings, lecdems — each orbit scaled to its own largest count. Empty
// orbits draw a hollow ring so a gap is visible everywhere.
const _MALA_KINDS = ['janyas', 'compositions', 'recordings', 'lecdems'];

function _malaOrbitMaxima(populationByMela) {
  const maxima = { janyas: 0, compositions: 0, recordings: 0, lecdems: 0 };
  Object.values(populationByMela || {}).forEach(stats => {
    if (!stats) return;
    _MALA_KINDS.forEach(kind => {
      const count = stats[kind] || 0;
      if (count > maxima[kind]) maxima[kind] = count;
    });
  });
  return maxima;
}

function _malaOrbitRadii(minDim) {
  const step = minDim * 0.019;
  const r0 = minDim * 0.434;
  return [0, 1, 2, 3].map(i => r0 + i * step);
}

function _malaBeadRadius(count, maxCount, minDim) {
  const orbitStep = minDim * 0.019;
  const maxR = Math.max(3.4, orbitStep * 0.425);
  const emptyR = Math.max(1.4, maxR * 0.309);
  if (!count || !maxCount) return emptyR;
  const baseR = Math.max(1.5, maxR * 0.3235);
  const frac = _melaPopulationFraction(count, maxCount);
  return baseR + (maxR - baseR) * frac;
}

// Narrow viewports hit the 6.5px mela-chip font floor before the radial band can
// hold the longest mela name, so the chip tips cross the mala bead orbits. Keep
// the desktop layout untouched, but on phones scale the whole inner wheel
// (decoding rings, mela slot ring and all inner label fonts) by one factor so
// the scaled chip tip lands just inside the first orbit's reserved clearance.
function _wheelInnerLayout(minDim, maxMelaChars) {
  const orbits = _malaOrbitRadii(minDim);
  const rMela = minDim * 0.256;
  const gap = minDim * 0.003;
  const reserve = minDim * 0.012;
  const chars = Math.max(1, maxMelaChars || 1) + 2;
  const band = orbits[0] - rMela - gap - reserve;
  const fontByMala = (band - 6) / (chars * 0.55);
  const fontBase = Math.max(6.5, Math.min(minDim * 0.0165, fontByMala));
  const labelSpan = chars * fontBase * 0.55;
  const fitTip = orbits[0] - reserve - 6; // 6 = chip horizontal padding (2 × _PAD_X)
  const unscaled = rMela + gap + labelSpan;
  const rawScale = unscaled > 0 ? fitTip / unscaled : 1;
  const scale = rawScale >= 1 ? 1 : Math.max(0.5, rawScale);
  return { scale, fontBase };
}

let _tooltipGroup = null;
function showWheelTooltip(svg, x, y, lines) {
  hideWheelTooltip();
  const PAD = 8, LINE_H = 16;
  const maxLen = Math.max(...lines.map(l => l.length));
  const tw = maxLen * 6.5 + PAD * 2;
  const th = lines.length * LINE_H + PAD * 2;
  const svgH = svg.clientHeight || 600;
  // Always render in the bottom-left corner — far from the wheel centre where
  // nodes are tapped, so the caption never occludes the target element.
  const tx = PAD;
  const ty = svgH - th - PAD;
  const g = svgEl('g', { id: 'raga-wheel-tooltip', 'pointer-events': 'none' });
  g.appendChild(svgEl('rect', {
    x: tx, y: ty, width: tw, height: th, rx: 4, ry: 4,
    fill: THEME.labelOutline, stroke: THEME.edgeLine, 'stroke-width': 1, opacity: 0.95
  }));
  lines.forEach((line, i) => {
    const t = svgEl('text', {
      x: tx + PAD, y: ty + PAD + LINE_H * i + LINE_H * 0.75,
      fill: i === 0 ? THEME.fg : THEME.fgMuted,
      'font-size': i === 0 ? '12px' : '11px', 'font-family': 'inherit',
    });
    t.textContent = line;
    g.appendChild(t);
  });
  svg.appendChild(g);
  _tooltipGroup = g;
}
function hideWheelTooltip() {
  if (_tooltipGroup) { _tooltipGroup.remove(); _tooltipGroup = null; }
}

function _readMalaColors() {
  const cs = getComputedStyle(document.documentElement);
  const lecdem = cs.getPropertyValue('--lecdem-glyph').trim() || THEME.swara.N2;
  return {
    janyas: THEME.accentMatch,
    compositions: THEME.accent,
    recordings: THEME.swara.D1,
    lecdems: lecdem,
  };
}

// Sketch D population layer: one thread per mela spoke from the chip tip to
// the outermost orbit, with four beads (kind = orbit, count = radius). Empty
// orbits are hollow rings. Pointer-events stay off so mela hit targets own
// hover/click; the layer dims with the existing mela light-up.
function _renderMalaLayer(vp, cx, cy, minDim, melaGroups, populationByMela) {
  const g = svgEl('g', { id: 'mela-mala', class: 'mela-mala', 'pointer-events': 'none' });
  const orbits = _malaOrbitRadii(minDim);
  const maxima = _malaOrbitMaxima(populationByMela);
  const colors = _readMalaColors();
  const strandStroke = THEME.borderStrong;
  const threadWidth = Math.max(0.4, minDim * 0.00065);
  const hollowWidth = Math.max(0.7, minDim * 0.00085);
  const tips = (RagaWheel._geometry && RagaWheel._geometry.rMelaHead) || {};
  const outerOrbit = orbits[orbits.length - 1];
  melaGroups.forEach(({ n, angleRad, raga }) => {
    const stats = raga ? populationByMela[raga.id] : null;
    const strand = svgEl('g', {
      class: 'mala-strand',
      'data-mala-mela': n,
      'data-mala-id': raga ? raga.id : '',
    });
    const chipTip = tips[n] || 0;
    const tipR = Math.max(minDim * 0.2, Math.min(chipTip || orbits[0] - minDim * 0.04,
      orbits[0] - minDim * 0.004));
    const tip = polarRad(cx, cy, tipR, angleRad);
    const tail = polarRad(cx, cy, outerOrbit, angleRad);
    strand.appendChild(svgEl('line', {
      x1: tip.x, y1: tip.y, x2: tail.x, y2: tail.y,
      stroke: strandStroke, 'stroke-width': threadWidth, opacity: 0.8,
      'pointer-events': 'none',
    }));
    _MALA_KINDS.forEach((kind, i) => {
      const count = stats ? (stats[kind] || 0) : 0;
      const r = _malaBeadRadius(count, maxima[kind], minDim);
      const p = polarRad(cx, cy, orbits[i], angleRad);
      const attrs = {
        class: 'mala-bead' + (count ? '' : ' mala-bead-empty'),
        cx: p.x, cy: p.y, r: r,
        'data-mala-mela': n,
        'data-mala-kind': kind,
        'data-mala-orbit': i,
        'data-mala-count': count,
        'pointer-events': 'none',
      };
      if (count) {
        attrs.fill = colors[kind];
        attrs.opacity = 0.95;
      } else {
        attrs.fill = THEME.bgDeep;
        attrs.stroke = strandStroke;
        attrs['stroke-width'] = hollowWidth;
        attrs.opacity = 0.9;
      }
      strand.appendChild(svgEl('circle', attrs));
    });
    g.appendChild(strand);
  });
  vp.appendChild(g);
  return g;
}

let _expandedMela = null, _expandedJanya = null, _expandedComp = null;
let _labelLayer = null;  // top-most <g> in vp — all text labels go here
let _wdpData = null;     // Option B: panel data cache (set in drawRagaWheel)
let _wdpMelaNum = null;  // ADR-140: melakarta number of the currently open WDP (null = closed)
let _wheelNavMela = null; // last selected melakarta — global nav frame stays live after WDP closes
let _wdpCorner  = null;  // ADR-140: anchor corner of current WDP ('tl'|'tr'|'bl'|'br')
let _wdpCompRaga = null; // ADR-192: raga id whose composition panel is open (null = closed)
let _wdpRecComp  = null; // ADR-193: composition id whose recordings leaf is open (null = closed)

// ADR-192: gap (screen px) between the raga panel's outer corner and the child
// composition panel, so the two cards read as a chain rather than one blob.
const _WDP_COMP_GAP = 6;
// ADR-193: same idea for the next hop — composition card to recordings leaf.
const _WDP_REC_GAP = _WDP_COMP_GAP;

// ── Wheel Detail Panels (Option B, ADR-096; telescoping ADR-192/193) ───────
// #wheel-detail-panel is the raga panel (mela + its janyas). #wheel-comp-panel
// is the child card holding composition+composer pair rows for whichever raga
// chip was clicked; #wheel-rec-panel is the leaf holding the recordings of the
// selected composition. Each card pins the previous card's outward edge so
// detail telescopes away from the wheel.

function _closeWheelRecPanel() {
  _wdpRecComp = null;
  // Clear the selected pair row so re-clicking it opens a fresh leaf (the × on
  // the leaf would otherwise leave the row stuck in its active state).
  const compPanel = document.getElementById('wheel-comp-panel');
  if (compPanel) {
    compPanel.querySelectorAll('.wdp-comp-row.wdp-active').forEach(r => r.classList.remove('wdp-active'));
  }
  const panel = document.getElementById('wheel-rec-panel');
  if (panel) {
    panel.classList.remove('wdp-open');
    panel.innerHTML = '';
    panel.style.left            = '';
    panel.style.top             = '';
    panel.style.transform       = '';
    panel.style.transformOrigin = '';
  }
  _refreshRadioWheelBoxFlow();
}
window._closeWheelRecPanel = _closeWheelRecPanel;

function _closeWheelCompPanel() {
  _wdpCompRaga = null;
  _closeWheelRecPanel();
  const panel = document.getElementById('wheel-comp-panel');
  if (panel) {
    panel.classList.remove('wdp-open');
    panel.innerHTML = '';
    panel.style.left            = '';
    panel.style.top             = '';
    panel.style.transform       = '';
    panel.style.transformOrigin = '';
  }
  _refreshRadioWheelBoxFlow();
}
window._closeWheelCompPanel = _closeWheelCompPanel;

function _closeWheelDetailPanel() {
  _wdpMelaNum = null;
  _wdpCorner  = null;
  const panel = document.getElementById('wheel-detail-panel');
  if (panel) {
    panel.classList.remove('wdp-open');
    panel.innerHTML = '';
    panel.style.left            = '';
    panel.style.top             = '';
    panel.style.transform       = '';
    panel.style.transformOrigin = '';
  }
  _closeWheelCompPanel();
  _refreshRadioWheelBoxFlow();
}
window._closeWheelDetailPanel = _closeWheelDetailPanel;

// ADR-140 §Corner: reposition the WDP so the correct corner is anchored just
// outside the mela arc outer edge. The anchor corner is chosen by visual
// quadrant so the panel always fans AWAY from the wheel centre:
//   [  0°,  90°] top-right  -> bottom-left  (panel extends upper-right)
//   [ 90°, 180°] bot-right  -> top-left     (panel extends lower-right)
//   [180°, 270°] bot-left   -> top-right    (panel extends lower-left)
//   [270°, 360°] top-left   -> bottom-right (panel extends upper-left)
// 0° = 12-o'clock, clockwise. Called every _applyTransform() frame.
// Phones keep the WDP at natural size while the wheel zooms: the card stays
// legible and always leaves canvas real estate to pinch back out from.
function _wdpVisualScale() {
  const s = RagaWheel._state.scale;
  return window.matchMedia('(max-width: 768px)').matches ? Math.min(s, 1) : s;
}

function _positionWdpAtMela(melaNum) {
  const panel = document.getElementById('wheel-detail-panel');
  if (!panel || !panel.classList.contains('wdp-open')) return;
  const g = RagaWheel._geometry;
  if (!g.cx || !g.rMela) return;
  const s = RagaWheel._state;

  // SVG local: anchor just past the outer tip of the mela chip so the chip
  // itself remains visible and clickable. rMelaHead[melaNum] is the outer-tip
  // radius stored during drawRagaWheel; fall back to rMela+12 if unavailable.
  const rHead = (g.rMelaHead && g.rMelaHead[melaNum]) ? g.rMelaHead[melaNum] + 8 : g.rMela + 12;
  const thetaDeg = (melaNum - 0.5) * 5;
  const thetaRad = (thetaDeg - 90) * Math.PI / 180;
  const lx = g.cx + rHead * Math.cos(thetaRad);
  const ly = g.cy + rHead * Math.sin(thetaRad);

  const rx = lx;
  const ry = ly;
  const screenX = rx * s.scale + s.panX;
  const screenY = ry * s.scale + s.panY;

  // Compute visual angle (0 = 12-o'clock, CW) accounting for wheel rotation.
  // Pick the corner that touches the mela so the panel fans outward.
  const visualAngleRad = Math.atan2(ry - g.cy, rx - g.cx);
  const visualAngleDeg = (((visualAngleRad + Math.PI / 2) * 180 / Math.PI) + 360) % 360;
  let corner;
  if      (visualAngleDeg <  90) corner = 'bl';  // top-right  -> bottom-left anchor
  else if (visualAngleDeg < 180) corner = 'tl';  // bot-right  -> top-left anchor
  else if (visualAngleDeg < 270) corner = 'tr';  // bot-left   -> top-right anchor
  else                           corner = 'br';  // top-left   -> bottom-right anchor
  _wdpCorner = corner;

  // Place left/top so the chosen corner sits at (screenX, screenY).
  // transform-origin must match so scale() expands from that same corner.
  const W = panel.offsetWidth  || 0;
  const H = panel.offsetHeight || 0;
  let L, T;
  switch (corner) {
    case 'tl': L = screenX;     T = screenY;     break;
    case 'tr': L = screenX - W; T = screenY;     break;
    case 'bl': L = screenX;     T = screenY - H; break;
    case 'br': L = screenX - W; T = screenY - H; break;
  }
  const ORIGINS = { tl: '0 0', tr: '100% 0', bl: '0 100%', br: '100% 100%' };
  panel.style.left            = L + 'px';
  panel.style.top             = T + 'px';
  panel.style.transform       = 'scale(' + _wdpVisualScale() + ')';
  panel.style.transformOrigin = ORIGINS[corner];
  _positionCompPanel();
  _refreshRadioWheelBoxFlow();
}

// ADR-192: place the composition child immediately beside the raga chip that
// opened it — same outward side as the WDP fan, top aligned to the chip's row —
// so the click and its result stay spatially tied. Clamped to the parent panel's
// vertical span. Called on every _applyTransform() frame and on list scroll.
function _positionCompPanel() {
  const comp = document.getElementById('wheel-comp-panel');
  if (!comp || !comp.classList.contains('wdp-open')) return;
  const ragaPanel = document.getElementById('wheel-detail-panel');
  if (!ragaPanel || !ragaPanel.classList.contains('wdp-open')) return;
  const wrap = document.getElementById('cy-wrap') || ragaPanel.offsetParent;
  if (!wrap) return;

  const s = RagaWheel._state;
  const c = _wdpCorner || 'bl';
  const toRight = (c === 'bl' || c === 'tl');  // same fan rule as _positionWdpAtMela

  const wrapRect  = wrap.getBoundingClientRect();
  const panelRect = ragaPanel.getBoundingClientRect();
  // offset* coordinates are measured from the offsetParent's padding edge, which
  // is shifted by wrap.scrollLeft/scrollTop — subtract the scroll so screen rects
  // map back into the coordinate space style.left/top are written in (the wrap
  // can scroll horizontally when the view window is inset).
  const wrapLeft = wrapRect.left - (wrap.scrollLeft || 0);
  const wrapTop  = wrapRect.top  - (wrap.scrollTop  || 0);
  const CW = comp.offsetWidth  || 0;
  const CH = comp.offsetHeight || 0;
  const GAP = _WDP_COMP_GAP;

  // Horizontal: just outside the raga panel's outward edge.
  const left = toRight
    ? (panelRect.right - wrapLeft) + GAP
    : (panelRect.left - wrapLeft) - CW * s.scale - GAP;

  // Vertical: centre the child on the clicked chip's row so the selected raga
  // points into the compositions it owns, then clamp to the view window so the
  // card never runs off-screen (the child sits beside the parent, not on it).
  const chip = ragaPanel.querySelector('.wdp-chip.wdp-raga.wdp-selected');
  let top;
  if (chip) {
    const chipRect = chip.getBoundingClientRect();
    const chipCenter = chipRect.top - wrapTop + chipRect.height / 2;
    top = chipCenter - CH * s.scale / 2;
  } else {
    top = panelRect.top - wrapTop;
  }
  const maxTop = wrapRect.height - CH * s.scale - 8;
  top = (maxTop > 8) ? Math.min(Math.max(top, 8), maxTop) : 8;

  comp.style.left            = left + 'px';
  comp.style.top             = top + 'px';
  comp.style.transform       = 'scale(' + s.scale + ')';
  comp.style.transformOrigin = '0 0';
  _positionRecPanel();
  _refreshRadioWheelBoxFlow();
}
window._positionCompPanel = _positionCompPanel;

// ADR-193: place the recordings leaf immediately outside the composition card,
// on the side the composition card already occupies, vertically centred on the
// selected composition+composer row. Same clamping contract as the comp card.
function _positionRecPanel() {
  const rec = document.getElementById('wheel-rec-panel');
  if (!rec || !rec.classList.contains('wdp-open')) return;
  const compPanel = document.getElementById('wheel-comp-panel');
  const ragaPanel = document.getElementById('wheel-detail-panel');
  if (!compPanel || !compPanel.classList.contains('wdp-open')) return;
  if (!ragaPanel || !ragaPanel.classList.contains('wdp-open')) return;
  const wrap = document.getElementById('cy-wrap') || compPanel.offsetParent;
  if (!wrap) return;

  const s = RagaWheel._state;
  const wrapRect  = wrap.getBoundingClientRect();
  const compRect  = compPanel.getBoundingClientRect();
  const ragaRect  = ragaPanel.getBoundingClientRect();
  // Same scroll correction as _positionCompPanel: map screen rects into the
  // offsetParent coordinate space that style.left/top are written in.
  const wrapLeft = wrapRect.left - (wrap.scrollLeft || 0);
  const wrapTop  = wrapRect.top  - (wrap.scrollTop  || 0);
  const RW = rec.offsetWidth  || 0;
  const RH = rec.offsetHeight || 0;
  const GAP = _WDP_REC_GAP;

  // Inherit the composition card's direction relative to the raga panel so the
  // chain keeps fanning outward instead of folding back over itself.
  const toRight = compRect.left >= ragaRect.left;
  const left = toRight
    ? (compRect.right - wrapLeft) + GAP
    : (compRect.left - wrapLeft) - RW * s.scale - GAP;

  const row = compPanel.querySelector('.wdp-comp-row.wdp-active');
  let top;
  if (row) {
    const rowRect = row.getBoundingClientRect();
    const rowCenter = rowRect.top - wrapTop + rowRect.height / 2;
    top = rowCenter - RH * s.scale / 2;
  } else {
    top = compRect.top - wrapTop;
  }
  const maxTop = wrapRect.height - RH * s.scale - 8;
  top = (maxTop > 8) ? Math.min(Math.max(top, 8), maxTop) : 8;

  rec.style.left            = left + 'px';
  rec.style.top             = top + 'px';
  rec.style.transform       = 'scale(' + s.scale + ')';
  rec.style.transformOrigin = '0 0';
  _refreshRadioWheelBoxFlow();
}
window._positionRecPanel = _positionRecPanel;

// ADR-193: the three-card chain can outgrow the view window between the two
// sidebars. After the leaf opens, nudge the wheel pan just enough to bring the
// whole chain inside the visible area (sidebars are the horizontal bounds).
function _visibleSidebarEdge(side) {
  const el = document.getElementById(side === 'left' ? 'left-sidebar' : 'right-sidebar');
  if (!el || getComputedStyle(el).display === 'none') {
    return side === 'left' ? 0 : window.innerWidth;
  }
  const r = el.getBoundingClientRect();
  if (side === 'left') return (r.width > 0 && r.right > 0) ? Math.max(0, r.right) : 0;
  return (r.width > 0 && r.left < window.innerWidth) ? Math.min(window.innerWidth, r.left) : window.innerWidth;
}

function _panChainIntoView() {
  const s = RagaWheel._state;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  ['wheel-detail-panel', 'wheel-comp-panel', 'wheel-rec-panel'].forEach(id => {
    const el = document.getElementById(id);
    if (!el || !el.classList.contains('wdp-open')) return;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    minX = Math.min(minX, r.left); maxX = Math.max(maxX, r.right);
    minY = Math.min(minY, r.top);  maxY = Math.max(maxY, r.bottom);
  });
  if (!isFinite(minX)) return;

  const pad = 10;
  const leftBound  = _visibleSidebarEdge('left')  + pad;
  const rightBound = _visibleSidebarEdge('right') - pad;
  const topBound   = 60;
  const bottomBound = window.innerHeight - 80;
  let dx = 0, dy = 0;
  if (maxX - minX > rightBound - leftBound) {
    // Chain wider than the window — centre it; some clipping is unavoidable.
    dx = (leftBound + rightBound) / 2 - (minX + maxX) / 2;
  } else if (minX < leftBound) {
    dx = leftBound - minX;
  } else if (maxX > rightBound) {
    dx = rightBound - maxX;
  }
  if (minY < topBound) dy = topBound - minY;
  else if (maxY > bottomBound) dy = bottomBound - maxY;
  if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return;

  if (_animRafId) { cancelAnimationFrame(_animRafId); _animRafId = null; }
  const startX = s.panX, startY = s.panY;
  const start = performance.now();
  function step(now) {
    const t = Math.min((now - start) / 220, 1);
    const e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    s.panX = startX + dx * e;
    s.panY = startY + dy * e;
    _applyTransform();
    if (t < 1) { _animRafId = requestAnimationFrame(step); }
    else { _animRafId = null; }
  }
  _animRafId = requestAnimationFrame(step);
}
window._panChainIntoView = _panChainIntoView;

// ADR-140: Smoothly pan the wheel so the mela arc centre lands at the middle
// of the viewport. Zoom is preserved. Uses the _animRafId slot so any
// in-flight animation is cancelled before starting a new one.
function _animateWheelToMela(melaNum, durationMs) {
  const g = RagaWheel._geometry;
  if (!g.cx || !g.rMela) return;
  const svg = document.getElementById('raga-wheel');
  if (!svg) return;
  const W = svg.clientWidth  || svg.parentElement.clientWidth  || 800;
  const H = svg.clientHeight || svg.parentElement.clientHeight || 600;
  const s = RagaWheel._state;
  // SVG local: midpoint along the mela chip (halfway between arc edge and chip tip).
  // Centring on the midpoint keeps both the chip and the WDP in view.
  const rMid = (g.rMelaHead && g.rMelaHead[melaNum])
    ? (g.rMela + g.rMelaHead[melaNum]) / 2
    : g.rMela;
  const thetaDeg = (melaNum - 0.5) * 5;
  const thetaRad = (thetaDeg - 90) * Math.PI / 180;
  const lx = g.cx + rMid * Math.cos(thetaRad);
  const ly = g.cy + rMid * Math.sin(thetaRad);
  const rx = lx;
  const ry = ly;
  // Compute target pan to centre the WDP panel (not just the anchor point).
  // Half-panel offsets shift the anchor so the panel's visual centre lands at
  // the centre of the usable viewport. cornerOffsets derived from the same
  // quadrant rule as _positionWdpAtMela:
  //   bl (top-right)   : panel extends right+up   -> anchor must go left+down
  //   tl (bot-right)   : panel extends right+down -> anchor must go left+up
  //   tr (bot-left)    : panel extends left+down  -> anchor must go right+up
  //   br (top-left)    : panel extends left+up    -> anchor must go right+down
  const targetScale = s.scale;
  let centerX = W / 2;
  // Phones: the mela operator rail is docked to the right edge of the canvas
  // frame, above the WDP chain. Reserve its footprint (plus a breathing gap)
  // from the centring axis so the keys sit just to the right of the opened
  // card instead of overlapping its right edge on narrow screens.
  if (window.matchMedia('(max-width: 768px)').matches) {
    const navFrame = document.getElementById('wheel-nav-frame');
    if (navFrame && navFrame.classList.contains('wheel-nav-visible')) {
      const svgRect   = svg.getBoundingClientRect();
      const frameRect = navFrame.getBoundingClientRect();
      const railInset = Math.max(0, svgRect.right - frameRect.left) + 8;
      if (railInset > 0 && railInset < W) centerX = (W - railInset) / 2;
    }
  }
  let targetPanX = centerX - rx * targetScale;
  let targetPanY = H / 2 - ry * targetScale;
  const panel = document.getElementById('wheel-detail-panel');
  if (panel && panel.classList.contains('wdp-open')) {
    const pScale = _wdpVisualScale();
    const PW = (panel.offsetWidth  || 0) * pScale;
    const PH = (panel.offsetHeight || 0) * pScale;
    // Determine corner from visual angle (same formula as _positionWdpAtMela).
    const vAngRad = Math.atan2(ry - g.cy, rx - g.cx);
    const vAngDeg = (((vAngRad + Math.PI / 2) * 180 / Math.PI) + 360) % 360;
    let cX, cY;  // signed offset: positive moves anchor rightward / downward
    if      (vAngDeg <  90) { cX = -PW / 2; cY =  PH / 2; }  // bl
    else if (vAngDeg < 180) { cX = -PW / 2; cY = -PH / 2; }  // tl
    else if (vAngDeg < 270) { cX =  PW / 2; cY = -PH / 2; }  // tr
    else                    { cX =  PW / 2; cY =  PH / 2; }  // br
    targetPanX += cX;
    targetPanY += cY;
  }
  if (Math.abs(targetPanX - s.panX) < 1 && Math.abs(targetPanY - s.panY) < 1) {
    window.dispatchEvent(new CustomEvent('wdp-settled'));
    return;
  }
  if (_animRafId) { cancelAnimationFrame(_animRafId); _animRafId = null; }
  const startPanX = s.panX, startPanY = s.panY;
  const startTime = performance.now();
  const ms = durationMs || 500;
  function easeInOutCubic(t) { return t < 0.5 ? 4*t*t*t : 1 - Math.pow(-2*t+2, 3)/2; }
  function step(now) {
    const t = Math.min((now - startTime) / ms, 1);
    const e = easeInOutCubic(t);
    s.panX = startPanX + (targetPanX - startPanX) * e;
    s.panY = startPanY + (targetPanY - startPanY) * e;
    RagaWheel._applyTransform();
    if (t < 1) { _animRafId = requestAnimationFrame(step); }
    else { _animRafId = null; window.dispatchEvent(new CustomEvent('wdp-settled')); }
  }
  _animRafId = requestAnimationFrame(step);
}

// ── Melakarta navigation frame (global mela-wheel operators) ────────────────
// The ring walk keys live in a fixed canvas-frame dock (#wheel-nav-frame),
// outside the raga panel and independent of the wheel pan/zoom, so navigation
// stays in one place wherever the selected melakarta sits. The wheel is a ring
// of 72 melakartas; the three walk moves are:
//   ▲ up        — the neighbour one slot *up the screen* (see _buildWdpNav)
//   ▼ down      — the neighbour one slot *down the screen*
//   ⇄ opposite  — the diametrically opposite slot (n±36), which shares the same
//                 ri-ga and da-ni swaras and differs only in madhyama (M-pair)
// Each button re-fires the mela's own click handler, so highlight, spine
// light-up and the bani filter all stay in step with a pointer tap.
function _melaPrev(n) { return n === 1 ? 72 : n - 1; }
function _melaNext(n) { return n === 72 ? 1 : n + 1; }
function _melaOpposite(n) { return n <= 36 ? n + 36 : n - 36; }

function _navigateToMela(n) {
  const raga = _wdpData && _wdpData.melaByNum[n];
  if (!raga) return false;
  const melaG = document.querySelector('#wheel-viewport .mela-node[data-mela="' + n + '"]');
  if (!melaG) return false;
  melaG.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  return true;
}

function _wdpNavBtn(kind, glyph, targetNum, direction) {
  const target = targetNum !== null && targetNum !== undefined
    ? (_wdpData && _wdpData.melaByNum[targetNum])
    : null;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'wdp-nav-btn wdp-nav-' + kind;
  btn.dataset.nav = kind;
  const label = targetNum === null || targetNum === undefined
    ? direction + ': select a melakarta on the wheel first'
    : target
      ? direction + ': M' + targetNum + ' ' + target.name
      : 'M' + targetNum + ' has no raga yet';
  btn.disabled = !target;
  btn.title = label;
  btn.setAttribute('aria-label', label);
  btn.textContent = glyph;
  if (target) {
    btn.addEventListener('click', (e) => { e.stopPropagation(); _navigateToMela(targetNum); });
  }
  return btn;
}

function _buildWdpNav(melaNum) {
  const hasMela = melaNum !== null && melaNum !== undefined &&
    _wdpData && _wdpData.melaByNum && _wdpData.melaByNum[melaNum];
  const nav = document.createElement('div');
  nav.className = 'wdp-nav' + (hasMela ? '' : ' wdp-nav-idle');
  nav.setAttribute('role', 'group');
  nav.setAttribute('aria-label', hasMela
    ? 'Navigate the melakarta ring'
    : 'Select a melakarta on the wheel to navigate');
  if (!hasMela) {
    nav.appendChild(_wdpNavBtn('up',       '\u25b2', null, 'Up'));
    nav.appendChild(_wdpNavBtn('opposite', '\u21c4', null, 'Opposite'));
    nav.appendChild(_wdpNavBtn('down',     '\u25bc', null, 'Down'));
    return nav;
  }
  // The ring runs clockwise from the top: melas 1–36 fill the right half (so
  // n+1 walks *down* the screen) and 37–72 fill the left half (n+1 walks *up*).
  // The keys are therefore screen-relative, not ring-relative, so ▲ always
  // lifts the selection and ▼ always drops it on either half.
  const leftHalf = melaNum > 36;
  const upTarget   = leftHalf ? _melaNext(melaNum) : _melaPrev(melaNum);
  const downTarget = leftHalf ? _melaPrev(melaNum) : _melaNext(melaNum);
  nav.appendChild(_wdpNavBtn('up',       '\u25b2', upTarget,                'Up'));
  nav.appendChild(_wdpNavBtn('opposite', '\u21c4', _melaOpposite(melaNum), 'Opposite'));
  nav.appendChild(_wdpNavBtn('down',     '\u25bc', downTarget,              'Down'));
  return nav;
}

// Mount the global operator frame. `_wheelNavMela` remembers the last chosen
// melakarta so the keys stay live after the WDP closes (the box is content,
// not navigation). With no melakarta yet, the keys render disabled.
function _renderWheelNav(melaNum) {
  const frame = document.getElementById('wheel-nav-frame');
  if (!frame) return;
  if (melaNum === undefined) melaNum = _wheelNavMela;
  const dataReady = !!(_wdpData && _wdpData.melaByNum);
  if (melaNum !== null && melaNum !== undefined && dataReady) {
    if (_wdpData.melaByNum[melaNum]) {
      _wheelNavMela = melaNum;
    } else {
      melaNum = null;
      _wheelNavMela = null;
    }
  } else if (!dataReady) {
    melaNum = null;
  }
  const focused = document.activeElement && frame.contains(document.activeElement)
    ? document.activeElement.dataset.nav : null;
  frame.innerHTML = '';
  frame.appendChild(_buildWdpNav(melaNum));
  if (focused) {
    const next = frame.querySelector('.wdp-nav-btn[data-nav="' + focused + '"]');
    if (next && !next.disabled) next.focus({ preventScroll: true });
  }
}
window._renderWheelNav = _renderWheelNav;

// ── Arohana swara strip (WDP header) ────────────────────────────────────────
// The top header row above the mela chip carries the selected melakarta's
// arohana as wheel-facet buttons — |S|R2G2|M1|P|D2N2|. The groupings mirror
// the wheel's own decode rings: the ri-ga pair and da-ni pair are single
// split-colour cells (inner/outer swara in the wheel ring), while M is its
// own madhyama facet and S/P are achala (fixed in all 72 melas, no ring
// facet, so inert). Colours are the wheel's own palette (THEME.swara); S and
// P take the neutral chrome token.
const _SWARA_SUB = ['', '\u2081', '\u2082', '\u2083'];   // ₁ ₂ ₃
const _SWARA_NAMES = {
  R: ['', 'śuddha riṣabha', 'catuśruti riṣabha', 'ṣaṭśruti riṣabha'],
  G: ['', 'śuddha gāndhāra', 'sādhāraṇa gāndhāra', 'antara gāndhāra'],
  M: ['', 'śuddha madhyama', 'prati madhyama'],
  D: ['', 'śuddha dhaivata', 'catuśruti dhaivata', 'ṣaṭśruti dhaivata'],
  N: ['', 'śuddha niṣāda', 'kaiśika niṣāda', 'kākalī niṣāda'],
};

function _melaArohana(melaNum) {
  const t = _melaToTuple(melaNum);
  const pairIdx = (ri, ga) => _PAIRS.findIndex(p => p[0] === ri && p[1] === ga);
  const rigaIdx = pairIdx(t.ri, t.ga);
  const daniIdx = pairIdx(t.da, t.ni);
  const rText = 'R' + _SWARA_SUB[t.ri];
  const gText = 'G' + _SWARA_SUB[t.ga];
  const mText = 'M' + _SWARA_SUB[t.madhyama];
  const dText = 'D' + _SWARA_SUB[t.da];
  const nText = 'N' + _SWARA_SUB[t.ni];
  const rColor = THEME.swara['R' + t.ri];
  const gColor = THEME.swara['G' + t.ga];
  const mColor = THEME.swara['M' + t.madhyama];
  const dColor = THEME.swara['D' + t.da];
  const nColor = THEME.swara['N' + t.ni];
  // Fill opacity mirrors the wheel's own ring bands: ri-ga 0.62, da-ni 0.50,
  // madhyama 0.80 / 0.40, so the strip reads as a swatch of the lit wheel.
  const RIGA_OP = 0.62, DANI_OP = 0.50, ACHALA_OP = 0.18;
  const mOp = t.madhyama === 1 ? 0.80 : 0.40;
  return [
    { kind: 'achala', text: 'S',
      parts: [{ text: 'S', color: null, opacity: ACHALA_OP }],
      title: 'Sa \u2014 tonic \u00b7 achala (fixed in every melakarta)' },
    { kind: 'riga', idx: rigaIdx, text: rText + gText, strokeColor: gColor,
      parts: [
        { text: rText, color: rColor, opacity: RIGA_OP,
          title: 'Ri ' + t.ri + ' \u2014 ' + _SWARA_NAMES.R[t.ri] },
        { text: gText, color: gColor, opacity: RIGA_OP,
          title: 'Ga ' + t.ga + ' \u2014 ' + _SWARA_NAMES.G[t.ga] },
      ],
      title: rText + gText + ' \u2014 12 melas sharing this ri-ga pair (both hemispheres)' },
    { kind: 'madhyama', val: t.madhyama, text: mText,
      parts: [{ text: mText, color: mColor, opacity: mOp,
                title: 'Ma ' + t.madhyama + ' \u2014 ' + _SWARA_NAMES.M[t.madhyama] }],
      title: (t.madhyama === 1
        ? '\u015buddha madhyama (M\u2081) \u2014 melas 1\u201336'
        : 'prati madhyama (M\u2082) \u2014 melas 37\u201372') },
    { kind: 'achala', text: 'P',
      parts: [{ text: 'P', color: null, opacity: ACHALA_OP }],
      title: 'Pa \u2014 fifth \u00b7 achala (fixed in every melakarta)' },
    { kind: 'dani', idx: daniIdx, text: dText + nText, strokeColor: nColor,
      parts: [
        { text: dText, color: dColor, opacity: DANI_OP,
          title: 'Da ' + t.da + ' \u2014 ' + _SWARA_NAMES.D[t.da] },
        { text: nText, color: nColor, opacity: DANI_OP,
          title: 'Ni ' + t.ni + ' \u2014 ' + _SWARA_NAMES.N[t.ni] },
      ],
      title: dText + nText + ' \u2014 12 melas sharing this da-ni pair (both hemispheres)' },
  ];
}

// ── Facet zoom ───────────────────────────────────────────────────────────────
// Geometry of every sector the wheel highlights for a facet, expressed in
// wheel local (untransformed SVG) coordinates. The zoom frames ALL instances
// of the selected facet across both hemispheres, not just the clicked mela's
// local slice:
//   madhyama → the selected 36-mela hemisphere (one half only)
//   riga     → both 30° cakra wedges for the pair (one per hemisphere)
//   dani     → all twelve 5° spokes (one mela per cakra wedge, full circle)
function _facetZoomRegion(kind, val, melaNum) {
  const g = RagaWheel._geometry;
  const r2 = (g.rMela || 0) * 1.04;   // include the mela-slot rim
  if (kind === 'madhyama') {
    const startDeg = parseInt(val, 10) === 2 ? 180 : 0;
    return [{ startDeg: startDeg, endDeg: startDeg + 180, r1: 0, r2: r2 }];
  }
  if (!melaNum) return null;
  if (kind === 'riga') {
    const t = _melaToTuple(melaNum);
    if (!t) return null;
    const other = t.cakra <= 6 ? t.cakra + 6 : t.cakra - 6;
    return [t.cakra, other].map(c => {
      const startDeg = (c - 1) * 30;
      return { startDeg: startDeg, endDeg: startDeg + 30, r1: 0, r2: r2 };
    });
  }
  if (kind === 'dani') {
    const melas = window.melasForFacet('dani', val);
    return melas.map(M => {
      const startDeg = (M - 1) * 5;
      return { startDeg: startDeg, endDeg: startDeg + 5, r1: 0, r2: r2 };
    });
  }
  return null;
}

// Bounding box of an annular sector (sampled at 1° steps — spans are integer
// degrees, so every cardinal extreme is covered).
function _sectorBounds(cx, cy, r1, r2, startDeg, endDeg) {
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  const steps = Math.max(1, Math.ceil(endDeg - startDeg));
  const radii = r1 > 0 ? [r1, r2] : [0, r2];
  for (let i = 0; i <= steps; i++) {
    const deg = startDeg + (endDeg - startDeg) * i / steps;
    for (const r of radii) {
      const p = polar(cx, cy, r, deg);
      if (p.x < minX) minX = p.x;
      if (p.x > maxX) maxX = p.x;
      if (p.y < minY) minY = p.y;
      if (p.y > maxY) maxY = p.y;
    }
  }
  return { minX: minX, maxX: maxX, minY: minY, maxY: maxY,
           cx: (minX + maxX) / 2, cy: (minY + maxY) / 2,
           width: maxX - minX, height: maxY - minY };
}

// Animate pan/zoom so the highlighted facet sector fills the view. Used by the
// arohana strip; the open WDP is already closed, so the whole SVG viewport is
// the framing box. Reuses the shared _animRafId slot and honours reduced motion.
function _zoomWheelToFacet(kind, val, melaNum) {
  const g = RagaWheel._geometry;
  const svg = document.getElementById('raga-wheel');
  if (!svg || !g.cx || !g.cy || !g.rMela) return;
  const regions = _facetZoomRegion(kind, val, melaNum);
  if (!regions || !regions.length) return;
  let b = null;
  regions.forEach(region => {
    const rb = _sectorBounds(g.cx, g.cy, region.r1, region.r2,
      region.startDeg, region.endDeg);
    if (!b) { b = rb; return; }
    b.minX = Math.min(b.minX, rb.minX); b.maxX = Math.max(b.maxX, rb.maxX);
    b.minY = Math.min(b.minY, rb.minY); b.maxY = Math.max(b.maxY, rb.maxY);
  });
  b.cx = (b.minX + b.maxX) / 2;
  b.cy = (b.minY + b.maxY) / 2;
  b.width = b.maxX - b.minX;
  b.height = b.maxY - b.minY;
  const W = svg.clientWidth  || svg.parentElement.clientWidth  || 800;
  const H = svg.clientHeight || svg.parentElement.clientHeight || 600;
  const pad = 0.82;   // keep a margin of neighbours visible around the sector
  const fitScale = Math.min(W / Math.max(1, b.width), H / Math.max(1, b.height)) * pad;
  const targetScale = RagaWheel._clampScale(fitScale);
  const targetPanX = W / 2 - b.cx * targetScale;
  const targetPanY = H / 2 - b.cy * targetScale;
  const s = RagaWheel._state;
  if (_animRafId) { cancelAnimationFrame(_animRafId); _animRafId = null; }
  const reduce = window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) {
    s.panX = targetPanX; s.panY = targetPanY; s.scale = targetScale;
    RagaWheel._applyTransform();
    return;
  }
  const startPanX = s.panX, startPanY = s.panY, startScale = s.scale;
  const startTime = performance.now();
  const ms = 420;
  function easeInOutCubic(t) { return t < 0.5 ? 4*t*t*t : 1 - Math.pow(-2*t+2, 3)/2; }
  function step(now) {
    const t = Math.min((now - startTime) / ms, 1);
    const e = easeInOutCubic(t);
    s.panX = startPanX + (targetPanX - startPanX) * e;
    s.panY = startPanY + (targetPanY - startPanY) * e;
    s.scale = startScale + (targetScale - startScale) * e;
    RagaWheel._applyTransform();
    if (t < 1) { _animRafId = requestAnimationFrame(step); }
    else { _animRafId = null; }
  }
  _animRafId = requestAnimationFrame(step);
}

// Clicking a strip facet performs the exact same action as clicking that facet
// on the wheel itself: close the WDP chain, light the 12/36-mela set (with the
// outer swara as the stroke hint for thin pairs), write the Bani filter, tune
// radio, drop the per-mela selection, and zoom the wheel onto the lit sector.
function _applyWdpSwaraFacet(cell, melaNum) {
  if (!cell || cell.kind === 'achala') return;
  const sourceMela = melaNum || _wheelNavMela || null;
  _closeWheelDetailPanel();
  if (cell.kind === 'riga') {
    _lightUpMelas(window.melasForFacet('riga', cell.idx), cell.strokeColor);
    if (typeof applyBaniFilter === 'function') applyBaniFilter('riga', String(cell.idx));
    if (window.Radio) Radio.onWheelFacet('riga', cell.idx);
  } else if (cell.kind === 'dani') {
    _lightUpMelas(window.melasForFacet('dani', cell.idx), cell.strokeColor);
    if (typeof applyBaniFilter === 'function') applyBaniFilter('dani', String(cell.idx));
    if (window.Radio) Radio.onWheelFacet('dani', cell.idx);
  } else if (cell.kind === 'madhyama') {
    _lightUpMelas(window.melasForFacet('madhyama', cell.val));
    if (typeof applyBaniFilter === 'function') applyBaniFilter('madhyama', String(cell.val));
    if (window.Radio) Radio.onWheelFacet('madhyama', cell.val);
  }
  _litMelaId = null;
  _zoomWheelToFacet(cell.kind, cell.kind === 'madhyama' ? cell.val : cell.idx, sourceMela);
}

function _buildWdpSwaras(melaNum) {
  const wrap = document.createElement('div');
  wrap.className = 'wdp-swaras';
  wrap.setAttribute('role', 'group');
  const cells = _melaArohana(melaNum);
  wrap.setAttribute('aria-label', 'Arohana: ' + cells.map(c => c.text).join(' '));
  cells.forEach(c => {
    const box = document.createElement('button');
    box.type = 'button';
    box.className = 'wdp-swara ' + (c.kind === 'achala' ? 'wdp-swara-achala' : 'wdp-swara-facet');
    box.dataset.facet = c.kind;
    if (c.kind !== 'achala') {
      box.dataset.facetValue = String(c.idx !== undefined ? c.idx : c.val);
    }
    box.title = c.title;
    box.setAttribute('aria-label', c.title);
    c.parts.forEach(part => {
      const span = document.createElement('span');
      span.className = 'wdp-swara-part';
      span.textContent = part.text;
      const col = part.color || THEME.fgMuted;   // achala S / P take the neutral token
      // Solid wheel-decode fill at the ring's own band opacity; the glyph
      // stays cream with a bgDeep halo (CSS), matching the wheel ring labels.
      span.style.background = THEME.hexToRgba(col, part.opacity);
      if (part.title) span.title = part.title;
      box.appendChild(span);
    });
    if (c.kind === 'achala') {
      box.disabled = true;
      box.setAttribute('aria-disabled', 'true');
    } else {
      box.addEventListener('click', (e) => {
        e.stopPropagation();
        _applyWdpSwaraFacet(c, melaNum);
      });
    }
    wrap.appendChild(box);
  });
  return wrap;
}

function _openWheelDetailPanel(raga) {
  if (!_wdpData || !raga) return;
  const { janyasByMela } = _wdpData;
  const panel = document.getElementById('wheel-detail-panel');
  if (!panel) return;
  panel.innerHTML = '';
  _closeWheelCompPanel();  // a new mela replaces any stale composition child

  // Header: mela name + cakra label (+ arohana strip); ring navigation lives
  // in the global #wheel-nav-frame dock outside the panel.
  const cakra = raga.melakarta ? Math.ceil(raga.melakarta / 6) : null;
  const header = document.createElement('div');
  header.className = 'wdp-header';
  const titleEl = document.createElement('div');
  titleEl.className = 'wdp-title';
  const nameChip = document.createElement('span');
  nameChip.className = 'wdp-chip wdp-raga';
  nameChip.dataset.id = raga.id;
  nameChip.textContent = '\u25c8 ' + raga.name;
  nameChip.title = 'Show ' + raga.name + ' compositions';
  nameChip.addEventListener('click', (e) => {
    e.stopPropagation();
    _wdpSelectJanya(raga, nameChip);
  });
  titleEl.appendChild(nameChip);
  header.appendChild(titleEl);
  // Arohana strip fills the header's full-width top grid row.
  if (raga.melakarta) header.appendChild(_buildWdpSwaras(raga.melakarta));
  // Subtitle is a direct header child (not nested in .wdp-title) so the WDP's
  // 1×3 grid can drop it into the bottom row (see
  // #wheel-detail-panel .wdp-header).
  const sub = document.createElement('span');
  sub.className = 'wdp-subtitle';
  sub.textContent = cakra
    ? 'Mela ' + raga.melakarta + ' \u00b7 ' + (CAKRA_NAMES[cakra] || 'Cakra ' + cakra)
    : 'Janya raga';
  header.appendChild(sub);
  // The × and the nav rocker are both retired from the header: clicking outside
  // the wheel closes the chain, and ring navigation lives in the global
  // #wheel-nav-frame dock (updated below).
  panel.appendChild(header);

  // Scrollable body — all content below the sticky header lives here so that
  // offsetHeight of the panel itself is stable for the entire panel lifetime.
  // _positionWdpAtMela uses offsetHeight for corner anchoring; mutating content
  // inside the body leaves panel.offsetHeight unchanged (body grows/clips internally).
  const wdpBody = document.createElement('div');
  wdpBody.className = 'wdp-body';
  wdpBody.id = 'wdp-body';
  panel.appendChild(wdpBody);
  // Keep the companion composition card glued to its chip while the list scrolls.
  // The radio box flow tracks the selected chip too, even when the composition
  // card is closed (where _positionCompPanel returns early).
  wdpBody.addEventListener('scroll', () => {
    _positionCompPanel();
    _refreshRadioWheelBoxFlow();
  }, { passive: true });

  // ADR-192: janyas only — compositions live in the child composition panel,
  // opened by clicking a raga chip. The raga panel stays shallow (mela \u2192 janyas).
  const janyas = (janyasByMela[raga.id] || []).slice()
    .sort((a, b) => (a.name || '').localeCompare(b.name || ''));
  if (janyas.length > 0) {
    const lbl = document.createElement('div');
    lbl.className = 'wdp-section-label';
    lbl.textContent = janyas.length + ' janya raga' + (janyas.length > 1 ? 's' : '');
    wdpBody.appendChild(lbl);
    const janyaList = document.createElement('div');
    janyaList.className = 'wdp-chips'; janyaList.id = 'wdp-janya-list';
    janyas.forEach(janya => {
      const comps = _wdpData.compsByRaga[janya.id] || [];
      const chip = document.createElement('div');
      chip.className = 'wdp-chip wdp-raga'; chip.dataset.id = janya.id;
      chip.textContent = '\u25c8 ' + janya.name;
      const cnt = document.createElement('span');
      cnt.className = 'wdp-chip-count';
      cnt.textContent = comps.length || '\u2013';
      chip.appendChild(cnt);
      chip.addEventListener('click', (e) => { e.stopPropagation(); _wdpSelectJanya(janya, chip); });
      janyaList.appendChild(chip);
    });
    wdpBody.appendChild(janyaList);
  }

  panel.classList.add('wdp-open');
  // ADR-140: anchor WDP to the mela that opened it and pan the wheel to centre it.
  _wdpMelaNum = raga.melakarta || null;
  if (raga.melakarta) _renderWheelNav(raga.melakarta);
  if (_wdpMelaNum !== null) {
    _positionWdpAtMela(_wdpMelaNum);   // immediate placement (no animation flash)
    // Defer by one rAF so the browser lays out the panel (offsetWidth/Height
    // is 0 synchronously on the first paint) before we compute the centring offset.
    const _wdpMelaAtOpen = _wdpMelaNum;
    requestAnimationFrame(() => { _animateWheelToMela(_wdpMelaAtOpen, 500); });
  }
  // Ghost-click guard: record the time the panel opens so that comp chip
  // click handlers can ignore native ghost clicks that land on the freshly
  // rendered WDP (mobile browsers fire a delayed isTrusted click at the
  // original touch coordinates after pointerup, which now points at the WDP).
  window._wdpOpenTime = Date.now();
  _refreshRadioWheelBoxFlow();
}

// ADR-192: the child composition panel — opened by clicking any raga chip in the
// raga panel. ADR-193: lists composition+composer pair rows and pins itself just
// outside the raga panel's outward edge. activeCompId pre-marks the target row
// (sync/permalink) and opens its recordings leaf.
function _openCompPanel(raga, activeCompId) {
  if (!_wdpData || !raga) return;
  // ADR-192 (mobile): the composition card is desktop-only. On a narrow viewport
  // a raga tap instead draws the bani-flow panel, whose trail already carries the
  // raga's compositions — a second floating card is overkill there.
  if (window.matchMedia('(max-width: 768px)').matches) return;
  const comp = document.getElementById('wheel-comp-panel');
  if (!comp) return;
  _closeWheelRecPanel();  // ADR-193: a new raga starts a fresh leaf
  const comps = _wdpData.compsByRaga[raga.id] || [];
  comp.innerHTML = '';

  const header = document.createElement('div');
  header.className = 'wdp-header';
  const titleEl = document.createElement('div');
  titleEl.className = 'wdp-title';
  const chip = document.createElement('span');
  chip.className = 'wdp-chip wdp-raga wdp-parent';
  chip.textContent = '\u25c8 ' + raga.name;
  titleEl.appendChild(chip);
  const sub = document.createElement('span');
  sub.className = 'wdp-subtitle';
  sub.textContent = comps.length + ' composition' + (comps.length === 1 ? '' : 's');
  titleEl.appendChild(sub);
  header.appendChild(titleEl);
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'wdp-close';
  closeBtn.setAttribute('aria-label', 'Close compositions');
  closeBtn.textContent = '\u00d7';
  closeBtn.addEventListener('click', (e) => { e.stopPropagation(); _closeWheelCompPanel(); });
  header.appendChild(closeBtn);
  comp.appendChild(header);

  const body = document.createElement('div');
  body.className = 'wdp-body';
  comp.appendChild(body);
  // ADR-193: the recordings leaf tracks the selected pair row while the card scrolls.
  // Refresh the radio box flow directly: _positionRecPanel returns early when the
  // leaf is closed, but the active row boundary still must follow the scroll.
  body.addEventListener('scroll', () => {
    _positionRecPanel();
    _refreshRadioWheelBoxFlow();
  }, { passive: true });

  if (comps.length > 0) {
    _wdpRenderCompRows(body, comps, raga.id, activeCompId || null);
  } else {
    const empty = document.createElement('div');
    empty.className = 'wdp-empty';
    empty.textContent = 'No compositions recorded for this raga';
    body.appendChild(empty);
  }

  _wdpCompRaga = raga.id;
  comp.classList.add('wdp-open');
  window._wdpOpenTime = Date.now();  // same ghost-click guard for the child panel
  _positionCompPanel();               // anchor to the chip at the current layout
  // Reposition once the browser has laid the child out (offsetWidth is 0 on the
  // synchronous first pass) so it lands flush beside the clicked chip.
  requestAnimationFrame(() => _positionCompPanel());
  // ADR-193: a permalink target composition lands on its recordings leaf too.
  if (activeCompId) {
    const activeItem = comps.find(c => c.id === activeCompId);
    if (activeItem) {
      const rowEl = body.querySelector(`.wdp-comp-row[data-id="${CSS.escape(activeCompId)}"]`);
      requestAnimationFrame(() => _openRecPanel(activeItem, raga.id, rowEl));
    }
  }
}
window._openCompPanel = _openCompPanel;

// suppressFilter=true: visual-only selection — do NOT override the active bani filter.
// Used by _triggerMelaExpand when syncing the wheel to a composition search result;
// the bani filter was already set to 'comp' and must not be clobbered by 'raga'.
// activeCompId: if set, the matching comp chip gets wdp-active at render time.
function _wdpSelectJanya(janya, chipEl, suppressFilter, activeCompId) {
  if (!_wdpData || !janya) return;
  const panel = document.getElementById('wheel-detail-panel');
  if (!panel) return;

  // Toggle: clicking the already-selected raga chip closes its composition panel.
  const wasSelected = !suppressFilter && chipEl && chipEl.classList.contains('wdp-selected');
  panel.querySelectorAll('.wdp-chip.wdp-raga.wdp-selected').forEach(c => c.classList.remove('wdp-selected'));
  if (wasSelected) {
    _closeWheelCompPanel();
  } else {
    if (chipEl) {
      chipEl.classList.add('wdp-selected');
      // Instant (not smooth): the child panel anchors to the chip's rect, so the
      // chip must be in its final scroll position before we position the child.
      chipEl.scrollIntoView({ block: 'nearest', behavior: 'auto' });
    }
    _openCompPanel(janya, activeCompId || null);
  }

  // Load bani-flow trail for this janya — only when user clicks, not during programmatic sync.
  // suppressFilter=true means the caller (syncRagaWheelToFilter) already set the bani filter
  // to a specific composition; overwriting it with the parent raga would lose that context.
  if (!suppressFilter) {
    window._wheelSyncInProgress = true;
    if (typeof applyBaniFilter === 'function') applyBaniFilter('raga', janya.id);
    window._wheelSyncInProgress = false;
    // ADR-206 D3: the raga chip refines the station (the mela chip is the mela).
    if (window.Radio && !wasSelected) {
      if (janya.is_melakarta) Radio.onWheelFacet('mela', janya.melakarta);
      else Radio.onWheelFacet('raga', janya.id);
    }
    // On mobile the composition card is suppressed (ADR-192), so the bani-flow
    // drawer IS the composition surface — draw it out over the still-open raga panel.
    if (window.matchMedia('(max-width: 768px)').matches && typeof window.setPanelState === 'function') {
      setTimeout(function () { window.setPanelState('TRAIL'); }, 50);
    }
  }
}

// ADR-193: resolve a composer id for a wheel composition item — canonical
// compositions carry composer_id directly; performance/YouTube items may only
// reach it via a canonical lookup or their own performance ref.
function _wdpComposerId(item) {
  if (!item) return null;
  if (item.composer_id) return item.composer_id;
  if (item.id && typeof compositions !== 'undefined') {
    const c = compositions.find(x => x.id === item.id);
    if (c && c.composer_id) return c.composer_id;
  }
  if (item._isPerf && item._recording_id && item._perf_index != null && typeof perfToPerf !== 'undefined') {
    const refs = perfToPerf[item._recording_id + '::' + item._perf_index];
    if (refs && refs[0] && refs[0].composer_id) return refs[0].composer_id;
  }
  return null;
}

// ADR-193: composition rows. Each row is a branch point — the composition chip
// and its composer chip sit side by side in their own colour schemes. Clicking
// the pair explodes the recordings leaf; the composer chip keeps its own
// navigation (buildComposerChip stops propagation). activeCompId marks the
// permalink/sync target as selected.
function _wdpRenderCompRows(panel, items, ragaId, activeCompId) {
  items.forEach(item => {
    const row = document.createElement('div');
    row.className = 'wdp-comp-row';
    row.dataset.id = item.id || '';
    if (activeCompId && item.id && item.id === activeCompId) row.classList.add('wdp-active');

    // Composition chip — a real chip (never plain text). Clicking it bubbles to
    // the pair row and explodes the recordings leaf.
    const compChip = document.createElement('span');
    compChip.className = 'comp-chip wdp-pair-comp';
    compChip.textContent = item.title || item.id || '';
    if (item._fullLabel) compChip.title = item._fullLabel;
    row.appendChild(compChip);

    const composerChip = (typeof buildComposerChip === 'function')
      ? buildComposerChip(item.id, _wdpComposerId(item))
      : null;
    if (composerChip) row.appendChild(composerChip);

    row.addEventListener('click', (e) => {
      e.stopPropagation();
      // Ghost-click guard: ignore native ghost clicks that arrive within 300 ms of
      // the panel opening (mobile browsers can fire a delayed isTrusted click at
      // the original touch coordinates, which now points at this freshly rendered row).
      if (Date.now() - (window._wdpOpenTime || 0) < 300) return;
      _wdpToggleCompItem(item, ragaId, row);
    });
    panel.appendChild(row);
  });
}

// Toggle the recordings leaf for a composition row.
function _wdpToggleCompItem(item, ragaId, rowEl) {
  if (!item) return;
  if (rowEl && rowEl.classList.contains('wdp-active')) {
    rowEl.classList.remove('wdp-active');
    _closeWheelRecPanel();
    return;
  }
  _openRecPanel(item, ragaId, rowEl);
  // ADR-206 D3: a composition row narrows the station to that composition; a
  // composition-less performance row narrows it to its raga.
  if (window.Radio) {
    if (!item._isPerf) Radio.onWheelFacet('comp', item.id);
    else Radio.onWheelFacet('raga', item.raga_id || ragaId);
  }
}

// ADR-193: the recordings leaf — lists every performance indexed for the
// selected composition. Desktop-only, like the composition card it hangs off.
function _openRecPanel(item, ragaId, rowEl) {
  if (!item) return;
  if (window.matchMedia('(max-width: 768px)').matches) return;
  const panel = document.getElementById('wheel-rec-panel');
  if (!panel) return;

  const compPanel = document.getElementById('wheel-comp-panel');
  if (compPanel) {
    compPanel.querySelectorAll('.wdp-comp-row.wdp-active').forEach(r => r.classList.remove('wdp-active'));
    if (rowEl) rowEl.classList.add('wdp-active');
  }

  panel.innerHTML = '';

  // The leaf is literally the Bani-flow trail for this subject — the same
  // musician chips, scroll surfaces and play/enqueue controls (ADR-193).
  const target = _wdpBaniTargetFor(item, ragaId) || ['comp', item.id];
  const tree = (typeof buildRecordingsTrail === 'function')
    ? buildRecordingsTrail(target[0], target[1])
    : null;
  const count = tree ? parseInt(tree.dataset.count || '0', 10) : 0;

  // Header: the composition chip, with a recording count.
  const header = document.createElement('div');
  header.className = 'wdp-header';
  const titleEl = document.createElement('div');
  titleEl.className = 'wdp-title';
  const chip = document.createElement('span');
  chip.className = 'comp-chip wdp-pair-comp';
  chip.textContent = item.title || item.id || 'Composition';
  chip.title = 'Explore ' + (item.title || item.id || '') + ' in Bani Flow';
  // Every chip is a navigable handle — the composition opens in Bani Flow.
  chip.addEventListener('click', (e) => {
    e.stopPropagation();
    if (typeof triggerBaniSearch === 'function') triggerBaniSearch(target[0], target[1]);
  });
  titleEl.appendChild(chip);
  const sub = document.createElement('span');
  sub.className = 'wdp-subtitle';
  sub.textContent = count + ' recording' + (count === 1 ? '' : 's');
  titleEl.appendChild(sub);
  header.appendChild(titleEl);
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'wdp-close';
  closeBtn.setAttribute('aria-label', 'Close recordings');
  closeBtn.textContent = '\u00d7';
  closeBtn.addEventListener('click', (e) => { e.stopPropagation(); _closeWheelRecPanel(); });
  header.appendChild(closeBtn);
  panel.appendChild(header);

  const body = document.createElement('div');
  body.className = 'wdp-body';
  panel.appendChild(body);

  if (tree) {
    body.appendChild(tree);
  } else {
    const empty = document.createElement('div');
    empty.className = 'wdp-empty';
    empty.textContent = 'No recordings indexed for this composition.';
    body.appendChild(empty);
  }

  _wdpRecComp = item.id || null;
  panel.classList.add('wdp-open');
  window._wdpOpenTime = Date.now();  // same ghost-click guard for the leaf panel
  _positionRecPanel();
  requestAnimationFrame(() => {
    _positionRecPanel();
    _panChainIntoView();
  });
}
window._openRecPanel = _openRecPanel;

// Map a wheel composition item back to its Bani-flow subject (canonical comp,
// single performance, or YouTube-only entry) — preserves the old comp-chip routing.
function _wdpBaniTargetFor(item, ragaId) {
  if (!item) return null;
  if (!item._isPerf) return ['comp', item.id];
  if (item._recording_id && item._perf_index != null) return ['perf', item._recording_id + '::' + item._perf_index];
  if (item._ytVid) return ['yt', item._ytVid + '::' + ragaId];
  return ['raga', ragaId];
}

// AbortController for SVG-level event listeners — aborted and re-created on
// each drawRagaWheel() call so stale handlers from previous draws don't
// accumulate on the persistent <svg> element.
let _svgListenerController = null;

// ── ADR-124: Light-up state ───────────────────────────────────────────────────
// ID of the currently lit mela raga (for toggle-off).
let _litMelaId = null;

// ── ADR-124: JS katapayadi formula (mirrors melakarta_math.py) ──────────────
// Upper-triangular (ri,ga) / (da,ni) pair enumeration — shared axis for both.
const _PAIRS = [[1,1],[1,2],[1,3],[2,2],[2,3],[3,3]];

function _melaToTuple(M) {
  const madhyama = M <= 36 ? 1 : 2;
  const n = madhyama === 1 ? M : M - 36;           // 1..36 within hemisphere
  const cakraIdx    = Math.floor((n - 1) / 6);      // 0..5
  const posInCakra  = (n - 1) % 6;                  // 0..5
  return {
    madhyama,
    ri: _PAIRS[cakraIdx][0],   ga: _PAIRS[cakraIdx][1],
    da: _PAIRS[posInCakra][0], ni: _PAIRS[posInCakra][1],
    cakra: madhyama === 1 ? cakraIdx + 1 : cakraIdx + 7, // 1..12 on the wheel
  };
}

// ── ADR-206 D3.6: shared mela-set helper ────────────────────────────────────
// The mela numbers (1..72) a wheel facet selects. One definition for the ring
// click handlers, applyBaniFilter's swara branches and radio stations.
//   madhyama 1|2  → melas 1–36 | 37–72        cakra 1–12 → its 6 melas
//   riga 0–5      → the 12 melas sharing that ri-ga pair
//   dani 0–5      → the 12 melas sharing that da-ni pair
//   mela 1–72     → itself
window.melasForFacet = function melasForFacet(kind, val) {
  const v = parseInt(val, 10);
  const out = [];
  if (kind === 'mela') {
    if (v >= 1 && v <= 72) out.push(v);
    return out;
  }
  for (let M = 1; M <= 72; M++) {
    const n = M <= 36 ? M : M - 36;                    // 1..36 within hemisphere
    let hit = false;
    if (kind === 'madhyama')      hit = (M <= 36 ? 1 : 2) === v;
    else if (kind === 'cakra')    hit = (M <= 36 ? Math.floor((n - 1) / 6) + 1
                                                 : Math.floor((n - 1) / 6) + 7) === v;
    else if (kind === 'riga')     hit = Math.floor((n - 1) / 6) === v;
    else if (kind === 'dani')     hit = (n - 1) % 6 === v;
    if (hit) out.push(M);
  }
  return out;
};

// ── ADR-124: Light-up core functions ─────────────────────────────────────────
function _applyMalaFocus(svg, litSet) {
  if (!svg) return;
  svg.querySelectorAll('.mala-strand').forEach(strand => {
    const mela = strand.getAttribute('data-mala-mela');
    const selected = !litSet || litSet.has(mela);
    strand.setAttribute('opacity', selected ? '1' : '0.18');
  });
}

function _lightUpSpineForMela(M) {
  const svg = document.getElementById('raga-wheel');
  if (!svg) return;
  const t = _melaToTuple(M);

  // Fade the population garland except the selected mela's strand.
  _applyMalaFocus(svg, new Set([String(M)]));

  // Dim all ring cells to near-zero — exclude sruti pie (independent of bani filter)
  svg.querySelectorAll('[data-ring]:not([data-ring="sruti-seed"])').forEach(el => {
    el.setAttribute('opacity', '0.08');
  });
  // Dim mela arc slots — scale origOp proportionally so live/empty hierarchy is preserved
  const SLOT_DIM = 0.35;
  svg.querySelectorAll('.mela-node path[data-mela]').forEach(el => {
    const mStr = el.getAttribute('data-mela');
    const hasRaga = el.closest('.mela-node') && el.closest('.mela-node').getAttribute('data-id');
    const isLit = parseInt(mStr) === M;
    const origOp = parseFloat(el.getAttribute('data-orig-opacity')) || 0;
    el.setAttribute('opacity', isLit ? '0.95' : String(origOp * SLOT_DIM));
    el.setAttribute('stroke', hasRaga ? THEME.fg : THEME.edgeLine);
    el.setAttribute('stroke-width', hasRaga ? '0.75' : '0.5');
  });
  // Dim mela labels — scale origOp proportionally; grayscale already set on empty chips
  const LBL_DIM = 0.35;
  if (_labelLayer) {
    _labelLayer.querySelectorAll('.mela-label').forEach(lbl => {
      const origOp = parseFloat(lbl.getAttribute('data-orig-opacity')) || 0;
      lbl.setAttribute('opacity', String(origOp * LBL_DIM));
      // Don’t touch style.filter — empty chips already have grayscale(1) from initial render
    });
  }

  // Light the 5 spine cells with themed accent
  const madEl = svg.querySelector(`[data-ring="madhyama"][data-madhyama="${t.madhyama}"]`);
  if (madEl) madEl.setAttribute('opacity', t.madhyama === 1 ? '0.85' : '0.50');

  const cakraEl = svg.querySelector(`[data-ring="cakra"][data-cakra="${t.cakra}"]`);
  if (cakraEl) cakraEl.setAttribute('opacity', '0.92');
  const cakraLblEl = svg.querySelector(`[data-ring="cakra-label"][data-cakra="${t.cakra}"]`);
  if (cakraLblEl) cakraLblEl.setAttribute('opacity', '1');

  const rigaEl = svg.querySelector(`[data-ring="riga"][data-cakra="${t.cakra}"]`);
  if (rigaEl) rigaEl.setAttribute('opacity', '0.82');
  const rigaLblEl = svg.querySelector(`[data-ring="riga-label"][data-cakra="${t.cakra}"]`);
  if (rigaLblEl) rigaLblEl.setAttribute('opacity', '1');

  const daniEl = svg.querySelector(`[data-ring="dani"][data-mela="${M}"]`);
  if (daniEl) daniEl.setAttribute('opacity', '0.90');
  const daniLblEl = svg.querySelector(`[data-ring="dani-label"][data-mela="${M}"]`);
  if (daniLblEl) daniLblEl.setAttribute('opacity', '1');

  // Mela slot — accent stroke to make it pop
  const melaSlot = svg.querySelector(`.mela-node[data-mela="${M}"] path[data-mela]`);
  if (melaSlot) {
    melaSlot.setAttribute('stroke', THEME.accentSelect);
    melaSlot.setAttribute('stroke-width', '2');
  }
  // Lit mela label: full opacity, clear any grayscale
  if (_labelLayer) {
    const melaG = svg.querySelector(`.mela-node[data-mela="${M}"]`);
    const melaId = melaG ? melaG.getAttribute('data-id') : '';
    if (melaId) {
      const lbl = _labelLayer.querySelector(`.mela-label[data-id="${CSS.escape(melaId)}"]`);
      if (lbl) { lbl.setAttribute('opacity', '1'); lbl.style.filter = ''; }
    }
  }
}

// strokeHint: optional hex colour for lit+live mela slot strokes (ADR-126 swara cell clicks).
// If omitted, falls back to THEME.accentSelect (used for non-swara light-up paths).
function _lightUpMelas(melaNumbers, strokeHint) {
  const litSet = new Set(melaNumbers.map(String));
  const svg = document.getElementById('raga-wheel');
  if (!svg) return;

  _applyMalaFocus(svg, litSet);

  // Dim all ring cells — exclude sruti pie (independent of bani filter)
  svg.querySelectorAll('[data-ring]:not([data-ring="sruti-seed"])').forEach(el => el.setAttribute('opacity', '0.08'));

  // Light up spine cells (madhyama, cakra, ri-ga, da-ni) for every lit mela
  for (const M of melaNumbers) {
    const t = _melaToTuple(M);
    if (!t) continue;
    // Madhyama half
    const madEl = svg.querySelector(`[data-ring="madhyama"][data-madhyama="${t.madhyama}"]`);
    if (madEl) {
      const orig = parseFloat(madEl.getAttribute('data-orig-opacity')) || 0.80;
      madEl.setAttribute('opacity', Math.min(1, orig + 0.15));
    }
    // Cakra wedge
    const actualCakra = M <= 36 ? Math.floor((M - 1) / 6) + 1 : Math.floor((M - 37) / 6) + 7;
    const cakraEl = svg.querySelector(`[data-ring="cakra"][data-cakra="${actualCakra}"]`);
    if (cakraEl) {
      const orig = parseFloat(cakraEl.getAttribute('data-orig-opacity')) || 0.82;
      cakraEl.setAttribute('opacity', Math.min(1, orig + 0.12));
    }
    // Cakra name label — restore with cakra wedge
    const cakraLblEl = svg.querySelector(`[data-ring="cakra-label"][data-cakra="${actualCakra}"]`);
    if (cakraLblEl) cakraLblEl.setAttribute('opacity', '1');
    // Ri-ga arc (keyed by cakra number on the element)
    const rigaEl = svg.querySelector(`[data-ring="riga"][data-cakra="${actualCakra}"]`);
    if (rigaEl) {
      const orig = parseFloat(rigaEl.getAttribute('data-orig-opacity')) || 0.62;
      rigaEl.setAttribute('opacity', Math.min(1, orig + 0.30));
    }
    // Ri-ga label — lifted out of the dimmed band group, restore with its arc
    const rigaLblEl = svg.querySelector(`[data-ring="riga-label"][data-cakra="${actualCakra}"]`);
    if (rigaLblEl) rigaLblEl.setAttribute('opacity', '1');
    // Da-ni cell (keyed by mela number)
    const daniEl = svg.querySelector(`[data-ring="dani"][data-mela="${M}"]`);
    if (daniEl) {
      const orig = parseFloat(daniEl.getAttribute('data-orig-opacity')) || 0.50;
      daniEl.setAttribute('opacity', Math.min(1, orig + 0.45));
    }
    // Da-ni label — lifted out of the dimmed band group, restore with its cell
    const daniLblEl = svg.querySelector(`[data-ring="dani-label"][data-mela="${M}"]`);
    if (daniLblEl) daniLblEl.setAttribute('opacity', '1');
  }

  // Mela arc slots — even within the lit set, empty melas stay muted (no contributions)
  const SLOT_DIM = 0.35;
  svg.querySelectorAll('.mela-node path[data-mela]').forEach(el => {
    const m = el.getAttribute('data-mela');
    const lit = litSet.has(m);
    const hasRaga = el.closest('.mela-node') && el.closest('.mela-node').getAttribute('data-id');
    const origOp = parseFloat(el.getAttribute('data-orig-opacity')) || 0;
    const isLive = origOp >= 0.5;  // live slot orig=0.90, non-live orig=0.30, empty orig=0.20
    let op;
    if (lit && isLive)       op = '0.95';                 // lit + live: full bright
    else if (lit && !isLive) op = String(origOp);          // lit + empty: keep original muted opacity
    else                     op = String(origOp * SLOT_DIM); // unlit: scale down
    el.setAttribute('opacity', op);
    el.setAttribute('stroke', (lit && isLive) ? (strokeHint || THEME.accentSelect) : THEME.borderStrong);
    el.setAttribute('stroke-width', (lit && isLive) ? '2' : '0.5');
  });

  // Mela labels — same rule: empty stays muted even when lit
  const LBL_DIM = 0.35;
  if (_labelLayer) {
    _labelLayer.querySelectorAll('.mela-label').forEach(lbl => {
      const melaG = document.querySelector(`.mela-node[data-id="${CSS.escape(lbl.getAttribute('data-id') || '')}"]`);
      const m = melaG ? melaG.getAttribute('data-mela') : null;
      const origOp = parseFloat(lbl.getAttribute('data-orig-opacity')) || 0;
      const isLive = origOp >= 0.5;  // live label orig=1, non-live orig=0.28
      const lit = m && litSet.has(m);
      if (lit && isLive) {
        lbl.setAttribute('opacity', '1');
        lbl.style.filter = '';
      } else if (lit && !isLive) {
        // Lit but empty — keep the muted "no contributions" look
        lbl.setAttribute('opacity', String(origOp));
        // grayscale stays (already on wrapper from initial render)
      } else {
        // Unlit — scale down further
        lbl.setAttribute('opacity', String(origOp * LBL_DIM));
      }
    });
  }
}

function _clearWheelLightUp() {
  const svg = document.getElementById('raga-wheel');
  if (!svg) return;

  _applyMalaFocus(svg, null);

  // Restore ring cells — exclude sruti pie (manages its own active/inactive state)
  svg.querySelectorAll('[data-ring]:not([data-ring="sruti-seed"])').forEach(el => {
    const orig = el.getAttribute('data-orig-opacity');
    if (orig) el.setAttribute('opacity', orig);
  });
  // Restore mela arc slots — ADR-126: all slots use neutral borderStrong hairline
  svg.querySelectorAll('.mela-node path[data-mela]').forEach(el => {
    const orig = el.getAttribute('data-orig-opacity');
    if (orig) el.setAttribute('opacity', orig);
    el.setAttribute('stroke', THEME.borderStrong);
    el.setAttribute('stroke-width', '0.5');
  });
  // Restore mela labels
  if (_labelLayer) {
    _labelLayer.querySelectorAll('.mela-label').forEach(lbl => {
      const orig = lbl.getAttribute('data-orig-opacity');
      if (orig) lbl.setAttribute('opacity', orig);
      // Re-apply grayscale for non-live chips (orig < 1 means no contributions)
      lbl.style.filter = parseFloat(orig) < 1 ? 'grayscale(1)' : '';
    });
  }
  _litMelaId = null;
}

// Expose on window for syncRagaWheelToFilter and external callers
window.lightUpSpine = function(ragaId) {
  if (!ragaId) { _clearWheelLightUp(); return; }
  const raga = ragas.find(r => r.id === ragaId);
  if (!raga) return;
  // Climb to parent mela for janya ragas
  const melaRaga = raga.is_melakarta ? raga :
    (raga.parent_raga ? ragas.find(r2 => r2.id === raga.parent_raga) : null);
  if (!melaRaga || !melaRaga.melakarta) return;
  // Toggle: second click on same mela clears
  if (_litMelaId === melaRaga.id) { _clearWheelLightUp(); return; }
  _litMelaId = melaRaga.id;
  _lightUpSpineForMela(melaRaga.melakarta);
};
window.clearWheelLightUp = _clearWheelLightUp;
// Keep RagaWheel stub so vpFit() and external callers don't throw.
window.RagaWheel = { fit: function() { _clearWheelLightUp(); } };

// Expose abort helper so hideRagaWheel (outside IIFE) can clean up SVG listeners
let _wheelMouseMove = null;
let _wheelMouseUp   = null;
let _animRafId = null;  // current _animateToTarget rAF handle (cancelled on new call)

// Pan/zoom state — inside the IIFE but exposed on window so orientRagaWheel
// (defined outside the IIFE) can read/write them for the pan animation.
let _dragging = false, _dragStartX = 0, _dragStartY = 0, _dragVX = 0, _dragVY = 0;
let _dragMoved = false;
let _gestureMode = null; // 'pan' | 'pinch' | null

const RagaWheel = {
  _state: {
    panX: 0,
    panY: 0,
    scale: 1,
  },
  _geometry: {
    cx: 0,
    cy: 0,
  },
  _clampScale(v) {
    return Math.min(_computeWheelZoomMax(), Math.max(0.5, v));
  },
  pan(dx, dy) {
    this._state.panX += dx;
    this._state.panY += dy;
    this._applyTransform();
  },
  zoom(factor, anchor) {
    if (!isFinite(factor) || factor <= 0) return;
    const oldScale = this._state.scale;
    const newScale = this._clampScale(oldScale * factor);
    if (Math.abs(newScale - oldScale) < 1e-6) return;
    const a = anchor || { x: this._geometry.cx, y: this._geometry.cy };
    const actualFactor = newScale / oldScale;
    this._state.panX = a.x - actualFactor * (a.x - this._state.panX);
    this._state.panY = a.y - actualFactor * (a.y - this._state.panY);
    this._state.scale = newScale;
    this._applyTransform();
  },
  fit() {
    this._state.panX = 0;
    this._state.panY = 0;
    this._state.scale = 1;
    this._applyTransform();
    _closeWheelDetailPanel();
    _clearWheelLightUp();
  },
  centreOn(targetX, targetY, targetScale) { /* zoom-to-mela retired (ADR-124) */ },
  _applyTransform() {
    const vp = document.getElementById('wheel-viewport');
    if (!vp) return;
    const s = this._state;
    const g = this._geometry;
    vp.setAttribute(
      'transform',
      `translate(${s.panX},${s.panY}) scale(${s.scale})`
    );
    // ADR-140: reposition the WDP to stay anchored to its mela on every frame
    if (_wdpMelaNum !== null) _positionWdpAtMela(_wdpMelaNum);
  },
};
window.RagaWheel = RagaWheel;

// ── Pointer Events state (ADR-035) ────────────────────────────────────────────
// Multi-touch map: pointerId → {x, y}
const _activePointers = new Map();
let _pinchStartDist = null, _pinchStartScale = 1;
// Taphold (long-press) — fires openMetaInspector after 500ms on stationary touch
let _tapHoldTimer = null, _tapHoldTarget = null;
// Double-tap detection
let _lastTapTime = 0, _lastTapTarget = null;
// Guard: timestamp of the last synthetic click dispatched by _onPointerEnd.
let _wheelLastSyntheticClick = 0;

function _startTapHoldTimer(e) {
  _tapHoldTarget = e.target;
  _tapHoldTimer = setTimeout(() => {
    if (!_tapHoldTarget) return;
    const el = _tapHoldTarget.closest('[data-id]') || _tapHoldTarget.closest('[data-mela]');
    if (!el) return;
    const g = el.closest('.mela-node, .janya-node, .comp-node, .musc-node');
    if (!g) return;
    let nodeType, nodeId;
    if (g.classList.contains('mela-node')) {
      nodeType = 'mela'; nodeId = g.getAttribute('data-id') || null;
    } else if (g.classList.contains('janya-node')) {
      nodeType = 'janya'; nodeId = g.getAttribute('data-id');
    } else if (g.classList.contains('comp-node')) {
      nodeType = 'composition'; nodeId = g.getAttribute('data-id');
    }
    if (nodeType && nodeId && typeof openMetaInspector === 'function') {
      openMetaInspector(nodeType, { id: nodeId });
    }
    _tapHoldTarget = null; _tapHoldTimer = null;
  }, 500);
}

function _cancelTapHoldTimer() {
  if (_tapHoldTimer) { clearTimeout(_tapHoldTimer); _tapHoldTimer = null; }
  _tapHoldTarget = null;
}

function _getPinchDistance() {
  const pts = [..._activePointers.values()];
  return Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
}

function _toSvgPoint(svg, clientX, clientY) {
  const rect = svg.getBoundingClientRect();
  return { x: clientX - rect.left, y: clientY - rect.top };
}

// Apply the current pan/zoom transform to the viewport group.
function _applyTransform() {
  RagaWheel._applyTransform();
}

// Expose pan/zoom state and transform function on window so orientRagaWheel
// (outside this IIFE) can drive animations.
window._wheelGetVx      = () => RagaWheel._state.panX;
window._wheelGetVy      = () => RagaWheel._state.panY;
window._wheelGetVscale  = () => RagaWheel._state.scale;
window._wheelSetVx      = (v) => { RagaWheel._state.panX = v; };
window._wheelSetVy      = (v) => { RagaWheel._state.panY = v; };
window._wheelSetVscale  = (v) => { RagaWheel._state.scale = v; };
window._wheelApplyTransform = () => _applyTransform();

window._svgAbortFromOutside = () => {
  if (_svgListenerController) { _svgListenerController.abort(); _svgListenerController = null; }
};

// Re-append _labelLayer then seed so they are always the topmost children of vp
function _bringLabelsToFront(vp) {
  if (_labelLayer && _labelLayer.parentNode === vp) vp.appendChild(_labelLayer);
  const seed = vp.querySelector('#sruti-seed');
  if (seed) vp.appendChild(seed);
}

window.drawRagaWheel = function() {
  const svg = document.getElementById('raga-wheel');
  svg.innerHTML = '';
  // Abort previous SVG-level listeners so they don't accumulate across redraws
  if (_svgListenerController) _svgListenerController.abort();
  _svgListenerController = new AbortController();
  const _signal = _svgListenerController.signal;
  _expandedMela = null; _expandedJanya = null; _expandedComp = null;

  const W = svg.clientWidth  || svg.parentElement.clientWidth  || 800;
  const H = svg.clientHeight || svg.parentElement.clientHeight || 600;
  const cx = W / 2, cy = H / 2;
  const minDim = Math.min(W, H);

  // Build lookups first so the longest mela name can size the compact wheel.
  const melaByNum = {};
  ragas.filter(r => r.is_melakarta).forEach(r => { if (r.melakarta) melaByNum[r.melakarta] = r; });
  const janyasByMela = {};
  ragas.filter(r => !r.is_melakarta && r.parent_raga).forEach(r => {
    if (!janyasByMela[r.parent_raga]) janyasByMela[r.parent_raga] = [];
    janyasByMela[r.parent_raga].push(r);
  });
  const maxMelaChars = Object.values(melaByNum).reduce((m, r) => Math.max(m, (r.name || '').length), 1);

  // ADR-123 / population mala (sketch D): the decoding rings and mela slots are
  // scaled down to leave the outer garland — four bead orbits beyond the mela
  // chips — inside the view window, as in plans/sketches/wheel-population-sketches.html.
  // On phones the inner wheel is scaled as one unit so the chips clear the beads.
  const { scale: wheelScale, fontBase: melaFontBase } = _wheelInnerLayout(minDim, maxMelaChars);
  const R_MADHYAMA = minDim * 0.061 * wheelScale;  // centre disk outer edge (madhyama split)
  const R_CAKRA    = minDim * 0.110 * wheelScale;  // cakra wedge ring outer edge (12 wedges, 30°)
  const R_RIGA     = minDim * 0.159 * wheelScale;  // ri-ga arc ring outer edge (12 arcs)
  const R_DANI     = minDim * 0.207 * wheelScale;  // da-ni cell ring outer edge (72 cells, 5°)
  const R_MELA     = minDim * 0.256 * wheelScale;  // mela arc slot ring outer edge
  // Gap between the outer edge of the mela arc ring and the inner edge of the name chip.
  // Increase MELA_LABEL_GAP to add breathing room; decrease toward 0 for tight pack.
  const MELA_LABEL_GAP = minDim * 0.003 * wheelScale;
  const R_JANYA    = minDim * 0.62;   // janya satellite chips
  const R_COMP     = minDim * 0.78;   // composition satellite chips
  const R_MUSC     = minDim * 0.92;   // musician chips
  const NR_MELA    = Math.max(6,  minDim * 0.018);  // kept for _expandMela compat
  const NR_JANYA   = Math.max(5,  minDim * 0.013);
  const NR_COMP    = Math.max(5,  minDim * 0.013);
  const NR_MUSC    = Math.max(4,  minDim * 0.010);

  // Fit the longest mela chip inside the band between R_MELA and the first bead
  // orbit; the sketch shrinks the labels with the wheel so the mala stays clear.
  const melaFontSize = melaFontBase * wheelScale;
  // ADR-123: 72 evenly-spaced angles (5° each) for the mela arc ring.
  // Mela n occupies arc (n-1)*5° → n*5°, centred at (n-0.5)*5°.
  // melaAngles[i] is the CENTRE angle of mela i+1's slot (used for janya fan anchoring).
  const melaAngles = Array.from({ length: 72 }, (_, i) => (i + 0.5) * 2 * Math.PI / 72);

  // ── compsByRaga: three sources ────────────────────────────────────────────
  // Source 1: compositions.json compositions[] — canonical compositions
  const compsByRaga = {};
  compositions.forEach(c => {
    if (!c.raga_id) return;
    if (!compsByRaga[c.raga_id]) compsByRaga[c.raga_id] = [];
    compsByRaga[c.raga_id].push(c);
  });

  // Source 2: structured recordings (sessions/performances) tagged with raga_id.
  // ragaToPerf is injected by render.py: {raga_id: [PerformanceRef, ...]}
  // Each PerformanceRef has: recording_id, video_id, title, short_title, date,
  //   display_title, composition_id, raga_id, type, performers[].
  // We deduplicate by composition_id (already in Source 1) or by recording+display_title.
  const _seenPerfIds = new Set();
  compositions.forEach(c => { if (c.id) _seenPerfIds.add(c.id); });
  Object.entries(ragaToPerf || {}).forEach(([ragaId, perfs]) => {
    perfs.forEach(perf => {
      // Skip non-composition performance types — only valid compositions appear in the wheel.
      // Alapanas, RTPs, tanam, and any display_title that looks like an improvisation are excluded.
      const isRtp = (perf.type === 'rtp' || perf.type === 'alapana' || perf.type === 'tanam' ||
                     (perf.display_title && /ragam.tanam|alapana|rtp/i.test(perf.display_title)));
      if (isRtp) return;

      // Skip if this performance's composition is already in compsByRaga from Source 1
      if (perf.composition_id && _seenPerfIds.has(perf.composition_id)) return;
      const syntheticId = perf.composition_id ||
        (perf.recording_id + '__' + (perf.display_title || perf.title || ''));
      if (_seenPerfIds.has(syntheticId)) return;
      _seenPerfIds.add(syntheticId);
      if (!compsByRaga[ragaId]) compsByRaga[ragaId] = [];
      compsByRaga[ragaId].push({
        id:            syntheticId,
        title:         perf.display_title || perf.title || ragaId,
        raga_id:       ragaId,
        _isPerf:       true,
        _isRtp:        false,
        _recording_id: perf.recording_id || null,
        _perf_index:   perf.performance_index != null ? perf.performance_index : null,
        concert:       perf.short_title || perf.title || '',
        date:          perf.date || '',
        performers:    perf.performers || [],
      });
    });
  });

  // Source 3: musicians.json youtube[] entries tagged with raga_id only.
  // In the rendered elements array, youtube entries are stored as data.tracks[]
  // with fields: vid, label, composition_id, raga_id, year.
  // (no url field — use vid as the unique key)
  elements.forEach(el => {
    if (!el.data || el.data.source !== undefined) return;  // skip edges
    const nodeId = el.data.id;
    if (!nodeId) return;
    (el.data.tracks || []).forEach(tr => {
      const ragaId = tr.raga_id;
      if (!ragaId) return;
      // Only include tracks that are tied to a canonical composition.
      // Tracks without a composition_id are raga-level improvisations
      // (alapanas, RTPs, tanam) — exclude them from the wheel.
      if (!tr.composition_id) return;
      // Belt-and-suspenders: also exclude by label pattern
      if (tr.label && /ragam.tanam|alapana|\brtp\b/i.test(tr.label)) return;
      // If the composition is already in Source 1, skip
      if (_seenPerfIds.has(tr.composition_id)) return;
      const syntheticId = 'yt__' + (tr.vid || '') + '__' + ragaId;
      if (_seenPerfIds.has(syntheticId)) return;
      _seenPerfIds.add(syntheticId);
      if (!compsByRaga[ragaId]) compsByRaga[ragaId] = [];
      compsByRaga[ragaId].push({
        id:         syntheticId,
        title:      _ytShortTitle(tr.label) || ragaId,  // short name for wheel node label
        _fullLabel: tr.label || '',                      // full label for tooltip
        raga_id:    ragaId,
        _isPerf:    true,
        _isRtp:     false,
        _ytVid:     tr.vid || '',
        _nodeId:    nodeId,
        year:       tr.year || null,
      });
    });
  });

  // ── melasWithMusic: set of mela IDs whose subtree has at least one composition/recording ──
  // A mela is "live" if compsByRaga has entries for the mela itself OR for any of its janyas.
  const melasWithMusic = new Set();
  Object.keys(melaByNum).forEach(n => {
    const mela = melaByNum[n];
    if (!mela) return;
    if ((compsByRaga[mela.id] || []).length > 0) { melasWithMusic.add(mela.id); return; }
    const janyas = janyasByMela[mela.id] || [];
    if (janyas.some(j => (compsByRaga[j.id] || []).length > 0)) melasWithMusic.add(mela.id);
  });

  // ── rtpByRaga: structured recordings only (nested sessions/performances schema)
  // Kept as a separate lookup for the tooltip "Ragam-Tanam-Pallavi" badge.
  const rtpByRaga = {};
  recordings.forEach(rec => {
    (rec.sessions || []).forEach(session => {
      (session.performances || []).forEach(perf => {
        if (!perf.raga_id) return;
        const isRtp = (perf.type === 'rtp' || perf.type === 'alapana' || perf.type === 'tanam' ||
                       (perf.display_title && /ragam.tanam|alapana|rtp/i.test(perf.display_title)));
        if (!isRtp) return;
        if (!rtpByRaga[perf.raga_id]) rtpByRaga[perf.raga_id] = [];
        rtpByRaga[perf.raga_id].push({
          title:       perf.display_title || rec.title || 'RTP',
          concert:     rec.short_title || rec.title || rec.id,
          musician_id: (session.performers[0] || {}).musician_id || null,
          id:          rec.id + '__' + perf.performance_index,
        });
      });
    });
  });

  const populationByMela = _buildMelaPopulation(
    melaByNum, janyasByMela, compositions, ragaToPerf, elements,
    typeof lecdemsAboutRaga !== 'undefined' ? lecdemsAboutRaga : {},
    typeof lecdemsAboutComposition !== 'undefined' ? lecdemsAboutComposition : {}
  );
  // Option B: cache data for the detail panel and clear any stale panel from previous draw
  _wdpData = { janyasByMela, compsByRaga, melaByNum, populationByMela };
  window._wdpDataReady = true;   // IIFE-private cache, exposed for switchView's fallback draw
  _closeWheelDetailPanel();
  _renderWheelNav();             // refresh the global ring operators from the new data cache

  // ADR-151: process a deferred WDP open from permalink restore.
  // _openWdpForPlayback was called before _wdpData was set (during restoreStateFromHash);
  // the request was stashed in window._pendingWdpPlayback. One rAF ensures the newly
  // appended SVG nodes are in the live DOM before the click is dispatched.
  if (window._pendingWdpPlayback) {
    var _pending = window._pendingWdpPlayback;
    window._pendingWdpPlayback = null;
    requestAnimationFrame(function() {
      if (typeof window._openWdpForPlayback === 'function')
        window._openWdpForPlayback(_pending.ragaId, _pending.compId);
    });
  }

  // Background rect — click on empty space collapses mobile player or clears light-up.
  const bg = svgEl('rect', { x: 0, y: 0, width: W, height: H, fill: 'transparent' });
  bg.addEventListener('click', e => {
    if (e.target !== bg) return;
    // If the full-mobile player is covering the lower half, this tap means the user wants
    // to continue exploring — collapse the player only, leave wheel state untouched.
    if (typeof window._collapseMobilePlayer === 'function' &&
        document.querySelector('.media-player.full-mobile')) {
      window._collapseMobilePlayer(false);
      return;
    }
    _closeWheelDetailPanel();
    _clearWheelLightUp();
    if (window.Radio) Radio.onWheelBackground();   // ADR-206 D3.1
  });
  svg.appendChild(bg);

  // Viewport group — all wheel content goes inside this <g>
  const vp = svgEl('g', { id: 'wheel-viewport' });
  svg.appendChild(vp);
  // Restore saved pan/zoom and record geometry for gesture handlers
  RagaWheel._geometry.cx = cx;
  RagaWheel._geometry.cy = cy;
  RagaWheel._geometry.rMela  = R_MELA;  // ADR-140: needed by _positionWdpAtMela
  RagaWheel._geometry.rMadhyama = R_MADHYAMA;
  RagaWheel._geometry.rCakra    = R_CAKRA;
  RagaWheel._geometry.rRiga     = R_RIGA;
  _applyTransform();
  // Clamp any persisted scale to the current viewport's max (handles resize-before-draw)
  RagaWheel._state.scale = RagaWheel._clampScale(RagaWheel._state.scale);

  // ESC key clears light-up and collapses sruti picker
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      _closeWheelDetailPanel();
      _clearWheelLightUp();
      if (typeof RagaWheel._srutiCollapse === 'function') RagaWheel._srutiCollapse();
    }
  }, { signal: _signal });

  // ── Pan/zoom gesture handlers (wheel scroll, pointer drag, pinch) ─────────
  const ZOOM_MIN = 0.5, ZOOM_MAX = _computeWheelZoomMax();
  svg.addEventListener('wheel', (e) => {
    e.preventDefault();
    const delta = Math.sign(e.deltaY) * Math.min(Math.abs(e.deltaY), 50);
    const factor = Math.pow(1.05, -delta / 50);
    const p = _toSvgPoint(svg, e.clientX, e.clientY);
    RagaWheel.zoom(factor, { x: p.x, y: p.y });
  }, { passive: false, signal: _signal });

  svg.addEventListener('pointerdown', (e) => {
    if (e.button !== undefined && e.button !== 0 && e.pointerType === 'mouse') return;
    e.preventDefault();
    svg.setPointerCapture(e.pointerId);
    _activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (_activePointers.size === 1) {
      _dragging = true;
      _gestureMode = 'pan';
      _dragMoved = false;
      _dragStartX = e.clientX; _dragStartY = e.clientY;
      _dragVX = RagaWheel._state.panX; _dragVY = RagaWheel._state.panY;
      if (e.pointerType !== 'mouse') _startTapHoldTimer(e);
      svg.style.cursor = 'grabbing';
    } else if (_activePointers.size === 2) {
      _gestureMode = 'pinch';
      _cancelTapHoldTimer();
      _dragMoved = true;
      _pinchStartDist = _getPinchDistance();
      _pinchStartScale = RagaWheel._state.scale;
    }
  }, { signal: _signal });

  svg.addEventListener('pointermove', (e) => {
    if (!_activePointers.has(e.pointerId)) return;
    _activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (_activePointers.size === 1 && _dragging && _gestureMode === 'pan') {
      const dx = e.clientX - _dragStartX, dy = e.clientY - _dragStartY;
      if (!_dragMoved && Math.hypot(dx, dy) > 5) { _dragMoved = true; _cancelTapHoldTimer(); }
      RagaWheel._state.panX = _dragVX + dx;
      RagaWheel._state.panY = _dragVY + dy;
      _applyTransform();
    } else if (_activePointers.size === 2 && _pinchStartDist !== null) {
      const newDist = _getPinchDistance();
      const factor = newDist / _pinchStartDist;
      const newScale = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, _pinchStartScale * factor));
      const pts = [..._activePointers.values()];
      const rect = svg.getBoundingClientRect();
      const mx = (pts[0].x + pts[1].x) / 2 - rect.left;
      const my = (pts[0].y + pts[1].y) / 2 - rect.top;
      const oldScale = RagaWheel._state.scale;
      if (Math.abs(newScale - oldScale) >= 1e-6) {
        const actualFactor = newScale / oldScale;
        RagaWheel._state.panX = mx - actualFactor * (mx - RagaWheel._state.panX);
        RagaWheel._state.panY = my - actualFactor * (my - RagaWheel._state.panY);
        RagaWheel._state.scale = newScale;
        _applyTransform();
      }
    }
  }, { signal: _signal });

  function _onPointerEnd(e) {
    _activePointers.delete(e.pointerId);
    _cancelTapHoldTimer();
    if (_activePointers.size < 2) _pinchStartDist = null;
    if (_activePointers.size === 1 && _dragging) {
      const remaining = [..._activePointers.values()][0];
      _dragStartX = remaining.x; _dragStartY = remaining.y;
      _dragVX = RagaWheel._state.panX; _dragVY = RagaWheel._state.panY;
      if (_gestureMode === 'pinch') _gestureMode = 'pan';
    }
    if (_activePointers.size === 0) {
      _dragging = false; _gestureMode = null; svg.style.cursor = '';
      const realTarget = document.elementFromPoint(e.clientX, e.clientY);
      if (!_dragMoved && realTarget && (realTarget === bg || realTarget === svg)) {
        const now = Date.now();
        if (now - _lastTapTime < 300 && _lastTapTarget === bg) {
          RagaWheel.fit();
          _lastTapTime = 0; _lastTapTarget = null;
          return;
        }
        _lastTapTime = now; _lastTapTarget = bg;
      }
      if (!_dragMoved && realTarget) {
        _wheelLastSyntheticClick = Date.now();
        realTarget.dispatchEvent(new MouseEvent('click', {
          bubbles: true, cancelable: true,
          clientX: e.clientX, clientY: e.clientY
        }));
      }
    }
  }
  svg.addEventListener('pointerup',     _onPointerEnd, { signal: _signal });
  svg.addEventListener('pointercancel', _onPointerEnd, { signal: _signal });

  svg.addEventListener('click', (e) => {
    if (e.isTrusted && Date.now() - _wheelLastSyntheticClick < 300) {
      e.stopImmediatePropagation();
    }
  }, { capture: true, signal: _signal });

  svg.addEventListener('dblclick', (e) => {
    e.stopPropagation();
    if (_dragMoved) { _dragMoved = false; return; }
    RagaWheel.fit();
  }, { signal: _signal });

  // ── ADR-123 / ADR-124: Katapayadi decoding rings (interactive) ───────────
  // Ri-ga and da-ni pair subscript labels (upper-triangular enumeration order)
  const _RIGA_LABELS = ['R\u2081G\u2081','R\u2081G\u2082','R\u2081G\u2083','R\u2082G\u2082','R\u2082G\u2083','R\u2083G\u2083'];
  const _DANI_LABELS = ['D\u2081N\u2081','D\u2081N\u2082','D\u2081N\u2083','D\u2082N\u2082','D\u2082N\u2083','D\u2083N\u2083'];
  // Left-half reversed labels: anti-flip rotation (midDeg+90) inverts reading direction,
  // so swap the inner/outer swara in the label to match the colored bands.
  const _RIGA_LABELS_REV = ['G\u2081R\u2081','G\u2082R\u2081','G\u2083R\u2081','G\u2082R\u2082','G\u2083R\u2082','G\u2083R\u2083'];
  const _DANI_LABELS_REV = ['N\u2081D\u2081','N\u2082D\u2081','N\u2083D\u2081','N\u2082D\u2082','N\u2083D\u2082','N\u2083D\u2083'];

  // Ring 0 — Madhyama centre annulus: right half = śuddha (M₁, melas 1–36), left = prati (M₂, melas 37–72)
  // ADR-126: M₁ = THEME.swara.M1 (warm), M₂ = THEME.swara.M2 (cool).
  // ADR-131 R3: inner radius is now R_SRUTI (not 0) — the sruti pie occupies the very centre.
  const R_SRUTI = R_MADHYAMA * 0.55;
  RagaWheel._geometry.rHub = R_SRUTI;   // ADR-206: the needle starts at the hub's edge
  RagaWheel._geometry.rDani = R_DANI;   // ADR-206: inner edge of the mela slots
  [[0, 180, 1, 0.80, 'śuddha madhyama (M₁) — melas 1–36',   THEME.swara.M1],
   [180, 360, 2, 0.40, 'prati madhyama (M₂) — melas 37–72', THEME.swara.M2]].forEach(([startD, endD, madhyama, baseOpacity, titleText, madColor]) => {
    const madPath = svgEl('path', {
      d: sectorPath(cx, cy, R_SRUTI, R_MADHYAMA, startD, endD),
      fill: madColor, opacity: baseOpacity, stroke: 'none',
      'pointer-events': 'all', cursor: 'pointer',
      'data-ring': 'madhyama', 'data-madhyama': madhyama,
      'data-orig-opacity': baseOpacity, tabindex: '0',
    });
    const titleEl = svgEl('title', {});
    titleEl.textContent = titleText;
    madPath.appendChild(titleEl);
    madPath.addEventListener('click', (e) => {
      e.stopPropagation();
      _closeWheelDetailPanel();
      _lightUpMelas(window.melasForFacet('madhyama', madhyama));
      if (typeof applyBaniFilter === 'function') applyBaniFilter('madhyama', String(madhyama));
      if (window.Radio) Radio.onWheelFacet('madhyama', madhyama);
      _litMelaId = null;
    });
    vp.appendChild(madPath);
  });
  // Hemisphere labels (M₁ / M₂) at 3-o'clock / 9-o'clock inside the annulus.
  // ADR-131 R3: pushed outward so they sit in the annulus, not the sruti pie.
  const madFontSize = Math.max(7, minDim * 0.011) * wheelScale;
  const madLabelR = (R_SRUTI + R_MADHYAMA) / 2;
  [['M\u2081', 90], ['M\u2082', 270]].forEach(([lbl, deg]) => {
    const lp = polar(cx, cy, madLabelR, deg);
    const t = svgEl('text', {
      x: lp.x, y: lp.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
      fill: THEME.bg, 'font-size': madFontSize + 'px', 'font-weight': 'bold',
      'pointer-events': 'none'
    });
    t.textContent = lbl;
    vp.appendChild(t);
  });

  // ── ADR-169 — Sruti seed button + modal pitch picker ────────────────────────
  // Replaces the ADR-131 R3 permanent pie. State machine: four states derived
  // from { activeIdx, expanded }. Overlay bloom/swallow handled via CSS transitions.
  if (typeof tanpuraData !== 'undefined' && Array.isArray(tanpuraData) && tanpuraData.length > 0) {
    const SEED_R = Math.max(22, R_SRUTI);  // half-diameter; min 44px touch target (2×22)

    // ADR-132 palette — unchanged from pie era
    const _SRUTI_WHITE_KEYS = new Set([0, 2, 4, 5, 7, 9, 11]); // C D E F G A B
    function _srutiFill(idx, active) {
      if (active) return THEME.accent;  // one amber (ADR-216)
      return _SRUTI_WHITE_KEYS.has(idx) ? THEME.fg : THEME.borderMuted;
    }
    function _srutiTextFill(idx, active) {
      if (active) return THEME.inkOn(THEME.accent);
      return _SRUTI_WHITE_KEYS.has(idx) ? THEME.inkOn(THEME.fg) : THEME.fgDim;
    }

    // Persistent state across redraws + view switches
    if (!RagaWheel._sruti) {
      RagaWheel._sruti = { activeIdx: null, expanded: false };
      // Restore tonic from localStorage on first load (COLLAPSED_PLAYING visual, no audio yet)
      try {
        const saved = localStorage.getItem('sruti.tonic');
        if (saved) {
          const idx = tanpuraData.findIndex(e => e.note === saved);
          if (idx !== -1) RagaWheel._sruti.activeIdx = idx;
        }
      } catch (e) { /* ignore */ }
    }
    if (RagaWheel._sruti.expanded === undefined) RagaWheel._sruti.expanded = false;

    // ── State helpers ──────────────────────────────────────────────────────────

    function _srutiUpdateSeed() {
      const seedG = vp.querySelector('#sruti-seed');
      if (!seedG) return;
      const activeIdx = RagaWheel._sruti.activeIdx;
      const isPlaying = activeIdx !== null;
      const circle = seedG.querySelector('circle');
      if (circle) {
        circle.setAttribute('stroke', isPlaying ? THEME.accent : THEME.border);
        circle.setAttribute('stroke-width', isPlaying ? '2' : '1.5');
      }
      const icon = seedG.querySelector('use');
      if (icon) icon.setAttribute('fill', isPlaying ? THEME.accent : THEME.fg);
      const badge = seedG.querySelector('.sruti-badge');
      if (badge) {
        const entry = isPlaying ? tanpuraData[activeIdx] : null;
        badge.textContent = entry ? entry.note : '';
        badge.setAttribute('visibility', isPlaying ? 'visible' : 'hidden');
      }
      seedG.setAttribute('data-playing', String(isPlaying));
      const titleEl = seedG.querySelector('title');
      if (titleEl) {
        const entry = isPlaying ? tanpuraData[activeIdx] : null;
        titleEl.textContent = isPlaying
          ? 'Tanpura — ' + (entry ? entry.note + ' drone playing' : 'playing') + ' — open pitch picker'
          : 'Tanpura — open pitch picker';
      }
    }

    function _srutiSetExpanded(state) {
      RagaWheel._sruti.expanded = !!state;
      const overlay = document.getElementById('sruti-overlay');
      if (!overlay) return;
      const activeIdx = RagaWheel._sruti.activeIdx;
      if (state) {
        // Record open time so scrim/close handlers can guard against ghost-clicks
        // (mobile browsers fire a native click immediately after the pointer sequence
        // that opened the modal — without a guard the scrim would close it instantly).
        RagaWheel._sruti._openTime = Date.now();
        // Anchor .sruti-ring to the seed's actual screen centre — pan-agnostic
        const seedEl = document.getElementById('sruti-seed');
        const ring = overlay.querySelector('.sruti-ring');
        if (seedEl && ring) {
          const sr = seedEl.getBoundingClientRect();
          const or = overlay.getBoundingClientRect();
          ring.style.left = (sr.left + sr.width  / 2 - or.left) + 'px';
          ring.style.top  = (sr.top  + sr.height / 2 - or.top)  + 'px';
        }
        overlay.classList.add('sruti-expanded');
        overlay.setAttribute('aria-hidden', 'false');
        overlay.setAttribute('data-sruti-state',
          activeIdx !== null ? 'EXPANDED_PLAYING' : 'EXPANDED_IDLE');
        overlay.querySelectorAll('.sruti-key').forEach((k) => {
          const i = parseInt(k.dataset.srutiIdx, 10);
          const isActive = (activeIdx !== null && i === activeIdx);
          k.classList.toggle('sruti-key-active', isActive);
          k.setAttribute('aria-pressed', String(isActive));
          k.style.background = _srutiFill(i, isActive);
          k.style.color = _srutiTextFill(i, isActive);
          k.style.borderColor = isActive ? THEME.accent : (_SRUTI_WHITE_KEYS.has(i) ? THEME.border : THEME.borderFaint);
        });
      } else {
        overlay.classList.remove('sruti-expanded');
        overlay.setAttribute('aria-hidden', 'true');
        overlay.setAttribute('data-sruti-state',
          activeIdx !== null ? 'COLLAPSED_PLAYING' : 'COLLAPSED_IDLE');
      }
    }

    function _srutiStop() {
      RagaWheel._sruti.activeIdx = null;
      try { localStorage.removeItem('sruti.tonic'); } catch (e) { /* ignore */ }
      _srutiUpdateSeed();
      if (typeof closePlayer === 'function') closePlayer('sruti');
    }

    function _srutiStart(idx, anchorRect) {
      const entry = tanpuraData[idx];
      RagaWheel._sruti.activeIdx = idx;
      try { localStorage.setItem('sruti.tonic', entry.note); } catch (e) { /* ignore */ }
      _srutiUpdateSeed();
      if (typeof openPlayer === 'function') openPlayer(entry.id, entry.note + ' tanpura', 'sruti', anchorRect);
    }

    function _srutiSeedTap() {
      _srutiSetExpanded(!RagaWheel._sruti.expanded);
    }

    function _srutiKeyTap(idx, e) {
      if (!RagaWheel._sruti.expanded) return;
      // Ghost-click guard (same window as the scrim, _openTime above): mobile fires
      // a synthetic click at the original tap point right after the seed tap that
      // opened the overlay. The keys bloom out FROM the seed centre, so at that
      // instant they are stacked (opacity:0, still pointer-active) under the finger —
      // the ghost click lands on whichever one is there and starts a random drone.
      // Ignore any key tap within the open window; a deliberate tap can only arrive
      // after the 0.28s bloom, well past this guard.
      if (Date.now() - (RagaWheel._sruti._openTime || 0) < 350) return;
      const anchorRect = (e && e.currentTarget) ? e.currentTarget.getBoundingClientRect() : null;
      if (RagaWheel._sruti.activeIdx === idx) {
        // Transition 5: EXPANDED_PLAYING + tap live key → stop + collapse
        _srutiStop();
        _srutiSetExpanded(false);
      } else {
        // Transition 2/6: tap key → start/switch + collapse
        _srutiStart(idx, anchorRect);
        _srutiSetExpanded(false);
      }
    }

    // Expose collapse on RagaWheel for Escape handler + external callers
    RagaWheel._srutiCollapse = () => _srutiSetExpanded(false);

    // _clearSrutiRing: called by media player close button (external)
    RagaWheel._clearSrutiRing = function() {
      _srutiStop();
      _srutiSetExpanded(false);
    };

    // ── Build overlay keys ───────────────────────────────────────────────────────
    (function _buildOverlay() {
      const overlay = document.getElementById('sruti-overlay');
      if (!overlay) return;
      const ring = overlay.querySelector('.sruti-ring');
      if (!ring) return;

      // Min 90px ensures the N=12 chord (ringR * 0.518) always exceeds keySize * 1.1
      // so the single-ring layout is always used — two-arc mode caused key overlap on
      // small mobile screens (innerR * 0.62 gap < keySize at ringR=70).
      const ringR = Math.max(90, R_CAKRA);
      const N = tanpuraData.length;
      const chord = 2 * ringR * Math.sin(Math.PI / N);
      const keySize = Math.min(48, Math.max(40, ringR * 0.36));
      const useTwoArcs = chord < keySize * 1.1;
      const naturalsOrder  = [0, 2, 4, 5, 7, 9, 11];
      const accidentalsOrder = [1, 3, 6, 8, 10];

      ring.innerHTML = '';

      tanpuraData.forEach((entry, idx) => {
        const isNatural = _SRUTI_WHITE_KEYS.has(idx);
        let x, y, ks;

        if (useTwoArcs) {
          const outerR = ringR;
          const innerR = ringR * 0.62;
          if (isNatural) {
            const pos = naturalsOrder.indexOf(idx);
            const angle = ((pos / naturalsOrder.length) * 360 - 90) * (Math.PI / 180);
            x = outerR * Math.cos(angle);
            y = outerR * Math.sin(angle);
            ks = keySize;
          } else {
            const pos = accidentalsOrder.indexOf(idx);
            const angle = ((pos / accidentalsOrder.length) * 360 - 90) * (Math.PI / 180);
            x = innerR * Math.cos(angle);
            y = innerR * Math.sin(angle);
            ks = keySize;  // inner arc gives enough angular space — no size reduction needed
          }
        } else {
          const angle = ((idx / N) * 360 - 90) * (Math.PI / 180);  // top = C
          x = ringR * Math.cos(angle);
          y = ringR * Math.sin(angle);
          ks = keySize;
        }

        const activeIdx = RagaWheel._sruti.activeIdx;
        const isActive = (activeIdx !== null && idx === activeIdx);

        const k = document.createElement('button');
        k.className = 'sruti-key' + (isActive ? ' sruti-key-active' : '');
        k.dataset.srutiIdx = String(idx);
        k.setAttribute('type', 'button');
        k.setAttribute('aria-label', entry.note + ' drone');
        k.setAttribute('aria-pressed', String(isActive));
        k.style.width  = ks + 'px';
        k.style.height = ks + 'px';
        k.style.fontSize = Math.max(10, ks * 0.32) + 'px';
        k.style.left = x + 'px';
        k.style.top  = y + 'px';
        k.style.setProperty('--dx', (-x) + 'px');  // bloom origin = seed centre
        k.style.setProperty('--dy', (-y) + 'px');
        k.style.setProperty('--delay', (idx * 16) + 'ms');
        k.style.background   = _srutiFill(idx, isActive);
        k.style.color        = _srutiTextFill(idx, isActive);
        k.style.borderColor  = isActive ? THEME.accent : (isNatural ? THEME.border : THEME.borderFaint);

        if (entry.note.includes('#')) {
          const letter = document.createElement('span');
          letter.textContent = entry.note.replace('#', '');
          const sup = document.createElement('sup');
          sup.textContent = '♯';
          sup.style.fontSize = '0.62em';
          k.appendChild(letter);
          k.appendChild(sup);
        } else {
          k.textContent = entry.note;
        }

        k.addEventListener('click', (e) => { e.stopPropagation(); _srutiKeyTap(idx, e); });
        ring.appendChild(k);
      });

      // Sync overlay class + state attribute to current _sruti state
      const activeIdx = RagaWheel._sruti.activeIdx;
      if (RagaWheel._sruti.expanded) {
        overlay.classList.add('sruti-expanded');
        overlay.setAttribute('aria-hidden', 'false');
        overlay.setAttribute('data-sruti-state',
          activeIdx !== null ? 'EXPANDED_PLAYING' : 'EXPANDED_IDLE');
      } else {
        overlay.classList.remove('sruti-expanded');
        overlay.setAttribute('aria-hidden', 'true');
        overlay.setAttribute('data-sruti-state',
          activeIdx !== null ? 'COLLAPSED_PLAYING' : 'COLLAPSED_IDLE');
      }

      // Scrim dismiss — re-wire on each draw.
      // Uses pointerdown+pointerup instead of click so it fires immediately on mobile
      // without the browser's 300ms synthetic-click delay. The ghost-click guard
      // (_openTime) prevents the native click that fires right after the seed tap
      // from immediately collapsing the modal that just opened.
      const scrim = overlay.querySelector('.sruti-scrim');
      if (scrim) {
        if (scrim._srutiPointerDown) scrim.removeEventListener('pointerdown', scrim._srutiPointerDown);
        if (scrim._srutiPointerUp)   scrim.removeEventListener('pointerup',   scrim._srutiPointerUp);
        if (scrim._srutiHandler)     scrim.removeEventListener('click', scrim._srutiHandler);
        scrim._srutiHandler = null;
        const pdHandler = (e) => { e.stopPropagation(); };
        const puHandler = (e) => {
          e.stopPropagation();
          if (Date.now() - (RagaWheel._sruti._openTime || 0) < 350) return;
          if (RagaWheel._sruti.expanded) _srutiSetExpanded(false);
        };
        scrim._srutiPointerDown = pdHandler;
        scrim._srutiPointerUp   = puHandler;
        scrim.addEventListener('pointerdown', pdHandler);
        scrim.addEventListener('pointerup',   puHandler);
      }

      // Close button — centered below the key circle; provides a reliable dismiss
      // target on mobile where the scrim can be hard to tap (keys cover the centre).
      const existingClose = ring.querySelector('.sruti-close');
      if (existingClose) existingClose.remove();
      const closeBtn = document.createElement('button');
      closeBtn.className = 'sruti-close';
      closeBtn.type = 'button';
      closeBtn.setAttribute('aria-label', 'Close pitch picker');
      closeBtn.textContent = '×';
      closeBtn.style.top  = (ringR + keySize / 2 + 16) + 'px';
      closeBtn.style.left = '0';
      closeBtn.addEventListener('pointerdown', (e) => { e.stopPropagation(); });
      closeBtn.addEventListener('pointerup', (e) => {
        e.stopPropagation();
        if (RagaWheel._sruti.expanded) _srutiSetExpanded(false);
      });
      ring.appendChild(closeBtn);
    })();

    // ── SVG seed button (last child of vp — paints over rings) ──────────────────
    const isPlaying = RagaWheel._sruti.activeIdx !== null;
    const activeEntry = isPlaying ? tanpuraData[RagaWheel._sruti.activeIdx] : null;

    const seedG = svgEl('g', {
      id: 'sruti-seed',
      'data-ring': 'sruti-seed',
      'data-playing': String(isPlaying),
      tabindex: '0',
      role: 'button',
      cursor: 'pointer',
    });
    seedG.style.setProperty('--seed-r', SEED_R + 'px');

    const seedCircle = svgEl('circle', {
      cx: String(cx), cy: String(cy), r: String(SEED_R),
      fill: THEME.bgPanel,
      stroke: isPlaying ? THEME.accent : THEME.border,
      'stroke-width': isPlaying ? '2' : '1.5',
    });
    seedG.appendChild(seedCircle);

    const iconSize = SEED_R * 1.05;
    const iconUse = svgEl('use', {
      href: '#icon-tanpura',
      x:      String(cx - iconSize / 2),
      y:      String(cy - iconSize / 2),
      width:  String(iconSize),
      height: String(iconSize),
      fill: isPlaying ? THEME.accent : THEME.fg,
      'pointer-events': 'none',
    });
    seedG.appendChild(iconUse);

    // Tonic badge — bottom-right quadrant of seed circle
    const badge = svgEl('text', {
      x: String(cx + SEED_R * 0.5),
      y: String(cy + SEED_R * 0.58),
      'text-anchor': 'middle',
      'dominant-baseline': 'middle',
      'font-size': String(Math.max(7, SEED_R * 0.36)) + 'px',
      'font-weight': 'bold',
      fill: THEME.accent,
      'pointer-events': 'none',
      class: 'sruti-badge',
      visibility: isPlaying ? 'visible' : 'hidden',
    });
    badge.textContent = activeEntry ? activeEntry.note : '';
    seedG.appendChild(badge);

    const seedTitle = svgEl('title', {});
    seedTitle.textContent = isPlaying
      ? 'Tanpura — ' + (activeEntry ? activeEntry.note + ' drone playing' : 'playing') + ' — open pitch picker'
      : 'Tanpura — open pitch picker';
    seedG.appendChild(seedTitle);

    seedG.addEventListener('click', (e) => { e.stopPropagation(); _srutiSeedTap(); });
    seedG.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); _srutiSeedTap(); }
    });

    vp.appendChild(seedG);
  }

  // Ring 1 — Cakra wedge ring (R_MADHYAMA → R_CAKRA): 12 wedges, 30° each
  // ADR-126: cakra ring is now a neutral structural band — bgPanel fill, THEME.border hairline.
  // Wedges are distinguished by angular position and cakra name label only.
  for (let cakra = 1; cakra <= 12; cakra++) {
    const startDeg = (cakra - 1) * 30, endDeg = cakra * 30;
    const cakraPath = svgEl('path', {
      d: sectorPath(cx, cy, R_MADHYAMA, R_CAKRA, startDeg, endDeg),
      fill: getCakraColor(cakra), opacity: 0.82, stroke: THEME.border, 'stroke-width': 1,
      'pointer-events': 'all', cursor: 'pointer',
      'data-ring': 'cakra', 'data-cakra': cakra, 'data-orig-opacity': 0.82, tabindex: '0',
    });
    const cakraTitle = svgEl('title', {});
    const cakraMelaStart = cakra <= 6 ? (cakra - 1) * 6 + 1 : (cakra - 7) * 6 + 37;
    const cakraName = CAKRA_NAMES[cakra <= 6 ? cakra : cakra - 6] || String(cakra);
    cakraTitle.textContent = `Cakra ${cakra} — ${cakraName} — melas ${cakraMelaStart}–${cakraMelaStart + 5}`;
    cakraPath.appendChild(cakraTitle);
    cakraPath.addEventListener('click', (e) => {
      e.stopPropagation();
      _closeWheelDetailPanel();
      _lightUpMelas(window.melasForFacet('cakra', cakra));
      if (typeof applyBaniFilter === 'function') applyBaniFilter('cakra', String(cakra));
      if (window.Radio) Radio.onWheelFacet('cakra', cakra);
      _litMelaId = null;
    });
    vp.appendChild(cakraPath);
    const midDeg = startDeg + 15;
    const lp = polar(cx, cy, (R_MADHYAMA + R_CAKRA) / 2, midDeg);
    const cakraRotDeg = midDeg <= 180 ? midDeg - 90 : midDeg + 90;
    const nameLbl = svgEl('text', {
      x: lp.x, y: lp.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
      fill: THEME.fg, 'font-size': Math.max(5.5, minDim * 0.0104) * wheelScale + 'px',
      'font-weight': 'bold', 'pointer-events': 'none',
      transform: `rotate(${cakraRotDeg}, ${lp.x}, ${lp.y})`,
      'data-ring': 'cakra-label', 'data-cakra': cakra, 'data-orig-opacity': 1,
    });
    nameLbl.textContent = CAKRA_NAMES[cakra] || String(cakra);
    vp.appendChild(nameLbl);
  }

  // Ring 2 — Ri-ga arc ring (R_CAKRA → R_RIGA): 12 arcs, one per cakra wedge
  // ADR-126: vertical split — inner half = R swara colour, outer half = G swara colour.
  // Each half rendered at full saturation; group opacity controls overall brightness.
  const rigaFontSize = Math.max(7, minDim * 0.0122) * wheelScale;
  for (let cakra = 1; cakra <= 12; cakra++) {
    const startDeg = (cakra - 1) * 30, endDeg = cakra * 30;
    const rigaIdx = (cakra - 1) % 6;  // 0..5, repeats identically in each hemisphere
    const ri = _PAIRS[rigaIdx][0], ga = _PAIRS[rigaIdx][1];
    const rigaMid = (R_CAKRA + R_RIGA) / 2;
    // Group carries data-ring for light-up selectors; pointer-events on hit target inside
    const rigaG = svgEl('g', {
      'data-ring': 'riga', 'data-cakra': cakra, 'data-orig-opacity': 0.62, opacity: 0.62,
      'pointer-events': 'none',
    });
    const rigaTitle = svgEl('title', {});
    rigaTitle.textContent = `${_RIGA_LABELS[rigaIdx]} (R${ri}G${ga}) — 12 melas (both hemispheres)`;
    rigaG.appendChild(rigaTitle);
    // Inner half: R swara colour
    rigaG.appendChild(svgEl('path', {
      d: sectorPath(cx, cy, R_CAKRA, rigaMid, startDeg, endDeg),
      fill: THEME.swara['R' + ri], stroke: THEME.labelOutline, 'stroke-width': 0.25,
      'pointer-events': 'none',
    }));
    // Outer half: G swara colour
    rigaG.appendChild(svgEl('path', {
      d: sectorPath(cx, cy, rigaMid, R_RIGA, startDeg, endDeg),
      fill: THEME.swara['G' + ga], stroke: THEME.labelOutline, 'stroke-width': 0.25,
      'pointer-events': 'none',
    }));
    // Transparent hit target (full radial extent) for pointer events
    const rigaHit = svgEl('path', {
      d: sectorPath(cx, cy, R_CAKRA, R_RIGA, startDeg, endDeg),
      fill: 'transparent', stroke: 'none',
      'pointer-events': 'all', cursor: 'pointer', tabindex: '0',
    });
    rigaHit.addEventListener('click', (e) => {
      e.stopPropagation();
      _closeWheelDetailPanel();
      const outerSwaraColor = THEME.swara['G' + ga];
      _lightUpMelas(window.melasForFacet('riga', rigaIdx), outerSwaraColor);
      if (typeof applyBaniFilter === 'function') applyBaniFilter('riga', String(rigaIdx));
      if (window.Radio) Radio.onWheelFacet('riga', rigaIdx);
      _litMelaId = null;
    });
    rigaG.appendChild(rigaHit);
    vp.appendChild(rigaG);
    const midDeg = startDeg + 15;
    const lp = polar(cx, cy, (R_CAKRA + R_RIGA) / 2, midDeg);
    const rotDeg = midDeg <= 180 ? midDeg - 90 : midDeg + 90;
    // Label group is a sibling of the band group so the band's dimming opacity
    // (0.62) never multiplies down the glyph. The bgDeep halo keeps cream text
    // legible over every swara fill — the same treatment as the mela numbers.
    const rigaLblG = svgEl('g', {
      'data-ring': 'riga-label', 'data-cakra': cakra, 'data-orig-opacity': 1,
      'pointer-events': 'none',
    });
    const rlbl = svgEl('text', {
      x: lp.x, y: lp.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
      fill: THEME.fg, stroke: THEME.bgDeep, 'stroke-width': rigaFontSize * 0.25,
      'paint-order': 'stroke', 'stroke-linejoin': 'round',
      'font-size': rigaFontSize + 'px',
      'font-weight': 'bold', 'pointer-events': 'none',
      transform: `rotate(${rotDeg}, ${lp.x}, ${lp.y})`
    });
    rlbl.textContent = midDeg <= 180 ? _RIGA_LABELS[rigaIdx] : _RIGA_LABELS_REV[rigaIdx];
    rigaLblG.appendChild(rlbl);
    vp.appendChild(rigaLblG);
  }

  // Ring 3 — Da-ni cell ring (R_RIGA → R_DANI): 72 cells, 5° each (6 per cakra wedge)
  // ADR-126: vertical split — inner half = D swara colour, outer half = N swara colour.
  // Each half rendered at full saturation; group opacity controls overall brightness.
  const daniFontSize = Math.max(6, minDim * 0.0092) * wheelScale;
  for (let n = 1; n <= 72; n++) {
    const startDeg = (n - 1) * 5, endDeg = n * 5;
    const daniIdx = (n - 1) % 6;
    const da = _PAIRS[daniIdx][0], ni = _PAIRS[daniIdx][1];
    const daniMid = (R_RIGA + R_DANI) / 2;
    // Group carries data-ring for light-up selectors
    const daniG = svgEl('g', {
      'data-ring': 'dani', 'data-mela': n, 'data-orig-opacity': 0.50, opacity: 0.50,
      'pointer-events': 'none',
    });
    const daniTitle = svgEl('title', {});
    daniTitle.textContent = `${_DANI_LABELS[daniIdx]} (D${da}N${ni}) — 12 melas (both hemispheres)`;
    daniG.appendChild(daniTitle);
    // Inner half: D swara colour
    daniG.appendChild(svgEl('path', {
      d: sectorPath(cx, cy, R_RIGA, daniMid, startDeg, endDeg),
      fill: THEME.swara['D' + da], stroke: THEME.labelOutline, 'stroke-width': 0.25,
      'pointer-events': 'none',
    }));
    // Outer half: N swara colour
    daniG.appendChild(svgEl('path', {
      d: sectorPath(cx, cy, daniMid, R_DANI, startDeg, endDeg),
      fill: THEME.swara['N' + ni], stroke: THEME.labelOutline, 'stroke-width': 0.25,
      'pointer-events': 'none',
    }));
    // Transparent hit target for pointer events
    const daniHit = svgEl('path', {
      d: sectorPath(cx, cy, R_RIGA, R_DANI, startDeg, endDeg),
      fill: 'transparent', stroke: 'none',
      'pointer-events': 'all', cursor: 'pointer', tabindex: '0',
    });
    daniHit.addEventListener('click', (e) => {
      e.stopPropagation();
      _closeWheelDetailPanel();
      const outerSwaraColor = THEME.swara['N' + ni];
      _lightUpMelas(window.melasForFacet('dani', daniIdx), outerSwaraColor);
      if (typeof applyBaniFilter === 'function') applyBaniFilter('dani', String(daniIdx));
      if (window.Radio) Radio.onWheelFacet('dani', daniIdx);
      _litMelaId = null;
    });
    daniG.appendChild(daniHit);
    vp.appendChild(daniG);
    // Da-ni labels always render — the mobile 5° cells are narrow, but hiding
    // them on small phones leaves the whole ring unlabelled.
    const midDeg = startDeg + 2.5;
    const lp = polar(cx, cy, (R_RIGA + R_DANI) / 2, midDeg);
    const rotDeg = midDeg <= 180 ? midDeg - 90 : midDeg + 90;
    // Sibling label group — same decoupling + halo as the ri-ga ring.
    const daniLblG = svgEl('g', {
      'data-ring': 'dani-label', 'data-mela': n, 'data-orig-opacity': 1,
      'pointer-events': 'none',
    });
    const dlbl = svgEl('text', {
      x: lp.x, y: lp.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
      fill: THEME.fg, stroke: THEME.bgDeep, 'stroke-width': daniFontSize * 0.25,
      'paint-order': 'stroke', 'stroke-linejoin': 'round',
      'font-size': daniFontSize + 'px',
      'font-weight': 'bold', 'pointer-events': 'none',
      transform: `rotate(${rotDeg}, ${lp.x}, ${lp.y})`
    });
    dlbl.textContent = midDeg <= 180 ? _DANI_LABELS[daniIdx] : _DANI_LABELS_REV[daniIdx];
    daniLblG.appendChild(dlbl);
    vp.appendChild(daniLblG);
  }

  // Vertical hemisphere dividing line (top \u2192 bottom through centre)
  vp.appendChild(svgEl('line', {
    x1: cx, y1: cy - R_MELA, x2: cx, y2: cy + R_MELA,
    stroke: THEME.fg, 'stroke-width': 1, opacity: 0.35, 'pointer-events': 'none'
  }));

  // ── ADR-123: Mela ring (R_DANI \u2192 R_MELA) \u2014 72 arc slots, 5\u00b0 each ────────────────
  // Two-pass rendering: all arc slots first, then all labels on top (labels in _labelLayer).
  const melaCirleGroups = [];
  for (let n = 1; n <= 72; n++) {
    const startDeg = (n - 1) * 5;
    const endDeg   = n * 5;
    const angleRad = melaAngles[n - 1];    // centre angle of this slot
    const pos      = polar(cx, cy, (R_DANI + R_MELA) / 2, startDeg + 2.5);  // visual centre
    const raga  = melaByNum[n];
    const cakra = Math.ceil(n / 6); // used for cakra name in tooltip

    const isLive = raga && melasWithMusic.has(raga.id);
    const origOpacity = isLive ? 0.90 : (raga ? 0.30 : 0.20);

    const g = svgEl('g', { class: 'mela-node', 'data-mela': n, 'data-id': raga ? raga.id : '' });

    // Arc sector — ADR-126: neutral bgDeep fill, borderStrong hairline; live/dim by opacity only
    const slotPath = svgEl('path', {
      d: sectorPath(cx, cy, R_DANI, R_MELA, startDeg, endDeg),
      fill: THEME.bgDeep,
      stroke: THEME.borderStrong,
      'stroke-width': 0.5,
      opacity: origOpacity,
      'data-mela': n,
      'data-orig-opacity': origOpacity
    });
    g.appendChild(slotPath);

    // Population should not paint inside the mela slot: the slot stays neutral
    // so the radio selection boundary keeps its contrast. Counts are drawn in
    // the outer mala layer after the labels (see _renderMalaLayer).
    const population = raga ? populationByMela[raga.id] : null;

    // Mela number inside the slot — ADR-126: THEME.fg (cream on neutral bgDeep)
    if (raga) {
      const numFontSize = Math.max(5.5, minDim * 0.0105) * wheelScale;
      const midDeg = startDeg + 2.5;
      const numPos = polar(cx, cy, (R_DANI + R_MELA) * 0.5, midDeg);
      const numRotDeg = midDeg <= 180 ? midDeg - 90 : midDeg + 90;
      const numLbl = svgEl('text', {
        x: numPos.x, y: numPos.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
        fill: THEME.fg, 'font-size': numFontSize + 'px', 'font-weight': 'bold',
        stroke: THEME.bgDeep, 'stroke-width': numFontSize * 0.25,
        'paint-order': 'stroke', 'stroke-linejoin': 'round',
        'pointer-events': 'none', opacity: isLive ? 1 : 0.5,
        transform: `rotate(${numRotDeg}, ${numPos.x}, ${numPos.y})`
      });
      numLbl.textContent = String(n);
      g.appendChild(numLbl);
    }

    // Transparent hit-target arc (slightly wider for touch accuracy)
    const hitPath = svgEl('path', {
      d: sectorPath(cx, cy, R_DANI, R_MELA + minDim * 0.03, startDeg, endDeg),
      fill: 'transparent', 'pointer-events': 'all', stroke: 'none'
    });
    g.appendChild(hitPath);

    if (raga) {
      g.addEventListener('mouseenter', () => {
        const lines = [raga.name,
          'Mela ' + n + ' \u00b7 Cakra ' + cakra + ' (' + (CAKRA_NAMES[cakra] || '') + ')'];
        if (population) {
          lines.push(population.total + ' library items');
          lines.push(population.janyas + ' janya raga' + (population.janyas === 1 ? '' : 's'));
          lines.push(population.compositions + ' composition' + (population.compositions === 1 ? '' : 's'));
          lines.push(population.recordings + ' recording' + (population.recordings === 1 ? '' : 's'));
          lines.push(population.lecdems + ' lecdem' + (population.lecdems === 1 ? '' : 's'));
        }
        if (raga.notes) {
          const am = raga.notes.match(/arohana[:\s]+([^;]+)/i);
          if (am) lines.push('\u2191 ' + am[1].trim());
          const vm = raga.notes.match(/avarohana[:\s]+([^;]+)/i);
          if (vm) lines.push('\u2193 ' + vm[1].trim());
        }
        showWheelTooltip(svg, pos.x, pos.y, lines);
      });
      g.addEventListener('mouseleave', hideWheelTooltip);
    }
    if (isLive) {
      g.style.cursor = 'pointer';
      g.addEventListener('click', (e) => {
        e.stopPropagation();
        if (_expandedMela === raga.id) {
          _collapseAll(vp, melaByNum);
        } else {
          _collapseAll(vp, melaByNum);
          // On mobile, dismiss the bani-flow panel before opening the box so
          // the rasika only sees one thing at a time (wheel tap -> box -> panel cascade).
          // Only for a genuine user tap: _triggerMelaExpand runs this same click
          // programmatically during a sync/refit (guarded by _wheelPreviewNoPanel),
          // and closing here would withdraw the very panel the sync just opened.
          if (window.matchMedia('(max-width: 768px)').matches &&
              typeof window.setPanelState === 'function' &&
              !window._wheelPreviewNoPanel) {
            window.setPanelState('IDLE');
          }
          // Option B: show mela\u2192janya\u2192comp in the detail panel instead of SVG fans
          _openWheelDetailPanel(raga);
          slotPath.setAttribute('stroke', THEME.accentSelect);
          slotPath.setAttribute('stroke-width', 2);
          _expandedMela = raga.id;
          if (typeof window.lightUpSpine === 'function') window.lightUpSpine(raga.id);
          // Dim all other mela arc slots so the selected one stands out
          vp.querySelectorAll('.mela-node path[data-mela]').forEach(c => {
            const melaG = c.closest('.mela-node');
            const nodeId = melaG ? melaG.getAttribute('data-id') : '';
            if (nodeId !== raga.id) {
              c.setAttribute('opacity', '0.10');
            }
          });
          // Dim all other mela labels
          if (_labelLayer) {
            _labelLayer.querySelectorAll('.mela-label').forEach(lbl => {
              if (lbl.getAttribute('data-id') !== raga.id) {
                lbl.setAttribute('opacity', '0.12');
              }
            });
          }
          // Silently load bani-flow data (no panel pop-open).
          // Guard: prevent syncRagaWheelToFilter from redrawing the wheel.
          window._wheelSyncInProgress = true;
          if (!window._wheelPreviewNoPanel && typeof applyBaniFilter === 'function') {
            applyBaniFilter('raga', raga.id);
          }
          window._wheelSyncInProgress = false;
          // ADR-206 D3: a user tap on a mela slot (also the nav hub's re-click)
          // tunes the station; programmatic expands are ignored inside Radio.
          if (window.Radio) Radio.onWheelFacet('mela', n);
        }
      });
      g.addEventListener('dblclick', (e) => {
        e.stopPropagation();
        if (_dragMoved) return;
        if (typeof openMetaInspector === 'function') openMetaInspector('mela', raga);
      });
    }
    vp.appendChild(g);
    melaCirleGroups.push({ n, angleRad, raga });
  }

  // Pass 2: mela name labels in the module-level _labelLayer (always topmost)
  _labelLayer = svgEl('g', { id: 'wheel-label-layer', 'pointer-events': 'none' });
  melaCirleGroups.forEach(({ n, angleRad, raga }) => {
    const angleDeg = angleRad * 180 / Math.PI;
    // Anchor inner edge of chip at R_MELA + MELA_LABEL_GAP (thin parametric band).
    // _labelWithBg centres the chip at its anchor point; shifting by +tw/2 radially puts the
    // inner edge at exactly (R_MELA + MELA_LABEL_GAP). _PAD_X/_GLYPH must match _labelWithBg.
    const _PAD_X = 3, _GLYPH = '\u25c8\u00a0'; // raga chip glyph (2 chars)
    const _dispText = _GLYPH + (raga ? raga.name : String(n));
    const _tw = _dispText.length * melaFontSize * 0.55 + _PAD_X * 2;
    const lp = polarRad(cx, cy, R_MELA + MELA_LABEL_GAP + _tw / 2, angleRad);
    // ADR-140: store the outer-tip radius of each mela chip so _positionWdpAtMela
    // can anchor the WDP just past the chip head (clear of the mela label).
    if (!RagaWheel._geometry.rMelaHead) RagaWheel._geometry.rMelaHead = {};
    RagaWheel._geometry.rMelaHead[n] = R_MELA + MELA_LABEL_GAP + _tw;
    const normAngle = ((angleDeg % 360) + 360) % 360;
    let melaRotDeg, anchor;
    if (Math.abs(normAngle - 0) < 1e-6)        { melaRotDeg = -90;           anchor = 'middle'; }
    else if (Math.abs(normAngle - 180) < 1e-6) { melaRotDeg = 90;            anchor = 'middle'; }
    else if (normAngle < 180)   { melaRotDeg = angleDeg - 90; anchor = 'start';  }
    else                        { melaRotDeg = angleDeg + 90; anchor = 'end';    }
    const isLiveLbl = raga && melasWithMusic.has(raga.id);
    // Non-live: dim to 0.28 AND desaturate so the bright chip border colour doesn't
    // compensate perceptually for the low opacity (ADR-124: "no contributions" signal).
    const melaLblOpacity = isLiveLbl ? 1 : 0.28;
    const lbl = _labelWithBg(_labelLayer, raga ? raga.name : String(n), lp.x, lp.y, melaFontSize, {
      'font-size': melaFontSize + 'px',
      class: 'mela-label',
      'data-orig-opacity': melaLblOpacity,
      'data-id': raga ? raga.id : '',
      wrapOpacity: melaLblOpacity,
      rotate: `${melaRotDeg}, ${lp.x}, ${lp.y}`,
      chipVariant: 'raga'
    }, isLiveLbl ? (e) => {
      const melaG = vp.querySelector(`.mela-node[data-id="${CSS.escape(raga.id)}"]`);
      if (melaG) melaG.dispatchEvent(new MouseEvent('click', {
        bubbles: true, cancelable: true, clientX: e.clientX, clientY: e.clientY
      }));
    } : null);
    // Desaturate non-live chip so the coloured border/text doesn't read as "active"
    if (!isLiveLbl) {
      const wrapG = lbl.parentElement;
      if (wrapG) wrapG.style.filter = 'grayscale(1)';
    }
  });
  // Population mala (sketch D): bead orbits live in the outer garland, under
  // the radio layers and labels, leaving the mela slots dark for the flow.
  _renderMalaLayer(vp, cx, cy, minDim, melaCirleGroups, populationByMela);
  // ADR-206 D9/D14: the dial scale, needle and selection flow sit under the labels.
  window.renderRadioDial();
  window.updateRadioNeedle(true);
  window.renderRadioWheelFlow();
  window.renderRadioWheelBoxFlow();
  if (window.Radio) Radio.relightWheel();
  vp.appendChild(_labelLayer);
};

// ── ADR-206 D9: the wheel as a tuning dial ───────────────────────────────────
// Both layers are a function of state (radio station, current queue item), not
// of the draw: every drawRagaWheel / refit re-runs them, and radio.js re-runs
// them on every station or queue change. They live in the viewport (so they pan
// and zoom with the wheel), above the mela ring and below _labelLayer.
let _needleAngle = null;   // cumulative degrees, so the needle takes the short way round

function _radioLayer(id) {
  const vp = document.getElementById('wheel-viewport');
  if (!vp) return null;
  let g = vp.querySelector('#' + id);
  if (g) return g;
  g = svgEl('g', { id, 'pointer-events': 'none' });
  if (_labelLayer && _labelLayer.parentNode === vp) vp.insertBefore(g, _labelLayer);
  else vp.appendChild(g);
  return g;
}

// Dial scale (radio on): a 2px accent arc just outside the mela ring for every
// mela in the station, and a radial tick per mela whose length is
// log(1 + tracks in pool) / log(1 + max). A mela with nothing in the pool is
// drawn in the border colour.
window.renderRadioDial = function() {
  const old = document.querySelector('#wheel-viewport #radio-dial');
  if (old) old.remove();
  const geo = RagaWheel._geometry;
  const data = window.Radio ? Radio.dialData() : null;
  if (!data || !geo.rMela) return;
  const g = _radioLayer('radio-dial');
  if (!g) return;
  const unit = geo.rMela * 0.0075;
  const r0 = geo.rMela + unit * 0.5, r1 = r0 + unit * 2;
  const maxTick = geo.rMela * 0.06;
  data.melas.forEach(m => {
    const count = data.counts[m] || 0;
    const color = count ? THEME.accent : THEME.border;
    const a0 = (m - 1) * 5 + 0.4, a1 = m * 5 - 0.4;
    g.appendChild(svgEl('path', { d: sectorPath(geo.cx, geo.cy, r0, r1, a0, a1), fill: color }));
    if (!count) return;
    const len = data.max ? Math.log(1 + count) / Math.log(1 + data.max) * maxTick : 0;
    const a = polar(geo.cx, geo.cy, r1, a0 + 1), b = polar(geo.cx, geo.cy, r1 + len, a0 + 1);
    g.appendChild(svgEl('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y,
      stroke: color, 'stroke-width': unit * 0.6, 'stroke-linecap': 'round' }));
  });
};

// Selection boundary flow (ADR-206 D14): marching dashes around the selected
// mela region — or both rims of the whole wheel when the station has no facets.
// A function of Radio state, rebuilt on every draw and on every station change;
// no-op with radio off. Runs inside the wheel viewport so it pans/zooms with it.
window.renderRadioWheelFlow = function() {
  const old = document.querySelector('#wheel-viewport #radio-flow');
  if (old) old.remove();
  if (!window.Radio || !Radio.on) return;
  if (typeof currentView !== 'undefined' && currentView !== 'raga') return;
  const geo = RagaWheel._geometry;
  if (!geo || !geo.rMela || !geo.rDani) return;
  if (!document.getElementById('wheel-viewport')) return;
  if (typeof Radio.melaRuns !== 'function') return;
  const g = _radioLayer('radio-flow');
  if (!g) return;
  const runs = Radio.melaRuns(Radio.facetMelas());
  if (!runs.length) return;
  const r1 = geo.rDani;
  const r2 = geo.rMela + Math.max(1, geo.rMela * 0.006);
  const shapes = [];
  runs.forEach(({ a0, a1 }) => {
    if ((a1 - a0) >= 359.999) {
      shapes.push({ tag: 'circle', attrs: { cx: geo.cx, cy: geo.cy, r: r2 } });
      shapes.push({ tag: 'circle', attrs: { cx: geo.cx, cy: geo.cy, r: r1 } });
    } else {
      shapes.push({ tag: 'path', attrs: { d: sectorPath(geo.cx, geo.cy, r1, r2, a0, a1) } });
    }
  });
  const dashW = 1.8;
  const casingW = dashW + 2.4;
  shapes.forEach(shape => {
    // Dark casing under the marching dash keeps the wire readable over the
    // swara bands, slot borders and outer bead garland (tightened, no glow).
    g.appendChild(svgEl(shape.tag, Object.assign({}, shape.attrs, {
      fill: 'none', stroke: THEME.bgDeep, 'stroke-width': casingW, opacity: 0.95,
      'pointer-events': 'none'
    })));
    g.appendChild(svgEl(shape.tag, Object.assign({}, shape.attrs, {
      fill: 'none', stroke: THEME.accentSelect, 'stroke-width': dashW, opacity: 0.95,
      'stroke-linecap': 'round', class: 'radio-flow-dash', 'pointer-events': 'none'
    })));
  });
};

// Selection boundary around the WDP chain (ADR-206 D14): the ring flow traces
// the mela runs; this extends the same marching wire onto the live selection
// that actually feeds the filter — the mela card, or the selected raga chip +
// composition card, or the active composition row + recordings card. Rebuilt
// from the live HTML rects on every chain change, scroll and pan/zoom frame.
// Radio off / graph view / no mela-ragacomp facet clears the layer.
function _refreshRadioWheelBoxFlow() {
  if (typeof window.renderRadioWheelBoxFlow === 'function') window.renderRadioWheelBoxFlow();
}
window.renderRadioWheelBoxFlow = function() {
  const svg = document.getElementById('wheel-radio-flow');
  if (!svg) return;
  const wheelView = typeof currentView !== 'undefined' && currentView === 'raga';
  if (!window.Radio || !Radio.on || !wheelView) {
    svg.replaceChildren();
    svg.style.display = 'none';
    return;
  }
  const detail = document.getElementById('wheel-detail-panel');
  const comp   = document.getElementById('wheel-comp-panel');
  const rec    = document.getElementById('wheel-rec-panel');
  const activeRow = (comp && comp.classList.contains('wdp-open'))
    ? comp.querySelector('.wdp-comp-row.wdp-active') : null;
  const chip = detail ? detail.querySelector('.wdp-chip.wdp-raga.wdp-selected') : null;
  const keys = Radio.wheelBoxScope ? Radio.wheelBoxScope({
    detailOpen: !!(detail && detail.classList.contains('wdp-open')),
    compOpen: !!(comp && comp.classList.contains('wdp-open')),
    recOpen: !!(rec && rec.classList.contains('wdp-open')),
    chipSelected: !!chip,
    activeRow: !!activeRow
  }) : [];
  if (!keys.length) {
    svg.replaceChildren();
    svg.style.display = 'none';
    return;
  }
  const els = {
    'detail-panel': detail,
    'comp-panel': comp,
    'rec-panel': rec,
    'raga-chip': chip,
    'comp-row': activeRow
  };
  svg.style.display = '';
  const or = svg.getBoundingClientRect();
  svg.replaceChildren();
  let drawn = 0;
  keys.forEach(key => {
    const el = els[key];
    if (!el) return;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return;
    const isPanel = key.indexOf('panel') >= 0;
    // Chips/rows scroll inside a .wdp-body; clip their rect to the visible
    // scroller so the wire never floats outside the card when they scroll away.
    let left = r.left, top = r.top, right = r.right, bottom = r.bottom;
    if (!isPanel) {
      const scroller = el.closest('.wdp-body');
      if (scroller) {
        const sr = scroller.getBoundingClientRect();
        left = Math.max(left, sr.left); top = Math.max(top, sr.top);
        right = Math.min(right, sr.right); bottom = Math.min(bottom, sr.bottom);
        if (right - left <= 4 || bottom - top <= 4) return;
      }
    }
    const pad = isPanel ? 4 : 3;
    const rad = isPanel ? 12 : 7;
    const attrs = {
      x: (left - or.left - pad).toFixed(2),
      y: (top - or.top - pad).toFixed(2),
      width: (right - left + pad * 2).toFixed(2),
      height: (bottom - top + pad * 2).toFixed(2),
      rx: rad, ry: rad, fill: 'none', 'pointer-events': 'none'
    };
    svg.appendChild(svgEl('rect', Object.assign({}, attrs, {
      stroke: THEME.bgDeep, 'stroke-width': 4.2, opacity: 0.95
    })));
    svg.appendChild(svgEl('rect', Object.assign({}, attrs, {
      stroke: THEME.accentSelect, 'stroke-width': 1.8, opacity: 0.95,
      'stroke-linecap': 'round', class: 'radio-flow-dash'
    })));
    drawn++;
  });
  svg.style.display = drawn ? '' : 'none';
};

// Needle: points at the mela of the current queue item, radio on or off — it
// answers "what am I hearing?" spatially. Dims while paused/stopped; hidden when
// the queue is empty or the item has no mela. `immediate` skips the glide.
window.updateRadioNeedle = function(immediate) {
  const geo = RagaWheel._geometry;
  const state = window.Radio ? Radio.needleState() : null;
  let g = document.querySelector('#wheel-viewport #radio-needle');
  if (!geo.rMela || !geo.rHub) return;
  if (!state) { if (g) g.style.display = 'none'; return; }
  let fresh = false;
  if (!g) {
    fresh = true;
    g = _radioLayer('radio-needle');
    if (!g) return;
    const unit = geo.rMela * 0.0075;
    const tip = geo.rMela + unit * 5;
    const arm = svgEl('g', { class: 'radio-needle-arm' });
    const top = polar(geo.cx, geo.cy, geo.rHub, 0), end = polar(geo.cx, geo.cy, tip, 0);
    arm.appendChild(svgEl('line', { x1: top.x, y1: top.y, x2: end.x, y2: end.y,
      stroke: THEME.accentSub, 'stroke-width': unit * 0.5 }));
    const w = unit * 1.6;
    arm.appendChild(svgEl('path', {
      d: `M${end.x},${end.y} L${end.x - w},${end.y + w * 2.2} L${end.x + w},${end.y + w * 2.2} Z`,
      fill: THEME.accentSub }));
    g.appendChild(svgEl('path', { class: 'radio-current-slot', fill: 'none',
      stroke: THEME.accentSub, 'stroke-width': unit * 1.2 }));
    g.appendChild(arm);
    _needleAngle = null;
  }
  g.style.display = '';
  g.style.opacity = state.playing ? '1' : '0.45';
  const slot = g.querySelector('.radio-current-slot');
  slot.setAttribute('d', sectorPath(geo.cx, geo.cy, geo.rDani, geo.rMela,
    (state.mela - 1) * 5, state.mela * 5));
  const target = (state.mela - 1) * 5 + 2.5;
  if (_needleAngle === null) _needleAngle = target;
  else _needleAngle += ((target - _needleAngle + 540) % 360) - 180;
  const arm = g.querySelector('.radio-needle-arm');
  const still = immediate || fresh ||
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  arm.style.transformOrigin = geo.cx + 'px ' + geo.cy + 'px';
  arm.style.transition = still ? 'none' : 'transform 0.9s ease';
  arm.style.transform = 'rotate(' + _needleAngle + 'deg)';
};

// vp = viewport <g> for pan/zoom; svg = root SVG for tooltip sizing
function _collapseAll(vp, melaByNum) {
  _closeWheelDetailPanel();
  vp.querySelectorAll('.janya-group, .comp-group, .musc-group').forEach(g => g.remove());
  // Also clear satellite labels from the shared label layer
  if (_labelLayer) {
    _labelLayer.querySelectorAll('.sat-label').forEach(el => el.remove());
  }
  vp.querySelectorAll('.mela-node path[data-mela]').forEach(c => {
    const n = parseInt(c.getAttribute('data-mela'));
    const raga = melaByNum[n];
    c.setAttribute('stroke', raga ? THEME.fg : THEME.edgeLine);
    c.setAttribute('stroke-width', raga ? 0.75 : 0.5);
    // Restore original opacity (Bug fix: mela nodes stayed dimmed after comp collapse)
    const orig = c.getAttribute('data-orig-opacity');
    if (orig) c.setAttribute('opacity', orig);
  });
  // Restore mela label opacity
  if (_labelLayer) {
    _labelLayer.querySelectorAll('.mela-label').forEach(lbl => {
      const orig = lbl.getAttribute('data-orig-opacity');
      if (orig) lbl.setAttribute('opacity', orig);
      lbl.style.filter = parseFloat(orig) < 1 ? 'grayscale(1)' : '';
    });
  }
  vp.querySelectorAll('.janya-node circle').forEach(c => c.setAttribute('opacity', '0.75'));
  _clearWheelLightUp();
  _expandedMela = null; _expandedJanya = null; _expandedComp = null;
  hideWheelTooltip();
}

function _expandMela(vp, svg, raga, melaAngle, cx, cy,
    R_MELA, R_JANYA, R_COMP, R_MUSC,
    NR_MELA, NR_JANYA, NR_COMP, NR_MUSC,
    janyasByMela, compsByRaga, rtpByRaga, melaColor, minDim) {
  const janyas = janyasByMela[raga.id] || [];
  const melaPos = polarRad(cx, cy, R_MELA, melaAngle);
  const g = svgEl('g', { class: 'janya-group', 'data-parent': raga.id });

  // Always show the mela's own music (compositions + performances) directly at R_COMP.
  // compsByRaga already includes all three sources (compositions, recordings, youtube).
  const melaDirect = (compsByRaga[raga.id] || []).length;

  if (janyas.length === 0 && melaDirect === 0) {
    // Nothing to show at all
    const lp = polarRad(cx, cy, R_JANYA, melaAngle);
    const t = svgEl('text', {
      x: lp.x, y: lp.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
      fill: THEME.borderStrong, 'font-size': '11px', 'pointer-events': 'none'
    });
    t.textContent = 'no janyas or compositions';
    g.appendChild(t);
    vp.appendChild(g);
    return;
  }

  // Draw janya satellites (if any)
  if (janyas.length > 0) {
    // ADR-093: solve fan geometry using actual chip widths for tangential arc spacing.
    // maxSpread=0.9π is a wide ceiling so spreadAtBaseline drives layout for typical
    // node counts (radius stays at rBaseline); only degenerate large fans inflate it.
    const jFontSize = Math.max(10, minDim * 0.020);
    const jMaxChars = janyas.reduce((m, j) => Math.max(m, (j.name || '').length), 1);
    const janyaLayout = solveRingLayout({
      n: janyas.length,
      fontSize: jFontSize,
      maxLabelChars: jMaxChars,
      k: _readChipSpacingK(),
      openFan: {
        anchorAngle: melaAngle,
        maxSpread: Math.PI * 0.9,
        rBaseline: R_JANYA
      }
    });
    janyas.forEach((janya, i) => {
      const jAngle = janyaLayout.angles[i];
      const jPos = polarRad(cx, cy, janyaLayout.radius, jAngle);

      const janyaConnLine = svgEl('line', {
        x1: melaPos.x, y1: melaPos.y, x2: jPos.x, y2: jPos.y,
        stroke: melaColor, 'stroke-width': 1, opacity: 0.5, 'pointer-events': 'none'
      });
      g.appendChild(janyaConnLine);

      const jCircle = svgEl('circle', {
        cx: jPos.x, cy: jPos.y, r: NR_JANYA,
        fill: melaColor, opacity: 0.75, stroke: THEME.fg, 'stroke-width': 1, cursor: 'pointer'
      });
      const jg = svgEl('g', { class: 'janya-node', 'data-id': janya.id });
      jg.style.cursor = 'pointer';
      jg._connLine = janyaConnLine;  // stash for retrieval by comp click handler
      jg.appendChild(jCircle);
      // Invisible hit-target circle for touch accuracy (ADR-035 §7)
      jg.appendChild(svgEl('circle', {
        cx: jPos.x, cy: jPos.y, r: NR_JANYA + 8,
        fill: 'transparent', 'pointer-events': 'all', stroke: 'none'
      }));

      jg.addEventListener('mouseenter', () => {
        const lines = [janya.name, 'Janya of ' + raga.name];
        if (janya.notes) lines.push(janya.notes.slice(0, 60) + (janya.notes.length > 60 ? '\u2026' : ''));
        showWheelTooltip(svg, jPos.x, jPos.y, lines);
      });
      jg.addEventListener('mouseleave', hideWheelTooltip);
      jg.addEventListener('click', (e) => {
        e.stopPropagation();
        vp.querySelectorAll('.comp-group, .musc-group').forEach(el => el.remove());
        // Remove comp and musician labels only — preserve janya labels (.sat-label-janya)
        if (_labelLayer) _labelLayer.querySelectorAll('.sat-label:not(.sat-label-janya)').forEach(el => el.remove());
        vp.querySelectorAll('.janya-node circle').forEach(c => {
          c.setAttribute('stroke', THEME.fg); c.setAttribute('stroke-width', 1);
          c.setAttribute('opacity', '0.35');   // dim all janyas first
        });
        // Dim all janya connector lines
        vp.querySelectorAll('.janya-group line').forEach(l => {
          l.setAttribute('opacity', '0.1');
        });
        // Dim all janya labels
        if (_labelLayer) {
          _labelLayer.querySelectorAll('.sat-label-janya').forEach(el => {
            el.setAttribute('opacity', '0.2');
          });
        }
        if (_expandedJanya === janya.id) {
          // un-dim all on collapse
          vp.querySelectorAll('.janya-node circle').forEach(c => c.setAttribute('opacity', '0.75'));
          vp.querySelectorAll('.janya-group line').forEach(l => l.setAttribute('opacity', '0.5'));
          if (_labelLayer) {
            _labelLayer.querySelectorAll('.sat-label-janya').forEach(el => {
              el.setAttribute('opacity', '1');
            });
          }
          _expandedJanya = null;
          return;
        }
        jCircle.setAttribute('stroke', THEME.accentSelect);
        jCircle.setAttribute('stroke-width', 2.5);
        jCircle.setAttribute('opacity', '0.75');   // restore selected janya to full opacity
        // Restore selected janya's connector line and labels
        if (jg._connLine) jg._connLine.setAttribute('opacity', '0.5');
        if (_labelLayer) {
          _labelLayer.querySelectorAll('.sat-label-janya').forEach(el => {
            if (el.getAttribute('data-janya-id') === janya.id) {
              el.setAttribute('opacity', '1');
            }
          });
        }
        _expandedJanya = janya.id;
        _expandedComp = null;
        _expandComps(vp, svg, janya, jAngle, jPos, cx, cy,
          R_COMP, R_MUSC, NR_JANYA, NR_COMP, NR_MUSC,
          compsByRaga, rtpByRaga, melaColor, minDim);
        // Silently load bani-flow data (no panel pop-open).
        // Guard: prevent syncRagaWheelToFilter from redrawing the wheel.
        window._wheelSyncInProgress = true;
        if (!window._wheelPreviewNoPanel && typeof applyBaniFilter === 'function') {
          applyBaniFilter('raga', janya.id);
        }
        window._wheelSyncInProgress = false;
      });
      jg.addEventListener('dblclick', (e) => {
        e.stopPropagation();
        if (_dragMoved) return;
        if (typeof openMetaInspector === 'function') openMetaInspector('janya', janya);
      });
      // Janya label goes into _labelLayer so it is always on top.
      // Passing a clickHandler makes the pill a pointer target — improves touch accuracy.
      if (_labelLayer) {
        _labelWithBg(_labelLayer, janya.name, jPos.x, jPos.y, jFontSize, {
          fill: THEME.fgSub, 'font-size': jFontSize + 'px',
          class: 'sat-label sat-label-janya', 'data-janya-id': janya.id,
          chipVariant: 'raga'
        }, (e) => {
          jg.dispatchEvent(new MouseEvent('click', {
            bubbles: true, cancelable: true, clientX: e.clientX, clientY: e.clientY
          }));
        });
      }
      g.appendChild(jg);
    });
  }

  vp.appendChild(g);
  _bringLabelsToFront(vp);

  // Fix 8: also show the mela's own compositions/RTPs directly (no janya intermediary).
  if (melaDirect > 0) {
    _expandComps(vp, svg, raga, melaAngle, melaPos, cx, cy,
      R_COMP, R_MUSC, NR_MELA, NR_COMP, NR_MUSC,
      compsByRaga, rtpByRaga, melaColor, minDim, /*isMelaDirect=*/true);
  }
}

// _expandComps: show all music tagged to this raga — compositions, structured
// recording performances, and youtube-only entries (Sources 1–3 from compsByRaga).
// isMelaDirect: true when called for a mela's own compositions (no janya intermediary).
function _expandComps(vp, svg, janya, jAngle, jPos, cx, cy,
    R_COMP, R_MUSC, NR_JANYA, NR_COMP, NR_MUSC,
    compsByRaga, rtpByRaga, parentColor, minDim, isMelaDirect) {
  // compsByRaga already contains all three sources; rtpByRaga is kept for
  // the tooltip badge only — no need to merge again here.
  const items = compsByRaga[janya.id] || [];

  const g = svgEl('g', { class: 'comp-group', 'data-parent': janya.id });

  if (items.length === 0) {
    const lp = polarRad(cx, cy, R_COMP, jAngle);
    const t = svgEl('text', {
      x: lp.x, y: lp.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
      fill: THEME.borderStrong, 'font-size': '11px', 'pointer-events': 'none'
    });
    t.textContent = 'no compositions';
    g.appendChild(t);
    vp.appendChild(g);
    return;
  }

  // ADR-093: composition fan — actual chip widths for tangential spacing, wide ceiling.
  const cFontSize = Math.max(9, minDim * 0.018);
  const cMaxChars = items.reduce((m, item) => Math.max(m, (item.title || '').length), 1);
  const compLayout = solveRingLayout({
    n: items.length,
    fontSize: cFontSize,
    maxLabelChars: cMaxChars,
    k: _readChipSpacingK(),
    openFan: {
      anchorAngle: jAngle,
      maxSpread: Math.PI * 0.9,
      rBaseline: R_COMP
    }
  });
  items.forEach((item, i) => {
    const cAngle = compLayout.angles[i];
    const cPos = polarRad(cx, cy, compLayout.radius, cAngle);

    const connLine = svgEl('line', {
      x1: jPos.x, y1: jPos.y, x2: cPos.x, y2: cPos.y,
      stroke: parentColor, 'stroke-width': 1, opacity: 0.4, 'pointer-events': 'none'
    });
    g.appendChild(connLine);

    // RTP nodes are diamond-shaped (rotated square) in a distinct colour
    const isRtp = item._isRtp;
    const cCircle = svgEl('circle', {
      cx: cPos.x, cy: cPos.y, r: NR_COMP,
      fill: isRtp ? THEME.nodeHasTracks : THEME.accent,
      opacity: 0.85, stroke: THEME.fg, 'stroke-width': 1, cursor: 'pointer'
    });
    const cg = svgEl('g', { class: 'comp-node', 'data-id': item.id || '' });
    cg.appendChild(cCircle);
    // Label goes into _labelLayer so it is always rendered on top of all circles.
    // Passing a clickHandler makes the pill a pointer target — improves touch accuracy.
    if (_labelLayer) {
      _labelWithBg(_labelLayer, item.title || '', cPos.x, cPos.y, cFontSize, {
        fill: THEME.fgSub, 'font-size': cFontSize + 'px',
        class: 'sat-label sat-label-comp', 'data-comp-id': item.id || '',
        chipVariant: 'comp'
      }, (e) => {
        cg.dispatchEvent(new MouseEvent('click', {
          bubbles: true, cancelable: true, clientX: e.clientX, clientY: e.clientY
        }));
      });
    }

    cg.addEventListener('mouseenter', () => {
      // For _isPerf items, show the full label as the tooltip header if available
      const lines = [(item._isPerf && item._fullLabel) ? item._fullLabel : (item.title || '')];
      if (isRtp) {
        lines.push('Ragam-Tanam-Pallavi');
        if (item.concert) lines.push('Concert: ' + item.concert);
        if (item.date) lines.push(item.date);
      } else if (item._isPerf) {
        // Structured recording performance or youtube-only entry
        if (item.concert) lines.push('Concert: ' + item.concert);
        if (item.date) lines.push(item.date);
        if (item.year) lines.push(String(item.year));
        if (item._ytVid) lines.push('YouTube recording');
        if (item.performers && item.performers.length) {
          lines.push(item.performers.map(p => p.musician_id || p).join(', '));
        }
      } else {
        if (item.composer_id) {
          const composer = composers.find(c => c.id === item.composer_id);
          if (composer) lines.push('Composer: ' + composer.name);
        }
        if (item.tala) lines.push('Tala: ' + item.tala);
      }
      showWheelTooltip(svg, cPos.x, cPos.y, lines);
    });
    cg.addEventListener('mouseleave', hideWheelTooltip);
    cg.addEventListener('dblclick', (e) => {
      e.stopPropagation();
      if (_dragMoved) return;
      if (typeof openMetaInspector === 'function') openMetaInspector('composition', item);
    });
    cg.addEventListener('click', (e) => {
      e.stopPropagation();
      vp.querySelectorAll('.musc-group').forEach(el => el.remove());
      if (_labelLayer) _labelLayer.querySelectorAll('.sat-label-musc').forEach(el => el.remove());
      vp.querySelectorAll('.comp-node circle').forEach(c => {
        c.setAttribute('stroke', THEME.fg); c.setAttribute('stroke-width', 1);
        c.setAttribute('opacity', '0.35');   // dim all comp nodes first
      });
      // Dim all connector lines (mela→janya and janya→comp)
      vp.querySelectorAll('.janya-group line, .comp-group line').forEach(l => {
        l.setAttribute('opacity', '0.08');
      });
      if (_expandedComp === item.id) {
        if (window._wheelPreviewNoPanel) {
          return;
        }
        // Second click on already-selected comp → open the bani-flow panel.
        if (typeof hideClickNudge === 'function') hideClickNudge();
        window._wheelSyncInProgress    = true;
        window._wheelOriginatedTrigger = true;
        if (!item._isPerf) {
          triggerBaniSearch('comp', item.id);
        } else if (item._recording_id && item._perf_index != null) {
          triggerBaniSearch('perf', item._recording_id + '::' + item._perf_index);
        } else if (item._ytVid) {
          triggerBaniSearch('yt', item._ytVid + '::' + (item.raga_id || janya.id));
        } else {
          triggerBaniSearch('raga', item.raga_id || janya.id);
        }
        window._wheelSyncInProgress    = false;
        window._wheelOriginatedTrigger = false;
        return;
      }
      // Dim all mela nodes except the currently expanded one so the path lights up
      vp.querySelectorAll('.mela-node circle[data-mela]').forEach(c => {
        const melaId = c.closest('.mela-node') && c.closest('.mela-node').getAttribute('data-id');
        c.setAttribute('opacity', melaId === _expandedMela ? '1' : '0.2');
      });
      // Dim all janya nodes except the parent of this comp (janya.id).
      // For mela-direct comps, janya IS the mela — dim all janya nodes.
      let parentJanyaConnLine = null;
      vp.querySelectorAll('.janya-node').forEach(jn => {
        const jid = jn.getAttribute('data-id');
        const jCircle = jn.querySelector('circle');
        if (jid === janya.id) {
          if (jCircle) jCircle.setAttribute('opacity', '0.75');
          parentJanyaConnLine = jn._connLine || null;
        } else {
          if (jCircle) jCircle.setAttribute('opacity', '0.15');
        }
      });
      // Dim non-parent janya labels; keep parent janya label visible
      if (_labelLayer) {
        _labelLayer.querySelectorAll('.sat-label-janya').forEach(el => {
          el.setAttribute('opacity', el.getAttribute('data-janya-id') === janya.id ? '1' : '0.12');
        });
      }
      // Restore the mela→janya connector line for the parent janya
      if (parentJanyaConnLine) parentJanyaConnLine.setAttribute('opacity', '0.5');
      // Dim all comp labels, then restore the selected one
      if (_labelLayer) {
        _labelLayer.querySelectorAll('.sat-label-comp').forEach(el => {
          el.setAttribute('opacity', '0.15');
        });
        _labelLayer.querySelectorAll('.sat-label-comp[data-comp-id="' + CSS.escape(item.id || '') + '"]').forEach(el => {
          el.setAttribute('opacity', '1');
        });
      }
      cCircle.setAttribute('stroke', THEME.accentSelect);
      cCircle.setAttribute('stroke-width', 2.5);
      cCircle.setAttribute('opacity', '0.85');   // restore selected comp to full opacity
      connLine.setAttribute('opacity', '0.8');   // highlight the line leading to this comp
      _expandedComp = item.id;
      if (!window._wheelPreviewNoPanel && typeof showClickNudge === 'function') {
        showClickNudge('tap again \u00B7 open bani flow');
      }
      // Silently load bani-flow data (no panel pop-open on first click).
      // Guard: prevent syncRagaWheelToFilter from redrawing the wheel.
      window._wheelSyncInProgress = true;
      if (!window._wheelPreviewNoPanel && typeof applyBaniFilter === 'function') {
        // Resolve the filter type/id for this comp item
        if (!item._isPerf) {
          applyBaniFilter('comp', item.id);
        } else if (item._recording_id && item._perf_index != null) {
          applyBaniFilter('perf', item._recording_id + '::' + item._perf_index);
        } else if (item._ytVid) {
          applyBaniFilter('yt', item._ytVid + '::' + (item.raga_id || janya.id));
        } else {
          applyBaniFilter('raga', item.raga_id || janya.id);
        }
      }
      window._wheelSyncInProgress = false;
    });
    g.appendChild(cg);
  });
  vp.appendChild(g);
  _bringLabelsToFront(vp);
}

function _expandMusicians(vp, svg, comp, cAngle, cPos, cx, cyCY,
    R_MUSC, NR_COMP, NR_MUSC, parentColor, minDim, fallbackRagaId) {
  // For canonical compositions: look up by composition id.
  // For synthetic perf/youtube items (_isPerf): look up by raga id via ragaToNodes,
  // or use the performers[] array embedded in the item itself.
  let muscIds;
  if (!comp._isPerf) {
    muscIds = compositionToNodes[comp.id] || [];
  } else {
    const ragaId = comp.raga_id || fallbackRagaId;
    // Start from ragaToNodes (covers both youtube and recording sources)
    const fromRaga = ragaToNodes[ragaId] || [];
    // Also include any performers[] embedded directly in the item
    const fromPerf = (comp.performers || [])
      .map(p => p.musician_id || p)
      .filter(Boolean);
    // Merge, deduplicate
    const seen = new Set(fromRaga);
    muscIds = [...fromRaga];
    fromPerf.forEach(mid => { if (!seen.has(mid)) { seen.add(mid); muscIds.push(mid); } });
    // If item has a single _nodeId (youtube source), include it too
    if (comp._nodeId && !seen.has(comp._nodeId)) muscIds.push(comp._nodeId);
  }
  const g = svgEl('g', { class: 'musc-group', 'data-parent': comp.id });

  if (muscIds.length === 0) {
    const lp = polar(cx, cyCY, R_MUSC, cAngle);
    const t = svgEl('text', {
      x: lp.x, y: lp.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle',
      fill: THEME.borderStrong, 'font-size': '11px', 'pointer-events': 'none'
    });
    t.textContent = 'no musicians';
    g.appendChild(t);
    vp.appendChild(g);
    return;
  }

  const SPREAD = Math.min(35, muscIds.length * 6);
  muscIds.forEach((mid, i) => {
    const offset = muscIds.length === 1 ? 0 : -SPREAD / 2 + (SPREAD / (muscIds.length - 1)) * i;
    const mAngle = cAngle + offset;
    const mPos = polar(cx, cyCY, R_MUSC, mAngle);
    const node = cy.getElementById(mid);
    const mData = node && node.length ? node.data() : {};
    const mName = mData.label || mid;

    g.appendChild(svgEl('line', {
      x1: cPos.x, y1: cPos.y, x2: mPos.x, y2: mPos.y,
      stroke: parentColor, 'stroke-width': 1, opacity: 0.35, 'pointer-events': 'none'
    }));

    const mCircle = svgEl('circle', {
      cx: mPos.x, cy: mPos.y, r: NR_MUSC,
      fill: mData.color || THEME.accentMatch, opacity: 0.85,
      stroke: THEME.fg, 'stroke-width': 1, cursor: 'pointer'
    });
    const mg = svgEl('g', { class: 'musc-node', 'data-id': mid });
    mg.appendChild(mCircle);
    // Label goes into _labelLayer so it is always rendered on top of all circles.
    // Passing a clickHandler makes the pill a pointer target — improves touch accuracy.
    if (_labelLayer) {
      const mFontSize = Math.max(6, minDim * 0.010);
      _labelWithBg(_labelLayer, mName, mPos.x, mPos.y, mFontSize, {
        fill: THEME.fgSub, 'font-size': mFontSize + 'px',
        class: 'sat-label sat-label-musc'
      }, (e) => {
        mg.dispatchEvent(new MouseEvent('click', {
          bubbles: true, cancelable: true, clientX: e.clientX, clientY: e.clientY
        }));
      });
    }

    mg.addEventListener('mouseenter', () => {
      const lines = [mName];
      if (mData.era) lines.push('Era: ' + mData.era);
      if (mData.instrument) lines.push('Instrument: ' + mData.instrument);
      showWheelTooltip(svg, mPos.x, mPos.y, lines);
    });
    mg.addEventListener('mouseleave', hideWheelTooltip);
    mg.addEventListener('click', (e) => {
      e.stopPropagation();
      if (node && node.length) {
        switchView('graph');
        cy.elements().removeClass('faded highlighted bani-match');
        selectNode(node);
      }
    });
    g.appendChild(mg);
  });
  vp.appendChild(g);
  _bringLabelsToFront(vp);
}

  // Expose _triggerMelaExpand at window level so syncRagaWheelToFilter (outside IIFE) can call it.
  // Option B: opens the detail panel for the given mela and pre-selects the janya/comp.
  window._triggerMelaExpand = function(melaNum, targetRagaId, targetCompId) {
    window._wheelSyncInProgress = true;
    const raga = _wdpData && _wdpData.melaByNum[melaNum];
    if (!raga) { window._wheelSyncInProgress = false; return; }

    // Highlight the mela node on the wheel ring.
    // _wheelPreviewNoPanel suppresses the applyBaniFilter('raga', melaId) call inside the
    // mela click handler — we must not overwrite the bani filter that the search already set.
    const melaG = document.querySelector(`#wheel-viewport .mela-node[data-mela="${melaNum}"]`);
    window._wheelPreviewNoPanel = true;
    if (melaG) melaG.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    else {
      // Fallback: DOM node not found, open WDP directly. Must also call lightUpSpine
      // here because the click handler (which normally calls it) never fired.
      _openWheelDetailPanel(raga);
      if (typeof window.lightUpSpine === 'function') window.lightUpSpine(raga.id);
    }
    window._wheelPreviewNoPanel = false;

    // ADR-192: the raga panel lists janyas only; the target raga's compositions
    // live one level deeper in the child composition panel. Resolve the target
    // raga (janya when named, else the mela itself) and open that child.
    // suppressFilter=true: the caller already set the bani filter — don't clobber it.
    if (_wdpData && (targetRagaId || targetCompId)) {
      setTimeout(() => {
        const targetRaga = targetRagaId
          ? (_wdpData.janyasByMela[raga.id] || []).find(j => j.id === targetRagaId)
          : raga;
        if (targetRaga) {
          const chipEl = targetRagaId
            ? document.querySelector(
                `#wdp-janya-list .wdp-chip.wdp-raga[data-id="${CSS.escape(targetRagaId)}"]`
              )
            : document.querySelector(
                `#wheel-detail-panel .wdp-header .wdp-chip.wdp-raga[data-id="${CSS.escape(raga.id)}"]`
              );
          // Pass targetCompId so the matching comp chip is marked wdp-active during render.
          _wdpSelectJanya(targetRaga, chipEl, true, targetCompId || null);
        }
        setTimeout(() => { window._wheelSyncInProgress = false; }, 50);
      }, 50);
    } else {
      window._wheelSyncInProgress = false;
    }
  };

  // Resolves any ragaId to its parent melakarta number (integer), or null if not found.
  function _getMelaNumForRaga(ragaId) {
    if (!_wdpData) return null;
    const keys = Object.keys(_wdpData.melaByNum);
    for (let i = 0; i < keys.length; i++) {
      if (_wdpData.melaByNum[keys[i]].id === ragaId) return parseInt(keys[i], 10);
    }
    const raga = (typeof ragas !== 'undefined') && ragas.find(r => r.id === ragaId);
    if (!raga || !raga.parent_raga) return null;
    return _getMelaNumForRaga(raga.parent_raga);
  }

  // Expand the raga wheel WDP to show the given raga/composition.
  // Switches to the raga wheel view if not already there.
  // Safe to call immediately after openOrFocusPlayer — polls until any
  // in-flight syncRagaWheelToFilter expansion clears before overriding the WDP.
  window._openWdpForPlayback = function(ragaId, compId) {
    if (!ragaId) return;
    if (!_wdpData) {
      // ADR-151: drawRagaWheel() hasn't run yet — stash the request.
      // drawRagaWheel() will process window._pendingWdpPlayback once it runs.
      window._pendingWdpPlayback = { ragaId: ragaId, compId: compId };
      if (currentView !== 'raga') switchView('raga');
      // If already in raga view, the pending will be picked up when
      // syncRagaWheelToFilter or the _wdpData guard in switchView draws the wheel.
      return;
    }
    const melaNum = _getMelaNumForRaga(ragaId);
    if (!melaNum) return;

    function doExpand() {
      // If this mela is already expanded, the mela click handler would toggle it
      // CLOSED (collapse branch fires). Skip the full expand — the WDP and janya
      // highlight are still intact from the previous open; nothing needs to change.
      const melaRaga = _wdpData.melaByNum[melaNum];
      if (melaRaga && _expandedMela === melaRaga.id) return;
      window._triggerMelaExpand(melaNum, ragaId, compId || null);
    }
    function pollAndExpand() {
      const t0 = Date.now();
      const id = setInterval(() => {
        if (!window._wheelSyncInProgress || Date.now() - t0 > 1500) {
          clearInterval(id);
          doExpand();
        }
      }, 20);
    }

    if (currentView !== 'raga') {
      switchView('raga');
      pollAndExpand();
    } else if (window._wheelSyncInProgress) {
      pollAndExpand();
    } else {
      doExpand();
    }
  };

  // ADR-176 fix: state-preserving redraw for the view-window refit. A bare
  // drawRagaWheel() rebuilds the SVG and calls _closeWheelDetailPanel(), so a
  // panel open/close (mobile.js _refitViews) would flash the WDP open then
  // shut. Re-apply the active raga/comp subject through the canonical sync
  // path, which restores both the spine light-up and the open WDP (including
  // its pre-selected janya / active composition).
  window.refitRagaWheel = function() {
    if (typeof activeBaniFilter !== 'undefined' && activeBaniFilter &&
        (activeBaniFilter.type === 'raga' || activeBaniFilter.type === 'comp') &&
        typeof syncRagaWheelToFilter === 'function') {
      syncRagaWheelToFilter(activeBaniFilter.type, activeBaniFilter.id);
      return;
    }
    window.drawRagaWheel();
  };

})(); // end raga-wheel IIFE

/**
 * Programmatically expand the raga wheel to show the given raga or
 * the raga of the given composition. No-op if the raga view is not active.
 * @param {'raga'|'comp'} type
 * @param {string} id
 */
function syncRagaWheelToFilter(type, id) {
  if (currentView !== 'raga') return;
  if (window._wheelSyncInProgress) return;   // guard against re-entrant calls from within the wheel

  let ragaId = id;
  if (type === 'comp') {
    const comp = compositions.find(c => c.id === id);
    if (!comp || !comp.raga_id) return;
    ragaId = comp.raga_id;
  }

  const raga = ragas.find(r => r.id === ragaId);
  if (!raga) return;

  // Resolve to the melakarta: if janya, climb to parent_raga
  const melaId = raga.is_melakarta ? raga.id : raga.parent_raga;
  if (!melaId) return;

  const melaRaga = ragas.find(r => r.id === melaId);
  if (!melaRaga || !melaRaga.melakarta) return;

  // Redraw the wheel and expand the resolved mela (and optionally a specific composition).
  // NOTE: lightUpSpine is called from inside the mela arc click handler (fired by
  // _triggerMelaExpand). Do NOT call it again here — lightUpSpine toggles on a
  // repeat call with the same ID, which would clear the light-up we just set.
  drawRagaWheel();
  const targetCompId = (type === 'comp') ? id : null;
  window._triggerMelaExpand(melaRaga.melakarta, raga.is_melakarta ? null : ragaId, targetCompId);
}

// Canonical subject->wheel bridge used by global navigation paths.
// applyBaniFilter already runs immediate sync when raga view is active; this
// function stages only cross-view raga/comp subjects for first-entry restore.
function syncWheelFromBaniSubject(type, id) {
  if (type !== 'raga' && type !== 'comp') return;
  if (currentView === 'raga') return;
  window._pendingWheelSubject = { type: type, id: id };
}
window.syncWheelFromBaniSubject = syncWheelFromBaniSubject;

function orientRagaWheel(type, id) {
  if (currentView !== 'raga') return;
  let ragaId = id;
  if (type === 'comp') {
    const comp = compositions.find(c => c.id === id);
    if (!comp || !comp.raga_id) return;
    ragaId = comp.raga_id;
  }
  if (typeof window.lightUpSpine === 'function') window.lightUpSpine(ragaId);
}

// ADR-216: redraw the wheel on palette switches (swara rings, chips, brushes).
if (typeof window.addEventListener === 'function') {
  window.addEventListener('bani:palette', function () {
    const wheel = document.getElementById('raga-wheel');
    if (!wheel || wheel.style.display === 'none') return;
    if (typeof window.refitRagaWheel === 'function') window.refitRagaWheel();
    else if (typeof window.drawRagaWheel === 'function') window.drawRagaWheel();
  });
}
