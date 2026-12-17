#!/usr/bin/env python3
"""
write_cli.py — Atomic write commands for the Librarian CLI (ADR-015).

Thin wrapper over CarnaticWriter. Every subcommand:
  - Reads the relevant source file.
  - Validates all inputs against the current graph state.
  - Applies the transformation atomically (temp file + rename).
  - Prints a change-log line to stdout.
  - Exits 0 on success or duplicate-skip; exits 1 on validation failure.

Source files written: musicians.json, compositions.json only.
graph.json is a derived artefact — never touched here.
After any write session, run: python3 carnatic/render.py

Usage:
    python3 carnatic/write_cli.py add-musician     --id <id> --label <label> \\
                                                    [--era <era>] [--instrument <inst>] \\
                                                    --source-url <url> \\
                                                    --source-label <label> --source-type <type> \\
                                                    [--born <year>] [--died <year>] [--bani <bani>]

    python3 carnatic/write_cli.py add-edge         --source <guru_id> --target <shishya_id> \\
                                                    --confidence <float> --source-url <url> \\
                                                    [--note <text>]

    python3 carnatic/write_cli.py add-youtube      --musician-id <id> --url <yt_url> \\
                                                    --label <label> \\
                                                    [--composition-id <id>] [--raga-id <id>] \\
                                                    [--year <int>] [--version <text>] \\
                                                    [--lecdem \\
                                                       [--about-raga <raga_id>] \\
                                                       [--about-composition <comp_id>] \\
                                                       [--about-musician <musician_id>]]

    python3 carnatic/write_cli.py add-source       --musician-id <id> --url <url> \\
                                                    --label <label> --type <type>

    python3 carnatic/write_cli.py remove-edge      --source <guru_id> --target <shishya_id>

    python3 carnatic/write_cli.py patch-musician   --id <id> --field <field> --value <value>
    # Permitted fields: label, aliases, born, died, era, instrument, bani, traditions, sources (id immutable)

    python3 carnatic/write_cli.py add-alias --entity <musician|raga|composition> \
                                             --id <id> --alias "<alternate spelling>"

    python3 carnatic/write_cli.py patch-edge       --source <guru_id> --target <shishya_id> \\
                                                    --field <field> --value <value>
    # Permitted fields: confidence, source_url, note

    python3 carnatic/write_cli.py add-raga         --id <id> --name <name> \\
                                                    --source-url <url> --source-label <label> \\
                                                    --source-type <type> \\
                                                    [--aliases <csv>] [--melakarta <int>] \\
                                                    [--parent-raga <id>] [--notes <text>]

    python3 carnatic/write_cli.py patch-raga       --id <raga_id> --field <field> --value <value>
    # Permitted fields: name, aliases, parent_raga, melakarta, is_melakarta, cakra, notes, katapayadi, sources
    # (id is immutable via this command)

    python3 carnatic/write_cli.py add-composition  --id <id> --title <title> \\
                                                    --composer-id <id> --raga-id <id> \\
                                                    [--tala <tala>] [--language <lang>] \\
                                                    [--source-url <url>] [--source-label <label>] \\
                                                    [--source-type <type>] [--notes <text>]
    # Note: add-composer is removed (ADR-110). Use add-musician for all people.

    python3 carnatic/write_cli.py add-her          --id <id> --name <name> \\
                                                    --source-url <url> --source-label <label> \\
                                                    --source-type <type> \\
                                                    [--thaat <thaat>] [--aliases <csv>] \\
                                                    [--notes <text>] [--force]

    python3 carnatic/write_cli.py link-her         --carnatic-raga <car_id> --her <her_id>

    python3 carnatic/write_cli.py add-her-recording --musician-id <id> --url <url> \\
                                                     --raga-id <her_id> --label <label> \\
                                                     --kind <kind>
    # kind must be one of: raga_alap, lecdem, concert, misc
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# ── path bootstrap ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent.parent))

from carnatic.writer import CarnaticWriter, WriteResult  # noqa: E402


# ── default paths ──────────────────────────────────────────────────────────────

def _musicians_path() -> Path:
    """Return the musicians directory if it exists, else the legacy monolithic file."""
    d = Path(__file__).parent / "data" / "musicians"
    if d.is_dir():
        return d
    return Path(__file__).parent / "data" / "musicians.json"


def _compositions_path() -> Path:
    """Return the compositions directory if it exists, else the legacy monolithic file."""
    d = Path(__file__).parent / "data" / "compositions"
    if d.is_dir():
        return d
    return Path(__file__).parent / "data" / "compositions.json"


def _ragas_path() -> Path:
    """Return the ragas directory (top-level data/ragas/)."""
    return Path(__file__).parent / "data" / "ragas"


def _graph_path() -> Path:
    return Path(__file__).parent / "data" / "graph.json"


# ── result printer + exit ──────────────────────────────────────────────────────

def _finish(result: WriteResult) -> None:
    print(result.message)
    sys.exit(0 if result.exit_ok else 1)


# ── subcommand handlers ────────────────────────────────────────────────────────

def cmd_add_musician(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    born = int(args.born) if args.born is not None else None
    died = int(args.died) if args.died is not None else None
    aliases = [a.strip() for a in args.aliases.split(",")] if args.aliases else None
    return w.add_musician(
        _musicians_path(),
        id=args.id,
        label=args.label,
        era=args.era,
        instrument=args.instrument,
        source_url=args.source_url,
        source_label=args.source_label,
        source_type=args.source_type,
        born=born,
        died=died,
        bani=args.bani,
        traditions=["carnatic"],
        aliases=aliases,
        graph_path=_graph_path(),
    )


def cmd_add_hindustani_musician(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    """ADR-114: add a Hindustani musician node."""
    born = int(args.born) if args.born is not None else None
    died = int(args.died) if args.died is not None else None
    aliases = [a.strip() for a in args.aliases.split(",")] if args.aliases else None
    return w.add_hindustani_musician(
        _musicians_path(),
        id=args.id,
        label=args.label,
        instrument=args.instrument,
        source_url=args.source_url,
        source_label=args.source_label,
        source_type=args.source_type,
        born=born,
        died=died,
        era=args.era,
        also_carnatic=args.also_carnatic,
        aliases=aliases,
        force=args.force,
        graph_path=_graph_path(),
    )


def cmd_add_edge(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.add_edge(
        _musicians_path(),
        source=args.source,
        target=args.target,
        confidence=float(args.confidence),
        source_url=args.source_url,
        note=args.note,
        graph_path=_graph_path(),
    )


def cmd_add_youtube(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    year = int(args.year) if args.year is not None else None
    performers = None
    if getattr(args, "performer", None):
        from .writer import _parse_performer_arg
        try:
            performers = [_parse_performer_arg(p) for p in args.performer]
        except ValueError as e:
            from .writer import _err
            return _err(str(e))

    # ── lecdem assembly (ADR-084) ──────────────────────────────────────────
    is_lecdem = getattr(args, "lecdem", False)
    about_raga = getattr(args, "about_raga", None) or []
    about_composition = getattr(args, "about_composition", None) or []
    about_musician = getattr(args, "about_musician", None) or []

    # Parse-time convenience: reject --about-* without --lecdem
    if (about_raga or about_composition or about_musician) and not is_lecdem:
        from .writer import _err
        return _err("--about-raga/--about-composition/--about-musician require --lecdem")

    kind: str | None = "lecdem" if is_lecdem else None
    subjects: dict | None = (
        {
            "raga_ids": about_raga,
            "composition_ids": about_composition,
            "musician_ids": about_musician,
        }
        if is_lecdem
        else None
    )

    return w.add_youtube(
        _musicians_path(),
        musician_id=args.musician_id,
        url=args.url,
        label=args.label,
        composition_id=args.composition_id,
        raga_id=args.raga_id,
        year=year,
        version=args.version,
        tala=args.tala,
        compositions_path=_compositions_path(),
        performers=performers,
        kind=kind,
        subjects=subjects,
        ragas_path=_ragas_path(),
    )


def cmd_add_lecdem_subject(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    """Append one subject id to an existing lecdem youtube[] entry (ADR-084 §4)."""
    return w.add_lecdem_subject(
        _musicians_path(),
        musician_id=args.musician_id,
        url=args.url,
        axis=args.axis,
        subject_id=args.subject_id,
        compositions_path=_compositions_path(),
        ragas_path=_ragas_path(),
    )


def cmd_add_youtube_performer(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.add_youtube_performer(
        _musicians_path(),
        musician_id=args.musician_id,
        url=args.url,
        performer_id=args.performer_id,
        role=args.role,
        unmatched_name=args.unmatched_name,
    )


def cmd_add_source(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.add_source(
        _musicians_path(),
        musician_id=args.musician_id,
        url=args.url,
        label=args.label,
        graph_path=_graph_path(),
    )


def cmd_remove_edge(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.remove_edge(
        _musicians_path(),
        source=args.source,
        target=args.target,
        graph_path=_graph_path(),
    )


def cmd_patch_musician(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.patch_musician(
        _musicians_path(),
        musician_id=args.id,
        field=args.field,
        value=args.value,
        graph_path=_graph_path(),
    )


def cmd_patch_edge(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.patch_edge(
        _musicians_path(),
        source=args.source,
        target=args.target,
        field=args.field,
        value=args.value,
        graph_path=_graph_path(),
    )


def cmd_add_raga(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    aliases = [a.strip() for a in args.aliases.split(",")] if args.aliases else None
    melakarta = int(args.melakarta) if args.melakarta is not None else None
    return w.add_raga(
        _compositions_path(),
        id=args.id,
        name=args.name,
        source_url=args.source_url,
        source_label=args.source_label,
        aliases=aliases,
        melakarta=melakarta,
        parent_raga=args.parent_raga,
        notes=args.notes,
        ragas_path=_ragas_path(),
        graph_path=_graph_path(),
    )


def cmd_patch_raga(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.patch_raga(
        _compositions_path(),
        raga_id=args.id,
        field=args.field,
        value=args.value,
        ragas_path=_ragas_path(),
        graph_path=_graph_path(),
    )


def cmd_add_composition(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    aliases = [a.strip() for a in args.aliases.split(",")] if args.aliases else None
    return w.add_composition(
        _compositions_path(),
        id=args.id,
        title=args.title,
        composer_id=args.composer_id,
        raga_id=args.raga_id,
        tala=args.tala,
        language=args.language,
        aliases=aliases,
        source_url=args.source_url,
        source_label=args.source_label,
        source_type=args.source_type,
        notes=args.notes,
        ragas_path=_ragas_path(),
        graph_path=_graph_path(),
    )


def cmd_add_alias(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.add_alias(
        entity_type=args.entity,
        entity_id=args.id,
        alias=args.alias,
        musicians_path=_musicians_path(),
        compositions_path=_compositions_path(),
        ragas_path=_ragas_path(),
    )


def cmd_add_tala(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.add_tala(
        id=args.id,
        label=args.label,
        search_terms=args.search_terms,
    )


def cmd_add_her(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    aliases = [a.strip() for a in args.aliases.split(",")] if args.aliases else None
    return w.add_her_raga(
        _compositions_path(),
        id=args.id,
        name=args.name,
        source_url=args.source_url,
        source_label=args.source_label,
        aliases=aliases,
        thaat=args.thaat,
        notes=args.notes,
        force=args.force,
        ragas_path=_ragas_path(),
        graph_path=_graph_path(),
    )


def cmd_link_her(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.link_her(
        _compositions_path(),
        carnatic_raga_id=args.carnatic_raga,
        her_id=args.her,
        ragas_path=_ragas_path(),
        graph_path=_graph_path(),
    )


def cmd_add_her_recording(w: CarnaticWriter, args: argparse.Namespace) -> WriteResult:
    return w.add_her_recording(
        _musicians_path(),
        musician_id=args.musician_id,
        url=args.url,
        label=args.label,
        raga_id=args.raga_id,
        kind=args.kind,
        compositions_path=_compositions_path(),
        ragas_path=_ragas_path(),
    )


# ── argument parser ────────────────────────────────────────────────────────────

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="write_cli.py",
        description=(
            "Atomic write commands for musicians.json and compositions.json (ADR-015).\n"
            "Exit 0 = written or duplicate-skipped. Exit 1 = validation error (file unchanged)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="subcommand", metavar="<subcommand>")
    sub.required = True

    # ── add-musician ──────────────────────────────────────────────────────────
    p = sub.add_parser("add-musician", help="Add a new musician node to musicians.json")
    p.add_argument("--id",           required=True,  help="snake_case unique id")
    p.add_argument("--label",        required=True,  help="Display name")
    p.add_argument("--era",          default=None,
                   help="Era enum: trinity|bridge|golden_age|disseminator|living_pillars|contemporary (optional for historical composers)")
    p.add_argument("--instrument",   default=None,  help="Instrument (vocal, veena, violin, … ; optional for composers)")
    p.add_argument("--source-url",   required=True,  dest="source_url",  help="Primary source URL")
    p.add_argument("--source-label", required=True,  dest="source_label", help="Source label (e.g. Wikipedia)")
    p.add_argument("--source-type",  default=None,  dest="source_type",
                   help="Source type (optional; e.g. wikipedia, article, archive)")
    p.add_argument("--aliases",      default=None,   help="Comma-separated alias names")
    p.add_argument("--born",         default=None,   help="Birth year (integer)")
    p.add_argument("--died",         default=None,   help="Death year (integer)")
    p.add_argument("--bani",         default=None,   help="Bani/style lineage label")

    # ── add-hindustani-musician (ADR-114) ─────────────────────────────────────
    p = sub.add_parser(
        "add-hindustani-musician",
        help="Add a Hindustani musician node (ADR-114)",
    )
    p.add_argument("--id",           required=True,  help="snake_case unique id")
    p.add_argument("--label",        required=True,  help="Display name")
    p.add_argument("--instrument",   required=True,
                   help="Instrument (sitar|sarod|bansuri|tabla|sarangi|surbahar|vocal|…); "
                        "unknown values emit a WARNING but are not rejected")
    p.add_argument("--source-url",   required=True,  dest="source_url",  help="Primary source URL")
    p.add_argument("--source-label", required=True,  dest="source_label", help="Source label (e.g. Wikipedia)")
    p.add_argument("--source-type",  default=None,  dest="source_type",
                   help="Source type (optional; e.g. wikipedia, article, archive)")
    p.add_argument("--born",         default=None,   help="Birth year (integer)")
    p.add_argument("--died",         default=None,   help="Death year (integer)")
    p.add_argument("--era",          default=None,
                   help="Era enum: trinity|bridge|golden_age|disseminator|living_pillars|contemporary (optional)")
    p.add_argument("--also-carnatic", action="store_true", default=False, dest="also_carnatic",
                   help="Set traditions:[carnatic,hindustani] instead of [hindustani] only")
    p.add_argument("--aliases",      default=None,   help="Comma-separated alias names")
    p.add_argument("--force",        action="store_true", default=False,
                   help="Overwrite an existing file (idempotent guard off)")

    # ── add-edge ──────────────────────────────────────────────────────────────
    p = sub.add_parser("add-edge", help="Add a guru-shishya edge to musicians.json")
    p.add_argument("--source",     required=True,              help="Guru musician id")
    p.add_argument("--target",     required=True,              help="Shishya musician id")
    p.add_argument("--confidence", required=True, type=float,  help="Confidence float [0.0–1.0]")
    p.add_argument("--source-url", required=True, dest="source_url", help="Evidence URL")
    p.add_argument("--note",       default=None,               help="Qualifying note (required if confidence < 0.70)")

    # ── add-youtube ───────────────────────────────────────────────────────────
    p = sub.add_parser("add-youtube", help="Append a YouTube entry to a musician node")
    p.add_argument("--musician-id",    required=True, dest="musician_id", help="Musician node id")
    p.add_argument("--url",            required=True,                     help="YouTube URL")
    p.add_argument("--label",          required=True,                     help="Display label")
    p.add_argument("--composition-id", default=None,  dest="composition_id", help="Composition id (optional)")
    p.add_argument("--raga-id",        default=None,  dest="raga_id",        help="Raga id (optional)")
    p.add_argument("--year",           default=None,                         help="Year (integer, optional)")
    p.add_argument("--version",        default=None,                         help="Version note (optional)")
    p.add_argument("--tala",           default=None,                         help="Tala (optional, e.g. adi, rupakam)")
    p.add_argument("--performer",      action="append", default=None,
                   help="Accompanying performer as <musician_id>:<role>; repeatable. "
                        "Host musician is auto-injected. (ADR-070)")
    p.add_argument("--lecdem",         action="store_true", default=False,
                   help="Mark this entry as a lecture-demonstration (ADR-077/ADR-084)")
    p.add_argument("--about-raga",     action="append", default=None, dest="about_raga",
                   help="Raga id discussed in the lecdem; repeatable (requires --lecdem)")
    p.add_argument("--about-composition", action="append", default=None, dest="about_composition",
                   help="Composition id discussed in the lecdem; repeatable (requires --lecdem)")
    p.add_argument("--about-musician", action="append", default=None, dest="about_musician",
                   help="Musician id discussed in the lecdem; repeatable (requires --lecdem)")

    # ── add-lecdem-subject ────────────────────────────────────────────────────
    p = sub.add_parser(
        "add-lecdem-subject",
        help="Append a subject id to an existing lecdem youtube[] entry (ADR-084)",
    )
    p.add_argument("--musician-id", required=True, dest="musician_id", help="Host musician node id")
    p.add_argument("--url",         required=True,                     help="YouTube URL of the lecdem entry")
    p.add_argument(
        "--axis",
        required=True,
        choices=("raga_ids", "composition_ids", "musician_ids"),
        help="Subjects array to append to",
    )
    p.add_argument("--subject-id",  required=True, dest="subject_id", help="Id of the raga/composition/musician")

    # ── add-youtube-performer ─────────────────────────────────────────
    p = sub.add_parser("add-youtube-performer",
                       help="Append a performer to an existing youtube[] entry (ADR-070)")
    p.add_argument("--musician-id",    required=True, dest="musician_id",  help="Host musician node id")
    p.add_argument("--url",            required=True,                      help="YouTube URL of the existing entry")
    p.add_argument("--performer-id",   default=None,  dest="performer_id", help="Accompanist musician id")
    p.add_argument("--role",           required=True,                      help="Performer role (e.g. violin, mridangam)")
    p.add_argument("--unmatched-name", default=None,  dest="unmatched_name",
                   help="Free-text name when no matching musician_id exists")
    # ── add-source ────────────────────────────────────────────────────────────
    p = sub.add_parser("add-source", help="Append a source to a musician node's sources[]")
    p.add_argument("--musician-id", required=True, dest="musician_id", help="Musician node id")
    p.add_argument("--url",         required=True,                     help="Source URL")
    p.add_argument("--label",       required=True,                     help="Source label")
    p.add_argument("--type",        default=None,
                   help="Source type (optional; e.g. wikipedia, article, archive)")

    # ── remove-edge ───────────────────────────────────────────────────────────
    p = sub.add_parser("remove-edge", help="Remove a guru-shishya edge from musicians.json")
    p.add_argument("--source", required=True, help="Guru musician id")
    p.add_argument("--target", required=True, help="Shishya musician id")

    # ── patch-musician ────────────────────────────────────────────────────────
    p = sub.add_parser("patch-musician", help="Update a scalar field on a musician node")
    p.add_argument("--id",    required=True, help="Musician node id")
    p.add_argument("--field", required=True,
                   help="Field to patch: label|aliases|born|died|era|instrument|bani|traditions|sources")
    p.add_argument("--value", required=True, help="New value (use 'null' for born/died)")

    # ── patch-edge ────────────────────────────────────────────────────────────
    p = sub.add_parser("patch-edge", help="Update a field on an existing edge")
    p.add_argument("--source", required=True, help="Guru musician id")
    p.add_argument("--target", required=True, help="Shishya musician id")
    p.add_argument("--field",  required=True,
                   help="Field to patch: confidence|source_url|note")
    p.add_argument("--value",  required=True, help="New value")

    # ── add-raga ──────────────────────────────────────────────────────────────
    p = sub.add_parser("add-raga", help="Add a new raga to compositions.json")
    p.add_argument("--id",           required=True,              help="snake_case unique id")
    p.add_argument("--name",         required=True,              help="Canonical raga name")
    p.add_argument("--source-url",   required=True, dest="source_url",   help="Primary source URL")
    p.add_argument("--source-label", required=True, dest="source_label", help="Source label")
    p.add_argument("--source-type",  default=None, dest="source_type",
                   help="Source type (optional; e.g. wikipedia, article, archive)")
    p.add_argument("--aliases",      default=None,  help="Comma-separated alias names")
    p.add_argument("--melakarta",    default=None,  help="Melakarta number [1–72]")
    p.add_argument("--parent-raga",  default=None,  dest="parent_raga", help="Parent raga id")
    p.add_argument("--notes",        default=None,  help="Free-text musicological notes")

    # ── patch-raga ────────────────────────────────────────────────────────────
    p = sub.add_parser("patch-raga", help="Update a scalar field on an existing raga object (ADR-021)")
    p.add_argument("--id",    required=True, help="Raga id (must exist in ragas[])")
    p.add_argument("--field", required=True,
                   help="Field to patch: name|aliases|parent_raga|melakarta|is_melakarta|cakra|notes|katapayadi|sources")
    p.add_argument("--value", required=True,
                   help="New value (use 'null' for nullable fields, 'true'/'false' for is_melakarta)")

    # ── add-composition ───────────────────────────────────────────────────────
    p = sub.add_parser("add-composition", help="Add a new composition to compositions.json")
    p.add_argument("--id",           required=True,              help="snake_case unique id")
    p.add_argument("--title",        required=True,              help="Canonical composition title")
    p.add_argument("--composer-id",  required=True, dest="composer_id", help="Composer id (must exist)")
    p.add_argument("--raga-id",      required=True, dest="raga_id",     help="Raga id (must exist)")
    p.add_argument("--tala",         default=None,  help="Tala (e.g. adi, rupaka)")
    p.add_argument("--language",     default=None,  help="Language (e.g. telugu, tamil)")
    p.add_argument("--aliases",      default=None,  help="Comma-separated alias names")
    p.add_argument("--source-url",   default=None,  dest="source_url",   help="Source URL (optional)")
    p.add_argument("--source-label", default=None,  dest="source_label", help="Source label (optional)")
    p.add_argument("--source-type",  default=None,  dest="source_type",
                   help="Source type: wikipedia|pdf|article|archive|other")
    p.add_argument("--notes",        default=None,  help="Free-text notes")

    # ── add-alias ─────────────────────────────────────────────────────────────
    p = sub.add_parser(
        "add-alias",
        help="Append a spelling/transliteration alias to a musician, raga, or composition",
    )
    p.add_argument("--entity", required=True, choices=("musician", "raga", "composition"),
                   help="Entity type (composers are musicians)")
    p.add_argument("--id",     required=True, help="Entity id")
    p.add_argument("--alias",  required=True, help="Alias string to append")

    # ── add-tala ──────────────────────────────────────────────────────────────
    p = sub.add_parser("add-tala", help="Register a new tala in carnatic/data/talas.json")
    p.add_argument("--id",           required=True,  help="snake_case unique id (e.g. sankirna_chapu)")
    p.add_argument("--label",        required=True,  help="Display label (e.g. Sa\u1e43k\u012br\u1e47a C\u0101pu)")
    p.add_argument("--search-terms", default=None,   dest="search_terms",
                   help="Space-separated search terms (defaults to id)")

    # ── add-her ───────────────────────────────────────────────────────────────
    p = sub.add_parser("add-her", help="Add a Hindustani Equivalent Raga (ADR-112)")
    p.add_argument("--id",           required=True,              help="snake_case unique id (lowercase)")
    p.add_argument("--name",         required=True,              help="Canonical raga name")
    p.add_argument("--source-url",   required=True, dest="source_url",   help="Primary source URL (Wikipedia required)")
    p.add_argument("--source-label", required=True, dest="source_label", help="Source label")
    p.add_argument("--source-type",  default=None, dest="source_type",
                   help="Source type (optional; e.g. wikipedia, article, archive)")
    p.add_argument("--thaat",        default=None,  help="Thaat (Hindustani parent scale, optional)")
    p.add_argument("--aliases",      default=None,  help="Comma-separated alias names")
    p.add_argument("--notes",        default=None,  help="Free-text musicological notes")
    p.add_argument("--force",        action="store_true", default=False,
                   help="Overwrite if already exists (idempotent)")

    # ── link-her ──────────────────────────────────────────────────────────────
    p = sub.add_parser("link-her", help="Link a Carnatic raga to a Hindustani Equivalent Raga (ADR-112)")
    p.add_argument("--carnatic-raga", required=True, dest="carnatic_raga",
                   help="Carnatic raga id (must exist; its hindustani_equivalents will be extended)")
    p.add_argument("--her",           required=True,
                   help="Hindustani raga id (must exist with tradition == hindustani)")

    # ── add-her-recording ─────────────────────────────────────────────────────
    p = sub.add_parser("add-her-recording",
                       help="Add an HER YouTube recording bypassing composition requirement (ADR-112)")
    p.add_argument("--musician-id", required=True, dest="musician_id",  help="Musician node id")
    p.add_argument("--url",         required=True,                      help="YouTube URL")
    p.add_argument("--raga-id",     required=True, dest="raga_id",
                   help="HER raga id (must have tradition == hindustani)")
    p.add_argument("--label",       required=True,                      help="Display label")
    p.add_argument("--kind",        required=True,
                   choices=("raga_alap", "lecdem", "concert", "misc"),
                   help="Recording kind: raga_alap|lecdem|concert|misc")

    return parser


# ── dispatch table ─────────────────────────────────────────────────────────────

HANDLERS = {
    "add-musician":             cmd_add_musician,
    "add-hindustani-musician":  cmd_add_hindustani_musician,
    "add-edge":               cmd_add_edge,
    "add-youtube":            cmd_add_youtube,
    "add-lecdem-subject":     cmd_add_lecdem_subject,
    "add-youtube-performer":  cmd_add_youtube_performer,
    "add-source":             cmd_add_source,
    "remove-edge":            cmd_remove_edge,
    "patch-musician":         cmd_patch_musician,
    "patch-edge":             cmd_patch_edge,
    "add-raga":               cmd_add_raga,
    "patch-raga":             cmd_patch_raga,
    "add-composition":        cmd_add_composition,
    "add-alias":              cmd_add_alias,
    "add-tala":               cmd_add_tala,
    # ADR-112: Hindustani Equivalent Ragas
    "add-her":                cmd_add_her,
    "link-her":               cmd_link_her,
    "add-her-recording":      cmd_add_her_recording,
}


# ── entry point ────────────────────────────────────────────────────────────────

def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    w = CarnaticWriter()
    handler = HANDLERS[args.subcommand]
    result = handler(w, args)
    _finish(result)


if __name__ == "__main__":
    main()
