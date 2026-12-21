"""ADR-222 P2/P3: fetcher, error taxonomy, circuit breaker, verify, locking (no network)."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from carnatic.archive import catalog, config, fetcher, policy, runner

FAKE_YTDLP = r'''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
mode = (here / "mode.txt").read_text().strip() if (here / "mode.txt").exists() else "success"
with (here / "calls.log").open("a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
if "--version" in sys.argv:
    print("2026.01.01-fake")
    sys.exit(0)
args = sys.argv[1:]
def val(flag):
    i = args.index(flag)
    return args[i+1] if i+1 < len(args) else None
vid = args[-1].split("v=")[-1]
paths = Path(val("--paths")) if "--paths" in args else Path(".")
paths.mkdir(parents=True, exist_ok=True)
if mode == "bot":
    sys.stderr.write("ERROR: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser\n")
    sys.exit(1)
if mode == "rate":
    sys.stderr.write("ERROR: HTTP Error 429: Too Many Requests\n")
    sys.exit(1)
if mode == "unavailable":
    sys.stderr.write("ERROR: Video unavailable. This video has been removed by the uploader\n")
    sys.exit(1)
if mode == "auth":
    sys.stderr.write("ERROR: Sign in to confirm your age. This video may be inappropriate for some users.\n")
    sys.exit(1)
if mode == "format":
    sys.stderr.write("ERROR: Requested format is not available\n")
    sys.exit(1)
if mode == "partial":
    (paths / (vid + ".mp4.part")).write_bytes(b"partial")
    sys.stderr.write("ERROR: Read timed out\n")
    sys.exit(1)
if mode == "nofile":
    sys.exit(0)
if mode == "sleep":
    time.sleep(30)
    sys.exit(0)
final = paths / (vid + ".mp4")
final.write_bytes(b"FAKEMP4" * 100)
info = {
    "id": vid, "title": "Fake " + vid, "uploader": "Uploader",
    "duration": 1234, "upload_date": "20200101",
    "format_id": "137+140", "ext": "mp4", "width": 1920, "height": 1080,
    "webpage_url": "https://www.youtube.com/watch?v=" + vid,
    "formats": [{"format_id": "137", "ext": "mp4", "width": 1920, "height": 1080,
                 "filesize": 1000}, {"format_id": "140", "ext": "m4a"}],
}
(paths / (vid + ".info.json")).write_text(json.dumps(info))
print("after_move:" + str(final))
'''

VIDS = ["AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"]


@pytest.fixture()
def env(tmp_path: Path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "tanpura.json").write_text(
        json.dumps([
            {"index": i + 1, "id": vid, "url": f"https://www.youtube.com/watch?v={vid}",
             "title": f"Tanpura {vid}", "duration": 3600, "note": str(i)}
            for i, vid in enumerate(VIDS)
        ]),
        encoding="utf-8",
    )
    root = tmp_path / "archive"
    root.mkdir()
    fake = tmp_path / "fake"
    fake.mkdir()
    script = fake / "yt-dlp"
    script.write_text(FAKE_YTDLP, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    (fake / "mode.txt").write_text("success")
    cfg = {
        "yt_dlp_path": str(script),
        "ffprobe_path": str(fake / "no-ffprobe"),
        "pause_seconds": [0, 0],
        "max_items_per_run": 5,
        "min_free_disk_bytes": 0,
        "max_bytes_per_run": 0,
        "max_seconds_per_run": 3600,
        "per_video_timeout_seconds": 10,
        "cooldown_hours": [6, 24, 72, 168],
        "transient_backoff_hours": [1, 6, 24, 72],
    }
    config.save_config(root, cfg)
    return {"root": root, "data": data, "fake": fake, "cfg": cfg}


def _run(env, **kw):
    return runner.run_command(env["root"], data_dir=env["data"], **kw)


def _calls(env) -> list:
    log = env["fake"] / "calls.log"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines() if line.strip()]


def test_run_limit_one_archives_and_second_run_moves_on(env):
    code, s1 = _run(env, limit=1)
    assert code == 0 and s1["archived"] == 1
    conn = catalog.open_catalog(env["root"])
    try:
        rows = conn.execute("SELECT * FROM videos ORDER BY video_id").fetchall()
        archived = [r for r in rows if r["status"] == "archived"]
        assert len(archived) == 1
        v = archived[0]
        assert v["video_id"] == VIDS[0]
        assert v["bytes"] == 700
        assert v["sha256"] and v["mime"] == "video/mp4"
        assert v["container"] == "mp4"
        assert v["selected_format"] == "137+140"
        assert v["width"] == 1920 and v["height"] == 1080
        assert (env["root"] / v["file_relpath"]).exists()
        assert (env["root"] / "meta" / f"{VIDS[0]}.info.json").exists()
        assert not (env["root"] / "staging" / VIDS[0]).exists()
        assert catalog.get_state(conn, "cooldown_until") is None
        doc = json.loads((env["root"] / "manifest.json").read_text())
        assert VIDS[0] in doc["entries"]
    finally:
        conn.close()
    code, s2 = _run(env, limit=1)
    assert code == 0 and s2["archived"] == 1
    conn = catalog.open_catalog(env["root"])
    try:
        assert catalog.video_row(conn, VIDS[0])["status"] == "archived"
        assert catalog.video_row(conn, VIDS[1])["status"] == "archived"
    finally:
        conn.close()


def test_default_selector_is_best_available_with_no_cap(env):
    assert fetcher.BEST_AVAILABLE_FORMAT == "bestvideo+bestaudio/best"
    cfg = dict(env["cfg"], js_runtimes="node,deno")
    argv_rt = fetcher.build_ytdlp_argv(cfg, str(env["fake"] / "yt-dlp"), "AAAAAAAAAAA", env["root"])
    assert "--no-js-runtimes" in argv_rt
    assert "--js-runtimes" in argv_rt
    assert argv_rt[argv_rt.index("--js-runtimes") + 1] == "node"
    assert argv_rt.count("--js-runtimes") == 2
    argv = fetcher.build_ytdlp_argv(
        dict(env["cfg"], pause_seconds=[0, 0]), str(env["fake"] / "yt-dlp"),
        "AAAAAAAAAAA", env["root"],
    )
    assert "--format" in argv
    assert argv[argv.index("--format") + 1] == "bestvideo+bestaudio/best"
    assert "--no-playlist" in argv and "--ignore-config" in argv
    joined = " ".join(argv)
    assert "--max-filesize" not in joined and "height<=" not in joined
    assert "--concurrent-fragments" in argv
    assert argv[argv.index("--concurrent-fragments") + 1] == "1"
    assert "--merge-output-format" in argv


def test_bot_check_trips_circuit_breaker_and_blocks_next_run(env):
    (env["fake"] / "mode.txt").write_text("bot")
    code, summary = _run(env, limit=3)
    assert code == runner.EXIT_COOLDOWN
    assert summary["exit_reason"] == "cooldown"
    assert summary["attempted"] == 1
    assert summary["archived"] == 0
    calls_after_block = len(_calls(env))
    # Only --version + one fetch call occurred.
    assert calls_after_block == 2
    conn = catalog.open_catalog(env["root"])
    try:
        until = catalog.get_state(conn, "cooldown_until")
        assert until is not None
        assert int(catalog.get_state(conn, "cooldown_level")) == 1
        statuses = {r["video_id"]: r["status"] for r in conn.execute("SELECT * FROM videos")}
        assert set(statuses.values()) == {"missing"}
        assert conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 1
    finally:
        conn.close()
    # Subsequent run exits cooldown without spawning yt-dlp.
    code2, s2 = _run(env, limit=3, no_sync=True)
    assert code2 == runner.EXIT_COOLDOWN
    assert len(_calls(env)) == calls_after_block
    # Clear cooldown; switch to success and resume.
    runner.retry_command(env["root"], clear_cooldown=True)
    (env["fake"] / "mode.txt").write_text("success")
    code3, s3 = _run(env, limit=1, no_sync=True)
    assert code3 == 0 and s3["archived"] == 1


def test_rate_limit_also_trips_breaker(env):
    (env["fake"] / "mode.txt").write_text("rate")
    code, summary = _run(env, limit=2)
    assert code == runner.EXIT_COOLDOWN
    assert summary["attempted"] == 1


@pytest.mark.parametrize(
    "mode,expected_status",
    [("partial", "retry_wait"), ("unavailable", "unavailable"),
     ("auth", "needs_auth"), ("format", "format_error")],
)
def test_failure_classes_update_status_without_archiving(env, mode, expected_status):
    (env["fake"] / "mode.txt").write_text(mode)
    code, summary = _run(env, limit=1)
    assert code == 0
    assert summary["archived"] == 0 and summary["failed"] == 1
    conn = catalog.open_catalog(env["root"])
    try:
        row = catalog.video_row(conn, VIDS[0])
        assert row["status"] == expected_status
        assert row["attempts"] == 1
        assert not list((env["root"] / "media" / "youtube").glob("*"))
        if mode == "partial":
            assert row["next_attempt_at"] is not None
            # .part stays in staging (below max_transient_attempts); never media/.
            assert (env["root"] / "staging" / VIDS[0] / f"{VIDS[0]}.mp4.part").exists()
            assert conn.execute("SELECT outcome FROM attempts").fetchone()[0] == "transient"
        else:
            assert not (env["root"] / "staging" / VIDS[0]).exists() or mode == "partial"
        assert json.loads((env["root"] / "manifest.json").read_text())["entries"] == {}
    finally:
        conn.close()


def test_verify_detects_delete_and_corruption_and_run_refetches(env):
    _run(env, limit=1)
    media = env["root"] / "media" / "youtube" / f"{VIDS[0]}.mp4"
    media.unlink()
    code, res = runner.verify_command(env["root"], check_all=True)
    assert code == 0 and res["missing"] == 1
    conn = catalog.open_catalog(env["root"])
    try:
        assert catalog.video_row(conn, VIDS[0])["status"] == "missing"
        doc = json.loads((env["root"] / "manifest.json").read_text())
        assert VIDS[0] not in doc["entries"]
    finally:
        conn.close()
    calls_before = len([c for c in _calls(env) if "--version" not in c])
    code, s = _run(env, limit=1, no_sync=True)
    assert code == 0 and s["archived"] == 1
    assert len([c for c in _calls(env) if "--version" not in c]) == calls_before + 1
    # Corrupt the media file: sha mismatch => quarantined, excluded from manifest.
    media = env["root"] / "media" / "youtube" / f"{VIDS[0]}.mp4"
    media.write_bytes(b"corrupted")
    code, res = runner.verify_command(env["root"], check_all=True)
    conn = catalog.open_catalog(env["root"])
    try:
        assert catalog.video_row(conn, VIDS[0])["status"] == "quarantined"
        doc = json.loads((env["root"] / "manifest.json").read_text())
        assert VIDS[0] not in doc["entries"]
    finally:
        conn.close()


def test_timeout_resets_in_progress(env):
    (env["fake"] / "mode.txt").write_text("sleep")
    cfg = config.load_config(env["root"])
    cfg["per_video_timeout_seconds"] = 1
    config.save_config(env["root"], cfg)
    code, summary = _run(env, limit=1)
    assert code == 0 and summary["exit_reason"] == "interrupted"
    conn = catalog.open_catalog(env["root"])
    try:
        row = catalog.video_row(conn, VIDS[0])
        assert row["status"] == "ready"
        assert conn.execute("SELECT outcome FROM attempts").fetchone()[0] == "interrupted"
    finally:
        conn.close()
    # Next invocation resets any stale in_progress and proceeds.
    conn = catalog.open_catalog(env["root"])
    conn.execute("UPDATE videos SET status='in_progress' WHERE video_id=?", (VIDS[0],))
    conn.commit()
    conn.close()
    (env["fake"] / "mode.txt").write_text("success")
    code, s = _run(env, limit=1, no_sync=True)
    assert code == 0 and s["archived"] == 1


def test_lock_rejects_concurrent_run(env):
    lock = runner.ArchiveLock(env["root"])
    assert lock.acquire()
    try:
        code, summary = _run(env, limit=1, no_sync=True)
        assert code == 0 and summary["exit_reason"] == "already_running"
        assert _calls(env) == []
    finally:
        lock.release()


def test_retry_all_and_prune_unreferenced(env):
    (env["fake"] / "mode.txt").write_text("unavailable")
    _run(env, limit=1)
    conn = catalog.open_catalog(env["root"])
    assert catalog.video_row(conn, VIDS[0])["status"] == "unavailable"
    conn.close()
    code, res = runner.retry_command(env["root"], check_all=True)
    assert code == 0 and VIDS[0] in res["reset"]
    conn = catalog.open_catalog(env["root"])
    assert catalog.video_row(conn, VIDS[0])["status"] == "missing"
    conn.close()
    # Archive a video then remove its only ref -> unreferenced -> prune deletes file.
    (env["fake"] / "mode.txt").write_text("success")
    _run(env, limit=1)
    data = env["data"] / "tanpura.json"
    rows = json.loads(data.read_text())
    data.write_text(json.dumps(rows[1:]))
    _run(env, limit=0)  # sync only? limit=0 yields no targets; use sync directly
    runner.run_sync(env["root"], data_dir=env["data"])
    conn = catalog.open_catalog(env["root"])
    assert catalog.video_row(conn, VIDS[0])["status"] == "unreferenced"
    conn.close()
    code, res = runner.prune_command(env["root"], unreferenced=True, yes=True)
    assert code == 0 and VIDS[0] in res["pruned"]
    assert not (env["root"] / "media" / "youtube" / f"{VIDS[0]}.mp4").exists()


def test_error_classification_table():
    cases = {
        "Sign in to confirm you\u2019re not a bot": ("blocked", "ip_blocked"),
        "HTTP Error 429: Too Many Requests": ("blocked", "ip_blocked"),
        "Sign in to confirm your age": ("auth", "needs_auth"),
        "Requested format is not available": ("format", "format_error"),
        "Video unavailable": ("unavailable", "unavailable"),
        "ERROR: Read timed out": ("transient", "transient"),
        "No space left on device": ("storage", "storage"),
        "temporary failure in name resolution": ("transient", "transient"),
        "Unsupported URL": ("unavailable", "unavailable"),
        "WARNING: [youtube] No supported JavaScript runtime could be found":
            ("toolchain", "toolchain_error"),
        "Signature solving failed: Some formats may be missing":
            ("toolchain", "toolchain_error"),
        "WARNING: [youtube] [jsc] Remote component challenge solver script (node) was skipped":
            ("toolchain", "toolchain_error"),
    }
    for text, expected in cases.items():
        assert policy.classify_error(text, 1) == expected, text


def test_transient_backoff_and_cooldown_escalation(env):
    cfg = config.load_config(env["root"])
    conn = catalog.open_catalog(env["root"])
    try:
        now = catalog.parse_iso(catalog.now_iso())
        assert policy.transient_backoff_until(1, cfg, now).startswith("2026")
        h1 = policy.transient_backoff_until(1, cfg, now)
        h2 = policy.transient_backoff_until(2, cfg, now)
        assert catalog.parse_iso(h2) > catalog.parse_iso(h1)
        assert not policy.cooldown_active(conn)[0]
        u1 = policy.enter_cooldown(conn, cfg)
        assert policy.cooldown_active(conn)[0]
        u2 = policy.enter_cooldown(conn, cfg)
        assert catalog.parse_iso(u2) > catalog.parse_iso(u1)
        policy.clear_cooldown(conn)
        assert not policy.cooldown_active(conn)[0]
    finally:
        conn.close()


def test_verify_reports_duration_mismatch(env):
    import stat as _stat
    probe = env["fake"] / "ffprobe"
    probe.write_text(
        "#!/usr/bin/env python3\n"
        "import json\n"
        "print(json.dumps({'format': {'duration': '999', 'format_name': 'mov,mp4'}, "
        "'streams': [{'codec_type': 'video', 'width': 1920, 'height': 1080}, "
        "{'codec_type': 'audio'}]}))\n",
        encoding="utf-8",
    )
    probe.chmod(probe.stat().st_mode | _stat.S_IXUSR)
    cfg = config.load_config(env["root"])
    cfg["ffprobe_path"] = str(probe)
    config.save_config(env["root"], cfg)
    code, summary = _run(env, limit=1)
    assert code == 0 and summary["archived"] == 1
    conn = catalog.open_catalog(env["root"])
    try:
        row = catalog.video_row(conn, VIDS[0])
        # probe duration wins over yt-dlp metadata duration at archive time
        assert row["duration_seconds"] == 999
        # simulate stale/corrupt catalog duration then verify warns
        conn.execute("UPDATE videos SET duration_seconds=100 WHERE video_id=?", (VIDS[0],))
        conn.commit()
    finally:
        conn.close()
    code, res = runner.verify_command(env["root"], check_all=True)
    assert code == 0
    assert res["duration_warnings"], "expected duration mismatch warning"
    assert any(VIDS[0] in w for w in res["duration_warnings"])
