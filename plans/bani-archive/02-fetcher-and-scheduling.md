# 02 — Fetcher, ban-aware scheduling, and reuse of media-downloader

Parent: [ADR-222](../ADR-222-bani-archive.md)

This document specifies how missing videos are downloaded safely, how failures
and YouTube blocks are handled, and exactly which lessons from
`media-downloader/` are adopted (and which are rejected).

---

## 1. What media-downloader teaches (and what not to copy)

`media-downloader/` is a Qt/C++ GUI frontend to `yt-dlp`. It is licensed
GPLv2/GPLv3; this repo is MIT. **Do not copy its source or link its code.**
Re-implement equivalent behaviour in Python around the `yt-dlp` CLI.

| media-downloader behaviour | Where it lives | What bani-archive adopts |
|---|---|---|
| CLI engine wrapper, not a library | `src/engines/yt-dlp.cpp`, `src/basicdownloader.cpp` | Invoke venv `yt-dlp` as a subprocess with explicit argv, capture stdout/stderr, parse progress/errors. |
| Deterministic yt-dlp defaults | `yt_dlp::init()`: `--newline`, `--ignore-config`, `--no-playlist`, `-o` template | Same discipline; our template is ID-only (`%(id)s.%(ext)s`) wrapped in staging paths. |
| Metadata JSON print template | `jsonFullArguments()`, `DumptJsonArguments` | Capture `--write-info-json` and normalized metadata fields (title, uploader, duration, upload_date, id, webpage_url, format info). |
| Resolution presets | `src/configure.cpp` (`presetOptions::defaultData()`) | Reuse the preset idea, but default to `best-available` (highest video + highest audio, no cap), adapted from the "Best Available Audio Video" family; validate selector in implementation. |
| Cookie/proxy transport options | `CookieArgument` (`--cookies-from-browser`), `CookieArgumentTextFile` (`--cookies`), `--proxy` | Optional operator-supplied config/CLI flags; never auto-rotated, never committed. |
| External download archive (`--download-archive`) | `engines.h` `archiveFileArgument()`, `utility::archiveData` | Adopt the file format for yt-dlp interop, but make it **derived from our catalog**, not authoritative. |
| Error taxonomy | `yt_dlp::updateTextOnCompleteDownlod()`, `parseError()` | Classify bot check, age check, format unavailable, no network, invalid/unsupported URL; extend with 403/429/IP-block and disk errors. |
| Batch list / subscription monitor | `-a` batch file, playlist subscription JSON + archive file | Equivalent: inventory-derived eligible queue + persisted state; no GUI subscription store. |
| Partial/`.part` handling & cleanup | `engines/yt-dlp.cpp` progress parsing; `.part` cleanup on cancel | Keep `.part` for resume; atomic finalisation after verification; explicit stale-staging cleanup. |
| Filename-too-long fallback | `basicdownloader.cpp` retry with short template | Eliminated at source by ID-only filename template (still classify a filename error defensively). |
| Unlimited concurrent downloads | README feature / settings | **Rejected** for bani-archive: concurrency is strictly 1 because ban risk dominates throughput. |
| Auto-download/update yt-dlp from GitHub | `yt-dlp` engine update config | **Rejected during runs**: yt-dlp version is operator-managed in the venv and recorded per run. |
| Qt GUI/history/theme | `src/mainwindow.cpp`, `src/library.cpp` | Out of scope; our interface is CLI + SQLite + the Bani Flow player. |

---

## 2. Runner contract

### 2.1 Single source of truth for eligibility

`run` first runs `sync` (unless `--no-sync`), then selects videos where:

- the video has at least one current ref;
- status is `missing`, `ready`, or `retry_wait` with `next_attempt_at <= now`;
- a verified final media file is absent (file check + catalog status);
- no global cooldown is active;
- the per-run item/byte/time budgets are not exhausted.

`archived` rows with missing/corrupt files are moved to `quarantined`/`missing`
by `verify` (and by a preflight check) before selection. This is how "only
missing videos are downloaded" is enforced without trusting yt-dlp's archive
file.

### 2.2 yt-dlp invocation shape

Illustrative (exact flags frozen in implementation and covered by tests):

```bash
yt-dlp \
  --ignore-config --no-playlist --newline \
  --no-overwrites --continue \
  --retries 3 --fragment-retries 3 --socket-timeout 20 \
  --paths <archive-root>/staging/<video_id> \
  --output "%(id)s.%(ext)s" \
  --write-info-json \
  --print after_move:filepath \
  --merge-output-format mp4 \
  --format "<profile best-available selector>" \
  [--cookies <path> | --cookies-from-browser <profile>] \
  [--proxy <url>] [--limit-rate <rate>] \
  "https://www.youtube.com/watch?v=<video_id>"
```

Policy:

