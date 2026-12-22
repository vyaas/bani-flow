// ── Focus state for two-click node interaction ───────────────────────────────
let _focusedGraphNode = null;
// Canvas focus is independent of the sticky musician-panel subject.
let _canvasFocusNodeId = null;

// ── Static lookup tables ──────────────────────────────────────────────────────
const CAKRA_NAMES = {
  1: 'Indu', 2: 'Netra', 3: 'Agni', 4: 'Veda',
  5: 'Bana', 6: 'Rutu', 7: 'Rishi', 8: 'Vasu',
  9: 'Brahma', 10: 'Disi', 11: 'Rudra', 12: 'Aditya'
};

// ── ADR-134: connected-set predicate — nodes incident to ≥1 guru-shishya edge ─
// A node is included iff it is incident to at least one edge.
// Computed once before Cytoscape is initialised; retained for use by filters.
const _connectedNodeIds = (function () {
  const ids = new Set();
  elements.forEach(function (el) {
    if (el.data.source) {
      ids.add(el.data.source);
      ids.add(el.data.target);
    }
  });
  return ids;
}());

// ── ADR-138 D1: content-bearing set ──────────────────────────────────────────
// A musician is content-bearing iff:
//   · is_listenable == 1  (tracks, concerts, lecdem host, or is a composer)
//   · OR appears as a lecdem subject in lecdemsAboutMusician (ADR-078)
// Computed once; exposed as window._contentBearingIds for ADR-137 panel dimming.
function _computeContentBearingSet() {
  const ids = new Set();
  elements.forEach(function (el) {
    if (el.data.source === undefined && el.data.is_listenable === 1) {
      ids.add(el.data.id);
    }
  });
  // has_lecdem_about is not included in is_listenable — add separately.
  if (typeof lecdemsAboutMusician !== 'undefined') {
    Object.keys(lecdemsAboutMusician).forEach(function (mid) {
      const refs = lecdemsAboutMusician[mid];
      if (refs && refs.length > 0) ids.add(mid);
    });
  }
  return ids;
}
const _contentBearingIds = _computeContentBearingSet();
// Expose for ADR-137 panel-chip dimming (musician_panel.js).
window._contentBearingIds = _contentBearingIds;

// ── ADR-138 D3: collapse contentless transit nodes into transitive edges ──────
// For each path (a, t₁…tₖ, b) where a, b are content-bearing and all tᵢ are
// transit (connected but not content-bearing) nodes, produce a synthetic edge
// a→b annotated with transit ids and labels.
function _computeTransitiveEdges() {
  // Build directed adjacency: nodeId → [neighborId, ...]
  const adj = new Map();
  // Track direct CB→CB pairs so we never emit a redundant transitive edge.
  const primaryPairs = new Set();
  elements.forEach(function (el) {
    if (el.data.source === undefined) return;
    const s = el.data.source, t = el.data.target;
    if (!adj.has(s)) adj.set(s, []);
    adj.get(s).push(t);
    if (_contentBearingIds.has(s) && _contentBearingIds.has(t)) {
      primaryPairs.add(s + '::' + t);
    }
  });
  // Label lookup for tooltip names.
  const labelById = new Map();
  elements.forEach(function (el) {
    if (el.data.source === undefined) {
      labelById.set(el.data.id, el.data.label || el.data.id);
    }
  });
  // BFS from each content-bearing node through transit nodes to content-bearing successors.
  const seenPairs = new Set();
  const result = [];
  _contentBearingIds.forEach(function (srcId) {
    if (!_connectedNodeIds.has(srcId)) return;
    const queue = [];
    const visited = new Set();
    (adj.get(srcId) || []).forEach(function (nbr) {
      if (!_contentBearingIds.has(nbr) && _connectedNodeIds.has(nbr) && !visited.has(nbr)) {
        visited.add(nbr);
        queue.push({ id: nbr, transit: [nbr] });
      }
    });
    while (queue.length > 0) {
      const item = queue.shift();
      (adj.get(item.id) || []).forEach(function (nxt) {
        if (_contentBearingIds.has(nxt) && _connectedNodeIds.has(nxt)) {
          const pairKey = srcId + '::' + nxt;
          if (!seenPairs.has(pairKey) && !primaryPairs.has(pairKey)) {
            seenPairs.add(pairKey);
            result.push({ data: {
              id:           'transit::' + pairKey,
              source:       srcId,
              target:       nxt,
              kind:         'transitive',
              transit:      item.transit.slice(),
              transit_names: item.transit.map(function (tid) { return labelById.get(tid) || tid; }),
              width:        1.5,
              confidence:   0,
              source_url:   '',
              note:         '',
            }});
          }
        } else if (!_contentBearingIds.has(nxt) && _connectedNodeIds.has(nxt) && !visited.has(nxt)) {
          visited.add(nxt);
          queue.push({ id: nxt, transit: item.transit.concat(nxt) });
        }
      });
    }
  });
  return result;
}
const _transitiveEdges = _computeTransitiveEdges();

// ── ADR-138 D2: visible element set ──────────────────────────────────────────
// Nodes:          connected AND content-bearing.
// Primary edges:  both endpoints content-bearing + connected.
// Transitive edges: derived synthetic arcs for collapsed transit chains.

// A node is "visibly connected" only if it is an endpoint of at least one edge
// that survives the filter (both endpoints content-bearing) or a transitive edge.
// Using raw _connectedNodeIds here is insufficient: a node can have edges in the
// data whose only counterparts are non-content-bearing transit nodes — those edges
// are dropped, leaving the node stranded with no visible connections.
const _visiblyConnectedIds = (function () {
  const ids = new Set();
  elements.forEach(function (el) {
    if (el.data.source === undefined) return;
    const s = el.data.source, t = el.data.target;
    if (_contentBearingIds.has(s) && _contentBearingIds.has(t) &&
        _connectedNodeIds.has(s) && _connectedNodeIds.has(t)) {
      ids.add(s);
      ids.add(t);
    }
  });
  _transitiveEdges.forEach(function (el) {
    ids.add(el.data.source);
    ids.add(el.data.target);
  });
  return ids;
}());

const _cyElements = elements.filter(function (el) {
  if (el.data.source !== undefined) {
    // Primary edge: keep only when both endpoints are visible.
    return _contentBearingIds.has(el.data.source) &&
           _contentBearingIds.has(el.data.target) &&
           _connectedNodeIds.has(el.data.source) &&
           _connectedNodeIds.has(el.data.target);
  }
  // Node: must have at least one visible edge (primary or transitive).
  return _visiblyConnectedIds.has(el.data.id) && _contentBearingIds.has(el.data.id);
}).concat(_transitiveEdges);

// ── Cytoscape init ────────────────────────────────────────────────────────────
// ── ADR-216: Cytoscape stylesheet is rebuilt on palette switches ──────────
function buildCyStyle() {
  return [
    {
      selector: 'node',
      style: {
        'background-color':   function (ele) { return THEME.era[ele.data('era')] || THEME.nodeDefault; },
        // ADR-172: geometry no longer encodes instrument — every musician node
        // is a circle in its era colour, with the instrument glyph overlaid
        // centred. The glyph arrives pre-normalised into a square 24x24 canvas
        // with explicit width/height (see instruments.py icon_data_uri), so
        // `contain` fits it predictably and centring needs no per-glyph nudging.
        'shape':              'ellipse',
        'background-image':         'data(icon)',
        'background-fit':           'contain',
        'background-width':         '66%',
        'background-height':        '66%',
        'background-position-x':    '50%',
        'background-position-y':    '50%',
        'background-image-opacity': 0.9,
        'background-clip':          'none',
        'width':              'data(size)',
        'height':             'data(size)',
        // ADR-074: canvas label is suppressed; labels are rendered as
        // real `.musician-chip` DOM elements in `#cy-labels` so they match
        // the sidebar chips exactly (era tint + left bar + instrument icon).
        'label':              '',
        'min-zoomed-font-size':   8,
        'border-width':       '2px',
        'border-color':       THEME.nodeDefault,
      }
    },
    // ADR-172: the four per-shape `border-width: 3px` rules are gone. They
    // existed only so non-circular geometry read clearly; with uniform circles
    // the 2px base border applies everywhere.
    {
      selector: 'node.has-tracks',
      style: { 'border-color': THEME.nodeHasTracks, 'border-width': '2.5px' }
    },
    {
      selector: 'node.hovered',
      style: { 'border-color': THEME.nodeHovered, 'border-width': '3px' }
    },
    {
      selector: 'node:selected',
      style: {
        'border-color': THEME.nodeSelected, 'border-width': '3px',
      }
    },
    {
      selector: 'node.bani-match',
      style: { 'border-color': THEME.nodeBaniMatch, 'border-width': '3.5px' }
    },
    // ADR-114: Hindustani musician nodes get a cool-colour (slate-blue) border
    // ADR-216: colour comes from THEME so palette switches restyle live.
    {
      selector: 'node[is_hindustani = 1]',
      style: {
        'border-color': THEME.herAccent,
        'border-width': '3px',
        'border-style': 'dashed',
      }
    },
    {
      selector: 'edge',
      style: {
        'curve-style':         'bezier',
        'target-arrow-shape':  'triangle',
        'target-arrow-color':  THEME.edgeArrow,
        'line-color':          THEME.edgeLine,
        'width':               'data(width)',
        'arrow-scale':         0.8,
        'opacity':             THEME.opacityEdge,
        'z-index':             0,
      }
    },
    // ADR-138 D4: transitive edge — bulged bezier, thinner stroke, same colour.
    // The perpendicular bulge (30px mid-control-point) is the sole visual signal
    // that this connection passes through ≥1 contentless transit musician.
    {
      selector: 'edge[kind = "transitive"]',
      style: {
        'curve-style':             'unbundled-bezier',
        'control-point-distances': 30,
        'control-point-weights':   0.5,
        'target-arrow-shape':      'triangle',
        'target-arrow-color':      THEME.edgeArrow,
        'line-color':              THEME.edgeLine,
        'width':                   'data(width)',
        'arrow-scale':             0.7,
        'opacity':                 THEME.opacityEdge,
      }
    },
    {
      selector: 'edge.highlighted',
      style: {
        'line-color':         THEME.edgeHighlight,
        'target-arrow-color': THEME.edgeHighlight,
        'opacity':            1.0,
      }
    },
    { selector: '.faded',      style: { 'opacity': THEME.opacityFaded } },
    { selector: '.chip-faded', style: { 'opacity': THEME.opacityFaded } },
    // Edges are invisible by default; override the generic .faded/.chip-faded rules
    // (element+class specificity beats class-only, so these always win)
    { selector: 'edge.faded',      style: { 'opacity': 0 } },
    { selector: 'edge.chip-faded', style: { 'opacity': 0 } },
    // ADR-206 D9.3: the node sounding now carries a pulsing halo. Radio mode
    // itself never restyles the canvas.
    { selector: 'node.radio-playing', style: {
        'underlay-color': THEME.accentSub, 'underlay-padding': 9,
        'underlay-opacity': 0.5, 'underlay-shape': 'ellipse' } },
    // ADR-055: dim nodes that have no playable content (recordings or compositions)
    { selector: 'node[is_listenable = 0]', style: {
        'opacity': 0.25,
        'text-opacity': 1.0,
      }
    },
  ];
}

