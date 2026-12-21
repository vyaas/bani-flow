---
name: bani-archive
description: Operate Bani Flow's offline video archive (ADR-222) — sync the YouTube inventory from canonical data, plan and run bounded yt-dlp downloads, respect budgets and circuit-breaker cooldowns, verify/quarantine/recover media, export and inspect the manifest, relocate the archive root, and test or troubleshoot offline playback via `bani-serve --offline`. Use this skill whenever the user asks to archive/back up Bani Flow videos, run or schedule `bani-archive`, download missing recordings/recital tracks/lecdems/tanpuras, check archive status/cooldown/errors, fix or verify archived files, handle cookies/proxy or yt-dlp toolchain problems, make Bani Flow work offline, or move the archive directory — even if they only mention "back up the concert videos", "why is the download blocked", or "fill the offline archive".
---

# 🗄️ Bani Archive — Offline Video Archiving

Your domain is the local offline archive described by ADR-222:
`carnatic/archive/**` (the `bani-archive` CLI and its SQLite catalog) and the
archive root itself. Canonical data (`carnatic/data/*.json`) is **read-only** to
this workflow — `bani-archive sync` derives the inventory from it, never edits
it. Use `/skill:bani-librarian*` for data curation, `/skill:bani-coder` for
toolchain code changes, and `/skill:bani-player`/`/skill:bani-search`/etc. for
player/UI changes.

## Hard rules (why they exist)

- **Rights gate first.** ADR-222 is a backup mechanism for material the
  operator is legally entitled to copy, under YouTube's terms and applicable
  law. Refuse or push back on requests that imply DRM circumvention,
  rate-limit evasion, automated proxy/cookie rotation, or fake-identity
  infrastructure. Operator-supplied cookies/proxy are allowed only for
  legitimate access to content the operator can already view.
- **Never commit media or archive state.** The default root `<repo>/archive/`
  is gitignored; `catalog.sqlite`, `manifest.json`, `media/`, `meta/`,
  `staging/`, `logs/`, and `config.json` stay local. Never paste cookie/proxy
  secrets into commits, logs, or messages.
- **One serial worker, bounded runs.** Never parallelize downloads or launch
  multiple `bani-archive run` processes; the lock rejects concurrent runs and
  serial requests are the anti-block policy. Do not run a large campaign
  without the user's approval — start with `plan` and a small `--limit`.
- **Respect the circuit breaker.** HTTP 429/403/bot-check output exits with
  code 3 and persists a global cooldown (6h → 24h → 72h → 7d). Stop there;
  do not loop, switch proxies, or clear cooldown unless the user explicitly
  says they are unblocked (`bani-archive retry --clear-cooldown`).
- **Missing-only, never auto-delete.** Only videos with references, no
  verified archived file, and no active cooldown/backoff are eligible.
  Removing a reference marks a target `unreferenced` (or `missing`/quarantined
  on verification) but never deletes the media; `prune --unreferenced` is an
  explicit confirmed operator action only.
- **Identity is YouTube.** Offline mode swaps only the playback source at
  `mountPlayer()`; logical MediaRef/`mediaKey()` remain `youtube:<id>`. Queue,
  radio, search, playlists, permalinks, chapters, and copy/share/watch links
  must stay YouTube. Offline mode is strict — never add a YouTube fallback.

## Preconditions

1. Activate the project venv:
   ```bash
   source .bani-flow/bin/activate   # or .venv/bin/activate
   ```
   Bani Flow requires **Python >= 3.11** and the venv must have
   `yt-dlp[default]>=2026.12.12` (which includes `yt-dlp-ejs`) installed from
   `pyproject.toml`. Check `python3 --version`, `yt-dlp --version`, and
   `yt-dlp_ejs` import if downloads behave strangely.
2. `ffmpeg`/`ffprobe` should be on PATH (used for merge and verification;
   missing ffprobe is a warning, not fatal). A JS runtime (`node` or `deno`)
   must be available — yt-dlp uses it for YouTube challenge solving and
   `js_runtimes: "auto"` detects it. Without one, downloads fail with
   `toolchain_error` instead of a cooldown.
3. Resolve the archive root with precedence:
   `--root <dir>` → `$BANI_ARCHIVE_HOME` → `<repo>/archive/`. Use
   `--root` on **every** command when working with a non-default or test root:
   ```bash
   ROOT="${BANI_ARCHIVE_HOME:-$PWD/archive}"
   bani-archive --root "$ROOT" status
   ```
4. No need to run `bani-render` after a download: `manifest.json` is fetched
   at runtime by `archive.js`. Do run `bani-render` + `cli.py validate` only
   when code or canonical data changed.

## Fast orientation

```bash
bani-archive --root "$ROOT" config show
bani-archive --root "$ROOT" status            # counts, bytes, cooldown, last run
bani-archive --root "$ROOT" status --json
bani-archive --root "$ROOT" plan --limit 5    # dry-run of what run would pick
```