- Target URL is canonical `https://www.youtube.com/watch?v=<id>`; never pass a
  playlist URL. `--no-playlist` guarantees one video per invocation.
- **Quality policy (`best-available`)**: select the highest-quality video
  stream plus the highest-quality audio stream yt-dlp offers (the
  `bestvideo+bestaudio/best` family) with no resolution or bitrate cap. Merge
  with ffmpeg without downscaling/re-encoding; prefer MP4 when the chosen
  streams' codecs permit it, otherwise retain/remux to the best compatible
  container and record the actual container/MIME. Never silently substitute a
  lower-quality stream if the top selection fails — classify as
  `format_error` for operator review.
- `--ignore-config` prevents a user's global yt-dlp config from changing
  output paths/formats unpredictably; archive config is explicit.
- Output goes into a per-video staging directory with ID-only filename. On
  success the final path is discovered from `--print after_move:filepath`
  (fallback: scan staging for `<id>.*` excluding `.part`/`.info.json`).
- `--download-archive` is **not** passed on normal runs (catalog is
  authoritative). `bani-archive export` may write `yt-dlp-archive.txt` from
  archived IDs so a human can interop with media-downloader/yt-dlp; it is never
  read as truth.
- Record `yt-dlp --version` in `runs.yt_dlp_version`.
- **Relocatable root**: all invocations and catalog writes are rooted at the
  resolved archive root (`--root` / `BANI_ARCHIVE_HOME` / default
  `<repo>/archive/`). Media/info/staging/log paths stored in SQLite and the
  manifest are relative, so the archive directory can be moved later without
  path rewrites; stop runs before moving, then point the env/flag at the new
  location and run `verify`.
- `ffprobe` (ffmpeg) is used after move for duration/stream/container
  verification when available; absence is a warning, not a failure.

### 2.3 Transport options (optional, operator-supplied)

- `cookies_file` or `cookies_from_browser`: only for videos the operator can
  legitimately access (age/login-gated content); stored outside git with
  restrictive permissions; never logged.
- `proxy`: operator's own proxy URL; passed only when configured.
- `limit_rate`: optional byte rate limit.
- No automatic UA spoofing, cookie harvesting, proxy rotation, or IP evasion.
- Secrets are redacted from stored error excerpts and logs.

---

## 3. Download pipeline (one video)

1. **Claim** — transactionally mark the selected video `in_progress`, open an
   attempt row, start a run log.
2. **Fetch** — run yt-dlp in the staging dir; capture output with a bounded
   tail; enforce a per-video timeout (configurable, generous for long videos).
3. **Classify** — success iff yt-dlp exits 0 and a final media file exists and
   is non-zero. Otherwise map stderr/stdout to an error class (see table).
4. **Verify** — inspect metadata/info JSON, run `ffprobe` if available, compute
   SHA-256 and byte size; check basic sanity (has audio stream for expected
   media, non-zero duration).
5. **Commit** — atomically move final media from staging to
   `media/youtube/<id>.<ext>` (same filesystem), move info JSON to `meta/`,
   update `videos` row to `archived` with file path/bytes/hash/duration, update
   attempt/run counters, delete leftover staging directory.
6. **Export** — regenerate `manifest.json` (at least at end of run; optionally
   after each success using atomic write, debounced).
7. **Pace** — sleep a randomized interval before the next video.

On interruption (`SIGINT`/timeout): terminate child cleanly, leave yt-dlp
`.part` files in staging for resume, reset the video to `ready` (not
`archived`), record an interrupted attempt, release the run lock. On startup,
any stale `in_progress` rows are reset to `ready` with an interrupted note.

On failure with a partial file: keep `.part` up to a retry limit/configurable
age, then clean staging to avoid unbounded disk use. Never move a `.part` or
unverified file into `media/`.

---

## 4. Error taxonomy, retries, and circuit breaker

| Class | Example signals | Per-video action | Run action |
|---|---|---|---|
| `bot_check` / `rate_limited` / `ip_blocked` | "Sign in to confirm you’re not a bot", HTTP 403/429, "Too Many Requests", IP blocked | Do **not** mark video failed permanently; leave eligible for later | **Circuit breaker**: stop immediately, set global cooldown (6h → 24h → 72h → 7d cap, jittered), release remaining items as ready, exit reason `cooldown` |
| `transient` | timeout, connection reset, DNS failure, 5xx, fragment download failure | `retry_wait` with exponential backoff (e.g. 1h → 6h → 24h), attempts++ | Continue to next video if budget remains |
| `unavailable` | video removed, private, disabled, unavailable in region | `unavailable` (terminal for automatic runs; explicit `retry --recheck` clears) | Continue |
| `needs_auth` | age verification / login required / members-only | `needs_auth` (blocked until operator configures cookies or marks skip) | Continue |
| `format_error` | "Requested format is not available" / selector-profile mismatch | `format_error` (do not blind-retry same profile; **never silently lower quality**; operator reviews selector) | Continue |
| `unsupported` / `invalid_url` | unsupported URL, invalid video ID | `unavailable` with clear reason | Continue |
| `storage` / `permission` | disk full, read-only path, filename error | Record error, **stop run** (no point continuing) | Run-level stop |
| cancelled/interrupted | operator Ctrl+C/timeout | reset to `ready`; keep partial for resume | Stop run cleanly |

