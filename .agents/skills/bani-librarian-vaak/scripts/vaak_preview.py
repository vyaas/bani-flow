#!/usr/bin/env python3
"""Read-only preview for importing a Vaak Foundation YouTube concert.

This helper is the deterministic half of the `bani-librarian-vaak` workflow:
  * fetch / load YouTube metadata (yt-dlp JSON)
  * parse the structured Vaak description (performers + timestamped tracklist)
  * match every parsed entity against the current knowledge graph, reporting
    exact matches AND all close candidates (never silently picking one)
  * find duplicate / near-duplicate recordings
  * print a consolidated Markdown review report

It NEVER writes to the database. Approval and all writes are handled separately
by the librarian workflow.

Usage:
    python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py <youtube-url>
    python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py <url> --metadata-file /tmp/meta.json
    python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py <url> --json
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


# ── description parsing ───────────────────────────────────────────────────────

ROLE_ALIASES = {
    "vocal": "vocal",
    "vocals": "vocal",
    "vocal support": "vocal_support",
    "vocal-support": "vocal_support",
    "vocal & gejjal": "vocal",
    "vocal and gejjal": "vocal",
    "violin": "violin",
    "violin support": "violin",
    "veena": "veena",
    "veenai": "veena",
    "flute": "flute",
    "mridangam": "mridangam",
    "mrídangam": "mridangam",
    "ghatam": "ghatam",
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

MANODHARMA_WORDS = {
    "alapana", "alapana sketch", "ragam", "raga alapana", "alapana ragam",
    "thanam", "tanam", "tana", "ragam tanam", "ragam thanam",
}

TRACK_RE = re.compile(r"^\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*[-–—]\s*(.+?)\s*$")
PERF_RE = re.compile(r"^\s*[-*•]?\s*([^:–—\-\n]{2,80}?)\s*(?::|–|—| - )\s*(.+?)\s*$")


def json_escape_8bit(value: str) -> str:
    """Decode literal '\\u200b' style sequences emitted by some YouTube text."""
    return value.replace("\u200b", "")


def canonical_role(raw: str) -> tuple[str, bool]:
    key = norm(raw)
    if key in ROLE_ALIASES:
        return ROLE_ALIASES[key], True
    # try without trailing/leading support words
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
    parts = re.split(r"\s*(?:&|,|\band\b)\s*", text, flags=re.IGNORECASE)
    out = []
    for p in parts:
        p = p.strip(" .;")
        if p and p.lower() not in ("unknown", "not known"):
            out.append(p)
    if not out and text.strip(" .;").lower() in ("unknown", "not known"):
        out.append("Unknown")
    return out


def parse_performers(description: str, track_lines: set[str]) -> list[dict]:
    performers: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for line in description.splitlines():
        raw = line.strip()
        if not raw or raw in track_lines or raw.startswith("#"):
            continue
        if len(raw) > 180:
            continue
        if TRACK_RE.match(raw):
            continue
        m = PERF_RE.match(raw)
        if not m:
            continue
        left, right = m.group(1).strip(), m.group(2).strip()
        role_raw = None
        names_text = None
        left_role, left_ok = canonical_role(left)
        right_role, right_ok = canonical_role(right)
        if left_ok and not right_ok:
            role_raw, names_text = left, right
        elif right_ok and not left_ok:
            role_raw, names_text = right, left
        else:
            continue
        # Reject prose lines that merely contain a role word.
        if len(names_text) > 120 or names_text.startswith(("http", "#")):
            continue
        role, _ = canonical_role(role_raw)
        for raw_name in split_names(names_text):
            key = (raw_name.lower(), role)
            if key in seen:
                continue
            seen.add(key)
            performers.append({
                "raw_name": raw_name,
                "role": role,
                "role_raw": role_raw.strip(),
                "role_valid": role in PERFORMER_ROLES,
            })
    return performers


def strip_parentheticals(text: str) -> tuple[str, list[str]]:
    parens = [p.strip() for p in re.findall(r"\(([^)]*)\)", text or "") if p.strip()]
    base = re.sub(r"\s*\([^)]*\)\s*", " ", text or "").strip()
    return base or (text or "").strip(), parens


def find_tala_prefix(text: str, tala_pool: list[dict]) -> tuple[str, str] | None:
    """Detect 'Adi (Tisra Nadai) Some Composer' combined field."""
    raw = (text or "").strip()
    if not raw:
        return None
    # build candidate tala tokens from searchTerms sorted longest first
    tokens: list[tuple[str, str]] = []
    for t in tala_pool:
        for k in t.get("keys", []):
            if k and len(k) >= 3:
                tokens.append((k, t["id"]))
    tokens.sort(key=lambda x: -len(x[0]))
    tn = norm(raw)
    for key, tid in tokens:
        kn = norm(key)
        if not kn:
            continue
        # prefix match on normalised words
        if tn == kn:
            return raw, ""
        if tn.startswith(kn + " "):
            # Map normalised prefix length back to raw is awkward; use regex token scan
            # instead: find the word prefix in raw case-insensitively.
            pat = re.compile(r"^\s*" + re.escape(key).replace(r"\ ", r"\s+"), re.IGNORECASE)
            m = pat.match(raw)
            if m:
                prefix = raw[:m.end()].strip()
                rest = raw[m.end():].strip(" -–—,")
                # absorb a parenthetical that follows tala immediately
                pm = re.match(r"^\([^)]*\)", rest)
                if pm:
                    prefix = (prefix + " " + pm.group(0)).strip()
                    rest = rest[pm.end():].strip(" -–—,")
                return prefix, rest
    return None


def parse_track(track_num: int, ts: str, raw: str, pools: dict[str, list[dict]],
                all_performers: list[dict]) -> dict:
    timestamp, offset = split_timestamp(ts)
    fields = [f.strip() for f in re.split(r"\s+[-–—]\s+", raw.strip()) if f.strip()]
    notes: list[str] = []
    flags: list[str] = []

    result = {
        "performance_index": track_num,
        "timestamp": timestamp,
        "offset_seconds": offset,
        "raw_line": f"{ts} - {raw}",
        "raw_fields": fields,
        "kind": "composition",
        "type": None,
        "raga_raw": None,
        "composition_raw": None,
        "composer_raw": None,
        "tala_raw": None,
        "display_title": None,
        "notes": [],
        "flags": flags,
        "matches": {},
    }

    first_n = norm(fields[0]) if fields else ""

    # ── special segments ──────────────────────────────────────────────────────
    if "tani avart" in first_n:
        result["kind"] = "tani"
        result["type"] = "tani"
        result["display_title"] = "Tani Avarthanam"
        if len(fields) > 1:
            base, parens = strip_parentheticals(fields[1])
            result["tala_raw"] = base
            notes.extend(parens)
        if len(fields) > 2:
            notes.extend(fields[2:])
        result["notes"] = notes
        return result

    if (not fields or any(k in first_n for k in
                          ("announcement", "introduction", "intro ", "speech",
                           "speaks", "tuning", "concluding", "vote of thanks"))):
        result["kind"] = "misc"
        result["type"] = "misc"
        result["display_title"] = raw.strip()
        result["notes"] = notes
        return result

    # single-field lines: raga-only alapana OR announcement/unparsed
    if len(fields) == 1:
        first_match = match_candidates(fields[0], pools["ragas"])
        if first_match["status"] in ("EXACT", "AMBIGUOUS", "CLOSE"):
            result["kind"] = "manodharma"
            result["type"] = "alapana"
            result["raga_raw"] = fields[0]
            result["display_title"] = f"{fields[0]} — Alapana"
            result["notes"] = notes
            result["flags"].append("single raga token: interpreted as alapana/ragam; verify")
            result["pragmatic_raga_match"] = first_match
            return result
        result["kind"] = "misc"
        result["type"] = "misc"
        result["display_title"] = fields[0]
        result["notes"] = notes
        return result

    # Raga — Alapana/Ragam/Thanam (or sketch) segment
    second_n = norm(fields[1])
    if second_n in MANODHARMA_WORDS or any(w in second_n for w in ("alapana", "ragam", "thanam", "tanam")):
        if second_n in ("ragam", "alapana", "alapana sketch", "raga alapana"):
            typ = "alapana"
            label = "Alapana" if "alapana" in second_n else "Ragam"
        else:
            typ = "tanam"
            label = "Thanam"
        result["kind"] = "manodharma"
        result["type"] = typ
        result["raga_raw"] = fields[0]
        result["display_title"] = f"{fields[0]} — {label}"
        if len(fields) > 2:
            notes.append(" ".join(fields[2:]))
        result["notes"] = notes
        return result

    # Raga — Pallavi — ... (RTP)
    if second_n == "pallavi":
        result["kind"] = "pallavi"
        result["type"] = "pallavi"
        result["raga_raw"] = fields[0]
        rest = fields[2:]
        tala_idx = None
        for i, f in enumerate(rest):
            tm = match_candidates(f, pools["talas"], threshold=0.70)
            if tm["status"] in ("EXACT", "AMBIGUOUS") or (
                tm["close"] and tm["close"][0]["score"] >= 0.85
            ):
                tala_idx = i
                result["tala_raw"] = f
                break
        text_parts = [f for i, f in enumerate(rest) if i != tala_idx]
        if rest and tala_idx is None and len(rest) == 1:
            # e.g. "Raga - Pallavi - Tisra Triputa (2 Kalai) - line" was handled above,
            # but sometimes tala is in a form our matcher missed.
            result["tala_raw"] = rest[0]
            text_parts = []
        elif rest and tala_idx is None:
            flags.append("pallavi tala not identified; review fields")
        if text_parts:
            pallavi_line = text_parts[0]
            notes.extend(text_parts[1:])
            result["display_title"] = f"{fields[0]} — Pallavi: {pallavi_line}"
            notes.insert(0, f"pallavi line: {pallavi_line}")
        else:
            result["display_title"] = f"{fields[0]} — Pallavi"
        result["notes"] = notes
        return result

    # ── standard composition / ragamalika / viruttam ──────────────────────────
    raga_raw = fields[0]
    rest = fields[1:]
    result["raga_raw"] = raga_raw

    # Ragamalika sloka/viruttam: "Ragamalika - <list of ragas> - Sloka"
    if first_n.startswith("ragamalika") and len(fields) == 3 and \
       norm(fields[-1]) in ("sloka", "viruttam", "virutham", "padam", "javali", "bhajan"):
        result["kind"] = "ragamalika"
        result["display_title"] = f"Ragamalika — {fields[-1]}"
        notes.append(f"ragas: {fields[1]}")
        notes.append(fields[-1])
        result["notes"] = notes
        return result

    # Remove an accidental duplicate raga token repeated in the middle
    raga_match_probe = match_candidates(raga_raw, pools["ragas"])
    if len(rest) >= 3 and raga_match_probe["status"] in ("EXACT", "AMBIGUOUS"):
        raga_id_probe = raga_match_probe["resolved_id"] or (raga_match_probe["exact"][0]["id"] if raga_match_probe["exact"] else None)
        kept = []
        for idx, f in enumerate(rest):
            if idx > 0 and idx < len(rest) - 1:
                fm = match_candidates(f, pools["ragas"])
                fid = fm["resolved_id"] or (fm["exact"][0]["id"] if fm["exact"] else None)
                if fid and fid == raga_id_probe and f != rest[0]:
                    notes.append(f"source repeats raga '{f}'")
                    continue
            kept.append(f)
        rest = kept

    # Handle a combined "tala + composer" tail field.
    if len(rest) >= 2:
        last = rest[-1]
        tm = match_candidates(last, pools["talas"], threshold=0.72)
        if tm["status"] not in ("EXACT", "AMBIGUOUS"):
            pref = find_tala_prefix(last, pools["talas"])
            if pref and pref[1]:
                tala_part, composer_part = pref
                rest = rest[:-1] + [tala_part, composer_part]
                notes.append(f"source merged tala and composer: '{last}'")
                flags.append("parsed combined tala+composer field; verify")

    comp_raw = None
    tala_raw = None
    composer_raw = None

    def strong_tala(field: str) -> bool:
        m = match_candidates(field, pools["talas"], threshold=0.72)
        return m["status"] in ("EXACT", "AMBIGUOUS") or (
            m["close"] and m["close"][0]["score"] >= 0.85
        )

    def strong_composer(field: str) -> bool:
        m = match_candidates(field, pools["composers"], threshold=0.72)
        return m["status"] in ("EXACT", "AMBIGUOUS") or (
            m["close"] and m["close"][0]["score"] >= 0.85
        )

    if len(rest) == 1:
        comp_raw = rest[0]
    elif len(rest) == 2:
        comp_raw = rest[0]
        a, b = rest[0], rest[1]
        # Prefer a tail field with a clear tala/composer match.
        if strong_tala(b) and not strong_composer(b):
            tala_raw = b
        elif strong_composer(b) and not strong_tala(b):
            composer_raw = b
        elif strong_composer(a) and strong_tala(b):
            comp_raw, composer_raw, tala_raw = None, a, b
            flags.append("composition missing; second token looks like composer")
        else:
            # default Vaak order when ambiguous: composition - tala
            tala_raw = b
            flags.append("tail field classification ambiguous (tala vs composer); verify")
    else:
        comp_raw = rest[0]
        tail = rest[1:]
        if len(tail) > 2:
            notes.extend(tail[2:])
            tail = tail[:2]
        if len(tail) == 2:
            a, b = tail
            if strong_tala(a) and strong_composer(b):
                tala_raw, composer_raw = a, b
            elif strong_composer(a) and strong_tala(b):
                composer_raw, tala_raw = a, b
                flags.append("composer appears before tala in source")
            elif strong_tala(a) and not strong_composer(b):
                tala_raw, composer_raw = a, b
            elif strong_composer(a) and not strong_tala(b):
                composer_raw, tala_raw = a, b
            elif strong_tala(b) and not strong_composer(a):
                tala_raw, composer_raw = b, a
            elif strong_composer(b) and not strong_tala(a):
                composer_raw, tala_raw = b, a
            else:
                tala_raw, composer_raw = a, b
                flags.append("tail fields did not strongly match tala/composer; verify")
        elif len(tail) == 1:
            if strong_tala(tail[0]):
                tala_raw = tail[0]
            else:
                composer_raw = tail[0]

    # Parenthetical extraction from composition / tala / composer
    if comp_raw:
        base, parens = strip_parentheticals(comp_raw)
        result["composition_raw"] = base
        if base != comp_raw:
            notes.extend(parens)
    if tala_raw:
        base, parens = strip_parentheticals(tala_raw)
        result["tala_raw"] = base
        notes.extend(parens)
    if composer_raw:
        base, parens = strip_parentheticals(composer_raw)
        result["composer_raw"] = base
        notes.extend(parens)
        if base and norm(base) in ("unknown", "not known"):
            result["composer_raw"] = None
            flags.append("composer listed as Unknown in source")
    if comp_raw and not result["composition_raw"]:
        result["composition_raw"] = comp_raw

    # Ragamalika special handling
    if first_n == "ragamalika" or first_n.startswith("ragamalika "):
        result["kind"] = "ragamalika"
        if result["composition_raw"]:
            result["display_title"] = result["composition_raw"]
        else:
            result["display_title"] = raw.strip()
    elif result["composition_raw"]:
        result["display_title"] = result["composition_raw"]
    else:
        result["display_title"] = raw.strip()

    result["notes"] = notes
    return result


def parse_description(description: str, pools: dict[str, list[dict]]) -> dict:
    description = json_escape_8bit(description or "")
    lines = description.splitlines()
    track_matches = []
    for line in lines:
        m = TRACK_RE.match(line.strip())
        if m:
            track_matches.append((m.group(1), m.group(2)))
    track_line_set = {line.strip() for line in lines if TRACK_RE.match(line.strip())}
    performers = parse_performers(description, track_line_set)
    performances = []
    for i, (ts, raw) in enumerate(track_matches, 1):
        performances.append(parse_track(i, ts, raw, pools, performers))
    return {"performers": performers, "performances": performances}


# ── matching + recording similarity ───────────────────────────────────────────

def resolve_track_matches(track: dict, pools: dict[str, list[dict]]) -> None:
    matches: dict[str, dict] = {}

    if track.get("raga_raw"):
        r = match_candidates(track["raga_raw"], pools["ragas"])
        # Ragamalika is a deliberate non-match, not a missing raga.
        if track.get("kind") == "ragamalika" or norm(track["raga_raw"]) == "ragamalika":
            r["status"] = "SPECIAL"
            r["resolved_id"] = "ragamalika" if any(c.get("id") == "ragamalika" for c in r.get("exact", [])) else None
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
    if track.get("composition_raw"):
        comp_matches = []
        raw = track["composition_raw"]
        # direct match on the composition text
        m = match_candidates(raw, pools["compositions"], threshold=0.65)
        if context_raga:
            for c in m["exact"] + m["close"]:
                if c.get("meta", {}).get("raga_id") == context_raga:
                    c["context_note"] = f"raga matches {context_raga}"
        matches["composition"] = m
    if track.get("composer_raw"):
        matches["composer"] = match_candidates(track["composer_raw"], pools["composers"])
    if track.get("tala_raw"):
        matches["tala"] = match_candidates(track["tala_raw"], pools["talas"], threshold=0.72)

    # Explicitly flag missing source fields (do not silently leave blanks).
    if track.get("kind") in ("composition", "ragamalika"):
        if not track.get("composition_raw"):
            track["flags"].append("composition title not given in source")
        if not track.get("composer_raw"):
            track["flags"].append("composer not given in source")
        if not track.get("tala_raw"):
            track["flags"].append("tala not given in source")
    elif track.get("kind") == "pallavi":
        if not track.get("tala_raw"):
            track["flags"].append("tala not given in source")
    elif track.get("kind") == "tani":
        if not track.get("tala_raw"):
            track["flags"].append("tala not given in source")

    # Warn when an exact composition's catalog raga/composer conflicts with the
    # separately parsed raga/composer on the track.
    comp_m = matches.get("composition")
    if comp_m and comp_m.get("status") == "EXACT" and comp_m.get("exact"):
        cm = comp_m["exact"][0].get("meta", {})
        raga_id = (matches.get("raga") or {}).get("resolved_id")
        composer_id = (matches.get("composer") or {}).get("resolved_id")
        if raga_id and cm.get("raga_id") and cm["raga_id"] != raga_id:
            track["flags"].append(
                f"composition raga `{cm['raga_id']}` conflicts with parsed raga `{raga_id}`"
            )
        if composer_id and cm.get("composer_id") and cm["composer_id"] != composer_id:
            track["flags"].append(
                f"composition composer `{cm['composer_id']}` conflicts with parsed composer `{composer_id}`"
            )

    track["matches"] = matches


def match_performers(performers: list[dict], pools: dict[str, list[dict]]) -> None:
    for p in performers:
        m = match_candidates(p["raw_name"], pools["musicians"])
        p["match"] = m
        if p.get("role_valid") is False:
            p.setdefault("flags", []).append(f"role '{p['role']}' not in roles.py vocabulary")


def extract_date_candidates(title: str, description: str) -> list[dict]:
    text = f"{title}\n{description}"
    found: dict[str, dict] = {}
    months = {
        "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
        "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
        "november": 11, "december": 12,
    }
    # DD.MM.YYYY / DD-MM-YYYY / DD/MM/YYYY
    for m in re.finditer(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", text):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            iso = f"{y:04d}-{mo:02d}-{d:02d}"
            found.setdefault(iso, {"iso": iso, "raw": m.group(0),
                                   "where": "title" if m.group(0) in title else "description"})
    # 29 October 1978 / 29th October 1978
    for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})\b", text):
        mo = months.get(m.group(2).lower())
        if mo:
            iso = f"{int(m.group(3)):04d}-{mo:02d}-{int(m.group(1)):02d}"
            found.setdefault(iso, {"iso": iso, "raw": m.group(0),
                                   "where": "title" if m.group(0) in title else "description"})
    # October 29, 1978
    for m in re.finditer(r"\b([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})\b", text):
        mo = months.get(m.group(1).lower())
        if mo:
            iso = f"{int(m.group(3)):04d}-{mo:02d}-{int(m.group(2)):02d}"
            found.setdefault(iso, {"iso": iso, "raw": m.group(0),
                                   "where": "title" if m.group(0) in title else "description"})
    # bare year candidates (fallback)
    years = sorted(set(re.findall(r"\b(19\d{2}|20\d{2})\b", title)))
    return {"dates": list(found.values()), "title_years": years}


def extract_venue_candidates(title: str, description: str, g: CarnaticGraph) -> list[str]:
    cands: list[str] = []
    patterns = [
        r"\bat\s+(?:the\s+)?([A-Z][A-Za-z.&'’\- ]{2,60}?(?:Academy|Sabha|Hall|Club|Mandapam|Temple|Auditorium|Trust|Association|Samaj|Sangha|Bhavan))",
        r"\bLive at\s+([^|,\n]{3,60})",
        r"\bheld at\s+(?:the\s+)?([^,.;\n]{3,60})",
    ]
    for pat in patterns:
        for m in re.finditer(pat, title + "\n" + description):
            v = re.sub(r"\s+", " ", m.group(1)).strip(" -–—,.")
            if v and not any(norm(v) == norm(c) for c in cands):
                cands.append(v)
    # Existing venue strings from recordings that overlap the source text
    source_norm = norm(title + " " + description)
    venues = Counter()
    for rec in g.get_all_recordings():
        v = rec.get("venue")
        if not v:
            continue
        venues[v] += 1
    for v in sorted(venues):
        # Only surface an existing venue string when its core hall name occurs
        # contiguously in the source text (avoid matching stray name words).
        core = norm(v.split(",")[0])
        venue_words = ("academy", "sabha", "hall", "club", "mandapam", "temple",
                       "auditorium", "trust", "association", "samaj", "sangha", "bhavan")
        if (len(core.split()) >= 2 and any(w in core for w in venue_words)
                and len(core) >= 6 and core in source_norm):
            if not any(norm(v.split("(")[0]) == norm(c.split("(")[0]) for c in cands):
                cands.append(v + "  (existing venue string)")
    return cands[:6]


def slugify(s: str) -> str:
    return "_".join(norm(s).split())


def find_close_recordings(meta: dict, performers: list[dict], performances: list[dict],
                          g: CarnaticGraph, date_info: dict) -> dict:
    video_id = meta.get("video_id")
    title = meta.get("title", "")
    description = meta.get("description", "")
    date_iso = date_info["dates"][0]["iso"] if date_info["dates"] else None
    year = date_iso[:4] if date_iso else (date_info["title_years"][0] if date_info["title_years"] else None)

    matched_ids = set()
    for p in performers:
        m = p.get("match") or {}
        if m.get("resolved_id"):
            matched_ids.add(m["resolved_id"])
        for c in m.get("exact", [])[:1]:
            matched_ids.add(c["id"])
        # include the strongest close candidate for duplicate sanity checks
        for c in (m.get("close") or [])[:1]:
            if c.get("score", 0) >= 0.90:
                matched_ids.add(c["id"])
    primary_ids = [p["match"]["resolved_id"] for p in performers
                   if (p.get("match") or {}).get("resolved_id")]

    matched_comps = {t["matches"]["composition"].get("resolved_id")
                     for t in performances if (t.get("matches") or {}).get("composition")}
    matched_comps.discard(None)

    exact_url_hits: list[dict] = []
    # structured recordings
    for rec in g.get_all_recordings():
        if rec.get("video_id") == video_id:
            exact_url_hits.append({
                "kind": "recording",
                "node_id": rec.get("id"),
                "label": rec.get("title"),
                "url": rec.get("url"),
                "date": rec.get("date"),
            })
    # legacy youtube entries
    for node in g.get_all_musicians():
        for idx, yt in enumerate(node.get("youtube", [])):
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
        rec_title = rec.get("title", "")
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
        if rec_venue and title:
            vsim = difflib.SequenceMatcher(None, norm(rec_venue), norm(title)).ratio()
            # also test extracted venue words against rec_venue
            venue_hit = any(norm(part) and norm(part) in norm(rec_venue)
                            for part in extract_venue_candidates(title, description, g))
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

    # All structured recordings featuring any matched performer (duplicate sanity check)
    performer_recordings = defaultdict(list)
    for rec in all_recs:
        for sess in rec.get("sessions", []):
            for pf in sess.get("performers", []):
                mid = pf.get("musician_id")
                if mid in matched_ids:
                    if rec["id"] not in [r[0] for r in performer_recordings[mid]]:
                        performer_recordings[mid].append((rec["id"], rec.get("title", ""), rec.get("date", "")))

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
            cs = ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in display_close[:4])
            shown = len(display_close)
            total = m.get("close_total", len(close)) if status != "EXACT" else len(display_close)
            more = f" +{total - shown}" if total > shown else ""
            parts.append(f"close: {cs}{more}")
        elif status == "EXACT":
            pass
    elif status == "MISSING" and weak:
        parts.append("weak: " + ", ".join(f"`{c['id']}`({c['score']:.2f})" for c in weak[:3]))
    return "; ".join(parts) if parts else status


def build_report(meta: dict, parsed: dict, pools: dict[str, list[dict]],
                 g: CarnaticGraph, date_info: dict, venue_cands: list[str],
                 close_info: dict) -> str:
    lines: list[str] = []
    title = meta.get("title", "")
    vid = meta.get("video_id", "")
    uploader = meta.get("uploader") or meta.get("channel") or ""
    upload_date = meta.get("upload_date") or ""
    duration = meta.get("duration")
    description = meta.get("description") or ""
    performers = parsed["performers"]
    performances = parsed["performances"]

    lines.append(f"# Vaak import preview — {vid}")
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
    if "vaak" not in uploader.lower():
        lines.append("- **WARNING:** uploader/channel name does not contain 'Vaak' — confirm this is a Vaak upload.")
    lines.append(f"- **Description track lines:** {len(performances)}")
    lines.append("")

    # date / venue proposals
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
    lines.append("- **Title / short_title / recording id:** not auto-finalized — propose in the review and get developer approval (ID is permanent).")
    lines.append("")

    # performers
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
            role_valid = "yes" if p.get("role_valid") else "NO — check roles.py"
            lines.append(
                f"| {p['raw_name']} | `{p['role']}` (source: {p['role_raw']}) | {role_valid} | {match_txt} | {close_txt} |"
            )
    lines.append("")

    # tracklist
    lines.append(f"## Tracklist ({len(performances)} timestamped lines)")
    lines.append("")
    if not performances:
        lines.append("⚠️ No timestamped track lines were parsed from the description. Ask the developer for the tracklist.")
    else:
        lines.append("| # | Timestamp | Raga → match | Composition → match | Composer → match | Tala → match | Display / type / notes | Flags |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for t in performances:
            m = t.get("matches", {})
            raga_m = m.get("raga")
            comp_m = m.get("composition")
            com_m = m.get("composer")
            tala_m = m.get("tala")
            raga_cell = (f"`{t['raga_raw']}` → {fmt_match(raga_m)}" if t.get("raga_raw") else "—")
            comp_cell = (f"`{t['composition_raw']}` → {fmt_match(comp_m)}" if t.get("composition_raw") else "—")
            com_cell = (f"`{t['composer_raw']}` → {fmt_match(com_m)}" if t.get("composer_raw") else "—")
            tala_cell = (f"`{t['tala_raw']}` → {fmt_match(tala_m)}" if t.get("tala_raw") else "—")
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

    # missing / ambiguous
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
                        meta_txt = f" [raga: {cm.get('raga_id')}, composer: {cm.get('composer_id')}, tala: {cm.get('tala')}]"
                    if field == "composer":
                        meta_txt = f" [compositions: {c.get('meta', {}).get('compositions')}]"
                    lines.append(f"  - candidate: `{c['id']}` {c.get('label')} (score {c['score']:.2f}, {c['match_type']}){meta_txt}")
    # Missing source fields explicitly flagged on tracks
    for t in performances:
        for fl in t.get("flags") or []:
            if fl in ("composer not given in source", "tala not given in source",
                      "composition title not given in source"):
                missing_count += 1
                lines.append(f"- **Track {t['performance_index']}** ({t['timestamp']}): {fl}")
    if missing_count == 0:
        lines.append("None — every parsed entity has a unique exact match (still verify close alternatives below).")
    lines.append("")

    # close-match / duplicate report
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

    # classification summary: existing vs new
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
                f"`{c['id']}`" + (f" \"{c['label']}\"" if c.get('label') else "") +
                f" ({c['score']:.2f}" +
                (f", {c['match_type']}" if c.get('match_type') else "") + ")"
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
    ap = argparse.ArgumentParser(description="Read-only Vaak concert import preview")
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
    parsed = parse_description(meta.get("description") or "", pools)
    match_performers(parsed["performers"], pools)
    for t in parsed["performances"]:
        resolve_track_matches(t, pools)

    date_info = extract_date_candidates(meta.get("title", ""), meta.get("description") or "")
    venue_cands = extract_venue_candidates(meta.get("title", ""), meta.get("description") or "", g)
    close_info = find_close_recordings(meta, parsed["performers"], parsed["performances"], g, date_info)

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
            "performers": parsed["performers"],
            "performances": parsed["performances"],
            "duplicate_report": close_info,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    else:
        print(build_report(meta, parsed, pools, g, date_info, venue_cands, close_info))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