const cy = cytoscape({
  container: document.getElementById('cy'),
  elements:  _cyElements,
  minZoom: 0.1,
  maxZoom: (() => {
    // Scale with the smaller viewport dimension so deep zooms don't leave the
    // user unable to reach an empty graph area to pinch/scroll out from.
    const minDim = Math.min(window.innerWidth, window.innerHeight);
    return Math.min(5.0, Math.max(2.0, minDim / 150));
  })(),
  style: buildCyStyle(),
  layout: {
    name: 'cose', animate: true, animationDuration: 800,
    randomize: true, componentSpacing: 80,
    nodeRepulsion: () => 8000, nodeOverlap: 20,
    idealEdgeLength: () => 120, edgeElasticity: () => 100,
    gravity: 0.25, numIter: 1000,
    initialTemp: 200, coolingFactor: 0.95, minTemp: 1.0,
  },
});

// ADR-216 D9: restyle the canvas when the palette changes.
if (typeof window.addEventListener === 'function') {
  window.addEventListener('bani:palette', function () {
    if (typeof cy !== 'undefined' && cy) cy.style(buildCyStyle()).update();
  });
}

cy.ready(() => {
  cy.nodes().forEach(n => {
    if (n.data('tracks').length > 0) n.addClass('has-tracks');
  });
  _initOverlayChips();
  applyZoomLabels();
  buildFilterDropdowns();
  // Default view is Mela-Janya — switch after cy is ready so showRagaWheel()
  // has valid SVG dimensions to draw into.
  requestAnimationFrame(() => switchView('raga'));

  // ADR-134 D4: create lineage empty-state overlay for filter combinations
  // that yield zero visible connected nodes.
  (function () {
    const wrap = document.getElementById('cy-wrap');
    if (!wrap) return;
    const msg = document.createElement('div');
    msg.id = 'cy-lineage-empty-msg';
    msg.setAttribute('aria-live', 'polite');
    msg.style.cssText = [
      'display:none', 'position:absolute', 'top:50%', 'left:50%',
      'transform:translate(-50%,-50%)', 'text-align:center',
      'color:var(--fg-sub)', 'padding:1.5rem', 'pointer-events:none',
      'max-width:320px', 'font-size:0.85rem', 'line-height:1.5',
    ].join(';');
    msg.textContent = (typeof window.LINEAGE_FILTER_EMPTY_TEXT === 'string')
      ? window.LINEAGE_FILTER_EMPTY_TEXT
      : 'No musicians match these filters. Musicians without recordings or compositions are not shown on this canvas \u2014 find them by name in the search bar, or see all lineages in the Mela-Janya view.';
    wrap.appendChild(msg);
  }());
});

// ── ERA_COLOURS mirror (for chip injection) ───────────────────────────────────
// ERA_COLOURS now sourced from THEME.era (ADR-028: single source of truth)
const ERA_COLOURS = THEME.era;

// ── Instrument glyphs (ADR-172) ───────────────────────────────────────────────
// The old INSTRUMENT_SHAPES table and makeShapeSVG() geometry factory are gone.
// Instruments are drawn silhouettes now, defined once in
// carnatic/render/instruments.py, emitted into the inline SVG sprite at build
// time, and referenced here by id. INSTRUMENTS (label/order/tradition/filter)
// is generated by the same module and injected before this file.
//
// NB: <use href="#id"> resolves inside inline SVG — but CSS mask: url("#id")
// does not (see the comment at the .lecdem-chip rule). Keep DOM glyphs on <use>.

function instrumentSymbolId(instrKey) {
  const key = (instrKey && INSTRUMENTS[instrKey]) ? instrKey : INSTRUMENT_FALLBACK;
  return INSTRUMENT_SYMBOL_PREFIX + key;
}

// Registry keys ordered for display. Always excludes the presentation-only
// fallback (`unknown` is never a value a user can pick or filter on).
//   opts.filterable — only instruments flagged for the artist filter dropdown
//   opts.tradition  — only instruments of that tradition
function instrumentKeys(opts) {
  const o = opts || {};
  return Object.keys(INSTRUMENTS)
    .filter(k => k !== INSTRUMENT_FALLBACK)
    .filter(k => !o.filterable || INSTRUMENTS[k].filter)
    .filter(k => !o.tradition  || INSTRUMENTS[k].tradition === o.tradition)
    .sort((a, b) => INSTRUMENTS[a].order - INSTRUMENTS[b].order);
}

function instrumentLabel(instrKey) {
  const entry = INSTRUMENTS[instrKey];
  return entry ? entry.label : (instrKey || INSTRUMENTS[INSTRUMENT_FALLBACK].label);
}

// Builds <svg viewBox="0 0 24 24"><use href="#symbolId"/></svg> at `size` px.
function _makeSymbolSVG(symbolId, size) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('width',  size);
  svg.setAttribute('height', size);
  svg.setAttribute('viewBox', '0 0 24 24');
  const use = document.createElementNS(ns, 'use');
  // Both forms: `href` is standard, `xlink:href` keeps older WebKit happy.
  use.setAttribute('href', '#' + symbolId);
  use.setAttributeNS('http://www.w3.org/1999/xlink', 'xlink:href', '#' + symbolId);
  svg.appendChild(use);
  return svg;
}

function makeInstrIconSVG(instrKey, size) {
  return _makeSymbolSVG(instrumentSymbolId(instrKey), size || 13);
}

// ADR-173: standalone scholar's cap. Composers get the cap as a *sibling* of the
// instrument glyph rather than a composite icon: at the 11-13px chip sizes a
// combined glyph shrinks the instrument past legibility, so the two marks sit
// side by side instead. Canvas nodes are large enough for the composite and use
// it (baked into the node's `icon` data URI by instruments.py).
function makeScholarCap(size) {
  const cap = document.createElement('span');
  cap.className = 'chip-scholar-cap';
  cap.setAttribute('aria-hidden', 'true');
  cap.title = 'Composer';
  cap.appendChild(_makeSymbolSVG(SCHOLAR_CAP_SYMBOL, size || 11));
  return cap;
}

// Resolve whether a musician composed anything. ADR-110 already puts
// `is_composer` on every node, so this is a lookup, not a recount.
function isComposerId(musicianId) {
  if (!musicianId) return false;
  const n = (typeof resolveNode === 'function') ? resolveNode(musicianId)
          : ((typeof cy !== 'undefined') ? cy.getElementById(musicianId) : null);
  return !!(n && n.data && n.data('is_composer'));
}

// ADR-069: instrument badge element for musician chips.
// ADR-172: the (instrKey, size) signature is preserved deliberately — it is the
// seam that keeps every existing call-site working untouched.
// ADR-173: pass a third argument to add the scholar's cap. Either
// `{ composer: true }` when the caller already has the flag, or
// `{ musicianId: 'id' }` to have it looked up.
function makeInstrBadge(instrKey, size, opts) {
  const badge = document.createElement('span');
  badge.className = 'chip-instr-icon';
  badge.setAttribute('aria-hidden', 'true');
  badge.title = instrumentLabel(instrKey);
  badge.appendChild(makeInstrIconSVG(instrKey, size || 13));

  const o = opts || {};
  const composer = ('composer' in o) ? !!o.composer : isComposerId(o.musicianId);
  if (!composer) return badge;

  // Wrap glyph + cap so the pair behaves as one inline unit inside the chip.
  const wrap = document.createElement('span');
  wrap.className = 'chip-instr-group';
  wrap.setAttribute('aria-hidden', 'true');
  badge.title = instrumentLabel(instrKey) + ' \u00b7 composer';
  wrap.appendChild(badge);
  wrap.appendChild(makeScholarCap(Math.max(9, Math.round((size || 13) * 0.82))));
  return wrap;
}

// ── chip filter state ─────────────────────────────────────────────────────────
const activeFilters = { era: new Set(), instrument: new Set() };

// The three roots of the Guru-Shishya tree — shown by default with no filters.
const TRINITY_IDS = new Set(['tyagaraja', 'muthuswami_dikshitar', 'shyama_shastri']);

// True when no era/instrument filters are active (unfiltered default view).
function _isDefaultView() {
  return activeFilters.era.size === 0 && activeFilters.instrument.size === 0;
}

