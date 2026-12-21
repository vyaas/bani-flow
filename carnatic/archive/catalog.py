"""SQLite operational catalog + derived manifest export (ADR-222 D3)."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from carnatic.archive.config import ensure_layout
from carnatic.archive.inventory import SURFACE_BY_CATEGORY, Inventory

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
  video_id          TEXT PRIMARY KEY,
  provider          TEXT NOT NULL DEFAULT 'youtube',
  canonical_url     TEXT NOT NULL,
  title             TEXT,
  uploader          TEXT,
  duration_seconds  INTEGER,
  upload_date       TEXT,
  status            TEXT NOT NULL DEFAULT 'missing',
  attempts          INTEGER NOT NULL DEFAULT 0,
  last_attempt_at   TEXT,
  next_attempt_at   TEXT,
  last_error_class  TEXT,
  last_error        TEXT,
  file_relpath      TEXT,
  mime              TEXT,
  bytes             INTEGER,
  sha256            TEXT,
  width             INTEGER,
  height            INTEGER,
  container         TEXT,
  selected_format   TEXT,
  metadata_json     TEXT,
  archived_at       TEXT,
  verified_at       TEXT,
  first_seen_at     TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS refs (
  ref_key           TEXT PRIMARY KEY,
  video_id          TEXT NOT NULL REFERENCES videos(video_id) ON DELETE CASCADE,
  surface           TEXT NOT NULL,
  source_path       TEXT NOT NULL,
  entity_id         TEXT,
  parent_entity_id  TEXT,
  label             TEXT,
  kind              TEXT,
  offset_seconds    INTEGER NOT NULL DEFAULT 0,
  end_seconds       INTEGER,
  timestamp         TEXT,
  duration_seconds  INTEGER,
  composition_id    TEXT,
  raga_id           TEXT,
  note              TEXT,
  last_seen_run     INTEGER
);

CREATE INDEX IF NOT EXISTS refs_by_video ON refs(video_id, offset_seconds);
CREATE INDEX IF NOT EXISTS refs_by_entity ON refs(entity_id);

CREATE TABLE IF NOT EXISTS runs (
  run_id            INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at        TEXT NOT NULL,
  ended_at          TEXT,
  mode              TEXT,
  yt_dlp_version    TEXT,
  items_attempted   INTEGER DEFAULT 0,
  items_archived    INTEGER DEFAULT 0,
  items_failed      INTEGER DEFAULT 0,
  bytes_downloaded  INTEGER DEFAULT 0,
  exit_reason       TEXT,
  note              TEXT
);

CREATE TABLE IF NOT EXISTS attempts (
  attempt_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id            INTEGER NOT NULL REFERENCES runs(run_id),
  video_id          TEXT NOT NULL REFERENCES videos(video_id),
  started_at        TEXT NOT NULL,
  ended_at          TEXT,
  outcome           TEXT,
  error_class       TEXT,
  message           TEXT,
  bytes_before      INTEGER,
  bytes_after       INTEGER,
  duration_ms       INTEGER,
  media_relpath     TEXT
);

CREATE INDEX IF NOT EXISTS attempts_by_video ON attempts(video_id, started_at);

CREATE TABLE IF NOT EXISTS state (
  key               TEXT PRIMARY KEY,
  value             TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);
"""


def now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def catalog_path(root: str | Path) -> Path:
    return Path(root) / "catalog.sqlite"


