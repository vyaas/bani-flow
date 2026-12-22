// player_state_sync_behaviour.js — ADR-188 playback-state sync behaviour.
//
// Run one scenario:  node carnatic/tests/js/player_state_sync_behaviour.js <name>
// Run all:           node carnatic/tests/js/player_state_sync_behaviour.js
// Driven by test_player_state_sync.py so it rides the normal pytest run.
//
// Contract under test: the Playlist Bar play/pause toggle and the current
// Playlist Editor row toggle mirror the live controller's play/pause state,
// even when playback starts or pauses outside the bar (autoplay on open, Plyr
// chrome, tap zones, keyboard).

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const TEMPLATES = path.resolve(__dirname, '..', '..', 'render', 'templates');

function grab(src, startMarker, endMarker, file) {
  const a = src.indexOf(startMarker);
  if (a < 0) throw new Error(`anchor missing in ${file}: ${startMarker}`);
  const b = src.indexOf(endMarker, a);
  if (b < 0) throw new Error(`end anchor missing in ${file}: ${endMarker}`);
  return src.slice(a, b);
}

const mpSrc = fs.readFileSync(path.join(TEMPLATES, 'media_player.js'), 'utf8');
const SLICE_PLAY_STATE = grab(
  mpSrc,
  'function _isCurrentPlaying()',
  'function _toggleVideoVisibility()',
  'media_player.js'
);

const sandbox = {
  console, JSON, Object, Array, Math, Promise, Set, Map,
  parseInt, parseFloat, isNaN,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

const HARNESS = `
'use strict';
var window = globalThis;

var playerRegistry = new Map();
var MediaQueue = { currentKey: null, items: [], index: -1, active: false };
var __suffix = '';
function _currentPlayerInst() {
  return MediaQueue.currentKey ? playerRegistry.get(MediaQueue.currentKey) : null;
}
function _holdToStopSuffix() { return __suffix; }

function makeBtn() {
  return {
    innerHTML: '', title: '', attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; },
  };
}
var barPlay = makeBtn();
var rowPlay = makeBtn();
var document = {
  getElementById(id) {
    if (id !== 'playlist-bar') return null;
    return { querySelector(sel) { return sel === '#pb-play' ? barPlay : null; } };
  },
  querySelector(sel) {
    return sel === '#hd-body .mp-queue-current .mp-queue-play' ? rowPlay : null;
  },
};

${SLICE_PLAY_STATE}

globalThis.__T = {
  MediaQueue, playerRegistry, barPlay, rowPlay,
  _isCurrentPlaying, _applyPlayPauseButton, _syncPlaybackState,
  setSuffix(s) { __suffix = s; },
};
`;

vm.runInContext(HARNESS, sandbox, { filename: 'player_state_sync_harness.js' });

const T = sandbox.__T;

function setPlaying(key, paused) {
  T.MediaQueue.currentKey = key;
  T.MediaQueue.active = true;
  T.playerRegistry.set(key, {
    controller: { isPaused() { return paused; } },
  });
}

const scenarios = {

  'controller-state-syncs-bar-and-current-row'() {
    const key = 'youtube:TRACK000001';
    setPlaying(key, true);
    T._syncPlaybackState();
    assert.strictEqual(T.barPlay.innerHTML, '&#9654;', 'paused bar shows ▶');
    assert.strictEqual(T.barPlay.attrs['aria-pressed'], 'false');
    assert.strictEqual(T.barPlay.title, 'Play / resume');
    assert.strictEqual(T.rowPlay.innerHTML, '&#9654;', 'paused current row shows ▶');
    assert.strictEqual(T.rowPlay.attrs['aria-pressed'], 'false');
    assert.strictEqual(T.rowPlay.title, 'Resume');

    // Autoplay / Plyr's own play flips the controller to playing; the next
    // state sync must show ❚❚ on both toggles.
    T.playerRegistry.set(key, {
      controller: { isPaused() { return false; } },
    });
    T._syncPlaybackState();
    assert.strictEqual(T.barPlay.innerHTML, '&#10074;&#10074;', 'playing bar shows ❚❚');
    assert.strictEqual(T.barPlay.attrs['aria-pressed'], 'true');
    assert.strictEqual(T.barPlay.title, 'Pause');
    assert.strictEqual(T.rowPlay.innerHTML, '&#10074;&#10074;', 'playing row shows ❚❚');
    assert.strictEqual(T.rowPlay.attrs['aria-pressed'], 'true');
    assert.strictEqual(T.rowPlay.title, 'Pause');

    // Pause again from anywhere must return both to ▶.
    T.playerRegistry.set(key, {
      controller: { isPaused() { return true; } },
    });
    T._syncPlaybackState();
    assert.strictEqual(T.barPlay.innerHTML, '&#9654;');
    assert.strictEqual(T.rowPlay.innerHTML, '&#9654;');
  },

  'apply-button-carries-optional-hold-suffix'() {
    const key = 'youtube:TRACK000002';
    setPlaying(key, true);
    T.setSuffix(' · hold to stop');
    T._applyPlayPauseButton(T.barPlay, false, 'Play / resume');
    assert.strictEqual(T.barPlay.title, 'Play / resume · hold to stop');

    T._applyPlayPauseButton(T.rowPlay, false, 'Play', '');
    assert.strictEqual(T.rowPlay.title, 'Play', 'non-current row gets no hold hint');
    assert.strictEqual(T.rowPlay.innerHTML, '&#9654;');
    T.setSuffix('');
  },
};

const name = process.argv[2];
if (name) {
  const fn = scenarios[name];
  if (!fn) throw new Error('unknown scenario: ' + name);
  fn();
  console.log('pass:', name);
} else {
  for (const [k, fn] of Object.entries(scenarios)) {
    fn();
    console.log('pass:', k);
  }
}
