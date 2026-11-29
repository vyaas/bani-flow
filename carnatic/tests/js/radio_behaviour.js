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

module.exports = { scenario, scenarios, tpl, vm, assert, root };

if (require.main === module) {
  let failed = 0;
  for (const [name, fn] of scenarios) {
    try { fn(); console.log('ok   ' + name); }
    catch (e) { failed++; console.log('FAIL ' + name + '\n  ' + (e && e.stack || e)); }
  }
  process.exit(failed ? 1 : 0);
}
