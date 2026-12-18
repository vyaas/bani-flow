#!/usr/bin/env python3
"""Read-only preview for importing a loosely-structured concert YouTube video.

The deterministic half of the `bani-librarian-misc` workflow:
  * fetch / load YouTube metadata (yt-dlp JSON)
  * parse a loosely-structured (non-Vaak) description: performer lines in
    several formats and free-prose timestamped track lines
  * match every parsed entity against the current knowledge graph, reporting
    exact matches AND all close candidates (never silently picking one)
  * suggest raga-compatible catalog compositions when a composition title does
    not match, and flag likely false friends (same/similar title, wrong raga)
  * find duplicate / near-duplicate recordings
  * print a consolidated Markdown review report

It NEVER writes to the database. Approval and all writes are handled separately
by the librarian workflow.

Usage:
    python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py <youtube-url>
    python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py <url> --metadata-file /tmp/meta.json
    python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py <url> --json
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from carnatic.graph_api import CarnaticGraph  # noqa: E402

DATA_DIR = ROOT / "carnatic" / "data"
GRAPH_PATH = DATA_DIR / "graph.json"
TALAS_PATH = DATA_DIR / "talas.json"

try:
    from carnatic.render.roles import PERFORMER_ROLES
except Exception:  # pragma: no cover - defensive fallback
    PERFORMER_ROLES = (
        "vocal", "violin", "viola", "veena", "flute", "mridangam", "ghatam",
        "kanjira", "morsing", "tanpura", "tampura", "nadaswaram", "tavil",
        "harmonium",
    )

# ── normalisation / similarity ────────────────────────────────────────────────

def norm(s: str) -> str:
    """Lowercase, strip diacritics and punctuation, collapse whitespace."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def phonetic_key(s: str) -> str:
    """Loose transliteration key for common Indian-English spelling variants."""
    s = norm(s)
    for a, b in (
        ("ksh", "ks"), ("sh", "s"), ("ch", "c"), ("th", "t"),
        ("bh", "b"), ("dh", "d"), ("gh", "g"), ("kh", "k"),
        ("ph", "p"), ("jh", "j"), ("zh", "l"), ("w", "v"),
        ("x", "ks"),
    ):
        s = s.replace(a, b)
    s = re.sub(r"(.)\1+", r"\1", s)
    return s.replace(" ", "")


def key_similarity(qn: str, qphon: str, candidate: str) -> tuple[float, str]:
    kn = norm(candidate)
    if not qn or not kn:
        return 0.0, "none"
    if qn == kn:
        return 1.0, "exact"
    if qn.replace(" ", "") == kn.replace(" ", ""):
        return 0.99, "exact (spacing)"
    ratio = difflib.SequenceMatcher(None, qn, kn).ratio()
    if len(qn) >= 3 and (qn in kn or kn in qn):
        ratio = max(ratio, 0.78 + 0.2 * (min(len(qn), len(kn)) / max(len(qn), len(kn))))
    if qphon and qphon == phonetic_key(candidate):
        ratio = max(ratio, 0.90)
        return ratio, "phonetic"
    return ratio, "similar"


def match_candidates(query: str, pool: list[dict], *, threshold: float = 0.72,
                     top: int = 8) -> dict:
    """Match query against pool entries.

    Each pool entry: {"id", "label", "keys": [...], "meta": {...}}
    Returns exact matches, all close candidates above threshold, and a status.
    """
    raw = (query or "").strip()
    qn = norm(raw)
    if not qn:
        return {"query": raw, "status": "NONE", "exact": [], "close": [], "resolved_id": None}
    # Short queries (e.g. "Sri", "Adi") need a stricter close threshold.
    th = max(threshold, 0.80) if len(qn) <= 4 else threshold
    qphon = phonetic_key(raw)
    best: dict[str, dict] = {}
    for entry in pool:
        keys = [entry.get("id", ""), entry.get("label", "")] + list(entry.get("keys", []))
        best_score, best_type, best_key = 0.0, "none", ""
        for k in keys:
            if not k:
                continue
            score, kind = key_similarity(qn, qphon, k)
            if score > best_score:
                best_score, best_type, best_key = score, kind, k
        if best_score <= 0:
            continue
        cand = {
            "id": entry.get("id"),
            "label": entry.get("label"),
            "score": round(best_score, 3),
            "match_type": best_type,
            "matched_key": best_key,
            "meta": entry.get("meta", {}),
        }
        prev = best.get(cand["id"])
        if prev is None or cand["score"] > prev["score"]:
            best[cand["id"]] = cand
    all_cands = sorted(best.values(), key=lambda x: (-x["score"], x["id"]))
    exact = [c for c in all_cands if c["score"] >= 0.99]
    close = [c for c in all_cands if c["score"] < 0.99 and c["score"] >= th]
    weak = [c for c in all_cands if c["score"] < th and c["score"] >= 0.45]
    if len(exact) > 1:
        status = "AMBIGUOUS"
        resolved = None
    elif len(exact) == 1:
        status = "EXACT"
        resolved = exact[0]["id"]
    elif close:
        status = "CLOSE"
        resolved = None
    else:
        status = "MISSING"
        resolved = None
    return {
        "query": raw,
        "status": status,
        "exact": exact,
        "close": close[:top],
        "close_total": len(close),
        "weak": weak[:3],
        "resolved_id": resolved,
    }


# ── pools loaded from the graph ───────────────────────────────────────────────

def load_pools(g: CarnaticGraph) -> dict[str, list[dict]]:
    musicians: list[dict] = []
    composer_counts = Counter()
    for comp in g.get_all_compositions():
        composer_counts[comp.get("composer_id")] += 1

    for m in g.get_all_musicians():
        meta = {
            "instrument": m.get("instrument"),
            "era": m.get("era"),
            "compositions": composer_counts.get(m["id"], 0),
        }
        musicians.append({
            "id": m["id"],
            "label": m.get("label", m["id"]),
            "keys": [m["id"], m.get("label", "")] + list(m.get("aliases", []) or []),
            "meta": meta,
        })

    ragas: list[dict] = []
    for r in g.get_all_ragas():
        meta = {
            "name": r.get("name"),
            "aliases": r.get("aliases", []),
            "melakarta": r.get("melakarta"),
            "parent_raga": r.get("parent_raga"),
            "is_melakarta": r.get("is_melakarta"),
        }
        ragas.append({
            "id": r["id"],
            "label": r.get("name", r["id"]),
            "keys": [r["id"], r.get("name", "")] + list(r.get("aliases", [])),
            "meta": meta,
        })

    compositions: list[dict] = []
    for c in g.get_all_compositions():
        meta = {
            "title": c.get("title"),
            "composer_id": c.get("composer_id"),
            "raga_id": c.get("raga_id"),
            "tala": c.get("tala"),
        }
        compositions.append({
            "id": c["id"],
            "label": c.get("title", c["id"]),
            "keys": [c["id"], c.get("title", "")] + list(c.get("aliases", []) or []),
            "meta": meta,
        })

    talas: list[dict] = []
    tala_aliases = {
        "adi": ["adi"],
        "rupakam": ["rupaka", "rupakam"],
        "misra_capu": ["misra chapu", "mishra chapu", "misra_chapu"],
        "khanda_capu": ["khanda chapu", "khanda_chapu"],
        "tisra_triputa": ["tisra triputa", "thisra triputa", "tishra triputa"],
        "ata": ["ata", "ata tala"],
        "deshadi": ["deshadi", "desadi"],
        "misra_jhampa": ["misra jhampa"],
        "khanda_ekam": ["khanda ekam"],
        "khanda_triputa": ["khanda triputa"],
        "khanda_jhampa": ["khanda jhampa"],
        "misra_ekam": ["misra ekam"],
        "tisra_ekam": ["tisra ekam", "thisra ekam"],
        "tisra_jhampa": ["tisra jhampa"],
        "misra_jathi_ata": ["misra jathi ata", "misra jati ata", "madhyadi"],
    }
    if TALAS_PATH.exists():
        for t in json.loads(TALAS_PATH.read_text(encoding="utf-8")).get("talas", []):
            extra = tala_aliases.get(t["id"], [])
            talas.append({
                "id": t["id"],
                "label": t.get("label", t["id"]),
                "keys": [t["id"], t.get("label", "")] + extra,
                "meta": {"search_terms": t.get("searchTerms", "")},
            })

    return {
        "musicians": musicians,
        "composers": musicians,
        "ragas": ragas,
        "compositions": compositions,
        "talas": talas,
    }


# ── YouTube metadata ──────────────────────────────────────────────────────────

