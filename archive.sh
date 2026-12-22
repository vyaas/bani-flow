#!/usr/bin/env bash
# archive.sh — interactive, resumable driver for the Bani Flow offline archive (ADR-222).
#
# Loops `bani-archive` in bounded runs, syncing canonical data each cycle so new
# YouTube URLs are picked up automatically. Safe to stop with Ctrl+C at any time
# and re-run later; bani-archive resumes missing targets and resets interrupted
# rows on the next run. manifest.json is refreshed after every completed video,
# so `bani-serve --offline` sees new media immediately.
#
# Usage:
#   ./archive.sh                 # run until nothing is eligible (Ctrl+C to stop)
#   ./archive.sh 2h              # stop after ~2 hours (checked between run cycles)
#   ./archive.sh 90m             # 90 minutes; also accepts 1h30m / plain N (minutes)
#   ./archive.sh --limit 3 2h    # pass --limit N through to `bani-archive run`
#   ./archive.sh --root DIR      # non-default archive root

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

ROOT="${BANI_ARCHIVE_HOME:-$SCRIPT_DIR/archive}"
LIMIT=""
DURATION=""
INTERRUPTED=0

usage() {
  sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
}

duration_to_seconds() {
  local input="$1" total=0 num unit
  if [[ -z "$input" ]]; then echo 0; return 0; fi
  while [[ -n "$input" ]]; do
    if [[ "$input" =~ ^([0-9]+)([hms])(.*)$ ]]; then
      num="${BASH_REMATCH[1]}"
      unit="${BASH_REMATCH[2]}"
      input="${BASH_REMATCH[3]}"
      case "$unit" in
        h) total=$((total + num * 3600)) ;;
        m) total=$((total + num * 60)) ;;
        s) total=$((total + num)) ;;
      esac
    elif [[ "$input" =~ ^([0-9]+)$ ]]; then
      total=$((total + BASH_REMATCH[1] * 60))
      input=""
    else
      return 1
    fi
  done
  echo "$total"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --root)
      [[ $# -ge 2 ]] || { echo "[archive] --root requires a directory" >&2; exit 2; }
      ROOT="$2"; shift 2 ;;
    --limit)
      [[ $# -ge 2 ]] || { echo "[archive] --limit requires a number" >&2; exit 2; }
      LIMIT="$2"; shift 2 ;;
    --duration)
      [[ $# -ge 2 ]] || { echo "[archive] --duration requires e.g. 2h or 90m" >&2; exit 2; }
      DURATION="$2"; shift 2 ;;
    -*) echo "[archive] unknown option: $1" >&2; exit 2 ;;
    *)
      [[ -z "$DURATION" ]] || { echo "[archive] unexpected argument: $1" >&2; exit 2; }
      DURATION="$1"; shift ;;
  esac
done

DURATION_SECONDS=0
if [[ -n "$DURATION" ]]; then
  DURATION_SECONDS="$(duration_to_seconds "$DURATION")" || {
    echo "[archive] invalid duration '$DURATION' (use e.g. 2h, 90m, 5400s)" >&2
    exit 2
  }
fi

# --- venv activation -------------------------------------------------------
VENV_ACTIVATED=0
for candidate in "$SCRIPT_DIR/.bani-flow/bin/activate" "$SCRIPT_DIR/.venv/bin/activate"; do
  if [[ -f "$candidate" ]]; then
    # shellcheck disable=SC1090
    source "$candidate"
    VENV_ACTIVATED=1
    break
  fi
done
if [[ "$VENV_ACTIVATED" -eq 0 ]]; then
  echo "[archive] no project venv found (.bani-flow or .venv); run setup first" >&2
  exit 2
fi

# --- preflight -------------------------------------------------------------
log() { printf '[archive] %s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
die() { printf '[archive] ERROR: %s\n' "$*" >&2; exit 2; }

command -v bani-archive >/dev/null 2>&1 || die "bani-archive not on PATH after venv activation"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || die "Python >= 3.11 required (got $(python3 --version 2>&1))"
command -v yt-dlp >/dev/null 2>&1 || die "yt-dlp not found in venv"
python3 -c 'import yt_dlp_ejs' >/dev/null 2>&1 || die "yt-dlp_ejs missing from venv"
command -v node >/dev/null 2>&1 || command -v deno >/dev/null 2>&1 \
  || die "no JS runtime (node or deno) found; yt-dlp needs one for YouTube challenges"
command -v ffmpeg >/dev/null 2>&1 || die "ffmpeg not found on PATH"
command -v ffprobe >/dev/null 2>&1 || log "WARNING: ffprobe not found (verification may be weaker)"

mkdir -p "$ROOT/logs" || die "cannot create archive root $ROOT"
LOCK_FILE="$ROOT/.run.lock"

print_status() {
  PYTHONUNBUFFERED=1 bani-archive --root "$ROOT" status --json 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
bs = d.get("by_status", {})
total = sum(bs.values())
arch = bs.get("archived", 0)
gib = d.get("archived_bytes", 0) / (1024 ** 3)
parts = ", ".join(f"{k}={v}" for k, v in sorted(bs.items()) if v)
cool = d.get("cooldown_until") or "none"
next_retry = d.get("next_retry_at") or "none"
parts_text = parts or "none"
print(f"[archive] archived {arch}/{total} ({gib:.2f} GiB) | {parts_text}")
print(f"[archive] cooldown={cool} next_retry={next_retry}")
'
}

on_signal() {
  INTERRUPTED=1
  printf '\n[archive] interrupt received — stopping cleanly (safe to resume later)\n'
}
trap on_signal INT TERM

log "starting — root=$ROOT${DURATION:+ duration=$DURATION}${LIMIT:+ limit=$LIMIT}"
print_status
log "note: bani-serve --offline --archive-dir \"$ROOT\" serves newly archived videos immediately"

START=$SECONDS
CYCLE=0
RUN_ARGS=()
[[ -n "$LIMIT" ]] && RUN_ARGS+=(--limit "$LIMIT")

while true; do
  CYCLE=$((CYCLE + 1))
  if [[ "$INTERRUPTED" -eq 1 ]]; then
    log "stopped by operator after $CYCLE cycle(s)"
    print_status
    exit 130
  fi
  if [[ "$DURATION_SECONDS" -gt 0 ]]; then
    ELAPSED=$((SECONDS - START))
    if [[ "$ELAPSED" -ge "$DURATION_SECONDS" ]]; then
      log "duration budget reached (${ELAPSED}s >= ${DURATION_SECONDS}s); stopping"
      print_status
      exit 0
    fi
  fi

  if ! flock -n "$LOCK_FILE" true 2>/dev/null; then
    log "another bani-archive run holds the lock ($LOCK_FILE); exiting"
    exit 2
  fi

  log "cycle $CYCLE — syncing inventory from canonical data"
  if ! PYTHONUNBUFFERED=1 bani-archive --root "$ROOT" sync; then
    log "ERROR: sync failed; exiting"
    exit 2
  fi

  PLAN_OUT="$(PYTHONUNBUFFERED=1 bani-archive --root "$ROOT" plan --limit 5 2>&1)"
  PLAN_RC=$?
  if [[ "$PLAN_RC" -eq 3 ]]; then
    log "cooldown active — not starting network work"
    print_status
    exit 3
  fi
  if [[ "$PLAN_RC" -ne 0 ]]; then
    log "ERROR: plan failed (exit=$PLAN_RC):"
    printf '%s\n' "$PLAN_OUT" | sed 's/^/    /'
    exit "$PLAN_RC"
  fi
  if [[ -z "$(printf '%s' "$PLAN_OUT" | tr -d '[:space:]')" ]]; then
    log "no eligible targets right now — archive is up to date (or waiting on retry backoff)"
    print_status
    exit 0
  fi
  log "next up:"
  printf '%s\n' "$PLAN_OUT" | sed 's/^/    /'

  log "cycle $CYCLE — run${LIMIT:+ --limit $LIMIT}"
  PYTHONUNBUFFERED=1 bani-archive --root "$ROOT" run --no-sync "${RUN_ARGS[@]}"
  RC=$?
  log "cycle $CYCLE finished (exit=$RC)"
  print_status

  case "$RC" in
    0)
      if [[ "$INTERRUPTED" -eq 1 ]]; then
        log "stopped by operator; resume anytime with ./archive.sh"
        exit 130
      fi
      ;;
    3)
      log "cooldown active or tripped — stopping. Wait for expiry (see status above); do NOT bypass."
      exit 3
      ;;
    2)
      log "ERROR: config / storage / toolchain problem — fix it, then re-run ./archive.sh"
      exit 2
      ;;
    *)
      log "ERROR: bani-archive run exited with $RC — stopping"
      exit "$RC"
      ;;
  esac

  # Bounded inter-cycle pause so Ctrl+C stays responsive.
  sleep 5 &
  wait $! 2>/dev/null || true
done
