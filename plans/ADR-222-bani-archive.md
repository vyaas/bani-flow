# ADR-222 — bani-archive: an offline video backup for every YouTube link

**Status**: Implemented — real end-to-end smoke passed 2026-12-21 (10 videos archived, verified, played under `bani-serve --offline`)
**Review decisions**: best-available video+audio quality; relocatable archive root;
`bani-serve --offline` flag; strict offline mode (no YouTube fallback); all four
inventory categories included; pacing/budgets as proposed.
**Date**: 2026-12-21
**Author**: pi (`bani-player` + `bani-coder` design pass)
**Depends on**: ADR-154 (MediaRef + provider registry), ADR-155 (Plyr-controlled
player), ADR-176 (queue advance/retarget), ADR-206 (radio rides MediaQueue)
**Scope**: new `carnatic/archive/` package and `bani-archive` entry point; new
`carnatic/render/templates/archive.js`; `carnatic/render/templates/media_player.js`
(one playback-resolution choke point); `carnatic/render/html_generator.py`
(script order); `carnatic/serve.py` (archive media routes + HTTP Range + `--offline`);
`carnatic/render/UIMAP.md`; new tests. **No canonical data JSON changes.**
**Supporting specs**:
- [`plans/bani-archive/01-inventory-and-catalog.md`](bani-archive/01-inventory-and-catalog.md)
- [`plans/bani-archive/02-fetcher-and-scheduling.md`](bani-archive/02-fetcher-and-scheduling.md)
- [`plans/bani-archive/03-offline-playback.md`](bani-archive/03-offline-playback.md)
- [`plans/bani-archive/04-operations-and-testing.md`](bani-archive/04-operations-and-testing.md)

**Branch (proposed)**: `adr/222-bani-archive`

---

## Context

Every playable item in Bani Flow currently resolves through ADR-154's `MediaRef`
to a YouTube video and is embedded by ADR-155's Plyr path. If a video is deleted,
made private, age-restricted, region-blocked, or the channel disappears, the
archive loses the recording permanently. There is no local copy anywhere.

The problem has three distinct parts:

1. **Inventory and mapping** — every YouTube video referenced by the canonical
   data, and every timestamp/segment that points into it, must be discoverable
   mechanically. A video may back a concert (many timestamped performances), a
   lecture-demonstration (segments), a recital track, a playlist entry, or the
   tanpura drone. One video must be backed up once, not once per timestamp.
2. **Downloading under YouTube's restrictions** — YouTube rate-limits and
   blocks automated bulk downloading. Downloads must be incremental (only
   missing videos), resumable, polite, and explicitly aware of ban signals so
   repeated runs slowly fill the archive instead of burning the IP.
3. **Offline playback** — a simple flag in Bani Flow must swap the media source
   to the local copy while preserving every other behaviour: queue identity,
   chapters and timestamps, markers, search, radio, permalinks, playlists,
   desktop and mobile players, volume, and share links.

### What exists today (measured at design time)

Canonical playback sources in `carnatic/data/` resolve to **724 unique YouTube
video IDs**:

| Surface | File(s) | Unique IDs | Timestamp-bearing records |
|---|---|---:|---|
| Concert recordings | `recordings/*.json` | 78 | 953 performances with `offset_seconds`/`timestamp` |
| Recital tracks | `musicians/*.json` `youtube[]` non-lecdem | 483 | URL `t` offsets parsed by `parse_media_url` |
| Lecture-demonstrations | `musicians/*.json` `youtube[]` `kind: lecdem` | 151 | 21 segment offsets in `segments[]` (151 entries) |
| Tanpura drone | `tanpura.json` | 12 | none (fixed tracks with duration) |

There is no overlap between the four categories at design time. Playlists
(`data/playlists/*.json`) reference `media_key` plus `start_seconds` and resolve
to existing videos; they add mappings, not new targets. `help/` has four
YouTube IDs, all already in the inventory, but help links are not a playback
surface and are not an archive authority.

Relevant existing machinery:

- `carnatic/render/media_providers.py` is the single URL → `MediaRef` parser.
- `carnatic/render/templates/media_providers.js` mirrors it and already maps
  the `video` provider to an HTML5 `<video>` source. Plyr drives HTML5 video
  natively, including seek, `timeupdate`, and `ended`.