def video_id_from_url(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else None


def fetch_metadata(url: str) -> dict:
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        venv = ROOT / ".bani-flow" / "bin" / "yt-dlp"
        if not venv.exists():
            venv = ROOT / ".venv" / "bin" / "yt-dlp"
        if venv.exists():
            yt_dlp = str(venv)
    if not yt_dlp:
        raise RuntimeError(
            "yt-dlp not found. Activate the project venv "
            "(source .bani-flow/bin/activate) and retry, or pass --metadata-file."
        )
    cmd = [yt_dlp, "--dump-single-json", "--skip-download", url]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        raise RuntimeError(
            "yt-dlp failed. Save metadata manually with\n"
            f"  yt-dlp --dump-single-json --skip-download '{url}' > /tmp/meta.json\n"
            f"and re-run with --metadata-file /tmp/meta.json\nstderr: {proc.stderr[-800:]}"
        )
    return json.loads(proc.stdout)


# ── description parsing: loose / unstructured ─────────────────────────────────

ROLE_ALIASES = {
    "vocal": "vocal",
    "vocals": "vocal",
    "vocalist": "vocal",
    "singer": "vocal",
    "lead vocal": "vocal",
    "vocal support": "vocal_support",
    "vocal-support": "vocal_support",
    "vocal & gejjal": "vocal",
    "vocal and gejjal": "vocal",
    "violin": "violin",
    "violin support": "violin",
    "violin accompaniment": "violin",
    "viola": "viola",
    "veena": "veena",
    "veenai": "veena",
    "flute": "flute",
    "bansuri": "flute",
    "mridangam": "mridangam",
    "mrídangam": "mridangam",
    "mrdangam": "mridangam",
    "mridangist": "mridangam",
    "ghatam": "ghatam",
    "ghatam artist": "ghatam",
    "morsing": "morsing",
    "morsingh": "morsing",
    "kanjira": "kanjira",
    "khanjira": "kanjira",
    "tampura": "tampura",
    "tanpura": "tampura",
    "tambura": "tampura",
    "nattuvanar": "nattuvanar",
    "nattuvangam": "nattuvanar",
    "saxophone": "saxophone",
    "mandolin": "mandolin",
    "clarinet": "clarinet",
    "harmonium": "harmonium",
    "tabla": "tabla",
    "vocal ​support": "vocal_support",
}

# Roles accepted even though absent from roles.py (existing recording convention).
ROLE_CONVENTIONS = {"vocal_support"}

MANODHARMA_WORDS = {
    "alapana", "alapana sketch", "ragam", "raga alapana", "alapana ragam",
    "thanam", "tanam", "tana", "ragam tanam", "ragam thanam",
    "ragam thanam pallavi", "pallavi",
}

ITEM_TYPE_PATTERNS = [
    (r"slokam|sloka|shlokam|shloka", "sloka"),
    (r"viruttam|virutham", "viruttam"),
    (r"thiruppugazh|tiruppugazh|tirupugaz", "thiruppugazh"),
    (r"gitam|geetham|gītam", "gitam"),
    (r"varnam|varṇam|varnam|varnām", "varnam"),
    (r"svarajati|swarajati|swarajathi|svarajathi", "swarajathi"),
    (r"kriti|krithi|kirtana|keertana|kirtanam", "kriti"),
    (r"padam|padām", "padam"),
    (r"javali|jāvali", "javali"),
    (r"thillana|tillana", "thillana"),
    (r"bhajan|bhajana", "bhajan"),
    (r"mangalam", "mangalam"),
    (r"pallavi", "pallavi"),
    (r"ragamalika|ragamalikā", "ragamalika"),
]

TALA_QUALIFIERS = {
    "tisra", "thisra", "trisra", "chatusra", "catusra", "chaturasra",
    "misra", "mishra", "khanda", "khandam", "sankeerna", "sankirna",
}

# Timestamp line: optional separator after the timestamp (Vaak uses a dash,
# free-form descriptions often just put whitespace).
TRACK_RE = re.compile(r"^\s*(?:\d{1,2}:\d{2}(?::\d{2})?)\s*(?:[-–—:|]\s*)?(.+?)\s*$")
TRACK_TS_RE = re.compile(r"^\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*(?:[-–—:|]\s*)?(.+?)\s*$")

# Performer lines: "Name - Role", "Name-Role", "Name – Role", "Role: Name(s)"
PERF_LINE_RE = re.compile(
    r"^\s*[-*•]?\s*(?P<left>[^:–—=\-\n]{2,90}?)\s*(?::|–|—|-|=)\s*(?P<right>.+?)\s*$"
)

RAGA_CLAUSE_RE = re.compile(
    r"(?:\bin\s+)?(?:\bvivaadi\s+|\bvivadi\s+)?\bragam?\b\s*[:=\-]?\s*"
    r"(?P<val>[^,;()]+?)"
    r"(?=\s*(?:,|;|\.|$|\band\b|\bfollowed\b|\bin\s+raga\b|\btal(?:a|am)\b))",
    re.I,
)
TALA_CLAUSE_RE = re.compile(
    r"\btal(?:a|am|aam)\b\s*[:=\-]?\s*(?P<val>[^,;()]+?)"
    r"(?=\s*(?:,|;|\.|$|\band\b))",
    re.I,
)
TALA_PREFIX_RE = re.compile(
    r"\bin\s+(?P<val>[A-Za-z][A-Za-z ]{1,40}?)\s+tal(?:a|am)\b", re.I
)
COMPOSER_CLAUSE_RE = re.compile(
    r"\b(?:composed\s+by|composition\s+by|composer\s*[:\-]?)\s*"
    r"(?P<val>[A-Z][A-Za-z.'’\- ]{1,60}?)"
    r"(?=\s*(?:,|;|\.|$|\bin\b|\bfor\b))",
    re.I,
)
TANI_RE = re.compile(
    r"\b(?:and\s+)?(?:followed\s+by\s+)?(?:a\s+)?tani\s+avart(?:h)?anam\b", re.I
)
NADAI_RE = re.compile(
    r"\b(?:tisra|thisra|trisra|chatusra|catusra|misra|mishra|khanda|sankeerna|sankirna)"
    r"\s+nadai\b", re.I
)
KALAI_RE = re.compile(r"\b(?:\d+|half|two|one)\s+kalai\b", re.I)

PERFORMER_PROSE_BAN = ("followed by", "raga ", "tala ", "http", "#")


def json_escape_8bit(value: str) -> str:
    return value.replace("\u200b", "")


def canonical_role(raw: str) -> tuple[str, bool]:
    key = norm(raw)
    if key in ROLE_ALIASES:
        return ROLE_ALIASES[key], True
    # Allow descriptive words like "accompaniment"/"support" around a role.
    stripped = re.sub(r"\b(artist|artiste|player|accompaniment|accompanist|support)\b",
                      " ", key)
    stripped = " ".join(stripped.split())
    if stripped in ROLE_ALIASES:
        return ROLE_ALIASES[stripped], True
    return key.replace(" ", "_"), False


def split_timestamp(ts: str) -> tuple[str, int]:
    parts = [int(p) for p in ts.split(":")]
    if len(parts) == 2:
        secs = parts[0] * 60 + parts[1]
    else:
        secs = parts[0] * 3600 + parts[1] * 60 + parts[2]
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}", secs


def split_names(text: str) -> list[str]:
    text = re.sub(r"\([^)]*\)", " ", text)
    parts = re.split(r"\s*(?:&|,|\band\b|\bwith\b)\s*", text, flags=re.IGNORECASE)
    out = []
    for p in parts:
        p = p.strip(" .;:-–—")
        if p and p.lower() not in ("unknown", "not known"):
            out.append(p)
    if not out and text.strip(" .;").lower() in ("unknown", "not known"):
        out.append("Unknown")
    return out


def is_track_line(line: str) -> bool:
    return bool(TRACK_TS_RE.match(line))


def parse_performers(description: str, track_lines: set[str]) -> list[dict]:
    performers: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for line in description.splitlines():
        raw = line.strip()
        if not raw or raw in track_lines or is_track_line(raw):
            continue
        if raw.startswith("#") or len(raw) > 180:
            continue
        m = PERF_LINE_RE.match(raw)
        if not m:
            continue
        left, right = m.group("left").strip(), m.group("right").strip()
        role_raw = None
        names_text = None
        left_role, left_ok = canonical_role(left)
        right_role, right_ok = canonical_role(right)
        if left_ok and not right_ok:
            role_raw, names_text = left, right
        elif right_ok and not left_ok:
            role_raw, names_text = right, left
        elif left_ok and right_ok:
            # Both sides look like roles — ambiguous, skip.
            continue
        else:
            continue
        if len(names_text) > 140 or names_text.lower().startswith(("http", "#", "@")):
            continue
        if any(b in names_text.lower() for b in PERFORMER_PROSE_BAN):
            continue
        role, _ = canonical_role(role_raw)
        for raw_name in split_names(names_text):
            if len(raw_name.split()) > 8:
                continue
            key = (raw_name.lower(), role)
            if key in seen:
                continue
            seen.add(key)
            role_valid = role in PERFORMER_ROLES
            role_note = None
            if not role_valid and role in ROLE_CONVENTIONS:
                role_valid = True
                role_note = f"`{role}` is an existing recording convention but absent from roles.py — confirm"
            performers.append({
                "raw_name": raw_name,
                "role": role,
                "role_raw": role_raw.strip(),
                "role_valid": role_valid,
                "role_note": role_note,
            })
    return performers


