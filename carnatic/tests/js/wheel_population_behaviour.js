// wheel_population_behaviour.js — population sketch A behavioural guard.
// Extracts the real roll-up and scale helpers from raga_wheel.js. No DOM or
// rendered artefact is needed; fixtures prove the counting semantics directly.

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const WHEEL = path.resolve(__dirname, '..', '..', 'render', 'templates', 'raga_wheel.js');
const src = fs.readFileSync(WHEEL, 'utf8');
const a = src.indexOf('function _buildMelaPopulation(');
const b = src.indexOf('let _tooltipGroup = null;', a);
assert.ok(a >= 0 && b > a, 'population helper anchors must exist');

const sandbox = { Math, Number, Object, Array, Set };
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(
  "'use strict';\n" + src.slice(a, b) +
  '\nglobalThis.__P = { _buildMelaPopulation, _melaPopulationFraction };',
  sandbox,
  { filename: 'wheel_population.js' },
);
const P = sandbox.__P;

const ref = key => ({ media_key: key, lecturer_id: 'lecturer', label: key });
const melaByNum = {
  8: { id: 'thodi', name: 'Thodi' },
  16: { id: 'chakravakam', name: 'Chakravakam' },
};
const janyasByMela = { thodi: [{ id: 'janya_a' }, { id: 'janya_b' }] };
const compositions = [
  { id: 'comp_mela', raga_id: 'thodi' },
  { id: 'comp_janya', raga_id: 'janya_a' },
  { id: 'comp_other', raga_id: 'chakravakam' },
];
const ragaToPerf = {
  thodi: [{}, {}],
  janya_a: [{}],
  chakravakam: [{}],
};
const elements = [
  { data: { id: 'host', tracks: [
    { raga_id: 'janya_a' },
    { composition_id: 'comp_janya' }, // raga inferred through the composition
    { raga_id: 'chakravakam' },
    { kind: 'lecdem', raga_id: 'thodi' }, // never a recital recording
  ] } },
  { data: { id: 'edge', source: 'host', target: 'other', tracks: [{ raga_id: 'thodi' }] } },
];
const lecdemsAboutRaga = {
  thodi: [ref('shared'), ref('thodi_only')],
  janya_a: [ref('shared')], // duplicate within Thodi
  chakravakam: [ref('shared')], // but the same lecdem also touches this mela
};
const lecdemsAboutComposition = {
  comp_mela: [ref('shared')], // raga + composition subject is still one item
  comp_janya: [ref('comp_subject')],
};

function build() {
  return P._buildMelaPopulation(
    melaByNum, janyasByMela, compositions, ragaToPerf, elements,
    lecdemsAboutRaga, lecdemsAboutComposition,
  );
}

const scenarios = {
  'rolls-janya-content-into-parent-mela'() {
    const p = build();
    assert.deepStrictEqual(JSON.parse(JSON.stringify(p.thodi)), {
      janyas: 2, compositions: 2, recordings: 5, lecdems: 3, total: 12,
    });
  },

  'deduplicates-lecdems-within-but-not-across-melas'() {
    const p = build();
    assert.strictEqual(p.thodi.lecdems, 3, 'shared raga/comp references count once in Thodi');
    assert.strictEqual(p.chakravakam.lecdems, 1, 'the same lecdem still counts in Chakravakam');
    assert.deepStrictEqual(JSON.parse(JSON.stringify(p.chakravakam)), {
      janyas: 0, compositions: 1, recordings: 2, lecdems: 1, total: 4,
    });
  },

  'log-scale-has-empty-zero-visible-tail-and-full-maximum'() {
    assert.strictEqual(P._melaPopulationFraction(0, 100), 0);
    assert.strictEqual(P._melaPopulationFraction(100, 100), 1);
    assert.strictEqual(P._melaPopulationFraction(1, 10000), 0.12, 'one item keeps a visible stub');
    const small = P._melaPopulationFraction(10, 100);
    const large = P._melaPopulationFraction(50, 100);
    assert.ok(small > 0.12 && small < large && large < 1, 'log fill stays ordered below the max');
    assert.ok(large / small < 5,
      'a five-fold count difference produces a compressed visual difference');
  },
};

const selected = process.argv[2];
for (const [name, run] of Object.entries(scenarios)) {
  if (!selected || selected === name) {
    run();
    console.log('ok:', name);
  }
}
if (selected && !scenarios[selected]) {
  throw new Error('unknown scenario: ' + selected);
}