// ADR-068: build the two multi-select filter dropdowns
// ADR-081 §6b: only era and instrument filters exist here — no lecdem filter.
// Lecdems are a discovery experience, not a faceted filter. Adding a "lecdems"
// filter would make lecdems a lookup target, violating the discoverability
// invariant. See ADR-081 §6b for the authoritative rationale.
function buildFilterDropdowns() {
  const eraOrder = [
    'trinity', 'bridge', 'golden_age', 'disseminator', 'living_pillars', 'contemporary'
  ];
  const eraLabels = {
    trinity:        'Trinity',
    bridge:         'Bridge',
    golden_age:     'Golden Age',
    disseminator:   'Disseminators',
    living_pillars: 'Living Pillars',
    contemporary:   'Contemporary',
  };

  const eraList = document.getElementById('era-dropdown-list');
  eraOrder.forEach(era => {
    const li = document.createElement('li');
    li.className = 'filter-dropdown-item';
    li.setAttribute('role', 'option');
    li.setAttribute('aria-selected', 'false');
    li.dataset.key   = era;
    li.dataset.group = 'era';

    const dot = document.createElement('span');
    dot.className = 'chip-dot';
    dot.style.background = ERA_COLOURS[era] || 'var(--gray)';

    const labelSpan = document.createElement('span');
    labelSpan.textContent = eraLabels[era] || era;

    const check = document.createElement('span');
    check.className = 'filter-checkmark';
    check.setAttribute('aria-hidden', 'true');
    check.textContent = '\u2713';

    li.appendChild(dot);
    li.appendChild(labelSpan);
    li.appendChild(check);
    li.addEventListener('click', () => toggleFilterItem(li));
    eraList.appendChild(li);
  });

  // ADR-172: order and labels come from the generated INSTRUMENTS registry, so
  // adding an instrument to instruments.py surfaces it here automatically.
  const instrOrder = instrumentKeys({ filterable: true });

  const instrList = document.getElementById('instr-dropdown-list');
  instrOrder.forEach(instr => {
    const li = document.createElement('li');
    li.className = 'filter-dropdown-item';
    li.setAttribute('role', 'option');
    li.setAttribute('aria-selected', 'false');
    li.dataset.key   = instr;
    li.dataset.group = 'instrument';

    const iconWrap = document.createElement('span');
    iconWrap.className = 'chip-icon';
    iconWrap.appendChild(makeInstrIconSVG(instr, 12));

    const labelSpan = document.createElement('span');
    labelSpan.textContent = instrumentLabel(instr);

    const check = document.createElement('span');
    check.className = 'filter-checkmark';
    check.setAttribute('aria-hidden', 'true');
    check.textContent = '\u2713';

    li.appendChild(iconWrap);
    li.appendChild(labelSpan);
    li.appendChild(check);
    li.addEventListener('click', () => toggleFilterItem(li));
    instrList.appendChild(li);
  });

  // Per-group clear item — shown only when that group has active selections
  ['era', 'instr'].forEach(prefix => {
    const list  = document.getElementById(prefix + '-dropdown-list');
    const group = prefix === 'era' ? 'era' : 'instrument';
    const sep   = document.createElement('li');
    sep.className = 'filter-dropdown-item filter-dropdown-clear';
    sep.id = prefix + '-clear-item';
    sep.setAttribute('role', 'option');
    sep.setAttribute('hidden', '');
    sep.textContent = '\u00d7 Clear';
    sep.addEventListener('click', () => clearGroupFilter(group));
    list.appendChild(sep);
  });

  // Close dropdowns on outside click/touch
  document.addEventListener('mousedown', _closeDropdownsOnOutsideClick);
  document.addEventListener('touchstart', _closeDropdownsOnOutsideClick, { passive: true });
}

function _closeDropdownsOnOutsideClick(e) {
  ['era', 'instr'].forEach(prefix => {
    const wrap = document.getElementById(prefix + '-dropdown-wrap');
    const list = document.getElementById(prefix + '-dropdown-list');
    const btn  = document.getElementById(prefix + '-dropdown-btn');
    if (wrap && !wrap.contains(e.target) && list && !list.hidden) {
      list.hidden = true;
      btn.setAttribute('aria-expanded', 'false');
    }
  });
}

function toggleFilterDropdown(group) {
  const prefix = group === 'era' ? 'era' : 'instr';
  const otherP = group === 'era' ? 'instr' : 'era';
  const list   = document.getElementById(prefix + '-dropdown-list');
  const btn    = document.getElementById(prefix + '-dropdown-btn');
  const otherL = document.getElementById(otherP + '-dropdown-list');
  const otherB = document.getElementById(otherP + '-dropdown-btn');
  // Close the other dropdown first
  if (otherL && !otherL.hidden) {
    otherL.hidden = true;
    otherB.setAttribute('aria-expanded', 'false');
  }
  const nowOpen = list.hidden;
  list.hidden = !nowOpen;
  btn.setAttribute('aria-expanded', String(nowOpen));
}

function toggleFilterItem(item) {
  const group = item.dataset.group;
  const key   = item.dataset.key;
  if (activeFilters[group].has(key)) {
    activeFilters[group].delete(key);
    item.setAttribute('aria-selected', 'false');
  } else {
    activeFilters[group].add(key);
    item.setAttribute('aria-selected', 'true');
  }
  _updateFilterBtnLabels();
  applyChipFilters();
  applyZoomLabels();
  if (window.Radio) Radio._changed();   // ADR-206 D4.2: Era / Instrument are live station filters
}

function _updateFilterBtnLabels() {
  const eraCount   = activeFilters.era.size;
  const instrCount = activeFilters.instrument.size;
  const eraCountEl   = document.getElementById('era-filter-count');
  const instrCountEl = document.getElementById('instr-filter-count');
  const eraBtn       = document.getElementById('era-dropdown-btn');
  const instrBtn     = document.getElementById('instr-dropdown-btn');
  if (eraCountEl)   eraCountEl.textContent   = eraCount   > 0 ? '(' + eraCount   + ')' : '';
  if (instrCountEl) instrCountEl.textContent = instrCount > 0 ? '(' + instrCount + ')' : '';
  if (eraBtn)   eraBtn.classList.toggle('filter-active',   eraCount   > 0);
  if (instrBtn) instrBtn.classList.toggle('filter-active', instrCount > 0);
  const eraClearItem   = document.getElementById('era-clear-item');
  const instrClearItem = document.getElementById('instr-clear-item');
  if (eraClearItem)   eraClearItem.hidden   = eraCount   === 0;
  if (instrClearItem) instrClearItem.hidden = instrCount === 0;
}

function applyChipFilters() {
  // Mutual exclusion: clear Bani Flow filter when chip filter activates
  const eraActive   = activeFilters.era;
  const instrActive = activeFilters.instrument;
  const anyActive   = eraActive.size > 0 || instrActive.size > 0;

  if (anyActive && activeBaniFilter) {
    // cascade:false — clearBaniFilter() would otherwise call back into
    // clearAllChipFilters() and wipe the selection that just brought us here.
    clearBaniFilter({ cascade: false });
  }

  const clearBtn = document.getElementById('filter-clear-all');
  if (!anyActive) {
    cy.elements().removeClass('chip-faded');
    if (clearBtn) clearBtn.hidden = true;
    return;
  }

  cy.nodes().forEach(node => {
    const d = node.data();
    const eraMatch   = eraActive.size   === 0 || eraActive.has(d.era);
    const instrMatch = instrActive.size === 0 || instrActive.has(d.instrument);
    const passes = eraMatch && instrMatch;
    if (passes) {
      node.removeClass('chip-faded');
    } else {
      node.addClass('chip-faded');
    }
  });

  cy.edges().forEach(edge => {
    const srcFaded = edge.source().hasClass('chip-faded');
    const tgtFaded = edge.target().hasClass('chip-faded');
    if (srcFaded && tgtFaded) {
      edge.addClass('chip-faded');
    } else {
      edge.removeClass('chip-faded');
    }
  });

  if (clearBtn) clearBtn.hidden = false;

  // ADR-134 D4: show empty-state hint when the filter yields no visible nodes.
  const anyVisible = cy.nodes().some(n => !n.hasClass('chip-faded'));
  _setLineageEmptyMsg(!anyVisible);
}

function clearGroupFilter(group) {
  activeFilters[group].clear();
  const prefix = group === 'era' ? 'era' : 'instr';
  const list = document.getElementById(prefix + '-dropdown-list');
  const btn  = document.getElementById(prefix + '-dropdown-btn');
  if (list) {
    list.querySelectorAll('.filter-dropdown-item[aria-selected="true"]')
        .forEach(i => i.setAttribute('aria-selected', 'false'));
    list.hidden = true;
  }
  if (btn) btn.setAttribute('aria-expanded', 'false');
  _updateFilterBtnLabels();
  applyChipFilters();
  applyZoomLabels();
  if (window.Radio) Radio._changed();
}

function clearAllChipFilters() {
  activeFilters.era.clear();
  activeFilters.instrument.clear();
  document.querySelectorAll('.filter-dropdown-item[aria-selected="true"]')
    .forEach(i => i.setAttribute('aria-selected', 'false'));
  cy.elements().removeClass('chip-faded');
  _updateFilterBtnLabels();
  _setLineageEmptyMsg(false);
  applyZoomLabels();
  if (window.Radio) Radio._changed();
}

// ADR-134 D4: toggle the lineage-empty overlay on the cy canvas.
function _setLineageEmptyMsg(show) {
  const msg = document.getElementById('cy-lineage-empty-msg');
  if (msg) msg.style.display = show ? 'block' : 'none';
}

// ── ADR-074: DOM-overlay musician chip labels ───────────────────────────────
// Each cy node has a sibling `.musician-chip` element in `#cy-labels`. Chips
// are pixel-identical to the right-sidebar chips (same CSS class). Sync is
// rAF-coalesced and driven by viewport (pan / zoom) and node-position events.

const _cyChipMap = new Map();   // nodeId -> HTMLElement
let   _cyChipSyncQueued = false;

function _buildOverlayChip(node) {
  const d = node.data();
  const tint = THEME.eraTintCss(d.era || null);
  const chip = document.createElement('span');
  chip.className = 'musician-chip cy-overlay-chip';
  if (TRINITY_IDS.has(node.id()) || node.id() === 'vina_dhanammal') chip.classList.add('chip-trinity');
  chip.style.setProperty('--chip-era-bg', tint.bg);
  chip.style.setProperty('--chip-era-border', tint.border);
  // ADR-114: visually distinguish Hindustani musician chips with cool-colour border
  if (d.is_hindustani) {
    chip.classList.add('hindustani-musician');
    chip.style.setProperty('--chip-era-border', 'var(--her-chip-accent)');
  }
  if (d.instrument) chip.appendChild(makeInstrBadge(d.instrument, 13, { composer: !!d.is_composer }));
  chip.appendChild(document.createTextNode(d.label));
  chip.title = d.label + (d.lifespan ? ' · ' + d.lifespan : '');
  chip.dataset.nodeId = node.id();
  if (typeof applyChipRole === 'function') applyChipRole(chip, 'entity', 'musician', node.id());
  // Forward chip clicks to the underlying cy node so the chip behaves
  // exactly like tapping the disc (focus + open panel).
  chip.addEventListener('click', evt => {
    evt.stopPropagation();
    const n = cy.getElementById(chip.dataset.nodeId);
    if (n && n.length) n.emit('tap');
  });
  // Keep mouse hover in sync with the canvas hover state.
  chip.addEventListener('mouseenter', () => {
    const n = cy.getElementById(chip.dataset.nodeId);
    if (n && n.length) n.emit('mouseover');
  });
  chip.addEventListener('mouseleave', () => {
    const n = cy.getElementById(chip.dataset.nodeId);
    if (n && n.length) n.emit('mouseout');
  });
  return chip;
}

function _initOverlayChips() {
  const host = document.getElementById('cy-labels');
  if (!host) return;
  host.innerHTML = '';
  _cyChipMap.clear();
  cy.nodes().forEach(n => {
    const chip = _buildOverlayChip(n);
    host.appendChild(chip);
    _cyChipMap.set(n.id(), chip);
  });
}

