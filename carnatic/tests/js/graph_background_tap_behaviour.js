'use strict';

// Execute the real background-tap and label-focus functions from graph_view.js
// with small DOM/cytoscape stubs. This guards the interaction itself, not a
// Python mirror.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../../..');
const source = fs.readFileSync(
  path.join(root, 'carnatic/render/templates/graph_view.js'), 'utf8'
);
const tapStart = source.indexOf('// ── background tap');
const tapEnd = source.indexOf('// ── Panel reset', tapStart);
const labelsStart = source.indexOf('function applyZoomLabels()');
const labelsEnd = source.indexOf("cy.on('zoom'", labelsStart);
assert.ok(tapStart >= 0 && tapEnd > tapStart, 'background-tap handler not found');
assert.ok(labelsStart >= 0 && labelsEnd > labelsStart, 'label-focus function not found');

const CANONICAL = [
  'muthuswami_dikshitar', 'shyama_shastri', 'tyagaraja', 'vina_dhanammal',
];
const handlers = {};
let graphClassesCleared = 0;
let bottomSheetDismissals = 0;
let tutorialShows = 0;

function classList(initial = []) {
  return {
    values: new Set(initial),
    add(name) { this.values.add(name); },
    remove(name) { this.values.delete(name); },
    toggle(name, force) {
      if (force) this.values.add(name);
      else this.values.delete(name);
    },
  };
}

function edgeCollection() {
  const classes = classList();
  return {
    classes,
    addClass(name) { classes.add(name); },
    removeClass(name) { classes.remove(name); },
  };
}

const nodesById = new Map();
function graphNode(id, neighborIds = []) {
  const node = {
    classes: classList(['faded']),
    id() { return id; },
    selected() { return false; },
    hasClass(name) { return this.classes.values.has(name); },
    addClass(name) { this.classes.add(name); },
    removeClass(name) { this.classes.remove(name); },
    toggleClass(name, force) { this.classes.toggle(name, force); },
    neighborhood() {
      return { nodes: () => neighborIds.map(neighborId => nodesById.get(neighborId)) };
    },
    connectedEdges() { return edgeCollection(); },
  };
  nodesById.set(id, node);
  return node;
}

const anchorNodes = CANONICAL.map(id => graphNode(id));
const ramnad = graphNode('ramnad_krishnan', ['semmangudi_srinivasa_iyer']);
graphNode('semmangudi_srinivasa_iyer');
graphNode('lalgudi_jayaraman');
const nodes = [...nodesById.values()];
const edges = edgeCollection();
const chips = new Map(nodes.map(node => [node.id(), { classList: classList() }]));

const cy = {
  on(event, callback) { handlers[event] = callback; },
  elements() {
    return { removeClass(classes) {
      assert.equal(classes, 'faded highlighted');
      graphClassesCleared += 1;
      nodes.forEach(node => classes.split(' ').forEach(name => node.removeClass(name)));
      classes.split(' ').forEach(name => edges.removeClass(name));
    } };
  },
  nodes() { return nodes; },
  edges() { return edges; },
  getElementById(id) { return nodesById.get(id) || null; },
};

function element(initial = {}) {
  return {
    textContent: initial.textContent || '',
    value: initial.value || '',
    style: { display: initial.display || '' },
    onclick: null,
    classList: classList(initial.classes || []),
  };
}

const elements = {
  'node-name': element({ textContent: 'Ramnad Krishnan' }),
  'node-wiki-link': element({ display: 'inline' }),
  'musician-panel': element(),
  'rec-filter': element({ value: 'varali' }),
  'node-info': element({ display: 'block' }),
  'lineage-popup-btn': element({ display: 'inline' }),
  'lineage-popup': element({ display: 'none' }),
  'recordings-panel': element({ display: 'block' }),
  'edge-info': element({ display: 'none' }),
  'musician-tutorial': element({ display: 'none' }),
};

global.window = {
  _collapseMobilePlayer: undefined,
  showPanelTutorial(slot) {
    assert.equal(slot, 'musician');
    tutorialShows += 1;
  },
};
global.document = {
  getElementById(id) { return elements[id] || null; },
  querySelector() { return null; },
};
global.TRINITY_IDS = new Set([
  'tyagaraja', 'muthuswami_dikshitar', 'shyama_shastri',
]);
global._cyChipMap = chips;
global._isDefaultView = () => true;
global.scheduleCyChipSync = () => {};
global._focusedGraphNode = 'ramnad_krishnan';
global._canvasFocusNodeId = 'ramnad_krishnan';
global._currentPanelNodeId = 'ramnad_krishnan';
global.dismissBottomSheet = function () { bottomSheetDismissals += 1; };

eval('global.applyZoomLabels = ' + source.slice(labelsStart, labelsEnd).trim());
eval(source.slice(tapStart, tapEnd));
assert.equal(typeof handlers.tap, 'function', 'background tap was not registered');
handlers.tap({ target: cy });

assert.equal(global._currentPanelNodeId, 'ramnad_krishnan',
  'background tap cleared the current musician/permalink state');
assert.equal(global._canvasFocusNodeId, null,
  'background tap retained the visited musician as canvas focus');
assert.equal(elements['node-name'].textContent, 'Ramnad Krishnan');
assert.equal(elements['node-wiki-link'].style.display, 'inline');
assert.equal(elements['rec-filter'].value, 'varali');
assert.equal(elements['recordings-panel'].style.display, 'block');
assert.equal(elements['musician-panel'].classList.values.has('panel-empty'), false);
assert.equal(elements['musician-tutorial'].style.display, 'none');
assert.equal(tutorialShows, 0, 'background tap restored the retired help deck');
assert.equal(graphClassesCleared, 1, 'temporary graph highlighting was not cleared');
assert.equal(bottomSheetDismissals, 1, 'mobile bottom sheet was not dismissed');

function assertCanonicalFocus() {
  const lit = nodes.filter(node => !node.hasClass('chip-faded')).map(node => node.id()).sort();
  const named = nodes
    .filter(node => !chips.get(node.id()).classList.values.has('chip-hidden'))
    .map(node => node.id()).sort();
  assert.deepEqual(lit, CANONICAL, 'non-canonical nodes remained lit');
  assert.deepEqual(named, CANONICAL, 'non-canonical labels remained visible');
  assert.equal(anchorNodes.length, 4);
}
assertCanonicalFocus();
// Later pan/zoom/label refreshes must not resurrect the panel subject's focus.
global.applyZoomLabels();
assertCanonicalFocus();

console.log('background tap preserves the panel and restores canonical canvas focus');
