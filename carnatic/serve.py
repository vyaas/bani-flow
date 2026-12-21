#!/usr/bin/env python3
"""
serve.py — Serve graph.html over localhost so YouTube embeds work, plus
optional local-archive routes (ADR-222 D8).

YouTube blocks iframes from file:// (null origin). Serving via http://localhost
gives a real origin that YouTube accepts.

Usage:
    python3 serve.py                      # serves on port 8765
    python3 serve.py 9000                 # custom port
    bani-serve --offline --archive-dir archive
"""
from __future__ import annotations

import argparse
import http.server
import mimetypes
import os
import socketserver
import sys
import urllib.parse
import webbrowser
from pathlib import Path

ROOT = Path(__file__).parent
REPO_ROOT = ROOT.parent


class ReusableTCPServer(socketserver.TCPServer):
    # A killed/restarted dev server must rebind immediately; without this,
    # TIME_WAIT on the previous socket makes the restart fail with EADDRINUSE.
    allow_reuse_address = True


def parse_range(header: str | None, size: int):
    """Parse a single bytes Range header.

    Returns None (no Range header), ("invalid", None) for malformed or
    unsatisfiable ranges, or (start, end) inclusive.
    """
    if not header:
        return None
    header = header.strip()
    if not header.lower().startswith("bytes="):
        return ("invalid", None)
    spec = header[6:].strip()
    if "," in spec or not spec:
        return ("invalid", None)
    if "-" not in spec:
        return ("invalid", None)
    start_s, end_s = spec.split("-", 1)
    start_s = start_s.strip()
    end_s = end_s.strip()
    try:
        if start_s == "":
            if end_s == "":
                return ("invalid", None)
            suffix = int(end_s)
            if suffix <= 0 or size <= 0:
                return ("invalid", None)
            start = max(0, size - suffix)
            return (start, size - 1)
        start = int(start_s)
        if start < 0:
            return ("invalid", None)
        if end_s == "":
            end = size - 1
        else:
            end = int(end_s)
        if start >= size or end < start:
            return ("invalid", None)
        end = min(end, size - 1)
        if end < 0:
            return ("invalid", None)
        return (start, end)
    except ValueError:
        return ("invalid", None)


class Handler(http.server.SimpleHTTPRequestHandler):
    archive_root: Path | None = None
    _cache_control: str | None = None

    def log_message(self, format, *args):  # noqa: A002
        pass  # silence request logs — keep terminal clean

    def end_headers(self):
        if self._cache_control:
            self.send_header("Cache-Control", self._cache_control)
        super().end_headers()

    def _archive_root(self) -> Path:
        if self.archive_root is not None:
            return Path(self.archive_root)
        env = os.environ.get("BANI_ARCHIVE_HOME")
        if env:
            return Path(env).expanduser().resolve()
        return (REPO_ROOT / "archive").resolve()

    def _send_text(self, status: int, text: str, cache: str = "no-store") -> None:
        body = text.encode("utf-8")
        self._cache_control = cache
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve_manifest(self) -> None:
        manifest = self._archive_root() / "manifest.json"
        if not manifest.is_file():
            self._send_text(404, "archive manifest not found\n")
            return
        try:
            body = manifest.read_bytes()
        except OSError:
            self._send_text(404, "archive manifest unavailable\n")
            return
        self._cache_control = "no-store"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve_media(self, rel_raw: str) -> None:
        if not rel_raw or "\x00" in rel_raw or rel_raw.startswith("/") or "\\" in rel_raw:
            self._send_text(404, "not found\n")
            return
        rel = urllib.parse.unquote(rel_raw)
        parts = rel.split("/")
        if any(p in ("..", "") for p in parts) or "\x00" in rel or rel.startswith("/"):
            self._send_text(403, "forbidden\n")
            return
        media_root = (self._archive_root() / "media").resolve()
        candidate = (media_root / rel).resolve()
        try:
            candidate.relative_to(media_root)
        except ValueError:
            self._send_text(403, "forbidden\n")
            return
        if not candidate.is_file():
            self._send_text(404, "not found\n")
            return
        size = candidate.stat().st_size
        ctype, _ = mimetypes.guess_type(candidate.name)
        if candidate.suffix.lower() == ".mkv":
            ctype = "video/x-matroska"
        ctype = ctype or "application/octet-stream"
        rng = parse_range(self.headers.get("Range"), size)
        if isinstance(rng, tuple) and rng[0] == "invalid":
            self._cache_control = "no-store"
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if rng is None:
            start, end = 0, size - 1
            status = 200
        else:
            start, end = rng
            status = 206
        length = max(0, end - start + 1) if size > 0 else 0
        self._cache_control = "private, max-age=31536000, immutable"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD" or length == 0:
            return
        try:
            with candidate.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _dispatch_archive(self) -> bool:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path == "/archive/manifest.json":
            self._serve_manifest()
            return True
        prefix = "/archive/media/"
        if path.startswith(prefix):
            self._serve_media(path[len(prefix):])
            return True
        if path.startswith("/archive/"):
            self._send_text(404, "not found\n")
            return True
        return False

    def do_GET(self):  # noqa: N802
        self._cache_control = "no-store"
        if self._dispatch_archive():
            return
        super().do_GET()

    def do_HEAD(self):  # noqa: N802
        self._cache_control = "no-store"
        if self._dispatch_archive():
            return
        super().do_HEAD()


def _resolve_archive_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("BANI_ARCHIVE_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (REPO_ROOT / "archive").resolve()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bani-serve", description="Serve Bani Flow locally")
    parser.add_argument("port_pos", nargs="?", type=int, default=None)
    parser.add_argument("--port", dest="port_flag", type=int, default=None)
    parser.add_argument("--archive-dir", default=None, help="archive root (default $BANI_ARCHIVE_HOME or <repo>/archive)")
    parser.add_argument("--offline", action="store_true", help="open graph.html with ?offline=1")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    port = args.port_flag or args.port_pos or 8765
    archive_root = _resolve_archive_dir(args.archive_dir)
    Handler.archive_root = archive_root
    os.chdir(ROOT)
    url = f"http://localhost:{port}/graph.html"
    if args.offline:
        url += "?offline=1"
    print(f"  serving  {ROOT}/graph.html")
    print(f"  archive  {archive_root}")
    print(f"  open     {url}")
    print(f"  stop     Ctrl+C\n")
    webbrowser.open(url)
    with ReusableTCPServer(("", port), Handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nstopped.")


if __name__ == "__main__":
    main()