Rules:

- A metadata `bot_check`/429 response is treated identically to a download one
  — the circuit breaker protects metadata probes too.
- Cooldown is global (`state['cooldown_until']`); while active, `run` exits
  immediately with a status message (no network calls). Escalation resets after
  a successful run or manual `retry --clear-cooldown`.
- No automatic retry of terminal classes; `bani-archive retry <id|--all>`
  explicitly resets status/backoff/cooldown. This is the operator's "I think
  I'm unblocked now" control.
- Max attempts for transient errors is configurable (default e.g. 5) after
  which status becomes `needs_attention`/`retry_wait` with a long backoff; it
  is never silently dropped.

---

## 5. Pacing, budgets, and locking

Defaults (configurable in `<archive-root>/config.json`; values are starting
recommendations to tune after first real runs):

| Knob | Default | Rationale |
|---|---|---|
| `concurrency` | 1 (fixed) | Never parallelize; one yt-dlp process, `--concurrent-fragments 1` |
| `pause_seconds` | `[30, 120]` random jitter | Polite gap between videos; plus yt-dlp's own retry sleeps |
| `max_items_per_run` | 5 | Small bounded batch per cron tick |
| `max_bytes_per_run` | e.g. 5–10 GB (configurable) | Prevent runaway data/disk usage |
| `max_seconds_per_run` | e.g. 2 hours | Stop cleanly before overlapping the next timer |
| `min_free_disk_bytes` | e.g. 10 GB | Refuse to start/stop when low |
| `cooldown_schedule` | 6h, 24h, 72h, 7d cap | Back off hard after a block signal |
| `transient_backoff` | 1h, 6h, 24h | Retry network failures later |
| `per_video_timeout` | derived from metadata + margin, or 2h default | Avoid hanging on stuck streams |

- `run` takes an exclusive lock file (`<archive-root>/.run.lock`, OS-level
  lock/PID check). Concurrent invocations exit 0 with "already running" or a
  clear error; never download the same target twice.
- SQLite uses a busy timeout for CLI readers (`status`, `show`) while a run
  writes.
- Logs → `${archive-root}/logs/run-<id>.log` (bounded, rotated by keeping the
  last N runs); stdout prints a concise progress/summary line per item.
- A run ends on: queue empty, item/byte/time budget hit, circuit breaker,
  storage error, or operator interrupt. Exit codes: 0 completed/partial-budget
  (with summary), nonzero for config/storage/error states; cooldown exit is
  distinct/documented so cron can log it without treating it as a crash.

---

## 6. Run loop (pseudocode)

```
run(budgets):
  acquire lock; release stale in_progress rows
  sync_inventory() unless --no-sync
  export_manifest() if needed
  if cooldown_active(): print until; return COOLDOWN
  if free_disk < floor: return STORAGE_ERROR
  targets = eligible_missing(limit, filters)   # all four surfaces by default
  for target in targets:
    check budget/time/free_disk; if exhausted break
    claim target as in_progress
    outcome = fetch_ytdlp(target)
    if outcome is ban_signal:
      set global cooldown(escalate); record attempt; release remaining; break
    if outcome is storage_error:
      record; stop run
    if outcome is success:
      verify_file; commit; set archived; export manifest (atomic)
    else:
      map error class; update status/next_attempt/attempts
    sleep_random(pause_seconds)
  release lock; write run summary
```

No network is touched by `sync`, `status`, `plan` (without `--estimate`),
`show`, `refs`, `verify`, or `export`.

---

## 7. Failure-mode acceptance cases

- Running `run` twice with no changes: first downloads N, second attempts 0
  (unless a failure left retry-eligible targets; then only those).
- Deleting an archived media file then running `verify`: row becomes
  `quarantined`/`missing`; next `run` re-downloads that video only.
- Fake yt-dlp emitting bot-check text: run stops after first target, global
  cooldown is set, no further targets are marked failed, subsequent `run`
  exits without network until cooldown passes or `retry --clear-cooldown`.
- Fake yt-dlp exiting non-zero after writing `.part`: nothing lands in
  `media/`; staging retains `.part`; catalog stays non-archived.
- Successful fake download: file moved atomically, SHA-256 recorded, manifest
  updated, attempt/run rows written.
- Killing the process mid-run leaves no `in_progress` stuck rows after next
  invocation and no partial files in `media/`.

All tests use a fake `yt-dlp` executable/fixture; CI never contacts YouTube.
