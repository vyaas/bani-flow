#!/usr/bin/env python3
"""
writer.py — Atomic write operations for musicians/ and compositions.json (ADR-015).

CarnaticWriter provides stateless write methods. Each method:
  1. Reads the source file(s).
  2. Validates inputs against current state (reading source files directly —
     never graph.json, which is a derived artefact; see ADR-016).
  3. Applies the transformation.
  4. Writes atomically (temp file + os.replace).
  5. Returns a WriteResult(ok, skipped, message, log_prefix).

No method mutates instance state. All methods are safe to call sequentially;
each call holds the file for the duration of its read-transform-write cycle only.

Musicians storage — two modes (auto-detected by musicians_path argument):
  • Directory mode (preferred): musicians_path is carnatic/data/musicians/
      - Each node lives in musicians/{id}.json (bare object, no wrapper)
      - Edges live in musicians/_edges.json (bare array)
  • Legacy mode (fallback): musicians_path is carnatic/data/musicians.json
      - Single monolithic file with {"nodes": [...], "edges": [...]}

Usage (as a library):
    from pathlib import Path
    from carnatic.writer import CarnaticWriter

    w = CarnaticWriter()
    result = w.add_musician(
        Path("carnatic/data/musicians"),   # directory mode
        id="abhishek_raghuram",
        label="Abhishek Raghuram",
        era="contemporary",
        instrument="vocal",
        source_url="https://en.wikipedia.org/wiki/Abhishek_Raghuram",
        source_label="Wikipedia",
        source_type="wikipedia",
        born=1984,
    )
    print(result.message)
"""

from __future__ import annotations

import difflib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .render.roles import VALID_ROLES
from .render.youtube_kinds import VALID_YOUTUBE_KINDS


# ── path bootstrap (for direct script invocation) ──────────────────────────────
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent.parent))


# ── constants ──────────────────────────────────────────────────────────────────

VALID_ERAS = {
    "trinity",
    "bridge",
    "golden_age",
    "disseminator",
    "living_pillars",
    "contemporary",
}

# ADR-114: expanded instrument vocabulary (Carnatic + Hindustani)
VALID_INSTRUMENTS = {
    # Carnatic instruments (pre-existing)
    "vocal", "veena", "violin", "flute", "mridangam",
    "bharatanatyam", "ghatam", "khanjira", "gottuvadyam", "other",
    # Hindustani instruments (new in ADR-114)
    "sitar", "sarod", "bansuri", "tabla", "sarangi", "surbahar",
}

# ADR-114: musician tradition values
VALID_TRADITIONS = {"carnatic", "hindustani"}


def _clean_aliases(value: Any) -> list[str] | None:
    """Normalise an aliases value to a de-duplicated list of non-empty strings.

    Accepts a list or a comma-separated string. Returns None on an invalid type.
    """
    if value is None:
        return []
    if isinstance(value, str):
        raw = [v.strip() for v in value.split(",")]
    elif isinstance(value, list):
        raw = [str(v).strip() for v in value]
    else:
        return None
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not item:
            continue
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out

PATCHABLE_MUSICIAN_FIELDS = {"label", "aliases", "born", "died", "era", "instrument", "bani", "traditions", "sources"}
PATCHABLE_EDGE_FIELDS = {"confidence", "source_url", "note"}
PATCHABLE_RAGA_FIELDS = {"name", "aliases", "parent_raga", "melakarta", "is_melakarta", "cakra", "notes", "katapayadi", "sources"}
PATCHABLE_COMPOSITION_FIELDS = {"title", "aliases", "tala", "language", "notes", "composer_id", "raga_id", "sources"}


PATCHABLE_YOUTUBE_ENTRY_FIELDS = {"label", "year"}

# ADR-101: patchable fields for lecdem segments and recording performances.
# ADR-156: `subject` — per-segment free-text topic ("Gamaka in Kalyani"), distinct
# from the entry-level `subjects` aggregate dict (ADR-078). `duration_seconds` is the
# span end (end = offset_seconds + duration_seconds); there is no separate `end` field.
PATCHABLE_SEGMENT_FIELDS = {
    "composition_id", "raga_id", "tala", "composer_id", "display_title",
    "notes", "kind", "performer_ids", "duration_seconds", "subject",
}
PATCHABLE_RECORDING_PERFORMANCE_FIELDS = {
    "composition_id", "raga_id", "tala", "composer_id", "display_title", "notes",
    "kind", "subject",   # ADR-156: parity with lecdem segments
}

# ADR-143 §2 / §6: scalar top-level fields on a recording file that the
# chip-as-object Edit form may patch. Pinned against the current schema
# (carnatic/data/recordings/*.json). Additive: appending a new scalar to the
# schema only requires extending this set — no further ADR is needed
# (ADR-143 §3, last paragraph).
PATCHABLE_RECORDING_FIELDS = {
    "title",
    "short_title",
    "date",           # ISO 8601 date string (ADR-143's "year" analogue)
    "venue",
    "occasion",       # ADR-143's "notes_summary" analogue
    "url",            # top-level YouTube URL
}
# ADR-163: user-authored playlists (first non-sourced entity; no source gate).
PATCHABLE_PLAYLIST_FIELDS = {"title", "description", "sources"}


# ── WriteResult ────────────────────────────────────────────────────────────────

@dataclass
class WriteResult:
    """
    Result of a CarnaticWriter operation.

    ok:         True = file was written (new data added or field patched).
    skipped:    True = duplicate detected; no write performed (not an error).
    message:    Human-readable output line (printed by write_cli.py).
    log_prefix: e.g. "[NODE+]", "[EDGE-]", "SKIP (duplicate)", "ERROR".
    """
    ok:         bool
    skipped:    bool
    message:    str
    log_prefix: str

    @property
    def exit_ok(self) -> bool:
        """True if the caller should exit 0 (written or skipped duplicate)."""
        return self.ok or self.skipped


def _ok(prefix: str, msg: str) -> WriteResult:
    return WriteResult(ok=True, skipped=False, message=f"{prefix}  {msg}", log_prefix=prefix)


def _skip(msg: str) -> WriteResult:
    return WriteResult(ok=False, skipped=True,
                       message=f"SKIP (duplicate)  {msg}", log_prefix="SKIP (duplicate)")


def _err(msg: str) -> WriteResult:
    return WriteResult(ok=False, skipped=False,
                       message=f"ERROR  {msg}", log_prefix="ERROR")


# ── atomic write helper ────────────────────────────────────────────────────────

def _atomic_write(path: Path, data: dict | list) -> None:
    """Write JSON atomically: temp file in same directory, then os.replace."""
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    dir_ = path.parent
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=dir_,
        suffix=".tmp", delete=False
    ) as f:
        f.write(text)
        tmp = Path(f.name)
    os.replace(tmp, path)  # atomic on POSIX; near-atomic on Windows


# ── YouTube video ID extractor ─────────────────────────────────────────────────

