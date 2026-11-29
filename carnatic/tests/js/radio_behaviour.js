'use strict';

// ADR-206 radio mode: executes the real template code (melasForFacet from
// raga_wheel.js, TrackIndex from search.js, and — as phases land — radio.js)
// under small stubs. Scenarios are named after the ADR's test list; a failing
// scenario prints its name. Run: node carnatic/tests/js/radio_behaviour.js
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../../..');
const tpl = f => fs.readFileSync(path.join(root, 'carnatic/render/templates', f), 'utf8');

const scenarios = [];
const scenario = (name, fn) => scenarios.push([name, fn]);

// ── melasForFacet: lifted out of raga_wheel.js ───────────────────────────────
function loadMelasForFacet() {
  const src = tpl('raga_wheel.js');
  const a = src.indexOf('window.melasForFacet = function');
  const b = src.indexOf('\n};\n', a) + 4;
  assert.ok(a >= 0 && b > a, 'melasForFacet not found in raga_wheel.js');
  const ctx = { window: {} };
  vm.runInNewContext(src.slice(a, b), ctx);
  return ctx.window.melasForFacet;
}

scenario('dani-selects-twelve-melas', () => {
  const f = loadMelasForFacet();
  for (let d = 0; d < 6; d++) {
    const melas = f('dani', d);
    assert.equal(melas.length, 12, `da-ni ${d}`);
    assert.ok(melas.every(m => ((m <= 36 ? m : m - 36) - 1) % 6 === d));
    assert.ok(melas.some(m => m <= 36) && melas.some(m => m > 36));
  }
});

