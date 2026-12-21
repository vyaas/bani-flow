// archive_behaviour.js — ADR-222 offline playback resolver behavioural tests.
// Run one scenario: node carnatic/tests/js/archive_behaviour.js <name>
// Run all:          node carnatic/tests/js/archive_behaviour.js
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const TEMPLATES = path.resolve(__dirname, '..', '..', 'render', 'templates');
const archiveSrc = fs.readFileSync(path.join(TEMPLATES, 'archive.js'), 'utf8');
const providersSrc = fs.readFileSync(path.join(TEMPLATES, 'media_providers.js'), 'utf8');
const mpSrc = fs.readFileSync(path.join(TEMPLATES, 'media_player.js'), 'utf8');

function grab(src, startMarker, endMarker, file) {
  const a = src.indexOf(startMarker);
  if (a < 0) throw new Error(`anchor missing in ${file}: ${startMarker}`);
  const b = src.indexOf(endMarker, a);
  if (b < 0) throw new Error(`end anchor missing in ${file}: ${endMarker}`);
  return src.slice(a, b);
}
const MOUNT_SRC = grab(mpSrc, 'function mountPlayer(videoWrap', '// ── ADR-158: tap-zone gesture layer', 'media_player.js');

const MANIFEST = {
  schema_version: 1,
  entries: {
    AAAAAAAAAAA: {
      provider: 'youtube',
      file: 'youtube/AAAAAAAAAAA.mp4',
      url: '/archive/media/youtube/AAAAAAAAAAA.mp4',
      mime: 'video/mp4',
      bytes: 123,
    },
  },
};

function makeSandbox(search, manifest) {
  let created = [];
  function makeEl(tag) {
    const el = {
      tagName: String(tag).toUpperCase(),
      attrs: {},
      children: [],
      listeners: {},
      className: '',
      textContent: '',
      style: { setProperty() {} },
      dataset: {},
      parentNode: null,
      classList: {
        add() {},
        remove() {},
        toggle() {},
        contains() { return false; },
      },
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return this.attrs[k]; },
      appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
      removeChild(c) { this.children = this.children.filter(x => x !== c); c.parentNode = null; return c; },
      querySelector(sel) {
        const cls = sel.startsWith('.') ? sel.slice(1) : null;
        for (const c of this.children) {
          if (cls && String(c.className).split(/\s+/).includes(cls)) return c;
          const found = c.querySelector ? c.querySelector(sel) : null;
          if (found) return found;
        }
        return null;
      },
      addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
      dispatch(type) { (this.listeners[type] || []).forEach(fn => fn({ type })); },
      remove() { this.removed = true; },
    };
    Object.defineProperty(el, 'src', {
      get() { return el.attrs.src || ''; },
      set(v) { el.attrs.src = String(v); },
    });
    return el;
  }
  const document = {
    createElement(tag) { const el = makeEl(tag); created.push(el); return el; },
  };
  const sandbox = {
    console, JSON, Object, Array, Math, Promise, Set, Map, Uint8Array,
    parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent,
    URL, URLSearchParams, document,
    fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve(manifest) }),
    location: { search },
    __created: () => created,
    __resetCreated: () => { created = []; },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(providersSrc, sandbox, { filename: 'media_providers.js' });
  vm.runInContext(archiveSrc, sandbox, { filename: 'archive.js' });
  // mountPlayer slice with the shared stubs it needs outside Plyr.
  vm.runInContext(`
    function embedUrl(media, sec) { return (media && media.url) || ('yt:' + (media && media.provider_id)); }
    ${MOUNT_SRC}
    globalThis.__T = { mountPlayer };
  `, sandbox, { filename: 'mount_slice.js' });
  return sandbox;
}

async function ready(sb) {
  if (sb.Archive && sb.Archive._ready) await sb.Archive._ready;
  if (sb.Archive) await sb.Archive.init();
}