function _syncOverlayChipPositions() {
  _cyChipSyncQueued = false;
  if (_cyChipMap.size === 0) return;
  // Skip work when the cy canvas is hidden (raga-wheel view).
  const cyEl = document.getElementById('cy');
  if (cyEl && cyEl.style.display === 'none') return;
  // Scale chips with the viewport zoom so they keep a fixed visual ratio to
  // the node disc (which Cytoscape draws in graph-space). Clamp to keep the
  // text legible at extreme zooms — tier-based hiding handles density.
  const z      = cy.zoom();
  const scale  = Math.max(0.45, Math.min(1.4, z));
  cy.nodes().forEach(n => {
    const chip = _cyChipMap.get(n.id());
    if (!chip) return;
    // Faded state mirrors cy's `.faded` class (set by selectNode etc).
    chip.classList.toggle('chip-faded', n.hasClass('faded'));
    if (chip.classList.contains('chip-hidden')) return;
    const p = n.renderedPosition();
    const h = n.renderedHeight();
    // Anchor: top-centre of chip just below the disc. CSS transform-origin
    // is 50% 0%, so scaling does not drift the chip away from the disc.
    const x = Math.round(p.x);
    const y = Math.round(p.y + h / 2 + 4);
    chip.style.transform =
      `translate(${x}px, ${y}px) translate(-50%, 0) scale(${scale})`;
  });
}

function scheduleCyChipSync() {
  if (_cyChipSyncQueued) return;
  _cyChipSyncQueued = true;
  requestAnimationFrame(() => {
    _syncOverlayChipPositions();
    if (typeof _syncRadioGraphFlow === 'function') _syncRadioGraphFlow();
  });
}

// ── zoom-tiered labels (word-cloud / cartographic style) ──────────────────────
// Tier-based show/hide of overlay chips. Mirrors the original canvas-label
// thresholds so the perceived label density is unchanged.
// Name-chip visibility. Despite the name this no longer consults zoom: both
// modes are focus-driven, so `label_tier` and cy.zoom() are unused here. Chip
// *scaling* with zoom still happens in _syncOverlayChipPositions().
function applyZoomLabels() {
  const defaultView = _isDefaultView();

  // Set by ALL selectNode paths (canvas tap, chip click, history nav, search),
  // rather than cy ':selected' (only set by canvas taps). This is deliberately
  // independent of _currentPanelNodeId: a background tap restores the canonical
  // anchors without depopulating the musician panel. Needed in BOTH modes.
  const focusedId = _canvasFocusNodeId;
  const neighborIds = new Set();
  if (focusedId) {
    const focused = cy.getElementById(focusedId);
    if (focused && focused.length) {
      focused.neighborhood().nodes().forEach(nb => neighborIds.add(nb.id()));
    }
  }

  cy.nodes().forEach(n => {
    const chip = _cyChipMap.get(n.id());
    if (!chip) return;
    const selected   = n.selected();
    const isTrinity  = TRINITY_IDS.has(n.id());
    const isAnchor   = isTrinity || n.id() === 'vina_dhanammal';
    const isFocused  = n.id() === focusedId;
    const isNeighbor = neighborIds.has(n.id());
    const isPlaying  = n.hasClass('radio-playing');   // ADR-206 D9.3: forced label

    // Default (no filters): show Trinity + Vina Dhanammal, the focused node, and
    // its direct neighbors.
    //
    // Filter mode: names start hidden and are revealed by clicking. A filtered
    // set can run to 141 musicians (vocal), and tier/zoom thresholds could not
    // keep that legible — so the only names shown are the focused node's and
    // those of everything it connects to. Connections are named regardless of
    // whether they match the filter: clicking a violinist should tell you who
    // their guru was even if the guru sang. Their discs stay dimmed — filter
    // membership is still what `applyChipFilters()` expresses through the fill.
    const show = defaultView
      ? (isAnchor || isFocused || isNeighbor)
      : (selected || isFocused || isNeighbor);
    chip.classList.toggle('chip-hidden', !(show || isPlaying));

    // Default view only: dim every node that is not an anchor (Trinity or Vina Dhanammal),
    // not focused, and not a direct neighbor of the focused node.
    // In filter mode, applyChipFilters() owns chip-faded — don't clobber it.
    if (defaultView) {
      n.toggleClass('chip-faded', !isAnchor && !isFocused && !isNeighbor && !isPlaying);
    }
  });

  // Edges: dim all in default view, but un-dim edges connected to the focused node.
  if (defaultView) {
    cy.edges().addClass('chip-faded');
    if (focusedId) {
      cy.getElementById(focusedId).connectedEdges().removeClass('chip-faded');
    }
  }
  scheduleCyChipSync();
}
cy.on('zoom', applyZoomLabels);
cy.on('pan',  scheduleCyChipSync);
cy.on('position', 'node', scheduleCyChipSync);
cy.on('add remove', 'node', () => { _initOverlayChips(); applyZoomLabels(); });

// Mirror cy hover state onto the overlay chip (canvas-originated hovers).
cy.on('mouseover', 'node', evt => {
  const chip = _cyChipMap.get(evt.target.id());
  if (chip) chip.classList.add('chip-hovered');
});
cy.on('mouseout', 'node', evt => {
  const chip = _cyChipMap.get(evt.target.id());
  if (chip) chip.classList.remove('chip-hovered');
});

// Mirror cy selection state onto the overlay chip.
cy.on('select', 'node', evt => {
  const chip = _cyChipMap.get(evt.target.id());
  if (chip) {
    chip.classList.add('chip-selected');
    chip.classList.remove('chip-hidden');
  }
  // Un-dim the selected node in default view.
  applyZoomLabels();
});
cy.on('unselect', 'node', evt => {
  const chip = _cyChipMap.get(evt.target.id());
  if (chip) chip.classList.remove('chip-selected');
  // Re-run label visibility: in default view a deselected non-Trinity node
  // should be hidden again.
  applyZoomLabels();
});


// ── hover popover ─────────────────────────────────────────────────────────────
const popover = document.getElementById('hover-popover');
cy.on('mouseover', 'node', evt => {
  const d = evt.target.data();
  document.getElementById('hp-name').textContent = d.label;
  const rec = d.tracks.length > 0
    ? ` · ${d.tracks.length} recording${d.tracks.length > 1 ? 's' : ''}`
    : '';
  document.getElementById('hp-sub').textContent =
    [d.lifespan, d.era_label, d.instrument].filter(Boolean).join(' · ') + rec;
  popover.style.display = 'block';
  evt.target.addClass('hovered');
});
cy.on('mouseout', 'node', evt => {
  popover.style.display = 'none';
  evt.target.removeClass('hovered');
});
cy.on('mousemove', 'node', evt => {
  const x = evt.originalEvent.clientX, y = evt.originalEvent.clientY;
  const pw = popover.offsetWidth  || 200;
  const ph = popover.offsetHeight || 60;
  popover.style.left = (x + 16 + pw > window.innerWidth  ? x - pw - 10 : x + 16) + 'px';
  popover.style.top  = (y + 16 + ph > window.innerHeight ? y - ph - 10 : y + 16) + 'px';
});

// ── ADR-138 D4: hover tooltip for transitive (bulged) edges ──────────────────
// Shows the names of all collapsed transit musicians on hover.
cy.on('mouseover', 'edge[kind = "transitive"]', function (evt) {
  const d = evt.target.data();
  const names = (d.transit_names || []).join(', ');
  document.getElementById('hp-name').textContent = 'via ' + (names || 'intermediate musician');
  document.getElementById('hp-sub').textContent = 'Transmitted lineage \u2014 click for details';
  popover.style.display = 'block';
});
cy.on('mouseout', 'edge[kind = "transitive"]', function () {
  popover.style.display = 'none';
});
cy.on('mousemove', 'edge[kind = "transitive"]', function (evt) {
  const x = evt.originalEvent.clientX, y = evt.originalEvent.clientY;
  const pw = popover.offsetWidth  || 200;
  const ph = popover.offsetHeight || 60;
  popover.style.left = (x + 16 + pw > window.innerWidth  ? x - pw - 10 : x + 16) + 'px';
  popover.style.top  = (y + 16 + ph > window.innerHeight ? y - ph - 10 : y + 16) + 'px';
});

// ── Hover tooltip for direct (non-transitive) guru-shishya edges ──────────────
cy.on('mouseover', 'edge[kind != "transitive"]', function (evt) {
  const e = evt.target;
  const shishya = e.target().data('label') || '';
  const guru    = e.source().data('label') || '';
  document.getElementById('hp-name').textContent = shishya + ' is shishya of ' + guru;
  document.getElementById('hp-sub').textContent  = 'Guru\u2013shishya relationship';
  popover.style.display = 'block';
});
cy.on('mouseout', 'edge[kind != "transitive"]', function () {
  popover.style.display = 'none';
});
cy.on('mousemove', 'edge[kind != "transitive"]', function (evt) {
  const x = evt.originalEvent.clientX, y = evt.originalEvent.clientY;
  const pw = popover.offsetWidth  || 200;
  const ph = popover.offsetHeight || 60;
  popover.style.left = (x + 16 + pw > window.innerWidth  ? x - pw - 10 : x + 16) + 'px';
  popover.style.top  = (y + 16 + ph > window.innerHeight ? y - ph - 10 : y + 16) + 'px';
});

// ── Unified panel history (ADR-201) ─────────────────────────────────────────
// One chronological stack spans BOTH sidebars: the panels are populated one at
// a time, so a single ordering is enough to walk back and forth through every
// item the user has searched. Each entry is tagged:
//   {kind:'bani', type, id}  — a Bani-flow subject
//   {kind:'node', id}        — a musician panel subject
// The single top-right nav pair (left of the help button) walks this stack.
let _currentPanelNodeId = null;
const PANEL_HISTORY_MAX = 8;

