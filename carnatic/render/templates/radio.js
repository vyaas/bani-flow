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
  const SPACING_WINDOW = 10;     // no composition repeats within this many tracks
  const MAX_PER_CONCERT = 2;     // per tune-in
  const DRAW_TRIES = 25;         // attempts per slot before the spacing rules relax
  const KEEP_TUNED_BELOW = 10;   // remaining items that trigger a top-up
  const KEEP_TUNED_ADD = 20;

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
    keepTuned: false,
    lastStation: null,
    sample,
    SIZES,
  };
  try {
    const saved = parseInt(window.localStorage.getItem(SIZE_KEY), 10);
    if (SIZES.indexOf(saved) >= 0) Radio.size = saved;
  } catch (e) { /* storage unavailable: keep the default */ }

  Radio.setSize = function (n) {
    if (SIZES.indexOf(n) < 0) return;
    Radio.size = n;
    try { window.localStorage.setItem(SIZE_KEY, String(n)); } catch (e) { /* ignore */ }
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

  // The ids the canvas should mark: lead artists in the pool, the people the
  // reach follows (for edge emphasis) and the node sounding now (D4.5, D9.3).
  Radio.graphView = function () {
    if (!Radio.on) return null;
    const st = Radio.station();
    const leads = new Set();
    graphPool(st).forEach(e => { if (e.facets.lead) leads.add(e.facets.lead); });
    let reach = null;
    if (st.node) reach = reachSet(st.node, st.reach);
    else reach = reachSet(DEFAULT_ANCHOR, 'bani');
    const cur = (typeof MediaQueue !== 'undefined' && MediaQueue.active && MediaQueue.index >= 0)
      ? MediaQueue.items[MediaQueue.index] : null;
    return { node: st.node, leads, reach: reach || new Set(),
             playing: (cur && cur.meta && cur.meta.nodeId) || null };
  };
  // The node the halo marks, radio on or off.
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

  Radio.toggle = function (on) {
    Radio.on = on === undefined ? !Radio.on : !!on;
    Radio._changed();
    return Radio.on;
  };

  // Everything that depends on the station redraws through here.
  Radio._changed = function () {
    if (typeof window.renderRadioDial === 'function') window.renderRadioDial();
    if (typeof window.renderRadioGraph === 'function') window.renderRadioGraph();
  };
  // switchView: each view keeps its own station; re-mark the canvas for this one.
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

  // ── D7: tune in — append a seeded draw to the queue ────────────────────────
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

  // opts: { seed, size, station } — all optional (tests and re-tune pin them).
  Radio.tuneIn = function (opts) {
    const o = opts || {};
    const station = o.station || Radio.station();
    const size = o.size || Radio.size;
    const seed = (o.seed != null ? o.seed : freshSeed()) >>> 0;
    const pool = Radio.pool(station);
    if (!pool.length) return [];
    const wasEmpty = !MediaQueue.active || !MediaQueue.items.length;
    const picked = sample(pool, size, seed, station.view, queueContext());
    if (!picked.length) return [];
    const drawId = 'd' + (++_draws) + '-' + seed;
    const items = tagged(picked, station, drawId);
    Radio.lastStation = Object.assign({}, station, { seed, size, round: 0, fresh: wasEmpty });
    MediaQueue.addItems(items, { radio: true });
    toast(wasEmpty
      ? 'Tuned in to ' + station.label + ': ' + items.length + ' tracks'
      : 'Added ' + items.length + ' from ' + station.label, () => undoDraw(drawId));
    return items;
  };

  // ── D8: keep tuned — top up from the last station as the queue runs down ───
  let _topping = false;
  Radio.onQueueChange = function () {
    if (typeof window.updateRadioNeedle === 'function') window.updateRadioNeedle();
    if (typeof window.updateRadioHalo === 'function') window.updateRadioHalo();
    if (_topping || !Radio.keepTuned || !Radio.lastStation) return;
    if (typeof MediaQueue === 'undefined' || !MediaQueue.active) return;
    const remaining = MediaQueue.items.length - MediaQueue.index - 1;
    if (remaining >= KEEP_TUNED_BELOW) return;
    const st = Radio.lastStation;
    const round = st.round + 1;
    const picked = sample(Radio.pool(st), KEEP_TUNED_ADD, roundSeed(st.seed, round),
                          st.view, queueContext());
    if (!picked.length) return;
    st.round = round;
    _topping = true;
    try {
      MediaQueue.addItems(tagged(picked, st, 'k' + round + '-' + st.seed), { radio: true });
    } finally { _topping = false; }
    toast('Kept tuned: added ' + picked.length + ' from ' + st.label);
  };

  Radio._roundSeed = roundSeed;
  window.Radio = Radio;
})();
