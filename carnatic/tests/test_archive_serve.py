"""ADR-222 P4: local archive server routes, Range streaming, path safety."""
from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path

import pytest

from carnatic.serve import Handler, ReusableTCPServer, parse_range


@pytest.fixture()
def server(tmp_path: Path):
    root = tmp_path / "archive"
    media = root / "media" / "youtube"
    media.mkdir(parents=True)
    payload = b"0123456789"
    (media / "AAAAAAAAAAA.mp4").write_bytes(payload)
    (root / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "entries": {"AAAAAAAAAAA": {
            "file": "youtube/AAAAAAAAAAA.mp4",
            "url": "/archive/media/youtube/AAAAAAAAAAA.mp4",
            "mime": "video/mp4", "bytes": 10,
        }}}),
        encoding="utf-8",
    )
    old = Handler.archive_root
    Handler.archive_root = root
    httpd = ReusableTCPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield {"port": port, "root": root, "payload": payload}
    finally:
        httpd.shutdown()
        httpd.server_close()
        Handler.archive_root = old


def _req(port: int, method: str, path: str, headers: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, body
    finally:
        conn.close()


def test_media_full_get_and_headers(server):
    status, hdrs, body = _req(server["port"], "GET", "/archive/media/youtube/AAAAAAAAAAA.mp4")
    assert status == 200
    assert body == server["payload"]
    assert hdrs["content-length"] == "10"
    assert hdrs["content-type"] == "video/mp4"
    assert hdrs["accept-ranges"] == "bytes"
    assert "immutable" in hdrs["cache-control"]


@pytest.mark.parametrize(
    "rng,expected_status,expected_body,content_range",
    [
        ("bytes=2-5", 206, b"2345", "bytes 2-5/10"),
        ("bytes=6-", 206, b"6789", "bytes 6-9/10"),
        ("bytes=-3", 206, b"789", "bytes 7-9/10"),
        ("bytes=0-0", 206, b"0", "bytes 0-0/10"),
        ("bytes=0-999", 206, b"0123456789", "bytes 0-9/10"),
    ],
)
def test_media_range_requests(server, rng, expected_status, expected_body, content_range):
    status, hdrs, body = _req(
        server["port"], "GET", "/archive/media/youtube/AAAAAAAAAAA.mp4", {"Range": rng}
    )
    assert status == expected_status
    assert body == expected_body
    assert hdrs["content-range"] == content_range
    assert hdrs["content-length"] == str(len(expected_body))
    assert hdrs["accept-ranges"] == "bytes"


@pytest.mark.parametrize("rng", ["bytes=10-", "bytes=5-2", "bytes=0-1,3-4", "bytes=abc", "items=0-1"])
def test_media_invalid_range_416(server, rng):
    status, hdrs, body = _req(
        server["port"], "GET", "/archive/media/youtube/AAAAAAAAAAA.mp4", {"Range": rng}
    )
    assert status == 416
    assert hdrs["content-range"] == "bytes */10"
    assert body == b""


def test_media_head_returns_headers_without_body(server):
    status, hdrs, body = _req(server["port"], "HEAD", "/archive/media/youtube/AAAAAAAAAAA.mp4")
    assert status == 200
    assert body == b""
    assert hdrs["content-length"] == "10"
    assert hdrs["content-type"] == "video/mp4"


def test_manifest_route_no_store(server):
    status, hdrs, body = _req(server["port"], "GET", "/archive/manifest.json")
    assert status == 200
    assert hdrs["content-type"] == "application/json"
    assert "no-store" in hdrs["cache-control"]
    doc = json.loads(body)
    assert "AAAAAAAAAAA" in doc["entries"]


def test_manifest_missing_returns_404(server, tmp_path: Path):
    Handler.archive_root = tmp_path / "empty-archive"
    status, hdrs, body = _req(server["port"], "GET", "/archive/manifest.json")
    assert status == 404
    assert b"not found" in body


def test_path_traversal_rejected(server):
    # ../ escapes media/ ; encoded .. ; absolute-ish; unknown file
    for path in (
        "/archive/media/%2e%2e/manifest.json",
        "/archive/media/../manifest.json",
        "/archive/media//etc/passwd",
        "/archive/media/youtube/missing.mp4",
    ):
        status, _, body = _req(server["port"], "GET", path)
        assert status in (403, 404), (path, status)
        if status == 404:
            assert b"not found" in body


def test_archive_unknown_route_404(server):
    status, _, _ = _req(server["port"], "GET", "/archive/nope")
    assert status == 404


def test_parse_range_unit():
    assert parse_range(None, 10) is None
    assert parse_range("bytes=0-4", 10) == (0, 4)
    assert parse_range("bytes=5-", 10) == (5, 9)
    assert parse_range("bytes=-4", 10) == (6, 9)
    assert parse_range("bytes=-100", 10) == (0, 9)
    assert parse_range("bytes=10-", 10) == ("invalid", None)
    assert parse_range("bytes=-0", 10) == ("invalid", None)
    assert parse_range("bytes=0-1,2-3", 10) == ("invalid", None)
