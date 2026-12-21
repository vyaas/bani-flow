"""Inventory: canonical data JSON -> archive targets + timestamped references.

ADR-222 D2 / supporting doc 01. Reads canonical files only, never graph.json.
Uses `parse_media_url()` as the single URL parser so identity matches the player.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from carnatic.render.media_providers import parse_media_url

CANONICAL_URL = "https://www.youtube.com/watch?v={vid}"

SURFACE_BY_CATEGORY = {
    "recording": ("recording.performance",),
    "recital": ("recital.track",),
    "lecdem": ("lecdem", "lecdem.segment"),
    "tanpura": ("tanpura",),
    "playlist": ("playlist.item",),
}

_YT_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
_YT_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/[^\s\"'<>\\]+"
)


def _ref_key(*parts: Any) -> str:
    raw = "|".join("" if p is None else str(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _parse_timestamp(value: Any) -> int:
    """Parse HH:MM:SS / MM:SS / bare seconds to whole seconds (0 on failure)."""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    parts = text.split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return 0
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return 0


def _valid_youtube_id(ref: dict | None) -> str | None:
    if not ref or ref.get("provider") != "youtube":
        return None
    pid = ref.get("provider_id") or ""
    return pid if _YT_ID_RE.fullmatch(pid) else None


class Inventory:
    def __init__(self, data_dir: Path, check_all: bool = False):
        self.data_dir = Path(data_dir)
        self.check_all = check_all
        self.targets: dict[str, dict] = {}
        self.refs: list[dict] = []
        self.diagnostics: list[str] = []
        self.warnings: list[str] = []
        self.out_of_scope: list[dict] = []

    # -- target helpers -------------------------------------------------------
    def _target(self, vid: str, **fields: Any) -> dict:
        t = self.targets.get(vid)
        if t is None:
            t = {
                "video_id": vid,
                "provider": "youtube",
                "canonical_url": CANONICAL_URL.format(vid=vid),
                "title": None,
                "uploader": None,
                "duration_seconds": None,
                "upload_date": None,
                "metadata_json": None,
            }
            self.targets[vid] = t
        for k, v in fields.items():
            if v is not None and (t.get(k) is None or k in ("title", "duration_seconds")):
                t[k] = v
        return t

    def _add_ref(
        self,
        video_id: str,
        surface: str,
        source_path: str,
        entity_id: str | None,
        offset_seconds: int = 0,
        *,
        parent_entity_id: str | None = None,
        label: str | None = None,
        kind: str | None = None,
        end_seconds: int | None = None,
        timestamp: str | None = None,
        duration_seconds: int | None = None,
        composition_id: str | None = None,
        raga_id: str | None = None,
        note: str | None = None,
        key_extra: Any = None,
    ) -> None:
        ref_key = _ref_key(surface, source_path, entity_id, parent_entity_id, key_extra)
        self.refs.append(
            {
                "ref_key": ref_key,
                "video_id": video_id,
                "surface": surface,
                "source_path": source_path,
                "entity_id": entity_id,
                "parent_entity_id": parent_entity_id,
                "label": label,
                "kind": kind,
                "offset_seconds": int(offset_seconds or 0),
                "end_seconds": end_seconds,
                "timestamp": timestamp,
                "duration_seconds": duration_seconds,
                "composition_id": composition_id,
                "raga_id": raga_id,
                "note": note,
            }
        )

    def _handle_url(self, url: str, context: str) -> tuple[str | None, dict | None]:
        """Return (video_id, ref) or record a diagnostic / out-of-scope entry."""
        ref = parse_media_url(url)
        if ref is None:
            if "youtu" in (url or "").lower():
                self.diagnostics.append(
                    f"dirty_reference: malformed YouTube URL in {context}: {url!r}"
                )
            return None, None
        if ref.get("provider") != "youtube":
            self.out_of_scope.append(
                {
                    "provider": ref.get("provider"),
                    "provider_id": ref.get("provider_id"),
                    "url": url,
                    "context": context,
                }
            )
            return None, ref
        vid = _valid_youtube_id(ref)
        if not vid:
            self.diagnostics.append(
                f"dirty_reference: YouTube URL has no valid 11-char ID in {context}: {url!r}"
            )
            return None, None
        return vid, ref

    # -- adapters -------------------------------------------------------------
    def scan_recordings(self) -> None:
        rec_dir = self.data_dir / "recordings"
        if not rec_dir.is_dir():
            return
        for path in sorted(rec_dir.glob("*.json")):
            rel = path.relative_to(self.data_dir).as_posix()
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                self.diagnostics.append(f"unreadable recording file {rel}: {exc}")
                continue
            if not isinstance(d, dict):
                continue
            vid = d.get("video_id")
            url = d.get("url")
            ref = None
            if vid:
                if not _YT_ID_RE.fullmatch(str(vid)):
                    self.diagnostics.append(
                        f"dirty_reference: invalid video_id in {rel}: {vid!r}"
                    )
                    vid = None
            if not vid and url:
                vid, ref = self._handle_url(url, rel)
            if not vid:
                continue
            upload_date = None
            if d.get("date"):
                upload_date = str(d["date"]).replace("-", "")
            self._target(
                vid,
                title=d.get("title") or d.get("short_title"),
                upload_date=upload_date,
            )
            rid = d.get("id") or path.stem
            for session in d.get("sessions") or []:
                if not isinstance(session, dict):
                    continue
                perfs = [p for p in (session.get("performances") or []) if isinstance(p, dict)]
                offsets: list[int] = []
                for p in perfs:
                    raw = p.get("offset_seconds")
                    offsets.append(int(raw) if isinstance(raw, (int, float)) else _parse_timestamp(p.get("timestamp")))
                for i, p in enumerate(perfs):
                    offset = offsets[i]
                    dur = p.get("duration_seconds")
                    end = p.get("end_seconds")
                    if end is None:
                        if isinstance(dur, (int, float)):
                            end = offset + int(dur)
                        elif i + 1 < len(offsets) and offsets[i + 1] > offset:
                            end = offsets[i + 1]
                    sys_idx = session.get("session_index", 0)
                    p_idx = p.get("performance_index", i)
                    self._add_ref(
                        vid,
                        "recording.performance",
                        rel,
                        rid,
                        offset,
                        label=p.get("display_title") or p.get("type"),
                        kind=p.get("type"),
                        end_seconds=int(end) if end is not None else None,
                        timestamp=p.get("timestamp"),
                        duration_seconds=int(dur) if isinstance(dur, (int, float)) else None,
                        composition_id=p.get("composition_id"),
                        raga_id=p.get("raga_id"),
                        note=p.get("notes"),
                        key_extra=f"s{sys_idx}:p{p_idx}",
                    )

    def scan_musicians(self) -> None:
        mus_dir = self.data_dir / "musicians"
        if not mus_dir.is_dir():
            return
        for path in sorted(mus_dir.glob("*.json")):
            rel = path.relative_to(self.data_dir).as_posix()
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                self.diagnostics.append(f"unreadable musician file {rel}: {exc}")
                continue
            if not isinstance(d, dict):
                continue
            mid = d.get("id") or path.stem
            for i, entry in enumerate(d.get("youtube") or []):
                if not isinstance(entry, dict):
                    continue
                url = entry.get("url") or ""
                vid, ref = self._handle_url(url, f"{rel} youtube[{i}]")
                if not vid:
                    continue
                self._target(vid)
                start = int((ref or {}).get("start") or 0)
                is_lecdem = entry.get("kind") == "lecdem"
                subjects = entry.get("subjects") or {}
                segments = entry.get("segments") or []
                if is_lecdem:
                    self._add_ref(
                        vid,
                        "lecdem",
                        rel,
                        mid,
                        start,
                        label=entry.get("label"),
                        kind="lecdem",
                        composition_id=entry.get("composition_id"),
                        raga_id=entry.get("raga_id"),
                        note=entry.get("version"),
                        key_extra=f"yt{i}",
                    )
                    for j, seg in enumerate(segments):
                        if not isinstance(seg, dict):
                            continue
                        seg_off = seg.get("offset_seconds")
                        offset = (
                            int(seg_off)
                            if isinstance(seg_off, (int, float))
                            else _parse_timestamp(seg.get("timestamp"))
                        )
                        seg_labels = seg.get("raga_id") or seg.get("composition_id")
                        label = (
                            seg.get("display_title")
                            or seg_labels
                            or (seg.get("notes") if seg.get("notes") else entry.get("label"))
                        )
                        self._add_ref(
                            vid,
                            "lecdem.segment",
                            rel,
                            mid,
                            offset,
                            parent_entity_id=mid,
                            label=label,
                            kind=seg.get("kind") or "lecdem",
                            timestamp=seg.get("timestamp"),
                            composition_id=seg.get("composition_id"),
                            raga_id=seg.get("raga_id"),
                            note=seg.get("notes"),
                            key_extra=f"yt{i}:seg{seg.get('segment_index', j)}",
                        )
                else:
                    subjects_ragas = subjects.get("raga_ids") or []
                    subjects_comps = subjects.get("composition_ids") or []
                    self._add_ref(
                        vid,
                        "recital.track",
                        rel,
                        mid,
                        start,
                        label=entry.get("label"),
                        kind="recital",
                        composition_id=entry.get("composition_id")
                        or (subjects_comps[0] if subjects_comps else None),
                        raga_id=entry.get("raga_id") or (subjects_ragas[0] if subjects_ragas else None),
                        note=entry.get("version"),
                        key_extra=f"yt{i}",
                    )

    def scan_tanpura(self) -> None:
        path = self.data_dir / "tanpura.json"
        if not path.exists():
            return
        rel = path.relative_to(self.data_dir).as_posix()
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self.diagnostics.append(f"unreadable tanpura file {rel}: {exc}")
            return
        if not isinstance(rows, list):
            return
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            vid = row.get("id")
            ref = None
            if vid and not _YT_ID_RE.fullmatch(str(vid)):
                self.diagnostics.append(f"dirty_reference: invalid tanpura id in {rel}: {vid!r}")
                vid = None
            if not vid and row.get("url"):
                vid, ref = self._handle_url(row["url"], f"{rel}[{i}]")
            if not vid:
                continue
            self._target(
                vid,
                title=row.get("title"),
                uploader=row.get("uploader"),
                duration_seconds=row.get("duration"),
                upload_date=row.get("upload_date"),
            )
            duration = row.get("duration")
            self._add_ref(
                vid,
                "tanpura",
                rel,
                vid,
                0,
                label=row.get("title") or (f"Tanpura {row.get('note')}" if row.get("note") else None),
                kind="tanpura",
                duration_seconds=int(duration) if isinstance(duration, (int, float)) else None,
                note=row.get("note"),
                key_extra=f"tanpura{i}",
            )

    def scan_playlists(self) -> None:
        pl_dir = self.data_dir / "playlists"
        if not pl_dir.is_dir():
            return
        for path in sorted(pl_dir.glob("*.json")):
            rel = path.relative_to(self.data_dir).as_posix()
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                self.diagnostics.append(f"unreadable playlist file {rel}: {exc}")
                continue
            if not isinstance(d, dict):
                continue
            pl_id = d.get("id") or path.stem
            for i, item in enumerate(d.get("items") or []):
                if not isinstance(item, dict):
                    continue
                vid = None
                media_key = item.get("media_key")
                if isinstance(media_key, str) and media_key.startswith("youtube:"):
                    cand = media_key.split(":", 1)[1]
                    if _YT_ID_RE.fullmatch(cand):
                        vid = cand
                    else:
                        self.diagnostics.append(
                            f"dirty_reference: invalid YouTube media_key in {rel} item {i}: {media_key!r}"
                        )
                if not vid:
                    media = item.get("media")
                    if isinstance(media, dict):
                        url = media.get("url") or ""
                        vid, _ = self._handle_url(url, f"{rel} items[{i}]")
                    elif isinstance(media, str):
                        vid, _ = self._handle_url(media, f"{rel} items[{i}]")
                if not vid:
                    if media_key and not str(media_key).startswith("youtube:"):
                        self.out_of_scope.append(
                            {"media_key": media_key, "context": f"{rel} items[{i}]"}
                        )
                    continue
                self._target(vid)
                self._add_ref(
                    vid,
                    "playlist.item",
                    rel,
                    pl_id,
                    item.get("start_seconds") or 0,
                    label=item.get("note") or d.get("title"),
                    kind="playlist",
                    composition_id=item.get("composition_id"),
                    raga_id=item.get("raga_id"),
                    note=item.get("note"),
                    key_extra=f"item{i}",
                )

    def scan_unmodelled(self) -> None:
        """--check-all: warn about any canonical YouTube URL not modelled above."""
        known = set(self.targets)
        known_urls: set[str] = set()
        exclude_names = {"graph.json"}
        for path in sorted(self.data_dir.rglob("*.json")):
            rel_parts = path.relative_to(self.data_dir).parts
            if "cache" in rel_parts or path.name in exclude_names or path.suffix == ".bak":
                continue
            try:
                raw = path.read_text(encoding="utf-8")
            except OSError:
                continue
            for match in _YT_URL_RE.findall(raw):
                url = match.rstrip("),.;")
                ref = parse_media_url(url)
                vid = _valid_youtube_id(ref)
                if vid and vid not in known:
                    self.warnings.append(
                        f"unmodelled YouTube URL in {path.relative_to(self.data_dir).as_posix()}: {url}"
                    )
                elif not vid:
                    self.diagnostics.append(
                        f"dirty_reference: malformed YouTube URL in "
                        f"{path.relative_to(self.data_dir).as_posix()}: {url!r}"
                    )
                else:
                    known_urls.add(vid)

    def scan(self) -> "Inventory":
        self.scan_recordings()
        self.scan_musicians()
        self.scan_tanpura()
        self.scan_playlists()
        if self.check_all:
            self.scan_unmodelled()
        return self


def scan_inventory(data_dir: str | Path, check_all: bool = False) -> Inventory:
    return Inventory(Path(data_dir), check_all=check_all).scan()


def surface_counts(inv: Inventory) -> dict[str, int]:
    """Unique target counts by primary category (for status/diagnostics)."""
    by_video: dict[str, set[str]] = {}
    cat_for_surface = {
        "recording.performance": "recording",
        "recital.track": "recital",
        "lecdem": "lecdem",
        "lecdem.segment": "lecdem",
        "tanpura": "tanpura",
        "playlist.item": "playlist",
    }
    for r in inv.refs:
        cat = cat_for_surface.get(r["surface"], r["surface"])
        by_video.setdefault(r["video_id"], set()).add(cat)
    counts: dict[str, int] = {}
    for cats in by_video.values():
        for c in cats:
            counts[c] = counts.get(c, 0) + 1
    return counts