scenario('melas-for-facet-partitions-the-wheel', () => {
  const raw = loadMelasForFacet();
  const f = (k, v) => Array.from(raw(k, v));
  assert.deepEqual(f('madhyama', 1), Array.from({ length: 36 }, (_, i) => i + 1));
  assert.equal(f('madhyama', 2)[0], 37);
  assert.deepEqual(f('cakra', 1), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(f('cakra', 12), [67, 68, 69, 70, 71, 72]);
  assert.equal(f('riga', 0).length, 12);
  assert.deepEqual(f('mela', 22), [22]);
  assert.deepEqual(f('mela', 99), []);
  const seen = new Set();
  for (let r = 0; r < 6; r++) f('riga', r).forEach(m => seen.add(m));
  assert.equal(seen.size, 72);
});

// ── TrackIndex facets: lifted out of search.js ───────────────────────────────
function loadTrackIndex(globals) {
  const el = () => ({
    addEventListener() {}, setAttribute() {}, style: {}, classList: { toggle() {} },
    querySelectorAll: () => [], appendChild() {}, closest: () => null,
  });
  const window = {};
  const ctx = {
    window,
    document: { getElementById: () => el(), addEventListener() {} },
    ...globals,
  };
  vm.runInNewContext(tpl('search.js'), ctx);
  return window.TrackIndex;
}

const RAGAS = [
  { id: 'kalyani', name: 'Kalyani', is_melakarta: true, melakarta: 65 },
  { id: 'mohanam', name: 'Mohanam', parent_raga: 'harikambhoji' },
  { id: 'harikambhoji', name: 'Harikambhoji', is_melakarta: true, melakarta: 28 },
  { id: 'orphan', name: 'Orphan' },
];
const mkMedia = vid => ({ provider: 'youtube', id: vid });

scenario('track-index-facets-resolve-mela-and-keys', () => {
  const perfRef = {
    recording_id: 'rec1', title: 'Concert', date: '1960-01-01', offset_seconds: 30,
    raga_id: 'mohanam', composition_id: 'c1', media: mkMedia('AAA'),
    performers: [
      { musician_id: 'mridangist', role: 'mridangam' },
      { musician_id: 'singer', role: 'vocal' },
    ],
  };
  const idx = loadTrackIndex({
    ragas: RAGAS,
    compositions: [{ id: 'c1', title: 'Song', raga_id: 'mohanam', composer_id: 'tyagaraja' }],
    perfToPerf: { 'rec1::0': [perfRef] },
    recordings: [],
    elements: [{ data: { id: 'host', tracks: [
      { media: mkMedia('BBB'), media_key: 'youtube:BBB', label: 'T', raga_id: 'orphan' },
    ] } }],
    mediaKey: m => m.provider + ':' + m.id,
    resolveNode: () => null,
  });
  const entries = idx.entries();
  assert.equal(entries.length, 2);
  assert.equal(idx.get(0), entries[0]);

  const f = entries[0].facets;
  assert.equal(f.lead, 'singer');
  assert.deepEqual(Array.from(f.performers), ['singer', 'mridangist']);
  assert.equal(f.melaNum, 28, 'a janya resolves to its parent mela');
  assert.equal(f.composerId, 'tyagaraja');
  assert.equal(f.concertKey, 'rec:rec1');
  assert.equal(f.key, 'youtube:AAA@30');
  assert.ok(Object.isFrozen(f));

  const g = entries[1].facets;
  assert.equal(g.lead, 'host');
  assert.equal(g.melaNum, 0, 'a raga with no mela has melaNum 0');
  assert.equal(g.concertKey, 'vid:youtube:BBB');
});


// ── The sampler + queue, on the real MediaQueue and radio.js ─────────────────
function grab(src, a, b) {
  const i = src.indexOf(a), j = src.indexOf(b, i);
  assert.ok(i >= 0 && j > i, 'anchor missing: ' + a);
  return src.slice(i, j);
}
const mpSrc = tpl('media_player.js');
const SLICE_RESOLVE = grab(mpSrc, 'function resolveMedia(arg)', '// embedUrl(media');
const SLICE_QUEUE = grab(mpSrc, 'const MediaQueue = {', '// ── ADR-165: row registry');
const wheelSrc = tpl('raga_wheel.js');
const SLICE_FACET = grab(wheelSrc, 'window.melasForFacet = function', '// ── ADR-124: Light-up core functions');

// A deterministic library: `perMela[m]` tracks per mela, spread over ragas,
// compositions, leads and concerts so every spacing rule has room to work.
function library(perMela) {
  const entries = [];
  let n = 0;
  Object.keys(perMela).forEach(m => {
    for (let i = 0; i < perMela[m]; i++, n++) {
      const comp = 'c' + m + '_' + (i % 7);
      entries.push({
        item: {
          media: 'youtube:V' + String(n).padStart(6, '0'), startSeconds: 0, label: 't' + n,
          artistName: '', tracks: [],
          meta: { nodeId: 'lead' + (n % 9), ragaId: 'r' + m + '_' + (i % 2),
                  compositionId: comp, recId: null },
        },
        facets: {
          lead: 'lead' + (n % 9), performers: ['lead' + (n % 9)],
          ragaId: 'r' + m + '_' + (i % 2), melaNum: +m, compositionId: comp,
          composerId: null, concertKey: 'rec:' + (n % 40),
          key: 'youtube:V' + String(n).padStart(6, '0') + '@0',
        },
      });
    }
  });
  return entries;
}
const SKEWED = (() => {
  const o = { 28: 120, 22: 120, 29: 90, 20: 90 };
  for (let m = 1; m <= 72; m++) if (!o[m] && m % 2) o[m] = 4;
  return o;
})();

function host(entries, extra) {
  const calls = { toasts: [] };
  const sandbox = { console, JSON, Object, Array, Math, Promise, Set, Map, Uint8Array,
    parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent, Number, String, Date };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(`
    'use strict';
    var window = globalThis;
    window.localStorage = { getItem: () => null, setItem() {} };
    window.TrackIndex = { entries: () => __entries };
    var currentView = typeof __view === 'string' ? __view : 'raga';
    var playerRegistry = new Map();
    function openOrFocusPlayer(media) {
      const mk = mediaKey(media);
      playerRegistry.set(mk, { mediaKey: mk, _isMobileSingleton: false,
        el: { style: {}, remove() {} }, controller: { destroy() {}, seek() {} } });
    }
    function _refreshQueuePanels() { if (window.Radio) window.Radio.onQueueChange(); }
    function refreshPlayingIndicators() {}
    function showCopyLinkToast(msg, opts) { __toasts.push({ msg, opts }); }
    ${tpl('media_providers.js')}
    ${SLICE_RESOLVE}
    ${SLICE_QUEUE}
    window.MediaQueue = MediaQueue;
    ${SLICE_FACET}
    var ragas = __ragas, compositions = __comps, CAKRA_NAMES = __cakra;
    var elements = __elements;
    var cy = { getElementById: () => ({ length: 0 }) };
    var activeFilters = { era: new Set(), instrument: new Set() };
    function shishyasOf(id) {
      return elements.filter(e => e.data.source === id)
        .map(e => elements.find(x => x.data.source === undefined && x.data.id === e.data.target).data);
    }
    ${tpl('radio.js')}
  `, Object.assign(sandbox, { __entries: entries, __toasts: calls.toasts,
    __ragas: RAGAS_W, __comps: COMPS_W, __cakra: {}, __elements: [], __view: 'raga', THEME: { accent: '#a', fgMuted: '#m', swara: {} } }, extra || {}));
  return { ctx: sandbox, Radio: sandbox.Radio, Q: sandbox.MediaQueue, toasts: calls.toasts };
}
const ids = a => Array.from(a, e => e.facets.key);
const RAGAS_W = [
  { id: 'kalyani', name: 'Kalyani', is_melakarta: true, melakarta: 65 },
  { id: 'harikambhoji', name: 'Harikambhoji', is_melakarta: true, melakarta: 28 },
  { id: 'mohanam', name: 'Mohanam', parent_raga: 'harikambhoji' },
  { id: 'todi', name: 'Todi', is_melakarta: true, melakarta: 8 },
];
const COMPS_W = [{ id: 'c28', title: 'Song', raga_id: 'mohanam' }];
const facetKinds = R => Array.from(R.wheel.facets, f => f.kind);

scenario('sample-is-deterministic-for-seed', () => {
  const pool = library(SKEWED);
  const { Radio } = host(pool);
  const a = ids(Radio.sample(pool, 100, 7, 'wheel', {}));
  assert.deepEqual(a, ids(Radio.sample(pool, 100, 7, 'wheel', {})));
  assert.notDeepEqual(a, ids(Radio.sample(pool, 100, 8, 'wheel', {})));
  assert.equal(new Set(a).size, 100, 'no track twice');
});

scenario('walk-spreads-melas-more-than-uniform', () => {
  const pool = library(SKEWED);
  const { Radio } = host(pool);
  const walk = new Set(Array.from(Radio.sample(pool, 100, 11, 'wheel', {}), e => e.facets.melaNum));
  // Uniform-over-tracks reference: same size, same PRNG family.
  let s = 11; const rnd = () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; };
  const bag = pool.slice(); const uni = new Set();
  for (let i = 0; i < 100; i++) uni.add(bag.splice(Math.floor(rnd() * bag.length), 1)[0].facets.melaNum);
  assert.ok(walk.size > uni.size, `walk ${walk.size} melas vs uniform ${uni.size}`);
});

