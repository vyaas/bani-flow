"""ADR-222 P1: inventory adapters + SQLite catalog + manifest export (offline)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from carnatic.archive import catalog, config, inventory, runner


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture()
def canonical(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    (data / "recordings").mkdir(parents=True)
    (data / "musicians").mkdir(parents=True)
    (data / "playlists").mkdir(parents=True)
    (data / "help").mkdir(parents=True)
    _write(
        data / "recordings" / "concert.json",
        {
            "id": "concert",
            "video_id": "AAAAAAAAAAA",
            "url": "https://youtu.be/AAAAAAAAAAA",
            "title": "Concert",
            "date": "1977-12-27",
            "sessions": [
                {
                    "session_index": 1,
                    "performances": [
                        {"performance_index": 1, "timestamp": "00:00:00", "offset_seconds": 0,
                         "display_title": "Intro", "type": "misc"},
                        {"performance_index": 2, "timestamp": "00:10:00", "offset_seconds": 600,
                         "display_title": "Kriti", "type": "kriti", "raga_id": "thodi",
                         "composition_id": "comp1"},
                    ],
                }
            ],
        },
    )
    _write(
        data / "musicians" / "m1.json",
        {
            "id": "m1",
            "label": "M One",
            "youtube": [
                {"url": "https://www.youtube.com/watch?v=BBBBBBBBBBB&t=1m30s",
                 "label": "Recital", "raga_id": "sahana"},
                {"url": "https://youtu.be/CCCCCCCCCCC", "label": "Lecdem",
                 "kind": "lecdem", "segments": [
                     {"offset_seconds": 100, "timestamp": "1:40", "raga_id": "mohanam",
                      "segment_index": 1, "notes": "demo"},
                     {"offset_seconds": 200, "timestamp": "3:20", "raga_id": "kalyani",
                      "segment_index": 2},
                 ]},
                {"url": "https://youtube.com/shorts/DDDDDDDDDDD", "label": "Short"},
            ],
        },
    )
    _write(
        data / "musicians" / "m2.json",
        {
            "id": "m2",
            "label": "M Two",
            "youtube": [
                {"url": "https://www.youtube.com/embed/BBBBBBBBBBB", "label": "Same video embed"},
                {"url": "https://youtu.be/bad-id", "label": "Malformed"},
            ],
        },
    )
    _write(
        data / "tanpura.json",
        [{"index": 1, "id": "EEEEEEEEEEE", "url": "https://www.youtube.com/watch?v=EEEEEEEEEEE",
          "title": "Tanpura C", "duration": 4219, "note": "C"}],
    )
    _write(
        data / "playlists" / "pl.json",
        {"id": "pl1", "title": "Playlist", "items": [
            {"media_key": "youtube:AAAAAAAAAAA", "start_seconds": 600, "note": "Kriti"},
        ]},
    )
    _write(
        data / "help" / "empty_panels.json",
        {"parts": [{"url": "https://youtu.be/FFFFFFFFFFFF"}]},
    )
    return data


def test_inventory_adapters_dedupe_and_diagnostics(canonical: Path):
    inv = inventory.scan_inventory(canonical)
    # 5 valid unique IDs: A (recording), B (recital/embed/short?), C lecdem,
    # D short track, E tanpura. Malformed URL becomes a diagnostic.
    assert set(inv.targets) == {
        "AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC",
        "DDDDDDDDDDD", "EEEEEEEEEEE",
    }
    assert any("dirty_reference" in d for d in inv.diagnostics)
    # Duplicate video B collapses to one target with two refs (t=90s + embed).
    brefs = [r for r in inv.refs if r["video_id"] == "BBBBBBBBBBB"]
    assert len(brefs) == 2
    assert sorted(r["offset_seconds"] for r in brefs) == [0, 90]
    # Recording: one target, two performance refs, end inferred from next offset.
    arefs = [r for r in inv.refs if r["video_id"] == "AAAAAAAAAAA" and r["surface"] == "recording.performance"]
    assert [r["offset_seconds"] for r in arefs] == [0, 600]
    assert arefs[0]["end_seconds"] == 600
    # Lecdem: entry ref + one per segment.
    c_refs = [r for r in inv.refs if r["video_id"] == "CCCCCCCCCCC"]
    assert {r["surface"] for r in c_refs} == {"lecdem", "lecdem.segment"}
    assert len(c_refs) == 3
    # Playlist adds a mapping without a new target category.
    p_refs = [r for r in inv.refs if r["surface"] == "playlist.item"]
    assert len(p_refs) == 1 and p_refs[0]["offset_seconds"] == 600
    # check-all reports the unmodelled help URL as a warning, not a target.
    inv2 = inventory.scan_inventory(canonical, check_all=True)
    assert "FFFFFFFFFFFF" not in inv2.targets
    assert any("FFFFFFFFFFFF" in w for w in inv2.warnings)


def test_sync_is_idempotent_and_unreferenced_retained(canonical: Path, tmp_path: Path):
    root = tmp_path / "archive"
    inv = inventory.scan_inventory(canonical)
    conn = catalog.open_catalog(root)
    try:
        s1 = catalog.sync_inventory(conn, inv)
        assert s1["targets"] == 5
        assert len(s1["new_ids"]) == 5
        n_refs = conn.execute("SELECT COUNT(*) FROM refs").fetchone()[0]
        s2 = catalog.sync_inventory(conn, inv)
        assert s2["new_ids"] == []
        assert conn.execute("SELECT COUNT(*) FROM refs").fetchone()[0] == n_refs
        assert catalog.status_summary(conn)["by_status"] == {"missing": 5}

        # Simulate an archived file for A, then remove A's recording from data.
        media = root / "media" / "youtube" / "AAAAAAAAAAA.mp4"
        media.parent.mkdir(parents=True, exist_ok=True)
        media.write_bytes(b"0123456789")
        conn.execute(
            "UPDATE videos SET status='archived', file_relpath='media/youtube/AAAAAAAAAAA.mp4', "
            "bytes=10, sha256='x', verified_at=?, archived_at=? WHERE video_id='AAAAAAAAAAA'",
            (catalog.now_iso(), catalog.now_iso()),
        )
        conn.commit()
        (canonical / "recordings" / "concert.json").write_text(
            json.dumps({"id": "concert", "video_id": "AAAAAAAAAAA", "sessions": []}),
            encoding="utf-8",
        )
        (canonical / "playlists" / "pl.json").unlink()
        inv3 = inventory.scan_inventory(canonical)
        # No refs emitted for A when sessions empty? recording still adds none.
        catalog.sync_inventory(conn, inv3)
        row = catalog.video_row(conn, "AAAAAAAAAAA")
        assert row["status"] == "unreferenced"
        assert media.exists()  # never auto-deleted
        # Re-add a ref; archived state is restored.
        inv4 = inventory.scan_inventory(canonical)
        inv4._add_ref("AAAAAAAAAAA", "recording.performance", "recordings/concert.json",
                      "concert", 0, key_extra="restore")
        catalog.sync_inventory(conn, inv4)
        row = catalog.video_row(conn, "AAAAAAAAAAA")
        assert row["status"] == "archived"
    finally:
        conn.close()


def test_manifest_contains_only_verified_archived(canonical: Path, tmp_path: Path):
    root = tmp_path / "archive"
    inv = inventory.scan_inventory(canonical)
    conn = catalog.open_catalog(root)
    try:
        catalog.sync_inventory(conn, inv)
        media = root / "media" / "youtube" / "AAAAAAAAAAA.mp4"
        media.parent.mkdir(parents=True, exist_ok=True)
        media.write_bytes(b"data")
        conn.execute(
            "UPDATE videos SET status='archived', file_relpath='media/youtube/AAAAAAAAAAA.mp4', "
            "bytes=4, sha256='abc', mime='video/mp4', duration_seconds=600, verified_at=?, "
            "archived_at=? WHERE video_id='AAAAAAAAAAA'",
            (catalog.now_iso(), catalog.now_iso()),
        )
        conn.commit()
        doc = catalog.export_all(conn, root)
        assert list(doc["entries"]) == ["AAAAAAAAAAA"]
        entry = doc["entries"]["AAAAAAAAAAA"]
        assert entry["file"] == "youtube/AAAAAAAAAAA.mp4"
        assert entry["url"] == "/archive/media/youtube/AAAAAAAAAAA.mp4"
        assert (root / "manifest.json").exists()
        assert "youtube AAAAAAAAAAA" in (root / "yt-dlp-archive.txt").read_text()
        # Deleting the file excludes it from the next manifest export.
        media.unlink()
        doc2 = catalog.export_all(conn, root)
        assert doc2["entries"] == {}
    finally:
        conn.close()


def test_root_resolution_and_relocation(canonical: Path, tmp_path: Path, monkeypatch):
    root = tmp_path / "archive-a"
    monkeypatch.delenv("BANI_ARCHIVE_HOME", raising=False)
    assert config.resolve_root(str(root)) == root.resolve()
    monkeypatch.setenv("BANI_ARCHIVE_HOME", str(tmp_path / "archive-b"))
    assert config.resolve_root(None) == (tmp_path / "archive-b").resolve()
    # Relocate: move the archive root and re-point the flag; relative paths stay valid.
    runner.run_sync(root, data_dir=canonical)
    moved = tmp_path / "moved"
    import shutil
    shutil.move(str(root), str(moved))
    conn = catalog.open_catalog(moved)
    try:
        assert conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 5
        doc = catalog.export_manifest(conn, moved)
        assert "schema_version" in doc
    finally:
        conn.close()


def test_cli_accepts_youtube_ids_starting_with_dash(tmp_path: Path, capsys):
    from carnatic.archive import cli

    data = tmp_path / "data"
    data.mkdir()
    vid = "-AAAAAAAAAA"
    (data / "tanpura.json").write_text(
        json.dumps([{"index": 1, "id": vid, "url": f"https://www.youtube.com/watch?v={vid}",
                     "title": "Dash ID tanpura", "duration": 60}])
    )
    root = tmp_path / "archive"
    assert cli.main(["--root", str(root), "sync", "--data-dir", str(data)]) == 0
    capsys.readouterr()
    assert cli.main(["--root", str(root), "show", vid]) == 0
    out = capsys.readouterr().out
    assert vid in out and "Dash ID tanpura" in out
    assert cli.main(["--root", str(root), "refs", "--video-id", vid]) == 0
    assert vid in capsys.readouterr().out
    assert cli.main(["--root", str(root), "retry", "--id", vid]) == 0
    assert "reset 1 video" in capsys.readouterr().out
