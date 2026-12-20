// ── ADR-206: radio mode — tune the wheel and the parampara into a queue ───────
// `window.Radio` owns the station state, the seeded sampler and the tune-in
// append. Views reach it only through guarded hooks (`window.Radio && …`), and
// it reaches the rest of the app through `TrackIndex`, `MediaQueue` and
// `melasForFacet`. Loads after search.js (TrackIndex) and before roles.js.
//
// Pure pieces (no DOM, no globals beyond the three above):
//   Radio.sample(pool, n, seed, view, context)   — D6 seeded hierarchy walk
//   Radio.pool(station?)                          — D3.5 / D4 pool of TrackIndex entries
(function () {
  'use strict';

  const SIZES = [25, 50, 100, 200];
  const SIZE_KEY = 'bf.radio.size';
  const REPLACE_KEY = 'bf.radio.replace';
  const SPACING_WINDOW = 10;     // no composition repeats within this many tracks
  const MAX_PER_CONCERT = 2;     // per tune-in
  const DRAW_TRIES = 25;         // attempts per slot before the spacing rules relax
  // Legacy keep-tuned rounds: links shared before Replace mode replay `k` rounds
  // of this size. New queues never emit `k` > 0 (see Radio.replayShare).
  const LEGACY_ROUND_ADD = 20;

  // ── Seeded PRNG ────────────────────────────────────────────────────────────
  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function freshSeed() { return (Math.random() * 4294967296) >>> 0; }
  // Seed of keep-tuned round r (round 0 is the initial tune-in itself).
  function roundSeed(seed, round) {
    if (!round) return seed >>> 0;
    return Math.imul((seed ^ Math.imul(round, 0x9E3779B1)) >>> 0, 0x85EBCA6B) >>> 0;
  }

  // ── D6: the sampler ────────────────────────────────────────────────────────
  // Builds a branch tree (wheel: mela → raga → composition → rendition; graph:
  // lead → composition → rendition), then draws one rendition at a time:
  // uniformly among the branches that still hold tracks at every level. A track
  // with no composition is its own leaf. Pure and deterministic for a given
  // (pool order, n, seed, view, context).
  //   context = { comps: [last composition ids], lead, queued: Set<key>|Array }
  function sample(pool, n, seed, view, context) {
    const ctx = context || {};
    const queued = new Set(ctx.queued || []);
    const rnd = mulberry32(seed >>> 0);
    const wheel = view !== 'graph';
    const root = new Map();
    let left = 0;
    (pool || []).forEach((e, i) => {
      const f = e.facets;
      if (queued.has(f.key)) return;
      const path = wheel
        ? [f.melaNum || 0, f.ragaId || '', f.compositionId || ('\u0000' + i)]
        : [f.lead || '', f.compositionId || ('\u0000' + i)];
      let node = root;
      path.forEach((k, depth) => {
        let next = node.get(k);
        if (!next) { next = depth === path.length - 1 ? [] : new Map(); node.set(k, next); }
        node = next;
      });
      node.push(e);
      left++;
    });

    const out = [];
    const recentComps = (ctx.comps || []).slice(-SPACING_WINDOW);
    let lastLead = ctx.lead || null;
    const perConcert = new Map();
    const total = Math.min(Math.max(0, n | 0), left);

    function draw() {                      // one random walk root → leaf; returns the chain
      const chain = [];
      let node = root;
      for (;;) {
        const keys = Array.from(node.keys());
        const k = keys[Math.floor(rnd() * keys.length)];
        chain.push([node, k]);
        const next = node.get(k);
        if (Array.isArray(next)) {
          const e = next[Math.floor(rnd() * next.length)];
          return { chain, leaf: next, entry: e };
        }
        node = next;
      }
    }
    function acceptable(e) {
      const f = e.facets;
      if (f.compositionId && recentComps.indexOf(f.compositionId) >= 0) return false;
      if (f.lead && f.lead === lastLead) return false;
      if ((perConcert.get(f.concertKey) || 0) >= MAX_PER_CONCERT) return false;
      return true;
    }

    while (out.length < total) {
      let pick = draw();
      for (let t = 1; t < DRAW_TRIES && !acceptable(pick.entry); t++) pick = draw();
      const e = pick.entry;
      out.push(e);
      pick.leaf.splice(pick.leaf.indexOf(e), 1);
      for (let d = pick.chain.length - 1; d >= 0; d--) {   // prune emptied branches
        const [node, k] = pick.chain[d];
        const child = node.get(k);
        if ((Array.isArray(child) ? child.length : child.size) === 0) node.delete(k);
        else break;
      }
      const f = e.facets;
      recentComps.push(f.compositionId || null);
      if (recentComps.length > SPACING_WINDOW) recentComps.shift();
      lastLead = f.lead || null;
      perConcert.set(f.concertKey, (perConcert.get(f.concertKey) || 0) + 1);
    }
    return out;
  }

  // ── Stations ───────────────────────────────────────────────────────────────
  const Radio = {
    on: false,
    wheel: { facets: [] },
    graph: { node: null, reach: null },
    size: 100,
    // D7 amendment: Tune in replaces the queue (and plays from its first item)
    // when true, appends when false. On by default; persisted like `size`.
    replace: true,
    lastStation: null,
    sample,
    SIZES,
  };
  try {
    const saved = parseInt(window.localStorage.getItem(SIZE_KEY), 10);
    if (SIZES.indexOf(saved) >= 0) Radio.size = saved;
    const rep = window.localStorage.getItem(REPLACE_KEY);
    if (rep !== null) Radio.replace = rep === 'true';
  } catch (e) { /* storage unavailable: keep the defaults */ }

  Radio.setSize = function (n) {
    if (SIZES.indexOf(n) < 0) return;
    Radio.size = n;
    try { window.localStorage.setItem(SIZE_KEY, String(n)); } catch (e) { /* ignore */ }
  };

  Radio.setReplace = function (on) {
    Radio.replace = !!on;
    try { window.localStorage.setItem(REPLACE_KEY, String(Radio.replace)); } catch (e) { /* ignore */ }
  };

  // `currentView` is the app's script-scope view selector (raga_wheel.js).
  Radio.view = function () {
    return (typeof currentView !== 'undefined' && currentView === 'raga') ? 'wheel' : 'graph';
  };

  // D3.5 — the wheel pool: every TrackIndex entry whose mela lies in the
  // intersection of the facets' mela sets, restricted by raga / composition.
  function wheelPool(facets) {
    const entries = window.TrackIndex ? window.TrackIndex.entries() : [];
    let melas = null;
    let ragaId = null, compId = null;
    (facets || []).forEach(f => {
      const set = f.melas instanceof Set ? f.melas : new Set(f.melas);
      melas = melas ? new Set(Array.from(melas).filter(m => set.has(m))) : set;
      if (f.ragaId) ragaId = f.ragaId;
      if (f.compId) compId = f.compId;
    });
    return entries.filter(e => {
      const f = e.facets;
      if (!f.melaNum) return false;
      if (melas && !melas.has(f.melaNum)) return false;
      if (ragaId && f.ragaId !== ragaId) return false;
      if (compId && f.compositionId !== compId) return false;
      return true;
    });
  }

  // ── D4: graph stations — a person, their reach, and the canvas filters ─────
  const TRIO = ['tyagaraja', 'muthuswami_dikshitar', 'shyama_shastri'];
  const DEFAULT_ANCHOR = 'vina_dhanammal';
  const REACH_NOUN = { recordings: 'recordings', bani: 'bani', lineage: 'lineage',
                       compositions: 'compositions' };

  // Musician data by id: the canvas node first, then the raw elements (transit
  // musicians are not on the canvas but still lead tracks).
  function musicianData(id) {
    if (!id) return null;
    if (typeof cy !== 'undefined' && cy && cy.getElementById) {
      const n = cy.getElementById(id);
      if (n && n.length) return n.data();
    }
    if (typeof elements !== 'undefined') {
      const el = elements.find(e => e.data && e.data.source === undefined && e.data.id === id);
      if (el) return el.data;
    }
    return null;
  }
  function directShishyas(id) {
    return (typeof shishyasOf === 'function' ? shishyasOf(id) : []).map(d => d.id);
  }
  function lineageOf(id) {            // the person plus everyone downstream
    const seen = new Set([id]);
    const stack = [id];
    while (stack.length) {
      directShishyas(stack.pop()).forEach(x => { if (!seen.has(x)) { seen.add(x); stack.push(x); } });
    }
    return seen;
  }
  // The musician ids a reach follows (D4.1); null for `compositions`.
  function reachSet(id, reach) {
    if (reach === 'recordings') return new Set([id]);
    if (reach === 'bani') return new Set([id].concat(directShishyas(id)));
    if (reach === 'lineage') return lineageOf(id);
    return null;
  }
  function composerOf(id) {
    const d = musicianData(id);
    return d && d.is_composer ? (d.composer_id || d.id) : null;
  }
  function defaultReach(id) {
    if (composerOf(id)) return 'compositions';
    return directShishyas(id).length ? 'bani' : 'recordings';
  }

  function entryMatches(e, id, reach) {
    const f = e.facets;
    if (reach === 'compositions') return !!f.composerId && f.composerId === composerOf(id);
    const set = reachSet(id, reach);
    return f.performers.some(p => set.has(p));
  }
  // The canvas Era / Instrument dropdowns, read live.
  function filterNames() {
    const af = (typeof activeFilters !== 'undefined') ? activeFilters : null;
    return {
      era:   af ? Array.from(af.era).sort() : [],
      instr: af ? Array.from(af.instrument).sort() : [],
    };
  }
  // D4.2: Era and Instrument are the LEAD performer's.
  function passesFilters(e, era, instr) {
    if (!era.length && !instr.length) return true;
    const d = musicianData(e.facets.lead);
    if (!d) return false;
    if (era.length && era.indexOf(d.era) < 0) return false;
    if (instr.length && instr.indexOf(d.instrument) < 0) return false;
    return true;
  }
  function graphPool(st) {
    const entries = window.TrackIndex ? window.TrackIndex.entries() : [];
    const era = st.era || [], instr = st.instr || [];
    return entries.filter(e => {
      if (st.node) {
        if (!entryMatches(e, st.node, st.reach)) return false;
      } else if (TRIO.indexOf(e.facets.composerId) < 0 &&
                 !entryMatches(e, DEFAULT_ANCHOR, 'bani')) {
        return false;                                   // D4.3: the default station
      }
      return passesFilters(e, era, instr);
    });
  }

  // D4.1: the reaches that apply to a node, each with its live count (the strip's
  // reach menu). `lineage` only appears when it is larger than the direct bani.
  Radio.reaches = function (id) {
    const out = [];
    const count = r => graphPool({ node: id, reach: r, era: [], instr: [] }).length;
    out.push({ id: 'recordings', label: 'Their own recordings', count: count('recordings') });
    const bani = reachSet(id, 'bani');
    if (bani.size > 1) {
      out.push({ id: 'bani', count: count('bani'),
                 label: 'Their bani: them and ' + (bani.size - 1) + ' direct shishya'
                        + (bani.size === 2 ? '' : 's') });
    }
    const lin = lineageOf(id);
    if (lin.size > bani.size) {
      out.push({ id: 'lineage', count: count('lineage'),
                 label: 'Whole lineage: ' + (lin.size - 1) + ' musicians downstream' });
    }
    if (composerOf(id)) {
      out.unshift({ id: 'compositions', label: 'Their compositions, by any performer',
                    count: count('compositions') });
    }
    return out;
  };

  // The node the halo marks (the current queue item's lead), radio on or off.
  Radio.playingNode = function () {
    const cur = (typeof MediaQueue !== 'undefined' && MediaQueue.active && MediaQueue.index >= 0)
      ? MediaQueue.items[MediaQueue.index] : null;
    return (cur && cur.meta && cur.meta.nodeId) || null;
  };

  Radio.onGraphNode = function (id) {
    if (!Radio.on || !id) return;
    Radio.graph.node = id;
    Radio.graph.reach = defaultReach(id);
    Radio._changed();
  };
  Radio.setReach = function (reach) {
    if (!Radio.graph.node || !REACH_NOUN[reach]) return;
    Radio.graph.reach = reach;
    Radio._changed();
  };
  // ADR-206 D14: the ids whose boundaries/edges carry the radio flow in the
  // graph view. `edgeNodes` is the set of musicians whose internal edges animate
  // (lineage reach animates the whole downstream tree; recordings/compositions
  // have no edges). Returned as plain arrays so node tests can inspect it.
  Radio.flowScope = function () {
    if (!Radio.on) return null;
    const st = Radio.station();
    if (st.view !== 'graph') return null;
    if (!st.node) {
      const anchorBani = [DEFAULT_ANCHOR].concat(directShishyas(DEFAULT_ANCHOR));
      return { primary: TRIO.concat([DEFAULT_ANCHOR]), secondary: [], edgeNodes: anchorBani };
    }
    if (st.reach === 'bani') {
      const set = Array.from(reachSet(st.node, 'bani'));
      return { primary: [st.node], secondary: set.filter(id => id !== st.node), edgeNodes: set };
    }
    if (st.reach === 'lineage') {
      return { primary: [st.node], secondary: [], edgeNodes: Array.from(lineageOf(st.node)) };
    }
    return { primary: [st.node], secondary: [], edgeNodes: [] };
  };
  // D4.3: a canvas background tap returns to the default station.
  Radio.onGraphBackground = function () {
    if (!Radio.on || !Radio.graph.node) return;
    Radio.graph.node = null; Radio.graph.reach = null;
    Radio._changed();
  };

  function stationLabel(view, facets, st) {
    if (view === 'wheel') {
      return (facets && facets.length) ? facets.map(f => f.label).join(' \u2229 ') : 'Whole wheel';
    }
    if (!st.node) return 'Trinity and Veenai Dhanammal';
    const d = musicianData(st.node);
    return ((d && d.label) || st.node.replace(/_/g, ' ')) + "'s " + REACH_NOUN[st.reach];
  }
  function stationId(view, facets, st) {
    if (view === 'wheel') {
      return 'w:' + ((facets && facets.length)
        ? facets.map(f => f.kind + (f.compId || f.ragaId || f.val)).join('.') : 'all');
    }
    return 'g:' + (st.node ? st.node + ':' + st.reach : 'default')
      + ':' + st.era.join(',') + ':' + st.instr.join(',');
  }

  // The live station of the view you're in: a plain, serialisable snapshot.
  Radio.station = function () {
    const view = Radio.view();
    if (view === 'wheel') {
      const facets = Radio.wheel.facets.slice();
      return { view, id: stationId(view, facets), label: stationLabel(view, facets), facets };
    }
    const f = filterNames();
    const st = { view, facets: [], node: Radio.graph.node, reach: Radio.graph.reach,
                 era: f.era, instr: f.instr };
    st.id = stationId(view, null, st);
    st.label = stationLabel(view, null, st);
    return st;
  };

  Radio.pool = function (station) {
    const st = station || Radio.station();
    return st.view === 'wheel' ? wheelPool(st.facets) : graphPool(st);
  };

  // ── D3: wheel facets — narrow if they fit, restart if they don't ───────────
  // A facet is {kind, val, label, color, melas:Set<1..72>, ragaId?, compId?}.
  // Slots: madhyama, cakra, riga, dani, and one shared `mrc` slot for the
  // mela → raga → composition refinement chain.
  const PAIRS = [[1, 1], [1, 2], [1, 3], [2, 2], [2, 3], [3, 3]];   // ri-ga / da-ni
  const SUB = ['\u2080', '\u2081', '\u2082', '\u2083'];
  const SLOT = { madhyama: 'madhyama', cakra: 'cakra', riga: 'riga', dani: 'dani',
                 mela: 'mrc', raga: 'mrc', comp: 'mrc' };

  function melaOfRaga(ragaId) {
    if (!ragaId || typeof ragas === 'undefined') return 0;
    const r = ragas.find(x => x.id === ragaId);
    if (!r) return 0;
    if (r.melakarta) return r.melakarta;
    const p = r.parent_raga ? ragas.find(x => x.id === r.parent_raga) : null;
    return (p && p.melakarta) || 0;
  }
  function melaSetOf(n) { return new Set(n ? [n] : []); }

  // Build a facet for a ring/card click; null when the value is unknown.
  function makeFacet(kind, val) {
    const melasFor = window.melasForFacet;
    const sw = (typeof THEME !== 'undefined' && THEME.swara) || {};
    const accent = (typeof THEME !== 'undefined' && THEME.accent) || null;
    const muted = (typeof THEME !== 'undefined' && THEME.fgMuted) || null;
    const f = { kind, val, label: '', color: accent, melas: new Set() };
    if (kind === 'madhyama') {
      f.label = 'M' + SUB[val]; f.color = sw['M' + val] || accent;
      f.melas = new Set(melasFor('madhyama', val));
    } else if (kind === 'cakra') {
      const names = (typeof CAKRA_NAMES !== 'undefined') ? CAKRA_NAMES : null;
      f.label = 'Cakra ' + ((names && names[val <= 6 ? val : val - 6]) || val);
      f.color = muted; f.melas = new Set(melasFor('cakra', val));
    } else if (kind === 'riga') {
      const [ri, ga] = PAIRS[val] || [];
      if (!ri) return null;
      f.label = 'R' + SUB[ri] + 'G' + SUB[ga]; f.color = sw['G' + ga] || accent;
      f.melas = new Set(melasFor('riga', val));
    } else if (kind === 'dani') {
      const [da, ni] = PAIRS[val] || [];
      if (!da) return null;
      f.label = 'D' + SUB[da] + 'N' + SUB[ni]; f.color = sw['N' + ni] || accent;
      f.melas = new Set(melasFor('dani', val));
    } else if (kind === 'mela') {
      const n = parseInt(val, 10);
      if (!(n >= 1 && n <= 72)) return null;
      const r = (typeof ragas !== 'undefined') ? ragas.find(x => x.melakarta === n) : null;
      f.val = n; f.label = r ? r.name : 'Mela ' + n; f.melas = melaSetOf(n);
    } else if (kind === 'raga') {
      const r = (typeof ragas !== 'undefined') ? ragas.find(x => x.id === val) : null;
      if (!r) return null;
      f.label = r.name; f.ragaId = r.id; f.melas = melaSetOf(melaOfRaga(r.id));
    } else if (kind === 'comp') {
      const c = (typeof compositions !== 'undefined') ? compositions.find(x => x.id === val) : null;
      if (!c) return null;
      f.label = c.title || c.id; f.compId = c.id; f.melas = melaSetOf(melaOfRaga(c.raga_id));
    } else {
      return null;
    }
    return f;
  }

  // The mela numbers every facet agrees on; null for an empty station.
  function intersect(facets) {
    let out = null;
    (facets || []).forEach(f => {
      const set = f.melas instanceof Set ? f.melas : new Set(f.melas);
      out = out ? new Set(Array.from(out).filter(m => set.has(m))) : new Set(set);
    });
    return out;
  }

  // D3.1: a same-slot facet is replaced; if the rest no longer intersect with the
  // newcomer, start over with just the newcomer.
  function applyFacet(facets, facet) {
    const next = (facets || []).filter(f => SLOT[f.kind] !== SLOT[facet.kind]).concat(facet);
    const set = intersect(next);
    return (set && set.size) ? next : [facet];
  }

  Radio.makeFacet = makeFacet;
  Radio.applyFacet = applyFacet;
  Radio.facetMelas = function (facets) {
    const set = intersect(facets === undefined ? Radio.wheel.facets : facets);
    if (set) return set;
    const all = new Set();
    for (let m = 1; m <= 72; m++) all.add(m);
    return all;
  };
  // ADR-206 D14: contiguous mela runs for the wheel's flowing boundary.
  // Returns [{a0, a1}] in degrees; wraps across 0° so {72, 1} is one run.
  Radio.melaRuns = function (melaSet) {
    const arr = Array.from(melaSet || []).sort((a, b) => a - b);
    if (!arr.length) return [];
    const runs = [];
    let start = arr[0], prev = arr[0];
    for (let i = 1; i < arr.length; i++) {
      if (arr[i] === prev + 1) { prev = arr[i]; continue; }
      runs.push([start, prev]);
      start = arr[i]; prev = arr[i];
    }
    runs.push([start, prev]);
    if (runs.length > 1 && runs[0][0] === 1 && runs[runs.length - 1][1] === 72) {
      const last = runs.pop();
      const first = runs.shift();
      runs.push([last[0], first[1] + 72]);
    }
    return runs.map(([a, b]) => ({ a0: (a - 1) * 5, a1: b * 5 }));
  };

  Radio.toggle = function (on) {
    Radio.on = on === undefined ? !Radio.on : !!on;
    Radio._changed();
    return Radio.on;
  };

  // ADR-206 D14: which WDP boxes/chips carry the wheel's marching boundary.
  // The ring flow traces the mela runs; this names the live selection chain
  // (mela card -> selected raga chip + composition card -> active composition
  // row + recordings card) so the wire bounds what actually feeds the filter.
  // `ui` is the live WDP DOM booleans.
  Radio.wheelBoxScope = function (ui, facets) {
    if (!Radio.on) return [];
    const fs = facets === undefined ? Radio.wheel.facets : facets;
    const mrc = (fs || []).find(f => f.kind === 'mela' || f.kind === 'raga' || f.kind === 'comp');
    if (!mrc || !ui || !ui.detailOpen) return [];
    if (ui.activeRow) return ui.recOpen ? ['comp-row', 'rec-panel'] : ['comp-row'];
    if (ui.chipSelected) return ui.compOpen ? ['raga-chip', 'comp-panel'] : ['raga-chip'];
    return ['detail-panel'];
  };

  // Everything that depends on the station redraws through here.
  Radio._changed = function () {
    if (typeof window.renderRadioDial === 'function') window.renderRadioDial();
    if (typeof window.renderRadioWheelFlow === 'function') window.renderRadioWheelFlow();
    if (typeof window.renderRadioWheelBoxFlow === 'function') window.renderRadioWheelBoxFlow();
    if (typeof window.renderRadioGraphFlow === 'function') window.renderRadioGraphFlow();
  };
  // switchView: each view keeps its own station; redraw the strip for this one.
  Radio.onViewChange = function () { Radio._changed(); };

  // A wheel redraw (view refit, player dock) resets the light-up; put the
  // station's selection back so the wheel keeps showing what radio will play.
  Radio.relightWheel = function () {
    if (!Radio.on || typeof window._lightUpMelas !== 'function') return;
    const set = intersect(Radio.wheel.facets);
    if (!set || set.size < 2) return;
    const last = Radio.wheel.facets[Radio.wheel.facets.length - 1];
    window._lightUpMelas(Array.from(set), last.color);
  };

  // D3.2 / D3.3: a user click on a wheel ring or card edits the station. The
  // programmatic clicks of sync/refit/permalink run under _wheelPreviewNoPanel
  // and never do.
  Radio.onWheelFacet = function (kind, val) {
    if (!Radio.on || window._wheelPreviewNoPanel) return;
    const facet = makeFacet(kind, val);
    if (!facet) return;
    Radio.wheel.facets = applyFacet(Radio.wheel.facets, facet);
    // The wheel lights what the station selects, not just the last ring clicked
    // (a lone mela keeps the mela handler's own spine light-up).
    const set = intersect(Radio.wheel.facets);
    if (set.size > 1 && typeof window._lightUpMelas === 'function') {
      window._lightUpMelas(Array.from(set), facet.color);
    }
    Radio._changed();
  };
  Radio.removeFacet = function (kind) {
    Radio.wheel.facets = Radio.wheel.facets.filter(f => f.kind !== kind);
    if (!Radio.wheel.facets.length && typeof window._clearWheelLightUp === 'function') {
      window._clearWheelLightUp();
    } else {
      Radio.relightWheel();
    }
    Radio._changed();
  };
  // D3.1: a click on the wheel background clears the station to "Whole wheel".
  Radio.onWheelBackground = function () {
    if (!Radio.on || !Radio.wheel.facets.length) return;
    Radio.wheel.facets = [];
    Radio._changed();
  };

  // ── D9: the dial and the needle ────────────────────────────────────────────
  // Per-mela track counts in the live wheel pool, for the dial's tick lengths.
  Radio.dialData = function () {
    if (!Radio.on) return null;
    const counts = {};
    let max = 0;
    wheelPool(Radio.wheel.facets).forEach(e => {
      const m = e.facets.melaNum;
      counts[m] = (counts[m] || 0) + 1;
      if (counts[m] > max) max = counts[m];
    });
    return { melas: Radio.facetMelas(), counts, max };
  };

  // The mela (1..72) of a queue item, from its raga; 0 when it has none.
  Radio.melaOfItem = function (item) {
    return melaOfRaga(item && item.meta && item.meta.ragaId);
  };
  // What the needle should show: { mela, playing } or null.
  Radio.needleState = function () {
    if (typeof MediaQueue === 'undefined' || !MediaQueue.active || MediaQueue.index < 0) return null;
    const mela = Radio.melaOfItem(MediaQueue.items[MediaQueue.index]);
    if (!mela) return null;
    return { mela, playing: typeof _isCurrentPlaying === 'function' ? !!_isCurrentPlaying() : false };
  };

  // ── D7 (amended): tune in — replace the queue, or append a seeded draw ────
  function queueKey(it) {
    return (it.media ? mediaKey(it.media) : '') + '@' + (it.startSeconds || 0);
  }
  function queueContext() {
    const items = (typeof MediaQueue !== 'undefined' && MediaQueue.items) || [];
    const tail = items.slice(-SPACING_WINDOW);
    const last = items[items.length - 1];
    return {
      comps: tail.map(it => (it.meta && it.meta.compositionId) || null),
      lead: (last && last.meta && last.meta.nodeId) || null,
      queued: items.map(queueKey),
    };
  }
  let _draws = 0;
  function tagged(entries, station, drawId) {
    return entries.map(e => {
      const it = e.item;
      return Object.assign({}, it, {
        meta: Object.assign({}, it.meta, { radio: station.id, radioDraw: drawId }),
      });
    });
  }
  function toast(msg, undo) {
    if (typeof showCopyLinkToast === 'function') {
      showCopyLinkToast(msg, undo ? { action: { label: 'Undo', onClick: undo } } : undefined);
    }
  }
  function undoDraw(drawId) {
    MediaQueue.removeWhere(it => it.meta && it.meta.radioDraw === drawId);
  }

  // opts: { seed, size, station, replace } — all optional (tests pin them).
  // Replace (default on) discards the queue and starts the new draw at index 0;
  // off appends to the end, the pre-amendment behaviour.
  Radio.tuneIn = function (opts) {
    const o = opts || {};
    const station = o.station || Radio.station();
    const size = o.size || Radio.size;
    const replace = (o.replace != null) ? !!o.replace : Radio.replace;
    const seed = (o.seed != null ? o.seed : freshSeed()) >>> 0;
    const pool = Radio.pool(station);
    if (!pool.length) return [];
    const wasEmpty = !MediaQueue.active || !MediaQueue.items.length;
    // A replaced (or first) draw starts from a clean context so its replay from
    // (seed, size) matches the shared `r` recipe; an append continues the queue.
    const fresh = wasEmpty || replace;
    const picked = sample(pool, size, seed, station.view, fresh ? {} : queueContext());
    if (!picked.length) return [];
    const drawId = 'd' + (++_draws) + '-' + seed;
    const items = tagged(picked, station, drawId);
    Radio.lastStation = Object.assign({}, station, { seed, size, round: 0, fresh });
    if (fresh) {
      // Replace: drop the old queue (Undo restores it) and play the new head.
      const snap = MediaQueue.snapshot();
      MediaQueue.start(items, 0, { radio: true });
      toast('Tuned in to ' + station.label + ': ' + items.length + ' tracks',
            () => MediaQueue.restore(snap));
    } else {
      // Append: the `r` block cannot describe a second draw, so the toast's
      // Undo removes just this draw (D11).
      MediaQueue.addItems(items, { radio: false });
      toast('Added ' + items.length + ' from ' + station.label, () => undoDraw(drawId));
    }
    // Tune in hands off to the player: minimizing radio turns the mode off, so
    // the queue keeps playing while the user browses normally again.
    if (Radio.on) Radio.toggle(false);
    return items;
  };

  // ── D9.4: queue-change hook — needle + graph halo only ─────────────────────
  // Keep-tuned top-up (D8) was superseded by the Replace mode; this hook stays
  // media_player.js's only coupling to radio.js.
  Radio.onQueueChange = function () {
    if (typeof window.updateRadioNeedle === 'function') window.updateRadioNeedle();
    if (typeof window.updateRadioHalo === 'function') window.updateRadioHalo();
  };

  // ── D11: sharing a station ─────────────────────────────────────────────────
  // A queue that is exactly one station's output travels as a seeded recipe, not
  // as items: { v:'w'|'g', …station, s: seed, n: size, k: keep-tuned rounds,
  // i: cursor }. The reader rebuilds the pool from the current library and
  // replays the draws, so a changed library may change the queue (accepted).
  function stationFromShare(r) {
    if (!r) return null;
    if (r.v === 'w') {
      const facets = (r.f || []).map(f => makeFacet(f[0], f[1])).filter(Boolean);
      if (facets.length !== (r.f || []).length) return null;
      const st = { view: 'wheel', facets };
      st.id = stationId('wheel', facets); st.label = stationLabel('wheel', facets);
      return st;
    }
    if (r.v === 'g') {
      const st = { view: 'graph', facets: [], node: r.node || null, reach: r.reach || null,
                   era: r.era || [], instr: r.instr || [] };
      st.id = stationId('graph', null, st); st.label = stationLabel('graph', null, st);
      return st;
    }
    return null;
  }
  // The entries a share block stands for: the initial draw from an empty queue,
  // then any legacy keep-tuned rounds (`k` > 0), each seeing the list so far as
  // its context. Replace mode never emits `k` > 0, but old links still decode.
  function replayShare(r, st) {
    const pool = Radio.pool(st);
    let out = sample(pool, r.n, r.s >>> 0, st.view, {});
    for (let round = 1; round <= (r.k || 0); round++) {
      const tail = out.slice(-SPACING_WINDOW);
      out = out.concat(sample(pool, LEGACY_ROUND_ADD, roundSeed(r.s, round), st.view, {
        comps: tail.map(e => e.facets.compositionId),
        lead: out.length ? out[out.length - 1].facets.lead : null,
        queued: out.map(e => e.facets.key),
      }));
    }
    return out;
  }
  // The `r` block for the running queue, or null when it is not a pristine
  // station (any edit, a second tune-in, a shuffle … drops `radioOk`).
  Radio.shareState = function () {
    const st = Radio.lastStation;
    if (!st || typeof MediaQueue === 'undefined' || !MediaQueue.radioOk || !st.fresh ||
        !MediaQueue.active || !MediaQueue.items.length) return null;
    const base = { s: st.seed, n: st.size, k: st.round, i: MediaQueue.index };
    const r = st.view === 'wheel'
      ? Object.assign({ v: 'w', f: st.facets.map(f => [f.kind, f.val]) }, base)
      : Object.assign({ v: 'g', node: st.node || null, reach: st.reach || null,
                        era: st.era || [], instr: st.instr || [] }, base);
    // Self-check: the recipe must reproduce what is actually queued.
    const again = stationFromShare(r);
    const keys = again ? replayShare(r, again).map(e => e.facets.key) : [];
    const have = MediaQueue.items.map(queueKey);
    return (keys.length === have.length && keys.every((k, j) => k === have[j])) ? r : null;
  };
  // permalink.js: rebuild a shared station → { items, index } (and adopt it as
  // the last station so Re-tune carries on). null when it cannot.
  Radio.restore = function (r) {
    const st = stationFromShare(r);
    if (!st) return null;
    const entries = replayShare(r, st);
    if (!entries.length) return null;
    const drawId = 'r-' + (r.s >>> 0);
    Radio.lastStation = Object.assign({}, st, { seed: r.s >>> 0, size: r.n, round: r.k || 0, fresh: true });
    const items = tagged(entries, st, drawId);
    return { items, index: Math.max(0, Math.min(r.i || 0, items.length - 1)) };
  };

  // ── D10: provenance + re-tune ──────────────────────────────────────────────
  // The chips the editor shows for the queue's radio origin; null for a queue
  // built by hand.
  Radio.provenance = function () {
    const st = Radio.lastStation;
    if (!st || typeof MediaQueue === 'undefined') return null;
    if (!MediaQueue.items.some(it => it.meta && it.meta.radio)) return null;
    return { chips: stationChips(st).map(c => ({ label: c.label, color: c.color })) };
  };

  // Replace the UPCOMING items drawn by the last station with a fresh draw of
  // the same size and a new seed. The current item, earlier items and untagged
  // hand-added items stay where they are.
  Radio.retune = function () {
    const st = Radio.lastStation;
    if (!st || typeof MediaQueue === 'undefined' || !MediaQueue.active) return [];
    const cur = MediaQueue.index;
    const mine = (it, i) => i > cur && it.meta && it.meta.radio === st.id;
    const n = MediaQueue.items.filter(mine).length;
    if (!n) return [];
    const snap = MediaQueue.snapshot();
    MediaQueue.removeWhere(mine);
    const seed = freshSeed();
    const picked = sample(Radio.pool(st), n, seed, st.view, queueContext());
    st.seed = seed; st.round = 0;
    const drawId = 'd' + (++_draws) + '-' + seed;
    if (picked.length) MediaQueue.addItems(tagged(picked, st, drawId), { radio: true });
    toast('Re-tuned: replaced ' + n + ' with ' + picked.length + ' from ' + st.label,
          () => MediaQueue.restore(snap));
    return picked;
  };

  // ── D2: chrome — the pill/strip (desktop) and the sheet (mobile) ───────────
  // One body (chips · count · size · keep tuned · action), mounted in
  // #radio-strip on desktop and #radio-sheet on mobile.
  function stationChips(st) {
    if (st.view === 'wheel') {
      return (st.facets || []).map(f => ({ kind: 'facet', key: f.kind, label: f.label, color: f.color }));
    }
    const out = [];
    if (st.node) out.push({ kind: 'node', label: stationLabel('graph', null, st), color: null });
    const dd = (group, key) => document.querySelector(
      '.filter-dropdown-item[data-group="' + group + '"][data-key="' + key + '"]');
    (st.era || []).forEach(k => {
      const item = dd('era', k);
      out.push({ kind: 'filter', group: 'era', key: k,
                 label: item ? item.textContent.trim() : k,
                 color: (typeof THEME !== 'undefined' && THEME.eraTintCss) ? THEME.eraTintCss(k).border : null });
    });
    (st.instr || []).forEach(k => {
      const item = dd('instrument', k);
      out.push({ kind: 'filter', group: 'instrument', key: k, label: item ? item.textContent.trim() : k, color: null });
    });
    return out;
  }

  const ui = { strip: null, sheet: null, toggle: null, tab: null, body: null,
               chips: null, count: null, hint: null, size: null, replace: null, tune: null,
               menu: null, sheetOpen: false, mq: null };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function buildBody() {
    const body = el('div', 'radio-body');
    ui.chips = el('div', 'radio-chips');
    ui.chips.setAttribute('role', 'list');
    ui.count = el('span', 'radio-count');
    ui.count.setAttribute('aria-live', 'polite');
    ui.hint = el('span', 'radio-hint');
    ui.size = el('select', 'radio-size');
    ui.size.setAttribute('aria-label', 'Tracks per tune-in');
    SIZES.forEach(n => {
      const o = el('option', '', 'Queue ' + n);
      o.value = String(n);
      ui.size.appendChild(o);
    });
    ui.size.value = String(Radio.size);
    ui.size.addEventListener('change', () => { Radio.setSize(parseInt(ui.size.value, 10)); renderStrip(); });
    const replace = el('label', 'radio-replace');
    ui.replace = el('input');
    ui.replace.type = 'checkbox';
    ui.replace.title = 'Replace the queue with the new station when you Tune in';
    ui.replace.setAttribute('aria-label',
      'Replace the queue with the new station when you Tune in');
    ui.replace.addEventListener('change', () => { Radio.setReplace(ui.replace.checked); });
    replace.appendChild(ui.replace);
    replace.appendChild(document.createTextNode('Replace'));
    ui.tune = el('button', 'radio-tune');
    ui.tune.type = 'button';
    ui.tune.addEventListener('click', () => Radio.tuneIn());
    const row = el('div', 'radio-row');
    [ui.count, ui.hint, ui.size, replace, ui.tune].forEach(x => row.appendChild(x));
    // desktop: chips and the row share one flex line; mobile stacks them
    body.appendChild(ui.chips);
    body.appendChild(row);
    return body;
  }

  function chipEl(c) {
    const chip = el('span', 'radio-chip');
    chip.setAttribute('role', 'listitem');
    if (c.color) chip.style.setProperty('--radio-chip-c', c.color);
    chip.appendChild(document.createTextNode(c.label));
    const x = (title, onClick) => {
      const b = el('button', '', '\u00d7');
      b.type = 'button'; b.title = title; b.setAttribute('aria-label', title);
      b.addEventListener('click', onClick);
      chip.appendChild(b);
    };
    if (c.kind === 'facet') {
      x('Remove ' + c.label, () => { Radio.removeFacet(c.key); });
    } else if (c.kind === 'node') {
      const menu = el('button', '', '\u25be');
      menu.type = 'button'; menu.title = 'Choose reach';
      menu.setAttribute('aria-haspopup', 'listbox');
      menu.setAttribute('aria-label', 'Choose reach');
      menu.addEventListener('click', e => { e.stopPropagation(); toggleReachMenu(chip); });
      chip.appendChild(menu);
      x('Back to the default station', () => Radio.onGraphBackground());
    } else if (c.kind === 'filter') {
      x('Clear ' + c.label, () => {
        const item = document.querySelector(
          '.filter-dropdown-item[data-group="' + c.group + '"][data-key="' + c.key + '"]');
        if (item && typeof toggleFilterItem === 'function') toggleFilterItem(item);
      });
    }
    return chip;
  }

  function closeReachMenu() {
    if (ui.menu) { ui.menu.remove(); ui.menu = null; }
  }
  function toggleReachMenu(anchor) {
    if (ui.menu) { closeReachMenu(); return; }
    const st = Radio.station();
    if (!st.node) return;
    const menu = el('ul', 'radio-reach-menu');
    menu.setAttribute('role', 'listbox');
    menu.setAttribute('aria-label', 'Reach');
    Radio.reaches(st.node).forEach(r => {
      const li = el('li');
      li.setAttribute('role', 'option');
      li.tabIndex = -1;
      li.setAttribute('aria-selected', String(r.id === st.reach));
      li.appendChild(el('span', '', r.label));
      li.appendChild(el('span', '', String(r.count)));
      const pick = () => { closeReachMenu(); Radio.setReach(r.id); };
      li.addEventListener('click', pick);
      li.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); }
        else if (e.key === 'ArrowDown') { e.preventDefault(); (li.nextSibling || menu.firstChild).focus(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); (li.previousSibling || menu.lastChild).focus(); }
        else if (e.key === 'Escape') { e.preventDefault(); closeReachMenu(); }
      });
      menu.appendChild(li);
    });
    (ui.sheetOpen ? ui.sheet : ui.strip).appendChild(menu);
    ui.menu = menu;
    const sel = menu.querySelector('[aria-selected="true"]') || menu.firstChild;
    if (sel) sel.focus();
  }

  function renderStrip() {
    if (!ui.body) return;
    closeReachMenu();
    const st = Radio.station();
    const pool = Radio.pool(st);
    ui.chips.innerHTML = '';
    const chips = stationChips(st);
    if (st.view === 'wheel' ? !st.facets.length : !st.node) {
      const neutral = el('span', 'radio-chip radio-chip-neutral', st.label);   // "Whole wheel" etc.
      neutral.setAttribute('role', 'listitem');
      ui.chips.appendChild(neutral);
    }
    chips.forEach(c => ui.chips.appendChild(chipEl(c)));
    const n = pool.length;
    ui.count.textContent = n ? n + (n === 1 ? ' track' : ' tracks') : 'Nothing recorded here yet';
    ui.hint.textContent = n ? '' : 'Widen the selection: remove a chip or click a coarser ring.';
    ui.tune.disabled = !n;
    ui.tune.textContent = (n && n <= Radio.size) ? 'Queue all ' + n : 'Tune in';
    ui.size.value = String(Radio.size);
    ui.replace.checked = Radio.replace;
    publishStripHeight();
  }

  function publishStripHeight() {
    const h = (Radio.on && ui.strip && ui.strip.offsetParent !== null) ? ui.strip.offsetHeight : 0;
    // A fixed sheet has no useful offsetParent; display:none gives it zero height.
    // Publish only the open sheet's measured box so mobile toasts clear its controls.
    const sh = (Radio.on && ui.sheetOpen && ui.sheet) ? ui.sheet.offsetHeight : 0;
    document.documentElement.style.setProperty('--radio-strip-h', h + 'px');
    document.documentElement.style.setProperty('--radio-sheet-h', sh + 'px');
  }

  // Mount the body where the viewport says it belongs.
  function mountBody() {
    if (!ui.body || !ui.mq) return;
    const host = ui.mq.matches ? ui.sheet : ui.strip;
    if (ui.body.parentNode !== host) host.appendChild(ui.body);
    publishStripHeight();
  }

  function setSheetOpen(open) {
    ui.sheetOpen = !!open && Radio.on;
    if (ui.sheet) ui.sheet.classList.toggle('radio-sheet-open', ui.sheetOpen);
    closeReachMenu();
    publishStripHeight();
  }
  // Opening a drawer folds the sheet (mobile.js setPanelState).
  Radio.foldSheet = function () { setSheetOpen(false); };

  // ADR-206: radio is a mode — on or off. While it is on, a raga/graph
  // selection retunes the station instead of drawing a drawer over it;
  // mobile.js setPanelState consults this before opening a panel. Turning radio
  // off restores normal panel behaviour. (Folding the sheet keeps radio on, so
  // panels stay suppressed until the mode is left.)
  Radio.suppressesPanels = function () {
    return !!Radio.on;
  };

  function syncChrome() {
    document.body.classList.toggle('radio-on', Radio.on);
    if (ui.strip) ui.strip.classList.toggle('radio-on', Radio.on);
    if (ui.toggle) ui.toggle.setAttribute('aria-pressed', String(Radio.on));
    if (ui.tab) {
      ui.tab.classList.toggle('radio-active', Radio.on);
      ui.tab.setAttribute('aria-pressed', String(Radio.on));
    }
    if (!Radio.on) setSheetOpen(false);
    renderStrip();
  }

  const _baseChanged = Radio._changed;
  Radio._changed = function () {
    _baseChanged();
    renderStrip();
  };
  const _baseToggle = Radio.toggle;
  Radio.toggle = function (on) {
    const v = _baseToggle(on);
    syncChrome();
    return v;
  };

  function initChrome() {
    ui.strip = document.getElementById('radio-strip');
    ui.sheet = document.getElementById('radio-sheet');
    ui.toggle = document.getElementById('radio-toggle');
    ui.tab = document.getElementById('tab-radio');
    if (!ui.strip || !ui.sheet) return;
    ui.mq = window.matchMedia('(max-width: 768px)');
    ui.body = buildBody();
    mountBody();
    if (ui.mq.addEventListener) ui.mq.addEventListener('change', mountBody);
    if (ui.toggle) ui.toggle.addEventListener('click', () => Radio.toggle());
    if (ui.tab) {
      // The tab is the sole maximize/minimize affordance. First tap: radio on +
      // sheet. Tap with the sheet folded: reopen. Tap with it open: radio off
      // (minimize = inactive, so panels work again). (No long-press: it already
      // opens the meta inspector.)
      ui.tab.addEventListener('click', () => {
        if (!Radio.on) {
          if (typeof window.setPanelState === 'function') window.setPanelState('IDLE');
          Radio.toggle(true);
          setSheetOpen(true);
        } else if (!ui.sheetOpen) {
          if (typeof window.setPanelState === 'function') window.setPanelState('IDLE');
          setSheetOpen(true);
        } else {
          Radio.toggle(false);
        }
      });
    }
    document.addEventListener('click', e => {
      if (ui.menu && !e.target.closest('.radio-reach-menu, .radio-chip')) closeReachMenu();
    });
    if (typeof ResizeObserver === 'function') {
      const ro = new ResizeObserver(publishStripHeight);
      ro.observe(ui.strip);
      ro.observe(ui.sheet);
    }
    syncChrome();
  }
  initChrome();

  // ADR-216: refresh facet chip colours and the needle when the palette changes.
  if (typeof window.addEventListener === 'function') {
    window.addEventListener('bani:palette', function () {
      renderStrip();
      if (typeof window.updateRadioNeedle === 'function') window.updateRadioNeedle();
      if (typeof window.updateRadioHalo === 'function') window.updateRadioHalo();
    });
  }

  Radio._roundSeed = roundSeed;
  window.Radio = Radio;
})();