scenario('spacing-no-comp-repeat-within-10', () => {
  const pool = library({ 1: 40, 2: 40, 3: 40 });
  const { Radio } = host(pool);
  const out = Array.from(Radio.sample(pool, 60, 3, 'wheel', {}), e => e.facets.compositionId);
  for (let i = 0; i < out.length; i++) {
    assert.ok(out.slice(Math.max(0, i - 9), i).indexOf(out[i]) < 0, 'repeat at ' + i);
  }
});

scenario('spacing-no-back-to-back-lead', () => {
  const pool = library({ 5: 30, 6: 30, 7: 30 });
  const { Radio } = host(pool);
  const out = Array.from(Radio.sample(pool, 60, 5, 'wheel', {}), e => e.facets.lead);
  for (let i = 1; i < out.length; i++) assert.notEqual(out[i], out[i - 1], 'back-to-back at ' + i);
});

scenario('spacing-max-two-per-concert', () => {
  const pool = library({ 5: 60, 6: 60 });
  const { Radio } = host(pool);
  const count = {};
  Radio.sample(pool, 50, 9, 'wheel', {}).forEach(e => {
    count[e.facets.concertKey] = (count[e.facets.concertKey] || 0) + 1;
  });
  assert.ok(Math.max(...Object.values(count)) <= 2);
});

