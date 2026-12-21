"""`bani-archive` CLI (ADR-222 supporting doc 04 §1)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from carnatic.archive import catalog, config, runner


def _split_categories(values: list[str] | None) -> list[str] | None:
    if not values:
        return None
    out: list[str] = []
    for v in values:
        for part in str(v).split(","):
            part = part.strip()
            if part:
                out.append(part)
    return out or None


_VALUE_OPTIONS = {
    "--video-id", "--entity", "--id", "--data-dir", "--limit",
    "--category", "--profile",
}
_SHOW_FLAGS = {"--json", "-h", "--help"}


def _normalize_argv(argv: list[str]) -> list[str]:
    """Make YouTube IDs starting with '-' parse as values, not options."""
    out: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in _VALUE_OPTIONS and i + 1 < len(argv) and argv[i + 1].startswith("-"):
            out.append(f"{tok}={argv[i + 1]}")
            i += 2
            continue
        out.append(tok)
        i += 1
    # `show <id>` positional: move flags first and use `--` before a dash ID.
    if out and out[0] == "show":
        rest = out[1:]
        flags = [t for t in rest if t in _SHOW_FLAGS]
        positional = [t for t in rest if t not in _SHOW_FLAGS]
        if len(positional) == 1 and positional[0].startswith("-"):
            out = ["show", *flags, "--", positional[0]]
    return out


def _extract_root(argv: list[str]) -> tuple[list[str], str | None]:
    root = None
    rest: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--root":
            if i + 1 < len(argv):
                root = argv[i + 1]
                i += 2
                continue
        elif tok.startswith("--root="):
            root = tok.split("=", 1)[1]
            i += 1
            continue
        rest.append(tok)
        i += 1
    return rest, root


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True))


def _ref_line(row) -> str:
    ts = row["timestamp"] or f"{row['offset_seconds']}s"
    end = f"–{row['end_seconds']}" if row["end_seconds"] is not None else ""
    label = row["label"] or row["kind"] or ""
    return (
        f"{row['video_id']}  {row['surface']:<22} {ts}{end:<12} "
        f"{row['entity_id'] or '-':<28} {row['source_path']}  {label}"
    )


def cmd_sync(args) -> int:
    root = config.resolve_root(args.root)
    stats = runner.run_sync(root, check_all=args.check_all, data_dir=Path(args.data_dir) if args.data_dir else None)
    print(
        f"sync: targets={stats['targets']} refs={stats['refs']} "
        f"new={len(stats['new_ids'])} updated={stats['updated']} "
        f"out_of_scope={stats['out_of_scope']}"
    )
    for surf, n in sorted(stats.get("surfaces", {}).items()):
        print(f"  surface {surf}: {n} videos")
    for diag in stats["diagnostics"]:
        print("diagnostic: " + diag)
    for warn in stats["warnings"]:
        print("warning: " + warn)
    return 0


def cmd_status(args) -> int:
    root = config.resolve_root(args.root)
    conn = catalog.open_catalog(root)
    try:
        summary = catalog.status_summary(conn)
        if args.json:
            _print_json(summary)
            return 0
        print(f"archive root: {root}")
        print("status counts:")
        for status, n in sorted(summary["by_status"].items()):
            print(f"  {status:<14} {n}")
        print("references by surface:")
        for surf, n in sorted(summary["by_surface"].items()):
            print(f"  {surf:<22} {n}")
        print(
            f"archived: {summary['archived_count']} videos, "
            f"{summary['archived_bytes']} bytes"
        )
        print(f"cooldown_until: {summary['cooldown_until'] or '-'}")
        print(f"cooldown_level: {summary['cooldown_level']}")
        print(f"next_retry_at: {summary['next_retry_at'] or '-'}")
        lr = summary["last_run"]
        if lr:
            print(
                f"last_run: #{lr['run_id']} {lr['mode']} {lr['started_at']} "
                f"exit={lr['exit_reason']} archived={lr['items_archived']} failed={lr['items_failed']}"
            )
        return 0
    finally:
        conn.close()


def cmd_plan(args) -> int:
    root = config.resolve_root(args.root)
    runner.run_sync(root) if not args.no_sync else None
    code, _ = runner.plan_command(
        root,
        limit=args.limit,
        categories=_split_categories(args.category),
        estimate=args.estimate,
    )
    return code


def cmd_run(args) -> int:
    root = config.resolve_root(args.root)
    code, summary = runner.run_command(
        root,
        limit=args.limit,
        profile=args.profile,
        no_sync=args.no_sync,
        dry_run=args.dry_run,
        categories=_split_categories(args.category),
    )
    if summary.get("exit_reason") not in ("already_running", "dry_run"):
        print(
            f"run {summary.get('run_id', '-')}: attempted={summary.get('attempted', 0)} "
            f"archived={summary.get('archived', 0)} failed={summary.get('failed', 0)} "
            f"bytes={summary.get('bytes_downloaded', 0)} reason={summary.get('exit_reason')}"
        )
    return code


def cmd_show(args) -> int:
    root = config.resolve_root(args.root)
    conn = catalog.open_catalog(root)
    try:
        row = catalog.video_row(conn, args.video_id)
        if not row:
            print(f"unknown video id: {args.video_id}")
            return 1
        refs = catalog.refs_for_video(conn, args.video_id)
        if args.json:
            _print_json({"video": dict(row), "refs": [dict(r) for r in refs]})
            return 0
        for key in row.keys():
            print(f"{key}: {row[key]}")
        print(f"refs ({len(refs)}):")
        for r in refs:
            print("  " + _ref_line(r))
        return 0
    finally:
        conn.close()


def cmd_refs(args) -> int:
    root = config.resolve_root(args.root)
    conn = catalog.open_catalog(root)
    try:
        if args.video_id:
            rows = catalog.refs_for_video(conn, args.video_id)
        elif args.entity:
            rows = catalog.refs_for_entity(conn, args.entity)
        else:
            print("refs requires --video-id or --entity")
            return 2
        if args.json:
            _print_json([dict(r) for r in rows])
            return 0
        for r in rows:
            print(_ref_line(r))
        return 0
    finally:
        conn.close()


def cmd_verify(args) -> int:
    root = config.resolve_root(args.root)
    code, _ = runner.verify_command(
        root,
        check_all=args.all,
        video_id=args.id,
        fix_state=args.fix_state,
    )
    return code


def cmd_retry(args) -> int:
    root = config.resolve_root(args.root)
    code, _ = runner.retry_command(
        root,
        check_all=args.all,
        video_ids=args.id or None,
        clear_cooldown=args.clear_cooldown,
    )
    return code


def cmd_export(args) -> int:
    root = config.resolve_root(args.root)
    conn = catalog.open_catalog(root)
    try:
        doc = catalog.export_all(conn, root)
        print(f"exported {len(doc['entries'])} verified entries to {root / 'manifest.json'}")
        return 0
    finally:
        conn.close()


def cmd_prune(args) -> int:
    root = config.resolve_root(args.root)
    code, _ = runner.prune_command(root, unreferenced=args.unreferenced, yes=args.yes)
    return code


def cmd_config(args) -> int:
    root = config.resolve_root(args.root)
    action = args.action or "show"
    if action == "init":
        path, created = config.init_config(root)
        print(f"{'created' if created else 'exists'}: {path}")
        return 0
    cfg = config.load_config(root)
    clean = {k: v for k, v in cfg.items() if not k.startswith("_")}
    print(f"archive root: {root}")
    _print_json(clean)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bani-archive",
        description="Offline video archive for Bani Flow's YouTube references (ADR-222)",
    )
    parser.add_argument("--root", default=None, help="archive root (default $BANI_ARCHIVE_HOME or <repo>/archive)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sync", help="rebuild references/targets from canonical data (offline)")
    p.add_argument("--check-all", action="store_true", help="warn about unmodelled canonical YouTube URLs")
    p.add_argument("--data-dir", default=None, help="canonical data directory (default carnatic/data)")
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser("status", help="counts by status/surface, bytes, cooldown")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("plan", help="dry-run list of what a run would attempt")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--category", action="append", default=None)
    p.add_argument("--estimate", action="store_true", help="probe metadata (network, paced)")
    p.add_argument("--no-sync", action="store_true")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("run", help="download missing videos within budgets")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--profile", default=None)
    p.add_argument("--no-sync", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--category", action="append", default=None)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("show", help="metadata/status/file info + references for a video")
    p.add_argument("video_id")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("refs", help="reference/timestamp map queries")
    p.add_argument("--video-id", default=None)
    p.add_argument("--entity", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_refs)

    p = sub.add_parser("verify", help="verify archived files and regenerate manifest")
    p.add_argument("--all", action="store_true")
    p.add_argument("--id", default=None)
    p.add_argument("--fix-state", action="store_true")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("retry", help="reset terminal/backoff status or clear cooldown")
    p.add_argument("--all", action="store_true")
    p.add_argument("--id", action="append", default=None)
    p.add_argument("--clear-cooldown", action="store_true")
    p.set_defaults(func=cmd_retry)

    p = sub.add_parser("export", help="regenerate manifest.json and yt-dlp-archive.txt")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("prune", help="explicitly delete unreferenced media")
    p.add_argument("--unreferenced", action="store_true")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_prune)

    p = sub.add_parser("config", help="inspect/create config.json")
    p.add_argument("action", nargs="?", choices=["show", "init"], default="show")
    p.set_defaults(func=cmd_config)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    argv, root = _extract_root(argv)
    argv = _normalize_argv(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    args.root = root
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
