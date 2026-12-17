#!/usr/bin/env python3
"""
bani_add.py — Consume a bani-add bundle JSON and populate the data directories.

Usage:
    bani-add  bundle.json
    python3 carnatic/bani_add.py  bundle.json

Bundle schema reference: ADR-083 (plans/ADR-083-bani-add-bundle-canonical-write-channel.md).
Delta ops (schema_version 2): ADR-097 (plans/ADR-097-bundle-deltas-and-unified-edit-forms.md).

Bundle envelope (schema_version 1 — still accepted):

  {
    "schema_version": 1,
    "generated_at":   "<ISO timestamp>",
    "items": {
      "ragas":        [ { raga fields … } ],
      "musicians":    [ { "type": "new",            musician fields + "youtube": […] }
                      | { "type": "youtube_append", "musician_id": "…", "youtube": […] } ],
      "compositions": [ { composition fields … } ],
      "recordings":   [ { recording fields — written as-is to data/recordings/ } ],
      "edges":        [ { "source": "…", "target": "…", "confidence": 0.9,
                          "source_url": "…", "note": "…" } ]
    }
  }

schema_version 2 adds an optional "op" field to every item (ADR-097 §2):
  op: "create"   — default (omitted = create); today's behaviour
  op: "patch"    — update a single field on an existing entity
  op: "append"   — push one element onto an array on an existing entity
  op: "annotate" — append a note to the entity's notes[] vector

Whitelisted item types: ragas, musicians, compositions, recordings, edges, talas.
(The "composers" key is deprecated as of ADR-110; bundles containing it are
accepted via a deprecation shim that routes each item through _process_musicians.)
Unknown item types are rejected with a named error — silent drops are forbidden.

Processing order: ragas → compositions → musicians → recordings → edges.
Compositions must precede musicians so that segment composition_id references
(appended to youtube[vid].segments) resolve correctly during musician processing.

Version contract (§3 of ADR-083):
  - bundles with schema_version > MAX_VERSION are refused immediately.
  - bundles with schema_version < MAX_VERSION are accepted (v1 bundles ingest unchanged under v2).

Exit codes:
  0 — all items written or skipped (no errors)
  1 — at least one error (see output)
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import os
from datetime import datetime, timezone
from pathlib import Path

# Path bootstrap for direct invocation
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent.parent))

from carnatic.writer import (
    CarnaticWriter,
    _default_musicians_path,
    _default_compositions_path,
    _default_ragas_path,
    PATCHABLE_MUSICIAN_FIELDS,
    PATCHABLE_EDGE_FIELDS,
    PATCHABLE_RAGA_FIELDS,
    PATCHABLE_COMPOSITION_FIELDS,
    PATCHABLE_RECORDING_FIELDS,  # ADR-143 §6
    WriteResult,
)


# ── helpers ────────────────────────────────────────────────────────────────────

def _default_recordings_path() -> Path:
    return Path(__file__).parent / "data" / "recordings"


def _default_playlists_path() -> Path:
    return Path(__file__).parent / "data" / "playlists"


def _atomic_write_recording(recordings_dir: Path, rec: dict) -> None:
    """Write a recording file atomically to recordings/{id}.json."""
    rec_id = rec.get("id")
    if not rec_id:
        raise ValueError("recording has no 'id' field")
    dest = recordings_dir / f"{rec_id}.json"
    text = json.dumps(rec, indent=2, ensure_ascii=False) + "\n"
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=recordings_dir,
        suffix=".tmp", delete=False
    ) as f:
        f.write(text)
        tmp = Path(f.name)
    os.replace(tmp, dest)


def _print_result(result: WriteResult) -> None:
    print(f"  {result.message}")


def _summary_line(added: int, skipped: int, errors: int) -> str:
    parts = [f"Added {added}", f"Skipped {skipped}", f"Errors {errors}"]
    return "  " + " · ".join(parts)


# ── item processors ───────────────────────────────────────────────────────────

def _process_ragas(
    ragas: list[dict],
    writer: CarnaticWriter,
    comp_path: Path,
    ragas_path: Path,
) -> tuple[int, int, int]:
    added = skipped = errors = 0
    for r in ragas:
        op = r.get("op", "create")

        if op == "patch":
            raga_id     = r.get("id")
            fields_dict = r.get("fields")
            field       = r.get("field")
            value       = r.get("value")
            if not raga_id:
                print(f"  ERROR  raga patch missing 'id': {r}")
                errors += 1
                continue
            if fields_dict and isinstance(fields_dict, dict):
                patch_errors = 0
                for f_name, f_value in fields_dict.items():
                    result = writer.patch_raga(
                        comp_path, raga_id=raga_id, field=f_name, value=f_value,
                        ragas_path=ragas_path,
                    )
                    _print_result(result)
                    if result.ok:        added   += 1
                    elif result.skipped: skipped += 1
                    else:                patch_errors += 1
                if patch_errors:
                    errors += 1
                continue
            if not field:
                print(f"  ERROR  raga patch missing 'field' or 'fields': {r}")
                errors += 1
                continue
            result = writer.patch_raga(
                comp_path, raga_id=raga_id, field=field, value=value,
                ragas_path=ragas_path,
            )

        elif op == "annotate":
            result = writer.add_note(
                entity_type="raga", entity_id=r.get("id", ""),
                note_text=r.get("note", {}).get("text", ""),
                source_url=r.get("note", {}).get("source_url"),
                added_at=r.get("note", {}).get("added_at"),
                compositions_path=comp_path, ragas_path=ragas_path,
            )

        elif op == "create":
            if not r.get("id") or not r.get("name"):
                print(f"  ERROR  raga missing 'id' or 'name': {r}")
                errors += 1
                continue
            src = r.get("sources", [{}])[0] if r.get("sources") else {}
            # Route Hindustani ragas through add_her_raga to preserve thaat/HER fields
            if r.get("tradition") == "hindustani":
                result = writer.add_her_raga(
                    comp_path,
                    id=r["id"],
                    name=r["name"],
                    source_url=src.get("url", ""),
                    source_label=src.get("label", ""),
                    aliases=r.get("aliases"),
                    thaat=r.get("thaat"),
                    notes=r.get("notes"),
                    ragas_path=ragas_path,
                )
            else:
                result = writer.add_raga(
                    comp_path,
                    id=r["id"],
                    name=r["name"],
                    source_url=src.get("url", ""),
                    source_label=src.get("label", ""),
                    aliases=r.get("aliases"),
                    melakarta=r.get("melakarta"),
                    parent_raga=r.get("parent_raga"),
                    notes=r.get("notes"),
                    tradition=r.get("tradition", "carnatic"),
                    ragas_path=ragas_path,
                )

        elif op == "append":
            # ADR-115: append a value onto a raga array field (e.g. hindustani_equivalents).
            # ADR-210: aliases append (UI uses array:"aliases").
            raga_id = r.get("id")
            field   = r.get("field") or r.get("array")
            value   = r.get("value")
            if not raga_id or not field:
                print(f"  ERROR  raga append missing 'id' or 'field'/'array': {r}")
                errors += 1
                continue
            if field == "hindustani_equivalents":
                result = writer.link_her(
                    comp_path,
                    carnatic_raga_id=raga_id,
                    her_id=value,
                    ragas_path=ragas_path,
                )
            elif field == "aliases":
                result = writer.add_alias(
                    entity_type="raga", entity_id=raga_id, alias=value,
                    compositions_path=comp_path, ragas_path=ragas_path,
                )
            else:
                print(f"  ERROR  raga append: unsupported field '{field}'. Supported: hindustani_equivalents, aliases")
                errors += 1
                continue

        else:
            print(f"  ERROR  raga item has unknown op '{op}'. Known ops: create, patch, annotate, append.")
            errors += 1
            continue

        _print_result(result)
        if result.ok:
            added += 1
        elif result.skipped:
            skipped += 1
        else:
            errors += 1
    return added, skipped, errors


def _process_musicians(
    musicians: list[dict],
    writer: CarnaticWriter,
    musicians_path: Path,
    comp_path: Path,
    ragas_path: Path,
) -> tuple[int, int, int]:
    added = skipped = errors = 0
    for m in musicians:
        op        = m.get("op")          # v2 delta ops (ADR-097 §2)
        item_type = m.get("type", "new") # v1 type discriminator (kept for compat)

        # ── v2: patch a single field or multiple fields on an existing musician ──
        if op == "patch":
            musician_id = m.get("id")
            fields_dict = m.get("fields")   # ADR-108: multi-field patch dict
            field       = m.get("field", "")
            value       = m.get("value")

            if not musician_id:
                print(f"  ERROR  musician patch missing 'id': {m}")
                errors += 1
                continue

            # ADR-108: { op:"patch", id, fields:{ born:1976, instrument:"vocal" } }
            if fields_dict and isinstance(fields_dict, dict):
                if not fields_dict:
                    print(f"  SKIP   musician patch has empty fields dict: {m}")
                    skipped += 1
                    continue
                patch_errors = 0
                for f_name, f_value in fields_dict.items():
                    result = writer.patch_musician(
                        musicians_path, musician_id=musician_id, field=f_name, value=f_value,
                    )
                    _print_result(result)
                    if result.ok:        added   += 1
                    elif result.skipped: skipped += 1
                    else:                patch_errors += 1
                if patch_errors:
                    errors += 1
                continue

            # Legacy single-field patch: { op:"patch", id, field, value }
            if not field:
                print(f"  ERROR  musician patch missing 'field' or 'fields': {m}")
                errors += 1
                continue

            # Nested path: youtube[<vid>].segments[<i>].<field> — ADR-101
            import re as _re
            _seg_m = _re.match(
                r"youtube\[([A-Za-z0-9_-]{11})\]\.segments\[(\d+)\]\.(.*)", field
            )
            _yt_m = None if _seg_m else _re.match(
                r"youtube\[([A-Za-z0-9_-]{11})\]\.(label|year)", field
            )
            if _seg_m:
                vid            = _seg_m.group(1)
                seg_index      = int(_seg_m.group(2))
                seg_field      = _seg_m.group(3)
                at_offset      = m.get("at_offset_seconds")
                result = writer.patch_lecdem_segment(
                    musicians_path,
                    musician_id=musician_id,
                    vid=vid,
                    segment_index=seg_index,
                    field=seg_field,
                    value=value,
                    at_offset_seconds=int(at_offset) if at_offset is not None else None,
                    compositions_path=comp_path,
                    ragas_path=ragas_path,
                )
            elif _yt_m:
                result = writer.patch_youtube_entry(
                    musicians_path,
                    musician_id=musician_id,
                    vid=_yt_m.group(1),
                    field=_yt_m.group(2),
                    value=value,
                )
            else:
                result = writer.patch_musician(
                    musicians_path, musician_id=musician_id, field=field, value=value,
                )
            _print_result(result)
            if result.ok:       added   += 1
            elif result.skipped: skipped += 1
            else:                errors  += 1
            continue

        # ── v2: append one element to a musician array ────────────────────────
        if op == "append":
            musician_id = m.get("id")
            array_sel   = m.get("array", "")
            value       = m.get("value", {})

            # ── compat: old entry_forms.js emitted a flat add_lecdem_subject shape
            # instead of the standard array-selector format. Convert on the fly.
            if not array_sel and m.get("type") == "add_lecdem_subject":
                vid_raw = m.get("video_id", "")
                axis    = m.get("axis", "")
                subj    = m.get("subject_id", "")
                if vid_raw and axis and subj:
                    array_sel = f"youtube[{vid_raw}].subjects.{axis}"
                    value     = subj

            if not musician_id or not array_sel:
                print(f"  ERROR  musician append missing 'id' or 'array': {m}")
                errors += 1
                continue

            if array_sel == "aliases":
                alias_vals = value if isinstance(value, list) else [value]
                result = None
                for av in alias_vals:
                    result = writer.add_alias(
                        entity_type="musician", entity_id=musician_id, alias=str(av),
                        musicians_path=musicians_path,
                    )
                    _print_result(result)
                    if result.ok:        added   += 1
                    elif result.skipped: skipped += 1
                    else:                errors  += 1
                continue

            if array_sel == "youtube":
                # value may be a single YoutubeEntryItem dict OR a list of them
                # (the focused YouTube form emits a list; older paths emit a dict)
                raw_value = m.get("value", {})
                yt_list = raw_value if isinstance(raw_value, list) else [raw_value]
                for yt in yt_list:
                    if not isinstance(yt, dict) or not yt.get("url"):
                        print(f"  ERROR  musician append youtube missing 'url' for {musician_id}")
                        errors += 1
                        continue
                    result = writer.add_youtube(
                        musicians_path,
                        musician_id=musician_id,
                        url=yt["url"],
                        label=yt.get("label", ""),
                        composition_id=yt.get("composition_id"),
                        raga_id=yt.get("raga_id"),
                        year=yt.get("year"),
                        version=yt.get("version"),
                        tala=yt.get("tala"),
                        performers=yt.get("performers"),
                        kind=yt.get("kind"),
                        subjects=yt.get("subjects"),
                        compositions_path=comp_path,
                        ragas_path=ragas_path,
                    )
                    _print_result(result)
                    if result.ok:        added   += 1
                    elif result.skipped:
                        skipped += 1
                        # Entry already exists — still apply any performers included
                        # in the bundle (entry form always emits array:'youtube', even
                        # for performer-only additions to an existing video).
                        for perf in (yt.get("performers") or []):
                            if not isinstance(perf, dict):
                                continue
                            pr = writer.add_youtube_performer(
                                musicians_path,
                                musician_id=musician_id,
                                url=yt["url"],
                                performer_id=perf.get("musician_id"),
                                role=perf.get("role", ""),
                                unmatched_name=perf.get("unmatched_name"),
                            )
                            _print_result(pr)
                            if pr.ok:        added   += 1
                            elif pr.skipped: skipped += 1
                            else:            errors  += 1
                    else:                errors  += 1
                continue
            elif array_sel.startswith("youtube[") and ".performers" in array_sel:
                # e.g. "youtube[dQw4w9WgXcQ].performers"
                import re as _re
                m_sel = _re.match(r"youtube\[([A-Za-z0-9_-]{11})\]\.performers", array_sel)
                if not m_sel:
                    print(f"  ERROR  malformed append array selector: {array_sel!r}")
                    errors += 1
                    continue
                vid = m_sel.group(1)
                perf_list = value if isinstance(value, list) else [value]
                result = None
                for perf in perf_list:
                    if not isinstance(perf, dict):
                        print(f"  ERROR  performer entry must be a dict: {perf!r}")
                        errors += 1
                        continue
                    result = writer.add_youtube_performer(
                        musicians_path,
                        musician_id=musician_id,
                        url=f"https://www.youtube.com/watch?v={vid}",
                        performer_id=perf.get("musician_id"),
                        role=perf.get("role", ""),
                        unmatched_name=perf.get("unmatched_name"),
                    )
                    _print_result(result)
                    if result.ok:        added   += 1
                    elif result.skipped: skipped += 1
                    else:                errors  += 1
                if result is not None:
                    continue
            elif array_sel.startswith("youtube[") and ".subjects" in array_sel:
                import re as _re
                m_sel = _re.match(r"youtube\[([A-Za-z0-9_-]{11})\]\.subjects\.(.*)", array_sel)
                if not m_sel:
                    print(f"  ERROR  malformed append array selector: {array_sel!r}")
                    errors += 1
                    continue
                vid     = m_sel.group(1)
                sub_key = m_sel.group(2)  # e.g. "raga_ids"
                result = writer.add_lecdem_subject(
                    musicians_path,
                    musician_id=musician_id,
                    url=f"https://www.youtube.com/watch?v={vid}",
                    axis=sub_key,
                    subject_id=value,
                )
            elif array_sel.startswith("youtube[") and ".segments" in array_sel:
                # e.g. "youtube[dQw4w9WgXcQ].segments" — ADR-101
                import re as _re
                m_sel = _re.match(r"youtube\[([A-Za-z0-9_-]{11})\]\.segments$", array_sel)
                if not m_sel:
                    print(f"  ERROR  malformed append array selector: {array_sel!r}")
                    errors += 1
                    continue
                vid = m_sel.group(1)
                result = writer.add_lecdem_segment(
                    musicians_path,
                    musician_id=musician_id,
                    vid=vid,
                    segment_dict=value if isinstance(value, dict) else {},
                    compositions_path=comp_path,
                    ragas_path=ragas_path,
                )
            else:
                print(f"  ERROR  musician append: unsupported array selector {array_sel!r}.")
                errors += 1
                continue
            _print_result(result)
            if result.ok:       added   += 1
            elif result.skipped: skipped += 1
            else:                errors  += 1
            continue

        # ── v2: annotate musician with a note ─────────────────────────────────
        if op == "annotate":
            result = writer.add_note(
                entity_type="musician", entity_id=m.get("id", ""),
                note_text=m.get("note", {}).get("text", ""),
                source_url=m.get("note", {}).get("source_url"),
                added_at=m.get("note", {}).get("added_at"),
                musicians_path=musicians_path,
            )
            _print_result(result)
            if result.ok:       added   += 1
            elif result.skipped: skipped += 1
            else:                errors  += 1
            continue

        # ── v1 compat: youtube_append ─────────────────────────────────────────
        if item_type == "youtube_append":
            musician_id = m.get("musician_id")
            if not musician_id:
                print("  ERROR  youtube_append item missing 'musician_id'")
                errors += 1
                continue
            for yt in m.get("youtube", []):
                if not yt.get("url"):
                    print(f"  ERROR  youtube entry missing 'url' for musician {musician_id}")
                    errors += 1
                    continue
                result = writer.add_youtube(
                    musicians_path,
                    musician_id=musician_id,
                    url=yt["url"],
                    label=yt.get("label", ""),
                    composition_id=yt.get("composition_id"),
                    raga_id=yt.get("raga_id"),
                    year=yt.get("year"),
                    version=yt.get("version"),
                    tala=yt.get("tala"),
                    performers=yt.get("performers"),
                    kind=yt.get("kind"),
                    subjects=yt.get("subjects"),
                    compositions_path=comp_path,
                    ragas_path=ragas_path,
                )
                _print_result(result)
                if result.ok:       added   += 1
                elif result.skipped: skipped += 1
                else:                errors  += 1
            continue

        # ── unknown v2 op (op was set but not recognised) ─────────────────────
        if op is not None and op != "create":
            print(f"  ERROR  musician item has unknown op '{op}'. Known ops: create, patch, append, annotate.")
            errors += 1
            continue

        # ── create (default) — add new musician node + YouTube entries ─────────
        if not m.get("id") or not m.get("label"):
            print(f"  ERROR  musician missing 'id' or 'label': {m}")
            errors += 1
            continue
        src = m.get("sources", [{}])[0] if m.get("sources") else {}
        result = writer.add_musician(
            musicians_path,
            id=m["id"],
            label=m["label"],
            era=m.get("era", "contemporary"),
            instrument=m.get("instrument", "vocal"),
            source_url=src.get("url", ""),
            source_label=src.get("label", ""),
            source_type=src.get("type"),
            born=m.get("born"),
            died=m.get("died"),
            bani=m.get("bani"),
            aliases=m.get("aliases"),
        )
        _print_result(result)
        if result.ok:       added   += 1
        elif result.skipped: skipped += 1
        else:
            errors += 1
            continue  # skip youtube entries if musician creation failed

        # Add YouTube entries for the new musician
        for yt in m.get("youtube", []):
            if not yt.get("url"):
                continue
            yt_result = writer.add_youtube(
                musicians_path,
                musician_id=m["id"],
                url=yt["url"],
                label=yt.get("label", ""),
                composition_id=yt.get("composition_id"),
                raga_id=yt.get("raga_id"),
                year=yt.get("year"),
                version=yt.get("version"),
                tala=yt.get("tala"),
                performers=yt.get("performers"),
                kind=yt.get("kind"),
                subjects=yt.get("subjects"),
                compositions_path=comp_path,
                ragas_path=ragas_path,
            )
            _print_result(yt_result)
            if yt_result.ok:       added   += 1
            elif yt_result.skipped: skipped += 1
            else:                   errors  += 1

    return added, skipped, errors


def _process_talas(
    talas: list[dict],
    writer: CarnaticWriter,
) -> tuple[int, int, int]:
    added = skipped = errors = 0
    for t in talas:
        if not t.get("id") or not t.get("label"):
            print(f"  ERROR  tala missing 'id' or 'label': {t}")
            errors += 1
            continue
        result = writer.add_tala(
            id=t["id"],
            label=t["label"],
            search_terms=t.get("searchTerms"),
        )
        _print_result(result)
        if result.ok:
            added += 1
        elif result.skipped:
            skipped += 1
        else:
            errors += 1
    return added, skipped, errors


def _process_compositions(
    compositions: list[dict],
    writer: CarnaticWriter,
    comp_path: Path,
    ragas_path: Path,
) -> tuple[int, int, int]:
    added = skipped = errors = 0
    for c in compositions:
        op = c.get("op", "create")

        if op == "patch":
            comp_id     = c.get("id")
            fields_dict = c.get("fields")
            field       = c.get("field")
            value       = c.get("value")
            if not comp_id:
                print(f"  ERROR  composition patch missing 'id': {c}")
                errors += 1
                continue
            if fields_dict and isinstance(fields_dict, dict):
                patch_errors = 0
                for f_name, f_value in fields_dict.items():
                    result = writer.patch_composition(
                        comp_path, composition_id=comp_id, field=f_name, value=f_value,
                    )
                    _print_result(result)
                    if result.ok:        added   += 1
                    elif result.skipped: skipped += 1
                    else:                patch_errors += 1
                if patch_errors:
                    errors += 1
                continue
            if not field:
                print(f"  ERROR  composition patch missing 'field' or 'fields': {c}")
                errors += 1
                continue
            result = writer.patch_composition(
                comp_path, composition_id=comp_id, field=field, value=value,
            )

        elif op == "annotate":
            result = writer.add_note(
                entity_type="composition", entity_id=c.get("id", ""),
                note_text=c.get("note", {}).get("text", ""),
                source_url=c.get("note", {}).get("source_url"),
                added_at=c.get("note", {}).get("added_at"),
                compositions_path=comp_path,
            )

        elif op == "append":
            comp_id = c.get("id")
            array_sel = c.get("array") or c.get("field")
            value = c.get("value")
            if not comp_id or array_sel != "aliases":
                print(f"  ERROR  composition append: unsupported array/field {array_sel!r}")
                errors += 1
                continue
            alias_vals = value if isinstance(value, list) else [value]
            result = None
            for av in alias_vals:
                result = writer.add_alias(
                    entity_type="composition", entity_id=comp_id, alias=str(av),
                    compositions_path=comp_path,
                )
                _print_result(result)
                if result.ok:        added   += 1
                elif result.skipped: skipped += 1
                else:                errors  += 1
            continue

        elif op == "create":
            if not c.get("id") or not c.get("title"):
                print(f"  ERROR  composition missing 'id' or 'title': {c}")
                errors += 1
                continue
            src = c.get("sources", [{}])[0] if c.get("sources") else {}
            result = writer.add_composition(
                comp_path,
                id=c["id"],
                title=c["title"],
                composer_id=c.get("composer_id", ""),
                raga_id=c.get("raga_id", ""),
                tala=c.get("tala"),
                language=c.get("language"),
                aliases=c.get("aliases"),
                source_url=src.get("url"),
                source_label=src.get("label"),
                source_type=src.get("type"),
                notes=c.get("notes"),
                ragas_path=ragas_path,
            )

        else:
            print(f"  ERROR  composition item has unknown op '{op}'. Known ops: create, patch, append, annotate.")
            errors += 1
            continue

        _print_result(result)
        if result.ok:
            added += 1
        elif result.skipped:
            skipped += 1
        else:
            errors += 1
    return added, skipped, errors


def _process_recordings(
    recordings: list[dict],
    recordings_path: Path,
    writer: CarnaticWriter,
    comp_path: Path | None = None,
    ragas_path: Path | None = None,
) -> tuple[int, int, int]:
    added = skipped = errors = 0
    if not recordings_path.exists():
        recordings_path.mkdir(parents=True, exist_ok=True)
    for rec in recordings:
        op = rec.get("op", "create")

        if op == "annotate":
            # ADR-143 §6: annotate_recording is just add_note with entity_type='recording';
            # the dedicated writer method is a facade kept for symmetry with the chip Edit form.
            result = writer.add_note(
                entity_type="recording", entity_id=rec.get("id", ""),
                note_text=rec.get("note", {}).get("text", ""),
                source_url=rec.get("note", {}).get("source_url"),
                added_at=rec.get("note", {}).get("added_at"),
                recordings_path=recordings_path,
            )
            _print_result(result)
            if result.ok:       added   += 1
            elif result.skipped: skipped += 1
            else:                errors  += 1
            continue

        # ── ADR-143 §6: append a performer / segment / subject to a recording ──
        if op == "append":
            import re as _re
            rec_id    = rec.get("id")
            array_sel = rec.get("array", "")
            value     = rec.get("value", {})
            if not rec_id or not array_sel:
                print(f"  ERROR  recording append missing 'id' or 'array': {rec}")
                errors += 1
                continue

            # ADR-143 vocabulary: array='segments' or array='performers' (optionally
            # qualified with session_index in the value envelope). These dispatch to
            # the recording-as-entity facades rather than the legacy session-indexed verbs.
            if array_sel == "segments":
                result = writer.append_to_recording_segments(
                    recording_id=rec_id,
                    segment=value if isinstance(value, dict) else {},
                    session_index=rec.get("session_index"),
                    recordings_path=recordings_path,
                    compositions_path=comp_path or _default_compositions_path(),
                    ragas_path=ragas_path or _default_ragas_path(),
                )
                _print_result(result)
                if result.ok:       added   += 1
                elif result.skipped: skipped += 1
                else:                errors  += 1
                continue

            if array_sel == "performers":
                result = writer.append_to_recording_performers(
                    recording_id=rec_id,
                    performer=value if isinstance(value, dict) else {},
                    session_index=rec.get("session_index"),
                    recordings_path=recordings_path,
                )
                _print_result(result)
                if result.ok:       added   += 1
                elif result.skipped: skipped += 1
                else:                errors  += 1
                continue

            # subjects.raga_ids / subjects.composition_ids / subjects.musician_ids
            # — the writer returns a structured refusal until the architectural
            # question "recording subjects vs. lecdem-only" is resolved (see
            # plans/open-questions-archive.md 2026-05-16).
            if array_sel.startswith("subjects."):
                subject_kind = array_sel.split(".", 1)[1]
                subject_id = value if isinstance(value, str) else (
                    value.get("id") if isinstance(value, dict) else ""
                )
                result = writer.append_to_recording_subject(
                    recording_id=rec_id,
                    subject_kind=subject_kind,
                    subject_id=subject_id,
                    recordings_path=recordings_path,
                )
                _print_result(result)
                if result.ok:       added   += 1
                elif result.skipped: skipped += 1
                else:                errors  += 1
                continue

            # ── Legacy ADR-101 path: array selector sessions[N].performances ──
            m_sel = _re.match(r"sessions\[(\d+)\]\.performances$", array_sel)
            if not m_sel:
                print(f"  ERROR  recording append: unsupported array selector {array_sel!r}")
                errors += 1
                continue
            sess_idx = int(m_sel.group(1))
            result = writer.add_recording_performance(
                recording_id=rec_id,
                session_index=sess_idx,
                performance_dict=value if isinstance(value, dict) else {},
                recordings_path=recordings_path,
                compositions_path=comp_path or _default_compositions_path(),
                ragas_path=ragas_path or _default_ragas_path(),
            )
            _print_result(result)
            if result.ok:       added   += 1
            elif result.skipped: skipped += 1
            else:                errors  += 1
            continue

        # ── ADR-143 §6: patch a top-level recording field or a segment by timestamp ──
        if op == "patch":
            import re as _re
            rec_id = rec.get("id")
            field  = rec.get("field", "")
            value  = rec.get("value")
            if not rec_id or not field:
                print(f"  ERROR  recording patch missing 'id' or 'field': {rec}")
                errors += 1
                continue

            # ADR-143 §6 top-level field: bare field name in PATCHABLE_RECORDING_FIELDS.
            if field in PATCHABLE_RECORDING_FIELDS:
                result = writer.patch_recording(
                    recording_id=rec_id,
                    field=field,
                    value=value,
                    recordings_path=recordings_path,
                )
                _print_result(result)
                if result.ok:       added   += 1
                elif result.skipped: skipped += 1
                else:                errors  += 1
                continue

            # ADR-143 §6 per-segment patch by timestamp: segments[HH:MM:SS].field
            m_seg = _re.match(r"segments\[([0-9:]+)\]\.(.+)$", field)
            if m_seg:
                start      = m_seg.group(1)
                seg_field  = m_seg.group(2)
                result = writer.patch_recording_segment(
                    recording_id=rec_id,
                    start=start,
                    field=seg_field,
                    value=value,
                    recordings_path=recordings_path,
                )
                _print_result(result)
                if result.ok:       added   += 1
                elif result.skipped: skipped += 1
                else:                errors  += 1
                continue

            # ── Legacy ADR-101 path: sessions[N].performances[M].field by index ──
            m_sel = _re.match(
                r"sessions\[(\d+)\]\.performances\[(\d+)\]\.(.*)", field
            )
            if not m_sel:
                print(f"  ERROR  recording patch: unsupported field path {field!r}")
                errors += 1
                continue
            sess_idx  = int(m_sel.group(1))
            perf_idx  = int(m_sel.group(2))
            perf_field = m_sel.group(3)
            at_offset  = rec.get("at_offset_seconds")
            result = writer.patch_recording_performance(
                recording_id=rec_id,
                session_index=sess_idx,
                performance_index=perf_idx,
                field=perf_field,
                value=value,
                at_offset_seconds=int(at_offset) if at_offset is not None else None,
                recordings_path=recordings_path,
                compositions_path=comp_path or _default_compositions_path(),
                ragas_path=ragas_path or _default_ragas_path(),
            )
            _print_result(result)
            if result.ok:       added   += 1
            elif result.skipped: skipped += 1
            else:                errors  += 1
            continue

        # ── upsert: write full recording body, creating or overwriting ─────────
        if op == "upsert":
            rec_data = rec.get("value", rec)
            rec_id = rec_data.get("id")
            if not rec_id:
                print("  ERROR  recording missing 'id'")
                errors += 1
                continue
            dest = recordings_path / f"{rec_id}.json"
            existed = dest.exists()
            try:
                _atomic_write_recording(recordings_path, rec_data)
                label = "[REC~]  updated" if existed else "[REC+]  added"
                print(f"  {label}: {rec_id}")
                added += 1
            except Exception as exc:
                print(f"  ERROR  could not write recording {rec_id}: {exc}")
                errors += 1
            continue

        if op not in ("create", None):  # reject unknown ops
            print(f"  ERROR  recording item has unknown op '{op}'. Known ops: create, upsert, annotate, append, patch.")
            errors += 1
            continue

        # Unwrap value-envelope: v2 bundles emit { op: "create", value: {...} };
        # v1 bundles are flat { id: ..., ... } with no op key — both are handled.
        rec_data = rec.get("value", rec)
        rec_id = rec_data.get("id")
        if not rec_id:
            print("  ERROR  recording missing 'id'")
            errors += 1
            continue
        dest = recordings_path / f"{rec_id}.json"
        if dest.exists():
            print(f"  SKIP (duplicate)  {rec_id} already exists in recordings/")
            skipped += 1
            continue
        try:
            _atomic_write_recording(recordings_path, rec_data)
            print(f"  [REC+]  added: {rec_id}")
            added += 1
        except Exception as exc:
            print(f"  ERROR  could not write recording {rec_id}: {exc}")
            errors += 1
    return added, skipped, errors


def _process_edges(
    edges: list[dict],
    writer: CarnaticWriter,
    musicians_path: Path,
) -> tuple[int, int, int]:
    added = skipped = errors = 0
    for e in edges:
        op = e.get("op", "create")

        if op == "patch":
            source = e.get("source")
            target = e.get("target")
            field  = e.get("field")
            value  = e.get("value")
            if not source or not target or not field:
                print(f"  ERROR  edge patch missing 'source', 'target', or 'field': {e}")
                errors += 1
                continue
            result = writer.patch_edge(
                musicians_path, source=source, target=target, field=field, value=value,
            )
            _print_result(result)
            if result.ok:       added   += 1
            elif result.skipped: skipped += 1
            else:                errors  += 1
            continue

        if op not in ("create", None):
            print(f"  ERROR  edge item has unknown op '{op}'. Known ops: create, patch.")
            errors += 1
            continue

        if not e.get("source") or not e.get("target"):
            print(f"  ERROR  edge missing 'source' or 'target': {e}")
            errors += 1
            continue
        result = writer.add_edge(
            musicians_path,
            source=e["source"],
            target=e["target"],
            confidence=float(e.get("confidence", 0.90)),
            source_url=e.get("source_url", ""),
            note=e.get("note"),
        )
        _print_result(result)
        if result.ok:
            added += 1
        elif result.skipped:
            skipped += 1
        else:
            errors += 1
    return added, skipped, errors


# ── ADR-163: playlists ───────────────────────────────────────────────────────

def _process_playlists(
    playlists: list[dict],
    writer: CarnaticWriter,
    playlists_path: Path,
) -> tuple[int, int, int]:
    """Apply playlist bundle items (ADR-163), dispatching by ADR-097 op:
    create (default) / patch / append (array:"items"). Mirrors _process_recordings."""
    added = skipped = errors = 0
    for p in playlists:
        op = p.get("op", "create")

        if op == "patch":
            result = writer.patch_playlist(
                playlist_id=p.get("id", ""),
                field=p.get("field", ""),
                value=p.get("value"),
                playlists_path=playlists_path,
            )
        elif op == "append":
            if p.get("array") not in (None, "items"):
                print(f"  ERROR  playlist append: only array:\"items\" is supported (got {p.get('array')!r})")
                errors += 1
                continue
            result = writer.append_to_playlist_items(
                playlist_id=p.get("id", ""),
                item=p.get("value") or {},
                playlists_path=playlists_path,
            )
        elif op in ("create", None):
            data = p.get("value", p)
            result = writer.add_playlist(
                id=data.get("id", ""),
                title=data.get("title", ""),
                description=data.get("description"),
                items=data.get("items") or [],
                kind=data.get("kind", "user"),
                playlists_path=playlists_path,
            )
        else:
            print(f"  ERROR  playlist item has unknown op '{op}'.")
            errors += 1
            continue

        _print_result(result)
        if result.ok:        added += 1
        elif result.skipped: skipped += 1
        else:                errors += 1
    return added, skipped, errors


# ── main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="bani-add",
        description="Consume a bani-add bundle JSON and populate the data directories.",
    )
    parser.add_argument(
        "bundle",
        metavar="bundle.json",
        help="Path to the bundle JSON file produced by the entry forms.",
    )
    args = parser.parse_args()

    bundle_path = Path(args.bundle)
    if not bundle_path.exists():
        print(f"ERROR  bundle file not found: {bundle_path}", file=sys.stderr)
        sys.exit(1)

    try:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"ERROR  invalid JSON in bundle file: {exc}", file=sys.stderr)
        sys.exit(1)

    MAX_VERSION = 2
    KNOWN_ITEM_TYPES = {"ragas", "composers", "musicians", "compositions", "recordings", "edges", "talas", "playlists"}

    schema_version = bundle.get("schema_version", 1)
    if schema_version > MAX_VERSION:
        print(
            f"ERROR: bundle is schema_version {schema_version}, but this bani-add supports up "
            f"to schema_version {MAX_VERSION}. Upgrade carnatic/ to ingest.",
            file=sys.stderr,
        )
        sys.exit(1)

    items = bundle.get("items", {})
    unknown_keys = set(items.keys()) - KNOWN_ITEM_TYPES
    if unknown_keys:
        print(
            f"ERROR: bundle contains unknown item type(s) {sorted(unknown_keys)!r}. "
            f"Known types: {', '.join(sorted(KNOWN_ITEM_TYPES))}.",
            file=sys.stderr,
        )
        sys.exit(1)

    ragas        = items.get("ragas",        [])
    composers    = items.get("composers",    [])
    musicians    = items.get("musicians",    [])
    compositions = items.get("compositions", [])
    recordings   = items.get("recordings",   [])
    edges        = items.get("edges",        [])
    talas        = items.get("talas",        [])
    playlists    = items.get("playlists",    [])

    writer          = CarnaticWriter()
    musicians_path  = _default_musicians_path()
    comp_path       = _default_compositions_path()
    ragas_path      = _default_ragas_path()
    recordings_path = _default_recordings_path()
    playlists_path  = _default_playlists_path()

    total_added = total_skipped = total_errors = 0

    # ── ragas ──────────────────────────────────────────────────────────────────
    if ragas:
        print(f"\nRagas ({len(ragas)}):")
        a, s, e = _process_ragas(ragas, writer, comp_path, ragas_path)
        total_added += a; total_skipped += s; total_errors += e

    # ── composers (deprecated shim — ADR-110) ─────────────────────────────────
    # Bundles generated before ADR-110 may still contain a "composers" key.
    # Route each item through _process_musicians after mapping name→label.
    if composers:
        import sys as _sys
        print(
            f"\nWARNING: bundle contains deprecated 'composers' key ({len(composers)} items). "
            f"Routing through musicians (ADR-110). Use 'musicians' in future bundles.",
            file=_sys.stderr,
        )
        _compat_musicians = []
        for c in composers:
            m = dict(c)
            if "name" in m and "label" not in m:
                m["label"] = m.pop("name")
            m.pop("musician_node_id", None)
            _compat_musicians.append(m)
        print(f"\nComposers→Musicians shim ({len(_compat_musicians)}):")
        a, s, e = _process_musicians(_compat_musicians, writer, musicians_path, comp_path, ragas_path)
        total_added += a; total_skipped += s; total_errors += e

    # ── compositions ─────────────────────────────────────────────────────────
    # Processed BEFORE musicians so that segment composition_id references resolve.
    if compositions:
        print(f"\nCompositions ({len(compositions)}):")
        a, s, e = _process_compositions(compositions, writer, comp_path, ragas_path)
        total_added += a; total_skipped += s; total_errors += e

    # ── musicians ─────────────────────────────────────────────────────────────
    if musicians:
        print(f"\nMusicians ({len(musicians)}):")
        a, s, e = _process_musicians(musicians, writer, musicians_path, comp_path, ragas_path)
        total_added += a; total_skipped += s; total_errors += e

    # ── recordings ────────────────────────────────────────────────────────────
    if recordings:
        print(f"\nRecordings ({len(recordings)}):")
        a, s, e = _process_recordings(recordings, recordings_path, writer, comp_path, ragas_path)
        total_added += a; total_skipped += s; total_errors += e

    # ── playlists (ADR-163) ────────────────────────────────────────────────────
    # After recordings/compositions/musicians so item back-references resolve.
    if playlists:
        print(f"\nPlaylists ({len(playlists)}):")
        a, s, e = _process_playlists(playlists, writer, playlists_path)
        total_added += a; total_skipped += s; total_errors += e

    # ── edges ─────────────────────────────────────────────────────────────────
    if edges:
        print(f"\nEdges ({len(edges)}):")
        a, s, e = _process_edges(edges, writer, musicians_path)
        total_added += a; total_skipped += s; total_errors += e

    # ── talas ─────────────────────────────────────────────────────────────────
    if talas:
        print(f"\nTalas ({len(talas)}):")
        a, s, e = _process_talas(talas, writer)
        total_added += a; total_skipped += s; total_errors += e

    # ── summary ───────────────────────────────────────────────────────────────
    print()
    print(_summary_line(total_added, total_skipped, total_errors))
    print()
    print("  Run `bani-render` to update the visualization.")

    if total_errors > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
