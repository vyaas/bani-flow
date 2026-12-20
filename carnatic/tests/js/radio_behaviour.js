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



// ── A just-enough DOM: compound selectors, classList, events, text ───────────
class FakeNode {
  constructor(tag, text) {
    this.tagName = (tag || '#text').toUpperCase(); this.nodeType = tag ? 1 : 3;
    this._text = text || ''; this.children = []; this.parentNode = null;
    this.attrs = {}; this._cls = new Set(); this.listeners = {}; this.disabled = false;
    this.value = ''; this.checked = false; this.tabIndex = 0; this.offsetHeight = 40;
    this.style = { _v: {}, setProperty(k, v) { this._v[k] = v; } };
    const self = this;
    this.classList = {
      add: c => self._cls.add(c), remove: c => self._cls.delete(c),
      contains: c => self._cls.has(c),
      toggle: (c, f) => { if (f === undefined ? !self._cls.has(c) : f) self._cls.add(c); else self._cls.delete(c); },
    };
  }
  get className() { return Array.from(this._cls).join(' '); }
  set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); }
  get id() { return this.attrs.id || ''; }
  get offsetParent() { return this; }
  get firstChild() { return this.children[0] || null; }
  get lastChild() { return this.children[this.children.length - 1] || null; }
  get nextSibling() { const i = this.parentNode ? this.parentNode.children.indexOf(this) : -1; return i >= 0 ? this.parentNode.children[i + 1] || null : null; }
  get previousSibling() { const i = this.parentNode ? this.parentNode.children.indexOf(this) : -1; return i > 0 ? this.parentNode.children[i - 1] : null; }
  get textContent() { return this.nodeType === 3 ? this._text : this._text + this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this.children.forEach(c => { c.parentNode = null; }); this.children = []; this._text = String(v); }
  set innerHTML(v) { this.textContent = ''; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'class') this.className = v; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; }
  insertBefore(c, ref) { if (c.parentNode) c.remove(); c.parentNode = this; const i = ref ? this.children.indexOf(ref) : -1; if (i < 0) this.children.push(c); else this.children.splice(i, 0, c); return c; }
  remove() { if (this.parentNode) { this.parentNode.children.splice(this.parentNode.children.indexOf(this), 1); this.parentNode = null; } }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  click() { (this.listeners.click || []).forEach(fn => fn({ target: this, stopPropagation() {}, preventDefault() {} })); }
  focus() {}
  closest() { return null; }
  _matches(sel) {
    return sel.split(',').some(one => {
      one = one.trim();
      const tag = (one.match(/^[a-z]+/i) || [''])[0];
      if (tag && this.tagName !== tag.toUpperCase()) return false;
      for (const m of one.matchAll(/\.([\w-]+)/g)) if (!this._cls.has(m[1])) return false;
      for (const m of one.matchAll(/#([\w-]+)/g)) if (this.attrs.id !== m[1]) return false;
      for (const m of one.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)) {
        if (!(m[1] in this.attrs)) return false;
        if (m[2] !== undefined && this.attrs[m[1]] !== m[2]) return false;
      }
      return true;
    });
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = n => n.children.forEach(c => { if (c.nodeType === 1 && c._matches(sel)) out.push(c); walk(c); });
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
function fakeDocument() {
  const root = new FakeNode('html');
  const body = new FakeNode('body'); root.appendChild(body);
  const doc = {
    body, documentElement: root,
    createElement: t => new FakeNode(t),
    createTextNode: t => new FakeNode(null, t),
    getElementById: id => { const hit = root.querySelectorAll('#' + id)[0]; return hit || null; },
    querySelector: sel => root.querySelector(sel),
    querySelectorAll: sel => root.querySelectorAll(sel),
    addEventListener() {},
  };
  const mk = (tag, id, parent) => { const e = new FakeNode(tag); e.setAttribute('id', id); (parent || body).appendChild(e); return e; };
  const strip = mk('div', 'radio-strip');
  mk('button', 'radio-toggle', strip);
  const sheet = mk('div', 'radio-sheet');
  mk('button', 'tab-radio');
  return doc;
}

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
    var document = __document;
    window.matchMedia = () => ({ matches: __mobile, addEventListener() {} });
    var showCopyLinkToast;
    var currentView = typeof __view === 'string' ? __view : 'raga';
    var playerRegistry = new Map();
    function openOrFocusPlayer(media) {
      const mk = mediaKey(media);
      playerRegistry.set(mk, { mediaKey: mk, _isMobileSingleton: false,
        el: { style: {}, remove() {} }, controller: { destroy() {}, seek() {} } });
    }
    function _refreshQueuePanels() { if (window.Radio) window.Radio.onQueueChange(); }
    function refreshPlayingIndicators() {}
    showCopyLinkToast = function (msg, opts) { __toasts.push({ msg, opts }); };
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
    __ragas: RAGAS_W, __comps: COMPS_W, __cakra: {}, __elements: [], __view: 'raga', __document: fakeDocument(), __mobile: false, THEME: { accent: '#a', fgMuted: '#m', swara: {} } }, extra || {}));
  return { ctx: sandbox, Radio: sandbox.Radio, Q: sandbox.MediaQueue, toasts: calls.toasts, doc: sandbox.__document };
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
  Radio.setReplace(false);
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
  Radio.setReplace(false);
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

