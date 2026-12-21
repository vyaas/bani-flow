"""Archive root resolution and operator configuration (ADR-222)."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

# Stored paths in SQLite/manifest are relative to the archive root so the root
# can be relocated freely (ADR-222 D8).
DEFAULT_CONFIG: dict = {
    "schema_version": 1,
    "profile": "best-available",
    "media_root": "media",
    "concurrency": 1,
    "pause_seconds": [30, 120],
    "max_items_per_run": 5,
    "max_bytes_per_run": 10 * 1024 * 1024 * 1024,
    "max_seconds_per_run": 7200,
    "min_free_disk_bytes": 10 * 1024 * 1024 * 1024,
    "retries": 3,
    "fragment_retries": 3,
    "socket_timeout": 20,
    "per_video_timeout_seconds": 7200,
    "cooldown_hours": [6, 24, 72, 168],
    "transient_backoff_hours": [1, 6, 24, 72],
    "max_transient_attempts": 5,
    "cookies_file": None,
    "cookies_from_browser": None,
    "proxy": None,
    "limit_rate": None,
    # Operator-configurable binary paths (tests point yt_dlp_path at a fake).
    "yt_dlp_path": None,
    "ffprobe_path": None,
    # yt-dlp 2025+ needs a JS runtime to solve YouTube challenges. "auto"
    # enables whichever of deno/node/bun is installed; operator may override
    # with a string or list of runtime names/paths.
    "js_runtimes": "auto",
    "keep_run_logs": 20,
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def resolve_root(explicit: str | os.PathLike | None = None) -> Path:
    """Resolve the archive root: explicit flag > $BANI_ARCHIVE_HOME > <repo>/archive."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("BANI_ARCHIVE_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (repo_root() / "archive").resolve()


def ensure_layout(root: Path) -> None:
    root = Path(root)
    for rel in ("", "media", "media/youtube", "meta", "staging", "logs"):
        (root / rel).mkdir(parents=True, exist_ok=True)


def config_path(root: Path) -> Path:
    return Path(root) / "config.json"


def load_config(root: Path) -> dict:
    """Load config.json merged over defaults; missing file => defaults."""
    root = Path(root)
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    path = config_path(root)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        if isinstance(raw, dict):
            cfg.update(raw)
    if cfg.get("concurrency") != 1:
        # Concurrency is fixed at 1 in code (ADR-222 D5). Ignore with a warning marker.
        cfg["concurrency"] = 1
        cfg["_concurrency_warning"] = True
    return cfg


def init_config(root: Path) -> tuple[Path, bool]:
    """Create config.json with defaults if absent. Returns (path, created)."""
    root = Path(root)
    ensure_layout(root)
    path = config_path(root)
    if path.exists():
        return path, False
    path.write_text(json.dumps(DEFAULT_CONFIG, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path, True


def save_config(root: Path, cfg: dict) -> None:
    root = Path(root)
    ensure_layout(root)
    clean = {k: v for k, v in cfg.items() if not k.startswith("_")}
    config_path(root).write_text(
        json.dumps(clean, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def resolve_binary(cfg: dict, key: str, default_name: str) -> str | None:
    """Resolve a configured binary path, then PATH lookup."""
    import shutil

    configured = cfg.get(key)
    if configured:
        p = Path(str(configured)).expanduser()
        if p.exists():
            return str(p)
        return None
    return shutil.which(default_name)
