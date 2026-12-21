# bani-archive implementation progress (ADR-222)

Branch: `adr/222-bani-archive`

## Phases

- [x] P1 — inventory + catalog + CLI query/plan + manifest + tests
- [x] P2 — fetcher: serial yt-dlp worker, staging/verify, error taxonomy, backoff/cooldown, fake-yt-dlp tests
- [x] P3 — operations: budgets, lockfile, verify/retry/prune, config, run logs, runbook in spec 04
- [x] P4 — offline playback: archive.js, mountPlayer swap, server Range routes, `?offline=1`, UI notice, permission-ready permalinks, tests, UIMAP
- [x] P5 — hardening: verify reconcile/preflight drift, duration mismatch warnings, manifest regeneration on every run/verify/export

## Checkpoints

- 2026-12-21: Branch created; specs read. Starting P1.
- 2026-12-21: P1 code written (`carnatic/archive/{config,inventory,catalog,policy,fetcher,runner,cli}.py`), pyproject entry point, `.gitignore` archive/. Verified `sync` on real data: 724 targets (78/483/151/12), 1634 refs, idempotent.
- 2026-12-21: P2/P3 runner + tests written; fake yt-dlp success/failure/ban/timeout, circuit breaker, verify/retry/prune, lock, backoff covered.
- 2026-12-21: P4 server Range/HEAD/416/traversal tests + archive.js behavioural tests (local swap, strict no-fallback, failed memo, identity preserved); UIMAP §5/§6.1/§6.2/R6 + drift test updated.
- 2026-12-21: Render gate green (`bani-render`, `cli.py validate`), full suite green: 712 tests.
- 2026-12-21: Bani Flow itself now requires Python >=3.11 and depends on `yt-dlp[default]>=2026.12.12` + `yt-dlp-ejs`; rebuilt `.bani-flow` on Python 3.12, migrated from yt-dlp 2026.7.4. Full suite green: 713 tests; `bani-render` + `validate` green.
- 2026-12-21: Root-caused the real-smoke failure: venv yt-dlp 2026.7.4 (Python 3.10 cannot install >=2026.12.12 from pip) + missing JS runtime; media-downloader succeeded because its flatpak auto-updated to yt-dlp 2026.12.12 with bundled deno. Added `js_runtimes` auto-detect + `--no-js-runtimes`, `toolchain_error` classification (stop run, no cooldown), docs; installed official yt-dlp 2026.12.12 standalone binary in `.bani-flow/bin/yt-dlp` (old pip script backed up as `yt-dlp.pip-2026.7.4`). Real smoke now archives `-9lPTaPWSYA` (19,111,846 bytes, MKV).

- 2026-12-21: End-to-end POC passed: archived 10 videos (serial runs, 1.51 GB, all MKV), `verify --all` 10/10 verified, manifest exported, and offline playback confirmed via `bani-serve --offline` (HTTP Range 206, local `<video>` mounts and plays, logical `youtube:<id>` identity preserved, missing entry shows strict "Offline copy unavailable" with no iframe).

## Commands added

- `bani-archive sync|status|plan|run|show|refs|verify|retry|export|prune|config`
- `bani-serve --offline --archive-dir <root>` (also honours `$BANI_ARCHIVE_HOME`)

## Deferred / operator notes

- Visible UI offline toggle: explicitly deferred by ADR-222 (page flag `?offline=1`).
- Real-network smoke passed 2026-12-21 (10 videos); remaining 714 targets await operated campaign runs. All unit tests still use fake yt-dlp.
- Default archive root `<repo>/archive/` is gitignored and relocatable; stop runs/server before moving.
