// concert_listing_behaviour.js — ADR-215 behavioural tests for the Playlist
// Editor's parent-concert disclosure.
//
// Run one scenario:  node carnatic/tests/js/concert_listing_behaviour.js <name>
// Run all:           node carnatic/tests/js/concert_listing_behaviour.js
// Driven by test_playlist_concert_listing.py so it rides the normal pytest run.
//
// Contract under test:
//   • a queued concert item resolves its parent recording by meta.recId;
//   • when an older producer omitted recId, the same recording resolves by
//     source media key;
//   • a non-concert item resolves no parent (no toggle);
//   • the concert programme flattens all sessions and sorts by offset;
//   • the listing marks queued / own offsets, and for the current item marks
//     the sounding track plus the track immediately after it ("Up next") from
//     the live playhead.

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
const providersSrc = fs.readFileSync(path.join(TEMPLATES, 'media_providers.js'), 'utf8');

const SLICE_RESOLVE_MEDIA = grab(mpSrc, 'function resolveMedia(arg)', '// embedUrl(media', 'media_player.js');
const SLICE_CONCERT = grab(mpSrc, 'const _openConcertTrees = new Set();', 'function _renderQueuePanel(panel) {', 'media_player.js');

const sandbox = {
  console, JSON, Object, Array, Math, Promise, Set, Map, Uint8Array,
  TextEncoder, TextDecoder, URLSearchParams, URL,
  parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

const HARNESS = `
'use strict';
var window = globalThis;

// Host stubs used only by helpers not exercised in the assertions.
var playerRegistry = new Map();
function _currentPlayerInst() { return null; }
var MediaQueue = { items: [], activeChapter: null };
var ragas = [], compositions = [];

${providersSrc}
${SLICE_RESOLVE_MEDIA}
${SLICE_CONCERT}

globalThis.__T = {
  _concertForQueueItem, _concertProgrammeFor, _concertListingRows,
  _concertQueueItemFor, _concertTreeKey,
};
`;
vm.runInContext(HARNESS, sandbox, { filename: 'adr215_concert_harness.js' });

const T = sandbox.__T;

const RECORDINGS = [
  {
    id: 'poonamallee_1965',
    video_id: 'ABCDEFGHIJK',
    url: 'https://youtu.be/ABCDEFGHIJK',
    title: 'Srinivasa Farms Concert, Poonamallee 1965',
    short_title: 'Poonamallee 1965',
    sessions: [
      {
        session_index: 1,
        performances: [
          { performance_index: 2, offset_seconds: 400, timestamp: '06:40', display_title: 'Second Kriti', raga_id: 'kalyani', tala: 'adi' },
          { performance_index: 1, offset_seconds: 0, timestamp: '00:00', display_title: 'First Kriti', raga_id: 'reetigowla', tala: 'adi' },
        ],
      },
      {
        session_index: 2,
        performances: [
          { performance_index: 1, offset_seconds: 900, timestamp: '15:00', display_title: 'Tani Avartanam', type: 'tani' },
        ],
      },
    ],
  },
  {
    id: 'other_concert',
    video_id: 'ZZZZZZZZZZZ',
    url: 'https://youtu.be/ZZZZZZZZZZZ',
    title: 'Other Concert',
    short_title: 'Other',
    sessions: [],
  },
];

function reset() {
  sandbox.recordings = JSON.parse(JSON.stringify(RECORDINGS));
}


function readMedia() {
  return 'youtube:ABCDEFGHIJK';
}

const scenarios = {

  'parent-resolves-by-rec-id'() {
    reset();
    const rec = T._concertForQueueItem({
      media: readMedia(), startSeconds: 400, meta: { recId: 'poonamallee_1965' },
    });
    assert.ok(rec, 'meta.recId resolves the parent concert');
    assert.strictEqual(rec.id, 'poonamallee_1965');
  },

  'parent-resolves-by-media-without-rec-id'() {
    reset();
    const rec = T._concertForQueueItem({
      media: readMedia(), startSeconds: 400, meta: {},
    });
    assert.ok(rec, 'a missing recId still resolves via the source media key');
    assert.strictEqual(rec.id, 'poonamallee_1965');
  },

  'non-concert-item-yields-no-parent'() {
    reset();
    const rec = T._concertForQueueItem({
      media: 'youtube:NOTACONCERT', startSeconds: 0, meta: {},
    });
    assert.strictEqual(rec, null, 'a standalone youtube entry has no parent concert');
  },

  'concert-programme-flattens-and-sorts'() {
    reset();
    const tracks = T._concertProgrammeFor(RECORDINGS[0]);
    assert.strictEqual(JSON.stringify(tracks.map(t => t.offset_seconds)), JSON.stringify([0, 400, 900]),
      'all sessions flatten into one offset-sorted programme');
    assert.strictEqual(JSON.stringify(tracks.map(t => t.display_title)),
      JSON.stringify(['First Kriti', 'Second Kriti', 'Tani Avartanam']));
  },

  'listing-marks-queued-and-own'() {
    reset();
    const rows = T._concertListingRows(RECORDINGS[0], {
      itemStart: 400, isCurrent: false, currentOffset: null,
      queuedOffsets: [400, 900],
    });
    assert.strictEqual(rows.length, 3);
    assert.strictEqual(JSON.stringify(rows.map(r => r.isOwn)), JSON.stringify([false, true, false]));
    assert.strictEqual(JSON.stringify(rows.map(r => r.isQueued)), JSON.stringify([false, true, true]));
    assert.strictEqual(JSON.stringify(rows.map(r => r.isPlaying)), JSON.stringify([false, false, false]));
    assert.strictEqual(JSON.stringify(rows.map(r => r.isNext)), JSON.stringify([false, false, false]));
  },

  'listing-track-builds-a-queue-item-with-boundary-and-recording'() {
    reset();
    const item = T._concertQueueItemFor(RECORDINGS[0],
      { offset_seconds: 400, display_title: 'Second Kriti', raga_id: 'kalyani',
        composition_id: 'comp2', tala: 'adi' },
      { meta: { nodeId: 'lead1' }, artistName: 'Lead Artist' });
    assert.ok(item, 'a concert listing track builds a queue item');
    assert.strictEqual(item.media.provider, 'youtube');
    assert.strictEqual(item.media.provider_id, 'ABCDEFGHIJK');
    assert.strictEqual(item.startSeconds, 400);
    assert.strictEqual(item.label, 'Second Kriti');
    assert.strictEqual(item.artistName, 'Lead Artist');
    assert.strictEqual(item.concertTitle, 'Poonamallee 1965');
    assert.strictEqual(item.meta.nodeId, 'lead1');
    assert.strictEqual(item.meta.ragaId, 'kalyani');
    assert.strictEqual(item.meta.compositionId, 'comp2');
    assert.strictEqual(item.meta.recId, 'poonamallee_1965');
    assert.strictEqual(item.meta.end_seconds, 900, 'boundary is the next concert track');
    assert.strictEqual(item.tracks.length, 3, 'full concert chapter list rides along');
    assert.strictEqual(item.tracks[0].offset_seconds, 0);

    const last = T._concertQueueItemFor(RECORDINGS[0],
      { offset_seconds: 900, display_title: 'Tani', type: 'tani' }, {});
    assert.strictEqual(last.meta.end_seconds, null, 'the final track has no next boundary');
    assert.strictEqual(last.label, 'Tani');
  },

  'listing-marks-playing-and-up-next-from-live-playhead'() {
    reset();
    // Current item is the 400s track, but the video has run on into the 900s
    // chapter (last-in-queue continuation): 900s is playing, nothing follows.
    const rows = T._concertListingRows(RECORDINGS[0], {
      itemStart: 400, isCurrent: true, currentOffset: 905,
      queuedOffsets: [400],
    });
    assert.strictEqual(JSON.stringify(rows.map(r => r.isPlaying)), JSON.stringify([false, false, true]));
    assert.strictEqual(JSON.stringify(rows.map(r => r.isNext)), JSON.stringify([false, false, false]));
    // Within the 400s chapter, the 900s track is the coming track.
    const mid = T._concertListingRows(RECORDINGS[0], {
      itemStart: 400, isCurrent: true, currentOffset: 450,
      queuedOffsets: [400],
    });
    assert.strictEqual(JSON.stringify(mid.map(r => r.isPlaying)), JSON.stringify([false, true, false]));
    assert.strictEqual(JSON.stringify(mid.map(r => r.isNext)), JSON.stringify([false, false, true]));
  },
};

const only = process.argv[2];
const names = only ? [only] : Object.keys(scenarios);
for (const name of names) {
  if (!scenarios[name]) { console.error('unknown scenario: ' + name); process.exit(2); }
  scenarios[name]();
  console.log('PASS ' + name);
}