window.PanelNav = (function () {
  var back = [], forward = [], current = null;

  function _key(it) {
    if (!it) return '';
    return it.kind + ':' + (it.type || '') + ':' + (it.id || '');
  }
  function update() {
    var b = document.getElementById('panel-back-btn');
    var f = document.getElementById('panel-fwd-btn');
    _name(b, 'Back', back[back.length - 1]);
    _name(f, 'Forward', forward[0]);
    // ADR-223 D3: phones draw the pair as a strip that exists only with a
    // history. Its arrival moves the chrome line, so the mobile player stack
    // and the view window must re-measure — once, on the change.
    var has = back.length > 0 || forward.length > 0;
    if (document.body.classList.contains('has-history') !== has) {
      document.body.classList.toggle('has-history', has);
      if (window.matchMedia('(max-width: 768px)').matches &&
          typeof _syncPlaylistStack === 'function') _syncPlaylistStack();
    }
  }
  // The name a history entry goes by on screen; '' when it has none (a bare
  // performance or video entry).
  function _label(it) {
    if (!it) return '';
    if (it.kind === 'node') {
      var n = typeof resolveNode === 'function' ? resolveNode(it.id) : null;
      return (n && n.data('label')) || '';
    }
    if (it.type === 'raga') {
      var r = ragas.find(function (x) { return x.id === it.id; });
      return r ? r.name : '';
    }
    if (it.type === 'comp') {
      var c = compositions.find(function (x) { return x.id === it.id; });
      return c ? c.title : '';
    }
    return '';
  }
  function _name(btn, verb, target) {
    if (!btn) return;
    btn.disabled = !target;
    var label = _label(target);
    var full = label ? verb + ' to ' + label : verb;
    btn.title = full;
    btn.setAttribute('aria-label', full);
    var el = btn.querySelector('.panel-nav-label');
    if (el) el.textContent = label || verb;
  }
  // Record a completed navigation to `item`. The previously-current item, if
  // any and different, becomes the back target and invalidates forward.
  function record(item) {
    if (!item) return;
    if (current && _key(current) !== _key(item)) {
      back.push(current);
      if (back.length > PANEL_HISTORY_MAX) back.shift();
      forward = [];
    }
    current = item;
    update();
  }
  function reset() { back = []; forward = []; current = null; update(); }
  function _dispatch(it) {
    if (!it) return;
    if (it.kind === 'bani') {
      if (typeof triggerBaniSearch === 'function') triggerBaniSearch(it.type, it.id, true);
    } else if (it.kind === 'node') {
      var n = (typeof cy !== 'undefined') ? cy.getElementById(it.id) : null;
      if (n && n.length) {
        selectNode(n, { fromHistory: true });
      } else if (typeof _openMusicianPanelForTransit === 'function') {
        _openMusicianPanelForTransit(it.id);
      }
    }
  }
  function goBack() {
    if (!back.length) return;
    var target = back.pop();
    if (current) {
      forward.unshift(current);
      if (forward.length > PANEL_HISTORY_MAX) forward.pop();
    }
    current = target;
    update();
    _dispatch(target);
  }
  function goForward() {
    if (!forward.length) return;
    var target = forward.shift();
    if (current) {
      back.push(current);
      if (back.length > PANEL_HISTORY_MAX) back.shift();
    }
    current = target;
    update();
    _dispatch(target);
  }
  return {
    record: record, reset: reset, update: update,
    back: goBack, forward: goForward,
    current: function () { return current; },
    backEntries: function () { return back.slice(); },
    forwardEntries: function () { return forward.slice(); },
  };
})();

// Kept as named wrappers: UIMAP/drift guard and the top-right buttons bind here.
function panelBack() { window.PanelNav.back(); }
function panelForward() { window.PanelNav.forward(); }
document.getElementById('panel-back-btn').addEventListener('click', panelBack);
document.getElementById('panel-fwd-btn').addEventListener('click', panelForward);

// ── ADR-151: expose panel node for permalink serialization ───────────────────
window.getCurrentPanelNode = function() { return _currentPanelNodeId; };

// ── ADR-137: Lineage traversal helpers ───────────────────────────────────────
// Pure functions over the raw `elements` array (includes transit musicians).

// Returns array of musician data objects who taught nodeId (gurus).
function gurusOf(nodeId) {
  var guruIds = [];
  elements.forEach(function (el) {
    if (el.data.source !== undefined && el.data.target === nodeId) {
      guruIds.push(el.data.source);
    }
  });
  return guruIds.map(function (id) {
    var node = elements.find(function (e) { return e.data.source === undefined && e.data.id === id; });
    return node ? node.data : null;
  }).filter(Boolean);
}

// Returns array of musician data objects taught by nodeId (shishyas).
function shishyasOf(nodeId) {
  var shishyaIds = [];
  elements.forEach(function (el) {
    if (el.data.source !== undefined && el.data.source === nodeId) {
      shishyaIds.push(el.data.target);
    }
  });
  return shishyaIds.map(function (id) {
    var node = elements.find(function (e) { return e.data.source === undefined && e.data.id === id; });
    return node ? node.data : null;
  }).filter(Boolean);
}

// Builds a single era-tinted lineage chip for musician data `d`.
// Dims chips for musicians with no content (recordings/lecdems) per ADR-137/138.
function _makeLineageChip(d) {
  var tint = THEME.eraTintCss(d.era || null);
  var chip = document.createElement('span');
  chip.className = 'lineage-chip';
  chip.style.setProperty('--chip-era-bg', tint.bg);
  chip.style.setProperty('--chip-era-border', tint.border);
  if (d.is_hindustani) {
    chip.classList.add('hindustani-musician');
    chip.style.setProperty('--chip-era-border', 'var(--her-chip-accent)');
  }
  // Dim if not content-bearing (no recordings / lecdems)
  var isContentBearing = window._contentBearingIds && window._contentBearingIds.has(d.id);
  if (!isContentBearing) chip.classList.add('chip-dimmed');

  if (d.instrument && typeof makeInstrBadge === 'function') {
    chip.appendChild(makeInstrBadge(d.instrument, 13, { composer: !!d.is_composer }));
  }
  chip.appendChild(document.createTextNode(d.label || d.id));
  chip.title = (d.label || d.id) +
               (d.instrument ? ' \u00b7 ' + d.instrument : '') +
               (d.lifespan   ? ' \u00b7 ' + d.lifespan   : '') +
               (!isContentBearing ? ' \u00b7 no recordings' : '');

  chip.addEventListener('click', function (e) {
    e.stopPropagation();
    // Close the popup when navigating to another musician
    var pop = document.getElementById('lineage-popup');
    if (pop) pop.style.display = 'none';
    chip.classList.add('chip-tapped');
    setTimeout(function () { chip.classList.remove('chip-tapped'); }, 200);
    var n = cy.getElementById(d.id);
    if (n && n.length) {
      if (typeof orientToNode === 'function' &&
          typeof currentView !== 'undefined' && currentView === 'graph') {
        orientToNode(d.id);
      } else {
        selectNode(n);
      }
    } else {
      _openMusicianPanelForTransit(d.id);
    }
    if (typeof window.setPanelState === 'function') {
      setTimeout(function () { window.setPanelState('MUSICIAN'); }, 50);
    }
  });
  return chip;
}

// ── ADR-137: Lineage popup system ─────────────────────────────────────────────
// Replaces the full panel sections with a compact ⇅ N button in the header
// chip row. Clicking opens a floating popup with Gurus and Shishyas chip rows.
(function () {
  var _pop = document.getElementById('lineage-popup');
  if (!_pop) return;

  // Sort musicians: gurus oldest first, shishyas youngest first.
  function _sorted(musicians, role) {
    return musicians.slice().sort(function (a, b) {
      var hasA = a.born != null, hasB = b.born != null;
      if (hasA && hasB) return role === 'guru' ? a.born - b.born : b.born - a.born;
      if (hasA) return -1;
      if (hasB) return 1;
      return (a.label || '').localeCompare(b.label || '');
    });
  }

  function _populatePopup(gurus, shishyas) {
    _pop.innerHTML = '';

    function addSection(glyph, label, musicians, role) {
      var hdr = document.createElement('div');
      hdr.className = 'lineage-pop-hdr';
      hdr.textContent = glyph + '\u00a0' + label + ' (' + musicians.length + ')';
      _pop.appendChild(hdr);

      var sorted = _sorted(musicians, role);
      var row = document.createElement('div');
      row.className = 'lineage-chip-row';
      if (sorted.length === 0) {
        var none = document.createElement('span');
        none.className = 'lineage-none-label';
        none.textContent = 'None recorded';
        row.appendChild(none);
      } else {
        sorted.forEach(function (d) { row.appendChild(_makeLineageChip(d)); });
      }
      _pop.appendChild(row);
    }

    addSection('\u2191', 'Gurus',    gurus,    'guru');    // ↑
    var sep = document.createElement('hr');
    sep.className = 'lineage-pop-sep';
    _pop.appendChild(sep);
    addSection('\u2193', 'Shishyas', shishyas, 'shishya'); // ↓
  }

  // Close on outside click (capture phase, same as transit popover pattern).
  document.addEventListener('click', function (e) {
    var btn = document.getElementById('lineage-popup-btn');
    if (!_pop.contains(e.target) && e.target !== btn) {
      _pop.style.display = 'none';
    }
  }, true);

  // Exposed: update button label + attach click handler for current musician.
  window._setupLineagePopupBtn = function (nodeId) {
    var btn = document.getElementById('lineage-popup-btn');
    if (!btn) return;
    var gurus    = gurusOf(nodeId);
    var shishyas = shishyasOf(nodeId);
    var total = gurus.length + shishyas.length;
    if (total === 0) {
      btn.style.display = 'none';
      _pop.style.display = 'none';
      return;
    }
    btn.textContent = '\u21c5\u00a0' + total; // ⇅ N
    btn.title = gurus.length + ' guru' + (gurus.length !== 1 ? 's' : '') +
                ', ' + shishyas.length + ' shishya' + (shishyas.length !== 1 ? 's' : '');
    btn.style.display = 'inline-flex';
    btn.onclick = function (e) {
      e.stopPropagation();
      if (_pop.style.display !== 'none') { _pop.style.display = 'none'; return; }
      _populatePopup(gurus, shishyas);
      // Position below the button, aligned to its left edge, within viewport.
      _pop.style.display = 'block';
      var rect = btn.getBoundingClientRect();
      var pw = _pop.offsetWidth  || 200;
      var ph = _pop.offsetHeight || 100;
      var left = rect.left;
      var top  = rect.bottom + 5;
      if (left + pw > window.innerWidth)  left = window.innerWidth  - pw - 8;
      if (top  + ph > window.innerHeight) top  = rect.top - ph - 5;
      _pop.style.left = Math.max(4, left) + 'px';
      _pop.style.top  = Math.max(4, top)  + 'px';
    };
  };
}());

// Populates #lineage-panel with Gurus and Shishyas sections for nodeId.
function buildLineagePanel(nodeId) {
  if (typeof window._setupLineagePopupBtn === 'function') {
    window._setupLineagePopupBtn(nodeId);
  }
}

