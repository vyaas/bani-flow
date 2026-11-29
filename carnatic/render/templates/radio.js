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

  // Graph pools arrive with the graph station (ADR-206 P4).
  function graphPool() { return []; }

  function stationLabel(view, facets) {
    if (view === 'wheel') {
      return (facets && facets.length) ? facets.map(f => f.label).join(' \u2229 ') : 'Whole wheel';
    }
    return 'Trinity and Veenai Dhanammal';
  }
  function stationId(view, facets) {
    if (view === 'wheel') {
      return 'w:' + ((facets && facets.length)
        ? facets.map(f => f.kind + (f.compId || f.ragaId || f.val)).join('.') : 'all');
    }
    return 'g:default';
  }

  // The live station of the view you're in: a plain, serialisable snapshot.
  Radio.station = function () {
    const view = Radio.view();
    if (view === 'wheel') {
      const facets = Radio.wheel.facets.slice();
      return { view, id: stationId(view, facets), label: stationLabel(view, facets), facets };
    }
    return { view, id: stationId(view, null), label: stationLabel(view, null), facets: [],
             node: Radio.graph.node, reach: Radio.graph.reach };
  };

  Radio.pool = function (station) {
    const st = station || Radio.station();
    return st.view === 'wheel' ? wheelPool(st.facets) : graphPool(st);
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
