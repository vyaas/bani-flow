'use strict';

// Execute the real background-tap registration from graph_view.js with a small
// DOM/cytoscape stub. This guards the interaction itself, not a Python mirror.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../../..');
const source = fs.readFileSync(
  path.join(root, 'carnatic/render/templates/graph_view.js'), 'utf8'
);
const start = source.indexOf('// ── background tap');
const end = source.indexOf('// ── Panel reset', start);
assert.ok(start >= 0 && end > start, 'background-tap handler not found');

const handlers = {};
let graphClassesCleared = 0;
let labelFocusAtSync;
let bottomSheetDismissals = 0;
let tutorialShows = 0;

const cy = {
  on(event, callback) { handlers[event] = callback; },
  elements() {
    return { removeClass(classes) {
      assert.equal(classes, 'faded highlighted');
      graphClassesCleared += 1;
    } };
  },
};

function element(initial = {}) {
  return {
    textContent: initial.textContent || '',
    value: initial.value || '',
    style: { display: initial.display || '' },
    onclick: null,
    classList: {
      values: new Set(initial.classes || []),
      add(name) { this.values.add(name); },
      remove(name) { this.values.delete(name); },
    },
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
global._focusedGraphNode = 'ramnad_krishnan';
global._currentPanelNodeId = 'ramnad_krishnan';
global.applyZoomLabels = function () {
  labelFocusAtSync = global._currentPanelNodeId;
};
global.dismissBottomSheet = function () { bottomSheetDismissals += 1; };

eval(source.slice(start, end));
assert.equal(typeof handlers.tap, 'function', 'background tap was not registered');
handlers.tap({ target: cy });

assert.equal(global._currentPanelNodeId, 'ramnad_krishnan',
  'background tap cleared the current musician/permalink state');
assert.equal(labelFocusAtSync, 'ramnad_krishnan',
  'label refresh ran after discarding the panel focus');
assert.equal(elements['node-name'].textContent, 'Ramnad Krishnan');
assert.equal(elements['node-wiki-link'].style.display, 'inline');
assert.equal(elements['rec-filter'].value, 'varali');
assert.equal(elements['recordings-panel'].style.display, 'block');
assert.equal(elements['musician-panel'].classList.values.has('panel-empty'), false);
assert.equal(elements['musician-tutorial'].style.display, 'none');
assert.equal(tutorialShows, 0, 'background tap restored the retired help deck');
assert.equal(graphClassesCleared, 1, 'temporary graph highlighting was not cleared');
assert.equal(bottomSheetDismissals, 1, 'mobile bottom sheet was not dismissed');

console.log('background tap preserves the populated musician panel');