// ── selectNode — shared selection logic (sidebar + graph highlight) ───────────
function selectNode(node, { fromHistory = false, revealPanel = true } = {}) {
  const d = node.data();
  if (!fromHistory) {
    window.PanelNav.record({ kind: 'node', id: node.id() });
  }
  _currentPanelNodeId = node.id();
  _canvasFocusNodeId = node.id();
  window.PanelNav.update();

  // Collapsed single-line header — build an era-tinted musician-chip
  const nameEl = document.getElementById('node-name');
  nameEl.innerHTML = '';
  const tint = THEME.eraTintCss(d.era || null);
  const nameChip = document.createElement('span');
  nameChip.className = 'musician-chip';
  nameChip.style.setProperty('--chip-era-bg', tint.bg);
  nameChip.style.setProperty('--chip-era-border', tint.border);
  // ADR-114: cool-colour border on panel chip for Hindustani musicians
  if (d.is_hindustani) {
    nameChip.classList.add('hindustani-musician');
    nameChip.style.setProperty('--chip-era-border', 'var(--her-chip-accent)');
  }
  if (d.instrument) nameChip.appendChild(makeInstrBadge(d.instrument, 13, { composer: !!d.is_composer }));
  nameChip.appendChild(document.createTextNode(d.label));
  nameChip.title = 'Pan to ' + d.label + ' on graph (' + (d.instrument || '') + ')';
  nameChip.onclick = () => orientToNode(node.id());
  if (typeof applyChipRole === 'function') applyChipRole(nameChip, 'panel-title', 'musician', node.id());
  nameEl.appendChild(nameChip);

  // ADR-069: instrument badge is now inside the name chip — hide the standalone
  // shape icon to avoid the redundant double-circle next to the name.
  const shapeIcon = document.getElementById('node-shape-icon');
  shapeIcon.style.display = 'none';

  const wikiLink   = document.getElementById('node-wiki-link');
  const primarySrc = d.sources && d.sources.length > 0 ? d.sources[0] : null;
  if (primarySrc) {
    wikiLink.href         = primarySrc.url;
    wikiLink.title        = primarySrc.label;
    wikiLink.style.display = '';
  } else {
    wikiLink.style.display = 'none';
  }

  document.getElementById('node-info').style.display = 'block';
  document.getElementById('edge-info').style.display = 'none';
  // ADR-086: subject loaded → dismiss empty-panel tutorial
  if (typeof window.hidePanelTutorial === 'function') window.hidePanelTutorial('musician');

  // Clear filter and rebuild unified recordings list
  const recFilter = document.getElementById('rec-filter');
  recFilter.value = '';
  recFilter.dispatchEvent(new Event('input'));

  buildRecordingsList(d.id, d);
  // ADR-137: populate Gurus / Shishyas lineage sections
  buildLineagePanel(d.id);

  cy.elements().addClass('faded');
  node.removeClass('faded');
  node.connectedEdges().removeClass('faded').addClass('highlighted');
  node.connectedEdges().connectedNodes().removeClass('faded');
  // Sync chip-faded / label visibility for ALL entry paths (canvas tap, chip
  // click, history nav, search). Both panel and canvas focus are set above.
  applyZoomLabels();

  // ADR-046: open right drawer on any screen width when a node is selected.
  // Mobile first-tap suppresses reveal — panel is pre-populated, surfaced on
  // the second tap (see node-tap handler below).
  if (revealPanel && typeof window.setPanelState === 'function') {
    window.setPanelState('MUSICIAN');
  }

  // ADR-142 §1 Phase A: tag any chip in the freshly-rebuilt Musician panel
  // that didn't get an explicit applyChipRole at its construction site.
  if (typeof tagUntaggedChips === 'function') {
    tagUntaggedChips(document.body);
  }
}

// ── orientToNode — pan + zoom to a node, populate right sidebar ──────────────
// Fits the closed neighbourhood (node + direct connections) into view,
// flashes the node border, and populates the Musician panel — symmetric
// with raga/composition chips which populate the Bani Flow panel.
function orientToNode(nodeId) {
  const n = cy.getElementById(nodeId);
  if (!n || !n.length) return;
  // Fit to the node's closed neighbourhood (node + all direct connections)
  // so the viewer sees the node in context, not just a lone circle.
  const neighbourhood = n.closedNeighborhood();
  cy.animate({
    fit: { eles: neighbourhood, padding: 80 },
    duration: 500,
    easing: 'ease-in-out-cubic',
  });
  // Populate the Musician panel (right sidebar) — same as clicking the node
  selectNode(n);
  // Flash the node border briefly to draw the eye
  n.addClass('bani-match');
  setTimeout(() => n.removeClass('bani-match'), 1400);
}

// ── ADR-138 D4: open musician panel for a transit (culled) node ───────────────
// Transit musicians are not in the Cytoscape graph so selectNode() can't be
// used directly. This helper populates the right-sidebar panel from the raw
// elements array instead. It mirrors the panel-population logic in selectNode
// without the cy graph-highlight side-effects.
function _openMusicianPanelForTransit(transitId, { revealPanel = true } = {}) {
  const el = elements.find(function (e) { return !e.data.source && e.data.id === transitId; });
  if (!el) return;
  const d = el.data;

  _currentPanelNodeId = transitId;
  _canvasFocusNodeId = null;  // transit musicians are not present on the canvas
  window.PanelNav.update();

  const nameEl = document.getElementById('node-name');
  nameEl.innerHTML = '';
  const tint = THEME.eraTintCss(d.era || null);
  const nameChip = document.createElement('span');
  nameChip.className = 'musician-chip';
  nameChip.style.setProperty('--chip-era-bg', tint.bg);
  nameChip.style.setProperty('--chip-era-border', tint.border);
  if (d.instrument && typeof makeInstrBadge === 'function') {
    nameChip.appendChild(makeInstrBadge(d.instrument, 13, { composer: !!d.is_composer }));
  }
  nameChip.appendChild(document.createTextNode(d.label || transitId));
  if (typeof applyChipRole === 'function') applyChipRole(nameChip, 'panel-title', 'musician', transitId);
  nameEl.appendChild(nameChip);

  const wikiLink = document.getElementById('node-wiki-link');
  const primarySrc = d.sources && d.sources.length > 0 ? d.sources[0] : null;
  if (primarySrc) {
    wikiLink.href          = primarySrc.url;
    wikiLink.title         = primarySrc.label;
    wikiLink.style.display = '';
  } else {
    wikiLink.style.display = 'none';
  }

  document.getElementById('node-info').style.display = 'block';
  document.getElementById('edge-info').style.display = 'none';
  if (typeof window.hidePanelTutorial === 'function') window.hidePanelTutorial('musician');

  const recFilter = document.getElementById('rec-filter');
  recFilter.value = '';
  recFilter.dispatchEvent(new Event('input'));

  buildRecordingsList(transitId, d);
  // ADR-137: populate Gurus / Shishyas lineage sections
  buildLineagePanel(transitId);

  // Callers that are populating rather than navigating (permalink mobile
  // restore, first-visit boot) pass revealPanel:false to keep the drawer shut.
  if (revealPanel && typeof window.setPanelState === 'function') window.setPanelState('MUSICIAN');
}

// ADR-166: rec-filter-row ▶/⊕ buttons — harvest from #recordings-list
(function() {
  var recPlayBtn = document.getElementById('rec-play-all-btn');
  var recEnqBtn  = document.getElementById('rec-enqueue-btn');
  var recList    = document.getElementById('recordings-list');
  if (recPlayBtn) {
    recPlayBtn.addEventListener('click', function(e) {
      e.stopPropagation();
      if (typeof collectQueueItems !== 'function') return;
      var items = collectQueueItems(recList);
      if (items.length && typeof startMediaQueue === 'function') startMediaQueue(items, 0);
    });
  }
  if (recEnqBtn) {
    recEnqBtn.addEventListener('click', function(e) {
      e.stopPropagation();
      if (typeof collectQueueItems !== 'function' || typeof MediaQueue === 'undefined') return;
      MediaQueue.addItems(collectQueueItems(recList));
    });
  }
})();

// ── rec-filter event listener — unified content filter (ADR-178) ─────────────
// Every label inside a row is searchable: lecdems + segment names, subject
// chips, misc recordings, composition/raga groups, playlists, notes. The engine
// lives in panel_components.js (shared by both panels).
// ADR-165 §3 visibility-channel invariant: exclusions are expressed via inline
// style.display only (the engine honours this); never the `hidden` attribute.
document.getElementById('rec-filter').addEventListener('input', function() {
  if (typeof applyPanelContentFilter === 'function') applyPanelContentFilter('musician', this.value);
});

// ── trail-filter event listener — unified content filter (ADR-178) ───────────
// Filters #trail-list plus the lecdem strip and playlist block — the same
// textContent matcher as the musician panel. Inline style.display only
// (ADR-165 §3); collapse keeps owning the `hidden` attribute.
document.getElementById('trail-filter').addEventListener('input', function() {
  if (typeof applyPanelContentFilter === 'function') applyPanelContentFilter('bani', this.value);
});

// ── node tap (two-click: first = focus, second = open panel) ──────────────────
function focusNode(node) {
  _focusedGraphNode = node.id();
  cy.elements().addClass('faded');
  node.removeClass('faded');
  node.connectedEdges().removeClass('faded').addClass('highlighted');
  node.connectedEdges().connectedNodes().removeClass('faded');
  // Zoom + centre on the node's closed neighbourhood (mirrors raga wheel)
  const neighbourhood = node.closedNeighborhood();
  cy.animate({
    fit: { eles: neighbourhood, padding: 80 },
    duration: 500,
    easing: 'ease-in-out-cubic',
  });
}

cy.on('tap', 'node', evt => {
  const node = evt.target;
  if (window.Radio) Radio.onGraphNode(node.id());   // ADR-206 D4.1: a node tap tunes the station

  if (isMobileViewport()) {
    // Mobile: two-tap UX preserved (ADR-044 nudge still shown).
    // First tap focuses + pre-populates the Musician panel silently;
    // second tap reveals it. The panel content is therefore ready the
    // instant the drawer slides in (no perceived lag).
    // Gate on viewport width (not pointer:coarse) so touchscreen laptops
    // running the desktop layout still get the single-tap UX.
    if (_focusedGraphNode === node.id()) {
      if (typeof hideClickNudge === 'function') hideClickNudge();
      if (typeof window.setPanelState === 'function') {
        window.setPanelState('MUSICIAN');
      }
    } else {
      focusNode(node);
      selectNode(node, { revealPanel: false });
      if (typeof showClickNudge === 'function')
        showClickNudge('tap again \u00B7 open musician details');
    }
  } else {
    // Desktop: single-tap focus + open panel immediately (ADR-058)
    focusNode(node);
    selectNode(node);
  }
});

// ── ADR-033: dbltap branches on input modality ──────────────────────────────
// Desktop: dbltap → metadata inspector (ADR-027, no regression)
// Mobile:  dbltap → fit viewport to node (double-tap = zoom, universal pattern)
cy.on('dbltap', 'node', evt => {
  if (isTouchDevice()) {
    cy.animate({ fit: { eles: evt.target, padding: 80 }, duration: 300 });
  } else {
    openMetaInspector('node', evt.target.data());
  }
});