def _yt_video_id(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|embed/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else None


def _offset_to_timestamp(offset_seconds: int) -> str:
    """Convert integer offset_seconds to HH:MM:SS (or MM:SS when < 1 hour)."""
    h = offset_seconds // 3600
    m = (offset_seconds % 3600) // 60
    s = offset_seconds % 60
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _validate_segment_dict(
    seg: dict,
    *,
    known_raga_ids: set[str],
    known_comp_ids: set[str],
    known_musician_ids: set[str],
    prev_offset: int | None = None,
) -> str | None:
    """Validate a segment/performance dict. Return an error string or None if valid."""
    if "offset_seconds" not in seg:
        return "segment missing required field: offset_seconds"
    try:
        offset = int(seg["offset_seconds"])
    except (TypeError, ValueError):
        return f"offset_seconds must be an integer, got {seg['offset_seconds']!r}"
    if offset < 0:
        return f"offset_seconds must be ≥ 0, got {offset}"
    if prev_offset is not None and offset < prev_offset:
        return (
            f"offset_seconds {offset} is before the previous segment's offset "
            f"{prev_offset}; segments must be monotonically non-decreasing"
        )

    # At least one meaningful field required
    if not any(seg.get(f) for f in ("composition_id", "raga_id", "kind", "notes", "display_title")):
        return (
            "segment must have at least one of: "
            "composition_id, raga_id, kind, notes, display_title"
        )

    if seg.get("composition_id") is not None:
        if seg["composition_id"] not in known_comp_ids:
            return f"composition_id \"{seg['composition_id']}\" does not exist in compositions[]"

    if seg.get("raga_id") is not None:
        if seg["raga_id"] not in known_raga_ids:
            return f"raga_id \"{seg['raga_id']}\" does not exist in ragas[]"

    if seg.get("performer_ids"):
        for mid in seg["performer_ids"]:
            if known_musician_ids and mid not in known_musician_ids:
                return f"performer_id \"{mid}\" does not exist in nodes[]"

    # ADR-156: `subject` is free text — only type-checked (no closed vocabulary).
    if seg.get("subject") is not None and not isinstance(seg["subject"], str):
        return f"subject must be a string, got {type(seg['subject']).__name__}"

    return None



def _is_dir_mode(musicians_path: Path) -> bool:
    """Return True if musicians_path is a directory (split-file mode)."""
    return musicians_path.is_dir()


def _node_file(musicians_dir: Path, node_id: str) -> Path:
    """Return the path for a single musician node file."""
    return musicians_dir / f"{node_id}.json"


def _edges_file(musicians_dir: Path) -> Path:
    """Return the path for the edges file."""
    return musicians_dir / "_edges.json"


def _load_all_nodes(musicians_path: Path) -> list[dict]:
    """
    Load all musician nodes from either directory mode or legacy monolithic file.
    Returns a flat list of node dicts.
    """
    if _is_dir_mode(musicians_path):
        nodes = []
        for f in sorted(musicians_path.glob("*.json")):
            if not f.name.startswith("_"):
                nodes.append(json.loads(f.read_text(encoding="utf-8")))
        return nodes
    data = json.loads(musicians_path.read_text(encoding="utf-8"))
    return data.get("nodes", [])


def _load_edges(musicians_path: Path) -> list[dict]:
    """
    Load all edges from either directory mode or legacy monolithic file.
    Returns a flat list of edge dicts.
    """
    if _is_dir_mode(musicians_path):
        ef = _edges_file(musicians_path)
        if ef.exists():
            return json.loads(ef.read_text(encoding="utf-8"))
        return []
    data = json.loads(musicians_path.read_text(encoding="utf-8"))
    return data.get("edges", [])


def _write_node(musicians_path: Path, node: dict) -> None:
    """
    Write a single musician node.
    Directory mode: writes musicians/{id}.json.
    Legacy mode: rewrites the entire monolithic file.
    """
    if _is_dir_mode(musicians_path):
        _atomic_write(_node_file(musicians_path, node["id"]), node)
    else:
        data = json.loads(musicians_path.read_text(encoding="utf-8"))
        nodes: list[dict] = data.get("nodes", [])
        for i, n in enumerate(nodes):
            if n["id"] == node["id"]:
                nodes[i] = node
                break
        else:
            nodes.append(node)
        data["nodes"] = nodes
        _atomic_write(musicians_path, data)


def _append_node(musicians_path: Path, node: dict) -> None:
    """
    Append a new musician node.
    Directory mode: writes musicians/{id}.json (new file).
    Legacy mode: rewrites the entire monolithic file.
    """
    if _is_dir_mode(musicians_path):
        _atomic_write(_node_file(musicians_path, node["id"]), node)
    else:
        data = json.loads(musicians_path.read_text(encoding="utf-8"))
        nodes: list[dict] = data.get("nodes", [])
        nodes.append(node)
        data["nodes"] = nodes
        _atomic_write(musicians_path, data)


def _write_edges(musicians_path: Path, edges: list[dict]) -> None:
    """
    Write the full edges list.
    Directory mode: writes musicians/_edges.json.
    Legacy mode: rewrites the entire monolithic file.
    """
    if _is_dir_mode(musicians_path):
        _atomic_write(_edges_file(musicians_path), edges)
    else:
        data = json.loads(musicians_path.read_text(encoding="utf-8"))
        data["edges"] = edges
        _atomic_write(musicians_path, data)


# ── compositions storage helpers ──────────────────────────────────────────────

def _is_compositions_dir_mode(compositions_path: Path) -> bool:
    """Return True if compositions_path is a directory (split-file mode)."""
    return compositions_path.is_dir()


def _is_ragas_dir_mode(ragas_path: Path) -> bool:
    """Return True if ragas_path is a directory (split-file mode)."""
    return ragas_path.is_dir()


def _raga_file(ragas_dir: Path, raga_id: str) -> Path:
    return ragas_dir / f"{raga_id}.json"


def _composition_file(compositions_dir: Path, comp_id: str) -> Path:
    return compositions_dir / f"{comp_id}.json"


def _load_all_ragas(compositions_path: Path, ragas_path: Path | None = None) -> list[dict]:
    """
    Load all ragas from either:
      - ragas_path directory (one .json per raga), or
      - compositions_path directory (legacy: ragas were in compositions.json), or
      - monolithic compositions.json file.
    """
    # Prefer explicit ragas_path if it's a directory
    _rp = ragas_path or (compositions_path.parent / "ragas")
    if _rp.is_dir():
        ragas = []
        for f in sorted(_rp.glob("*.json")):
            if not f.name.startswith("_"):
                ragas.append(json.loads(f.read_text(encoding="utf-8")))
        return ragas
    # Legacy: monolithic compositions.json
    if compositions_path.is_file() and compositions_path.exists():
        data = json.loads(compositions_path.read_text(encoding="utf-8"))
        return data.get("ragas", [])
    return []


def _load_all_compositions(compositions_path: Path) -> list[dict]:
    """
    Load all compositions from either:
      - compositions_path directory (one .json per composition), or
      - monolithic compositions.json file.
    """
    if _is_compositions_dir_mode(compositions_path):
        comps = []
        for f in sorted(compositions_path.glob("*.json")):
            if not f.name.startswith("_"):
                comps.append(json.loads(f.read_text(encoding="utf-8")))
        return comps
    if compositions_path.exists():
        data = json.loads(compositions_path.read_text(encoding="utf-8"))
        return data.get("compositions", [])
    return []


def _write_raga(compositions_path: Path, raga: dict, ragas_path: Path | None = None) -> None:
    """
    Write a single raga.
    Dir mode: writes ragas/{id}.json.
    Legacy mode: rewrites the entire monolithic compositions.json.
    """
    _rp = ragas_path or (compositions_path.parent / "ragas")
    if _rp.is_dir():
        _atomic_write(_raga_file(_rp, raga["id"]), raga)
        return
    # Legacy: rewrite monolithic file
    data = json.loads(compositions_path.read_text(encoding="utf-8"))
    ragas: list[dict] = data.get("ragas", [])
    for i, r in enumerate(ragas):
        if r["id"] == raga["id"]:
            ragas[i] = raga
            break
    else:
        ragas.append(raga)
    data["ragas"] = ragas
    _atomic_write(compositions_path, data)


def _append_raga(compositions_path: Path, raga: dict, ragas_path: Path | None = None) -> None:
    """
    Append a new raga.
    Dir mode: writes ragas/{id}.json (new file).
    Legacy mode: rewrites the entire monolithic compositions.json.
    """
    _rp = ragas_path or (compositions_path.parent / "ragas")
    if _rp.is_dir():
        _atomic_write(_raga_file(_rp, raga["id"]), raga)
        return
    data = json.loads(compositions_path.read_text(encoding="utf-8"))
    ragas: list[dict] = data.get("ragas", [])
    ragas.append(raga)
    data["ragas"] = ragas
    _atomic_write(compositions_path, data)


def _append_composition(compositions_path: Path, comp: dict) -> None:
    """
    Append a new composition.
    Dir mode: writes compositions/{id}.json (new file).
    Legacy mode: rewrites the entire monolithic compositions.json.
    """
    if _is_compositions_dir_mode(compositions_path):
        _atomic_write(_composition_file(compositions_path, comp["id"]), comp)
        return
    data = json.loads(compositions_path.read_text(encoding="utf-8"))
    comps: list[dict] = data.get("compositions", [])
    comps.append(comp)
    data["compositions"] = comps
    _atomic_write(compositions_path, data)


def _write_composition(compositions_path: Path, comp: dict) -> None:
    """
    Write a single composition in-place (update mode).
    Dir mode: overwrites compositions/{id}.json.
    Legacy mode: rewrites the entire monolithic compositions.json.
    """
    if _is_compositions_dir_mode(compositions_path):
        _atomic_write(_composition_file(compositions_path, comp["id"]), comp)
        return
    data = json.loads(compositions_path.read_text(encoding="utf-8"))
    comps: list[dict] = data.get("compositions", [])
    for i, c in enumerate(comps):
        if c["id"] == comp["id"]:
            comps[i] = comp
            break
    data["compositions"] = comps
    _atomic_write(compositions_path, data)


# ── default paths ──────────────────────────────────────────────────────────────

def _default_musicians_path() -> Path:
    """Return the preferred musicians directory, falling back to monolithic file."""
    d = Path(__file__).parent / "data" / "musicians"
    if d.is_dir():
        return d
    return Path(__file__).parent / "data" / "musicians.json"


def _default_compositions_path() -> Path:
    """Return the preferred compositions directory, falling back to monolithic file."""
    d = Path(__file__).parent / "data" / "compositions"
    if d.is_dir():
        return d
    return Path(__file__).parent / "data" / "compositions.json"


def _default_ragas_path() -> Path:
    """Return the ragas directory path (may or may not exist yet)."""
    return Path(__file__).parent / "data" / "ragas"


def _default_graph_path() -> Path:
    return Path(__file__).parent / "data" / "graph.json"


# ── performer normalisation (ADR-070 / ADR-071) ────────────────────────────────

def _normalise_performers(
    performers: list[dict],
    *,
    host_id: str,
    host_instrument: str,
    known_musician_ids: set[str],
) -> list[dict] | WriteResult:
    """Validate and normalise a performers[] list for a youtube entry.

    Enforces ADR-070 invariants:
      • every musician_id (when set) must exist in known_musician_ids,
      • every role must be in VALID_ROLES,
      • the host musician is present (auto-injected if missing).

    Returns the normalised list or a WriteResult on validation failure.
    """
    out: list[dict] = []
    seen_ids: set[str] = set()
    for p in performers:
        mid = p.get("musician_id")
        role = p.get("role")
        unmatched = p.get("unmatched_name")
        if not role:
            return _err(f"performer entry missing --role: {p}")
        if role not in VALID_ROLES:
            return _err(
                f"performer role \"{role}\" is not in vocabulary\n"
                f"       Valid roles: {', '.join(sorted(VALID_ROLES))}"
            )
        if mid is not None:
            if mid not in known_musician_ids:
                return _err(f"performer musician_id \"{mid}\" does not exist in nodes[]")
            if mid in seen_ids:
                continue
            seen_ids.add(mid)
            out.append({"musician_id": mid, "role": role})
        else:
            if not unmatched:
                return _err("performer entry must have musician_id or unmatched_name")
            out.append({"musician_id": None, "role": role, "unmatched_name": unmatched})

    # Auto-inject host musician (ADR-070 invariant B)
    if host_id not in seen_ids:
        if host_instrument not in VALID_ROLES:
            host_instrument = "vocal"
        out.insert(0, {"musician_id": host_id, "role": host_instrument})

    return out


def _parse_performer_arg(arg: str) -> dict:
    """Parse a CLI '--performer <id>:<role>' argument into a Performer dict."""
    if ":" not in arg:
        raise ValueError(f"--performer must be of the form <musician_id>:<role>, got {arg!r}")
    mid, role = arg.split(":", 1)
    return {"musician_id": mid.strip(), "role": role.strip()}


# ── Lecdem validation helper (ADR-084) ────────────────────────────────────────

_LECDEM_SUBJECT_KEYS = frozenset({"raga_ids", "composition_ids", "musician_ids"})


def _validate_lecdem_entry(
    subjects: dict | None,
    *,
    ragas_path: Path | None,
    compositions_path: Path | None,
    musicians_path: Path,
    known_musician_ids: set[str],
) -> str | None:
    """Validate a lecdem subjects dict against the data stores.

    Returns an error message string, or None when valid.
    Empty subjects (all three arrays empty) is valid — the Manodharma lecdem case.
    """
    if subjects is None:
        return "lecdem entries must include a 'subjects' dict"

    extra = set(subjects.keys()) - _LECDEM_SUBJECT_KEYS
    missing = _LECDEM_SUBJECT_KEYS - set(subjects.keys())
    if extra or missing:
        parts = []
        if missing:
            parts.append(f"missing keys: {sorted(missing)}")
        if extra:
            parts.append(f"unexpected keys: {sorted(extra)}")
        return (
            "lecdem subjects must have keys raga_ids, composition_ids, musician_ids"
            f" ({'; '.join(parts)})"
        )

    for key in _LECDEM_SUBJECT_KEYS:
        val = subjects[key]
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            return f"lecdem subjects.{key} must be a list of strings"

    _cp = compositions_path or _default_compositions_path()

    # Resolve raga_ids
    if subjects["raga_ids"]:
        _rp = ragas_path or _default_ragas_path()
        known_raga_ids = {r["id"] for r in _load_all_ragas(_cp, _rp)}
        for rid in subjects["raga_ids"]:
            if rid not in known_raga_ids:
                suggestions = difflib.get_close_matches(rid, sorted(known_raga_ids), n=3, cutoff=0.6)
                hint = f" (did you mean: {', '.join(suggestions)}?)" if suggestions else ""
                return f"subject not found: raga='{rid}'{hint}"

    # Resolve composition_ids
    if subjects["composition_ids"]:
        known_comp_ids = {c["id"] for c in _load_all_compositions(_cp)}
        for cid in subjects["composition_ids"]:
            if cid not in known_comp_ids:
                suggestions = difflib.get_close_matches(cid, sorted(known_comp_ids), n=3, cutoff=0.6)
                hint = f" (did you mean: {', '.join(suggestions)}?)" if suggestions else ""
                return f"subject not found: composition='{cid}'{hint}"

    # Resolve musician_ids
    for mid in subjects["musician_ids"]:
        if mid not in known_musician_ids:
            suggestions = difflib.get_close_matches(mid, sorted(known_musician_ids), n=3, cutoff=0.6)
            hint = f" (did you mean: {', '.join(suggestions)}?)" if suggestions else ""
            return f"subject not found: musician='{mid}'{hint}"

    return None


# ── CarnaticWriter ─────────────────────────────────────────────────────────────

class CarnaticWriter:
    """
    Stateless writer for musicians/ (or musicians.json), ragas/, and
    compositions/ (or legacy compositions.json).

    Each method:
      1. Reads the source file(s).
      2. Validates inputs against current state by reading source files
         directly. graph.json is a derived artefact and is never read
         here — see ADR-016.
      3. Applies the transformation.
      4. Writes atomically (temp file + rename).
      5. Returns a WriteResult(ok, skipped, message, log_prefix).

    No method mutates instance state. All methods are safe to call
    sequentially (each call holds the file for the duration of its
    read-transform-write cycle only).

    musicians_path may be:
      • A directory (carnatic/data/musicians/) — preferred split-file mode.
      • A .json file (carnatic/data/musicians.json) — legacy monolithic mode.

    compositions_path may be:
      • A directory (carnatic/data/compositions/) — preferred split-file mode.
        Composers live in _composers.json sidecar; compositions are one file each.
      • A .json file (carnatic/data/compositions.json) — legacy monolithic mode.

    ragas_path (optional, only for raga writes):
      • A directory (carnatic/data/ragas/) — preferred split-file mode.
      • When omitted, defaults to compositions_path.parent / "ragas".
    """

    # ── Group 1: Musician graph writes ────────────────────────────────────────

    def add_musician(
        self,
        musicians_path: Path,
        *,
        id: str,
        label: str,
        era: str | None = None,
        instrument: str | None = None,
        source_url: str,
        source_label: str,
        source_type: str | None = None,
        born: int | None = None,
        died: int | None = None,
        bani: str | None = None,
        traditions: list[str] | None = None,
        aliases: list[str] | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Add a new musician node. era and instrument are optional (null allowed for historical composers)."""
        cleaned_aliases = _clean_aliases(aliases)
        if cleaned_aliases is None:
            return _err("--aliases must be a list of strings")
        # Validate era (only when provided)
        if era is not None and era not in VALID_ERAS:
            return _err(
                f"--era \"{era}\" is not a valid era value\n"
                f"       Valid values: {', '.join(sorted(VALID_ERAS))}"
            )
        # Validate traditions (ADR-114)
        effective_traditions = traditions if traditions is not None else ["carnatic"]
        for t in effective_traditions:
            if t not in VALID_TRADITIONS:
                return _err(
                    f"traditions value \"{t}\" is not valid\n"
                    f"       Valid values: {', '.join(sorted(VALID_TRADITIONS))}"
                )
        # Warn (not error) on unknown instrument (ADR-114)
        if instrument is not None and instrument not in VALID_INSTRUMENTS:
            print(
                f"WARNING: instrument \"{instrument}\" is not in the known vocabulary. "
                f"Accepted: {', '.join(sorted(VALID_INSTRUMENTS))}",
                file=sys.stderr,
            )

        nodes = _load_all_nodes(musicians_path)

        # Duplicate check
        existing_ids = {n["id"] for n in nodes}
        if id in existing_ids:
            return _skip(f"{id} already exists")

        source_obj: dict[str, Any] = {"url": source_url, "label": source_label}
        if source_type:
            source_obj["type"] = source_type
        node: dict[str, Any] = {
            "id":         id,
            "label":      label,
            "aliases":    cleaned_aliases,
            "sources":    [source_obj],
            "born":       born,
            "died":       died,
            "era":        era,
            "instrument": instrument,
            "traditions": effective_traditions,
            "bani":       bani,
            "youtube":    [],
        }
        _append_node(musicians_path, node)

        born_str = str(born) if born is not None else "null"
        return _ok("[NODE+]", f"added: {id} — {label} (born {born_str}, {era}, {instrument})")

    def add_hindustani_musician(
        self,
        musicians_path: Path,
        *,
        id: str,
        label: str,
        instrument: str,
        source_url: str,
        source_label: str,
        source_type: str | None = None,
        born: int | None = None,
        died: int | None = None,
        era: str | None = None,
        also_carnatic: bool = False,
        aliases: list[str] | None = None,
        force: bool = False,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Add a Hindustani musician node (ADR-114).

        Creates musicians/{id}.json with traditions:["hindustani"] (or
        ["carnatic","hindustani"] when also_carnatic=True).  Sets bani:null.
        Warns (does not error) on unknown instrument values.
        Idempotent: refuses to overwrite unless force=True.
        """
        # Validate era when provided
        if era is not None and era not in VALID_ERAS:
            return _err(
                f"--era \"{era}\" is not a valid era value\n"
                f"       Valid values: {', '.join(sorted(VALID_ERAS))}"
            )
        # Warn on unknown instrument (ADR-114 §2: warn, not error)
        if instrument not in VALID_INSTRUMENTS:
            print(
                f"WARNING: instrument \"{instrument}\" is not in the known vocabulary. "
                f"Accepted: {', '.join(sorted(VALID_INSTRUMENTS))}",
                file=sys.stderr,
            )

        traditions: list[str] = (
            ["carnatic", "hindustani"] if also_carnatic else ["hindustani"]
        )

        # Idempotent check
        if musicians_path.is_dir():
            target_file = musicians_path / f"{id}.json"
            if target_file.exists() and not force:
                return _skip(f"{id} already exists (use --force to overwrite)")
        else:
            nodes = _load_all_nodes(musicians_path)
            if any(n["id"] == id for n in nodes) and not force:
                return _skip(f"{id} already exists (use --force to overwrite)")

        cleaned_aliases = _clean_aliases(aliases)
        if cleaned_aliases is None:
            return _err("--aliases must be a list of strings")
        source_obj: dict[str, Any] = {"url": source_url, "label": source_label}
        if source_type:
            source_obj["type"] = source_type
        node: dict[str, Any] = {
            "id":         id,
            "label":      label,
            "aliases":    cleaned_aliases,
            "sources":    [source_obj],
            "born":       born,
            "died":       died,
            "era":        era,
            "instrument": instrument,
            "traditions": traditions,
            "bani":       None,
            "youtube":    [],
        }
        if force and musicians_path.is_dir():
            _atomic_write(musicians_path / f"{id}.json", node)
        else:
            _append_node(musicians_path, node)

        born_str = str(born) if born is not None else "null"
        trad_str = "+".join(traditions)
        return _ok("[NODE+]", f"added: {id} — {label} ({trad_str}, {instrument}, born {born_str})")

    def add_edge(
        self,
        musicians_path: Path,
        *,
        source: str,
        target: str,
        confidence: float,
        source_url: str,
        note: str | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Add a guru-shishya edge."""
        # Self-loop check
        if source == target:
            return _err(f"source and target must be different (got \"{source}\" for both)")

        # Confidence range
        if not (0.0 <= confidence <= 1.0):
            return _err(f"--confidence {confidence} is out of range [0.0, 1.0]")

        # Low-confidence requires note
        if confidence < 0.70 and not note:
            return _err(
                f"--note is required when --confidence < 0.70 (got {confidence})"
            )

        nodes = _load_all_nodes(musicians_path)
        edges = _load_edges(musicians_path)

        known_ids = {n["id"] for n in nodes}

        if source not in known_ids:
            return _err(f"source \"{source}\" does not exist in nodes[]")
        if target not in known_ids:
            return _err(f"target \"{target}\" does not exist in nodes[]")

        # Duplicate edge check
        for e in edges:
            if e["source"] == source and e["target"] == target:
                return _skip(f"edge {source} → {target} already exists")

        edge: dict[str, Any] = {
            "source":     source,
            "target":     target,
            "confidence": confidence,
            "source_url": source_url,
        }
        if note:
            edge["note"] = note

        edges.append(edge)
        _write_edges(musicians_path, edges)

        return _ok("[EDGE+]", f"added: {source} → {target} (confidence {confidence})")

    def add_youtube(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        url: str,
        label: str,
        composition_id: str | None = None,
        raga_id: str | None = None,
        year: int | None = None,
        version: str | None = None,
        tala: str | None = None,
        compositions_path: Path | None = None,
        performers: list[dict] | None = None,
        kind: str | None = None,
        subjects: dict | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Append a YouTube recording entry to a musician node's youtube[] array.

        kind=None / 'recital': standard recital track (existing behaviour, back-compat).
        kind='lecdem': lecture-demonstration entry carrying a subjects dict (ADR-077,
            ADR-084). Mutually exclusive with composition_id and raga_id.
        """
        video_id = _yt_video_id(url)
        if not video_id:
            return _err(f"could not extract 11-char video ID from URL: {url}")

        # ── kind validation (ADR-084) ──────────────────────────────────────────
        if kind is not None and kind not in VALID_YOUTUBE_KINDS:
            return _err(f"kind must be one of {tuple(VALID_YOUTUBE_KINDS)}; got '{kind}'")

        # Load all nodes for validation; in dir mode we'll write only the one file
        nodes = _load_all_nodes(musicians_path)

        # Validate musician_id
        known_musician_ids = {n["id"] for n in nodes}
        if musician_id not in known_musician_ids:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        # ── path-specific validation ───────────────────────────────────────────
        if kind in (None, "recital", "raga_alap", "concert", "misc"):
            if subjects is not None:
                return _err("subjects field is only valid on lecdem entries")
            # Validate composition_id / raga_id directly from source files (ADR-016)
            if composition_id is not None or raga_id is not None:
                comp_path = compositions_path or _default_compositions_path()
                if composition_id is not None:
                    known_comp_ids = {c["id"] for c in _load_all_compositions(comp_path)}
                    if composition_id not in known_comp_ids:
                        return _err(
                            f"--composition-id \"{composition_id}\" does not exist in compositions\n"
                            f"       Run add-composition before referencing it here."
                        )
                if raga_id is not None:
                    _cp = compositions_path or _default_compositions_path()
                    known_raga_ids = {r["id"] for r in _load_all_ragas(_cp)}
                    if raga_id not in known_raga_ids:
                        return _err(
                            f"--raga-id \"{raga_id}\" does not exist in ragas\n"
                            f"       Run add-raga before referencing it here."
                        )
        elif kind == "lecdem":
            if composition_id is not None:
                return _err(
                    "composition_id must be None for lecdem entries "
                    "(use subjects.composition_ids instead)"
                )
            if raga_id is not None:
                return _err(
                    "raga_id must be None for lecdem entries "
                    "(use subjects.raga_ids instead)"
                )
            err = _validate_lecdem_entry(
                subjects,
                ragas_path=ragas_path,
                compositions_path=compositions_path,
                musicians_path=musicians_path,
                known_musician_ids=known_musician_ids,
            )
            if err:
                return _err(err)

        # Find the node
        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" not found in musicians")

        # Duplicate detection: check video_id across this node's youtube[]
        for yt in node.get("youtube", []):
            existing_vid = _yt_video_id(yt.get("url", ""))
            if existing_vid == video_id:
                return _skip(f"video_id {video_id} already in {musician_id}.youtube[]")

        entry: dict[str, Any] = {"url": url, "label": label}
        if kind == "lecdem":
            entry["kind"] = "lecdem"
            # Always write all three arrays, even when empty (ADR-077 invariant)
            entry["subjects"] = {
                "raga_ids":        (subjects or {}).get("raga_ids", []),
                "composition_ids": (subjects or {}).get("composition_ids", []),
                "musician_ids":    (subjects or {}).get("musician_ids", []),
            }
        else:
            # Recital path — omit kind to keep existing entries byte-identical
            if composition_id is not None:
                entry["composition_id"] = composition_id
            if raga_id is not None:
                entry["raga_id"] = raga_id
            if year is not None:
                entry["year"] = year
            if version is not None:
                entry["version"] = version
            if tala is not None:
                entry["tala"] = tala

            # ADR-070: optional performers[] (back-compat: omit when not provided)
            if performers:
                host_instrument = node.get("instrument", "vocal")
                normalised = _normalise_performers(
                    performers,
                    host_id=musician_id,
                    host_instrument=host_instrument,
                    known_musician_ids=known_musician_ids,
                )
                if isinstance(normalised, WriteResult):
                    return normalised
                entry["performers"] = normalised

        if "youtube" not in node:
            node["youtube"] = []
        node["youtube"].append(entry)

        # Write only the affected node file (dir mode) or the whole file (legacy)
        _write_node(musicians_path, node)

        if kind == "lecdem":
            s = subjects or {}
            n_raga = len(s.get("raga_ids", []))
            n_comp = len(s.get("composition_ids", []))
            n_musc = len(s.get("musician_ids", []))
            return _ok(
                "[YT+L]",
                f"{musician_id} \u2190 {url} "
                f"(lecdem; {n_raga} raga \u00b7 {n_comp} comp \u00b7 {n_musc} musician subjects)",
            )

        detail_parts = [f"video_id: {video_id}"]
        if raga_id:
            detail_parts.append(f"raga: {raga_id}")
        if composition_id:
            detail_parts.append(f"composition: {composition_id}")
        detail = "  " + "  ".join(detail_parts)
        return _ok(
            "[YT+]",
            f"appended to {musician_id}: \"{label}\"\n{detail}"
        )

    def add_lecdem_subject(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        url: str,
        axis: str,
        subject_id: str,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Append one subject id to an existing lecdem youtube[] entry (ADR-084 §4).

        axis must be one of: raga_ids, composition_ids, musician_ids.
        The entry is located by musician_id + extracted video_id.
        The subject id is resolved against the appropriate store before writing.
        """
        _AXES = ("raga_ids", "composition_ids", "musician_ids")
        if axis not in _AXES:
            return _err(f"axis must be one of {_AXES}; got '{axis}'")

        video_id = _yt_video_id(url)
        if not video_id:
            return _err(f"could not extract 11-char video ID from URL: {url}")

        nodes = _load_all_nodes(musicians_path)
        known_musician_ids = {n["id"] for n in nodes}
        if musician_id not in known_musician_ids:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" not found in musicians")

        # Find the youtube entry
        entry = None
        for yt in node.get("youtube", []):
            if _yt_video_id(yt.get("url", "")) == video_id:
                entry = yt
                break
        if entry is None:
            return _err(f"no youtube entry with video_id {video_id} on {musician_id}")

        if entry.get("kind") != "lecdem":
            return _err(
                f"youtube entry {video_id} on {musician_id} is not a lecdem "
                "(add_lecdem_subject only applies to lecdem entries)"
            )

        # Resolve the subject id against the appropriate store
        _cp = compositions_path or _default_compositions_path()
        if axis == "raga_ids":
            _rp = ragas_path or _default_ragas_path()
            known_ids = {r["id"] for r in _load_all_ragas(_cp, _rp)}
            kind_label = "raga"
        elif axis == "composition_ids":
            known_ids = {c["id"] for c in _load_all_compositions(_cp)}
            kind_label = "composition"
        else:  # musician_ids
            known_ids = known_musician_ids
            kind_label = "musician"

        if subject_id not in known_ids:
            suggestions = difflib.get_close_matches(subject_id, sorted(known_ids), n=3, cutoff=0.6)
            hint = f" (did you mean: {', '.join(suggestions)}?)" if suggestions else ""
            return _err(f"subject not found: {kind_label}='{subject_id}'{hint}")

        # Initialise subjects dict if missing (defensive — should always exist on lecdem)
        if "subjects" not in entry:
            entry["subjects"] = {"raga_ids": [], "composition_ids": [], "musician_ids": []}

        current_list = entry["subjects"].setdefault(axis, [])
        if subject_id in current_list:
            return _skip(
                f"{kind_label} '{subject_id}' already in "
                f"{musician_id}.youtube[{video_id}].subjects.{axis}"
            )

        current_list.append(subject_id)
        _write_node(musicians_path, node)
        return _ok(
            "[YT-SUBJ+]",
            f"added {kind_label} '{subject_id}' to {musician_id}'s lecdem/{video_id}.subjects.{axis}",
        )

    # ── ADR-101: lecdem segment write verbs ───────────────────────────────────

    def add_lecdem_segment(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        vid: str,
        segment_dict: dict,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Append a timestamped segment to a lecdem youtube[] entry's segments[] (ADR-101 §A).

        Validates segment_dict, derives timestamp from offset_seconds, assigns a 1-based
        segment_index, and appends to entry["segments"]. offset_seconds must be
        monotonically non-decreasing.
        """
        nodes = _load_all_nodes(musicians_path)
        known_musician_ids = {n["id"] for n in nodes}
        if musician_id not in known_musician_ids:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        node = next(n for n in nodes if n["id"] == musician_id)

        entry = next(
            (yt for yt in node.get("youtube", []) if _yt_video_id(yt.get("url", "")) == vid),
            None,
        )
        if entry is None:
            return _err(f"no youtube entry with video_id {vid} on {musician_id}")
        if entry.get("kind") != "lecdem":
            return _err(
                f"youtube entry {vid} on {musician_id} is not a lecdem "
                "(add_lecdem_segment only applies to lecdem entries)"
            )

        _cp = compositions_path or _default_compositions_path()
        _rp = ragas_path or _default_ragas_path()
        known_comp_ids  = {c["id"] for c in _load_all_compositions(_cp)}
        known_raga_ids  = {r["id"] for r in _load_all_ragas(_cp, _rp)}

        existing = entry.get("segments") or []

        # Dedup guard: reject if a segment at the same offset already exists
        incoming_offset = segment_dict.get("offset_seconds")
        if incoming_offset is not None and any(
            s.get("offset_seconds") == int(incoming_offset) for s in existing
        ):
            return _skip(
                f"segment at offset {incoming_offset}s already exists in "
                f"{musician_id}.youtube[{vid}].segments — skipping duplicate"
            )

        prev_offset = existing[-1]["offset_seconds"] if existing else None

        err = _validate_segment_dict(
            segment_dict,
            known_raga_ids=known_raga_ids,
            known_comp_ids=known_comp_ids,
            known_musician_ids=known_musician_ids,
            prev_offset=prev_offset,
        )
        if err:
            return _err(err)

        next_index = len(existing) + 1
        seg: dict[str, Any] = {}
        for key in (
            "segment_index", "timestamp", "offset_seconds", "duration_seconds",
            "composition_id", "raga_id", "tala", "composer_id", "performer_ids",
            "display_title", "kind", "notes",
        ):
            if key in segment_dict:
                seg[key] = segment_dict[key]
        for k, v in segment_dict.items():
            if k not in seg:
                seg[k] = v

        seg["segment_index"] = next_index
        seg["timestamp"]     = _offset_to_timestamp(int(seg["offset_seconds"]))

        existing.append(seg)
        entry["segments"] = existing

        _write_node(musicians_path, node)
        return _ok(
            "[SEG+]",
            f"appended segment {next_index} (offset {seg['offset_seconds']}s) to "
            f"{musician_id}.youtube[{vid}].segments",
        )

    def patch_lecdem_segment(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        vid: str,
        segment_index: int,
        field: str,
        value: Any,
        at_offset_seconds: int | None = None,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Patch a single field on an existing lecdem segment (ADR-101 §A).

        at_offset_seconds: optional drift-mitigation cross-check — if provided, the
        writer verifies that segments[segment_index].offset_seconds matches before writing.
        """
        if field == "segment_index":
            return _err("segment_index is immutable — cannot be patched")
        if field not in PATCHABLE_SEGMENT_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a segment\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_SEGMENT_FIELDS))}"
            )

        nodes = _load_all_nodes(musicians_path)
        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        entry = next(
            (yt for yt in node.get("youtube", []) if _yt_video_id(yt.get("url", "")) == vid),
            None,
        )
        if entry is None:
            return _err(f"no youtube entry with video_id {vid} on {musician_id}")
        if entry.get("kind") != "lecdem":
            return _err(f"youtube entry {vid} on {musician_id} is not a lecdem")

        segments = entry.get("segments") or []
        seg = next((s for s in segments if s.get("segment_index") == segment_index), None)
        if seg is None:
            return _err(
                f"segment_index {segment_index} not found in "
                f"{musician_id}.youtube[{vid}].segments"
            )

        if at_offset_seconds is not None and seg.get("offset_seconds") != at_offset_seconds:
            return _err(
                f"drift detected: expected offset_seconds={at_offset_seconds} but "
                f"segment {segment_index} is at {seg.get('offset_seconds')}; "
                "re-read segments[] before patching"
            )

        old_value = seg.get(field)
        coerced: Any = value if value not in (None, "null", "") else None
        if field == "offset_seconds" and coerced is not None:
            try:
                coerced = int(coerced)
            except (TypeError, ValueError):
                return _err(f"offset_seconds must be an integer, got {value!r}")
            seg["timestamp"] = _offset_to_timestamp(coerced)
        seg[field] = coerced

        _write_node(musicians_path, node)
        return _ok(
            "[SEG~]",
            f"patched: {musician_id}.youtube[{vid}].segments[{segment_index}]  "
            f"{field}: {old_value!r} → {seg[field]!r}",
        )

    def patch_youtube_entry(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        vid: str,
        field: str,
        value: Any,
    ) -> WriteResult:
        """Patch a scalar field on an existing youtube[] entry identified by video_id."""
        if field not in PATCHABLE_YOUTUBE_ENTRY_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a youtube entry\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_YOUTUBE_ENTRY_FIELDS))}"
            )

        nodes = _load_all_nodes(musicians_path)
        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        entry = next(
            (yt for yt in node.get("youtube", []) if _yt_video_id(yt.get("url", "")) == vid),
            None,
        )
        if entry is None:
            return _err(f"no youtube entry with video_id {vid} on {musician_id}")

        old_value = entry.get(field)
        if field == "year":
            if value in (None, "null", ""):
                coerced: Any = None
            else:
                try:
                    coerced = int(value)
                except (TypeError, ValueError):
                    return _err(f"year must be an integer or null, got {value!r}")
        else:
            coerced = value if value not in ("", None) else None

        entry[field] = coerced
        _write_node(musicians_path, node)
        return _ok(
            "[YT~]",
            f"patched: {musician_id}.youtube[{vid}]  {field}: {old_value!r} → {coerced!r}",
        )

    def add_youtube_performer(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        url: str,
        performer_id: str | None,
        role: str,
        unmatched_name: str | None = None,
    ) -> WriteResult:
        """Append a performer to an existing youtube[] entry's performers[] (ADR-070).

        Locates the entry by host musician_id + extracted video_id. If the entry
        has no performers[] yet, initialises it with the host musician (role =
        host node.instrument) before appending.
        """
        video_id = _yt_video_id(url)
        if not video_id:
            return _err(f"could not extract 11-char video ID from URL: {url}")

        if role not in VALID_ROLES:
            return _err(
                f"--role \"{role}\" is not in vocabulary\n"
                f"       Valid roles: {', '.join(sorted(VALID_ROLES))}"
            )

        nodes = _load_all_nodes(musicians_path)
        known_musician_ids = {n["id"] for n in nodes}

        if musician_id not in known_musician_ids:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        if performer_id is not None:
            if performer_id not in known_musician_ids:
                return _err(f"--performer-id \"{performer_id}\" does not exist in nodes[]")
        elif not unmatched_name:
            return _err("either --performer-id or --unmatched-name is required")

        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" not found in musicians")

        # Find the youtube entry by video_id
        entry = None
        for yt in node.get("youtube", []):
            if _yt_video_id(yt.get("url", "")) == video_id:
                entry = yt
                break
        if entry is None:
            return _err(f"no youtube entry with video_id {video_id} on {musician_id}")

        # Initialise performers[] if absent (auto-inject host)
        existing = entry.get("performers") or []
        host_instrument = node.get("instrument", "vocal")
        if host_instrument not in VALID_ROLES:
            host_instrument = "vocal"
        if not existing:
            existing = [{"musician_id": musician_id, "role": host_instrument}]

        # Duplicate check
        for p in existing:
            if performer_id is not None and p.get("musician_id") == performer_id:
                return _skip(
                    f"performer {performer_id} already on {musician_id}'s youtube/{video_id}"
                )

        new_performer: dict[str, Any] = {"role": role}
        if performer_id is not None:
            new_performer["musician_id"] = performer_id
        else:
            new_performer["musician_id"] = None
            new_performer["unmatched_name"] = unmatched_name
        existing.append(new_performer)
        entry["performers"] = existing

        _write_node(musicians_path, node)

        who = performer_id or f"\"{unmatched_name}\""
        return _ok(
            "[YOUTUBE-PERF+]",
            f"added {who} ({role}) to {musician_id}'s youtube/{video_id}"
        )

    def add_source(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        url: str,
        label: str,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Append a source object to an existing musician node's sources[] array."""
        nodes = _load_all_nodes(musicians_path)

        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        # Duplicate URL check
        for src in node.get("sources", []):
            if src.get("url") == url:
                return _skip(f"url \"{url}\" already in {musician_id}.sources[]")

        if "sources" not in node:
            node["sources"] = []
        node["sources"].append({"url": url, "label": label})

        _write_node(musicians_path, node)
        return _ok("[SOURCE+]", f"{musician_id} — \"{label}\"")

    def remove_edge(
        self,
        musicians_path: Path,
        *,
        source: str,
        target: str,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Remove a guru-shishya edge."""
        edges = _load_edges(musicians_path)

        new_edges = [e for e in edges if not (e["source"] == source and e["target"] == target)]
        if len(new_edges) == len(edges):
            return _err(f"edge {source} → {target} does not exist in edges[]")

        _write_edges(musicians_path, new_edges)
        return _ok("[EDGE-]", f"removed: {source} → {target}")

    def patch_musician(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        field: str,
        value: Any,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Update a single scalar field on an existing musician node."""
        if field == "id":
            return _err("id is immutable — cannot be patched")
        if field not in PATCHABLE_MUSICIAN_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_MUSICIAN_FIELDS))}"
            )

        # Coerce value for typed fields
        coerced: Any = value
        if field == "era":
            if value not in VALID_ERAS:
                return _err(
                    f"era \"{value}\" is not a valid era value\n"
                    f"       Valid values: {', '.join(sorted(VALID_ERAS))}"
                )
        elif field in ("born", "died"):
            if value in (None, "null", ""):
                coerced = None
            else:
                try:
                    coerced = int(value)
                except (ValueError, TypeError):
                    return _err(f"field \"{field}\" must be an integer or \"null\", got \"{value}\"")
        elif field == "traditions":
            if not isinstance(value, list) or len(value) == 0:
                return _err("traditions must be a non-empty list")
            invalid = [t for t in value if t not in VALID_TRADITIONS]
            if invalid:
                return _err(
                    f"unknown tradition(s): {', '.join(invalid)}\n"
                    f"       Valid values: {', '.join(sorted(VALID_TRADITIONS))}"
                )
            coerced = value
        elif field == "sources":
            coerced = [] if value in (None, "null", "") else value
        elif field == "aliases":
            cleaned = _clean_aliases(value)
            if cleaned is None:
                return _err("aliases must be a list of strings or comma-separated string")
            coerced = cleaned

        nodes = _load_all_nodes(musicians_path)

        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        old_value = node.get(field)
        node[field] = coerced

        _write_node(musicians_path, node)
        return _ok("[NODE~]", f"patched: {musician_id}  {field}: {old_value!r} → {coerced!r}")

    def patch_edge(
        self,
        musicians_path: Path,
        *,
        source: str,
        target: str,
        field: str,
        value: Any,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Update a single field on an existing edge."""
        if field not in PATCHABLE_EDGE_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on an edge\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_EDGE_FIELDS))}"
            )

        coerced: Any = value
        if field == "confidence":
            try:
                coerced = float(value)
            except (ValueError, TypeError):
                return _err(f"confidence must be a float, got \"{value}\"")
            if not (0.0 <= coerced <= 1.0):
                return _err(f"confidence {coerced} is out of range [0.0, 1.0]")

        edges = _load_edges(musicians_path)

        edge = next((e for e in edges if e["source"] == source and e["target"] == target), None)
        if edge is None:
            return _err(f"edge {source} → {target} does not exist in edges[]")

        old_value = edge.get(field)
        edge[field] = coerced

        _write_edges(musicians_path, edges)
        return _ok("[EDGE~]", f"patched: {source} → {target}  {field}: {old_value!r} → {coerced!r}")

    # ── Group 2: Composition data writes ──────────────────────────────────────

    def add_raga(
        self,
        compositions_path: Path,
        *,
        id: str,
        name: str,
        source_url: str,
        source_label: str,
        aliases: list[str] | None = None,
        melakarta: int | None = None,
        parent_raga: str | None = None,
        notes: str | None = None,
        tradition: str = "carnatic",
        ragas_path: Path | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """
        Add a new raga.

        Dir mode:    writes ragas/{id}.json (ragas_path or compositions_path.parent/ragas).
        Legacy mode: rewrites the monolithic compositions.json.
        """
        if tradition not in ("carnatic", "hindustani"):
            return _err(
                f"--tradition \"{tradition}\" is not valid\n"
                f"       Valid values: carnatic, hindustani"
            )
        if melakarta is not None and not (1 <= melakarta <= 72):
            return _err(f"--melakarta {melakarta} is out of range [1, 72]")

        ragas = _load_all_ragas(compositions_path, ragas_path)
        existing_ids = {r["id"] for r in ragas}

        if id in existing_ids:
            return _skip(f"{id} already exists in ragas[]")

        # Validate parent_raga if given
        if parent_raga is not None and parent_raga not in existing_ids:
            return _err(f"--parent-raga \"{parent_raga}\" does not exist in ragas[]")

        raga: dict[str, Any] = {
            "id":          id,
            "name":        name,
            "tradition":   tradition,
            "aliases":     aliases or [],
            "melakarta":   melakarta,
            "parent_raga": parent_raga,
            "sources":     [{"url": source_url, "label": source_label}],
        }
        if notes is not None:
            raga["notes"] = notes

        _append_raga(compositions_path, raga, ragas_path)

        return _ok(
            "[RAGA+]",
            f"added: {id} — \"{name}\"  tradition: {tradition}  melakarta: {melakarta}  parent_raga: {parent_raga}"
        )

    def add_composition(
        self,
        compositions_path: Path,
        *,
        id: str,
        title: str,
        composer_id: str,
        raga_id: str,
        tala: str | None = None,
        language: str | None = None,
        source_url: str | None = None,
        source_label: str | None = None,
        source_type: str | None = None,
        notes: str | None = None,
        aliases: list[str] | None = None,
        ragas_path: Path | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """
        Add a new composition.

        Dir mode:    writes compositions/{id}.json; validates against ragas/ and
                     musicians/ (composer_id is a musician ID per ADR-110).
        Legacy mode: rewrites the monolithic compositions.json.
        """
        existing_comp_ids = {c["id"] for c in _load_all_compositions(compositions_path)}
        if id in existing_comp_ids:
            return _skip(f"{id} already exists in compositions[]")

        known_musician_ids = {n["id"] for n in _load_all_nodes(_default_musicians_path())}
        if composer_id is not None and composer_id not in known_musician_ids:
            return _err(f"--composer-id \"{composer_id}\" does not exist in musicians[]")

        known_raga_ids = {r["id"] for r in _load_all_ragas(compositions_path, ragas_path)}
        if raga_id not in known_raga_ids:
            return _err(f"--raga-id \"{raga_id}\" does not exist in ragas[]")

        cleaned_aliases = _clean_aliases(aliases)
        if cleaned_aliases is None:
            return _err("--aliases must be a list of strings")
        composition: dict[str, Any] = {
            "id":          id,
            "title":       title,
            "aliases":     cleaned_aliases,
            "composer_id": composer_id,
            "raga_id":     raga_id,
        }
        if tala is not None:
            composition["tala"] = tala
        if language is not None:
            composition["language"] = language
        if source_url is not None:
            sources_entry: dict[str, Any] = {"url": source_url}
            if source_label is not None:
                sources_entry["label"] = source_label
            if source_type is not None:
                sources_entry["type"] = source_type
            composition["sources"] = [sources_entry]
        if notes is not None:
            composition["notes"] = notes

        _append_composition(compositions_path, composition)

        return _ok(
            "[COMP+]",
            f"added: {id} — \"{title}\"  raga: {raga_id}  composer: {composer_id}"
        )

    def add_tala(
        self,
        *,
        id: str,
        label: str,
        search_terms: str | None = None,
        talas_path: Path | None = None,
    ) -> WriteResult:
        """Append a new tala to carnatic/data/talas.json (idempotent)."""
        path = talas_path or (Path(__file__).parent / "data" / "talas.json")
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"talas": []}
        talas: list[dict] = data.get("talas", [])

        if any(t["id"] == id for t in talas):
            return _skip(f"tala '{id}' already exists in talas.json")

        entry: dict = {
            "id": id,
            "label": label,
            "searchTerms": search_terms if search_terms is not None else id,
        }
        talas.append(entry)
        data["talas"] = talas

        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        import tempfile, os as _os
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            suffix=".tmp", delete=False
        ) as f:
            f.write(text)
            tmp = Path(f.name)
        _os.replace(tmp, path)

        return _ok("[TALA+]", f"added: {id} — \"{label}\"")

    def add_alias(
        self,
        *,
        entity_type: str,
        entity_id: str,
        alias: str,
        musicians_path: Path | None = None,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Append one alias to a musician/composer, raga, or composition (idempotent).

        Aliases are the spelling/transliteration variants discovered in source
        listings. Composer aliases live on the musician node (ADR-110).
        """
        alias = (alias or "").strip()
        if not alias:
            return _err("--alias must be non-empty")
        if entity_type not in ("musician", "raga", "composition"):
            return _err(
                f"unknown entity type \"{entity_type}\"; expected musician, raga, or composition"
            )

        if entity_type == "musician":
            mp = musicians_path or _default_musicians_path()
            nodes = _load_all_nodes(mp)
            entity = next((n for n in nodes if n["id"] == entity_id), None)
            if entity is None:
                return _err(f"musician_id \"{entity_id}\" does not exist in nodes[]")
            primary_names = [entity.get("label", ""), entity.get("id", "")]
        elif entity_type == "raga":
            cp = compositions_path or _default_compositions_path()
            rp = ragas_path or _default_ragas_path()
            ragas = _load_all_ragas(cp, rp)
            entity = next((r for r in ragas if r["id"] == entity_id), None)
            if entity is None:
                return _err(f"raga_id \"{entity_id}\" does not exist in ragas[]")
            primary_names = [entity.get("name", ""), entity.get("id", "")]
        else:  # composition
            cp = compositions_path or _default_compositions_path()
            comps = _load_all_compositions(cp)
            entity = next((c for c in comps if c["id"] == entity_id), None)
            if entity is None:
                return _err(f"composition_id \"{entity_id}\" does not exist in compositions[]")
            primary_names = [entity.get("title", ""), entity.get("id", "")]

        aliases = entity.get("aliases")
        if not isinstance(aliases, list):
            aliases = []
        existing_lower = {str(a).strip().lower() for a in aliases if str(a).strip()}
        primary_lower = {str(n).strip().lower() for n in primary_names if str(n).strip()}
        alias_lower = alias.lower()
        if alias_lower in existing_lower:
            return _skip(f"alias \"{alias}\" already present on {entity_type} {entity_id}")
        if alias_lower in primary_lower:
            return _skip(f"alias \"{alias}\" is already the primary name of {entity_type} {entity_id}")

        entity["aliases"] = list(aliases) + [alias]
        if entity_type == "musician":
            _write_node(mp, entity)
        elif entity_type == "raga":
            _write_raga(cp, entity, rp)
        else:
            _write_composition(cp, entity)
        return _ok("[ALIAS+]", f"added alias to {entity_type} {entity_id}: \"{alias}\"")

    def patch_raga(
        self,
        compositions_path: Path,
        *,
        raga_id: str,
        field: str,
        value: Any,
        ragas_path: Path | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """
        Update a single field on an existing raga.

        Dir mode:    reads/writes ragas/{raga_id}.json.
        Legacy mode: reads/writes the monolithic compositions.json.

        Permitted fields: name, parent_raga, melakarta, is_melakarta, cakra, notes
        id and sources are immutable via this command.
        """
        if field == "id":
            return _err("id is immutable — cannot be patched")
        if field not in PATCHABLE_RAGA_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a raga\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_RAGA_FIELDS))}"
            )

        ragas = _load_all_ragas(compositions_path, ragas_path)
        existing_ids = {r["id"] for r in ragas}

        if raga_id not in existing_ids:
            return _err(f"raga_id \"{raga_id}\" does not exist in ragas[]")

        # Coerce value for typed fields
        coerced: Any = value

        if field == "parent_raga":
            if value in (None, "null", ""):
                coerced = None
            else:
                if value not in existing_ids:
                    return _err(
                        f"parent_raga \"{value}\" does not exist in ragas[]\n"
                        f"       Add the parent raga first before setting this reference."
                    )

        elif field == "is_melakarta":
            if str(value).lower() in ("true", "1", "yes"):
                coerced = True
            elif str(value).lower() in ("false", "0", "no"):
                coerced = False
            else:
                return _err(
                    f"is_melakarta must be \"true\" or \"false\", got \"{value}\""
                )

        elif field == "cakra":
            if value in (None, "null", ""):
                coerced = None
            else:
                try:
                    coerced = int(value)
                except (ValueError, TypeError):
                    return _err(f"cakra must be an integer (1–12) or \"null\", got \"{value}\"")
                if not (1 <= coerced <= 12):
                    return _err(f"cakra {coerced} is out of range [1, 12]")

        elif field == "melakarta":
            if value in (None, "null", ""):
                coerced = None
            else:
                try:
                    coerced = int(value)
                except (ValueError, TypeError):
                    return _err(f"melakarta must be an integer (1–72) or \"null\", got \"{value}\"")
                if not (1 <= coerced <= 72):
                    return _err(f"melakarta {coerced} is out of range [1, 72]")

        elif field == "sources":
            if value in (None, "null", ""):
                coerced = []
            elif isinstance(value, list):
                coerced = value
        elif field == "aliases":
            cleaned = _clean_aliases(value)
            if cleaned is None:
                return _err("aliases must be a list of strings or comma-separated string")
            coerced = cleaned

        # Apply patch — find the raga object and mutate it
        raga = next(r for r in ragas if r["id"] == raga_id)
        old_value = raga.get(field)
        raga[field] = coerced

        # Write back: dir mode writes only the one raga file; legacy rewrites all
        _write_raga(compositions_path, raga, ragas_path)

        return _ok("[RAGA~]", f"patched: {raga_id}  {field}: {old_value!r} → {coerced!r}")

    def patch_composition(
        self,
        compositions_path: Path,
        *,
        composition_id: str,
        field: str,
        value: Any,
        ragas_path: Path | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Update a single field on an existing composition. ADR-097 §3."""
        if field == "id":
            return _err("id is immutable — cannot be patched")
        if field not in PATCHABLE_COMPOSITION_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a composition\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_COMPOSITION_FIELDS))}"
            )
        # FK validation for relational ID fields
        if field == "composer_id" and value not in (None, "null", ""):
            known_musician_ids = {n["id"] for n in _load_all_nodes(_default_musicians_path())}
            if value not in known_musician_ids:
                return _err(f"composer_id \"{value}\" does not exist in musicians[]")
        if field == "raga_id" and value not in (None, "null", ""):
            known_raga_ids = {r["id"] for r in _load_all_ragas(compositions_path, ragas_path)}
            if value not in known_raga_ids:
                return _err(f"raga_id \"{value}\" does not exist in ragas[]")
        comps = _load_all_compositions(compositions_path)
        comp = next((c for c in comps if c["id"] == composition_id), None)
        if comp is None:
            return _err(f"composition_id \"{composition_id}\" does not exist in compositions[]")
        old_value = comp.get(field)
        # Coerce sources/aliases to lists
        if field == "sources":
            coerced: Any = [] if value in (None, "null", "") else value
        elif field == "aliases":
            cleaned = _clean_aliases(value)
            if cleaned is None:
                return _err("aliases must be a list of strings or comma-separated string")
            coerced = cleaned
        else:
            coerced = value if value not in (None, "null", "") else None
        comp[field] = coerced
        _write_composition(compositions_path, comp)
        return _ok("[COMP~]", f"patched: {composition_id}  {field}: {old_value!r} → {comp[field]!r}")


    # ── ADR-101: recording performance write verbs ────────────────────────────

    def add_recording_performance(
        self,
        *,
        recording_id: str,
        session_index: int,
        performance_dict: dict,
        recordings_path: Path | None = None,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Append a performance to a recording session's performances[] (ADR-101 §B).

        Validates performance_dict against known compositions/ragas, derives timestamp
        from offset_seconds, assigns a 1-based performance_index, and appends to the
        session's performances[]. offset_seconds must be monotonically non-decreasing.
        """
        rp = recordings_path or (Path(__file__).parent / "data" / "recordings")
        rec_file = rp / f"{recording_id}.json"
        if not rec_file.exists():
            return _err(f"recording_id \"{recording_id}\" does not exist in recordings/")

        rec = json.loads(rec_file.read_text(encoding="utf-8"))
        sessions = rec.get("sessions", [])
        session = next((s for s in sessions if s.get("session_index") == session_index), None)
        if session is None:
            return _err(
                f"session_index {session_index} not found in recording \"{recording_id}\""
            )

        _cp = compositions_path or _default_compositions_path()
        _rp = ragas_path or _default_ragas_path()
        known_comp_ids = {c["id"] for c in _load_all_compositions(_cp)}
        known_raga_ids = {r["id"] for r in _load_all_ragas(_cp, _rp)}

        existing = session.get("performances") or []
        prev_offset = existing[-1]["offset_seconds"] if existing else None

        err = _validate_segment_dict(
            performance_dict,
            known_raga_ids=known_raga_ids,
            known_comp_ids=known_comp_ids,
            known_musician_ids=set(),  # performer validation is on the session, not per-perf
            prev_offset=prev_offset,
        )
        if err:
            return _err(err)

        next_index = len(existing) + 1
        perf: dict[str, Any] = {}
        for key in (
            "performance_index", "timestamp", "offset_seconds",
            "composition_id", "raga_id", "tala", "composer_id", "display_title", "notes",
        ):
            if key in performance_dict:
                perf[key] = performance_dict[key]
        for k, v in performance_dict.items():
            if k not in perf:
                perf[k] = v

        perf["performance_index"] = next_index
        perf["timestamp"]         = _offset_to_timestamp(int(perf["offset_seconds"]))

        existing.append(perf)
        session["performances"] = existing

        _atomic_write(rec_file, rec)
        return _ok(
            "[PERF+]",
            f"appended performance {next_index} (offset {perf['offset_seconds']}s) to "
            f"{recording_id} session {session_index}",
        )

    def patch_recording_performance(
        self,
        *,
        recording_id: str,
        session_index: int,
        performance_index: int,
        field: str,
        value: Any,
        at_offset_seconds: int | None = None,
        recordings_path: Path | None = None,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Patch a single field on a recording performance (ADR-101 §B).

        at_offset_seconds: optional drift-mitigation cross-check.
        """
        if field == "performance_index":
            return _err("performance_index is immutable — cannot be patched")
        if field not in PATCHABLE_RECORDING_PERFORMANCE_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a performance\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_RECORDING_PERFORMANCE_FIELDS))}"
            )

        rp = recordings_path or (Path(__file__).parent / "data" / "recordings")
        rec_file = rp / f"{recording_id}.json"
        if not rec_file.exists():
            return _err(f"recording_id \"{recording_id}\" does not exist in recordings/")

        rec = json.loads(rec_file.read_text(encoding="utf-8"))
        sessions = rec.get("sessions", [])
        session = next((s for s in sessions if s.get("session_index") == session_index), None)
        if session is None:
            return _err(
                f"session_index {session_index} not found in recording \"{recording_id}\""
            )

        perfs = session.get("performances") or []
        perf = next((p for p in perfs if p.get("performance_index") == performance_index), None)
        if perf is None:
            return _err(
                f"performance_index {performance_index} not found in "
                f"{recording_id} session {session_index}"
            )

        if at_offset_seconds is not None and perf.get("offset_seconds") != at_offset_seconds:
            return _err(
                f"drift detected: expected offset_seconds={at_offset_seconds} but "
                f"performance {performance_index} is at {perf.get('offset_seconds')}; "
                "re-read performances[] before patching"
            )

        old_value = perf.get(field)
        perf[field] = value if value not in (None, "null", "") else None

        _atomic_write(rec_file, rec)
        return _ok(
            "[PERF~]",
            f"patched: {recording_id} s{session_index}/p{performance_index}  "
            f"{field}: {old_value!r} → {perf[field]!r}",
        )

    # ── ADR-143 §6: recording-as-entity write verbs ──────────────────────────
    #
    # These methods treat a recording file as a first-class field-shaped entity
    # (ADR-143 §Context). They are thin facades over existing recording-internal
    # operations (add_recording_performance, patch_recording_performance,
    # add_note) where possible; the new methods add the entity-level patch +
    # bounded-append surface the chip-as-object dispatcher (ADR-142) requires.
    #
    # Scope note: ADR-143 §2 originally listed `subjects.raga_ids[]`,
    # `subjects.composition_ids[]`, `subjects.musician_ids[]` as bounded-append
    # targets on the recording chip. Resolved 2026-05-16 (ADR-143 amendment):
    # subjects remain a lecdem-only concept — they live on
    # `musicians/*.json.lecdems[*].subjects` and are appended via the lecdem's
    # owning musician chip, not via the recording chip. The recording-chip
    # Edit form does not surface subjects.* targets; `append_to_recording_subject`
    # remains as a hard refusal so v2 bundles authored against the old draft
    # of ADR-143 fail with a clear, actionable message.

    def patch_recording(
        self,
        *,
        recording_id: str,
        field: str,
        value: Any,
        recordings_path: Path | None = None,
    ) -> WriteResult:
        """Update a single scalar field on a recording file. ADR-143 §6.

        Whitelisted by PATCHABLE_RECORDING_FIELDS. `id` and `video_id` are
        immutable (natural keys). Returns the before→after summary on success.
        """
        if field in ("id", "video_id"):
            return _err(f"{field} is immutable — cannot be patched")
        if field not in PATCHABLE_RECORDING_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a recording\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_RECORDING_FIELDS))}"
            )

        rp = recordings_path or (Path(__file__).parent / "data" / "recordings")
        rec_file = rp / f"{recording_id}.json"
        if not rec_file.exists():
            return _err(f"recording_id \"{recording_id}\" does not exist in recordings/")

        rec = json.loads(rec_file.read_text(encoding="utf-8"))
        old_value = rec.get(field)
        rec[field] = value if value not in (None, "null", "") else None

        _atomic_write(rec_file, rec)
        return _ok(
            "[REC~]",
            f"patched: {recording_id}  {field}: {old_value!r} → {rec[field]!r}",
        )

    # ── ADR-163: persistent playlists (per-file in data/playlists/) ──────────────
    # The first user-authored entity. kind:"user" playlists are exempt from the
    # source-URL gate; validation is structural/referential only. Items reuse the
    # ADR-154 media_key + ADR-156 span fields, so a playlist can mix whole videos,
    # concert spans, and lecdem chapters.
    @staticmethod
    def _norm_playlist_item(it: dict) -> dict:
        """Normalise a playlist item: media_key (+ start) required-ish; optional
        span/back-reference fields kept only when present."""
        out: dict[str, Any] = {"media_key": it.get("media_key")}
        for k in ("end_seconds", "recording_id", "composition_id", "raga_id", "note"):
            if it.get(k) not in (None, "", "null"):
                out[k] = it[k]
        if it.get("musician_ids"):
            out["musician_ids"] = list(it["musician_ids"])
        out["start_seconds"] = it.get("start_seconds") or 0
        return out

    def add_playlist(
        self,
        *,
        id: str,
        title: str,
        description: str | None = None,
        items: list[dict] | None = None,
        kind: str = "user",
        playlists_path: Path | None = None,
    ) -> WriteResult:
        """Create a new playlist file at playlists/{id}.json (ADR-163)."""
        if not id:
            return _err("playlist requires an id")
        if not title:
            return _err("playlist requires a title")
        pp = playlists_path or (Path(__file__).parent / "data" / "playlists")
        pp.mkdir(parents=True, exist_ok=True)
        pl_file = pp / f"{id}.json"
        if pl_file.exists():
            return _skip(f"playlist {id} already exists in playlists/")
        norm_items = []
        for it in (items or []):
            if not isinstance(it, dict) or not it.get("media_key"):
                return _err(f"playlist item missing media_key: {it!r}")
            norm_items.append(self._norm_playlist_item(it))
        playlist = {
            "id": id,
            "title": title,
            "description": description,
            "items": norm_items,
            "sources": [],
            "kind": kind or "user",
        }
        _atomic_write(pl_file, playlist)
        n = len(norm_items)
        return _ok("[PLAYLIST+]", f"added: {id} — {title} ({n} item{'' if n == 1 else 's'})")

    def patch_playlist(
        self, *, playlist_id: str, field: str, value: Any,
        playlists_path: Path | None = None,
    ) -> WriteResult:
        """Update a single scalar field on a playlist (ADR-163)."""
        if field == "id":
            return _err("id is immutable — cannot be patched")
        if field not in PATCHABLE_PLAYLIST_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a playlist\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_PLAYLIST_FIELDS))}"
            )
        pp = playlists_path or (Path(__file__).parent / "data" / "playlists")
        pl_file = pp / f"{playlist_id}.json"
        if not pl_file.exists():
            return _err(f"playlist_id \"{playlist_id}\" does not exist in playlists/")
        pl = json.loads(pl_file.read_text(encoding="utf-8"))
        old = pl.get(field)
        pl[field] = value if value not in (None, "null", "") else None
        _atomic_write(pl_file, pl)
        return _ok("[PLAYLIST~]", f"patched: {playlist_id}  {field}: {old!r} → {pl[field]!r}")

    def append_to_playlist_items(
        self, *, playlist_id: str, item: dict,
        playlists_path: Path | None = None,
    ) -> WriteResult:
        """Append one item to a playlist's items[] (ADR-163). De-dupes by
        (media_key, start_seconds)."""
        if not isinstance(item, dict) or not item.get("media_key"):
            return _err("playlist item missing media_key")
        pp = playlists_path or (Path(__file__).parent / "data" / "playlists")
        pl_file = pp / f"{playlist_id}.json"
        if not pl_file.exists():
            return _err(f"playlist_id \"{playlist_id}\" does not exist in playlists/")
        pl = json.loads(pl_file.read_text(encoding="utf-8"))
        pl.setdefault("items", [])
        norm = self._norm_playlist_item(item)
        for ex in pl["items"]:
            if (ex.get("media_key") == norm["media_key"]
                    and (ex.get("start_seconds") or 0) == (norm.get("start_seconds") or 0)):
                return _skip(f"item {norm['media_key']}@{norm.get('start_seconds', 0)} already in {playlist_id}")
        pl["items"].append(norm)
        _atomic_write(pl_file, pl)
        return _ok("[PLAYLIST+ITEM]", f"appended item to {playlist_id} ({len(pl['items'])} total)")

    def append_to_recording_segments(
        self,
        *,
        recording_id: str,
        segment: dict,
        session_index: int | None = None,
        recordings_path: Path | None = None,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Append a segment to a recording. ADR-143 §2 / §6.

        "Segment" is ADR-143 vocabulary for what the current schema calls a
        `sessions[].performances[]` entry. This method is a facade over
        `add_recording_performance`. When the recording has exactly one session
        and `session_index` is None, the method auto-targets session 1; for
        multi-session recordings, `session_index` is required.
        """
        rp = recordings_path or (Path(__file__).parent / "data" / "recordings")
        rec_file = rp / f"{recording_id}.json"
        if not rec_file.exists():
            return _err(f"recording_id \"{recording_id}\" does not exist in recordings/")

        rec = json.loads(rec_file.read_text(encoding="utf-8"))
        sessions = rec.get("sessions", [])
        if not sessions:
            return _err(f"recording \"{recording_id}\" has no sessions[] to append a segment to")
        if session_index is None:
            if len(sessions) == 1:
                session_index = sessions[0].get("session_index", 1)
            else:
                return _err(
                    f"recording \"{recording_id}\" has {len(sessions)} sessions; "
                    f"session_index is required to disambiguate the append target"
                )

        return self.add_recording_performance(
            recording_id=recording_id,
            session_index=session_index,
            performance_dict=segment,
            recordings_path=rp,
            compositions_path=compositions_path,
            ragas_path=ragas_path,
        )

    def patch_recording_segment(
        self,
        *,
        recording_id: str,
        start: str,
        field: str,
        value: Any,
        recordings_path: Path | None = None,
    ) -> WriteResult:
        """Patch a single field on a segment, selected by start timestamp. ADR-143 §2.

        `start` is the segment's `timestamp` (e.g., "00:14:32"). Searches across
        all sessions. If two segments share the start (data error), the patch
        refuses with an ambiguity message.
        """
        if field not in PATCHABLE_RECORDING_PERFORMANCE_FIELDS:
            return _err(
                f"field \"{field}\" is not patchable on a recording segment\n"
                f"       Permitted fields: {', '.join(sorted(PATCHABLE_RECORDING_PERFORMANCE_FIELDS))}"
            )

        rp = recordings_path or (Path(__file__).parent / "data" / "recordings")
        rec_file = rp / f"{recording_id}.json"
        if not rec_file.exists():
            return _err(f"recording_id \"{recording_id}\" does not exist in recordings/")

        rec = json.loads(rec_file.read_text(encoding="utf-8"))
        sessions = rec.get("sessions", [])
        matches: list[tuple[int, dict]] = []
        for sess in sessions:
            sidx = sess.get("session_index")
            for perf in (sess.get("performances") or []):
                if perf.get("timestamp") == start:
                    matches.append((sidx, perf))

        if not matches:
            return _err(
                f"no segment with start={start!r} found in recording \"{recording_id}\""
            )
        if len(matches) > 1:
            locs = ", ".join(
                f"s{sidx}/p{perf.get('performance_index')}" for sidx, perf in matches
            )
            return _err(
                f"ambiguous segment selector: start={start!r} matches {len(matches)} "
                f"segments in \"{recording_id}\" ({locs}); resolve duplicate timestamps "
                f"before patching"
            )

        sidx, perf = matches[0]
        old_value = perf.get(field)
        perf[field] = value if value not in (None, "null", "") else None

        _atomic_write(rec_file, rec)
        return _ok(
            "[SEG~]",
            f"patched: {recording_id} segment@{start}  "
            f"{field}: {old_value!r} → {perf[field]!r}",
        )

    def append_to_recording_performers(
        self,
        *,
        recording_id: str,
        performer: dict,
        session_index: int | None = None,
        recordings_path: Path | None = None,
    ) -> WriteResult:
        """Append a performer to a session's performers[]. ADR-143 §2.

        `performer` must be a dict with at least `musician_id` and `role`.
        When the recording has exactly one session and `session_index` is None,
        the method auto-targets session 1; for multi-session recordings,
        `session_index` is required.
        """
        if not isinstance(performer, dict):
            return _err("performer must be a dict with 'musician_id' and 'role'")
        if not performer.get("musician_id"):
            return _err("performer.musician_id is required")
        if not performer.get("role"):
            return _err("performer.role is required")

        rp = recordings_path or (Path(__file__).parent / "data" / "recordings")
        rec_file = rp / f"{recording_id}.json"
        if not rec_file.exists():
            return _err(f"recording_id \"{recording_id}\" does not exist in recordings/")

        rec = json.loads(rec_file.read_text(encoding="utf-8"))
        sessions = rec.get("sessions", [])
        if not sessions:
            return _err(f"recording \"{recording_id}\" has no sessions[]")

        if session_index is None:
            if len(sessions) == 1:
                session = sessions[0]
                session_index = session.get("session_index", 1)
            else:
                return _err(
                    f"recording \"{recording_id}\" has {len(sessions)} sessions; "
                    f"session_index is required"
                )
        else:
            session = next(
                (s for s in sessions if s.get("session_index") == session_index),
                None,
            )
            if session is None:
                return _err(
                    f"session_index {session_index} not found in recording \"{recording_id}\""
                )

        performers = session.setdefault("performers", [])
        # Idempotence-of-set: refuse duplicate (musician_id, role) pairs.
        for p in performers:
            if (p.get("musician_id") == performer["musician_id"]
                    and p.get("role") == performer["role"]):
                return _skip(
                    f"performer ({performer['musician_id']}, {performer['role']}) "
                    f"already present in {recording_id} session {session_index}"
                )

        performers.append({
            "musician_id": performer["musician_id"],
            "role": performer["role"],
        })

        _atomic_write(rec_file, rec)
        return _ok(
            "[PERFORMER+]",
            f"appended performer ({performer['musician_id']}, {performer['role']}) "
            f"to {recording_id} session {session_index}",
        )

    def append_to_recording_subject(
        self,
        *,
        recording_id: str,
        subject_kind: str,
        subject_id: str,
        recordings_path: Path | None = None,
    ) -> WriteResult:
        """ADR-143 §2 subject-append op — NOT SUPPORTED on top-level recordings.

        Resolved 2026-05-16 (ADR-143 amendment): subjects are a lecdem-only
        concept. They live on `musicians/*.json.lecdems[*].subjects` and are
        appended through the lecdem's owning musician chip, not through the
        recording chip's Edit form. The recording chip therefore does not
        surface subjects.* append targets.

        This method is kept (rather than deleted) so that v2 bundles authored
        against the original draft of ADR-143 — or any future caller that
        misroutes a subject append — fails with a clear, actionable message
        rather than silently writing nowhere.
        """
        valid_kinds = {"raga_ids", "composition_ids", "musician_ids"}
        if subject_kind not in valid_kinds:
            return _err(
                f"subject_kind \"{subject_kind}\" is not valid\n"
                f"       Permitted: {', '.join(sorted(valid_kinds))}"
            )
        return _err(
            f"append_to_recording_subject is not supported on top-level recordings: "
            f"subjects are a lecdem-only concept and live on "
            f"musicians/*.json.lecdems[*].subjects.{subject_kind}. "
            f"To add a subject for recording {recording_id}, locate the owning "
            f"musician's lecdem entry and append there. "
            f"(ADR-143 amendment 2026-05-16: subjects restricted to lecdems.)"
        )

    def annotate_recording(
        self,
        *,
        recording_id: str,
        note_text: str,
        source_url: str | None = None,
        added_at: str | None = None,
        recordings_path: Path | None = None,
    ) -> WriteResult:
        """Append a note to a recording's notes[]. ADR-143 §6.

        Thin facade over `add_note(entity_type='recording', ...)`.
        """
        return self.add_note(
            entity_type="recording",
            entity_id=recording_id,
            note_text=note_text,
            source_url=source_url,
            added_at=added_at,
            recordings_path=recordings_path,
        )

    def add_note(
        self,
        *,
        entity_type: str,
        entity_id: str,
        note_text: str,
        source_url: str | None = None,
        added_at: str | None = None,
        musicians_path: Path | None = None,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
        recordings_path: Path | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """
        Append a note to the notes[] array of any first-class entity. ADR-097 §7.

        entity_type: "musician" | "raga" | "composition" | "recording"
        Note shape: { text, source_url?, added_at (writer-filled if absent) }
        notes[] is strictly append-only via the bundle loop.
        """
        from datetime import datetime, timezone as tz

        VALID_ENTITY_TYPES = {"musician", "raga", "composition", "recording"}
        if entity_type not in VALID_ENTITY_TYPES:
            return _err(
                f"entity_type \"{entity_type}\" is not supported\n"
                f"       Supported: {', '.join(sorted(VALID_ENTITY_TYPES))}\n"
                f"       Note: use entity_type=\"musician\" for composers (ADR-110)"
            )
        if not note_text or not note_text.strip():
            return _err("note text cannot be empty")

        note_obj: dict = {
            "text": note_text.strip(),
            "added_at": added_at or datetime.now(tz.utc).isoformat(),
        }
        if source_url:
            note_obj["source_url"] = source_url

        if entity_type == "musician":
            mp = musicians_path or _default_musicians_path()
            nodes = _load_all_nodes(mp)
            node = next((n for n in nodes if n["id"] == entity_id), None)
            if node is None:
                return _err(f"musician_id \"{entity_id}\" does not exist in nodes[]")
            node.setdefault("notes", []).append(note_obj)
            _write_node(mp, node)
            return _ok("[NOTE+]", f"note added to musician: {entity_id}")

        if entity_type == "raga":
            cp = compositions_path or _default_compositions_path()
            rp = ragas_path or (cp.parent / "ragas")
            ragas_list = _load_all_ragas(cp, rp if rp.is_dir() else None)
            raga = next((r for r in ragas_list if r["id"] == entity_id), None)
            if raga is None:
                return _err(f"raga_id \"{entity_id}\" does not exist in ragas[]")
            raga.setdefault("notes", []).append(note_obj)
            _write_raga(cp, raga, rp if rp.is_dir() else None)
            return _ok("[NOTE+]", f"note added to raga: {entity_id}")

        if entity_type == "composition":
            cp = compositions_path or _default_compositions_path()
            comps = _load_all_compositions(cp)
            comp = next((c for c in comps if c["id"] == entity_id), None)
            if comp is None:
                return _err(f"composition_id \"{entity_id}\" does not exist in compositions[]")
            comp.setdefault("notes", []).append(note_obj)
            _write_composition(cp, comp)
            return _ok("[NOTE+]", f"note added to composition: {entity_id}")

        if entity_type == "recording":
            rp = recordings_path or (Path(__file__).parent / "data" / "recordings")
            rec_file = rp / f"{entity_id}.json"
            if not rec_file.exists():
                return _err(f"recording_id \"{entity_id}\" does not exist in recordings/")
            rec = json.loads(rec_file.read_text(encoding="utf-8"))
            rec.setdefault("notes", []).append(note_obj)
            text = json.dumps(rec, indent=2, ensure_ascii=False) + "\n"
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=rp, suffix=".tmp", delete=False
            ) as f:
                f.write(text)
                tmp_path = Path(f.name)
            os.replace(tmp_path, rec_file)
            return _ok("[NOTE+]", f"note added to recording: {entity_id}")

        return _err(f"unhandled entity_type: {entity_type}")  # unreachable

    # ── ADR-112: Hindustani Equivalent Raga (HER) write verbs ────────────────

    _HER_VALID_KINDS: frozenset[str] = frozenset({"raga_alap", "lecdem", "concert", "misc"})
    _ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")

    def add_her_raga(
        self,
        compositions_path: Path,
        *,
        id: str,
        name: str,
        source_url: str,
        source_label: str,
        aliases: list[str] | None = None,
        thaat: str | None = None,
        notes: str | None = None,
        force: bool = False,
        ragas_path: Path | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Create a Hindustani Equivalent Raga (HER) node (ADR-112).

        Writes ragas/<id>.json with tradition: "hindustani". The carnatic_equivalents
        field is set to [] here — the render pipeline derives it at build time.
        """
        if not self._ID_RE.match(id):
            return _err(
                f"--id \"{id}\" is not valid: must be lowercase letters, digits, underscore "
                "(no spaces, no uppercase)"
            )
        if not source_url:
            return _err("--source-url is required for HER ragas")

        ragas = _load_all_ragas(compositions_path, ragas_path)
        existing_ids = {r["id"] for r in ragas}

        if id in existing_ids:
            if not force:
                return _skip(f"{id} already exists in ragas[]")
            # force mode: overwrite
            _rp = ragas_path or _default_ragas_path()
            raga_file = _raga_file(_rp, id) if _rp.is_dir() else None
            if raga_file and raga_file.exists():
                existing = json.loads(raga_file.read_text(encoding="utf-8"))
                if existing.get("tradition") != "hindustani":
                    return _err(
                        f"{id} already exists with tradition \"{existing.get('tradition')}\"; "
                        "--force only overwrites existing HER entries"
                    )

        raga: dict[str, Any] = {
            "id":                   id,
            "name":                 name,
            "tradition":            "hindustani",
            "aliases":              aliases or [],
            "melakarta":            None,
            "parent_raga":          None,
            "is_melakarta":         False,
            "thaat":                thaat,
            "carnatic_equivalents": [],
            "sources":              [{"url": source_url, "label": source_label}],
        }
        if notes is not None:
            raga["notes"] = notes

        if id in existing_ids:
            _write_raga(compositions_path, raga, ragas_path)
        else:
            _append_raga(compositions_path, raga, ragas_path)

        return _ok(
            "[HER+]",
            f"added HER: {id} — \"{name}\"  tradition: hindustani  thaat: {thaat}"
        )

    def link_her(
        self,
        compositions_path: Path,
        *,
        carnatic_raga_id: str,
        her_id: str,
        ragas_path: Path | None = None,
        graph_path: Path | None = None,
    ) -> WriteResult:
        """Append her_id to a Carnatic raga's hindustani_equivalents array (ADR-112).

        Idempotent: does nothing if her_id is already listed.
        Validates: both raga ids must exist; her_id must be tradition == "hindustani".
        """
        ragas = _load_all_ragas(compositions_path, ragas_path)
        raga_by_id = {r["id"]: r for r in ragas}

        if carnatic_raga_id not in raga_by_id:
            return _err(f"--carnatic-raga \"{carnatic_raga_id}\" does not exist in ragas[]")
        if her_id not in raga_by_id:
            return _err(f"--her \"{her_id}\" does not exist in ragas[]")

        her_raga = raga_by_id[her_id]
        if her_raga.get("tradition") != "hindustani":
            return _err(
                f"--her \"{her_id}\" has tradition \"{her_raga.get('tradition', 'carnatic')}\"; "
                "only ragas with tradition == \"hindustani\" can be linked as HERs"
            )

        car_raga = raga_by_id[carnatic_raga_id]
        equivalents: list[str] = car_raga.setdefault("hindustani_equivalents", [])

        if her_id in equivalents:
            return _skip(f"{her_id} is already in {carnatic_raga_id}.hindustani_equivalents")

        equivalents.append(her_id)
        _write_raga(compositions_path, car_raga, ragas_path)

        # Back-fill the reverse link on the HER raga so source files are bidirectionally
        # consistent without requiring a render cycle (render-time derive_carnatic_equivalents
        # remains a safety net for any files created before this fix).
        car_equivalents: list[str] = her_raga.setdefault("carnatic_equivalents", [])
        if carnatic_raga_id not in car_equivalents:
            car_equivalents.append(carnatic_raga_id)
            _write_raga(compositions_path, her_raga, ragas_path)

        return _ok(
            "[HER-LINK+]",
            f"linked: {carnatic_raga_id}.hindustani_equivalents ← {her_id}  "
            f"(back-filled: {her_id}.carnatic_equivalents ← {carnatic_raga_id})"
        )

    def add_her_recording(
        self,
        musicians_path: Path,
        *,
        musician_id: str,
        url: str,
        label: str,
        raga_id: str,
        kind: str,
        compositions_path: Path | None = None,
        ragas_path: Path | None = None,
    ) -> WriteResult:
        """Add an HER YouTube recording to a musician's youtube[] array (ADR-112).

        Bypasses the composition requirement. raga_id must resolve to a raga with
        tradition == "hindustani". kind must be one of: raga_alap, lecdem, concert, misc.
        """
        if kind not in self._HER_VALID_KINDS:
            return _err(
                f"kind must be one of {tuple(sorted(self._HER_VALID_KINDS))} for HER recordings; "
                f"got '{kind}'"
            )

        video_id = _yt_video_id(url)
        if not video_id:
            return _err(f"could not extract 11-char video ID from URL: {url}")

        nodes = _load_all_nodes(musicians_path)
        known_musician_ids = {n["id"] for n in nodes}

        if musician_id not in known_musician_ids:
            return _err(f"musician_id \"{musician_id}\" does not exist in nodes[]")

        # Validate raga_id resolves to a hindustani raga
        _cp = compositions_path or _default_compositions_path()
        _rp = ragas_path or _default_ragas_path()
        all_ragas = _load_all_ragas(_cp, _rp)
        raga_by_id = {r["id"]: r for r in all_ragas}

        if raga_id not in raga_by_id:
            return _err(
                f"--raga-id \"{raga_id}\" does not exist in ragas[]\n"
                f"       Run add-her before referencing it here."
            )
        her_raga = raga_by_id[raga_id]
        if her_raga.get("tradition") != "hindustani":
            return _err(
                f"--raga-id \"{raga_id}\" has tradition "
                f"\"{her_raga.get('tradition', 'carnatic')}\"; "
                "add-her-recording requires a raga with tradition == \"hindustani\""
            )

        node = next((n for n in nodes if n["id"] == musician_id), None)
        if node is None:
            return _err(f"musician_id \"{musician_id}\" not found in musicians")

        # Duplicate detection
        for yt in node.get("youtube", []):
            if _yt_video_id(yt.get("url", "")) == video_id:
                return _skip(f"video_id {video_id} already in {musician_id}.youtube[]")

        entry: dict[str, Any] = {
            "url":     url,
            "label":   label,
            "raga_id": raga_id,
            "kind":    kind,
        }

        if "youtube" not in node:
            node["youtube"] = []
        node["youtube"].append(entry)

        _write_node(musicians_path, node)
        return _ok(
            "[HER-YT+]",
            f"appended to {musician_id}: \"{label}\"  raga: {raga_id}  kind: {kind}"
        )