- `media_player.js` `mountPlayer()` is the common embed point for both desktop
  and mobile players. Queue items are keyed by `mediaKey()` (`youtube:<id>`),
  not by a local path.
- `carnatic/serve.py` is a zero-dependency local HTTP server serving
  `graph.html`. It currently has no archive route and Python's stdlib
  `SimpleHTTPRequestHandler` does not implement HTTP Range requests, which
  HTML5 video seeking requires.
- `yt-dlp` is already a project dependency (present in `.bani-flow`), and
  `ffmpeg` is available on this host.
- `media-downloader/` (symlink to `../../repos/media-downloader`) is a Qt/C++
  GUI frontend to `yt-dlp`, licensed GPLv2/GPLv3. It has solved many of the same
  option/error/retry problems, but it is a desktop GUI, not embeddable in this
  MIT-licensed Python project.

### Forces in tension

- **Completeness vs. rate limits.** Bulk downloads attract blocks. One run must
  not try to finish all 724 videos; repeated bounded runs against the same
  idempotent state must be able to finish the archive over days or weeks.
- **Archive fidelity vs. storage and browser compatibility.** Full videos are
  needed for chapter/timestamp parity, and the archive must keep the **best
  available audio and video quality** (no resolution/bitrate cap). That makes
  storage a larger accepted cost; browser compatibility is handled by
  mux/remux/container policy and validation rather than by downscaling.
- **Queryability vs. the project's file-based data model.** The canonical data
  is JSON and hand-curated. Operational download state (attempts, cooldowns,
  hashes) is high-churn and belongs in a local database, not in source JSON.
- **Offline parity vs. identity.** `mediaKey()` is the identity of a track
  across queue, radio, playlists, permalinks, and the search index. Changing a
  MediaRef's provider to a local `video` path would break all of it. The
  logical identity must stay `youtube:<id>`; only the playback mount changes.
- **Learning from media-downloader vs. licensing.** Its GPL code must not be
  copied into this MIT codebase. Its CLI invocation patterns, presets, error
  taxonomy, archive concept, and operational lessons can be reimplemented.

---

## Decision

### D1 — Archive unit is a YouTube video, not a timestamped link

One archived file exists per unique YouTube video ID, regardless of how many
performances, segments, playlist entries, or lecdems reference it. Downloads
always fetch the full video; timestamps remain metadata overlays so existing
chapters, markers, `startSeconds`, and queue boundaries continue to work
unchanged. Partial/track-by-track downloads are out of scope.

### D2 — Canonical inventory is derived from source JSON, not `graph.json`

`bani-archive sync` scans `recordings/*.json`, `musicians/*.json` (`youtube[]`),
`tanpura.json`, and `playlists/*.json`, using the existing
`parse_media_url()` identity rules. It records a complete reference map
(video → surface, entity, label, timestamp/offset) and recomputes it on every
sync. Derived `graph.json` is never an archive authority. Non-YouTube providers
are counted as out-of-scope; YouTube IDs are deduplicated by video ID.

### D3 — SQLite catalog is the operational source of truth

`<archive-root>/catalog.sqlite` records videos, references/timestamps,
download attempts, runs, verification state, global cooldown, and errors.
`manifest.json` is a small derived export containing only verified archived
files, consumed by the player. Media files live under `<archive-root>/media/`
and are never committed to git. SQLite gives the "queryable database" directly
and through a small `bani-archive` CLI.

### D4 — Missing-only, content-verified archiving

A video is eligible for download only when it has at least one reference, has
no verified archived file, and is not in cooldown/backoff. yt-dlp's own
`--download-archive` file is treated as a derived interop artefact, not as the
authority, so a deleted or corrupt file can be detected and re-fetched.
Downloads go to a staging directory, are verified (file present, non-zero,
`ffprobe` duration/streams when available, SHA-256 recorded), then atomically
moved into the final media directory and committed to SQLite.

### D5 — One serial `yt-dlp` worker, reusing media-downloader's proven patterns

