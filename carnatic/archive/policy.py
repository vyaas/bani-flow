"""Ban-aware error taxonomy, backoff, and circuit breaker (ADR-222 D6)."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from carnatic.archive.catalog import delete_state, get_state, now_iso, set_state

# Ordered: first matching class wins. Text is lowercased before matching.
_CLASS_PATTERNS: list[tuple[str, str, tuple[str, ...]]] = [
    (
        "storage",
        "storage",
        (
            "no space left on device",
            "disk full",
            "read-only file system",
            "permission denied",
            "errno 28",
            "errno 13",
        ),
    ),
    (
        "toolchain_error",
        "toolchain",
        (
            "no supported javascript runtime",
            "challenge solving failed",
            "signature solving failed",
            "n challenge solving failed",
            "javascript runtime",
            "remote component challenge solver",
            "unsupported version of python",
            "only python versions 3.11",
            "yt-dlp-ejs",
        ),
    ),
    (
        "ip_blocked",
        "blocked",
        (
            "sign in to confirm you\u2019re not a bot",
            "sign in to confirm you're not a bot",
            "confirm you're not a bot",
            "confirm you\u2019re not a bot",
            "http error 429",
            "too many requests",
            "http error 403",
            "403 forbidden",
            "ip blocked",
            "your ip has been blocked",
            "rate limit",
            "rate-limit",
        ),
    ),
    (
        "needs_auth",
        "auth",
        (
            "sign in to confirm your age",
            "age-restricted",
            "age restricted",
            "inappropriate for some users",
            "members-only",
            "members only",
            "join this channel",
            "login required",
            "requires authentication",
            "use --cookies",
            "cookies-from-browser",
        ),
    ),
    (
        "format_error",
        "format",
        (
            "requested format is not available",
            "requested format not available",
            "format is not available",
            "no video formats found",
            "no formats found",
            "unable to extract",
            "unsupported format",
        ),
    ),
    (
        "unavailable",
        "unavailable",
        (
            "video unavailable",
            "this video is unavailable",
            "private video",
            "video has been removed",
            "removed by the uploader",
            "account associated with this video has been terminated",
            "not available in your country",
            "has been blocked on copyright grounds",
            "copyright grounds",
            "unsupported url",
            "invalid video id",
            "video is not available",
            "this video is private",
        ),
    ),
    (
        "transient",
        "transient",
        (
            "timed out",
            "timeout",
            "connection reset",
            "connection aborted",
            "temporary failure in name resolution",
            "name resolution",
            "network is unreachable",
            "unable to download video data",
            "fragment",
            "http error 5",
            "service unavailable",
            "broken pipe",
            "ssl",
            "eof occurred",
        ),
    ),
]


def classify_error(text: str | None, exit_code: int | None = None) -> tuple[str, str]:
    """Map yt-dlp output/exit to (outcome, error_class).

    outcome ∈ blocked | transient | unavailable | auth | format | storage.
    Unknown failures are treated as transient (retry later) rather than dropped.
    """
    blob = (text or "").lower()
    for error_class, outcome, needles in _CLASS_PATTERNS:
        for needle in needles:
            if needle in blob:
                return outcome, error_class
    # An explicit HTTP 429/403 anywhere is a block signal.
    if "429" in blob or "forbidden" in blob:
        return "blocked", "rate_limited"
    if exit_code is not None and exit_code != 0:
        return "transient", "transient"
    return "transient", "transient"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def cooldown_active(conn, now: datetime | None = None) -> tuple[bool, str | None]:
    until = get_state(conn, "cooldown_until")
    if not until:
        return False, None
    parsed = datetime.fromisoformat(until.replace("Z", "+00:00"))
    if parsed > (now or _now()):
        return True, until
    return False, until


def enter_cooldown(conn, cfg: dict, now: datetime | None = None) -> str:
    """Trip the circuit breaker: escalate global cooldown, persist deadline."""
    now = now or _now()
    schedule = list(cfg.get("cooldown_hours") or [6, 24, 72, 168])
    level = int(get_state(conn, "cooldown_level", "0") or 0)
    hours = schedule[min(level, len(schedule) - 1)]
    # Small positive jitter (0–15 min) so retries don't align.
    jitter = random.uniform(0, 0.25)
    until = now + timedelta(hours=hours + jitter)
    until_iso = until.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    set_state(conn, "cooldown_until", until_iso)
    set_state(conn, "cooldown_level", str(min(level + 1, len(schedule))))
    conn.commit()
    return until_iso


def clear_cooldown(conn) -> None:
    delete_state(conn, "cooldown_until")
    delete_state(conn, "cooldown_level")
    conn.commit()


def reset_cooldown_escalation(conn) -> None:
    delete_state(conn, "cooldown_level")
    conn.commit()


def transient_backoff_until(attempts: int, cfg: dict, now: datetime | None = None) -> str:
    now = now or _now()
    schedule = list(cfg.get("transient_backoff_hours") or [1, 6, 24, 72])
    idx = max(0, min(int(attempts) - 1, len(schedule) - 1))
    hours = schedule[idx]
    until = now + timedelta(hours=hours)
    return until.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def redact(text: str | None, cfg: dict) -> str:
    """Redact operator secrets (cookies/proxy values) from stored excerpts."""
    out = text or ""
    for key in ("proxy", "cookies_file"):
        val = cfg.get(key)
        if val and str(val) in out:
            out = out.replace(str(val), "[redacted]")
    return out