scenario('queue-change-no-longer-tops-up', () => {
  const pool = library({ 5: 40, 6: 40, 7: 40 });
  const { Radio, Q } = host(pool);
  Radio.tuneIn({ size: 25, seed: 6 });
  Q.index = 16;                              // was the keep-tuned trigger
  Radio.onQueueChange();
  assert.equal(Q.items.length, 25, 'Replace mode does not grow the queue on advance');
});

scenario('replace-on-starts-a-new-queue-at-the-first-item', () => {
  const pool = library({ 5: 40, 6: 40 });
  const { Radio, Q, toasts } = host(pool);
  assert.equal(Radio.replace, true, 'Replace is on by default');
  Radio.tuneIn({ size: 25, seed: 1 });
  const firstOrder = Q.items.map(it => it.label);
  assert.equal(Q.index, 0);
  Radio.tuneIn({ size: 25, seed: 2 });
  assert.equal(Q.items.length, 25, 'the new draw replaces the old queue');
  assert.equal(Q.index, 0, 'playback restarts at the first of the new draw');
  assert.match(toasts[toasts.length - 1].msg, /^Tuned in to Whole wheel: 25 tracks/);
  assert.equal(Q.radioOk, true, 'a replaced queue is still a pristine station');
  // Undo restores the pre-replace queue (items + index).
  toasts[toasts.length - 1].opts.action.onClick();
  assert.equal(Q.items.length, 25);
  assert.deepEqual(Q.items.map(it => it.label), firstOrder, 'the old queue comes back');
  assert.equal(Q.radioOk, true);
});

scenario('replace-off-appends', () => {
  const pool = library({ 5: 40, 6: 40 });
  const { Radio, Q, toasts } = host(pool);
  Radio.setReplace(false);
  assert.equal(Radio.replace, false);
  Radio.tuneIn({ size: 25, seed: 1 });
  Radio.tuneIn({ size: 25, seed: 2 });
  assert.equal(Q.items.length, 50, 'appends when Replace is off');
  assert.match(toasts[toasts.length - 1].msg, /^Added 25 from Whole wheel/);
});