Archive layout at the root: `config.json`, `catalog.sqlite` (operational
source of truth), `manifest.json` (derived verified-only playback index),
`yt-dlp-archive.txt` (derived interop file — never read as authority),
`media/youtube/<id>.<ext>`, `meta/<id>.info.json`, `staging/<id>/`, `logs/`.
All paths stored in SQLite/manifest are relative so the root is relocatable.

## Standard workflows

### 1. Sync and inspect the inventory (offline, idempotent)

```bash
bani-archive --root "$ROOT" sync
bani-archive --root "$ROOT" sync --check-all   # warns about unmodelled canonical URLs
bani-archive --root "$ROOT" show <video_id>
bani-archive --root "$ROOT" refs --video-id <video_id>
bani-archive --root "$ROOT" refs --entity <recording_or_musician_id>
```

`sync` rebuilds targets and timestamped references from
`recordings/*.json`, `musicians/*.json` `youtube[]`, `tanpura.json`, and
`playlists/*.json` using `parse_media_url()`. On the current checkout the
canonical inventory is **724 unique YouTube IDs** (78 recording, 483 recital,
151 lecdem, 12 tanpura) and **1634 refs**; repeat sync is idempotent. YouTube
IDs can begin with `-` (e.g. `-9lPTaPWSYA`); the CLI accepts them unquoted in
normal usage. `--check-all` warnings about `sources[]`/composition links are
expected if the URL is not a playback target; `dirty_reference` diagnostics
indicate malformed YouTube data to inspect (do not silently drop).

### 2. Plan, then run a bounded batch

```bash
bani-archive --root "$ROOT" plan --limit 5
bani-archive --root "$ROOT" plan --limit 5 --category recital
bani-archive --root "$ROOT" plan --limit 5 --estimate   # network metadata probe, paced
bani-archive --root "$ROOT" run --limit 1               # smoke before scaling
bani-archive --root "$ROOT" run --limit 5               # bounded cron-sized batch
bani-archive --root "$ROOT" run --dry-run --limit 5
```

Defaults live in `<root>/config.json` and are created/merged from
`DEFAULT_CONFIG`: serial concurrency fixed at 1, `max_items_per_run: 5`,
30–120s jittered `pause_seconds`, `max_bytes_per_run` 10 GB,
`max_seconds_per_run` 7200, `min_free_disk_bytes` 10 GB,
`per_video_timeout_seconds` 7200, cooldown schedule
`[6,24,72,168]` hours, transient backoff `[1,6,24,72]` hours, and
`profile: "best-available"`. Category filters are explicit triage only;
there is no default category exclusion.

Quality policy is frozen to `bestvideo+bestaudio/best` (no resolution or
bitrate cap). Prefer MP4 when the best streams' codecs permit it; otherwise
the merge falls back to MKV/WebM and the actual container/MIME is recorded
(`video/x-matroska` etc.). Never silently downscale or substitute lower
quality — a selector/format failure becomes `format_error` for operator
review.

Each run syncs unless `--no-sync`, resets stale `in_progress`, preflight-checks
`archived` files (missing/size mismatch → `missing`/`quarantined`), selects
missing-only targets, downloads one at a time into `staging/<id>/`, verifies
with `ffprobe` when present + SHA-256, atomically moves to
`media/youtube/<id>.<ext>` and `meta/<id>.info.json`, updates SQLite, and
writes `manifest.json` after each success and at run end. Captured
stdout/stderr goes to `logs/run-<run_id>.log` (last 20 kept).

### 3. Interpret status and errors

Run exit codes: `0` completed / partial budget / already-running (`run`),
`2` config/storage/toolchain error, `3` cooldown active or tripped.

| Status | Meaning / next action |
|---|---|
| `missing` / `ready` | Eligible when referenced; `ready` is the pre-attempt/default runnable state. |
| `in_progress` | Claimed by a run; next invocation resets stale rows to `ready`. |
| `retry_wait` | Transient failure; check `next_attempt_at`; backoff is automatic. |
| `archived` | Verified local file + catalog metadata; not re-downloaded. |
| `quarantined` | File failed size/SHA/duration verification; manifest excludes it; next run re-fetches. |
| `unreferenced` | No current canonical ref; file retained, skipped by `run` unless targeted/restored; `prune` only on explicit request. |
| `unavailable` | Removed/private/region-blocked/unsupported — terminal until `retry --recheck`/`retry --id`. |
| `needs_auth` | Age/login/members-only; operator must configure cookies legitimately or skip. |
| `format_error` | Selector/profile or extraction format failure; do not blindly retry or lower quality. |
| `toolchain error` (run exit 2) | Missing/outdated yt-dlp, missing JS runtime, Python version, or EJS challenge parser — fix toolchain, not cooldown. |

Error classification drives behavior: bot/rate-limit/403 → circuit breaker +
global cooldown (exit 3); transient → per-video `retry_wait` with exponential
backoff (max transient attempts 5, then staging cleaned); unavailable /
needs_auth / format_error → terminal status requiring operator action;
storage/toolchain → stop run with exit 2 and leave rows ready/prior status.
Stored error excerpts/logs redact configured cookie/proxy values.

