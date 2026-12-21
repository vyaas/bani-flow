# 01 — Inventory, timestamp mapping, and the archive catalog

Parent: [ADR-222](../ADR-222-bani-archive.md)

This document specifies what `bani-archive` considers "the archive universe",
how every YouTube reference and its timestamps are mapped, and the storage and
database model.

---

## 1. Inventory sources and adapters

The inventory is rebuilt from **canonical source files**, never from derived
`graph.json` or `graph.html`. It is deterministic, offline, and read-only with
respect to those files. Each source gets a small adapter that emits:

- a **target**: one unique YouTube video ID (`youtube:<id>`);
- zero or more **references**: where and at what timestamp that video is used.

Use `carnatic.render.media_providers.parse_media_url()` (imported, not
reimplemented) as the single URL→MediaRef parser so `youtu.be/`, `watch?v=`,
`embed/`, `shorts/`, and timestamped URL forms stay identical to the player's
identity rules. Only `provider == "youtube"` targets are in scope for this
cut; other providers are counted and reported as `out_of_scope` rather than
silently dropped.

**All four playback surfaces are unconditionally in scope**: concert recordings,
recital tracks, lecdems, and tanpura drone tracks. `sync`/`run` have **no default
category exclusion**; `--category` is only an explicit operator filter for
triage. Playlists contribute additional timestamp mappings to existing targets,
not new categories. Help/sources links are not a separate playback authority;
the four help YouTube IDs currently overlap the playback inventory. If
`sync --check-all` finds any unmodelled YouTube URL in canonical data, it is
reported as a warning so the inventory adapter is extended rather than
silently missing a video.

| Source | Adapter output | Reference surface | Timestamp source |
|---|---|---|---|
| `carnatic/data/recordings/*.json` | target from `video_id` (fallback `url`) | `recording.performance` | one ref per performance: `offset_seconds` (fallback parse `timestamp`), optional `duration_seconds`, `end_seconds` inferred from next offset when no duration |
| `carnatic/data/musicians/*.json` → `youtube[]` (non-lecdem) | target from entry `url` | `recital.track` | `parse_media_url(url).start` (URL `t`/`start`), else 0 |
| `carnatic/data/musicians/*.json` → `youtube[]` `kind: "lecdem"` | target from entry `url` | `lecdem` plus one ref per `segments[]` item | segment offset seconds; entry offset from URL |
| `carnatic/data/tanpura.json` | target from `id`/`url` | `tanpura` | 0; `duration` copied when present |
| `carnatic/data/playlists/*.json` | target from `items[].media_key` (`youtube:<id>`) or item `media` | `playlist.item` | `start_seconds` |
| `help/*.json`, `sources[]`, Wikipedia links | **not an authority** | — | currently all four help YouTube IDs coincide with playback targets; any unmodelled YouTube URL is reported by `sync --check-all` so no canonical URL is silently missed |

Each reference carries enough context to answer "what timestamp is this?": a
stable reference key (source file + record identity), surface kind, entity IDs
(recording, musician/lecturer, composition, raga, playlist), human label,
`offset_seconds`, `end_seconds` (nullable), original `timestamp` string, and
optional notes. Duplicate references to the same video (e.g. a playlist entry
and its source performance) are distinct rows with distinct surfaces; they do
not create duplicate targets.

### 1.1 URL canonicalisation and dedupe

- Target key is the 11-character YouTube video ID. Canonical URL stored for
  downloads is `https://www.youtube.com/watch?v=<id>`.
- All URL forms and aliases collapse to the same ID via `parse_media_url`.
- If a URL matches YouTube but yields no valid 11-character ID, the adapter
  records a `dirty_reference` diagnostic and does not create a target.
- Data edits (adding a track, removing a recording) are picked up by the next
  `sync`. References for removed entries disappear from the references table;
  the archived media target is **not** deleted automatically. It is marked
  `unreferenced` so curation mistakes cannot destroy backups. `prune` is a
  separate, explicit, confirmed operation.

### 1.2 Why full video, not timestamps

Every target is downloaded in full. Timestamps are a lens onto the file, not a
download boundary: a concert video backs dozens of performances and a lecdem
video backs segments. Downloading full videos keeps chapter markers, queue
`end_seconds`, ADR-176 retarget boundaries, and mid-track permalinks identical
to YouTube playback. Segment offsets are preserved in the reference map and can
be verified against the archived duration later.

---

## 2. Filesystem layout

The archive root is configurable, default `<repo>/archive/` (gitignored), or
`$BANI_ARCHIVE_HOME`.

```
<archive-root>/
  config.json                 # operator config; no secrets committed
  catalog.sqlite              # authoritative operational DB
  manifest.json               # derived playback index (verified entries only)
  yt-dlp-archive.txt          # derived interop file, rebuildable from catalog
  media/
    youtube/
      <video_id>.mp4          # final verified media (extension recorded in DB)
  meta/
    <video_id>.info.json      # yt-dlp metadata snapshot (provenance)
  staging/
    <video_id>/               # in-progress .part files / pre-merge outputs
  logs/
    run-<run_id>.log          # captured yt-dlp stdout/stderr (bounded tail)
```