scenario('short-pool-queues-everything', () => {
  const pool = library({ 5: 6, 9: 4 });
  const { Radio } = host(pool);
  const out = Radio.sample(pool, 100, 1, 'wheel', {});
  assert.equal(out.length, 10);
  assert.equal(new Set(ids(out)).size, 10);
});

scenario('append-excludes-tracks-already-queued', () => {
  const pool = library({ 5: 30, 6: 30 });
  const { Radio, Q } = host(pool);
  const first = Radio.tuneIn({ size: 25, seed: 1 });
  assert.equal(first.length, 25);
  assert.equal(Q.items.length, 25);
  const second = Radio.tuneIn({ size: 25, seed: 2 });
  assert.equal(Q.items.length, 50, 'append, not replace');
  const keys = Q.items.map(it => it.media.provider_id + '@' + (it.startSeconds || 0));
  assert.equal(new Set(keys).size, 50, 'no track queued twice');
  assert.ok(second.every(it => it.meta.radio === 'w:all'));
});

scenario('append-honours-tail-context', () => {
  const pool = library({ 5: 30, 6: 30 });
  const { Radio } = host(pool);
  const ctx = { comps: ['c5_0', 'c5_1', 'c5_2'], lead: 'lead0', queued: [] };
  const out = Radio.sample(pool, 3, 4, 'wheel', ctx);
  assert.ok(out.every(e => ['c5_0', 'c5_1', 'c5_2'].indexOf(e.facets.compositionId) < 0),
    'tail compositions are not replayed');
  assert.notEqual(out[0].facets.lead, 'lead0', 'the lead does not repeat across the join');
});

scenario('tune-in-toasts-and-undo-removes-only-that-draw', () => {
  const pool = library({ 5: 30, 6: 30 });
  const { Radio, Q, toasts } = host(pool);
  Q.start([{ media: 'youtube:HAND00000001', label: 'mine', meta: {} }], 0);
  Radio.tuneIn({ size: 25, seed: 3 });
  assert.equal(Q.items.length, 26);
  assert.match(toasts[0].msg, /^Added 25 from Whole wheel/);
  toasts[0].opts.action.onClick();
  assert.equal(Q.items.length, 1);
  assert.equal(Q.items[0].label, 'mine');
  assert.equal(Q.index, 0);
});

scenario('tune-in-from-empty-starts-a-pristine-station', () => {
  const pool = library({ 5: 30 });
  const { Radio, Q, toasts } = host(pool);
  Radio.tuneIn({ size: 25, seed: 3 });
  assert.match(toasts[0].msg, /^Tuned in to Whole wheel: 25 tracks/);
  assert.equal(Q.radioOk, true);
  Q.move(0, 1);
  assert.equal(Q.radioOk, false, 'an edit drops station eligibility');
});

scenario('shuffle-keeps-current-first-and-index-consistent', () => {
  const { Q } = host([]);
  const items = Array.from({ length: 8 }, (_, i) => ({ media: 'youtube:S' + String(i).padStart(10, '0'), label: 'i' + i, meta: {} }));
  Q.start(items, 3);
  const cur = Q.items[Q.index];
  const keyBefore = Q.currentKey;
  let s = 1; const rnd = () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; };
  Q.shuffle(rnd);
  assert.equal(Q.index, 0);
  assert.equal(Q.items[0], cur, 'the playing item moves to the front');
  assert.equal(Q.items.length, 8);
  assert.equal(new Set(Q.items.map(it => it.label)).size, 8);
  assert.equal(Q.radioOk, false);
  assert.equal(Q.playlistId, null);
  assert.equal(Q.currentKey, keyBefore, 'playback is not retargeted');
});

