'use strict';

// ADR-208 grand-search row intent ordering and composer chip behaviour.
// Executes the real search.js under a small DOM/chip-factory stub and drives
// the input listener to inspect rendered rows. Run:
//   node carnatic/tests/js/search_behaviour.js
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../../..');
const SEARCH_SRC = fs.readFileSync(
  path.join(root, 'carnatic/render/templates/search.js'), 'utf8'
);

class FakeNode {
  constructor(tag) {
    this.tagName = (tag || '#text').toUpperCase();
    this.children = [];
    this.parentNode = null;
    this.attrs = {};
    this._cls = new Set();
    this.listeners = {};
    this._text = '';
    this.style = {};
    this.value = '';
    this.title = '';
    this.type = '';
    const self = this;
    this.classList = {
      add: c => self._cls.add(c),
      remove: c => self._cls.delete(c),
      contains: c => self._cls.has(c),
      toggle: (c, f) => {
        if (f === undefined ? !self._cls.has(c) : f) self._cls.add(c);
        else self._cls.delete(c);
      },
    };
  }
  get className() { return Array.from(this._cls).join(' '); }
  set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); }
  get textContent() {
    return this._text + this.children.map(c => c.textContent).join('');
  }
  set textContent(v) {
    this.children = [];
    this._text = String(v);
  }
  set innerHTML(v) {
    this.children = [];
    this._text = '';
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  appendChild(c) {
    if (c && c.isFragment) {
      while (c.children.length) this.appendChild(c.children[0]);
      return c;
    }
    if (c.parentNode) c.parentNode.removeChild(c);
    c.parentNode = this;
    this.children.push(c);
    return c;
  }
  removeChild(c) {
    const i = this.children.indexOf(c);
    if (i >= 0) this.children.splice(i, 1);
    c.parentNode = null;
    return c;
  }
  addEventListener(type, fn) {
    (this.listeners[type] = this.listeners[type] || []).push(fn);
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = n => n.children.forEach(c => {
      if (sel === '.track-result' && c._cls.has('track-result')) out.push(c);
      walk(c);
    });
    walk(this);
    return out;
  }
  focus() {}
  blur() {}
  scrollIntoView() {}
}

const RAGAS = [
  { id: 'surutti', name: 'Surutti', aliases: ['Surati'], melakarta: 28 },
];
const COMPS = [
  { id: 'janani_ninnuvina', title: 'Janani Ninnuvina', composer_id: 'tyagaraja', raga_id: 'surutti' },
];
const COMPOSERS = [{ id: 'tyagaraja', name: 'Tyagaraja', musician_node_id: 'tyagaraja' }];
const LABELS = {
  tm_krishna: 'T.M. Krishna',
  tyagaraja: 'Tyagaraja',
  accompanist: 'R. Accompanist',
};

function perfRef(overrides) {
  return Object.assign({
    recording_id: 'rec1',
    title: 'AIR 1960',
    short_title: 'AIR 1960',
    date: '1960-01-01',
    offset_seconds: 0,
    display_title: 'Janani Ninnuvina',
    subject: null,
    composition_id: 'janani_ninnuvina',
    raga_id: 'surutti',
    tala: 'adi',
    composer_id: 'tyagaraja',
    media: { provider: 'youtube', id: 'VPERF' },
    performers: [{ musician_id: 'tm_krishna', role: 'vocal' }],
  }, overrides || {});
}

function track(overrides) {
  return Object.assign({
    media: { provider: 'youtube', id: 'VTRACK' },
    media_key: 'youtube:VTRACK',
    label: 'Janani Ninnuvina',
    composition_id: 'janani_ninnuvina',
    raga_id: 'surutti',
    composer_id: 'tyagaraja',
    performers: [],
  }, overrides || {});
}