cy.on('dbltap', 'edge', evt => {
  openMetaInspector('edge', evt.target.data());
});

// ── ADR-033: taphold → metadata inspector (mobile expert gesture) ─────────────
cy.on('taphold', 'node', evt => {
  openMetaInspector('node', evt.target.data());
});

cy.on('taphold', 'edge', evt => {
  openMetaInspector('edge', evt.target.data());
});

// ── ADR-027: reflective metadata inspector ────────────────────────────────────
// ADR-033: isTouchDevice guard — true on phones/tablets (pointer: coarse)
function isTouchDevice() {
  return window.matchMedia('(pointer: coarse)').matches;
}

// Mobile-layout viewport (matches the breakpoint used by mobile.js / media_player).
// Used for layout-driven UX choices (e.g. two-tap node reveal) that should
// follow the sidebar layout, not the pointer modality.
function isMobileViewport() {
  return window.matchMedia('(max-width: 768px)').matches;
}

function openMetaInspector(type, dataObj) {
  const inspector = document.getElementById('meta-inspector');
  document.getElementById('mi-title').textContent =
    type + ' · ' + (dataObj.id || '');
  document.getElementById('mi-pre').textContent =
    JSON.stringify(dataObj, null, 2);
  inspector.style.display = 'flex';
}

document.getElementById('mi-close').addEventListener('click', () => {
  document.getElementById('meta-inspector').style.display = 'none';
});

document.getElementById('mi-copy').addEventListener('click', () => {
  const text = document.getElementById('mi-pre').textContent;
  navigator.clipboard.writeText(text).catch(() => {
    // fallback for environments without clipboard API
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.cssText = 'position:fixed;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
  });
});

// ── edge tap (focus only — metadata via double-click / ADR-027) ───────────────
cy.on('tap', 'edge', evt => {
  _focusedGraphNode = null;
  cy.elements().addClass('faded');
  evt.target.removeClass('faded').addClass('highlighted');
  evt.target.source().removeClass('faded');
  evt.target.target().removeClass('faded');
});

// ── ADR-138 D4: transitive edge tap — show transit-musician chip popover ──────
// Creates a floating popover near the click point listing each collapsed transit
// musician as a chip. Each chip opens that musician's panel via
// _openMusicianPanelForTransit (transit nodes are not in the cy graph).
(function () {
  // Build the popover element once; reuse on subsequent taps.
  const _transitPop = document.createElement('div');
  _transitPop.id = 'transit-edge-popover';
  _transitPop.style.cssText = [
    'display:none', 'position:fixed', 'z-index:9999',
    'background:var(--bg-panel)', 'border:1px solid var(--border-strong)',
    'border-radius:6px', 'padding:0.5rem 0.75rem', 'max-width:260px',
    'box-shadow:0 4px 12px rgba(0,0,0,0.4)', 'font-size:0.8rem',
  ].join(';');
  document.body.appendChild(_transitPop);

  // Close on outside click.
  document.addEventListener('click', function (e) {
    if (!_transitPop.contains(e.target)) _transitPop.style.display = 'none';
  }, true);

  cy.on('tap', 'edge[kind = "transitive"]', function (evt) {
    const d = evt.target.data();
    const transitIds    = d.transit      || [];
    const transitNames  = d.transit_names || transitIds;
    _transitPop.innerHTML = '';

    const hdr = document.createElement('div');
    hdr.style.cssText = 'font-size:0.7rem;color:var(--fg-sub);margin-bottom:0.35rem;';
    hdr.textContent = 'Transmitted via';
    _transitPop.appendChild(hdr);

    transitIds.forEach(function (tid, i) {
      const name  = transitNames[i] || tid;
      // Look up era for tinting.
      const rawEl = elements.find(function (e) { return !e.data.source && e.data.id === tid; });
      const eraId = rawEl ? (rawEl.data.era || null) : null;
      const tint  = THEME.eraTintCss(eraId);
      const chip  = document.createElement('span');
      chip.className = 'musician-chip chip-navigable';
      chip.style.setProperty('--chip-era-bg',     tint.bg);
      chip.style.setProperty('--chip-era-border', tint.border);
      chip.textContent = name;
      // ADR-172: transit chips carry the instrument glyph like every other
      // musician chip. Badge first, matching the canonical chip order.
      const _tInstr = rawEl ? (rawEl.data.instrument || null) : null;
      if (_tInstr && typeof makeInstrBadge === 'function') {
        chip.insertBefore(makeInstrBadge(_tInstr, 13, { composer: !!rawEl.data.is_composer }), chip.firstChild);
      }
      chip.title = name + ' \u2014 Open Musician panel';
      chip.style.display = 'inline-block';
      chip.style.margin  = '2px 2px 2px 0';
      chip.style.cursor  = 'pointer';
      chip.addEventListener('click', function (e) {
        e.stopPropagation();
        _transitPop.style.display = 'none';
        _openMusicianPanelForTransit(tid);
      });
      _transitPop.appendChild(chip);
    });

    // Position near the click point, staying within viewport.
    const oe = evt.originalEvent;
    const px = oe.clientX, py = oe.clientY;
    _transitPop.style.display = 'block';
    const pw = _transitPop.offsetWidth  || 200;
    const ph = _transitPop.offsetHeight || 80;
    _transitPop.style.left = (px + 12 + pw > window.innerWidth  ? px - pw - 8  : px + 12) + 'px';
    _transitPop.style.top  = (py + 12 + ph > window.innerHeight ? py - ph - 8  : py + 12) + 'px';
  });
}());

// ── ADR-206 D9.3: the playing halo ───────────────────────────────────────────
// A function of the current queue item; radio.js re-runs it on every queue change.
function _pulseHalo(n, up) {
  if (!n.hasClass('radio-playing')) return;
  n.animate({ style: { 'underlay-opacity': up ? 0.55 : 0.15 } },
            { duration: 900, complete: () => _pulseHalo(n, !up) });
}

window.updateRadioHalo = function () {
  const id = window.Radio ? Radio.playingNode() : null;
  cy.nodes('.radio-playing').forEach(n => {
    if (n.id() === id) return;
    n.stop(true);
    n.removeClass('radio-playing');
    n.removeStyle('underlay-opacity');
  });
  const n = id ? cy.getElementById(id) : null;
  if (n && n.length && !n.hasClass('radio-playing')) {
    n.addClass('radio-playing');
    if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) _pulseHalo(n, false);
  }
  applyZoomLabels();
};

// ── ADR-206 D14: radio selection flow (marching dashes) ──────────────────────
// A function of the graph station, drawn into an SVG overlay above #cy and
// below #cy-labels. Rings outline the selected node / reach; station edges
// carry the current (the whole downstream tree for `lineage`, the direct
// shishya edges for `bani`, Dhanammal's bani for the default station). Radio
// off or the wheel view clears the layer.
let _radioFlowModel = { scope: null, rings: [], edges: [] };

function _radioFlowSvg(tag, attrs) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  if (attrs) Object.keys(attrs).forEach(k => el.setAttribute(k, attrs[k]));
  return el;
}
function _radioFlowZoom() {
  return Math.max(0.75, Math.min(1.4, cy.zoom()));
}
function _radioFlowRadius(node, kind, zoom) {
  return node.renderedWidth() / 2 + (kind === 'primary' ? 9 : 5) * zoom;
}
function _radioFlowEdgeTrim(node, id, scope, zoom) {
  const kind = (scope.primary || []).indexOf(id) >= 0 ? 'primary'
    : ((scope.secondary || []).indexOf(id) >= 0 ? 'secondary' : null);
  return kind ? _radioFlowRadius(node, kind, zoom) + 3 : node.renderedWidth() / 2 + 4;
}
function _radioFlowEdgeD(edge, scope, zoom) {
  const s = edge.source(), t = edge.target();
  const sp = s.renderedPosition(), tp = t.renderedPosition();
  const m = edge.renderedMidpoint();
  const trimS = _radioFlowEdgeTrim(s, s.id(), scope, zoom);
  const trimT = _radioFlowEdgeTrim(t, t.id(), scope, zoom);
  if (![sp.x, sp.y, tp.x, tp.y, m.x, m.y, trimS, trimT].every(Number.isFinite)) return null;
  const dx = tp.x - sp.x, dy = tp.y - sp.y;
  const dist = Math.hypot(dx, dy) || 1;
  const off = ((m.x - (sp.x + tp.x) / 2) * dy -
               (m.y - (sp.y + tp.y) / 2) * dx) / dist;
  if (Math.abs(off) < 1) {
    return 'M ' + (sp.x + dx / dist * trimS).toFixed(2) + ' ' + (sp.y + dy / dist * trimS).toFixed(2) +
           ' L ' + (tp.x - dx / dist * trimT).toFixed(2) + ' ' + (tp.y - dy / dist * trimT).toFixed(2);
  }
  // Reconstruct a quadratic through the rendered midpoint: B(.5) = .25P0 + .5P1 + .25P2.
  const c = { x: 2 * m.x - 0.5 * (sp.x + tp.x), y: 2 * m.y - 0.5 * (sp.y + tp.y) };
  const tsx = c.x - sp.x, tsy = c.y - sp.y, tslen = Math.hypot(tsx, tsy) || 1;
  const ttx = c.x - tp.x, tty = c.y - tp.y, ttlen = Math.hypot(ttx, tty) || 1;
  const p0 = { x: sp.x + tsx / tslen * trimS, y: sp.y + tsy / tslen * trimS };
  const p2 = { x: tp.x + ttx / ttlen * trimT, y: tp.y + tty / ttlen * trimT };
  return 'M ' + p0.x.toFixed(2) + ' ' + p0.y.toFixed(2) +
         ' Q ' + c.x.toFixed(2) + ' ' + c.y.toFixed(2) +
         ' ' + p2.x.toFixed(2) + ' ' + p2.y.toFixed(2);
}
function _clearRadioGraphFlow(svg) {
  if (svg) { svg.replaceChildren(); svg.style.display = 'none'; }
  _radioFlowModel = { scope: null, rings: [], edges: [] };
}
window.renderRadioGraphFlow = function () {
  const svg = document.getElementById('cy-radio-flow');
  if (!svg) return;
  const cyEl = document.getElementById('cy');
  const hidden = (cyEl && cyEl.style.display === 'none') ||
    (typeof currentView !== 'undefined' && currentView !== 'graph');
  if (!window.Radio || !Radio.on || hidden) return _clearRadioGraphFlow(svg);
  const scope = Radio.flowScope ? Radio.flowScope() : null;
  if (!scope) return _clearRadioGraphFlow(svg);
  svg.replaceChildren();
  svg.style.display = '';
  const edgesG = _radioFlowSvg('g', { 'pointer-events': 'none' });
  const ringsG = _radioFlowSvg('g', { 'pointer-events': 'none' });
  svg.appendChild(edgesG);
  svg.appendChild(ringsG);
  const model = { scope, rings: [], edges: [] };
  const edgeNodes = new Set(scope.edgeNodes || []);
  if (edgeNodes.size > 1) {
    cy.edges().forEach(edge => {
      const sid = edge.source().id(), tid = edge.target().id();
      if (!edgeNodes.has(sid) || !edgeNodes.has(tid)) return;
      const base = _radioFlowSvg('path', {
        fill: 'none', stroke: THEME.accent, 'stroke-width': 1.1, opacity: 0.3,
        'pointer-events': 'none',
      });
      const dash = _radioFlowSvg('path', {
        fill: 'none', stroke: THEME.accentSelect, 'stroke-width': 1.8, opacity: 0.95,
        class: 'radio-flow-dash', 'stroke-linecap': 'round', 'pointer-events': 'none',
      });
      edgesG.appendChild(base);
      edgesG.appendChild(dash);
      model.edges.push({ edge, base, dash });
    });
  }
  const addRing = (id, kind) => {
    const node = cy.getElementById(id);
    if (!node || !node.length) return;
    const base = _radioFlowSvg('circle', {
      fill: 'none', stroke: THEME.accent, 'stroke-width': 1.2, opacity: 0.35,
      'pointer-events': 'none',
    });
    const dash = _radioFlowSvg('circle', {
      fill: 'none', stroke: THEME.accentSelect, 'stroke-width': 1.8, opacity: 0.95,
      class: 'radio-flow-dash', 'pointer-events': 'none',
    });
    ringsG.appendChild(base);
    ringsG.appendChild(dash);
    model.rings.push({ node, id, kind, base, dash });
  };
  (scope.secondary || []).forEach(id => addRing(id, 'secondary'));
  (scope.primary || []).forEach(id => addRing(id, 'primary'));
  _radioFlowModel = model;
  _syncRadioGraphFlow();
};
function _syncRadioGraphFlow() {
  const svg = document.getElementById('cy-radio-flow');
  if (!svg || svg.style.display === 'none' || !_radioFlowModel.scope) return;
  const zoom = _radioFlowZoom();
  if (!Number.isFinite(zoom)) return;
  _radioFlowModel.rings.forEach(r => {
    const p = r.node.renderedPosition();
    const radius = _radioFlowRadius(r.node, r.kind, zoom);
    if (![p.x, p.y, radius].every(Number.isFinite)) return;
    [r.base, r.dash].forEach(el => {
      el.setAttribute('cx', p.x.toFixed(2));
      el.setAttribute('cy', p.y.toFixed(2));
      el.setAttribute('r', radius.toFixed(2));
    });
  });
  _radioFlowModel.edges.forEach(e => {
    const d = _radioFlowEdgeD(e.edge, _radioFlowModel.scope, zoom);
    if (!d) return;
    e.base.setAttribute('d', d);
    e.dash.setAttribute('d', d);
  });
}
cy.on('layoutstop', scheduleCyChipSync);
cy.on('resize', scheduleCyChipSync);

