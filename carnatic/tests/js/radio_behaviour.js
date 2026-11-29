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

function host(entries) {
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
    var currentView = 'raga';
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
    ${tpl('radio.js')}
  `, Object.assign(sandbox, { __entries: entries, __toasts: calls.toasts }));
  return { ctx: sandbox, Radio: sandbox.Radio, Q: sandbox.MediaQueue, toasts: calls.toasts };
}
const ids = a => Array.from(a, e => e.facets.key);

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

module.exports = { scenario, scenarios, tpl, vm, assert, root };

if (require.main === module) {
  let failed = 0;
  for (const [name, fn] of scenarios) {
    try { fn(); console.log('ok   ' + name); }
    catch (e) { failed++; console.log('FAIL ' + name + '\n  ' + (e && e.stack || e)); }
  }
  process.exit(failed ? 1 : 0);
}
