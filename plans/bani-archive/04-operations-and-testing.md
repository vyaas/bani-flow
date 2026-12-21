# 04 — CLI surface, operations runbook, and test plan

Parent: [ADR-222](../ADR-222-bani-archive.md)

This document defines how an operator runs `bani-archive` over time, how the
archive is monitored/backed up, and what acceptance/testing gates apply before
committing the implementation.

---

## 1. CLI surface (`bani-archive`)

Add `[project.scripts] bani-archive = "carnatic.archive.cli:main"` to
`pyproject.toml`. Commands (names may be refined during implementation; the
contract is):

| Command | Network? | Purpose |
|---|---|---|
| `bani-archive sync` | no | Rebuild references/targets from canonical data files; refresh statuses (new/missing/unreferenced); report new IDs. Idempotent. |
| `bani-archive status [--json]` | no | Counts by status and surface, total archived bytes, cooldown/until, last run, next retry times. |
| `bani-archive plan [--limit N] [--category ...] [--estimate]` | no (unless `--estimate`) | Dry-run list/estimate of what `run` would attempt (all four surfaces by default; `--category` is an explicit filter only). `--estimate` probes metadata slowly using the same pacing/cooldown policy. |
| `bani-archive run [--limit N] [--profile ...] [--no-sync] [--dry-run]` | yes | Sync + download missing videos within configured budgets, verify, catalog, export manifest. Serial only; all four surfaces included by default with no category exclusion. |
| `bani-archive show <video_id>` | no | Video metadata/status/file/hash + all reference timestamps (or separate `refs`). |
| `bani-archive refs --video-id <id>` / `--entity <id>` | no | Complete mapping query: timestamp, surface, entity, label, source file. |
| `bani-archive verify [--all | --id <id>] [--fix-state]` | no | Check file existence/size/hash/duration; mark missing/quarantined; update `verified_at`; regenerate manifest. |
| `bani-archive retry [--all | --id <id> ...] [--clear-cooldown]` | no | Reset terminal/backoff status or clear global cooldown (operator's "unblocked now" action). |
| `bani-archive export` | no | Regenerate `manifest.json` and derived `yt-dlp-archive.txt` from catalog. |
| `bani-archive prune [--unreferenced]` | no | Optional explicit deletion of unreferenced media (requires confirmation; never automatic). |
| `bani-archive config [show|init]` | no | Inspect/create default `config.json` (no secrets echoed). |

All commands honor `--root <dir>` or `$BANI_ARCHIVE_HOME`; default root
`<repo>/archive/`. The root is relocatable at any time: stop any running
`bani-archive`/`bani-serve`, move the directory, point the env/flag at the new
path, and run `verify`; all catalog/manifest paths are relative. Errors print
clear next actions; no command writes to `carnatic/data/*.json`.

---

## 2. Operator workflow

### 2.1 First run (slow, guarded)

```bash
source .venv/bin/activate
bani-archive sync
bani-archive status
bani-archive plan --limit 5          # see what will be attempted
bani-archive run --limit 1           # smoke one download with real yt-dlp
bani-archive verify --all
bani-archive status
bani-serve --offline --archive-dir archive
# open ?offline=1 and confirm the downloaded item plays/seeks offline
```

Then increase `--limit` gradually as confidence grows; watch logs and status.

### 2.2 Ongoing / unblocked windows

Schedule periodic bounded runs (cron or systemd user timer), e.g.:

```cron
# illustrative; adjust to operator's environment
30 3 * * * cd /path/to/guru_shishya && . .venv/bin/activate && \
  bani-archive run --limit 5 >> logs/archive-cron.log 2>&1
```

- If the circuit breaker fired, the next scheduled run exits immediately until
  `cooldown_until` passes; no manual babysitting required, but logs show the
  reason.
- When the operator believes the block has lifted, either wait for cooldown
  expiry or run `bani-archive retry --clear-cooldown` then `run`.
- If cookies/proxy are needed for legitimately accessible gated videos,
  configure them explicitly; never commit secrets.

### 2.3 Verification and recovery

- `bani-archive verify --all` on a schedule (e.g. weekly/monthly) detects
  deleted/truncated/corrupt files (size/SHA-256/ffprobe), marks them
  `quarantined`/`missing`, and regenerates the manifest. The next `run`
  re-downloads only those.
- Back up `catalog.sqlite` and `config.json` (small) plus the media directory
  according to the operator's backup policy. `manifest.json` and
  `yt-dlp-archive.txt` are rebuildable from the catalog.
- To relocate the archive root: stop runs and `bani-serve`, move the directory,
  point `BANI_ARCHIVE_HOME` / `--root` / `--archive-dir` at the new path, then
  run `bani-archive verify` and restart `bani-serve --offline`. Catalog and
  manifest paths are relative, so no rewrite or re-render is needed.
- Quarantined files are never served in the manifest; an operator can inspect
  and delete them before re-fetch.

### 2.4 Storage planning

- Use `bani-archive plan --estimate` to fetch cached metadata (duration and
  approximate size) for missing videos; this is network activity and follows
  the same pacing/cooldown rules. Estimate storage before a large campaign.
- No commit-time size claim is hard-coded: the inventory (724 videos at design
  time, including long concerts and 12 one-hour tanpuras) is large. Enforce
  `max_bytes_per_run` and `min_free_disk_bytes`; monitor `status` for archived
  bytes/day.
- Default profile is **best available** video + audio quality (no cap), so
  storage is larger than a capped profile. Use `plan --estimate`, per-run byte
  budgets, free-disk floor, and (only if the operator chooses) explicit
  `plan/run --category` triage; there is no default category exclusion.

---

## 3. Configuration (`<archive-root>/config.json`)

Illustrative keys; defaults documented in doc 02:

```json
{
  "schema_version": 1,
  "profile": "best-available",
  "media_root": "media",
  "concurrency": 1,
  "pause_seconds": [30, 120],
  "max_items_per_run": 5,
  "max_bytes_per_run": 10737418240,
  "max_seconds_per_run": 7200,
  "min_free_disk_bytes": 10737418240,
  "retries": 3,
  "fragment_retries": 3,
  "socket_timeout": 20,
  "per_video_timeout_seconds": 7200,
  "cooldown_hours": [6, 24, 72, 168],
  "transient_backoff_hours": [1, 6, 24, 72],
  "cookies_file": null,
  "cookies_from_browser": null,
  "proxy": null,
  "limit_rate": null,
  "yt_dlp_path": null,
  "ffprobe_path": null,
  "js_runtimes": "auto"
}
```

`concurrency` is fixed at 1 in code; setting anything else is rejected or
ignored with a warning. Secrets live in operator-provided files/env, not
committed; logs redact cookie/proxy values. `yt-dlp` path defaults to the venv
entry point; version is recorded per run. `js_runtimes` defaults to `auto`
(enables whichever of deno/node/bun is on PATH via `--no-js-runtimes
--js-runtimes ...`, because recent yt-dlp releases require a JS runtime for
YouTube extraction).

**Toolchain note (important):** YouTube extraction changes quickly. Bani Flow
now requires Python >= 3.11 and depends on `yt-dlp[default]>=2026.12.12`
(which includes `yt-dlp-ejs` for JS challenge parsing), so a normal
`pip install -e .` gives a working extractor. Keep a JS runtime installed
(`deno` or `node`; `js_runtimes: "auto"` detects either) — without one,
extraction/download fails with a toolchain error that stops the run instead
of tripping the IP-block cooldown. Operators may still override
`yt_dlp_path` for a standalone release binary. `ffmpeg`/`ffprobe` are resolved from
PATH and reported as missing with a warning if unavailable.

---

## 4. Test plan

**No test contacts YouTube.** All network-touching code is exercised through a
fake `yt-dlp` executable/fixture (configurable binary path) and temp archive
roots.

### 4.1 Python unit/integration

- **Inventory**: fixture canonical dirs produce expected targets/refs,
  timestamp ordering, surface counts, URL dedupe, malformed diagnostics,
  unreferenced retention; snapshot against current checkout counts (724 = 78
  recording + 483 recital + 151 lecdem + 12 tanpura) if data not concurrently
  changed (or assert derived-from-files invariants rather than brittle totals).
- **Catalog**: schema init/migration, upsert idempotency, status transitions,
  ref rebuild, transaction rollback on failure, orphan handling.
- **Fetcher**: fake yt-dlp success (creates final file/info JSON + exits 0) →
  staged/verified/archived + manifest updated; default selector/profile is
  best-available with no height cap; all four inventory surfaces selected by
  default with no implicit category filter; non-zero/partial → nothing in
  media, staging retained/cleaned per policy; timeout/interrupt resets
  `in_progress`; missing-only eligibility; catalog file-deleted re-fetch.
- **Policy**: error-string classification table (bot check, age, format, no
  network, 429/403, unsupported), transient backoff math, circuit breaker stops
  run and persists cooldown, cooldown blocks subsequent run without spawning
  yt-dlp, `retry --clear-cooldown` works, lock rejects concurrent runs.
- **Verify/manifest**: tamper/delete/truncate detection, SHA-256 mismatch
  quarantines, manifest only verified entries, deterministic export.
- **Server**: Range 206/200/416/HEAD, suffix/open ranges, MIME types,
  path-traversal rejection, manifest no-store, archive-absent 404/graceful.

### 4.2 JavaScript behavioural

Add a Node-driven test like `carnatic/tests/js/queue_advance_behaviour.js`
against the shipped templates:

- offline resolver with fake manifest returns a local `video` source for an
  entry while `mediaKey(logicalMedia)` stays `youtube:<id>`;
- missing entry returns null and offline mode refuses to play (strict); no
  YouTube embed/source is mounted;
- mount source selection uses resolved playback while queue item identity,
  permalink item media, and external share URLs remain the original YouTube
  ref;
- playback failure shows unavailable with a session failure memo and makes no
  YouTube fallback attempt.

### 4.3 Render/validation gate

- After code/docs that touch templates/scripts: run `bani-render` and
  `python3 carnatic/cli.py validate` (per AGENTS.md).
- Keep `test_ui_surface_map_drift.py` green; update UIMAP §5/§6.1/§6.2/recipe
  in the same change because `archive.js`, player mount hook, and server
  routes are new surface entries.
- No canonical data JSON edits are required by this feature.

### 4.4 Acceptance checklist (implementation review)

1. `sync` is offline/idempotent and produces the complete 724-target map with
   timestamp refs, covering all four surfaces with no default exclusion.
2. `run --limit 1` against real yt-dlp archives one video end-to-end at best
   available video+audio quality (no cap, recorded format); repeat selects a
   different missing video; simulated block triggers cooldown and stops before
   further network calls.
3. `verify` detects deleted/corrupt media and `run` re-fetches only those.
4. `bani-serve --offline` plays archived video via localhost HTML5/Plyr with
   working seek/chapters/queue/retarget; unknown/missing entries show
   unavailable with **no YouTube fallback**; identity/permalink/share remain
   YouTube. Relocating the archive root still works after re-pointing
   `BANI_ARCHIVE_HOME`/`--archive-dir`.
5. `bani-serve` Range and path safety tests pass; archive absent does not break
   normal `bani-serve`.
6. Docs/UIMAP updated; all tests green without network.

---

## 5. Rollout and risk register

| Phase | Deliverable | Gate |
|---|---|---|
| P1 | inventory + SQLite catalog + CLI `sync/status/plan/show/refs/export` + manifest + tests | offline; no network; validation green |
| P2 | fetcher + staging/verify + error taxonomy + cooldown + fake-yt-dlp tests | no real network in tests |
| P3 | budgets/locking + runbook + `verify/retry/prune` + status reporting | smoke real run by operator (optional) |
| P4 | `archive.js` + `mountPlayer` swap + Range server + `?offline=1` + UI notice + tests/UIMAP | render gate + JS/server tests |
| P5 | scheduled verification, duration mismatch reporting (visible UI toggle deferred) | operator review |

Risks and mitigations:

- **YouTube changes extractor / stricter bans** → yt-dlp is operator-updated
  in the venv; errors are classified, circuit breaker stops; archive state is
  resumable; no anti-detection escalation.
- **Storage blowout** → best-available quality increases footprint; mitigate
  with metadata `plan --estimate`, per-run byte cap, free-disk floor, explicit
  optional category triage, and no auto-deletion of archived files.
- **Browser codec compatibility of best streams** → prefer browser-playable
  MP4 when stream codecs permit; otherwise remux/retain compatible container,
  record MIME, and validate playback; never silently downscale the archive.
- **Silent corruption** → staging + ffprobe + SHA-256 + `verify`; manifest
  excludes unverified entries.
- **Manifest/catalog drift** → catalog is source of truth; manifest regenerated
  on every state change/verify; player only trusts verified entries.
- **Offline playback breaks identity** → resolver is a single mount choke
  point; behavioural tests assert mediaKey/queue/permalink unchanged. Strict
  mode is tested to mount no YouTube source for missing entries.
- **Server exposes files** → path validation, no directory listing, read-only
  routes, run on trusted localhost/LAN per operator.
- **Licensing** → no GPL media-downloader code copied; only CLI patterns and
  yt-dlp usage.
