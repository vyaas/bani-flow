# 03 — Offline playback in Bani Flow

Parent: [ADR-222](../ADR-222-bani-archive.md)

This document specifies how the simple offline flag swaps the playback source
without changing player identity, timestamps, queue semantics, or any other
Bani Flow behaviour.

---

## 1. Current player contract (facts to preserve)

- `media_providers.js` parses a URL into a MediaRef
  `{provider, provider_id, url, start, controllable}`; `mediaKey()` produces
  `youtube:<video_id>`. `embedSource(ref)` maps YouTube to a Plyr YouTube
  embed and `video`/`audio` to a Plyr HTML5 source.
- `media_player.js` `resolveMedia()` normalises legacy IDs/keys/URLs into a
  MediaRef. `MediaQueue` keys items by `mediaKey()`. `openOrFocusPlayer()`
  routes through the queue; desktop `createPlayer()` and the mobile path both
  eventually call `mountPlayer()` to create the Plyr/iframe player.
- Chapters/markers come from `tracks` offsets; `startSeconds` is applied on
  player ready; `_retarget()` seeks an existing same-media window; ADR-176
  boundaries use item offsets; permalinks encode the media key and queue.
- `carnatic/serve.py` serves `graph.html` over localhost (YouTube rejects
  `file://` iframes). Its current `SimpleHTTPRequestHandler` has no Range
  support.
- `media_player.js` disables the volume slider for iframe (YouTube) providers;
  HTML5 local video supports volume natively.

The offline implementation must touch only the playback source resolution;
the logical MediaRef must not change.

---

## 2. Identity vs. playback source (the central rule)

**Logical media identity stays `youtube:<video_id>` everywhere.**

Do not mutate `media` objects inside `MediaQueue`, search, playlists, radio, or
permalinks to point at local files. Instead introduce one playback-resolution
step immediately before mounting:

```
logical media (youtube:<id>)
        │
        ▼
Archive.resolvePlayback(media)   ← only if offline flag is on + verified manifest entry
        │
        ├─ entry exists → local playback source {provider:'video', url:'/archive/media/...', controllable:true}
        └─ no entry     → unavailable notice (strict: NO YouTube fallback)
        │
        ▼
embedSource(playbackMedia) → Plyr (YouTube embed OR HTML5 <video>/<audio>)
```

Consequences:

- Queue keys, `currentKey`, playing indicators, `_retarget`, ADR-176
  boundaries, search results, radio station state, playlists, and permalinks
  are **unchanged**.
- Copy link / Watch on YouTube / share links / permalink encode/decode still
  use the original YouTube URL. Provenance is preserved; offline is a playback
  condition, not a change of media identity.
- The same mechanism works for recordings, recital tracks, lecdems, tanpura
  players that go through `mountPlayer`, and both desktop and mobile paths.
  Utility players (`openPlayer` for drone) must also route through the same
  resolver if they mount through `mountPlayer`; verify all mount call sites.
- External share links do not embed "offline" state; the recipient's own
  offline flag + archive decides their source. No permalink format change.

---

## 3. Offline flag semantics (strict)

The flag for now is **`bani-serve --offline`** (no toolbar toggle or
localStorage persistence in this cut). It opens
`http://localhost:<port>/graph.html?offline=1` and configures the archive dir;
it does not rewrite `graph.html`. The page-level switch is `?offline=1`
(absence/`0` = normal YouTube playback). A visible UI toggle is explicitly
deferred.

**Offline mode is always strict: there is no YouTube fallback.** If a video is
not in the manifest, the manifest is missing/failed to load, or local playback
fails, the item is shown as **offline copy unavailable** and no YouTube
iframe/embed is mounted and no YouTube playback request is made. The rest of
the app (graph, panels, search, queue metadata) remains usable; the app itself
never breaks.

Manifest load: on page boot, if offline mode is requested, `archive.js`
fetches `/archive/manifest.json` (same origin, `cache: no-store`) once, caches
the map in memory, and exposes readiness. If the fetch fails (404/no archive/
`file://`), offline mode stays on and every media item is simply unavailable
with a notice. A compact `Archive` API sketch:

```js
window.Archive = {
  enabled: false, manifest: null,
  async init(),                   // reads ?offline=1, fetches manifest if enabled
  entryFor(media),                // video_id → manifest entry or null
  resolvePlayback(media),         // returns local playback MediaRef or null
  isOffline(),
};
```

---

## 4. Mount integration (single choke point)

In `media_player.js`:

- `mountPlayer(videoWrap, media, startSeconds, markerPoints)` is the shared
  choke point used by desktop `createPlayer()` and the mobile mount path.
  Inside it, resolve the playback source strictly:

  ```js
  let playback = media;
  if (window.Archive && Archive.isOffline()) {
    playback = Archive.resolvePlayback(media);
    if (!playback) { showUnavailable(media); return null; } // NO YouTube fallback
  }
  ```

  Use `playback` for `embedSource`, provider checks, `<video>` vs YouTube/Vimeo
  target creation, and volume capability. Keep `media` (the original logical
  MediaRef) on the player instance for identity/registry/UI links.
- The raw-iframe fallback path (if Plyr/HTML5 is unavailable) must use the same
  resolved playback source rule: in offline mode it may only mount an archive
  source; if none exists it shows unavailable and never mounts YouTube.