When a run trips cooldown:

```bash
bani-archive --root "$ROOT" status                  # read cooldown_until
# do NOT clear immediately; wait for expiry or ask the user
bani-archive --root "$ROOT" retry --clear-cooldown  # only when user says unblocked
bani-archive --root "$ROOT" run --limit 1
```

If the user wants cookies/proxy for legitimately accessible gated content,
edit `<root>/config.json` (never commit it): `cookies_file`,
`cookies_from_browser`, `proxy`, `limit_rate`. Do not auto-rotate or harvest
credentials.

### 4. Verify, recover, and maintain

```bash
bani-archive --root "$ROOT" verify --all
bani-archive --root "$ROOT" verify --id <video_id>
bani-archive --root "$ROOT" verify --all --fix-state
bani-archive --root "$ROOT" retry --id <video_id>
bani-archive --root "$ROOT" retry --all
bani-archive --root "$ROOT" export
bani-archive --root "$ROOT" prune --unreferenced --yes   # explicit deletion only
```

`verify` is the scheduled integrity check: missing files → `missing`,
size/SHA mismatches → `quarantined`, `verified_at` refreshed, manifest
regenerated; duration mismatches >5% and >30s are reported as warnings.
`retry --clear-cooldown` clears only the breaker; `retry --id`/`--all` reset
terminal/backoff statuses and re-download fields. `prune` without `--yes`
prompts interactively and only operates on `unreferenced` targets; never run
it unless the user explicitly asks to delete backups.

Recommended periodic cron (adjust paths):
```cron
30 3 * * * cd /path/to/guru_shishya && . .bani-flow/bin/activate && \
  bani-archive run --limit 5 >> logs/archive-cron.log 2>&1
0 4 * * 0 cd /path/to/guru_shishya && . .bani-flow/bin/activate && \
  bani-archive verify --all >> logs/archive-verify.log 2>&1
```

### 5. Offline playback verification

```bash
bani-serve --offline --archive-dir "$ROOT"
# open http://localhost:8765/graph.html?offline=1
```

`bani-serve` serves `/archive/manifest.json` with `Cache-Control: no-store`
and Range-capable `/archive/media/...` (200/206/416/HEAD, MIME types,
path-traversal rejection). `archive.js` reads `?offline=1`, fetches the
manifest once, and at `mountPlayer()` swaps a verified entry's YouTube mount
for a local HTML5 `video` (`provider:'video'`) while keeping `mediaKey()`
`youtube:<id>`. Strict mode: a missing entry, missing manifest, or local
playback `error` shows “Offline copy unavailable” and **never** mounts YouTube;
local failures are memoised for the session. Verify:
- archived track plays from `http://localhost:8765/archive/media/...` and seeks;
- chapters/queue retarget/advance and `startSeconds` work;
- copy link / Watch on YouTube / permalink still point at YouTube;
- a non-archived track shows the unavailable notice and mounts no YouTube player;
- normal (no `--offline`) `bani-serve` behavior is unchanged.

If the archive root moves, stop runs/server, move the directory, point
`BANI_ARCHIVE_HOME` / `--root` / `--archive-dir` at the new path, run
`bani-archive verify --all`, then restart `bani-serve --offline`. No path
rewrites or `bani-render` are required.

## Code/change boundaries

- Archive operations are **read-only** on `carnatic/data/**`. If mapped data
  changed, run `bani-archive sync`; never hand-edit `catalog.sqlite` or
  `manifest.json`. If a canonical playback URL is missing from the inventory,
  report the warning; code/toolchain work belongs to `/skill:bani-coder`.
- Adding/changing archive code (`carnatic/archive/**`, `serve.py`,
  `archive.js`, `media_player.js`, `html_generator.py`, UIMAP) also requires
  `bani-render`, `python3 carnatic/cli.py validate`, and
  `pytest carnatic/tests/test_archive_*.py` + `test_ui_surface_map_drift.py`.
- Any data/doc changes that touch UIMAP require the drift test to stay green.
- Commit protocol: `tool(toolchain): ...` / `fix(toolchain): ...` for archive
  code, `data(...)` for canonical data, `render(...)` for UI; cite
  `[ADR: ADR-222]` when implementing/changing the archive design. Never stage
  `archive/`.

## Reference

- Design + decisions: `plans/ADR-222-bani-archive.md`
- Supporting specs: `plans/bani-archive/01-inventory-and-catalog.md`,
  `02-fetcher-and-scheduling.md`, `03-offline-playback.md`,
  `04-operations-and-testing.md`
- Progress/checkpoints: `bani-archive-progress.md`
- UI surface map: `carnatic/render/UIMAP.md` §5, §6.1, §6.2, recipe R6
- Package entry points: `carnatic/archive/cli.py`, `catalog.py`,
  `inventory.py`, `fetcher.py`, `policy.py`, `runner.py`, `config.py`