scenario('keep-tuned-tops-up-below-ten', () => {
  const pool = library({ 5: 40, 6: 40, 7: 40 });
  const { Radio, Q, toasts } = host(pool);
  Radio.tuneIn({ size: 25, seed: 6 });
  Radio.keepTuned = true;
  Q.index = 14;                              // 10 remaining: not yet
  Radio.onQueueChange();
  assert.equal(Q.items.length, 25);
  Q.index = 16;                              // 8 remaining: top up by 20
  Radio.onQueueChange();
  assert.equal(Q.items.length, 45);
  assert.match(toasts[toasts.length - 1].msg, /^Kept tuned: added 20 from Whole wheel/);
  assert.equal(Q.radioOk, true, 'keep-tuned rounds keep the station pristine');
  Radio.keepTuned = false;
  Q.index = 40;
  Radio.onQueueChange();
  assert.equal(Q.items.length, 45, 'off by default');
});

scenario('empty-pool-tunes-nothing', () => {
  const { Radio, Q } = host([]);
  assert.deepEqual(Array.from(Radio.tuneIn({ seed: 1 })), []);
  assert.equal(Q.items.length, 0);
});


scenario('facet-narrows-when-intersection-nonempty', () => {
  const { Radio } = host(library({ 5: 3 }));
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 2);
  Radio.onWheelFacet('riga', 2);
  Radio.onWheelFacet('dani', 2);
  assert.deepEqual(facetKinds(Radio), ['madhyama', 'riga', 'dani']);
  const melas = Array.from(Radio.facetMelas());
  assert.equal(melas.length, 1, 'M2 ∩ R1G3 ∩ D1N3 is one mela');
  assert.equal(Radio.station().label, 'M\u2082 \u2229 R\u2081G\u2083 \u2229 D\u2081N\u2083');
});

scenario('facet-restarts-when-empty', () => {
  const { Radio } = host(library({ 5: 3 }));
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 2);
  Radio.onWheelFacet('cakra', 1);            // melas 1-6 vs 37-72: disjoint
  assert.deepEqual(facetKinds(Radio), ['cakra']);
});

scenario('same-slot-replaces', () => {
  const { Radio } = host(library({ 5: 3 }));
  Radio.toggle(true);
  Radio.onWheelFacet('riga', 0);
  Radio.onWheelFacet('riga', 1);
  assert.deepEqual(facetKinds(Radio), ['riga']);
  assert.equal(Radio.wheel.facets[0].val, 1);
});

scenario('mela-raga-comp-share-slot', () => {
  const { Radio } = host(library({ 5: 3 }));
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 1);
  Radio.onWheelFacet('mela', 28);
  Radio.onWheelFacet('raga', 'mohanam');
  assert.deepEqual(facetKinds(Radio), ['madhyama', 'raga']);
  assert.equal(Radio.wheel.facets[1].ragaId, 'mohanam');
  assert.deepEqual(Array.from(Radio.wheel.facets[1].melas), [28], 'a janya resolves to its mela');
  Radio.onWheelFacet('comp', 'c28');
  assert.deepEqual(facetKinds(Radio), ['madhyama', 'comp']);
  assert.equal(Radio.wheel.facets[1].compId, 'c28');
  Radio.onWheelFacet('mela', 8);             // outside M1? 8 is in M1: narrows
  assert.deepEqual(facetKinds(Radio), ['madhyama', 'mela']);
});

scenario('programmatic-mela-click-does-not-edit-station', () => {
  const { Radio, ctx } = host(library({ 5: 3 }));
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 1);
  ctx.window._wheelPreviewNoPanel = true;
  Radio.onWheelFacet('mela', 28);
  Radio.onWheelFacet('cakra', 9);
  ctx.window._wheelPreviewNoPanel = false;
  assert.deepEqual(facetKinds(Radio), ['madhyama']);
});

scenario('radio-off-ignores-wheel-clicks', () => {
  const { Radio } = host(library({ 5: 3 }));
  Radio.onWheelFacet('madhyama', 1);
  assert.deepEqual(facetKinds(Radio), []);
});

scenario('background-clears-to-whole-wheel', () => {
  const { Radio } = host(library({ 5: 3 }));
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 2);
  Radio.onWheelBackground();
  assert.deepEqual(facetKinds(Radio), []);
  assert.equal(Radio.station().label, 'Whole wheel');
});

