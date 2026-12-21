"""Run loop, budgets, locking, verification and retry operations (ADR-222)."""
from __future__ import annotations

import fcntl
import json
import os
import random
import shutil
import time
from pathlib import Path
from typing import Any

from carnatic.archive import catalog, fetcher, policy
from carnatic.archive.config import ensure_layout, load_config, resolve_binary

EXIT_OK = 0
EXIT_ERROR = 2
EXIT_COOLDOWN = 3


class ArchiveLock:
    """Exclusive non-blocking OS lock on <root>/.run.lock."""

    def __init__(self, root: Path):
        self.path = Path(root) / ".run.lock"
        self._fh = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a+")
        try:
            fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._fh.close()
            self._fh = None
            return False
        self._fh.write(f"{os.getpid()}\n")
        self._fh.flush()
        return True

    def release(self) -> None:
        if self._fh is not None:
            try:
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            finally:
                self._fh.close()
                self._fh = None

    def __enter__(self) -> "ArchiveLock":
        return self

    def __exit__(self, *exc) -> None:
        self.release()


def run_sync(root: Path, check_all: bool = False, data_dir: Path | None = None) -> dict[str, Any]:
    from carnatic.archive.config import repo_root
    from carnatic.archive.inventory import scan_inventory

    ensure_layout(root)
    data_dir = Path(data_dir) if data_dir else repo_root() / "carnatic" / "data"
    inv = scan_inventory(data_dir, check_all=check_all)
    conn = catalog.open_catalog(root)
    try:
        stats = catalog.sync_inventory(conn, inv)
        catalog.export_all(conn, root)
        stats["surfaces"] = _surface_target_counts(conn)
        return stats
    finally:
        conn.close()


def _surface_target_counts(conn) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in conn.execute(
        "SELECT surface, COUNT(DISTINCT video_id) AS n FROM refs GROUP BY surface ORDER BY surface"
    ):
        counts[row["surface"]] = row["n"]
    return counts


def _reset_stale_in_progress(conn) -> int:
    cur = conn.execute(
        "UPDATE videos SET status = 'ready', last_error_class = 'interrupted', "
        "last_error = 'previous run interrupted', updated_at = ? WHERE status = 'in_progress'",
        (catalog.now_iso(),),
    )
    conn.commit()
    return cur.rowcount


def _preflight_reconcile(conn, root: Path) -> int:
    """Cheap pre-run file check for archived rows (existence + size)."""
    changed = 0
    now = catalog.now_iso()
    rows = conn.execute(
        "SELECT video_id, file_relpath, bytes FROM videos WHERE status = 'archived'"
    ).fetchall()
    for row in rows:
        rel = row["file_relpath"]
        full = Path(root) / rel if rel else None
        if not full or not full.exists():
            conn.execute(
                "UPDATE videos SET status = 'missing', verified_at = NULL, "
                "last_error_class = 'file_missing', last_error = 'archived file missing', "
                "updated_at = ? WHERE video_id = ?",
                (now, row["video_id"]),
            )
            changed += 1
        elif row["bytes"] is not None and full.stat().st_size != row["bytes"]:
            conn.execute(
                "UPDATE videos SET status = 'quarantined', verified_at = NULL, "
                "last_error_class = 'size_mismatch', last_error = 'file size mismatch', "
                "updated_at = ? WHERE video_id = ?",
                (now, row["video_id"]),
            )
            changed += 1
    if changed:
        conn.commit()
    return changed


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            continue
    return total


def _write_log(root: Path, run_id: int, text: str, keep: int) -> Path:
    logs = Path(root) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / f"run-{run_id}.log"
    path.write_text(text, encoding="utf-8")
    files = sorted(logs.glob("run-*.log"), key=lambda p: p.stat().st_mtime)
    for old in files[: max(0, len(files) - max(1, int(keep)))]:
        try:
            old.unlink()
        except OSError:
            pass
    return path