def strip_leading_item_type(text: str) -> tuple[str | None, str]:
    t = text.strip(" ,;:.-–—")
    for pattern, name in ITEM_TYPE_PATTERNS:
        m = re.match(rf"^(?:a\s+|the\s+)?({pattern})\b[\s:,\-–—]*", t, re.I)
        if m:
            return name, t[m.end():].strip()
    return None, t


def _remove_span(text: str, start: int, end: int) -> str:
    return (text[:start] + " " + text[end:]).strip()


def normalize_tala_capture(val: str, pools: dict[str, list[dict]]) -> dict:
    """Split tala modifiers (nadai/kalai/qualifier) into notes and return tala_raw."""
    v = (val or "").strip(" .;:-–—")
    notes: list[str] = []
    flags: list[str] = []
    source = v

    # Remove nadai / kalai phrases, keeping them in notes.
    def _keep_note(mm):
        notes.append(mm.group(0).strip())
        return " "
    v = NADAI_RE.sub(_keep_note, v)
    v = KALAI_RE.sub(_keep_note, v)
    v = re.sub(r"\s+", " ", v).strip(" ,;-–—")

    known = set()
    for t in pools["talas"]:
        known.add(norm(t["id"]))
        known.add(norm(t.get("label", "")))
        for k in t.get("keys", []):
            known.add(norm(k))

    if norm(v) not in known:
        parts = v.split()
        if len(parts) >= 2 and norm(parts[0]) in TALA_QUALIFIERS:
            base = " ".join(parts[1:])
            if norm(base) in known:
                notes.append(f"tala qualifier '{parts[0]}' (source: {source})")
                flags.append("tala qualifier moved to notes; verify")
                v = base
    return {"tala_raw": v or None, "tala_source": source, "notes": notes, "flags": flags}


def extract_raga_clause(work: str):
    """Return (raga_raw, work_without_clause, notes, flags) from free text."""
    notes: list[str] = []
    flags: list[str] = []
    for m in RAGA_CLAUSE_RE.finditer(work):
        val = m.group("val").strip(" ,;-–—")
        nv = norm(val)
        if not nv or nv in MANODHARMA_WORDS:
            continue
        if any(w in nv for w in ("followed by", "alapana", "thanam", "tanam")):
            continue
        matched_text = m.group(0)
        if re.search(r"\bviva+i?di\b", matched_text, re.I):
            notes.append("source describes raga as vivaadi")
        raga_raw = val
        return raga_raw, _remove_span(work, m.start(), m.end()), notes, flags
    return None, work, notes, flags


def extract_tala_clause(work: str, pools: dict[str, list[dict]]):
    m = TALA_CLAUSE_RE.search(work)
    fallback = False
    if not m:
        m = TALA_PREFIX_RE.search(work)
        fallback = True
    if not m:
        return None, work, [], []
    val = m.group("val").strip()
    if fallback and norm(val) not in {norm(k) for t in pools["talas"] for k in t.get("keys", [])}:
        return None, work, [], []
    info = normalize_tala_capture(val, pools)
    work = _remove_span(work, m.start(), m.end())
    return info["tala_raw"], work, info["notes"], info["flags"]


def extract_composer_clause(work: str) -> tuple[str | None, str]:
    m = COMPOSER_CLAUSE_RE.search(work)
    if not m:
        return None, work
    val = m.group("val").strip(" ,;-–—")
    work = _remove_span(work, m.start(), m.end())
    return val or None, work


def clean_composition_text(text: str) -> str:
    t = re.sub(r"\s+", " ", text)
    t = re.sub(r"\s*[,;:]\s*", " ", t)
    t = t.strip(" .;:-–—")
    t = re.sub(r"^(?:and|with|in|of)\s+", "", t, flags=re.I)
    t = t.strip(" .;:-–—")
    return t


def parse_track_general(track_num: int, ts: str, raw: str,
                        pools: dict[str, list[dict]]) -> dict:
    timestamp, offset = split_timestamp(ts)
    notes: list[str] = []
    flags: list[str] = []

    result = {
        "performance_index": track_num,
        "timestamp": timestamp,
        "offset_seconds": offset,
        "raw_line": f"{ts} - {raw}",
        "raw_text": raw,
        "kind": "composition",
        "type": None,
        "item_type_raw": None,
        "raga_raw": None,
        "composition_raw": None,
        "composer_raw": None,
        "tala_raw": None,
        "tala_source": None,
        "display_title": None,
        "notes": notes,
        "flags": flags,
        "matches": {},
    }

    parens = [p.strip() for p in re.findall(r"\(([^)]*)\)", raw or "") if p.strip()]
    for p in parens:
        notes.append(p)
    body = re.sub(r"\s*\([^)]*\)\s*", " ", raw or "")
    body = re.sub(r"\s+", " ", body).strip(" ,;:.-–—")

    # Composer may be stated inside a parenthetical note.
    composer_paren = None
    for p in parens:
        m = re.search(
            r"\b(?:composed\s+by|composition\s+by|composer)\s*[:\-]?\s*"
            r"([A-Z][A-Za-z.'’\- ]{1,60})",
            p,
            re.I,
        )
        if m:
            composer_paren = m.group(1).strip(" ,.;")
            break

    # Standalone tani avartanam / announcements.
    body_n = norm(body)
    if body_n.startswith("tani avart") or body_n == "tani":
        result["kind"] = "tani"
        result["type"] = "tani"
        result["display_title"] = "Tani Avarthanam"
        tala_raw, work, t_notes, t_flags = extract_tala_clause(body, pools)
        result["tala_raw"] = tala_raw
        notes.extend(t_notes)
        flags.extend(t_flags)
        extra = clean_composition_text(work)
        if extra and norm(extra) not in ("tani avartanam",):
            notes.append(f"unparsed text: {extra}")
            flags.append("extra text after tani avartanam; verify")
        return result
    if body_n and any(body_n.startswith(k) for k in
                      ("announcement", "speech", "welcome", "tuning", "vote of thanks")):
        result["kind"] = "misc"
        result["type"] = "misc"
        result["display_title"] = raw.strip()
        return result

    # Ragamalika segment with no single raga.
    ragamalika_explicit = "ragamalika" in body_n

    # 1. Raga clause
    raga_raw, work, r_notes, r_flags = extract_raga_clause(body)
    notes.extend(r_notes)
    flags.extend(r_flags)

    # 2. Tala clause
    tala_raw, work, t_notes, t_flags = extract_tala_clause(work, pools)
    tala_source = None
    if tala_raw:
        # recover the source phrase for notes when qualifiers were split
        m_t = TALA_CLAUSE_RE.search(body) or TALA_PREFIX_RE.search(body)
        if m_t:
            tala_source = m_t.group("val").strip()
    notes.extend(t_notes)
    flags.extend(t_flags)

    # 3. Tani avartanam mentioned in a combined line
    if TANI_RE.search(work):
        work = TANI_RE.sub(" ", work)
        notes.append("source mentions tani avartanam in the same line/timestamp")
        flags.append("tani avartanam combined with composition under one timestamp; split when timing known")

    # 4. Composer clause
    composer_body, work = extract_composer_clause(work)
    composer_raw = composer_paren or composer_body
    if composer_paren and composer_body and norm(composer_paren) != norm(composer_body):
        flags.append(f"two different composer spellings in source: '{composer_paren}' vs '{composer_body}'")
    if not composer_raw and re.search(r"\btuned\s+by\b", body, re.I):
        notes.append("source says 'tuned by'; kept as note, not composer_id")

    # 5. Leading item type and prelude (alapana followed by composition)
    work = clean_composition_text(work)
    item_type, work = strip_leading_item_type(work)
    if item_type and re.search(r"\bfollowed\s+by\b", work, re.I):
        combined_prefix = item_type
        work = re.sub(r"^\s*followed\s+by\s+", "", work, flags=re.I)
        notes.append(
            f"source: {combined_prefix} followed by composition (combined under one timestamp)"
        )
        flags.append(
            f"combined {combined_prefix} + composition under one timestamp; verify whether to split"
        )
        item_type = None
    # Any remaining 'followed by' after a leading item type just joins clauses.
    work = re.sub(r"\bfollowed\s+by\b", " ", work, flags=re.I)

    prelude_alapana = False
    m_pre = re.match(
        r"^(?:raga\s+)?(?:alapana(\s+sketch)?|ragam|thanam|tanam)"
        r"(?:\s+(?:followed\s+by|and))?\s*",
        work,
        re.I,
    )
    if m_pre:
        prelude_word = norm(m_pre.group(0))
        if "alapana" in prelude_word or "ragam" in prelude_word:
            prelude_alapana = True
            notes.append("source includes raga alapana before the composition (no separate timestamp)")
        elif "thanam" in prelude_word or "tanam" in prelude_word:
            prelude_alapana = True
            notes.append("source includes thanam before the composition (no separate timestamp)")
        flags.append("prelude + composition combined under one timestamp; verify whether to split")
        work = work[m_pre.end():]
    work = clean_composition_text(work)

    # If the remaining text still contains an item keyword followed by the title
    # (e.g. "kriti janani nata jana"), strip a redundant leading keyword once more.
    if not item_type:
        item_type2, work2 = strip_leading_item_type(work)
        if item_type2 and work2:
            item_type = item_type2
            work = work2

    comp_raw = work or None

    # Ragamalika handling: no single raga.
    if ragamalika_explicit and not raga_raw:
        raga_raw = "Ragamalika"
        result["kind"] = "ragamalika"
        notes.append("ragamalika: use placeholder raga_id `ragamalika` (ADR-210 convention)")
    elif ragamalika_explicit:
        result["kind"] = "ragamalika"

    # Chooses manodharma when there is no composition but a raga/alapana.
    if not comp_raw:
        if raga_raw:
            if item_type in ("sloka", "viruttam", "ragamalika"):
                pass
            else:
                # Single raga token with no composition = alapana/prelude.
                body_has_manodharma = bool(re.search(r"\b(alapana|ragam|thanam|tanam)\b", body, re.I))
                if prelude_alapana or body_has_manodharma or norm(body) == norm(raga_raw):
                    result["kind"] = "manodharma"
                    result["type"] = "thanam" if re.search(r"\b(thanam|tanam)\b", body, re.I) else "alapana"
                    result["raga_raw"] = raga_raw
                    result["tala_raw"] = tala_raw
                    result["display_title"] = f"{raga_raw} — {'Thanam' if result['type'] == 'thanam' else 'Alapana'}"
                    notes.append("single raga segment: interpreted as alapana/manodharma; verify")
                    return result
        # No raga either: treat as misc.
        result["kind"] = "misc"
        result["type"] = "misc"
        result["display_title"] = raw.strip()
        return result

    # Standard composition / sloka / varnam / etc.
    result["raga_raw"] = raga_raw
    result["composition_raw"] = comp_raw
    result["composer_raw"] = composer_raw
    result["tala_raw"] = tala_raw
    result["tala_source"] = tala_source
    result["item_type_raw"] = item_type
    if ragamalika_explicit:
        result["kind"] = "ragamalika"
    elif item_type == "pallavi":
        result["kind"] = "pallavi"
        result["type"] = "pallavi"
    elif item_type in ("sloka", "viruttam"):
        result["type"] = item_type
    elif item_type in ("varnam", "swarajathi", "gitam", "thillana", "padam", "javali", "bhajan", "mangalam"):
        result["type"] = item_type
    else:
        result["type"] = "kriti"

    if result["kind"] == "pallavi":
        line = comp_raw
        notes.insert(0, f"pallavi line: {line}")
        result["display_title"] = f"{raga_raw or 'Raga'} — Pallavi: {line}"
    else:
        result["display_title"] = comp_raw
    return result