The fetcher invokes the venv's `yt-dlp` CLI as a subprocess (the same
architecture as media-downloader) with explicit arguments, deterministic
ID-based output filenames, `--ignore-config`, `--no-playlist`, metadata and
info-JSON capture. The default profile is **`best-available`**: the highest
quality video stream plus the highest quality audio stream yt-dlp offers for
the video, merged/muxed without downscaling or bitrate caps. Prefer a
browser-playable MP4 container when the best streams' codecs permit it;
otherwise retain/remux to the best compatible container, record the actual
format/container/MIME, and never silently downgrade quality. No parallel
downloads. Cookies and proxy are optional operator-supplied transport settings,
never required, never auto-rotated, and never committed.

### D6 — Ban-aware scheduler with a circuit breaker

Runs are idempotent, lock-protected, and budgeted (max items/bytes/time per
run) with a jittered pause between videos. Errors are classified:

- transient network/fragment/timeout → per-video exponential backoff;
- bot check, HTTP 403/429, "too many requests", or IP-block signatures →
  **run-level circuit breaker**: stop immediately, persist a global cooldown
  (exponential, capped), leave remaining videos untouched;
- permanent unavailable/private/removed/unsupported → terminal/bocked status
  requiring operator action or explicit recheck;
- auth/age-gated/format failures → blocked with a clear reason, no blind retry.

The runbook is a cron/systemd timer invoking `bani-archive run`; once the
cooldown expires, the next run resumes from the remaining missing set. There is
no automatic proxy rotation or anti-detection escalation.

### D7 — Offline mode is a playback-source swap, not an identity change

The operator-facing flag is `bani-serve --offline`, which opens the page with
`?offline=1` (the page-level switch; no toolbar toggle or localStorage
persistence for now). `archive.js` fetches `/archive/manifest.json` and, at
`mountPlayer()`, replaces a YouTube mount with the local `video` MediaRef when a
verified entry exists. The logical MediaRef and `mediaKey()` remain
`youtube:<id>`, so queue keys, playing indicators, search, radio, playlists,
permalinks, chapters, markers, and `startSeconds` are untouched. External
actions (copy link, watch on YouTube, share/permalink) continue to use the
original YouTube URL. **Offline mode is strict:** if an entry is absent, the
manifest is unavailable, or local playback fails, the item is unavailable with
a clear notice and **never falls back to YouTube**.

### D8 — Local archive playback needs Range-capable static serving

`bani-serve` gains `--archive-dir` (default: env `BANI_ARCHIVE_HOME` or
`<repo>/archive`), `--offline`, routes for `/archive/manifest.json` and
`/archive/media/...`, path-traversal protection, correct MIME types, HEAD and
HTTP Range (206/416) streaming for HTML5 seeking. `graph.html` stays
self-contained and no archive data is baked into it; the manifest is fetched at
runtime so downloading new videos does not require a `bani-render`. The
archive root is deliberately **relocatable**: all catalog and manifest paths
are relative, so the directory can be moved later and pointed at via
`BANI_ARCHIVE_HOME` / `--root` / `--archive-dir` without code changes. The
archive is local-only; a remote/CDN archive and service-worker PWA caching are
out of scope.

### D9 — Media-downloader reuse with a clean GPL boundary

Reuse the *ideas and CLI recipes* observed in media-downloader: yt-dlp CLI
setup, resolution presets, cookie/proxy flags, deterministic output template,
metadata JSON printing, archive-file concept, error-string taxonomy, batch-list
workflow, and partial-file handling. Do not copy or link its GPL source into
this MIT repository. Use `yt-dlp` directly via its CLI.

### D10 — Clear code and data boundaries

- New package `carnatic/archive/` owns inventory, catalog, fetcher, policy,
  manifest, and CLI; `pyproject.toml` adds `bani-archive = "carnatic.archive.cli:main"`.
- `carnatic/serve.py` owns local Range streaming and manifest route.
- `carnatic/render/templates/archive.js` owns client manifest/offline source
  resolution; `media_player.js` calls it at the single mount choke point.
- Canonical data JSON is read-only to the archive tool. Archive state and media
  live outside tracked data and are gitignored.

### D11 — Legal/rights gate is explicit

The tool is an archival backup mechanism, not a download-the-internet tool.
Operators are responsible for having the right to copy the referenced material
and for complying with YouTube's terms and applicable law. The design does not
include DRM circumvention, rate-limit evasion, automated proxy rotation, or
fake-identity infrastructure.

### D12 — Phased delivery

