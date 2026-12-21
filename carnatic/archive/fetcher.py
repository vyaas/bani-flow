"""Serial yt-dlp fetcher, media inspection, and atomic verification (ADR-222 D4/D5)."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from carnatic.archive.config import ensure_layout, resolve_binary

# Frozen quality policy (ADR-222 D5 / supporting doc 01 §5): best available
# video + best available audio, no resolution/bitrate cap. Never silently lower.
BEST_AVAILABLE_FORMAT = "bestvideo+bestaudio/best"
PROFILES = {
    "best-available": BEST_AVAILABLE_FORMAT,
}

_MIME_BY_EXT = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".mov": "video/quicktime",
    ".ogv": "video/ogg",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
}

_MEDIA_EXTENSIONS = set(_MIME_BY_EXT)
_IGNORED_SUFFIXES = (".part", ".ytdl", ".json", ".temp", ".tmp", ".annotations")


def ytdlp_version(cfg: dict) -> str | None:
    binary = resolve_binary(cfg, "yt_dlp_path", "yt-dlp")
    if not binary:
        return None
    try:
        proc = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, timeout=15
        )
        if proc.returncode == 0:
            return (proc.stdout or "").strip().splitlines()[0] if proc.stdout else None
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def js_runtime_args(cfg: dict) -> list[str]:
    """--js-runtimes flags for yt-dlp YouTube challenge solving.

    yt-dlp only enables deno by default; node/bun must be requested explicitly.
    "auto" enables whichever of deno/node/bun is on PATH.
    """
    configured = cfg.get("js_runtimes", "auto")
    runtimes: list[str] = []
    if configured in (None, "", "auto"):
        for name in ("deno", "node", "bun"):
            if shutil.which(name):
                runtimes.append(name)
    elif isinstance(configured, str):
        runtimes = [r.strip() for r in configured.split(",") if r.strip()]
    elif isinstance(configured, (list, tuple)):
        runtimes = [str(r).strip() for r in configured if str(r).strip()]
    if not runtimes:
        return []
    # Match media-downloader's deterministic setup: clear yt-dlp's built-in
    # runtime list, then enable only the detected/configured runtime(s).
    args = ["--no-js-runtimes"]
    for runtime in runtimes:
        args.extend(["--js-runtimes", runtime])
    return args


def build_ytdlp_argv(cfg: dict, binary: str, video_id: str, root: Path) -> list[str]:
    profile = cfg.get("profile") or "best-available"
    selector = PROFILES.get(profile)
    if selector is None:
        raise ValueError(f"unknown archive profile: {profile}")
    staging_dir = Path(root) / "staging" / video_id
    staging_dir.mkdir(parents=True, exist_ok=True)
    argv = [
        binary,
        "--ignore-config",
        *js_runtime_args(cfg),
        "--no-playlist",
        "--newline",
        "--no-overwrites",
        "--continue",
        "--retries",
        str(int(cfg.get("retries", 3))),
        "--fragment-retries",
        str(int(cfg.get("fragment_retries", 3))),
        "--socket-timeout",
        str(int(cfg.get("socket_timeout", 20))),
        "--concurrent-fragments",
        "1",
        "--paths",
        str(staging_dir),
        "--output",
        "%(id)s.%(ext)s",
        "--write-info-json",
        "--print",
        "after_move:filepath",
        "--merge-output-format",
        "mp4/mkv",
        "--format",
        selector,
    ]
    if cfg.get("cookies_file"):
        argv.extend(["--cookies", str(cfg["cookies_file"])])
    if cfg.get("cookies_from_browser"):
        argv.extend(["--cookies-from-browser", str(cfg["cookies_from_browser"])])
    if cfg.get("proxy"):
        argv.extend(["--proxy", str(cfg["proxy"])])
    if cfg.get("limit_rate"):
        argv.extend(["--limit-rate", str(cfg["limit_rate"])])
    argv.append(f"https://www.youtube.com/watch?v={video_id}")
    return argv


def fetch_video(
    cfg: dict,
    vpn: str,
    root: Path,
    video_id: str,
) -> dict[str, Any]:
    """Run one yt-dlp process (serial; never parallel) in a per-video staging dir."""
    ensure_layout(root)
    binary = resolve_binary(cfg, "yt_dlp_path", "yt-dlp")
    if not binary:
        raise RuntimeError(
            "yt-dlp not found: install it in the venv or set config.yt_dlp_path"
        )
    argv = build_ytdlp_argv(cfg, binary, video_id, root)
    staging_dir = Path(root) / "staging" / video_id
    timeout = int(cfg.get("per_video_timeout_seconds", 7200))
    started = time.monotonic()
    timed_out = False
    stdout = ""
    stderr = ""
    returncode = None
    proc = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        returncode = proc.returncode
    except KeyboardInterrupt:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            proc.communicate(timeout=10)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                proc.communicate(timeout=5)
            except Exception:
                pass
        raise
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            stdout, stderr = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            stdout, stderr = proc.communicate()
        returncode = proc.returncode if proc.returncode is not None else -9
    duration_ms = int((time.monotonic() - started) * 1000)
    return {
        "returncode": returncode,
        "stdout": stdout or "",
        "stderr": stderr or "",
        "timed_out": timed_out,
        "duration_ms": duration_ms,
        "staging_dir": staging_dir,
        "argv": argv,
    }


def discover_final_file(staging_dir: Path, video_id: str, stdout: str) -> Path | None:
    """Find the final media path from --print after_move:filepath or staging scan."""
    for line in reversed((stdout or "").splitlines()):
        candidate = line.strip()
        if not candidate:
            continue
        p = Path(candidate)
        if not p.is_absolute():
            p = staging_dir / p
        if p.exists() and p.is_file() and p.suffix.lower() in _MEDIA_EXTENSIONS:
            return p
    if not staging_dir.exists():
        return None
    candidates: list[Path] = []
    for p in staging_dir.iterdir():
        if not p.is_file():
            continue
        name = p.name
        if not name.startswith(video_id):
            continue
        if any(name.endswith(suf) for suf in _IGNORED_SUFFIXES):
            continue
        if p.suffix.lower() in _MEDIA_EXTENSIONS:
            candidates.append(p)
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    return candidates[0]


def find_info_json(staging_dir: Path, video_id: str) -> Path | None:
    if not staging_dir.exists():
        return None
    for p in staging_dir.iterdir():
        if p.is_file() and p.name.startswith(video_id) and p.name.endswith(".info.json"):
            return p
    return None


def read_normalized_metadata(info_path: Path | None) -> dict[str, Any]:
    if not info_path or not info_path.exists():
        return {}
    try:
        raw = json.loads(info_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}

    def pick_formats() -> list[dict]:
        out = []
        for f in raw.get("formats") or []:
            if not isinstance(f, dict):
                continue
            out.append(
                {
                    "format_id": f.get("format_id"),
                    "ext": f.get("ext"),
                    "width": f.get("width"),
                    "height": f.get("height"),
                    "vcodec": f.get("vcodec"),
                    "acodec": f.get("acodec"),
                    "filesize": f.get("filesize"),
                    "filesize_approx": f.get("filesize_approx"),
                }
            )
        return out[:200]

    return {
        "id": raw.get("id"),
        "title": raw.get("title"),
        "uploader": raw.get("uploader") or raw.get("channel"),
        "duration": raw.get("duration"),
        "upload_date": raw.get("upload_date"),
        "webpage_url": raw.get("webpage_url"),
        "format_id": raw.get("format_id"),
        "format": raw.get("format"),
        "ext": raw.get("ext"),
        "width": raw.get("width"),
        "height": raw.get("height"),
        "filesize": raw.get("filesize"),
        "filesize_approx": raw.get("filesize_approx"),
        "vcodec": raw.get("vcodec"),
        "acodec": raw.get("acodec"),
        "formats": pick_formats(),
    }


def probe_media(cfg: dict, path: Path) -> dict[str, Any] | None:
    """Run ffprobe if available; None when unavailable. {} when probe fails."""
    binary = resolve_binary(cfg, "ffprobe_path", "ffprobe")
    if not binary:
        return None
    try:
        proc = subprocess.run(
            [
                binary,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if proc.returncode != 0:
        return {}
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {}
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video_stream = next(
        (s for s in streams if s.get("codec_type") == "video"), None
    )
    audio_stream = next(
        (s for s in streams if s.get("codec_type") == "audio"), None
    )
    duration = None
    for raw_dur in (fmt.get("duration"), (video_stream or {}).get("duration")):
        try:
            if raw_dur is not None:
                duration = int(float(raw_dur))
                break
        except (TypeError, ValueError):
            continue
    return {
        "duration_seconds": duration,
        "width": (video_stream or {}).get("width"),
        "height": (video_stream or {}).get("height"),
        "format_name": fmt.get("format_name"),
        "has_audio": audio_stream is not None,
        "has_video": video_stream is not None,
        "streams": len(streams),
    }


def mime_for_path(path: Path, probe: dict[str, Any] | None = None) -> str:
    ext = path.suffix.lower()
    if ext in _MIME_BY_EXT:
        return _MIME_BY_EXT[ext]
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def container_for_path(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    return ext or "unknown"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_candidate(cfg: dict, path: Path) -> tuple[bool, str | None, dict[str, Any]]:
    """Basic media sanity: present, non-zero, probe streams/duration when available."""
    if not path.exists() or not path.is_file():
        return False, "final media file missing", {}
    size = path.stat().st_size
    if size <= 0:
        return False, "final media file is zero bytes", {}
    probe = probe_media(cfg, path)
    info: dict[str, Any] = {"bytes": size, "probe_available": probe is not None}
    if probe is None:
        return True, None, info
    if not probe:
        return False, "ffprobe could not read the media file", info
    if not probe.get("streams"):
        return False, "media file has no streams", info
    if probe.get("has_audio") is False and probe.get("has_video") is False:
        return False, "media file has neither audio nor video streams", info
    if not probe.get("has_audio") and probe.get("has_video"):
        return False, "media file has no audio stream", info
    if not probe.get("duration_seconds"):
        return False, "media file has zero/unknown duration", info
    info.update(probe)
    return True, None, info


def cleanup_staging(root: Path, video_id: str) -> None:
    staging = Path(root) / "staging" / video_id
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)


def file_suffix_for(path: Path) -> str:
    return path.suffix.lower() or ".mp4"


def _tail(text: str, limit: int = 65536) -> str:
    if len(text) <= limit:
        return text
    return text[-limit:]


def combined_output(result: dict[str, Any]) -> str:
    return _tail((result.get("stdout") or "") + "\n" + (result.get("stderr") or ""))


_SAFE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def safe_excerpt(text: str | None, limit: int = 2000) -> str:
    cleaned = _SAFE_RE.sub("", text or "")
    return cleaned[-limit:]