def open_catalog(root: str | Path) -> sqlite3.Connection:
    root = Path(root)
    ensure_layout(root)
    conn = sqlite3.connect(str(catalog_path(root)), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    _init_db(conn)
    return conn


def _init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    if get_state(conn, "schema_version") is None:
        set_state(conn, "schema_version", str(SCHEMA_VERSION))
    conn.commit()


def get_state(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO state(key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, value, now_iso()),
    )


def delete_state(conn: sqlite3.Connection, key: str) -> None:
    conn.execute("DELETE FROM state WHERE key = ?", (key,))


def start_run(conn: sqlite3.Connection, mode: str, yt_dlp_version: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO runs(started_at, mode, yt_dlp_version) VALUES (?, ?, ?)",
        (now_iso(), mode, yt_dlp_version),
    )
    conn.commit()
    return int(cur.lastrowid)


def finish_run(
    conn: sqlite3.Connection,
    run_id: int,
    *,
    attempted: int = 0,
    archived: int = 0,
    failed: int = 0,
    bytes_downloaded: int = 0,
    exit_reason: str | None = None,
    note: str | None = None,
) -> None:
    conn.execute(
        "UPDATE runs SET ended_at=?, items_attempted=?, items_archived=?, items_failed=?, "
        "bytes_downloaded=?, exit_reason=?, note=? WHERE run_id=?",
        (
            now_iso(),
            attempted,
            archived,
            failed,
            bytes_downloaded,
            exit_reason,
            note,
            run_id,
        ),
    )
    conn.commit()


def sync_inventory(conn: sqlite3.Connection, inv: Inventory) -> dict[str, Any]:
    """Rebuild targets/refs from the inventory. Idempotent; returns stats."""
    run_id = start_run(conn, "sync")
    now = now_iso()
    new_ids: list[str] = []
    updated = 0
    try:
        for vid, target in sorted(inv.targets.items()):
            row = conn.execute("SELECT * FROM videos WHERE video_id = ?", (vid,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO videos(video_id, provider, canonical_url, title, uploader, "
                    "duration_seconds, upload_date, status, first_seen_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'missing', ?, ?)",
                    (
                        vid,
                        target.get("provider") or "youtube",
                        target.get("canonical_url"),
                        target.get("title"),
                        target.get("uploader"),
                        target.get("duration_seconds"),
                        target.get("upload_date"),
                        now,
                        now,
                    ),
                )
                new_ids.append(vid)
            else:
                fields: dict[str, Any] = {}
                for key in ("title", "uploader", "duration_seconds", "upload_date"):
                    val = target.get(key)
                    if val is not None and row[key] is None:
                        fields[key] = val
                if fields:
                    fields["updated_at"] = now
                    sets = ", ".join(f"{k} = ?" for k in fields)
                    conn.execute(
                        f"UPDATE videos SET {sets} WHERE video_id = ?",
                        (*fields.values(), vid),
                    )
                    updated += 1
        # refs is fully rebuilt every sync
        conn.execute("DELETE FROM refs")
        for ref in inv.refs:
            conn.execute(
                "INSERT INTO refs(ref_key, video_id, surface, source_path, entity_id, "
                "parent_entity_id, label, kind, offset_seconds, end_seconds, timestamp, "
                "duration_seconds, composition_id, raga_id, note, last_seen_run) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ref["ref_key"],
                    ref["video_id"],
                    ref["surface"],
                    ref["source_path"],
                    ref.get("entity_id"),
                    ref.get("parent_entity_id"),
                    ref.get("label"),
                    ref.get("kind"),
                    ref.get("offset_seconds") or 0,
                    ref.get("end_seconds"),
                    ref.get("timestamp"),
                    ref.get("duration_seconds"),
                    ref.get("composition_id"),
                    ref.get("raga_id"),
                    ref.get("note"),
                    run_id,
                ),
            )
        # Zero-ref rows become unreferenced (file retained; never auto-deleted).
        conn.execute(
            "UPDATE videos SET status = 'unreferenced', updated_at = ? "
            "WHERE status != 'unreferenced' "
            "AND NOT EXISTS (SELECT 1 FROM refs r WHERE r.video_id = videos.video_id)",
            (now,),
        )
        # Rows that regained a ref leave unreferenced.
        conn.execute(
            "UPDATE videos SET status = CASE "
            "  WHEN file_relpath IS NOT NULL AND verified_at IS NOT NULL THEN 'archived' "
            "  ELSE 'missing' END, updated_at = ? "
            "WHERE status = 'unreferenced' "
            "AND EXISTS (SELECT 1 FROM refs r WHERE r.video_id = videos.video_id)",
            (now,),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        finish_run(conn, run_id, exit_reason="error", note="sync failed")
        raise
    stats = {
        "run_id": run_id,
        "targets": len(inv.targets),
        "refs": len(inv.refs),
        "new_ids": new_ids,
        "updated": updated,
        "diagnostics": list(inv.diagnostics),
        "warnings": list(inv.warnings),
        "out_of_scope": len(inv.out_of_scope),
    }
    finish_run(
        conn,
        run_id,
        attempted=len(inv.targets),
        exit_reason="completed",
        note=f"targets={len(inv.targets)} refs={len(inv.refs)} new={len(new_ids)}",
    )
    return stats


def video_row(conn: sqlite3.Connection, video_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM videos WHERE video_id = ?", (video_id,)).fetchone()


def refs_for_video(conn: sqlite3.Connection, video_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM refs WHERE video_id = ? ORDER BY offset_seconds, surface, ref_key",
        (video_id,),
    ).fetchall()


def refs_for_entity(conn: sqlite3.Connection, entity_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM refs WHERE entity_id = ? ORDER BY offset_seconds, video_id, surface",
        (entity_id,),
    ).fetchall()


def _category_surfaces(categories: Iterable[str]) -> tuple[str, ...]:
    surfaces: list[str] = []
    for c in categories:
        surfaces.extend(SURFACE_BY_CATEGORY.get(c, (c,)))
    return tuple(surfaces)


def eligible_videos(
    conn: sqlite3.Connection,
    *,
    now: str | None = None,
    categories: Iterable[str] | None = None,
    limit: int | None = None,
    video_id: str | None = None,
) -> list[sqlite3.Row]:
    """Missing-only eligibility (ADR-222 D4 / supporting doc 02 §2.1)."""
    now = now or now_iso()
    params: list[Any] = [now]
    where = [
        "EXISTS (SELECT 1 FROM refs r WHERE r.video_id = videos.video_id)",
        "(status IN ('missing', 'ready', 'retry_wait', 'quarantined') "
        " OR (status = 'unreferenced' AND file_relpath IS NULL))",
        "(next_attempt_at IS NULL OR next_attempt_at <= ?)",
    ]
    if video_id:
        where.append("video_id = ?")
        params.append(video_id)
    if categories:
        surfaces = _category_surfaces(categories)
        if surfaces:
            placeholders = ",".join("?" for _ in surfaces)
            where.append(
                "EXISTS (SELECT 1 FROM refs r WHERE r.video_id = videos.video_id "
                f"AND r.surface IN ({placeholders}))"
            )
            params.extend(surfaces)
    sql = "SELECT * FROM videos WHERE " + " AND ".join(where) + " ORDER BY video_id"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    # Reorder params so the `now` placeholder matches its original position.
    sql = sql.replace(
        "(next_attempt_at IS NULL OR next_attempt_at <= ?)",
        "(next_attempt_at IS NULL OR next_attempt_at <= ?)",
    )
    return conn.execute(sql, params).fetchall()


def status_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    by_status: dict[str, int] = {}
    for row in conn.execute("SELECT status, COUNT(*) AS n FROM videos GROUP BY status"):
        by_status[row["status"]] = row["n"]
    surfaces: dict[str, int] = {}
    for row in conn.execute(
        "SELECT surface, COUNT(*) AS refs, COUNT(DISTINCT video_id) AS videos "
        "FROM refs GROUP BY surface ORDER BY surface"
    ):
        surfaces[row["surface"]] = row["refs"]
    archived = conn.execute(
        "SELECT COALESCE(SUM(bytes), 0) AS total, COUNT(*) AS n FROM videos "
        "WHERE status = 'archived'"
    ).fetchone()
    last_run = conn.execute(
        "SELECT run_id, mode, started_at, ended_at, exit_reason, items_archived, items_failed, "
        "bytes_downloaded FROM runs ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    next_retry = conn.execute(
        "SELECT MIN(next_attempt_at) AS nxt FROM videos "
        "WHERE status = 'retry_wait' AND next_attempt_at IS NOT NULL"
    ).fetchone()
    return {
        "by_status": by_status,
        "by_surface": surfaces,
        "archived_count": archived["n"],
        "archived_bytes": archived["total"],
        "cooldown_until": get_state(conn, "cooldown_until"),
        "cooldown_level": int(get_state(conn, "cooldown_level", "0") or 0),
        "last_run": dict(last_run) if last_run else None,
        "next_retry_at": next_retry["nxt"] if next_retry else None,
    }


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def export_manifest(conn: sqlite3.Connection, root: str | Path) -> dict[str, Any]:
    """Write manifest.json atomically from verified archived rows only."""
    root = Path(root)
    generated_at = now_iso()
    entries: dict[str, dict] = {}
    rows = conn.execute(
        "SELECT * FROM videos WHERE status = 'archived' AND verified_at IS NOT NULL "
        "AND file_relpath IS NOT NULL ORDER BY video_id"
    ).fetchall()
    for row in rows:
        rel = row["file_relpath"] or ""
        full = root / rel
        if not full.exists():
            continue
        manifest_file = rel[len("media/"):] if rel.startswith("media/") else rel
        entries[row["video_id"]] = {
            "provider": row["provider"] or "youtube",
            "file": manifest_file,
            "url": "/archive/media/" + manifest_file,
            "mime": row["mime"] or "application/octet-stream",
            "bytes": row["bytes"],
            "duration_seconds": row["duration_seconds"],
            "sha256": row["sha256"],
            "archived_at": row["archived_at"],
            "verified_at": row["verified_at"],
        }
    doc = {
        "schema_version": 1,
        "generated_at": generated_at,
        "media_root": "media",
        "entries": entries,
    }
    _atomic_write(root / "manifest.json", json.dumps(doc, indent=2, sort_keys=True) + "\n")
    return doc


def export_ytdlp_archive(conn: sqlite3.Connection, root: str | Path) -> Path:
    """Derived interop file; never read as authority (ADR-222 D4)."""
    root = Path(root)
    rows = conn.execute(
        "SELECT video_id FROM videos WHERE status = 'archived' ORDER BY video_id"
    ).fetchall()
    text = "".join(f"youtube {r['video_id']}\n" for r in rows)
    path = root / "yt-dlp-archive.txt"
    _atomic_write(path, text)
    return path


def export_all(conn: sqlite3.Connection, root: str | Path) -> dict[str, Any]:
    doc = export_manifest(conn, root)
    export_ytdlp_archive(conn, root)
    return doc