def parse_description_general(description: str, pools: dict[str, list[dict]]) -> dict:
    description = json_escape_8bit(description or "")
    lines = description.splitlines()
    track_matches: list[tuple[str, str]] = []
    track_line_set: set[str] = set()
    for line in lines:
        m = TRACK_TS_RE.match(line.strip())
        if m:
            track_matches.append((m.group(1), m.group(2)))
            track_line_set.add(line.strip())
    performers = parse_performers(description, track_line_set)
    performances = [
        parse_track_general(i, ts, raw, pools)
        for i, (ts, raw) in enumerate(track_matches, 1)
    ]
    return {"performers": performers, "performances": performances}


# ── matching + recording similarity ───────────────────────────────────────────

def resolve_track_matches(track: dict, pools: dict[str, list[dict]]) -> None:
    matches: dict[str, dict] = {}

    if track.get("raga_raw"):
        r = match_candidates(track["raga_raw"], pools["ragas"])
        if track.get("kind") == "ragamalika" or norm(track["raga_raw"]) == "ragamalika":
            r["status"] = "SPECIAL"
            r["resolved_id"] = "ragamalika" if any(
                c.get("id") == "ragamalika" for c in r.get("exact", [])
            ) else None
            r["note"] = ("ragamalika: use placeholder raga_id `ragamalika` "
                         "(no single raga applies; ADR-210 convention)")
        elif "/" in track["raga_raw"]:
            parts = [p.strip() for p in track["raga_raw"].split("/") if p.strip()]
            sub = [match_candidates(p, pools["ragas"]) for p in parts]
            r = {
                "query": track["raga_raw"],
                "status": "AMBIGUOUS" if any(s["status"] == "MISSING" for s in sub) else "EXACT",
                "exact": [c for s in sub for c in s["exact"]],
                "close": [c for s in sub for c in s["close"]],
                "resolved_id": sub[0]["resolved_id"] if len(sub) == 1 else None,
                "note": "source gives slash-separated raga variants",
            }
        matches["raga"] = r

    context_raga = (matches.get("raga") or {}).get("resolved_id")
    raga_guess = context_raga
    if not raga_guess:
        rmatch = matches.get("raga") or {}
        if rmatch.get("status") == "CLOSE" and rmatch.get("close"):
            top = rmatch["close"][0]
            if top.get("score", 0) >= 0.90:
                raga_guess = top["id"]

    if track.get("composition_raw"):
        raw = track["composition_raw"]
        m = match_candidates(raw, pools["compositions"], threshold=0.72)
        if context_raga:
            for c in m["exact"] + m["close"]:
                if c.get("meta", {}).get("raga_id") == context_raga:
                    c["context_note"] = f"raga matches {context_raga}"
                    c["raga_matches_context"] = True
        # Catalog compositions in the parsed raga (or strong-close raga guess):
        # suggestions for MISSING/CLOSE titles, never auto-resolved.
        if raga_guess and m.get("status") in ("MISSING", "CLOSE", "AMBIGUOUS"):
            ragacands = [
                entry for entry in pools["compositions"]
                if entry.get("meta", {}).get("raga_id") == raga_guess
            ]
            composer_id = (matches.get("composer") or {}).get("resolved_id")
            ragacands.sort(key=lambda e: (
                0 if composer_id and e["meta"].get("composer_id") == composer_id else 1,
                e["id"],
            ))
            m["raga_candidates"] = [
                {"id": e["id"], "label": e["label"], "meta": e["meta"]}
                for e in ragacands[:8]
            ]
            m["raga_candidate_raga"] = raga_guess
            m["raga_candidate_tentative"] = raga_guess != context_raga
        matches["composition"] = m

    if track.get("composer_raw"):
        matches["composer"] = match_candidates(track["composer_raw"], pools["composers"])
    if track.get("tala_raw"):
        matches["tala"] = match_candidates(track["tala_raw"], pools["talas"], threshold=0.72)

    # Explicitly flag missing source fields (do not silently leave blanks).
    kind = track.get("kind")
    if kind in ("composition", "ragamalika"):
        if not track.get("composition_raw"):
            track["flags"].append("composition title not given in source")
        if not track.get("composer_raw"):
            track["flags"].append("composer not given in source")
        if not track.get("tala_raw"):
            track["flags"].append("tala not given in source")
        if not track.get("raga_raw"):
            track["flags"].append("raga not given in source")
    elif kind in ("pallavi", "tani"):
        if not track.get("tala_raw"):
            track["flags"].append("tala not given in source")
    elif kind == "manodharma":
        pass

    # Composition catalog vs parsed conflicts, and likely false friends.
    comp_m = matches.get("composition")
    if comp_m and comp_m.get("exact"):
        cm = comp_m["exact"][0].get("meta", {})
        raga_id = (matches.get("raga") or {}).get("resolved_id")
        composer_id = (matches.get("composer") or {}).get("resolved_id")
        tala_id = (matches.get("tala") or {}).get("resolved_id")
        if comp_m.get("status") == "EXACT":
            if raga_id and cm.get("raga_id") and cm["raga_id"] != raga_id:
                track["flags"].append(
                    f"composition raga `{cm['raga_id']}` conflicts with parsed raga `{raga_id}`"
                )
            if composer_id and cm.get("composer_id") and cm["composer_id"] != composer_id:
                track["flags"].append(
                    f"composition composer `{cm['composer_id']}` conflicts with parsed composer `{composer_id}`"
                )
            if tala_id and cm.get("tala") and norm(cm["tala"]) != norm(tala_id):
                track["flags"].append(
                    f"composition catalog tala `{cm['tala']}` conflicts with parsed tala `{tala_id}`"
                )
    if comp_m and comp_m.get("status") in ("CLOSE", "EXACT") and context_raga:
        top = (comp_m.get("exact") or comp_m.get("close") or [None])[0]
        if top:
            tr = top.get("meta", {}).get("raga_id")
            if tr and tr != context_raga:
                same_raga = [c for c in (comp_m.get("close") or [])
                             if c.get("meta", {}).get("raga_id") == context_raga]
                extra = ""
                if same_raga:
                    extra = ("; source-raga close candidate: "
                             + ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in same_raga[:2]))
                track["flags"].append(
                    f"top composition candidate `{top['id']}` is in raga `{tr}`, "
                    f"source raga is `{context_raga}` — likely false friend; verify{extra}"
                )

    track["matches"] = matches