Rules:

- No media binary ever lives under `carnatic/data/` or in git. Media files are
  filesystem blobs referenced by relative path from SQLite, not SQLite BLOBs,
  so they can stream via HTTP Range and the catalog stays small/queryable.
- Filenames use only the YouTube ID plus final extension, so titles with
  Unicode/slashes/long names cannot break filesystems (this also eliminates
  media-downloader's filename-too-long fallback path for our output template).
- Final media path is relative in the catalog and manifest; the archive root
  can be moved later to a different path/disk and served with
  `BANI_ARCHIVE_HOME` / `--root` / `--archive-dir` without rewriting rows or
  manifest URLs. No absolute archive paths are stored in SQLite or the manifest.
- `meta/<id>.info.json` is retained with title/uploader/duration/upload_date/
  selected format for provenance and future re-verification.

---

## 3. SQLite catalog schema (sketch)

SQLite (Python stdlib `sqlite3`) is the operational source of truth. WAL mode,
foreign keys on, one writer (the CLI) via a run lock.

```sql
-- one row per unique YouTube target
CREATE TABLE videos (
  video_id          TEXT PRIMARY KEY,          -- 11-char YouTube ID
  provider          TEXT NOT NULL DEFAULT 'youtube',
  canonical_url     TEXT NOT NULL,
  title             TEXT,
  uploader          TEXT,
  duration_seconds  INTEGER,
  upload_date       TEXT,
  status            TEXT NOT NULL DEFAULT 'missing',
    -- missing | ready | in_progress | archived | retry_wait |
    -- unavailable | needs_auth | format_error | quarantined | unreferenced
  attempts          INTEGER NOT NULL DEFAULT 0,
  last_attempt_at   TEXT,
  next_attempt_at   TEXT,
  last_error_class  TEXT,
  last_error        TEXT,                      -- bounded excerpt
  file_relpath      TEXT,                      -- media/youtube/<id>.<ext>
  mime              TEXT,
  bytes             INTEGER,
  sha256            TEXT,
  width             INTEGER,
  height            INTEGER,
  container         TEXT,
  selected_format   TEXT,
  metadata_json     TEXT,                      -- normalized subset from info JSON
  archived_at       TEXT,
  verified_at       TEXT,
  first_seen_at     TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);

-- complete mapping of every reference/timestamp to a target
CREATE TABLE refs (
  ref_key           TEXT PRIMARY KEY,          -- deterministic hash/key of source+entity+segment
  video_id          TEXT NOT NULL REFERENCES videos(video_id) ON DELETE CASCADE,
  surface           TEXT NOT NULL,             -- recording.performance | recital.track |
                                               -- lecdem | lecdem.segment | tanpura | playlist.item
  source_path       TEXT NOT NULL,             -- e.g. recordings/adyar_1977_md_ramanathan.json
  entity_id         TEXT,                      -- recording id, musician id, playlist id
  parent_entity_id  TEXT,                      -- e.g. lecdem host for a segment
  label             TEXT,
  kind              TEXT,                      -- lecdem/recital/performance/etc.
  offset_seconds    INTEGER NOT NULL DEFAULT 0,
  end_seconds       INTEGER,
  timestamp         TEXT,                      -- original display timestamp when present
  duration_seconds  INTEGER,
  composition_id    TEXT,
  raga_id           TEXT,
  note              TEXT,
  last_seen_run     INTEGER
);
CREATE INDEX refs_by_video  ON refs(video_id, offset_seconds);
CREATE INDEX refs_by_entity ON refs(entity_id);

-- one row per CLI run
CREATE TABLE runs (
  run_id            INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at        TEXT NOT NULL,
  ended_at          TEXT,
  mode              TEXT,                      -- sync | plan | run | verify
  yt_dlp_version    TEXT,
  items_attempted   INTEGER DEFAULT 0,
  items_archived    INTEGER DEFAULT 0,
  items_failed      INTEGER DEFAULT 0,
  bytes_downloaded  INTEGER DEFAULT 0,
  exit_reason       TEXT,                      -- completed | limit_hit | cooldown | error
  note              TEXT
);

-- one row per attempted video in a run
CREATE TABLE attempts (
  attempt_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id            INTEGER NOT NULL REFERENCES runs(run_id),
  video_id          TEXT NOT NULL REFERENCES videos(video_id),
  started_at        TEXT NOT NULL,
  ended_at          TEXT,
  outcome           TEXT,                      -- archived | skipped | transient | blocked |
                                               -- unavailable | auth | format
  error_class       TEXT,
  message           TEXT,
  bytes_before      INTEGER,
  bytes_after       INTEGER,
  duration_ms       INTEGER,
  media_relpath     TEXT
);
CREATE INDEX attempts_by_video ON attempts(video_id, started_at);

-- global runtime state (cooldown, schema version, yt-dlp version, etc.)
CREATE TABLE state (
  key               TEXT PRIMARY KEY,
  value             TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);
```

Notes:

- `status` is the scheduling source of truth; `attempts`/`runs` are append-only
  audit history.
- `refs` is fully rebuilt on `sync`; a video with zero refs becomes
  `unreferenced` and is skipped by `run` unless explicitly targeted.
- `state['cooldown_until']` stores the circuit-breaker deadline (ISO timestamp)
  and `state['cooldown_level']` stores the escalation step.
- Files are verified against `bytes` and `sha256`; `verified_at` records the
  last successful `verify`.
- No JSON schema in `carnatic/data/` is modified.

---

## 4. Derived manifest (playback index)

`bani-archive export` writes `<archive-root>/manifest.json` atomically from
SQLite. Only rows in `archived` status with a verified file are exported.

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-21T12:00:00Z",
  "media_root": "/archive/media",
  "entries": {
    "_gVQnHRh1IQ": {
      "provider": "youtube",
      "file": "youtube/_gVQnHRh1IQ.mp4",
      "url": "/archive/media/youtube/_gVQnHRh1IQ.mp4",
      "mime": "video/mp4",
      "bytes": 123456789,
      "duration_seconds": 5400,
      "sha256": "…",
      "archived_at": "2026-12-21T11:50:00Z",
      "verified_at": "2026-12-21T12:00:00Z"
    }
  }
}
```

- `url` is relative to the `bani-serve` origin; the server maps `/archive/media/…`
  to `<archive-root>/media/…`.
- The manifest is intentionally small and played only by the offline resolver.
  It contains no reference/timestamp data; those stay queryable in SQLite via
  `bani-archive refs/show` (or direct SQL).
- The manifest is regenerated at the end of every `run`, `verify`, and `export`.
  No `bani-render` is needed after a download.

---

## 5. Archive media profile (default: best available)

One archived copy per video, always at the **best available audio and video
quality** yt-dlp can obtain for that video. There is **no resolution or bitrate
cap**:

- select the highest-quality video stream plus the highest-quality audio
  stream (the yt-dlp `bestvideo+bestaudio/best` family), merge with ffmpeg;
- prefer an MP4 container when the best streams' codecs permit it; otherwise
  keep/remux to a browser-compatible container (e.g. MKV/WebM) and record the
  actual container and MIME type;
- never silently downscale, transcode to a lower quality, or substitute a
  lower-resolution stream. If a browser-compatibility derivative is ever
  needed, it is a separate derived file and must not replace the best-quality
  archive copy (out of scope for this cut).

The exact yt-dlp selector string must be frozen in a tested config constant and
validated against real metadata before mass use; the profile named
`best-available` is a policy decision, not scattered per-download flags. Store
the actual chosen video format ID, audio format ID, container, dimensions,
duration, MIME, bytes, and SHA-256 in the catalog.

Tradeoff: best-available quality makes the archive significantly larger than a
capped-resolution profile for hundreds of full concerts plus one-hour tanpuras.
Storage is an accepted cost; capacity is measured and guarded rather than
reduced by policy.

**Storage planning**: no fixed total size is committed in this design. The
inventory will compute exact/estimated size from `duration_seconds` and
`filesize_approx` during `plan --estimate` (metadata probes are themselves
rate-limited and cached). Runs also enforce a configurable `max_bytes_per_run`
and a `min_free_disk_bytes` safety floor before starting each video.

---

## 6. CLI queries (read side)

Exact command names may be adjusted during implementation; the contract is:

```bash
bani-archive sync                 # rebuild refs/targets from canonical data
bani-archive status [--json]      # counts by status/surface, bytes, cooldown
bani-archive plan [--limit N]     # dry-run: what a run would attempt
bani-archive plan --estimate      # add network metadata estimate (optional)
bani-archive show <video_id>      # metadata + status + file info
bani-archive refs --video-id <id> # every reference/timestamp for a video
bani-archive refs --entity <id>   # all references for a recording/musician/...
```

`refs` output is sorted by `offset_seconds` and shows surface, entity, label,
and timestamp, giving an inspectable "this YouTube video ↔ these timestamps"
map. Direct `sqlite3 archive/catalog.sqlite` queries remain possible for
ad-hoc analysis.

---

## 7. Acceptance cases for this layer

- Inventory on current data yields 724 targets: 78 recording, 483 recital, 151
  lecdem, 12 tanpura IDs; all four categories are included by default and
  repeat sync is idempotent.
- A recording video with 20 performances yields **one** target and 20 refs with
  sorted offsets; a lecdem yields one target and one ref per segment/entry.
- URLs in `youtu.be`, `watch?v=`, `shorts/`, and `embed/` forms deduplicate to
  one target; malformed YouTube URLs become diagnostics, not targets.
- Removing a recording from data removes its refs but retains the archived file
  with `unreferenced` status; no automatic deletion occurs.
- `export` emits only verified entries, is deterministic, and does not include
  missing/quarantined files. Moving the archive root and re-pointing
  `BANI_ARCHIVE_HOME`/`--archive-dir` leaves all catalog/manifest paths valid.
- File path traversal attempts in a manifest/path cannot escape the archive
  root (verified by server tests in doc 03).