// ── background tap ────────────────────────────────────────────────────────────
cy.on('tap', evt => {
  if (evt.target !== cy) return;
  // If the full-mobile player is open, this tap means the user wants to keep exploring —
  // collapse the player only, leave graph/panel state untouched.
  if (typeof window._collapseMobilePlayer === 'function' &&
      document.querySelector('.media-player.full-mobile')) {
    window._collapseMobilePlayer(false);
    return;
  }
  _focusedGraphNode = null;
  _canvasFocusNodeId = null;  // restore Trinity + Vina Dhanammal as the lit anchors
  if (window.Radio) Radio.onGraphBackground();   // ADR-206 D4.3: back to the default station
  cy.elements().removeClass('faded highlighted');
  // The musician panel is sticky: dismissing the canvas must not clear its
  // subject, hide its recordings, or restore the ADR-086 empty-panel tutorial.
  var _lgPopBgTap = document.getElementById('lineage-popup');
  if (_lgPopBgTap) _lgPopBgTap.style.display = 'none';
  document.getElementById('edge-info').style.display = 'none';
  // Note: era/instrument dropdown filters are intentionally NOT cleared on background tap —
  // they are a persistent selection the user must clear explicitly via the Clear button.
  applyZoomLabels();
  // ADR-034: dismiss bottom sheet on mobile when canvas background is tapped
  if (typeof dismissBottomSheet === 'function') dismissBottomSheet();
});

// ── Panel reset — exposed for the reset button in #musician-panel h3 ─────────
window.clearMusicianPanel = function () {
  _focusedGraphNode = null;
  _currentPanelNodeId = null;
  _canvasFocusNodeId = null;
  cy.elements().removeClass('faded highlighted');
  document.getElementById('node-name').textContent          = '—';
  document.getElementById('node-wiki-link').style.display   = 'none';
  document.getElementById('musician-panel').classList.add('panel-empty');
  document.getElementById('rec-filter').value               = '';
  document.getElementById('node-info').style.display        = 'block';
  var _lgReset = document.getElementById('lineage-popup-btn');
  if (_lgReset) { _lgReset.style.display = 'none'; _lgReset.onclick = null; }
  var _lgPopReset = document.getElementById('lineage-popup');
  if (_lgPopReset) _lgPopReset.style.display = 'none';
  document.getElementById('recordings-panel').style.display = 'none';
  document.getElementById('edge-info').style.display        = 'none';
  if (typeof window.showPanelTutorial === 'function') window.showPanelTutorial('musician');
  if (typeof clearAllChipFilters === 'function') clearAllChipFilters();
  if (typeof applyZoomLabels === 'function') applyZoomLabels();
};

// ── Trinity triangle layout ─────────────────────────────────────────────────────
// Places the three Trinity composers at equilateral triangle vertices, locks
// them, then re-runs cose so all other nodes cluster around the anchors.
// Radius is computed from the current container size so the triangle fills the
// viewport; after the layout settles, cy.fit() is called to maximise real estate.
// Vertex angles (y-axis points DOWN in Cytoscape, so −π/2 = top)
const _TRINITY_VERTS = {
  tyagaraja:            -Math.PI / 2,                       // top
  muthuswami_dikshitar: -Math.PI / 2 + (2 * Math.PI / 3),  // bottom-right
  shyama_shastri:       -Math.PI / 2 + (4 * Math.PI / 3),  // bottom-left
};

function applyTrinityTriangleLayout() {
  cy.nodes().unlock();

  const R  = 550;   // triangle circumradius
  const cx = 0, cy_ = 0;

  const CENTRE_ID  = 'vina_dhanammal';
  const _anchorIds = new Set([...TRINITY_IDS, CENTRE_ID]);

  // ── Fixed anchor positions ────────────────────────────────────────────────
  const anchorPos = {};
  TRINITY_IDS.forEach(id => {
    const a = _TRINITY_VERTS[id];
    anchorPos[id] = { x: cx + R * Math.cos(a), y: cy_ + R * Math.sin(a) };
    cy.getElementById(id).position(anchorPos[id]).lock();
  });
  const cp = cy.getElementById(CENTRE_ID);
  if (cp.length) {
    anchorPos[CENTRE_ID] = { x: cx, y: cy_ };
    cp.position({ x: cx, y: cy_ }).lock();
  }

  // ── BFS ordering so students land near their guru ─────────────────────────
  const ordered = [];
  const bfsVisited = new Set(_anchorIds);
  const bfsQ = [...TRINITY_IDS];
  while (bfsQ.length) {
    const id = bfsQ.shift();
    cy.getElementById(id).connectedEdges().connectedNodes().forEach(nb => {
      const nid = nb.id();
      if (!bfsVisited.has(nid)) {
        bfsVisited.add(nid);
        ordered.push(nid);
        bfsQ.push(nid);
      }
    });
  }
  cy.nodes().forEach(n => { if (!bfsVisited.has(n.id())) ordered.push(n.id()); });

  // ── Poisson disc sampling within the circumscribed circle ─────────────────
  // Each node tries MAX_TRIES random positions and picks the first that is
  // at least MIN_DIST from every already-placed node.  This guarantees spacing
  // without any physics.  Fallback: golden-angle spiral from centre.
  const MIN_DIST  = 44;   // min gap between any two nodes (graph units)
  const MAX_TRIES = 60;
  const placed    = Object.values(anchorPos);  // collision check includes anchors
  const positions = { ...anchorPos };

  ordered.forEach(nid => {
    let pos = null;
    for (let t = 0; t < MAX_TRIES; t++) {
      const a  = Math.random() * 2 * Math.PI;
      const r  = R * Math.sqrt(Math.random());   // uniform-area distribution
      const px = cx + r * Math.cos(a);
      const py = cy_ + r * Math.sin(a);
      let ok = true;
      for (const p of placed) {
        const dx = px - p.x, dy = py - p.y;
        if (dx * dx + dy * dy < MIN_DIST * MIN_DIST) { ok = false; break; }
      }
      if (ok) { pos = { x: px, y: py }; break; }
    }
    if (!pos) {
      // Fallback: golden-angle spiral — guaranteed non-overlapping for large n
      const i  = placed.length;
      const r  = MIN_DIST * Math.sqrt(i);
      const a  = i * (137.508 * Math.PI / 180);
      pos = { x: cx + r * Math.cos(a), y: cy_ + r * Math.sin(a) };
    }
    positions[nid] = pos;
    placed.push(pos);
  });

  // ── Preset layout — no physics, pure position assignment ─────────────────
  cy.style().selector('edge[kind = "transitive"]')
    .style({ 'control-point-distances': 30 }).update();

  cy.layout({
    name: 'preset',
    positions: node => positions[node.id()] || { x: cx, y: cy_ },
    animate: true,
    animationDuration: 800,
    fit: true,
    padding: 60,
  }).on('layoutstop', () => {
    cy.fit(undefined, 60);
    if (typeof applyZoomLabels === 'function') applyZoomLabels();
  }).run();
}

// ── controls ──────────────────────────────────────────────────────────────────
function relayout() {
  if (currentLayout === 'timeline') { applyTimelineLayout(); return; }
  // Trinity is the base graph state — always re-run the trinity layout.
  currentLayout = 'trinity';
  applyTrinityTriangleLayout();
}

// ── Auto-relayout on browser resize ───────────────────────────────────────────
(function () {
  let _resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(_resizeTimer);
    _resizeTimer = setTimeout(() => {
      cy.resize();
      if (currentView === 'graph') relayout();
    }, 400);
  });
})();