scenario('pool-follows-the-station-and-dial-counts-it', () => {
  const pool = library({ 8: 5, 28: 4, 65: 3, 0: 2 });
  const { Radio } = host(pool);
  Radio.toggle(true);
  assert.equal(Radio.pool().length, 12, 'tracks with no mela are not on the wheel');
  Radio.onWheelFacet('madhyama', 2);
  assert.equal(Radio.pool().length, 3);
  const d = Radio.dialData();
  assert.deepEqual(Object.assign({}, d.counts), { 65: 3 });
  assert.equal(d.melas.size, 36);
  Radio.onWheelFacet('raga', 'kalyani');
  Radio.onWheelFacet('comp', 'c28');
  assert.equal(Radio.pool().length, 0, 'a composition restriction filters the pool');
});

scenario('needle-state-follows-the-current-item', () => {
  const pool = library({ 28: 8 });
  const { Radio, Q, ctx } = host(pool, { _isCurrentPlaying: () => true });
  assert.equal(Radio.needleState(), null, 'empty queue: no needle');
  Q.start([{ media: 'youtube:NEEDLE000001', label: 'x', meta: { ragaId: 'mohanam' } }], 0);
  assert.deepEqual(Object.assign({}, Radio.needleState()), { mela: 28, playing: true });
  Q.start([{ media: 'youtube:NEEDLE000002', label: 'y', meta: { ragaId: null } }], 0);
  assert.equal(Radio.needleState(), null, 'no raga: no needle');
});


// A small parampara: guru → s1 → s2, guru → s3; a composer; entries by each.
const MUSICIANS = [
  ['guru', 'vocal', 'golden'], ['s1', 'violin', 'golden'], ['s2', 'vocal', 'modern'],
  ['s3', 'veena', 'modern'], ['tyagaraja', 'vocal', 'trinity', true], ['vina_dhanammal', 'veena', 'golden'],
  ['dh1', 'vocal', 'golden'], ['solo', 'vocal', 'modern'],
];
const EDGES = [['guru', 's1'], ['s1', 's2'], ['guru', 's3'], ['vina_dhanammal', 'dh1']];
function graphHost() {
  const elements = MUSICIANS.map(([id, instrument, era, comp]) => ({
    data: { id, label: id, instrument, era, is_composer: !!comp, composer_id: comp ? id : null },
  })).concat(EDGES.map(([source, target]) => ({ data: { source, target } })));
  const mk = (n, lead, performers, composerId) => ({
    item: { media: 'youtube:G' + String(n).padStart(10, '0'), startSeconds: 0, label: 'g' + n,
            meta: { nodeId: lead, ragaId: null, compositionId: composerId ? 'cx' + n : null } },
    facets: { lead, performers, ragaId: null, melaNum: 0, compositionId: composerId ? 'cx' + n : null,
              composerId: composerId || null, concertKey: 'rec:' + n, key: 'youtube:G' + String(n).padStart(10, '0') + '@0' },
  });
  const entries = [
    mk(1, 'guru', ['guru']), mk(2, 's1', ['s1', 'guru']), mk(3, 's2', ['s2']),
    mk(4, 's3', ['s3']), mk(5, 'solo', ['solo']), mk(6, 'dh1', ['dh1']),
    mk(7, 'vina_dhanammal', ['vina_dhanammal']), mk(8, 'solo', ['solo'], 'tyagaraja'),
    mk(9, 's2', ['s2', 'solo'], 'tyagaraja'), mk(10, 'solo', ['solo'], 'someone_else'),
  ];
  const h = host(entries, { __elements: elements, __view: 'graph' });
  h.Radio.toggle(true);
  return h;
}
const keysOf = pool => Array.from(pool, e => e.item.label).sort();

scenario('graph-default-is-trio-compositions-plus-dhanammal-bani', () => {
  const { Radio } = graphHost();
  assert.equal(Radio.station().label, 'Trinity and Veenai Dhanammal');
  // tracks 8, 9 (trio compositions, any performer) + 6, 7 (Dhanammal and her direct shishya)
  assert.deepEqual(keysOf(Radio.pool()), ['g6', 'g7', 'g8', 'g9']);
});