function loadSearch(opts) {
  opts = opts || {};
  const input = new FakeNode('input');
  input.placeholder = 'Search musicians, ragas, compositions, recordings';
  const dropdown = new FakeNode('div');
  const close = new FakeNode('button');
  const body = new FakeNode('body');
  const played = [];
  const added = [];
  let refits = 0;
  const doc = {
    body,
    getElementById: id => {
      if (id === 'track-search-input') return input;
      if (id === 'track-search-dropdown') return dropdown;
      if (id === 'search-close') return close;
      return null;
    },
    createElement: t => new FakeNode(t),
    createDocumentFragment: () => {
      const f = new FakeNode('#fragment');
      f.isFragment = true;
      return f;
    },
    addEventListener() {},
  };
  const sandbox = {
    document: doc,
    MediaQueue: {
      playContent: item => played.push(item),
      addItem: item => added.push(item),
    },
    refitViewWindow: () => { refits++; },
    matchMedia: () => ({ matches: opts.phone !== false }),
    console,
    JSON,
    Map,
    Set,
    WeakMap,
    Object,
    Array,
    String,
    Number,
    Infinity,
    mediaKey: m => (m && m.provider && m.id) ? m.provider + ':' + m.id : '',
    recordings: opts.recordings || [],
    perfToPerf: opts.perfToPerf || {},
    elements: opts.elements || [],
    ragas: opts.ragas || RAGAS,
    compositions: opts.compositions || COMPS,
    composers: opts.composers || COMPOSERS,
    resolveNode: id => {
      const label = LABELS[id];
      return label ? { data: k => (k === 'label' ? label : null) } : null;
    },
    applyChipRole() {},
  };
  sandbox._buildMusicianChipForFooter = (nodeId, artistName) => {
    if (!nodeId && !artistName) return null;
    const el = doc.createElement('span');
    el.className = 'musician-chip';
    el.textContent = artistName || nodeId;
    return el;
  };
  sandbox._buildSubjectChips = subjects => {
    const out = [];
    (subjects.raga_ids || []).forEach(id => {
      const el = doc.createElement('span');
      el.className = 'raga-chip';
      el.textContent = 'raga:' + id;
      out.push(el);
    });
    (subjects.composition_ids || []).forEach(id => {
      const el = doc.createElement('span');
      el.className = 'comp-chip';
      el.textContent = 'comp:' + id;
      out.push(el);
    });
    return out;
  };
  sandbox.buildComposerChip = (compositionId, composerIdOverride) => {
    const id = composerIdOverride;
    if (!id) return null;
    const el = doc.createElement('span');
    el.className = 'composer-chip';
    el.textContent = 'composer:' + id;
    return el;
  };
  sandbox.window = sandbox;
  vm.runInNewContext(SEARCH_SRC, sandbox);
  return {
    sandbox,
    input,
    dropdown,
    close,
    body,
    played,
    added,
    get refits() { return refits; },
    focus() { input.listeners.focus[0](); },
    pressClose() { close.listeners.click[0](); },
    run(q) {
      input.value = q;
      input.listeners.input[0]();
      return dropdown.children
        .filter(row => !row._cls.has('track-result-empty'))
        .map(row => {
          const chips = row.children[0];
          return chips ? chips.children.map(c => c.className) : [];
        });
    },
    chipTexts(q) {
      input.value = q;
      input.listeners.input[0]();
      return dropdown.children
        .filter(row => !row._cls.has('track-result-empty'))
        .map(row => {
          const chips = row.children[0];
          return chips ? chips.children.map(c => c.className + '|' + c.textContent) : [];
        });
    },
  };
}

const scenarios = [];
const scenario = (name, fn) => scenarios.push([name, fn]);
const orderOf = classNames => classNames.map(c => ({
  'musician-chip': 'musician',
  'raga-chip': 'raga',
  'comp-chip': 'composition',
  'composer-chip': 'composer',
  'yt-label-chip': 'label',
}[c] || c));

function baseData() {
  return {
    perfToPerf: { 'rec1::1': [perfRef()] },
    elements: [{ data: { id: 'tm_krishna', label: 'T.M. Krishna', tracks: [track()] } }],
  };
}

scenario('row-order-follows-query-intent', () => {
  const s = loadSearch(baseData());
  const expectations = [
    ['TM Krishna', ['musician', 'raga', 'composition', 'composer']],
    ['Surutti', ['raga', 'composition', 'composer', 'musician']],
    ['Janani Ninnuvina', ['composition', 'raga', 'composer', 'musician']],
    ['Tyagaraja', ['composer', 'composition', 'raga', 'musician']],
    ['AIR 1960', ['musician', 'raga', 'composition', 'composer']],
  ];
  expectations.forEach(([q, expected]) => {
    const rows = s.run(q);
    assert.ok(rows.length > 0, q + ': no rows');
    rows.forEach((chips, i) => {
      assert.deepEqual(orderOf(chips), expected, q + ' row ' + i);
    });
  });
});

scenario('multi-entity-query-promotes-matched-roles', () => {
  const s = loadSearch(baseData());
  const rows = s.run('surutti tyagaraja');
  assert.deepEqual(orderOf(rows[0]), ['raga', 'composer', 'composition', 'musician']);
});

scenario('incidental-token-match-does-not-displace-template', () => {
  // A second T.M. Krishna track whose composition title contains "Krishna"
  // must not promote the composition role for the query "TM Krishna".
  const ref = perfRef({
    display_title: 'Krishna Nee Begane',
    composition_id: 'krishna_nee_begane',
    raga_id: 'surutti',
    media: { provider: 'youtube', id: 'VINCIDENT' },
  });
  const comps = COMPS.concat([{
    id: 'krishna_nee_begane', title: 'Krishna Nee Begane',
    composer_id: 'tyagaraja', raga_id: 'surutti',
  }]);
  const s = loadSearch({
    perfToPerf: { 'rec1::1': [perfRef()], 'rec1::2': [ref] },
    compositions: comps,
  });
  const rows = s.run('TM Krishna');
  assert.equal(rows.length, 2);
  rows.forEach(chips => {
    assert.deepEqual(orderOf(chips), ['musician', 'raga', 'composition', 'composer']);
  });
});