const scenarios = {
  async 'offline-resolver-local-source'() {
    const sb = makeSandbox('?offline=1', MANIFEST);
    await ready(sb);
    assert.strictEqual(sb.Archive.isOffline(), true);
    const logical = sb.parseMediaUrl('https://youtu.be/AAAAAAAAAAA?t=120');
    assert.strictEqual(sb.mediaKey(logical), 'youtube:AAAAAAAAAAA');
    const playback = sb.Archive.resolvePlayback(logical);
    assert(playback, 'expected local playback source');
    assert.strictEqual(playback.provider, 'video');
    assert.strictEqual(playback.url, '/archive/media/youtube/AAAAAAAAAAA.mp4');
    assert.strictEqual(playback.start, 120);
    // logical media identity is untouched
    assert.strictEqual(logical.provider, 'youtube');
    assert.strictEqual(logical.url, 'https://youtu.be/AAAAAAAAAAA?t=120');
    assert.strictEqual(sb.mediaKey(logical), 'youtube:AAAAAAAAAAA');
  },

  async 'missing-entry-strict-unavailable'() {
    const sb = makeSandbox('?offline=1', MANIFEST);
    await ready(sb);
    const logical = sb.parseMediaUrl('https://youtu.be/BBBBBBBBBBB');
    assert.strictEqual(sb.Archive.resolvePlayback(logical), null);
    const wrap = sb.document.createElement('div');
    sb.__resetCreated();
    const ctrl = sb.__T.mountPlayer(wrap, logical, 0, []);
    assert.strictEqual(ctrl, null);
    const tags = sb.__created().map(e => e.tagName);
    assert(!tags.includes('IFRAME'), 'must mount no iframe/YouTube source');
    assert(!tags.includes('VIDEO'), 'must mount no video source');
    const notice = wrap.querySelector('.archive-unavailable');
    assert(notice, 'shows offline copy unavailable notice');
    assert(String(notice.children[0].textContent).includes('Offline copy unavailable'));
  },

  async 'local-mount-preserves-identity'() {
    const sb = makeSandbox('?offline=1', MANIFEST);
    await ready(sb);
    const logical = sb.parseMediaUrl('https://youtu.be/AAAAAAAAAAA?t=300');
    const wrap = sb.document.createElement('div');
    sb.__resetCreated();
    const ctrl = sb.__T.mountPlayer(wrap, logical, 300, []);
    assert(ctrl && ctrl.kind === 'native', 'mounts native HTML5 local video');
    const tags = sb.__created().map(e => e.tagName);
    assert(!tags.includes('IFRAME'), 'no YouTube iframe in offline mode');
    const video = sb.__created().find(e => e.tagName === 'VIDEO');
    assert(video, 'video element created');
    assert.strictEqual(video.src, '/archive/media/youtube/AAAAAAAAAAA.mp4');
    assert(wrap.querySelector('.archive-badge'), 'offline badge shown');
    // queue/logical identity unchanged
    assert.strictEqual(sb.mediaKey(logical), 'youtube:AAAAAAAAAAA');
    assert.strictEqual(logical.provider, 'youtube');
  },

  async 'playback-failure-no-fallback'() {
    const sb = makeSandbox('?offline=1', MANIFEST);
    await ready(sb);
    const logical = sb.parseMediaUrl('https://youtu.be/AAAAAAAAAAA');
    const wrap = sb.document.createElement('div');
    sb.__resetCreated();
    const ctrl = sb.__T.mountPlayer(wrap, logical, 0, []);
    assert(ctrl && ctrl.kind === 'native');
    const video = sb.__created().find(e => e.tagName === 'VIDEO');
    assert(video);
    // Simulate local element error → notice + session failure memo, no fallback.
    video.dispatch('error');
    assert(wrap.querySelector('.archive-unavailable'), 'unavailable notice after local error');
    assert.strictEqual(sb.Archive.isFailed(logical), true);
    assert.strictEqual(sb.Archive.resolvePlayback(logical), null);
    sb.__resetCreated();
    const ctrl2 = sb.__T.mountPlayer(wrap, logical, 0, []);
    assert.strictEqual(ctrl2, null, 'failed entry is memoised for the session');
    const tags2 = sb.__created().map(e => e.tagName);
    assert(!tags2.includes('IFRAME') && !tags2.includes('VIDEO'));
  },

  async 'offline-off-behaves-normally'() {
    const sb = makeSandbox('', MANIFEST);
    await ready(sb);
    assert.strictEqual(sb.Archive.isOffline(), false);
    const logical = sb.parseMediaUrl('https://youtu.be/AAAAAAAAAAA');
    const playback = sb.Archive.resolvePlayback(logical);
    assert.strictEqual(playback, logical, 'normal mode returns logical media unchanged');
  },
};

async function main() {
  const name = process.argv[2];
  const names = name ? [name] : Object.keys(scenarios);
  for (const n of names) {
    if (!scenarios[n]) { console.error('unknown scenario ' + n); process.exit(2); }
    await scenarios[n]();
    console.log('ok ' + n);
  }
}
main().catch(err => { console.error(err && err.stack || err); process.exit(1); });