scenario('bani-reach-is-direct-shishyas', () => {
  const { Radio } = graphHost();
  Radio.onGraphNode('guru');
  assert.equal(Radio.graph.reach, 'bani', 'a teacher defaults to their bani');
  // guru + direct shishyas s1, s3 — not s2 (a shishya of s1)
  assert.deepEqual(keysOf(Radio.pool()), ['g1', 'g2', 'g4']);
  assert.equal(Radio.station().label, "guru's bani");
});

scenario('lineage-reach-is-transitive', () => {
  const { Radio } = graphHost();
  Radio.onGraphNode('guru');
  Radio.setReach('lineage');
  assert.deepEqual(keysOf(Radio.pool()), ['g1', 'g2', 'g3', 'g4', 'g9']);
  const menu = Array.from(Radio.reaches('guru'), r => r.id);
  assert.deepEqual(menu, ['recordings', 'bani', 'lineage']);
  Radio.onGraphNode('s2');
  assert.equal(Radio.graph.reach, 'recordings', 'a leaf with no shishyas defaults to their recordings');
  assert.deepEqual(Array.from(Radio.reaches('s2'), r => r.id), ['recordings']);
});

scenario('composer-defaults-to-their-compositions', () => {
  const { Radio } = graphHost();
  Radio.onGraphNode('tyagaraja');
  assert.equal(Radio.graph.reach, 'compositions');
  assert.deepEqual(keysOf(Radio.pool()), ['g8', 'g9']);
});

scenario('instrument-filter-matches-lead-only', () => {
  const { Radio, ctx } = graphHost();
  Radio.onGraphNode('guru');
  Radio.setReach('lineage');
  ctx.activeFilters.instrument.add('violin');
  // g2 is led by s1 (violin) and also features guru; g9's lead s2 sings
  assert.deepEqual(keysOf(Radio.pool()), ['g2']);
  ctx.activeFilters.instrument.clear();
  ctx.activeFilters.instrument.add('vocal');
  assert.ok(!keysOf(Radio.pool()).includes('g2'), 'a vocal filter must not admit a violin-led track');
  assert.ok(keysOf(Radio.pool()).includes('g1'));
  ctx.activeFilters.era.add('modern');
  assert.deepEqual(keysOf(Radio.pool()), ['g3', 'g9'], 'era and instrument AND together');
});

scenario('graph-background-returns-to-default-station', () => {
  const { Radio } = graphHost();
  Radio.onGraphNode('guru');
  Radio.onGraphBackground();
  assert.equal(Radio.graph.node, null);
  assert.equal(Radio.station().label, 'Trinity and Veenai Dhanammal');
});

scenario('each-view-keeps-its-own-station', () => {
  const { Radio, ctx } = graphHost();
  Radio.onGraphNode('guru');
  ctx.currentView = 'raga';
  Radio.onWheelFacet('madhyama', 1);
  assert.equal(Radio.station().view, 'wheel');
  assert.deepEqual(facetKinds(Radio), ['madhyama']);
  ctx.currentView = 'graph';
  assert.equal(Radio.station().node, 'guru', 'the graph station survived the wheel click');
});

scenario('graph-tune-in-tags-the-station-and-keeps-tuned-from-it', () => {
  const { Radio, Q } = graphHost();
  Radio.onGraphNode('guru');
  Radio.tuneIn({ seed: 1, size: 25 });
  assert.equal(Q.items.length, 3);
  assert.ok(Q.items.every(it => it.meta.radio === 'g:guru:bani::'));
  assert.equal(Radio.lastStation.node, 'guru');
});

module.exports = { scenario, scenarios, tpl, vm, assert, root };

if (require.main === module) {
  let failed = 0;
  for (const [name, fn] of scenarios) {
    try { fn(); console.log('ok   ' + name); }
    catch (e) { failed++; console.log('FAIL ' + name + '\n  ' + (e && e.stack || e)); }
  }
  process.exit(failed ? 1 : 0);
}