def match_performers(performers: list[dict], pools: dict[str, list[dict]]) -> None:
    for p in performers:
        m = match_candidates(p["raw_name"], pools["musicians"])
        p["match"] = m
        if p.get("role_valid") is False:
            p.setdefault("flags", []).append(f"role '{p['role']}' not in roles.py vocabulary")


# ── date, venue, composer hints ───────────────────────────────────────────────

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


def extract_date_candidates(title: str, description: str) -> list[dict]:
    text = f"{title}\n{description}"
    found: dict[str, dict] = {}

    def add(iso: str, raw: str):
        if iso not in found:
            found[iso] = {
                "iso": iso,
                "raw": raw,
                "where": "title" if raw in title else "description",
            }

    # ISO: YYYY-MM-DD
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            add(f"{y:04d}-{mo:02d}-{d:02d}", m.group(0))
    # DD.MM.YYYY / DD-MM-YYYY / DD/MM/YYYY
    for m in re.finditer(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", text):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            add(f"{y:04d}-{mo:02d}-{d:02d}", m.group(0))
    # 29 October 1978 / 4th Sep 2026
    for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?,?\s+(\d{4})\b", text):
        mo = MONTHS.get(m.group(2).lower())
        if mo:
            add(f"{int(m.group(3)):04d}-{mo:02d}-{int(m.group(1)):02d}", m.group(0))
    # October 29, 1978 / Sep 4th, 2026
    for m in re.finditer(r"\b([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", text):
        mo = MONTHS.get(m.group(1).lower())
        if mo:
            add(f"{int(m.group(3)):04d}-{mo:02d}-{int(m.group(2)):02d}", m.group(0))
    title_years = sorted(set(re.findall(r"\b(19\d{2}|20\d{2})\b", title)))
    return {"dates": list(found.values()), "title_years": title_years}


def extract_venue_candidates(title: str, description: str, g: CarnaticGraph) -> list[str]:
    cands: list[str] = []
    text = title + "\n" + description
    patterns = [
        r"(?:recorded\s+)?live\s+at\s+(?:the\s+)?([A-Z][A-Za-z.&'’\- ]{2,60}?)"
        r"(?=\s+(?:earlier|on|in|during)\b|[.,;\n]|$)",
        r"\b(?:held|presented|performed)\s+at\s+(?:the\s+)?([A-Z][A-Za-z.&'’\- ]{2,60}?)"
        r"(?=\s+(?:earlier|on|in|during)\b|[.,;\n]|$)",
        r"\bvenue\s*[:\-]\s*([^,.;\n]{3,60})",
        r"\bat\s+(?:the\s+)?([A-Z][A-Za-z.&'’\- ]{2,60}?"
        r"(?:Academy|Sabha|Hall|Club|Mandapam|Temple|Auditorium|Trust|Association|Samaj|Sangha|Bhavan))",
        r"\bLive at\s+([^|,\n]{3,60})",
    ]
    for pat in patterns:
        for m in re.finditer(pat, text):
            v = re.sub(r"\s+", " ", m.group(1)).strip(" -–—,.:")
            if not v or v.lower().startswith(("http", "#")):
                continue
            if not any(norm(v) == norm(c) for c in cands):
                cands.append(v)
    # Existing venues whose full core string occurs in the source text.
    source_norm = norm(text)
    venues = Counter()
    for rec in g.get_all_recordings():
        v = rec.get("venue")
        if v:
            venues[v] += 1
    for v in sorted(venues):
        core = norm(v.split(",")[0])
        if len(core) >= 6 and core and core in source_norm:
            if not any(norm(v.split("(")[0]) == norm(c.split("(")[0]) for c in cands):
                cands.append(v + "  (existing venue string)")
    return cands[:6]


def extract_composer_hints(title: str, description: str,
                           pools: dict[str, list[dict]]) -> list[dict]:
    """Find composer names mentioned in the title/description prose (context only)."""
    text = f"{title}\n{description}"
    hints: dict[str, dict] = {}
    # Capitalised n-grams (1-4 tokens), skipping obvious track-line text.
    # Only musicians who actually have compositions can be composer hints.
    composer_pool = [c for c in pools["composers"]
                     if (c.get("meta") or {}).get("compositions", 0) > 0]
    for line in text.splitlines():
        if is_track_line(line):
            continue
        for m in re.finditer(r"\b([A-Z][A-Za-z.'’]*(?:\s+[A-Z][A-Za-z.'’]*){0,3})\b", line):
            phrase = m.group(1).strip()
            if len(phrase) < 4:
                continue
            if any(ch.isdigit() for ch in phrase):
                continue
            res = match_candidates(phrase, composer_pool, threshold=0.86)
            if res["status"] in ("EXACT", "CLOSE"):
                cand = (res["exact"] or res["close"])[0]
                if cand.get("score", 0) < 0.86:
                    continue
                # Skip composer matches that are actually performers/venue words.
                if cand["id"] not in hints:
                    hints[cand["id"]] = {
                        "phrase": phrase,
                        "id": cand["id"],
                        "label": cand.get("label"),
                        "score": cand.get("score"),
                        "match_type": cand.get("match_type"),
                        "status": res["status"],
                    }
    return list(hints.values())


def slugify(s: str) -> str:
    return "_".join(norm(s).split())


def propose_recording_id(date_iso: str | None, venue_cands: list[str],
                         performers: list[dict]) -> dict:
    venue = None
    for v in venue_cands:
        vv = v.replace("  (existing venue string)", "").split(",")[0].strip()
        if vv:
            venue = vv
            break
    vocal = None
    for p in performers:
        if p.get("role") == "vocal" and (p.get("match") or {}).get("status") == "EXACT":
            vocal = p["match"]["exact"][0]["id"]
            break
    if not (date_iso and venue and vocal):
        return {"proposed_id": None,
                "reason": "needs confirmed date + venue + matched vocalist"}
    slug = f"{slugify(venue)}_{date_iso.replace('-', '')}_{slugify(vocal)}"
    collision = (DATA_DIR / "recordings" / f"{slug}.json").exists()
    return {"proposed_id": slug, "collision": collision}


def find_close_recordings(meta: dict, performers: list[dict], performances: list[dict],
                          g: CarnaticGraph, date_info: dict,
                          venue_cands: list[str]) -> dict:
    video_id = meta.get("video_id")
    title = meta.get("title", "")
    description = meta.get("description", "")
    date_iso = date_info["dates"][0]["iso"] if date_info["dates"] else None
    year = date_iso[:4] if date_iso else (
        date_info["title_years"][0] if date_info["title_years"] else None
    )

    matched_ids = set()
    for p in performers:
        m = p.get("match") or {}
        if m.get("resolved_id"):
            matched_ids.add(m["resolved_id"])
        for c in m.get("exact", [])[:1]:
            matched_ids.add(c["id"])
        for c in (m.get("close") or [])[:1]:
            if c.get("score", 0) >= 0.90:
                matched_ids.add(c["id"])
    primary_ids = [p["match"]["resolved_id"] for p in performers
                   if (p.get("match") or {}).get("resolved_id")]

    matched_comps = {t["matches"]["composition"].get("resolved_id")
                     for t in performances if (t.get("matches") or {}).get("composition")}
    matched_comps.discard(None)

    exact_url_hits: list[dict] = []
    for rec in g.get_all_recordings():
        if rec.get("video_id") == video_id:
            exact_url_hits.append({
                "kind": "recording",
                "node_id": rec.get("id"),
                "label": rec.get("title"),
                "url": rec.get("url"),
                "date": rec.get("date"),
            })
    for node in g.get_all_musicians():
        for yt in node.get("youtube", []) or []:
            m = re.search(r"(?:v=|youtu\.be/|embed/)([A-Za-z0-9_-]{11})", yt.get("url", ""))
            if m and m.group(1) == video_id:
                exact_url_hits.append({
                    "kind": "musician youtube[]",
                    "node_id": node["id"],
                    "label": node.get("label"),
                    "url": yt.get("url"),
                    "entry": yt,
                })

    close_recs: list[dict] = []
    all_recs = g.get_all_recordings()
    for rec in all_recs:
        rid = rec.get("id")
        reasons: list[str] = []
        score = 0.0
        rec_video = rec.get("video_id")
        rec_title = rec.get("title") or ""
        rec_date = str(rec.get("date") or "")
        rec_venue = str(rec.get("venue") or "")
        rec_perf_ids = set()
        rec_names = []
        for sess in rec.get("sessions", []):
            for pf in sess.get("performers", []):
                if pf.get("musician_id"):
                    rec_perf_ids.add(pf["musician_id"])
                if pf.get("unmatched_name"):
                    rec_names.append(pf["unmatched_name"])
        shared_perf = matched_ids & rec_perf_ids
        if rec_video and rec_video == video_id:
            reasons.append("SAME video_id")
            score += 10
        tsim = difflib.SequenceMatcher(None, norm(title), norm(rec_title)).ratio()
        if tsim >= 0.55:
            reasons.append(f"title similarity {tsim:.2f}")
            score += tsim * 3
        if date_iso and rec_date:
            if rec_date == date_iso:
                reasons.append(f"same date {date_iso}")
                score += 4
            elif shared_perf and (date_iso.startswith(rec_date) or rec_date.startswith(date_iso)):
                reasons.append(f"overlapping date {rec_date}")
                score += 2
        if year and year in rec_date and shared_perf:
            reasons.append(f"same year {year} + shared performer(s): {', '.join(sorted(shared_perf))}")
            score += 3
        if rec_venue:
            venue_hit = any(
                norm(part.replace("  (existing venue string)", "").split(",")[0])
                and norm(part.replace("  (existing venue string)", "").split(",")[0]) in norm(rec_venue)
                for part in venue_cands
            )
            if shared_perf and venue_hit:
                reasons.append(f"same/overlapping venue ({rec_venue}) + shared performer(s): {', '.join(sorted(shared_perf))}")
                score += 3
        rec_comp_ids = set()
        for sess in rec.get("sessions", []):
            for perf in sess.get("performances", []):
                if perf.get("composition_id"):
                    rec_comp_ids.add(perf["composition_id"])
        shared_comps = matched_comps & rec_comp_ids
        if len(shared_comps) >= 2:
            reasons.append(f"{len(shared_comps)} shared composition(s): {', '.join(sorted(shared_comps))}")
            score += len(shared_comps)
        if rec_names and any(norm(n) in norm(" ".join(p["raw_name"] for p in performers)) for n in rec_names):
            reasons.append("overlapping unmatched performer name")
            score += 1
        if reasons:
            close_recs.append({
                "id": rid,
                "title": rec_title,
                "date": rec_date,
                "venue": rec_venue,
                "performers": sorted(rec_perf_ids | set(rec_names)),
                "reasons": reasons,
                "score": round(score, 2),
            })
    close_recs.sort(key=lambda x: (-x["score"], x["id"]))

    performer_recordings = defaultdict(list)
    for rec in all_recs:
        for sess in rec.get("sessions", []):
            for pf in sess.get("performers", []):
                mid = pf.get("musician_id")
                if mid in matched_ids:
                    if rec["id"] not in [r[0] for r in performer_recordings[mid]]:
                        performer_recordings[mid].append(
                            (rec["id"], rec.get("title", ""), rec.get("date", ""))
                        )
    for mid in matched_ids:
        performer_recordings.setdefault(mid, [])
    return {
        "exact_url_hits": exact_url_hits,
        "close_recordings": close_recs,
        "performer_recordings": dict(performer_recordings),
        "matched_performer_ids": sorted(matched_ids),
        "primary_ids": primary_ids,
    }


# ── report assembly ───────────────────────────────────────────────────────────

def status_icon(status: str) -> str:
    return {
        "EXACT": "EXACT",
        "AMBIGUOUS": "AMBIGUOUS",
        "CLOSE": "CLOSE",
        "MISSING": "MISSING",
        "SPECIAL": "SPECIAL",
        "NONE": "—",
    }.get(status, status)


def fmt_match(m: dict | None, show_label: bool = False) -> str:
    if not m:
        return "—"
    status = status_icon(m.get("status", "NONE"))
    exact = m.get("exact") or []
    close = m.get("close") or []
    weak = m.get("weak") or []
    if status == "SPECIAL":
        return f"SPECIAL — {m.get('note', 'no single match')}"
    parts = []
    if exact:
        def _exact_txt(c):
            txt = f"`{c['id']}`"
            if show_label and c.get("label"):
                txt += f" ({c['label']})"
            mk = c.get("matched_key")
            if mk and norm(mk) not in (norm(c["id"]), norm(c.get("label", ""))):
                txt += f" via '{mk}'"
            return txt
        ids = ", ".join(_exact_txt(c) for c in exact)
        parts.append(f"{status}: {ids}")
    elif status == "MISSING":
        parts.append("MISSING — no exact/close match")
    elif status == "CLOSE":
        parts.append("CLOSE — no exact match")
    if close:
        display_close = close if status != "EXACT" else [c for c in close if c["score"] >= 0.90]
        if display_close:
            cs = ", ".join(
                f"`{c['id']}`({c['score']:.2f}"
                + (f", {c['match_type']}" if c.get("match_type") else "")
                + (", raga✓" if c.get("raga_matches_context") else "") + ")"
                for c in display_close[:4]
            )
            shown = len(display_close)
            total = m.get("close_total", len(close)) if status != "EXACT" else len(display_close)
            more = f" +{total - shown}" if total > shown else ""
            parts.append(f"close: {cs}{more}")
    elif status == "MISSING" and weak:
        parts.append("weak: " + ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in weak[:3]))
    return "; ".join(parts) if parts else status


