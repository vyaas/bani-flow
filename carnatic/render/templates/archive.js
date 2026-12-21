// archive.js — Offline archive playback source resolution (ADR-222 D7 / doc 03).
//
// Logical media identity stays youtube:<video_id> everywhere. In offline mode
// (?offline=1, set by `bani-serve --offline`) this module fetches the archive
// manifest once and maps a YouTube MediaRef to a local HTML5 `video` source.
// Strict mode: a missing entry or failed playback is unavailable and NEVER
// falls back to YouTube. The original MediaRef is never mutated.
(function () {
  'use strict';

  var _failed = new Set();

  function isOfflineQuery() {
    try {
      var search = (window && window.location && window.location.search) || '';
      var params = new URLSearchParams(search);
      var v = params.get('offline');
      return v === '1' || v === 'true';
    } catch (e) {
      return false;
    }
  }

  function normalizeMedia(media) {
    if (!media) return null;
    if (typeof media === 'object') return media;
    if (typeof media === 'string') {
      if (typeof parseMediaUrl === 'function' && /^https?:/.test(media)) {
        return parseMediaUrl(media);
      }
      if (media.indexOf(':') > 0) {
        var idx = media.indexOf(':');
        return { provider: media.slice(0, idx), provider_id: media.slice(idx + 1), url: '', start: 0, controllable: true };
      }
      return { provider: 'youtube', provider_id: media, url: 'https://youtu.be/' + media, start: 0, controllable: true };
    }
    return null;
  }

  function keyFor(media) {
    var m = normalizeMedia(media);
    if (!m || !m.provider || !m.provider_id) return null;
    return m.provider + ':' + m.provider_id;
  }

  var Archive = {
    enabled: false,
    manifest: null,
    loaded: false,

    init: function () {
      Archive.enabled = isOfflineQuery();
      Archive.loaded = false;
      Archive.manifest = null;
      if (!Archive.enabled) {
        Archive.loaded = true;
        return Promise.resolve(null);
      }
      if (typeof fetch !== 'function') {
        Archive.loaded = true;
        return Promise.resolve(null);
      }
      Archive._ready = fetch('/archive/manifest.json', { cache: 'no-store' })
        .then(function (res) {
          if (!res || !res.ok) throw new Error('manifest unavailable');
          return res.json();
        })
        .then(function (doc) {
          Archive.manifest = doc || null;
          Archive.loaded = true;
          return Archive.manifest;
        })
        .catch(function () {
          Archive.manifest = null;
          Archive.loaded = true;
          return null;
        });
      return Archive._ready;
    },

    isOffline: function () {
      return !!Archive.enabled;
    },

    entryFor: function (media) {
      var m = normalizeMedia(media);
      if (!m || m.provider !== 'youtube' || !m.provider_id) return null;
      if (!Archive.manifest || !Archive.manifest.entries) return null;
      return Archive.manifest.entries[m.provider_id] || null;
    },

    resolvePlayback: function (media) {
      var m = normalizeMedia(media);
      if (!m) return null;
      if (!Archive.isOffline()) return m;
      if (m.provider === 'video' || m.provider === 'audio') return m;
      var key = keyFor(m);
      if (key && _failed.has(key)) return null;
      var entry = Archive.entryFor(m);
      if (!entry || !entry.url) return null;
      return {
        provider: 'video',
        provider_id: entry.file || entry.url,
        url: entry.url,
        start: m.start || 0,
        controllable: true,
        archive: true,
      };
    },

    markFailed: function (media) {
      var key = keyFor(media);
      if (key) _failed.add(key);
    },

    isFailed: function (media) {
      var key = keyFor(media);
      return !!(key && _failed.has(key));
    },

    showUnavailable: function (container, media, message) {
      if (!container || typeof document === 'undefined') return;
      try {
        var existing = container.querySelector && container.querySelector('.archive-unavailable');
        if (existing && existing.parentNode) existing.parentNode.removeChild(existing);
        var note = document.createElement('div');
        note.className = 'archive-unavailable';
        var title = document.createElement('div');
        title.className = 'archive-unavailable-title';
        title.textContent = 'Offline copy unavailable';
        note.appendChild(title);
        if (message) {
          var detail = document.createElement('div');
          detail.className = 'archive-unavailable-detail';
          detail.textContent = String(message);
          note.appendChild(detail);
        }
        container.appendChild(note);
      } catch (e) {}
    },

    showBadge: function (container) {
      if (!container || typeof document === 'undefined') return;
      try {
        if (container.querySelector && container.querySelector('.archive-badge')) return;
        var badge = document.createElement('span');
        badge.className = 'archive-badge';
        badge.textContent = 'offline copy';
        container.appendChild(badge);
      } catch (e) {}
    },

    _resetForTests: function () {
      _failed = new Set();
      Archive.manifest = null;
      Archive.loaded = false;
    },
  };

  window.Archive = Archive;
  Archive.init();
})();