1. **P1 — Inventory + catalog + CLI query/plan** (no network): sync references,
   SQLite schema, status/plan/show/refs, manifest export, tests.
2. **P2 — Fetcher**: serial yt-dlp worker, staging/verification, missing-only
   eligibility, error taxonomy, backoff/cooldown, fake-yt-dlp integration tests.
3. **P3 — Operations**: budgeted runs, lockfile, cron/systemd runbook,
   status reporting, verify/retry/prune policy.
4. **P4 — Offline playback**: archive.js, mountPlayer swap, server Range
   routes, `?offline=1`, UI notice, JS/Python tests, UIMAP update.
5. **P5 — Hardening**: scheduled verification, reconcile drift, duration
   mismatch warnings. A visible UI toggle for offline mode is explicitly
   deferred; `bani-serve --offline` is the flag for now.

Each phase must keep `bani-render` and `python3 carnatic/cli.py validate`
green. No phase touches canonical data JSON.

---

## Consequences

**Positive**
- Every existing playback timestamp becomes addressable to a durable local
  copy; the same video is never downloaded twice for multiple tracks.
- Repeated bounded runs can complete the archive slowly without hammering
  YouTube; ban signals stop the run instead of escalating.
- Offline mode is a small, testable change at one player choke point and keeps
  all ADR-154/155/176/206 identity and queue semantics intact.
- The catalog is directly queryable (SQLite) and exports a tiny deterministic
  manifest for the browser.

**Costs / risks**
- Storage is non-trivial for hundreds of full concerts and one-hour tanpuras.
  Size is unknown until metadata or downloads happen; `plan` estimates before
  mass runs and `run` enforces byte/disk guards.
- Download success is at YouTube's sufferance. Cooldowns and retries reduce
  pressure but cannot guarantee completion; operator-supplied cookies/proxy
  may be needed for some videos.
- A second local server route expands `bani-serve`'s surface; it must validate
  paths and implement Range correctly.
- The archive database is a new operational artefact to back up and verify.
- GPL reuse must stay conceptual/CLI-level, not copied code.

---

## Confirmed decisions (user, 2026-12-21)

1. **Quality**: always download the **best available** video and audio quality;
   no resolution or bitrate cap.
2. **Archive location**: default `<repo>/archive/` (gitignored) is accepted, and
   the archive must be relocatable later via `BANI_ARCHIVE_HOME` / `--root` /
   `--archive-dir` without rewriting paths or code.
3. **Offline flag**: `bani-serve --offline` (setting `?offline=1`) is the flag
   for now; no UI toggle or localStorage requirement.
4. **Offline strictness**: strict — **no YouTube fallback** when a local copy is
   missing or fails; the item is unavailable with a notice.
5. **Pacing/budgets**: accepted as proposed (serial downloads, 30–120 s jittered
   pause, 5 videos/run default, cooldown 6h→24h→72h→7d), tunable after real
   runs.
6. **Inventory categories**: all of recordings, recital tracks, lecdems, and
   tanpura are downloaded; there is no default category exclusion.

---

## Acceptance criteria (after implementation)

- `bani-archive sync` on the current checkout reports 724 unique YouTube
  videos with references and timestamps, and is idempotent on repeat.
- `bani-archive run --limit 1` downloads one missing video through `yt-dlp`,
  verifies and catalogs it, and a second run selects a different missing video.
- Simulated bot-check/429 output stops the run, persists a cooldown, and leaves
  remaining videos ready for a later run; no parallel requests occur.
- Deleting a catalogued media file and running `bani-archive verify` marks it
  quarantined/missing and the next run re-fetches it.
- Downloaded media uses the best available video+audio streams (no quality cap)
  and records the chosen format/container/dimensions in the catalog.
- With `bani-serve --offline --archive-dir`, a catalogued video plays from
  localhost via HTML5/Plyr, seeks correctly (Range), preserves all
  timestamps/chapters/queue identity, and keeps copy/share links pointing at
  YouTube. Missing entries/missing manifest locally show unavailable and make
  **no YouTube playback fallback**.
- Moving `<archive-root>` to a new path and pointing
  `BANI_ARCHIVE_HOME`/`--archive-dir` at it preserves catalog/manifest access
  and offline playback without code or path rewrites.
- All new tests run without real network access; render gate and schema
  validation remain green.