- `embedSource` already handles `provider:'video'` by returning an HTML5
  `<video src>` source; `mountPlayer` creates `<video controls playsinline>`
  and Plyr drives it. No new provider is required, though the local MediaRef
  uses `provider:'video'`, `provider_id` = archive-relative path, `url` =
  `/archive/media/...`, `controllable:true`.
- Because `mountPlayer` owns `startSeconds`, `markerPoints`, `onTime`/
  `onEnded`, all chapters, markers, active-segment tracking, queue advance and
  retarget work unchanged on the local HTML5 player.
- If local playback errors (media element `error` event / Plyr error): show
  the unavailable notice/state; **do not fall back to YouTube**. Mark that
  entry failed for the session to avoid retry loops.

UI indication: a small, theme-tokenized badge/notice (e.g. "offline copy" vs
"YouTube") on the player/Playlist Bar or toast; keep it out of layout flow and
preserve the ADR-175/183/209 chrome contracts. No new overlay buttons. All
colors/typography come from `theme.py` / `:root` variables (ADR-028).

Volume: local HTML5 video has a real volume control, so `#pb-volume` should
be enabled for playback source `video` (rather than disabled as for iframes);
this is a natural parity improvement, not a queue/identity change.

---

## 5. Local media serving (`carnatic/serve.py`)

Offline copies are served from the local server, not `file://` (browser origin
restrictions and Range/seek requirements). Extend `serve.py`:

- CLI/config: `--archive-dir PATH` (precedence: explicit flag, then
  `$BANI_ARCHIVE_HOME`, then `<repo>/archive/`); `--offline` opens with
  `?offline=1`. The archive root is relocatable later — point the flag/env at
  the moved directory without path rewrites. Keep the existing default port
  and static `graph.html` behaviour.
- Routes:
  - `GET /archive/manifest.json` → `<archive-root>/manifest.json` with
    `Cache-Control: no-store`; 404 JSON/text when archive absent.
  - `GET|HEAD /archive/media/<relative-path>` → stream from
    `<archive-root>/media/<relative-path>` with Range support.
- HTTP Range contract:
  - `Accept-Ranges: bytes`; parse single `Range: bytes=start-end`/open-ended/
    suffix forms; return `206 Partial Content`, correct `Content-Range`,
    `Content-Length`, `Content-Type` (via `mimetypes`/manifest), and body
    slice; use streaming file reads, not loading the whole video.
  - Invalid/unsatisfiable ranges → `416` with `Content-Range: bytes */size`.
  - `HEAD` returns headers without body.
  - No directory listing. Reject paths containing `..`, null bytes, absolute
    paths, or resolved paths outside `<archive-root>/media` (use
    `Path.resolve()` + `is_relative_to`).
  - No-store for manifest; media may use a modest immutable cache header
    (files are content-addressed by ID and changed only on re-download).
- Existing `/graph.html` and asset serving remain unchanged. The server binds
  as before; operators should run it on a trusted network because the archive
  route exposes media to whoever can reach the port.
- This is a local archive server, not a remote streaming/CDN design; remote
  serving would reuse the same manifest/Range contract in a future ADR.

Why Range is mandatory: Plyr/HTML5 seeking (`player.currentTime = startSeconds`,
scrubbing, chapter jumps, relative seek) issues Range requests; without 206
responses browsers may fail to seek or fail to play larger MP4s efficiently.

---

## 6. Data/render impact

- `manifest.json` is fetched at runtime; `graph.html` does not embed the
  archive catalog and does not need `bani-render` after each download.
- Add `templates/archive.js` and load it after `media_providers.js` and before
  `media_player.js` in `html_generator.py` (update UIMAP §6.1 script order).
- Update UIMAP §5 (player owns offline source swap; DOM/state notes) and §6.2
  (Archive ↔ MediaQueue/player connection: Archive only supplies playback
  source, never a second queue/catalogue). Add a recipe note for offline mode
  and server routes.
- No changes to canonical data schema, no archive fields added to data JSON,
  no change to `mediaKey()` or provider parsing for remote URLs.

---

## 7. Acceptance cases for playback

- With offline mode off, every existing path behaves exactly as before (no
  manifest fetch needed or no-op).
- With `?offline=1` and a manifest entry, a recording track / recital / lecdem /
  tanpura mounts an HTML5 video from `/archive/media/...`, starts at its
  `startSeconds`, shows markers/chapters, seeks via Range, advances the queue,
  retargets same-video tracks, and preserves `mediaKey`/queue state/permalink.
- With an entry missing (or manifest absent), offline mode refuses to play
  with an "offline copy unavailable" notice and mounts no YouTube embed.
- With local playback failure, offline mode shows unavailable and does **not**
  fall back to YouTube; no infinite retry loop.
- Copy link/Watch on YouTube/permalink still reference the original YouTube
  URL; radio/search/playlists contain the same logical items.
- Server tests: Range 200/206/416/HEAD, path traversal rejected, correct MIME,
  manifest route no-store, archive absent behaves gracefully.
- JS behavioural test (Node, like existing `carnatic/tests/js/*`) proves
  identity/mediaKey unchanged while `mountPlayer` receives the local source,
  and missing entries in offline mode mount no YouTube source and show
  unavailable.