scenario('composer-chip-shows-without-composition', () => {
  const ref = perfRef({
    composition_id: null,
    display_title: 'Alapana',
    media: { provider: 'youtube', id: 'VNCOMP' },
  });
  const s = loadSearch({ perfToPerf: { 'rec1::1': [ref] } });
  const texts = s.chipTexts('Tyagaraja');
  assert.ok(texts.length === 1, 'expected one row');
  assert.ok(texts[0].some(t => t.indexOf('composer-chip|composer:tyagaraja') === 0),
    'composer chip missing: ' + JSON.stringify(texts[0]));
  assert.ok(!texts[0].some(t => t.indexOf('comp-chip|') === 0),
    'no composition chip expected: ' + JSON.stringify(texts[0]));
});

scenario('track-entry-role-surfaces-and-composer', () => {
  const tr = track({ composition_id: null, composer_id: 'tyagaraja', label: 'Alapana' });
  const s = loadSearch({ elements: [{ data: { id: 'tm_krishna', label: 'T.M. Krishna', tracks: [tr] } }] });
  const rows = s.run('tyagaraja');
  assert.deepEqual(orderOf(rows[0]), ['composer', 'raga', 'musician']);
  const texts = s.chipTexts('tyagaraja');
  assert.ok(texts[0].some(t => t.indexOf('composer-chip|composer:tyagaraja') === 0));
});

scenario('track-index-entry-shape-is-unchanged', () => {
  const s = loadSearch(baseData());
  const entries = s.sandbox.TrackIndex.entries();
  assert.equal(entries.length, 2);
  const keys = Object.keys(entries[0]).sort();
  assert.deepEqual(keys, [
    'facets', 'item', 'phrases', 'sortDate', 'sortOffset', 'sortTitle', 'words',
  ]);
  assert.ok(Object.isFrozen(entries[0].facets));
});

scenario('word-prefix-and-whole-name-narrowing-unchanged', () => {
  const s = loadSearch(baseData());
  const entries = s.sandbox.TrackIndex.entries();
  // "tm" matches T.M. Krishna; "atma" must not match a substr anywhere.
  const out = s.run('tm krishna');
  assert.equal(out.length, 2, 'both perf and track match the musician phrase');
  assert.equal(s.run('atma').length, 0);
});

scenario('phone-search-fills-the-row-on-focus-and-close-clears', () => {
  const s = loadSearch(baseData());
  assert.equal(s.input.placeholder, 'Search');
  s.focus();
  assert.ok(s.body.classList.contains('search-open'), 'focus fills the header row');
  assert.notEqual(s.input.placeholder, 'Search', 'the open field says what is searchable');
  assert.equal(s.refits, 0, 'opening search must not move the view');
  s.run('tyagaraja');
  assert.equal(s.dropdown.style.display, 'block');
  s.pressClose();
  assert.equal(s.body.classList.contains('search-open'), false);
  assert.equal(s.dropdown.style.display, 'none');
  assert.equal(s.input.value, '');
  assert.equal(s.input.placeholder, 'Search');
});

scenario('desktop-search-never-enters-the-phone-state', () => {
  const s = loadSearch(Object.assign(baseData(), { phone: false }));
  s.focus();
  assert.equal(s.body.classList.contains('search-open'), false);
  assert.match(s.input.placeholder, /^Search musicians/);
});

scenario('phone-search-retracts-on-play-and-enqueue', () => {
  const s = loadSearch(baseData());
  s.focus();
  s.run('tyagaraja');
  const row = s.dropdown.children.find(r => !r._cls.has('track-result-empty'));
  assert.ok(row, 'expected a result row');
  // Play (row children: chips, play, enqueue) clears the query and retracts.
  row.children[1].listeners.click[0]({ stopPropagation() {} });
  assert.equal(s.played.length, 1);
  assert.equal(s.input.value, '');
  assert.equal(s.body.classList.contains('search-open'), false);

  const s2 = loadSearch(baseData());
  s2.focus();
  s2.run('tyagaraja');
  const row2 = s2.dropdown.children.find(r => !r._cls.has('track-result-empty'));
  row2.children[2].listeners.click[0]({ stopPropagation() {} });
  assert.equal(s2.added.length, 1);
  assert.equal(s2.input.value, '', 'enqueue clears the query too');
  assert.equal(s2.body.classList.contains('search-open'), false, 'enqueue retracts too');
});

scenario('phone-search-clears-the-query-on-result-chip-navigation', () => {
  const s = loadSearch(baseData());
  s.focus();
  s.run('tyagaraja');
  assert.ok(s.dropdown.listeners.click && s.dropdown.listeners.click[0]);
  // Result chips stop propagation; the capture handler on the dropdown fires
  // first, clears the field, then dismisses before the chip opens its panel.
  s.dropdown.listeners.click[0]({
    target: { closest: sel => sel.indexOf('.raga-chip') >= 0 ? {} : null },
  });
  assert.equal(s.input.value, '', 'chip follow-through must clear the query');
  assert.equal(s.dropdown.style.display, 'none');
  assert.equal(s.body.classList.contains('search-open'), false);
});

let failed = 0;
scenarios.forEach(([name, fn]) => {
  try {
    fn();
    console.log('ok   ' + name);
  } catch (err) {
    failed++;
    console.error('FAIL ' + name + '\n' + (err && err.stack || err));
  }
});
if (failed) process.exitCode = 1;