scenario('replace-undo-from-an-empty-queue-stops-cleanly', () => {
  const pool = library({ 5: 30 });
  const { Radio, Q, toasts } = host(pool);
  Radio.tuneIn({ size: 25, seed: 1 });
  assert.equal(Q.items.length, 25);
  toasts[0].opts.action.onClick();           // Undo the first (empty-queue) tune-in
  assert.equal(Q.items.length, 0);
  assert.equal(Q.active, false, 'the queue stops cleanly');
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

scenario('graph-flow-scope-lineage-animates-edges', () => {
  const { Radio } = graphHost();
  // Default station: anchors ringed, Dhanammal's bani edges flowing.
  let scope = Radio.flowScope();
  assert.ok(scope.primary.includes('vina_dhanammal'));
  assert.ok(scope.primary.includes('tyagaraja'));
  assert.deepEqual(Array.from(scope.edgeNodes).sort(), ['dh1', 'vina_dhanammal']);
  // recordings: ring the node only, no edges.
  Radio.onGraphNode('s2');
  scope = Radio.flowScope();
  assert.deepEqual(Array.from(scope.primary), ['s2']);
  assert.equal(scope.edgeNodes.length, 0, 'recordings carries no flow edges');
  // lineage: root ring + the whole downstream tree edges.
  Radio.onGraphNode('guru');
  Radio.setReach('lineage');
  scope = Radio.flowScope();
  assert.deepEqual(Array.from(scope.primary), ['guru']);
  assert.deepEqual(Array.from(scope.edgeNodes).sort(), ['guru', 's1', 's2', 's3']);
  // bani: direct shishyas ringed; only those edges flow.
  Radio.setReach('bani');
  scope = Radio.flowScope();
  assert.deepEqual(Array.from(scope.secondary).sort(), ['s1', 's3']);
  assert.deepEqual(Array.from(scope.edgeNodes).sort(), ['guru', 's1', 's3']);
  // compositions (composer node): ring only, no edges.
  Radio.onGraphNode('tyagaraja');
  scope = Radio.flowScope();
  assert.deepEqual(Array.from(scope.primary), ['tyagaraja']);
  assert.equal(scope.edgeNodes.length, 0);
  Radio.toggle(false);
  assert.equal(Radio.flowScope(), null, 'radio off clears the flow scope');
});

scenario('wheel-flow-runs-whole-wheel-and-wrap', () => {
  const { Radio } = host(library({ 5: 3 }));
  const all = new Set();
  for (let m = 1; m <= 72; m++) all.add(m);
  const runs = set => Array.from(Radio.melaRuns(set), r => r.a0 + ':' + r.a1);
  assert.deepEqual(runs(all), ['0:360'], 'whole wheel is one full-circle run');
  assert.deepEqual(runs(new Set([72, 1])), ['355:365'], 'mela 72 and 1 merge across 0°');
  assert.deepEqual(runs(new Set([5, 50])), ['20:25', '245:250']);
});

scenario('wheel-box-flow-bounds-the-live-wdp-selection-chain', () => {
  const { Radio } = host(library({ 28: 4 }));
  Radio.toggle(true);
  const ui = { detailOpen: true, compOpen: false, recOpen: false,
               chipSelected: false, activeRow: false };
  // Swara-only station: ring mela runs flow, no WDP box is the filter.
  Radio.onWheelFacet('madhyama', 1);
  assert.deepEqual(Array.from(Radio.wheelBoxScope(ui)), []);
  // Mela facet: the whole detail card is the selection.
  Radio.onWheelFacet('mela', 28);
  assert.deepEqual(Array.from(Radio.wheelBoxScope(ui)), ['detail-panel']);
  // Raga facet with a selected chip: chip + composition card (desktop), chip only (mobile).
  Radio.onWheelFacet('raga', 'harikambhoji');
  assert.deepEqual(Array.from(Radio.wheelBoxScope(ui)), ['detail-panel']);
  assert.deepEqual(Array.from(Radio.wheelBoxScope(Object.assign({}, ui, { chipSelected: true }))),
    ['raga-chip']);
  assert.deepEqual(Array.from(Radio.wheelBoxScope(Object.assign({}, ui, { chipSelected: true, compOpen: true }))),
    ['raga-chip', 'comp-panel']);
  // Composition facet with an active row: row + recordings leaf.
  Radio.onWheelFacet('comp', 'c28');
  assert.deepEqual(Array.from(Radio.wheelBoxScope(Object.assign({}, ui, {
    chipSelected: true, compOpen: true, activeRow: true, recOpen: true }))),
    ['comp-row', 'rec-panel']);
  assert.deepEqual(Array.from(Radio.wheelBoxScope(Object.assign({}, ui, {
    chipSelected: true, compOpen: true, activeRow: true }))),
    ['comp-row']);
  // Closed detail card or radio off: nothing is bounded.
  assert.deepEqual(Array.from(Radio.wheelBoxScope(Object.assign({}, ui, { detailOpen: false }))), []);
  Radio.toggle(false);
  assert.deepEqual(Array.from(Radio.wheelBoxScope(ui)), []);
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

scenario('graph-tune-in-tags-the-station', () => {
  const { Radio, Q } = graphHost();
  Radio.onGraphNode('guru');
  Radio.tuneIn({ seed: 1, size: 25 });
  assert.equal(Q.items.length, 3);
  assert.ok(Q.items.every(it => it.meta.radio === 'g:guru:bani::'));
  assert.equal(Radio.lastStation.node, 'guru');
});


// ── Chrome: strip, reach menu, mobile sheet, editor commands ─────────────────
const byId = (doc, id) => doc.getElementById(id);
const stripBody = doc => byId(doc, 'radio-strip').querySelector('.radio-body');
const tuneBtn = doc => doc.querySelector('.radio-tune');

scenario('strip-pill-turns-radio-on-and-shows-the-station', () => {
  const { Radio, doc } = host(library({ 5: 80, 6: 70 }));
  assert.equal(byId(doc, 'radio-toggle').getAttribute('aria-pressed'), 'false');
  byId(doc, 'radio-toggle').click();
  assert.equal(Radio.on, true);
  assert.equal(byId(doc, 'radio-toggle').getAttribute('aria-pressed'), 'true');
  assert.ok(doc.body.classList.contains('radio-on'));
  assert.ok(byId(doc, 'radio-strip').classList.contains('radio-on'));
  assert.ok(stripBody(doc), 'the body is mounted in the bay strip on desktop');
  assert.match(doc.querySelector('.radio-chips').textContent, /Whole wheel/);
  assert.equal(doc.querySelector('.radio-count').textContent, '150 tracks');
  assert.equal(tuneBtn(doc).textContent, 'Tune in');
  assert.equal(doc.querySelector('.radio-size').value, '100');
  assert.equal(doc.querySelector('.radio-tune').disabled, false);
});

scenario('strip-offers-queue-all-when-the-pool-fits', () => {
  const { Radio, doc } = host(library({ 5: 6 }));
  Radio.toggle(true);
  assert.equal(tuneBtn(doc).textContent, 'Queue all 6');
  tuneBtn(doc).click();
  assert.equal(Radio.lastStation.id, 'w:all');
});

scenario('strip-empty-pool-disables-tune-in-with-a-hint', () => {
  const { Radio, doc } = host(library({ 5: 6 }));
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 2);
  assert.equal(doc.querySelector('.radio-count').textContent, 'Nothing recorded here yet');
  assert.match(doc.querySelector('.radio-hint').textContent, /Widen the selection/);
  assert.equal(tuneBtn(doc).disabled, true);
});

scenario('strip-facet-chip-x-removes-that-facet', () => {
  const { Radio, doc } = host(library({ 5: 6 }));
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 1);
  Radio.onWheelFacet('riga', 0);
  const chips = doc.querySelectorAll('.radio-chip');
  assert.equal(chips.length, 2);
  assert.match(chips[1].textContent, /R\u2081G\u2081/);
  chips[1].querySelector('button').click();
  assert.deepEqual(facetKinds(Radio), ['madhyama']);
  assert.equal(doc.querySelectorAll('.radio-chip').length, 1);
});

scenario('strip-size-and-replace-controls-drive-radio', () => {
  const { Radio, doc } = host(library({ 5: 80 }));
  Radio.toggle(true);
  const sel = doc.querySelector('.radio-size');
  sel.value = '25';
  (sel.listeners.change || []).forEach(fn => fn());
  assert.equal(Radio.size, 25);
  tuneBtn(doc).click();
  assert.equal(Radio.lastStation.size, 25);
  const replace = doc.querySelector('.radio-replace').querySelector('input');
  assert.equal(replace.checked, true, 'Replace defaults on');
  replace.checked = false;
  (replace.listeners.change || []).forEach(fn => fn());
  assert.equal(Radio.replace, false);
  Radio.setReplace(true);
});

scenario('graph-strip-node-chip-reach-menu-and-filter-chips', () => {
  const { Radio, ctx, doc } = graphHost();
  // The strip chrome lives on graphHost's document.
  const dd = new FakeNode('li'); dd.className = 'filter-dropdown-item';
  dd.setAttribute('data-group', 'instrument'); dd.setAttribute('data-key', 'vocal'); dd.textContent = 'Vocal';
  doc.body.appendChild(dd);
  ctx.toggleFilterItem = item => { ctx.activeFilters.instrument.delete(item.getAttribute('data-key')); Radio._changed(); };
  ctx.activeFilters.instrument.add('vocal');
  Radio.onGraphNode('guru');
  const chips = doc.querySelectorAll('.radio-chip');
  assert.match(chips[0].textContent, /guru's bani/);
  assert.match(chips[1].textContent, /Vocal/);
  // reach menu
  chips[0].querySelectorAll('button')[0].click();
  const items = doc.querySelector('.radio-reach-menu').children;
  assert.equal(items.length, 3);
  assert.equal(items[1].getAttribute('aria-selected'), 'true');
  items[2].click();
  assert.equal(Radio.graph.reach, 'lineage');
  assert.equal(doc.querySelector('.radio-reach-menu'), null, 'the menu closes on pick');
  // filter chip ×
  doc.querySelectorAll('.radio-chip')[1].querySelector('button').click();
  assert.equal(ctx.activeFilters.instrument.size, 0);
  assert.equal(doc.querySelectorAll('.radio-chip').length, 1);
});

scenario('mobile-tab-turns-radio-on-folds-reopens-and-turns-off', () => {
  const { Radio, doc } = host(library({ 5: 30 }), { __mobile: true });
  const tab = byId(doc, 'tab-radio'), sheet = byId(doc, 'radio-sheet');
  assert.ok(sheet.querySelector('.radio-body'), 'on mobile the body is mounted in the sheet');
  tab.click();
  assert.equal(Radio.on, true);
  assert.ok(sheet.classList.contains('radio-sheet-open'));
  assert.ok(tab.classList.contains('radio-active'));
  // The tab is the maximize/minimize affordance: tapping it while open
  // minimizes radio — folds the sheet and turns the mode off.
  tab.click();
  assert.equal(sheet.classList.contains('radio-sheet-open'), false, 'the tab folds the sheet');
  assert.equal(Radio.on, false, 'the tab turns radio off (minimize = inactive)');
  assert.equal(tab.classList.contains('radio-active'), false);
  tab.click();
  assert.equal(Radio.on, true, 'a tap on the folded sheet turns radio on again');
  assert.ok(sheet.classList.contains('radio-sheet-open'));
  tab.click();
  assert.equal(Radio.on, false, 'a tap with it open turns radio off');
  assert.equal(tab.classList.contains('radio-active'), false);
  // A drawer fold is not a deliberate minimize: radio stays on.
  Radio.toggle(true);
  Radio.foldSheet();
  assert.equal(sheet.classList.contains('radio-sheet-open'), false);
  assert.equal(Radio.on, true, 'Radio.foldSheet keeps radio on');
});

scenario('mobile-sheet-publishes-measured-height-for-toast-placement', () => {
  const { Radio, doc } = host(library({ 5: 30 }), { __mobile: true });
  const tab = byId(doc, 'tab-radio'), sheet = byId(doc, 'radio-sheet');
  const published = () => doc.documentElement.style._v['--radio-sheet-h'];
  sheet.offsetHeight = 137;
  assert.equal(published(), '0px', 'a folded sheet reserves no toast offset');
  tab.click();
  assert.equal(published(), '137px', 'opening publishes the measured sheet height');
  sheet.offsetHeight = 161;
  Radio._changed();
  assert.equal(published(), '161px', 'content changes republish the height');
  Radio.foldSheet();
  assert.equal(published(), '0px', 'folding clears the toast offset even while radio stays on');
  tab.click();
  assert.equal(published(), '161px', 'reopening restores the measured offset');
});

scenario('radio-mode-suppresses-selection-driven-panels', () => {
  const { Radio, doc } = host(library({ 5: 30 }), { __mobile: true });
  const sheet = byId(doc, 'radio-sheet');
  // Radio off: the view's clicks behave exactly as before.
  assert.equal(Radio.suppressesPanels(), false);
  byId(doc, 'tab-radio').click();
  assert.equal(Radio.on, true);
  assert.ok(sheet.classList.contains('radio-sheet-open'));
  // Radio mode on: raga/graph taps must retune, not open a drawer over it.
  assert.equal(Radio.suppressesPanels(), true);
  // The tab minimizes radio (off), so normal panel behaviour returns.
  byId(doc, 'tab-radio').click();
  assert.equal(Radio.on, false);
  assert.equal(sheet.classList.contains('radio-sheet-open'), false);
  assert.equal(Radio.suppressesPanels(), false);
  // A drawer fold is not a minimize: radio stays on and keeps suppressing.
  byId(doc, 'tab-radio').click();
  assert.equal(Radio.on, true);
  Radio.foldSheet();
  assert.equal(Radio.on, true, 'a drawer fold leaves radio on');
  assert.equal(Radio.suppressesPanels(), true);
});

scenario('retune-replaces-only-upcoming-station-items', () => {
  const pool = library({ 5: 60, 6: 60 });
  const { Radio, Q } = host(pool);
  Radio.setReplace(false);
  Q.start([{ media: 'youtube:HAND00000001', label: 'mine', meta: {} }], 0);
  Radio.tuneIn({ size: 25, seed: 1 });
  Q.addItem({ media: 'youtube:HAND00000002', label: 'later', meta: {} });
  Q.jumpTo(5);
  const before = Q.items.slice();
  const keptHead = before.slice(0, 6);
  Radio.retune();
  assert.equal(Q.items.length, before.length, 'same size');
  assert.deepEqual(Q.items.slice(0, 6).map(it => it.label), keptHead.map(it => it.label), 'played + current stay');
  assert.ok(Q.items.some(it => it.label === 'mine'));
  assert.ok(Q.items.some(it => it.label === 'later'), 'hand-added upcoming items stay');
  const tail = Q.items.slice(6);
  assert.ok(tail.some(it => it.meta.radio) && tail.filter(it => it.meta.radio).every(it => !before.includes(it)),
    'upcoming station items were redrawn');
});

scenario('retune-undo-restores-the-queue', () => {
  const pool = library({ 5: 60 });
  const { Radio, Q, toasts } = host(pool);
  Radio.tuneIn({ size: 25, seed: 1 });
  const order = Q.items.map(it => it.label);
  Radio.retune();
  assert.notDeepEqual(Q.items.map(it => it.label), order);
  toasts[toasts.length - 1].opts.action.onClick();
  assert.deepEqual(Q.items.map(it => it.label), order);
  assert.equal(Q.radioOk, true, 'the restored queue is pristine again');
});

scenario('shuffle-undo-restores-order', () => {
  const { Q } = host([]);
  const items = Array.from({ length: 6 }, (_, i) => ({ media: 'youtube:U' + String(i).padStart(10, '0'), label: 'u' + i, meta: {} }));
  Q.start(items, 2);
  const order = Q.items.map(it => it.label), cur = Q.items[Q.index];
  const undo = Q.shuffle(() => 0.3);
  assert.equal(typeof undo, 'function');
  undo();
  assert.deepEqual(Q.items.map(it => it.label), order);
  assert.equal(Q.items[Q.index], cur, 'index follows the playing item back');
});

scenario('tune-in-minimizes-radio-mode-and-keeps-playing', () => {
  const { Radio, Q, doc } = host(library({ 5: 80 }));
  Radio.toggle(true);
  assert.equal(Radio.on, true);
  tuneBtn(doc).click();
  assert.equal(Radio.on, false, 'Tune in leaves radio mode');
  assert.equal(doc.body.classList.contains('radio-on'), false);
  assert.equal(Radio.suppressesPanels(), false, 'normal panels return after Tune in');
  assert.equal(Q.active, true, 'the populated queue starts playing');
  assert.equal(Q.index, 0);
  assert.ok(Q.items.length > 0 && Q.items.every(it => it.meta.radioDraw));
});

scenario('mobile-tune-in-folds-sheet-and-leaves-radio', () => {
  const { Radio, Q, doc } = host(library({ 5: 80 }), { __mobile: true });
  const tab = byId(doc, 'tab-radio'), sheet = byId(doc, 'radio-sheet');
  tab.click();
  assert.equal(Radio.on, true);
  assert.ok(sheet.classList.contains('radio-sheet-open'));
  sheet.querySelector('.radio-tune').click();
  assert.equal(Radio.on, false, 'Tune in minimizes radio');
  assert.equal(sheet.classList.contains('radio-sheet-open'), false, 'the sheet folds');
  assert.equal(tab.classList.contains('radio-active'), false);
  assert.equal(Radio.suppressesPanels(), false);
  assert.equal(Q.active, true, 'the player starts the queue');
});

scenario('provenance-names-the-station-or-says-built-by-hand', () => {
  const { Radio, Q } = host(library({ 5: 30 }));
  assert.equal(Radio.provenance(), null);
  Radio.toggle(true);
  Radio.onWheelFacet('madhyama', 1);
  Radio.tuneIn({ size: 25, seed: 1 });
  assert.deepEqual(Array.from(Radio.provenance().chips, c => c.label), ['M\u2081']);
  Q.removeWhere(it => !!it.meta.radio);
  assert.equal(Radio.provenance(), null, 'no tagged items left: built by hand');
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