def run_command(
    root: Path,
    *,
    limit: int | None = None,
    profile: str | None = None,
    no_sync: bool = False,
    dry_run: bool = False,
    categories: list[str] | None = None,
    data_dir: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    ensure_layout(root)
    cfg = load_config(root)
    if profile:
        if profile not in fetcher.PROFILES:
            return EXIT_ERROR, {"error": f"unknown profile: {profile}"}
        cfg["profile"] = profile
    if cfg.get("_concurrency_warning"):
        print("warning: concurrency is fixed at 1; ignoring configured value")
    lock = ArchiveLock(root)
    if not dry_run and not lock.acquire():
        return EXIT_OK, {"exit_reason": "already_running", "message": "another run holds the lock"}
    conn = catalog.open_catalog(root)
    log_lines: list[str] = []
    summary: dict[str, Any] = {"exit_reason": "completed", "attempted": 0, "archived": 0, "failed": 0}
    try:
        if not no_sync:
            from carnatic.archive.config import repo_root
            from carnatic.archive.inventory import scan_inventory

            dd = Path(data_dir) if data_dir else repo_root() / "carnatic" / "data"
            inv = scan_inventory(dd)
            catalog.sync_inventory(conn, inv)
            for diag in inv.diagnostics:
                log_lines.append("DIAG " + diag)
                print(diag)
            for warn in inv.warnings:
                log_lines.append("WARN " + warn)
                print(warn)
        _reset_stale_in_progress(conn)
        _preflight_reconcile(conn, root)

        active, until = policy.cooldown_active(conn)
        if active:
            summary = {"exit_reason": "cooldown", "cooldown_until": until}
            print(f"cooldown active until {until}; skipping network work")
            return EXIT_COOLDOWN, summary

        min_free = int(cfg.get("min_free_disk_bytes", 0))
        free = shutil.disk_usage(root).free
        if free < min_free:
            summary = {
                "exit_reason": "storage_error",
                "error": f"free disk {free} < min_free_disk_bytes {min_free}",
            }
            print(summary["error"])
            return EXIT_ERROR, summary

        max_items = limit if limit is not None else int(cfg.get("max_items_per_run", 5))
        targets = catalog.eligible_videos(
            conn, categories=categories, limit=max_items if not dry_run else max_items
        )
        if dry_run:
            for row in targets:
                refs = catalog.refs_for_video(conn, row["video_id"])
                print(
                    f"{row['video_id']}  status={row['status']}  refs={len(refs)}  "
                    f"title={(row['title'] or '')[:60]}"
                )
            return EXIT_OK, {"exit_reason": "dry_run", "targets": [r["video_id"] for r in targets]}

        ytdlp_ver = fetcher.ytdlp_version(cfg)
        run_id = catalog.start_run(conn, "run", ytdlp_ver)
        summary["run_id"] = run_id
        attempted = archived = failed = 0
        bytes_total = 0
        started = time.monotonic()
        max_bytes = int(cfg.get("max_bytes_per_run", 0))
        max_seconds = int(cfg.get("max_seconds_per_run", 0))
        pause = cfg.get("pause_seconds") or [0, 0]
        pause_lo, pause_hi = (float(pause[0]), float(pause[-1])) if pause else (0.0, 0.0)
        exit_reason = "completed"
        exit_code = EXIT_OK

        try:
            for idx, row in enumerate(targets):
                vid = row["video_id"]
                if time.monotonic() - started >= max_seconds > 0:
                    exit_reason = "time_budget"
                    break
                if max_bytes and bytes_total >= max_bytes:
                    exit_reason = "bytes_budget"
                    break
                if shutil.disk_usage(root).free < min_free:
                    exit_reason = "storage_error"
                    exit_code = EXIT_ERROR
                    break
                prior_status = row["status"]
                now = catalog.now_iso()
                conn.execute(
                    "UPDATE videos SET status = 'in_progress', last_attempt_at = ?, updated_at = ? "
                    "WHERE video_id = ?",
                    (now, now, vid),
                )
                cur = conn.execute(
                    "INSERT INTO attempts(run_id, video_id, started_at, bytes_before) "
                    "VALUES (?, ?, ?, ?)",
                    (run_id, vid, now, row["bytes"]),
                )
                attempt_id = int(cur.lastrowid)
                conn.commit()
                attempted += 1
                print(f"[{idx + 1}/{len(targets)}] fetching {vid} ...")
                attempt_started = time.monotonic()
                try:
                    result = fetcher.fetch_video(cfg, ytdlp_ver or "", root, vid)
                except Exception as exc:  # noqa: BLE001 - record as transient failure
                    result = {
                        "returncode": 1,
                        "stdout": "",
                        "stderr": str(exc),
                        "timed_out": False,
                        "duration_ms": 0,
                        "staging_dir": Path(root) / "staging" / vid,
                    }
                staging = result["staging_dir"]
                blob = fetcher.combined_output(result)
                log_lines.append(f"\n=== {vid} (attempt {attempt_id}) ===\n{blob}")

                if result.get("timed_out"):
                    conn.execute(
                        "UPDATE videos SET status='ready', last_error_class='interrupted', "
                        "last_error='per-video timeout', updated_at=? WHERE video_id=?",
                        (catalog.now_iso(), vid),
                    )
                    _finish_attempt(
                        conn,
                        attempt_id,
                        "interrupted",
                        "interrupted",
                        "per-video timeout",
                        attempt_started,
                        staging,
                    )
                    conn.commit()
                    failed += 1
                    exit_reason = "interrupted"
                    break

                final_file = None
                if result.get("returncode") == 0:
                    final_file = fetcher.discover_final_file(
                        staging, vid, result.get("stdout") or ""
                    )

                ok = False
                fail_reason = None
                verify_info: dict[str, Any] = {}
                if final_file is not None:
                    ok, fail_reason, verify_info = fetcher.verify_candidate(cfg, final_file)
                    if not ok:
                        fail_reason = f"verification failed: {fail_reason}"

                if ok and final_file is not None:
                    bytes_after = final_file.stat().st_size
                    info_path = fetcher.find_info_json(staging, vid)
                    metadata = fetcher.read_normalized_metadata(info_path)
                    sha = fetcher.sha256_file(final_file)
                    suffix = fetcher.file_suffix_for(final_file)
                    relpath = f"media/youtube/{vid}{suffix}"
                    dest = Path(root) / relpath
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(final_file, dest)
                    if info_path and info_path.exists():
                        meta_dest = Path(root) / "meta" / f"{vid}.info.json"
                        meta_dest.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(info_path, meta_dest)
                    fetcher.cleanup_staging(root, vid)
                    probe = verify_info
                    duration = (
                        probe.get("duration_seconds")
                        or _as_int(metadata.get("duration"))
                        or row["duration_seconds"]
                    )
                    width = probe.get("width") or metadata.get("width")
                    height = probe.get("height") or metadata.get("height")
                    selected = metadata.get("format_id") or metadata.get("format")
                    if isinstance(selected, str):
                        selected = selected[:160]
                    mime = fetcher.mime_for_path(dest, probe)
                    container = fetcher.container_for_path(dest)
                    archived_at = catalog.now_iso()
                    conn.execute(
                        "UPDATE videos SET status='archived', title=COALESCE(title, ?), "
                        "uploader=COALESCE(uploader, ?), duration_seconds=?, upload_date=COALESCE(upload_date, ?), "
                        "attempts=attempts+1, last_attempt_at=?, next_attempt_at=NULL, "
                        "last_error_class=NULL, last_error=NULL, file_relpath=?, mime=?, bytes=?, "
                        "sha256=?, width=?, height=?, container=?, selected_format=?, metadata_json=?, "
                        "archived_at=?, verified_at=?, updated_at=? WHERE video_id=?",
                        (
                            metadata.get("title"),
                            metadata.get("uploader"),
                            duration,
                            metadata.get("upload_date"),
                            archived_at,
                            relpath,
                            mime,
                            bytes_after,
                            sha,
                            width,
                            height,
                            container,
                            selected,
                            json.dumps(metadata, sort_keys=True),
                            archived_at,
                            archived_at,
                            archived_at,
                            vid,
                        ),
                    )
                    conn.execute(
                        "UPDATE attempts SET ended_at=?, outcome='archived', error_class=NULL, "
                        "message=NULL, bytes_after=?, duration_ms=?, media_relpath=? WHERE attempt_id=?",
                        (
                            catalog.now_iso(),
                            bytes_after,
                            int((time.monotonic() - attempt_started) * 1000),
                            relpath,
                            attempt_id,
                        ),
                    )
                    conn.commit()
                    archived += 1
                    bytes_total += bytes_after
                    catalog.export_all(conn, root)
                    print(f"    archived ({bytes_after} bytes) -> {relpath}")
                else:
                    if result.get("returncode") == 0 and final_file is None:
                        fail_blob = blob + "\nyt-dlp exited 0 but no final media file was found"
                    elif fail_reason:
                        fail_blob = blob + "\n" + fail_reason
                    else:
                        fail_blob = blob
                    outcome, err_class = policy.classify_error(
                        fail_blob, result.get("returncode")
                    )
                    if outcome == "blocked":
                        conn.execute(
                            "UPDATE videos SET status=?, last_error_class=?, last_error=?, "
                            "updated_at=? WHERE video_id=?",
                            (
                                prior_status,
                                err_class,
                                fetcher.safe_excerpt(
                                    policy.redact(fail_blob, cfg)
                                ),
                                catalog.now_iso(),
                                vid,
                            ),
                        )
                        _finish_attempt(
                            conn,
                            attempt_id,
                            "blocked",
                            err_class,
                            fetcher.safe_excerpt(policy.redact(blob, cfg)),
                            attempt_started,
                            staging,
                        )
                        until = policy.enter_cooldown(conn, cfg)
                        conn.commit()
                        failed += 1
                        exit_reason = "cooldown"
                        exit_code = EXIT_COOLDOWN
                        summary["cooldown_until"] = until
                        print(f"    blocked ({err_class}); cooldown until {until}")
                        break
                    if outcome in ("storage", "toolchain"):
                        conn.execute(
                            "UPDATE videos SET status=?, last_error_class=?, last_error=?, "
                            "updated_at=? WHERE video_id=?",
                            (
                                prior_status,
                                err_class,
                                fetcher.safe_excerpt(policy.redact(fail_blob, cfg)),
                                catalog.now_iso(),
                                vid,
                            ),
                        )
                        _finish_attempt(
                            conn,
                            attempt_id,
                            "error",
                            err_class,
                            fetcher.safe_excerpt(policy.redact(blob, cfg)),
                            attempt_started,
                            staging,
                        )
                        conn.commit()
                        failed += 1
                        if outcome == "storage":
                            exit_reason = "storage_error"
                            print("    storage error; stopping run")
                        else:
                            exit_reason = "toolchain_error"
                            print(
                                "    yt-dlp toolchain error (missing/outdated JS runtime or extractor); "
                                "update yt-dlp / install deno or node, then rerun"
                            )
                        exit_code = EXIT_ERROR
                        break
                    attempts = int(row["attempts"] or 0) + 1
                    if outcome == "transient":
                        status = "retry_wait"
                        next_attempt = policy.transient_backoff_until(attempts, cfg)
                    elif outcome == "unavailable":
                        status = "unavailable"
                        next_attempt = None
                    elif outcome == "auth":
                        status = "needs_auth"
                        next_attempt = None
                    else:  # format
                        status = "format_error"
                        next_attempt = None
                    excerpt = fetcher.safe_excerpt(policy.redact(fail_blob, cfg))
                    conn.execute(
                        "UPDATE videos SET status=?, attempts=?, next_attempt_at=?, "
                        "last_error_class=?, last_error=?, updated_at=? WHERE video_id=?",
                        (status, attempts, next_attempt, err_class, excerpt, catalog.now_iso(), vid),
                    )
                    _finish_attempt(
                        conn,
                        attempt_id,
                        outcome,
                        err_class,
                        excerpt,
                        attempt_started,
                        staging,
                    )
                    conn.commit()
                    failed += 1
                    max_attempts = int(cfg.get("max_transient_attempts", 5))
                    if outcome != "transient" or attempts >= max_attempts:
                        fetcher.cleanup_staging(root, vid)
                    print(f"    {status} ({err_class})")
                if idx != len(targets) - 1 and pause_hi > 0:
                    time.sleep(random.uniform(pause_lo, pause_hi))
        except KeyboardInterrupt:
            exit_reason = "interrupted"
            conn.execute(
                "UPDATE videos SET status='ready', last_error_class='interrupted', "
                "last_error='operator interrupt', updated_at=? WHERE status='in_progress'",
                (catalog.now_iso(),),
            )
            conn.commit()
            print("\ninterrupted; partial files kept in staging for resume")

        summary = {
            "run_id": run_id,
            "exit_reason": exit_reason,
            "attempted": attempted,
            "archived": archived,
            "failed": failed,
            "bytes_downloaded": bytes_total,
            "yt_dlp_version": ytdlp_ver,
        }
        try:
            catalog.export_all(conn, root)
        except OSError:
            pass
        catalog.finish_run(
            conn,
            run_id,
            attempted=attempted,
            archived=archived,
            failed=failed,
            bytes_downloaded=bytes_total,
            exit_reason=exit_reason,
        )
        if exit_reason not in ("cooldown",) and archived > 0:
            policy.clear_cooldown(conn)
        _write_log(root, run_id, "".join(log_lines), int(cfg.get("keep_run_logs", 20)))
        return exit_code, summary
    finally:
        conn.close()
        lock.release()


def _as_int(value: Any) -> int | None:
    try:
        return int(float(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def _finish_attempt(
    conn,
    attempt_id: int,
    outcome: str,
    error_class: str | None,
    message: str | None,
    started: float,
    staging: Path,
) -> None:
    conn.execute(
        "UPDATE attempts SET ended_at=?, outcome=?, error_class=?, message=?, "
        "bytes_after=?, duration_ms=? WHERE attempt_id=?",
        (
            catalog.now_iso(),
            outcome,
            error_class,
            message,
            _dir_bytes(staging),
            int((time.monotonic() - started) * 1000),
            attempt_id,
        ),
    )


def verify_command(
    root: Path,
    *,
    check_all: bool = False,
    video_id: str | None = None,
    fix_state: bool = False,
) -> tuple[int, dict[str, Any]]:
    ensure_layout(root)
    cfg = load_config(root)
    conn = catalog.open_catalog(root)
    run_id = catalog.start_run(conn, "verify")
    verified = missing = quarantined = warnings_count = 0
    duration_warnings: list[str] = []
    try:
        if video_id:
            rows = conn.execute("SELECT * FROM videos WHERE video_id = ?", (video_id,)).fetchall()
        elif fix_state:
            rows = conn.execute(
                "SELECT * FROM videos WHERE file_relpath IS NOT NULL ORDER BY video_id"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM videos WHERE status IN ('archived', 'quarantined') ORDER BY video_id"
            ).fetchall()
        now = catalog.now_iso()
        for row in rows:
            vid = row["video_id"]
            rel = row["file_relpath"]
            full = Path(root) / rel if rel else None
            if not full or not full.exists():
                if row["status"] == "archived" or video_id:
                    conn.execute(
                        "UPDATE videos SET status='missing', verified_at=NULL, "
                        "last_error_class='file_missing', last_error='file missing', "
                        "updated_at=? WHERE video_id=?",
                        (now, vid),
                    )
                    missing += 1
                continue
            size = full.stat().st_size
            reason = None
            if row["bytes"] is not None and size != row["bytes"]:
                reason = "size mismatch"
            else:
                sha = fetcher.sha256_file(full)
                if row["sha256"] and sha != row["sha256"]:
                    reason = "sha256 mismatch"
            if reason:
                conn.execute(
                    "UPDATE videos SET status='quarantined', verified_at=NULL, "
                    "last_error_class='verification_failed', last_error=?, updated_at=? "
                    "WHERE video_id=?",
                    (reason, now, vid),
                )
                quarantined += 1
                continue
            probe = fetcher.probe_media(cfg, full)
            if probe and row["duration_seconds"] and probe.get("duration_seconds"):
                delta = abs(int(probe["duration_seconds"]) - int(row["duration_seconds"]))
                if delta > 30 and delta > 0.05 * max(1, int(row["duration_seconds"])):
                    duration_warnings.append(
                        f"{vid}: catalog duration {row['duration_seconds']}s vs "
                        f"file {probe['duration_seconds']}s"
                    )
                    warnings_count += 1
            conn.execute(
                "UPDATE videos SET status='archived', verified_at=?, "
                "last_error_class=CASE WHEN last_error_class IN ('file_missing', "
                "'verification_failed','size_mismatch') THEN NULL ELSE last_error_class END, "
                "last_error=CASE WHEN last_error_class IN ('file_missing', "
                "'verification_failed','size_mismatch') THEN NULL ELSE last_error END, "
                "updated_at=? WHERE video_id=?",
                (now, now, vid),
            )
            verified += 1
        conn.commit()
        catalog.export_all(conn, root)
        catalog.finish_run(
            conn,
            run_id,
            attempted=len(rows),
            exit_reason="completed",
            note=f"verified={verified} missing={missing} quarantined={quarantined}",
        )
        result = {
            "checked": len(rows),
            "verified": verified,
            "missing": missing,
            "quarantined": quarantined,
            "duration_warnings": duration_warnings,
        }
        print(
            f"verify: checked={len(rows)} verified={verified} missing={missing} "
            f"quarantined={quarantined}"
        )
        for warn in duration_warnings:
            print("warning: duration mismatch " + warn)
        return EXIT_OK, result
    finally:
        conn.close()


def retry_command(
    root: Path,
    *,
    check_all: bool = False,
    video_ids: list[str] | None = None,
    clear_cooldown: bool = False,
) -> tuple[int, dict[str, Any]]:
    ensure_layout(root)
    conn = catalog.open_catalog(root)
    try:
        cleared = False
        if clear_cooldown:
            policy.clear_cooldown(conn)
            cleared = True
        reset: list[str] = []
        now = catalog.now_iso()
        if video_ids:
            for vid in video_ids:
                row = catalog.video_row(conn, vid)
                if not row:
                    print(f"unknown video id: {vid}")
                    continue
                has_refs = conn.execute(
                    "SELECT 1 FROM refs WHERE video_id=? LIMIT 1", (vid,)
                ).fetchone()
                status = "missing" if has_refs else "unreferenced"
                conn.execute(
                    "UPDATE videos SET status=?, attempts=0, next_attempt_at=NULL, "
                    "last_attempt_at=NULL, last_error_class=NULL, last_error=NULL, "
                    "file_relpath=NULL, mime=NULL, bytes=NULL, sha256=NULL, width=NULL, "
                    "height=NULL, container=NULL, selected_format=NULL, archived_at=NULL, "
                    "verified_at=NULL, updated_at=? WHERE video_id=?",
                    (status, now, vid),
                )
                reset.append(vid)
        elif check_all:
            rows = conn.execute(
                "SELECT video_id FROM videos WHERE status NOT IN ('archived','in_progress') "
                "ORDER BY video_id"
            ).fetchall()
            for row in rows:
                vid = row["video_id"]
                has_refs = conn.execute(
                    "SELECT 1 FROM refs WHERE video_id=? LIMIT 1", (vid,)
                ).fetchone()
                status = "missing" if has_refs else "unreferenced"
                conn.execute(
                    "UPDATE videos SET status=?, attempts=0, next_attempt_at=NULL, "
                    "last_attempt_at=NULL, last_error_class=NULL, last_error=NULL, "
                    "updated_at=? WHERE video_id=?",
                    (status, now, vid),
                )
                reset.append(vid)
        conn.commit()
        result = {"cleared_cooldown": cleared, "reset": reset}
        if cleared:
            print("cooldown cleared")
        if reset:
            print(f"reset {len(reset)} video(s)")
        return EXIT_OK, result
    finally:
        conn.close()


def prune_command(
    root: Path,
    *,
    unreferenced: bool = False,
    yes: bool = False,
) -> tuple[int, dict[str, Any]]:
    ensure_layout(root)
    conn = catalog.open_catalog(root)
    try:
        if not unreferenced:
            print("prune requires --unreferenced (no other prune mode is supported)")
            return EXIT_ERROR, {"error": "no prune scope"}
        rows = conn.execute(
            "SELECT video_id, file_relpath, bytes FROM videos "
            "WHERE status='unreferenced' AND file_relpath IS NOT NULL ORDER BY video_id"
        ).fetchall()
        if not rows:
            print("nothing to prune")
            return EXIT_OK, {"pruned": [], "bytes": 0}
        for row in rows:
            print(f"{row['video_id']}  {row['file_relpath']}  bytes={row['bytes']}")
        if not yes:
            answer = input(f"delete {len(rows)} unreferenced media file(s)? type 'prune': ")
            if answer.strip() != "prune":
                print("aborted")
                return EXIT_OK, {"pruned": [], "aborted": True}
        pruned = []
        freed = 0
        now = catalog.now_iso()
        for row in rows:
            full = Path(root) / row["file_relpath"]
            if full.exists():
                try:
                    freed += full.stat().st_size
                    full.unlink()
                except OSError as exc:
                    print(f"warning: could not delete {full}: {exc}")
                    continue
            conn.execute(
                "UPDATE videos SET file_relpath=NULL, mime=NULL, bytes=NULL, sha256=NULL, "
                "width=NULL, height=NULL, container=NULL, selected_format=NULL, "
                "archived_at=NULL, verified_at=NULL, updated_at=? WHERE video_id=?",
                (now, row["video_id"]),
            )
            pruned.append(row["video_id"])
        conn.commit()
        catalog.export_all(conn, root)
        print(f"pruned {len(pruned)} file(s), freed {freed} bytes")
        return EXIT_OK, {"pruned": pruned, "bytes": freed}
    finally:
        conn.close()


def plan_command(
    root: Path,
    *,
    limit: int | None = None,
    categories: list[str] | None = None,
    estimate: bool = False,
) -> tuple[int, dict[str, Any]]:
    ensure_layout(root)
    cfg = load_config(root)
    conn = catalog.open_catalog(root)
    try:
        active, until = policy.cooldown_active(conn)
        if active and estimate:
            print(f"cooldown active until {until}; skipping metadata probes")
            return EXIT_COOLDOWN, {"exit_reason": "cooldown", "cooldown_until": until}
        max_items = limit if limit is not None else int(cfg.get("max_items_per_run", 5))
        rows = catalog.eligible_videos(conn, categories=categories, limit=max_items)
        out: list[dict[str, Any]] = []
        est_total = 0
        for row in rows:
            refs = catalog.refs_for_video(conn, row["video_id"])
            surfaces = sorted({r["surface"] for r in refs})
            item = {
                "video_id": row["video_id"],
                "status": row["status"],
                "title": row["title"],
                "duration_seconds": row["duration_seconds"],
                "refs": len(refs),
                "surfaces": surfaces,
            }
            if estimate:
                meta = _probe_metadata(cfg, root, row["video_id"])
                if meta.get("blocked"):
                    until = policy.enter_cooldown(conn, cfg)
                    print(f"metadata probe blocked; cooldown until {until}")
                    return EXIT_COOLDOWN, {"exit_reason": "cooldown", "cooldown_until": until}
                if meta.get("duration"):
                    item["duration_seconds"] = meta["duration"]
                if meta.get("filesize"):
                    item["filesize_estimate"] = meta["filesize"]
                    est_total += int(meta["filesize"])
                if row["duration_seconds"] is None and meta.get("duration"):
                    conn.execute(
                        "UPDATE videos SET duration_seconds=?, updated_at=? WHERE video_id=?",
                        (int(meta["duration"]), catalog.now_iso(), row["video_id"]),
                    )
                    conn.commit()
                pause = cfg.get("pause_seconds") or [0, 0]
                if len(rows) > 1 and float(pause[-1]) > 0:
                    time.sleep(random.uniform(float(pause[0]), float(pause[-1])))
            out.append(item)
            print(
                f"{row['video_id']}  status={row['status']}  refs={len(refs)}  "
                f"duration={item.get('duration_seconds')}  surfaces={','.join(surfaces)}  "
                f"{(row['title'] or '')[:60]}"
            )
        result = {"targets": out, "estimated_bytes": est_total if estimate else None}
        if estimate:
            print(f"estimated total bytes: {est_total}")
        return EXIT_OK, result
    finally:
        conn.close()


def _probe_metadata(cfg: dict, root: Path, video_id: str) -> dict[str, Any]:
    binary = resolve_binary(cfg, "yt_dlp_path", "yt-dlp")
    if not binary:
        return {}
    import subprocess

    argv = [
        binary,
        "--ignore-config",
        *fetcher.js_runtime_args(cfg),
        "--no-playlist",
        "--skip-download",
        "--dump-single-json",
        f"https://www.youtube.com/watch?v={video_id}",
    ]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return {}
    if proc.returncode != 0:
        blob = (proc.stdout or "") + "\n" + (proc.stderr or "")
        outcome, _ = policy.classify_error(blob, proc.returncode)
        return {"blocked": outcome == "blocked"}
    try:
        info = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {}
    duration = info.get("duration")
    sizes = []
    for f in info.get("formats") or []:
        if isinstance(f, dict):
            size = f.get("filesize") or f.get("filesize_approx")
            if isinstance(size, (int, float)):
                sizes.append(int(size))
    filesize = info.get("filesize") or info.get("filesize_approx") or (max(sizes) if sizes else None)
    return {"duration": duration, "filesize": filesize}