def build_report(meta: dict, parsed: dict, pools: dict[str, list[dict]],
                 g: CarnaticGraph, date_info: dict, venue_cands: list[str],
                 close_info: dict, composer_hints: list[dict],
                 id_proposal: dict) -> str:
    lines: list[str] = []
    title = meta.get("title", "")
    vid = meta.get("video_id", "")
    uploader = meta.get("uploader") or meta.get("channel") or ""
    upload_date = meta.get("upload_date") or ""
    duration = meta.get("duration")
    performers = parsed["performers"]
    performances = parsed["performances"]

    lines.append(f"# Loose concert import preview — {vid}")
    lines.append("")
    lines.append("**READ-ONLY PREVIEW — nothing has been written to the database.**")
    lines.append("")
    lines.append("**Legend:** `EXACT` = unique match in DB · `CLOSE` = close candidates, confirm · "
                 "`AMBIGUOUS` = multiple exact matches · `MISSING` = no match (likely new or absent) · "
                 "`SPECIAL` = non-single entity (e.g. ragamalika).")
    lines.append("")
    if close_info["exact_url_hits"]:
        lines.append("## ⛔ EXACT DUPLICATE ALREADY IN DATABASE — STOP")
        lines.append("")
        for hit in close_info["exact_url_hits"]:
            lines.append(f"- Already present as **{hit['kind']}** `{hit.get('node_id')}` — {hit.get('label')} ({hit.get('url')})")
        lines.append("")
        lines.append("Do not import. Review the existing entry instead.")
        lines.append("")

    lines.append("## Source metadata")
    lines.append("")
    lines.append(f"- **URL:** https://youtu.be/{vid}")
    lines.append(f"- **Title:** {title}")
    lines.append(f"- **Uploader / channel:** {uploader}")
    lines.append(f"- **Upload date:** {upload_date or '—'}")
    lines.append(f"- **Duration:** {duration} sec" if duration else "- **Duration:** —")
    if "vaak" in uploader.lower():
        lines.append("- **NOTE:** uploader looks like Vaak — prefer the structured `bani-librarian-vaak` workflow if the description follows Vaak conventions.")
    lines.append(f"- **Description track lines parsed:** {len(performances)}")
    lines.append("")

    lines.append("## Event metadata (from title/description — review)")
    lines.append("")
    if date_info["dates"]:
        for d in date_info["dates"][:6]:
            lines.append(f"- **Date candidate:** `{d['iso']}` (source: `{d['raw']}`, in {d['where']})")
    else:
        lines.append(f"- **Date:** MISSING — no explicit date found (title years: {date_info['title_years'] or 'none'})")
    if venue_cands:
        for v in venue_cands:
            lines.append(f"- **Venue candidate:** {v}")
    else:
        lines.append("- **Venue:** MISSING — no explicit venue found in title/description")
    lines.append("- **Occasion:** not auto-extracted — the librarian must summarize the description and flag if inferred.")
    if composer_hints:
        for h in composer_hints:
            lines.append(
                f"- **Thematic composer hint (context only, NOT applied to tracks):** "
                f"`{h['phrase']}` ~ `{h['id']}` {h['label']} "
                f"(score {h['score']:.2f}, {h['match_type']})"
            )
    if id_proposal.get("proposed_id"):
        coll = " — **COLLISION in recordings/**" if id_proposal.get("collision") else ""
        lines.append(f"- **Proposed recording id (inferred, needs approval):** `{id_proposal['proposed_id']}`{coll}")
    else:
        lines.append(f"- **Proposed recording id:** not auto-finalized ({id_proposal.get('reason')})")
    lines.append("- **Title / short_title:** propose in the review and get developer approval (ID is permanent).")
    lines.append("")

    lines.append("## Performers")
    lines.append("")
    if not performers:
        lines.append("⚠️ No structured performer lines were parsed from the description. Ask the developer for the performer roster.")
    else:
        lines.append("| Raw name | Role (resolved) | Role valid | Match | Close candidates |")
        lines.append("|---|---|---|---|---|")
        for p in performers:
            m = p.get("match") or {}
            resolved = m.get("status", "NONE")
            exact = m.get("exact") or []
            close = m.get("close") or []
            match_txt = fmt_match(m) if m else "—"
            if resolved == "EXACT" and exact and exact[0].get("meta", {}).get("instrument"):
                match_txt += f" [{exact[0]['meta']['instrument']}]"
            close_txt = ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in close[:5]) or "—"
            if p.get("role_note"):
                role_valid = f"{p['role_note']}"
            else:
                role_valid = "yes" if p.get("role_valid") else "NO — check roles.py"
            lines.append(
                f"| {p['raw_name']} | `{p['role']}` (source: {p['role_raw']}) | {role_valid} | {match_txt} | {close_txt} |"
            )
    lines.append("")

    lines.append(f"## Tracklist ({len(performances)} timestamped lines)")
    lines.append("")
    if not performances:
        lines.append("⚠️ No timestamped track lines were parsed from the description. Ask the developer for the tracklist.")
    else:
        lines.append("| # | Timestamp | Raga → match | Composition → match | Composer → match | Tala → match | Display / type / notes | Flags |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for t in performances:
            m = t.get("matches", {})
            raga_cell = (
                f"`{t['raga_raw']}` → {fmt_match(m.get('raga'))}"
                if t.get("raga_raw") else "—"
            )
            comp_cell = (
                f"`{t['composition_raw']}` → {fmt_match(m.get('composition'))}"
                if t.get("composition_raw") else "—"
            )
            com_cell = (
                f"`{t['composer_raw']}` → {fmt_match(m.get('composer'))}"
                if t.get("composer_raw") else "—"
            )
            tala_cell = (
                f"`{t['tala_raw']}` → {fmt_match(m.get('tala'))}"
                if t.get("tala_raw") else "—"
            )
            display = t.get("display_title") or "—"
            meta_bits = [f"type: {t['type']}"] if t.get("type") else []
            if t.get("notes"):
                meta_bits.append("notes: " + "; ".join(t["notes"]))
            flags = t.get("flags") or []
            disp_txt = display + (" · " + "; ".join(meta_bits) if meta_bits else "")
            flags_txt = "; ".join(flags) if flags else "—"
            lines.append(
                "| {n} | {ts} | {r} | {c} | {co} | {ta} | {disp} | {flags} |".format(
                    n=t["performance_index"], ts=t["timestamp"],
                    r=raga_cell.replace("|", "\\|"),
                    c=comp_cell.replace("|", "\\|"),
                    co=com_cell.replace("|", "\\|"),
                    ta=tala_cell.replace("|", "\\|"),
                    disp=disp_txt.replace("|", "\\|"),
                    flags=flags_txt.replace("|", "\\|"),
                )
            )
    lines.append("")
    exact_comp_lines = []
    for t in performances:
        cm = (t.get("matches") or {}).get("composition")
        if cm and cm.get("status") == "EXACT" and cm.get("exact"):
            meta_c = cm["exact"][0].get("meta", {})
            exact_comp_lines.append(
                f"- Track {t['performance_index']} `{t.get('composition_raw')}` → "
                f"`{cm['exact'][0]['id']}` (catalog raga `{meta_c.get('raga_id')}`, "
                f"composer `{meta_c.get('composer_id')}`, tala `{meta_c.get('tala')}`)"
            )
    if exact_comp_lines:
        lines.append("### Catalog fields for exact composition matches — verify conflicts")
        lines.append("")
        lines.extend(exact_comp_lines)
        lines.append("")

    lines.append("## Missing or ambiguous information — needs developer input")
    lines.append("")
    missing_count = 0
    for p in performers:
        m = p.get("match") or {}
        if m.get("status") != "EXACT":
            missing_count += 1
            lines.append(f"- **Performer** `{p['raw_name']}` ({p['role']}): {fmt_match(m)}")
            for c in (m.get("close") or [])[:5]:
                lines.append(f"  - candidate: `{c['id']}` {c.get('label')} (score {c['score']:.2f}, {c['match_type']})")
            if m.get("status") == "MISSING":
                for c in (m.get("weak") or [])[:3]:
                    lines.append(f"  - weak: `{c['id']}` {c.get('label')} (score {c['score']:.2f})")
    for t in performances:
        for field in ("raga", "composition", "composer", "tala"):
            m = (t.get("matches") or {}).get(field)
            if not m:
                continue
            if m.get("status") == "SPECIAL":
                continue
            if m.get("status") != "EXACT":
                missing_count += 1
                raw_val = t.get(field + "_raw")
                lines.append(
                    f"- **Track {t['performance_index']} {field}** `{raw_val}` ({t['timestamp']}): {fmt_match(m)}"
                )
                cand_list = (m.get("close") or [])[:5]
                if m.get("status") == "MISSING" and not cand_list:
                    cand_list = (m.get("weak") or [])[:3]
                for c in cand_list:
                    meta_txt = ""
                    if field == "composition":
                        cm = c.get("meta", {})
                        meta_txt = (f" [raga: {cm.get('raga_id')}, composer: {cm.get('composer_id')}, "
                                    f"tala: {cm.get('tala')}]")
                    if field == "composer":
                        meta_txt = f" [compositions: {c.get('meta', {}).get('compositions')}]"
                    lines.append(f"  - candidate: `{c['id']}` {c.get('label')} (score {c['score']:.2f}, {c['match_type']}){meta_txt}")
                # Raga-compatible catalog compositions for missing/close composition titles
                rc = m.get("raga_candidates")
                if field == "composition" and rc:
                    tent = " (tentative; raga itself is only CLOSE)" if m.get("raga_candidate_tentative") else ""
                    lines.append(
                        f"  - raga-compatible catalog compositions in `{m.get('raga_candidate_raga')}`{tent}: "
                        + ", ".join(f"`{c['id']}`" for c in rc)
                    )
    for t in performances:
        for fl in t.get("flags") or []:
            if fl in ("composer not given in source", "tala not given in source",
                      "composition title not given in source", "raga not given in source"):
                missing_count += 1
                lines.append(f"- **Track {t['performance_index']}** ({t['timestamp']}): {fl}"
                             + (" (thematic composer hint is context only, do not apply without confirmation)"
                                if fl == "composer not given in source" and composer_hints else ""))
    if missing_count == 0:
        lines.append("None — every parsed entity has a unique exact match (still verify close alternatives below).")
    lines.append("")

    lines.append("## Parser warnings")
    lines.append("")
    warn_count = 0
    for t in performances:
        for fl in t.get("flags") or []:
            if fl in ("composer not given in source", "tala not given in source",
                      "composition title not given in source", "raga not given in source"):
                continue
            warn_count += 1
            lines.append(f"- Track {t['performance_index']} ({t['timestamp']}): {fl}")
    for p in performers:
        for fl in p.get("flags") or []:
            warn_count += 1
            lines.append(f"- Performer `{p['raw_name']}`: {fl}")
    if warn_count == 0:
        lines.append("- none")
    lines.append("")

    lines.append("## Duplicate and close-match report")
    lines.append("")
    if close_info["exact_url_hits"]:
        lines.append("### Exact URL / video_id duplicate — FOUND")
        for hit in close_info["exact_url_hits"]:
            lines.append(f"- {hit['kind']} `{hit.get('node_id')}` ({hit.get('label')}): {hit.get('url')}")
    else:
        lines.append("- **Exact URL / video_id duplicate:** NOT FOUND — no existing recording or musician youtube entry uses this video.")
    lines.append("")
    if close_info["close_recordings"]:
        lines.append("### Close existing recordings")
        lines.append("")
        lines.append("| existing recording | date | venue | reasons |")
        lines.append("|---|---|---|---|")
        for c in close_info["close_recordings"]:
            lines.append(
                f"| `{c['id']}` — {c['title']} | {c['date'] or '—'} | {c['venue'] or '—'} | {'; '.join(c['reasons'])} |"
            )
        lines.append("")
    else:
        lines.append("- **Close existing recordings:** none detected by date / performer / venue / title / repertoire overlap.")
        lines.append("")
    if close_info["performer_recordings"]:
        lines.append("### Existing structured recordings featuring the matched performers")
        lines.append("")
        for mid, recs in sorted(close_info["performer_recordings"].items()):
            lines.append(f"- `{mid}` ({len(recs)}):")
            for rid, title_r, date_r in recs:
                lines.append(f"  - `{rid}` — {title_r} [{date_r or 'undated'}]")
        lines.append("")
    lines.append("### Close alternatives for exact matches")
    lines.append("")
    any_close = False
    for p in performers:
        m = p.get("match") or {}
        strong_close = [c for c in (m.get("close") or []) if c["score"] >= 0.90]
        if m.get("status") == "EXACT" and strong_close:
            any_close = True
            lines.append(f"- Performer `{p['raw_name']}`: exact `{m['exact'][0]['id']}`; other close: "
                         + ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in strong_close[:5]))
    for t in performances:
        for field in ("raga", "composition", "composer", "tala"):
            m = (t.get("matches") or {}).get(field)
            strong_close = [c for c in ((m or {}).get("close") or []) if c["score"] >= 0.90]
            if m and m.get("status") == "EXACT" and strong_close:
                any_close = True
                lines.append(f"- Track {t['performance_index']} {field} `{t.get(field + '_raw')}`: exact "
                             f"`{m['exact'][0]['id']}`; other close: "
                             + ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in strong_close[:5]))
    if not any_close:
        lines.append("- None.")
    lines.append("")

    lines.append("## Classification summary — existing vs new")
    lines.append("")
    buckets = {
        "exact": [], "close": [], "ambiguous": [], "missing": [],
        "special": [], "weak_missing": [],
    }

    def classify(owner: str, field: str, raw: str | None, m: dict | None):
        if not m or not (raw or "").strip():
            return
        st = m.get("status")
        if st == "EXACT":
            cand = m["exact"][0]
            buckets["exact"].append(f"{owner} {field} `{raw}` → `{cand['id']}`")
        elif st == "CLOSE":
            cands = ", ".join(
                f"`{c['id']}`" + (f" \"{c['label']}\"" if c.get("label") else "") +
                f" ({c['score']:.2f}" +
                (f", {c['match_type']}" if c.get("match_type") else "") + ")"
                for c in (m.get("close") or [])[:5]
            )
            buckets["close"].append(f"{owner} {field} `{raw}` → confirm one of: {cands}")
        elif st == "AMBIGUOUS":
            ids = ", ".join(f"`{c['id']}`" for c in m.get("exact") or [])
            buckets["ambiguous"].append(f"{owner} {field} `{raw}` → multiple exact: {ids}")
        elif st == "MISSING":
            weak = (m.get("weak") or [])[:3]
            weak_txt = ("; weak candidates: " + ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in weak)) if weak else ""
            buckets["missing"].append(f"{owner} {field} `{raw}` — no match{weak_txt}")
        elif st == "SPECIAL":
            buckets["special"].append(f"{owner} {field} `{raw}` — {m.get('note', 'special')}")

    for p in performers:
        classify("Performer", "", p["raw_name"], p.get("match"))
    for t in performances:
        for field in ("raga", "composition", "composer", "tala"):
            raw = t.get(field + "_raw")
            m = (t.get("matches") or {}).get(field)
            classify(f"Track {t['performance_index']}", field, raw, m)

    def emit_bucket(label: str, key: str, empty: str = "none"):
        lines.append(f"### {label} ({len(buckets[key])})")
        lines.append("")
        if buckets[key]:
            for item in buckets[key]:
                lines.append(f"- {item}")
        else:
            lines.append(f"- {empty}")
        lines.append("")

    emit_bucket("Existing — exact matches", "exact")
    emit_bucket("Existing? — close matches needing confirmation (spelling/alias or false friend)", "close")
    emit_bucket("Ambiguous — multiple exact matches", "ambiguous")
    emit_bucket("New / missing — no catalog match (must be verified or supplied)", "missing")
    if buckets["special"]:
        emit_bucket("Special / non-single-entity", "special")

    lines.append("## Pending entities (only if you approve)")
    lines.append("")
    new_ragas, new_comps, new_composers, new_talas, new_performers = [], [], [], [], []
    uncertain_ragas, uncertain_comps, uncertain_composers, uncertain_talas, uncertain_performers = [], [], [], [], []
    for p in performers:
        m = p.get("match") or {}
        if m.get("status") == "MISSING":
            new_performers.append(p["raw_name"])
        elif m.get("status") in ("CLOSE", "AMBIGUOUS"):
            uncertain_performers.append(p["raw_name"])
    for t in performances:
        for field, new_bucket, unc_bucket in (
            ("raga", new_ragas, uncertain_ragas),
            ("composition", new_comps, uncertain_comps),
            ("composer", new_composers, uncertain_composers),
            ("tala", new_talas, uncertain_talas),
        ):
            m = (t.get("matches") or {}).get(field)
            if not m:
                continue
            val = t.get(field + "_raw")
            if m.get("status") == "MISSING" and val and val not in new_bucket:
                new_bucket.append(val)
            elif m.get("status") in ("CLOSE", "AMBIGUOUS") and val and val not in unc_bucket:
                unc_bucket.append(val)
    lines.append(f"- **Likely new / missing (no match):** performers: {', '.join(new_performers) or 'none'}; "
                 f"ragas: {', '.join(new_ragas) or 'none'}; composers: {', '.join(new_composers) or 'none'}; "
                 f"compositions: {', '.join(new_comps) or 'none'}; talas: {', '.join(new_talas) or 'none'}")
    lines.append(f"- **Needs confirmation / possible existing match:** performers: {', '.join(uncertain_performers) or 'none'}; "
                 f"ragas: {', '.join(uncertain_ragas) or 'none'}; composers: {', '.join(uncertain_composers) or 'none'}; "
                 f"compositions: {', '.join(uncertain_comps) or 'none'}; talas: {', '.join(uncertain_talas) or 'none'}")
    lines.append("")
    lines.append("**Next step:** reply with approval (and your choices for every CLOSE/MISSING/AMBIGUOUS item). "
                 "No data file is touched until you explicitly approve the final mapping.")
    return "\n".join(lines)


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only loose concert import preview")
    ap.add_argument("url", help="YouTube URL (or pass --metadata-file with a URL/video id)")
    ap.add_argument("--metadata-file", help="yt-dlp --dump-single-json output already on disk")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="emit structured JSON instead of Markdown")
    args = ap.parse_args()

    try:
        if args.metadata_file:
            raw = Path(args.metadata_file).read_text(encoding="utf-8")
            meta = json.loads(raw)
        else:
            meta = fetch_metadata(args.url)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    vid = meta.get("id") or video_id_from_url(args.url)
    if not vid:
        print("ERROR: could not determine YouTube video id", file=sys.stderr)
        return 2
    meta["video_id"] = vid
    meta.setdefault("url", f"https://youtu.be/{vid}")

    if not GRAPH_PATH.exists():
        print(f"ERROR: {GRAPH_PATH} not found — run bani-render first.", file=sys.stderr)
        return 2

    g = CarnaticGraph(GRAPH_PATH)
    pools = load_pools(g)
    parsed = parse_description_general(meta.get("description") or "", pools)
    match_performers(parsed["performers"], pools)
    for t in parsed["performances"]:
        resolve_track_matches(t, pools)

    date_info = extract_date_candidates(meta.get("title", ""), meta.get("description") or "")
    venue_cands = extract_venue_candidates(meta.get("title", ""), meta.get("description") or "", g)
    composer_hints = extract_composer_hints(meta.get("title", ""), meta.get("description") or "", pools)
    date_iso = date_info["dates"][0]["iso"] if date_info["dates"] else None
    id_proposal = propose_recording_id(date_iso, venue_cands, parsed["performers"])
    close_info = find_close_recordings(
        meta, parsed["performers"], parsed["performances"], g, date_info, venue_cands
    )

    if args.as_json:
        payload = {
            "source": {
                "video_id": vid,
                "url": f"https://youtu.be/{vid}",
                "title": meta.get("title"),
                "uploader": meta.get("uploader") or meta.get("channel"),
                "upload_date": meta.get("upload_date"),
                "duration": meta.get("duration"),
                "webpage_url": meta.get("webpage_url"),
            },
            "date_candidates": date_info,
            "venue_candidates": venue_cands,
            "composer_hints": composer_hints,
            "recording_id_proposal": id_proposal,
            "performers": parsed["performers"],
            "performances": parsed["performances"],
            "duplicate_report": close_info,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    else:
        print(build_report(meta, parsed, pools, g, date_info, venue_cands,
                           close_info, composer_hints, id_proposal))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
