#!/usr/bin/env python3
"""Extract TiddlyWiki core palettes into vendored palettes.json (ADR-216).

Usage: python3 carnatic/render/vendor/tiddlywiki/extract_palettes.py <empty_tw.html>

Reads the tiddler store from a TiddlyWiki HTML file and writes palettes.json
next to this script. The palette key/value dictionaries are copied unmodified
(no macro resolution, no Vanilla fallback): those happen in the render
pipeline (carnatic/render/palettes.py).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).with_name("palettes.json")
LICENSE_OUT = Path(__file__).with_name("LICENSE")

_STORE_RE = re.compile(
    r'<script class="tiddlywiki-tiddler-store" type="application/json">(.*?)</script>',
    re.S,
)


def _parse_dict(text: str) -> dict[str, str]:
    d: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            d[k.strip()] = v.strip()
    return d


def extract(src: Path) -> dict:
    html = src.read_text(encoding="utf-8")
    m = _STORE_RE.search(html)
    if not m:
        raise SystemExit(f"no tiddlywiki store found in {src}")
    store = json.loads(m.group(1))
    core = next(t for t in store if t.get("title") == "$:/core")
    version = core.get("version")
    tiddlers = json.loads(core["text"])["tiddlers"]

    palettes: dict[str, dict] = {}
    for title in sorted(tiddlers):
        if not title.startswith("$:/palettes/"):
            continue
        t = tiddlers[title]
        pid = title.split("/")[-1]
        palettes[pid] = {
            "name": t.get("name", pid),
            "description": t.get("description", ""),
            "color-scheme": t.get("color-scheme", ""),
            "d": _parse_dict(t.get("text", "")),
        }

    copyright_text = tiddlers.get("$:/core/copyright.txt", {}).get("text", "")
    return {
        "source": f"TiddlyWiki {version} core palettes ($:/palettes/*)",
        "version": version,
        "license": "BSD-3-Clause",
        "palettes": palettes,
    }, copyright_text


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    data, copyright_text = extract(Path(sys.argv[1]))
    OUT.write_text(
        json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if copyright_text:
        LICENSE_OUT.write_text(copyright_text.rstrip() + "\n", encoding="utf-8")
    print(f"{len(data['palettes'])} palettes; TiddlyWiki {data['version']}")


if __name__ == "__main__":
    main()
