"""carnatic/render/palettes.py — Compile TiddlyWiki palettes into Bani Flow themes.

ADR-216. Two layers:
  · chrome (surfaces, inks, borders) comes from the palette;
  · vocabulary (era hues, composition amber, raga teal, lecdem violet,
    Hindustani slate, swara colours) keeps the same meanings everywhere and is
    fitted from a Level-0 hue ramp per palette.

The vendored data lives in vendor/tiddlywiki/palettes.json and is unmodified.
This module resolves macros, applies the Vanilla fallback, flattens alpha, fits
the ramp in OKLCH, and audits the result. Pure functions; I/O only reads the
vendored JSON.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

VENDOR = Path(__file__).parent / "vendor" / "tiddlywiki"
PALETTES_JSON = VENDOR / "palettes.json"

# ── Colour math (OKLCH, WCAG 2) ───────────────────────────────────────────────


@dataclass(frozen=True)
class RGB:
    r: float
    g: float
    b: float
    a: float = 1.0


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def parse_css(s) -> RGB | None:
    s = str(s or "").strip().lower()
    if not s or s in ("transparent", "inherit", "none"):
        return None
    if s[0] == "#":
        h = s[1:]
        if len(h) in (3, 4):
            h = "".join(c + c for c in h)
        if not re.fullmatch(r"[0-9a-f]{6}([0-9a-f]{2})?", h):
            return None
        return RGB(
            int(h[0:2], 16) / 255,
            int(h[2:4], 16) / 255,
            int(h[4:6], 16) / 255,
            int(h[6:8], 16) / 255 if len(h) == 8 else 1.0,
        )
    m = re.fullmatch(r"rgba?\(([^)]+)\)", s)
    if m:
        p = [float(x) for x in m.group(1).split(",")]
        return RGB(
            p[0] / 255, p[1] / 255, p[2] / 255,
            p[3] if len(p) > 3 else 1.0,
        )
    return None


def _over(c: RGB | None, bg: RGB) -> RGB:
    if c is None:
        return bg
    return RGB(
        c.r * c.a + bg.r * (1 - c.a),
        c.g * c.a + bg.g * (1 - c.a),
        c.b * c.a + bg.b * (1 - c.a),
        1.0,
    )


def _mix(a: RGB, b: RGB, t: float) -> RGB:
    return RGB(a.r * (1 - t) + b.r * t, a.g * (1 - t) + b.g * t, a.b * (1 - t) + b.b * t, 1.0)


def _hex(c: RGB) -> str:
    return "#" + "".join(
        f"{round(_clamp01(x) * 255):02x}" for x in (c.r, c.g, c.b)
    )


def _opaque(s: str) -> RGB:
    return _over(parse_css(s), RGB(0.0, 0.0, 0.0, 1.0))


def _lin(u: float) -> float:
    return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4


def _delin(u: float) -> float:
    return 12.92 * u if u <= 0.0031308 else 1.055 * (u ** (1 / 2.4)) - 0.055


def luminance(c: RGB) -> float:
    return 0.2126 * _lin(c.r) + 0.7152 * _lin(c.g) + 0.0722 * _lin(c.b)


def contrast(a: RGB, b: RGB) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def oklab(c: RGB) -> tuple[float, float, float]:
    r, g, b = _lin(c.r), _lin(c.g), _lin(c.b)
    l = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def _cbrt(x: float) -> float:
    return x ** (1 / 3) if x >= 0 else -((-x) ** (1 / 3))


@dataclass(frozen=True)
class LCH:
    L: float
    C: float
    h: float


def oklch(c: RGB) -> LCH:
    L, A, B = oklab(c)
    import math
    return LCH(L, math.hypot(A, B), (math.degrees(math.atan2(B, A)) + 360) % 360)


def _from_oklch(L: float, C: float, h: float) -> tuple[float, float, float]:
    import math
    A = C * math.cos(math.radians(h))
    B = C * math.sin(math.radians(h))
    l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
    m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
    s = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def rgb_from_lch(L: float, C: float, h: float) -> RGB:
    """OKLCH → sRGB, gamut-mapped by reducing chroma."""
    L = max(0.02, min(0.99, L))
    c = C
    for _ in range(60):
        r, g, b = _from_oklch(L, c, h)
        if all(-1e-4 <= v <= 1.0001 for v in (r, g, b)):
            return RGB(
                _clamp01(_delin(_clamp01(r))),
                _clamp01(_delin(_clamp01(g))),
                _clamp01(_delin(_clamp01(b))),
                1.0,
            )
        c *= 0.94
    r, g, b = _from_oklch(L, 0, h)
    return RGB(_delin(_clamp01(r)), _delin(_clamp01(g)), _delin(_clamp01(b)), 1.0)


def dE(a: RGB, b: RGB) -> float:
    p, q = oklab(a), oklab(b)
    return ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2) ** 0.5


def hue_dist(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def min_contrast(c: RGB, surfaces) -> float:
    return min(contrast(c, s) for s in surfaces)


def ink_on(fill: RGB, a: RGB, b: RGB) -> RGB:
    return a if contrast(fill, a) >= contrast(fill, b) else b


# ── House palette & ramp ──────────────────────────────────────────────────────

HUES = ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "violet", "slate")
SNAPPABLE = tuple(h for h in HUES if h not in ("violet", "slate"))

HOUSE_RAMP = {
    "red":    ("#cc241d", "#fb4934"),
    "orange": ("#d65d0e", "#fe8019"),
    "yellow": ("#d79921", "#fabd2f"),
    "green":  ("#98971a", "#b8bb26"),
    "aqua":   ("#689d6a", "#8ec07c"),
    "blue":   ("#458588", "#83a598"),
    "purple": ("#b16286", "#d3869b"),
    "violet": ("#6f5a8a", "#c9b6e0"),
    "slate":  ("#5a7da3", "#8fb4d8"),
}

HOUSE_CHROME_HEX = {
    "canvas": "#1d2021", "panel": "#1d2021", "bg": "#282828",
    "fg": "#ebdbb2", "fgSub": "#d5c4a1", "fgDim": "#bdae93", "fgMuted": "#a89984",
    "canvasFg": "#ebdbb2", "input": "#504945", "hover": "#504945", "active": "#665c54",
    "border": "#504945", "borderStrong": "#665c54", "borderMuted": "#3c3836",
    "borderFaint": "#7c6f64", "searchBg": "#282828", "link": "#458588", "danger": "#cc241d",
}

EXCLUDED = frozenset({"DarkPhotos", "Muted"})

# TW keys used by the chrome adapter (superset of what any one palette needs).
TW_KEYS = (
    "page-background", "background", "foreground", "muted-foreground",
    "very-muted-foreground", "sidebar-foreground", "sidebar-muted-foreground",
    "sidebar-controls-foreground", "tiddler-editor-background", "tiddler-border",
    "table-border", "tab-border", "tab-divider", "tab-background",
    "dropdown-background", "dropdown-border", "primary", "external-link-foreground",
    "selection-background", "alert-background", "dirty-indicator",
    "tiddler-title-foreground", "message-background", "tag-background",
    "code-foreground", "modal-backdrop", "sidebar-tiddler-link-foreground",
    "download-background", "stability-stable", "stability-deprecated",
    "stability-experimental", "stability-legacy", "notification-border",
    "external-link-foreground-visited", "diff-insert-background",
    "diff-delete-background",
)

_SKIP_LITERAL = re.compile(
    r"^(stability-|highlight-|diff-|testcase-|download-|wikilist-|network-"
    r"|toolbar-|dropzone|notification-)"
)
_MACRO = re.compile(r"<<colou?r\s+([\w-]+)\s*>>")


# ── Vendored data + resolution ────────────────────────────────────────────────


@lru_cache(maxsize=1)
def load_palettes() -> dict:
    return json.loads(PALETTES_JSON.read_text(encoding="utf-8"))


def resolve(palette_id: str, key: str, depth: int = 0) -> str | None:
    """Resolve a TW palette key: palettes → Vanilla fallback → macro chains."""
    palettes = load_palettes()["palettes"]

    def lookup(pid):
        p = palettes.get(pid)
        if not p:
            return None
        v = p["d"].get(key)
        return v if v not in (None, "") else None

    v = lookup(palette_id)
    if v is None:
        v = lookup("Vanilla")
    if v is None:
        return None
    m = _MACRO.fullmatch(v)
    if m and depth < 12:
        return resolve(palette_id, m.group(1), depth + 1)
    return v


def _own_keys(palette: dict) -> set[str]:
    return {k for k, v in palette["d"].items() if v not in (None, "")}


# ── Chrome adapter (D4) ───────────────────────────────────────────────────────


def _chrome_from_tw(pid: str, palette: dict) -> dict:
    own = _own_keys(palette)

    def key(name):
        return resolve(pid, name)

    canvas = _opaque(key("page-background") or "#ffffff")
    panel = _over(parse_css(key("background")), canvas)
    fg = _over(parse_css(key("foreground")), panel)

    # Light/dark comes from the panel luminance, not the color-scheme metadata.
    is_dark = luminance(panel) < 0.18

    # Ink floor: nudge body ink to ≥ 4.5:1 on the panel (ADR-216 Open Q1).
    if contrast(fg, panel) < 4.5:
        q = oklch(fg)
        L = q.L
        step = 0.005 if is_dark else -0.005
        for _ in range(200):
            fg = rgb_from_lch(L, q.C, q.h)
            if contrast(fg, panel) >= 4.5:
                break
            L += step

    canvas_fg = _over(parse_css(key("sidebar-foreground")), canvas)
    if contrast(canvas_fg, canvas) < 4.5:
        cands = [fg, _opaque("#ffffff"), _opaque("#111111")]
        canvas_fg = max(cands, key=lambda c: contrast(c, canvas))

    fg_sub = _mix(fg, panel, 0.16)
    fg_dim = _mix(fg, panel, 0.30)

    fg_muted = _over(parse_css(key("muted-foreground")), panel)
    if contrast(fg_muted, panel) < 3.0:
        t = 0.45
        fg_muted = _mix(fg, panel, t)
        while contrast(fg_muted, panel) < 3.0 and t > 0:
            t -= 0.03
            fg_muted = _mix(fg, panel, t)

    inp = _over(parse_css(key("tiddler-editor-background")), panel)
    if contrast(inp, panel) < 1.06:
        inp = _mix(panel, fg, 0.06)

    def pick(name, lo, hi, fallback_t):
        v = None
        if name in own:
            raw = key(name)
            if raw:
                v = _over(parse_css(raw), panel)
        cr = contrast(v, panel) if v else 0.0
        if v and lo <= cr <= hi:
            return v
        return _mix(panel, fg, fallback_t)

    border = pick("table-border", 1.25, 2.6, 0.18)
    border_strong = pick("tab-border", 1.6, 3.6, 0.32)

    link_raw = _over(parse_css(key("primary")), panel)
    danger_raw = _over(
        parse_css(key("alert-background") or key("dirty-indicator")), panel
    )

    return {
        "canvas": canvas, "panel": panel, "bg": panel,
        "fg": fg, "fgSub": fg_sub, "fgDim": fg_dim, "fgMuted": fg_muted,
        "canvasFg": canvas_fg, "input": inp,
        "hover": _mix(panel, fg, 0.08), "active": _mix(panel, fg, 0.17),
        "border": border, "borderStrong": border_strong,
        "borderMuted": _mix(panel, fg, 0.10),
        "borderFaint": _mix(panel, fg, 0.42),
        "searchBg": _mix(canvas, canvas_fg, 0.05),
        "chipMetaBg": _mix(panel, fg, 0.17),
        "chipMetaFg": fg,
        "chipMetaBorder": border_strong,
        "link": link_raw,
        "danger": danger_raw,
        "_linkRaw": link_raw,
        "_dangerRaw": danger_raw,
        "_isDark": is_dark,
    }


def chrome(palette_id: str) -> dict:
    """Public chrome adapter: TiddlyWiki palette id → Bani chrome tokens."""
    data = load_palettes()["palettes"]
    return _chrome_from_tw(palette_id, data[palette_id])


def fit_ramp(palette, chrome_map: dict) -> dict:
    """Public vocabulary adapter: palette + chrome → fitted hue ramp."""
    pid = palette if isinstance(palette, str) else palette.get("id", "")
    pal = palette if isinstance(palette, dict) else load_palettes()["palettes"][pid]
    is_dark = chrome_map["_isDark"]
    surfaces = [chrome_map["canvas"], chrome_map["panel"]]
    return _fit_ramp(surfaces, _harvest(pid, pal, chrome_map["panel"]), is_dark)


def _chrome_house() -> dict:
    ch = {k: _opaque(v) for k, v in HOUSE_CHROME_HEX.items()}
    ch["chipMetaBg"] = ch["input"]  # bg2 (#504945) — TOKENS["chipMetaBg"]
    ch["chipMetaFg"] = ch["fg"]
    ch["chipMetaBorder"] = ch["borderStrong"]
    ch["_linkRaw"] = ch["link"]
    ch["_dangerRaw"] = ch["danger"]
    ch["_isDark"] = True
    return ch


# ── Vocabulary adapter (D5) ───────────────────────────────────────────────────


def _harvest(pid: str, palette: dict, panel: RGB) -> list[dict]:
    seen: dict[str, dict] = {}
    for key in palette["d"]:
        if _SKIP_LITERAL.match(key):
            continue
        v = resolve(pid, key)
        if not v or not (v.startswith("#") or v.startswith("rgb")):
            continue
        c = parse_css(v)
        if not c:
            continue
        f = _over(c, panel)
        q = oklch(f)
        if 0.06 <= q.C <= 0.24 and 0.30 <= q.L <= 0.93:
            seen[_hex(f)] = {"c": f, "L": q.L, "C": q.C, "h": q.h}
    return list(seen.values())


def _fit_ramp(surfaces, natives, is_dark, ratio: float = 3.0) -> dict:
    ref = {
        n: {"base": oklch(_opaque(HOUSE_RAMP[n][0])), "bright": oklch(_opaque(HOUSE_RAMP[n][1]))}
        for n in HUES
    }

    # (a) snap (Voronoi): a native colour may only be claimed by the ramp hue it
    #     is nearest to, within 15°; each ramp hue takes its nearest claimant.
    snapped: dict[str, dict] = {}
    for nat in natives:
        owner = min(SNAPPABLE, key=lambda n: hue_dist(ref[n]["base"].h, nat["h"]))
        d = hue_dist(ref[owner]["base"].h, nat["h"])
        if d <= 15 and (
            owner not in snapped
            or d < hue_dist(ref[owner]["base"].h, snapped[owner]["h"])
        ):
            snapped[owner] = nat

    members = [
        {"n": n, "L": snapped[n]["L"], "C": snapped[n]["C"], "h": snapped[n]["h"]}
        if n in snapped
        else {"n": n, "L": ref[n]["base"].L, "C": ref[n]["base"].C, "h": ref[n]["base"].h}
        for n in HUES
    ]

    # (b) fit: each hue moves only as far as it must — the smallest |ΔL| that
    #     clears `ratio` against every surface.
    base: dict[str, RGB] = {}
    shift: dict[str, float] = {}
    unmet: list[str] = []
    for m in members:
        best = None
        best_key = None
        best_l = m["L"]
        for i in range(341):
            L = 0.12 + i * 0.0025
            c = rgb_from_lch(L, m["C"], m["h"])
            mc = min_contrast(c, surfaces)
            key = (1, -abs(L - m["L"])) if mc >= ratio else (0, mc)
            if best_key is None or key > best_key:
                best, best_key, best_l = c, key, L
        initial = rgb_from_lch(m["L"], m["C"], m["h"])
        if min_contrast(initial, surfaces) >= ratio:
            best, best_l = initial, m["L"]
        base[m["n"]] = best
        shift[m["n"]] = best_l - m["L"]
        if not best_key[0]:
            unmet.append(m["n"])

    # (b′) distinctness repair: where two snappable hues fall within ΔE 0.06,
    #      move either member lighter or darker by the smallest step that
    #      restores the gap while still clearing the contrast floor.
    for _ in range(4):
        for i in range(len(SNAPPABLE)):
            for j in range(i + 1, len(SNAPPABLE)):
                a, b = SNAPPABLE[i], SNAPPABLE[j]
                if dE(base[a], base[b]) >= 0.06:
                    continue
                best = None
                for mover, other in ((a, b), (b, a)):
                    q = oklch(base[mover])
                    for direction in (1, -1):
                        for k in range(1, 31):
                            c = rgb_from_lch(q.L + direction * 0.01 * k, q.C, q.h)
                            if min_contrast(c, surfaces) < ratio:
                                continue
                            if dE(c, base[other]) >= 0.06:
                                if best is None or k < best[0]:
                                    best = (k, mover, c)
                                break
                if best:
                    _, mover, c = best
                    base[mover] = c
                    orig = next(m for m in members if m["n"] == mover)
                    shift[mover] = oklch(c).L - orig["L"]
                else:
                    unmet.append(f"{a}≈{b}")

    # (c) bright = more emphatic.
    bright: dict[str, RGB] = {}
    for n in HUES:
        b = oklch(base[n])
        house_dl = abs(ref[n]["bright"].L - ref[n]["base"].L)
        dh = ((ref[n]["bright"].h - ref[n]["base"].h + 540) % 360) - 180
        cr = ref[n]["bright"].C / max(ref[n]["base"].C, 1e-3)
        if is_dark:
            bright[n] = rgb_from_lch(b.L + max(0.06, house_dl), b.C * cr, b.h + dh)
        else:
            bright[n] = rgb_from_lch(
                b.L - max(0.05, 0.6 * house_dl),
                b.C * max(1.2, cr),
                b.h + dh,
            )

    delta = max((abs(v) for v in shift.values()), default=0.0)
    return {
        "base": base,
        "bright": bright,
        "snapped": list(snapped.keys()),
        "delta": delta,
        "unmet": unmet,
    }


def _vocabulary(ch: dict, base: dict, bright: dict, is_dark: bool) -> dict:
    surf = [ch["canvas"], ch["panel"]]

    def on(fill):
        return ink_on(fill, ch["panel"], ch["fg"])

    # Link: fit lightness to ≥ 4.5:1 on the panel.
    q = oklch(ch["_linkRaw"])
    L = q.L
    link = ch["_linkRaw"]
    for _ in range(120):
        if contrast(link, ch["panel"]) >= 4.5:
            break
        L += 0.005 if is_dark else -0.005
        link = rgb_from_lch(L, q.C, q.h)

    # Danger: fit lightness to ≥ 3.0:1 against canvas and panel.
    dq = oklch(ch["_dangerRaw"] or base["red"])
    dL = dq.L
    danger = ch["_dangerRaw"] or base["red"]
    for _ in range(120):
        if min_contrast(danger, surf) >= 3.0:
            break
        dL += 0.005 if is_dark else -0.005
        danger = rgb_from_lch(dL, dq.C, dq.h)

    lecdem_bg = _mix(ch["panel"], base["violet"], 0.18 if is_dark else 0.12)
    target = _mix(ch["panel"], base["violet"], 0.15)
    t = 0.25
    lecdem_text = _mix(ch["fg"], bright["violet"], t)
    while contrast(lecdem_text, target) < 4.5 and t > 0:
        t -= 0.05
        lecdem_text = _mix(ch["fg"], bright["violet"], t)

    return {
        "accent": base["yellow"],
        "accentSelect": bright["yellow"],
        "accentSub": base["aqua"],
        "raga": bright["blue"],
        "warn": base["orange"],
        "link": link,
        "danger": danger,
        "era": {
            "trinity": base["yellow"],
            "bridge": base["orange"],
            "golden_age": base["blue"],
            "disseminator": base["aqua"],
            "living_pillars": base["purple"],
            "contemporary": base["green"],
        },
        "swara": {
            "R1": base["red"], "R2": base["orange"], "R3": bright["orange"],
            "G1": base["green"], "G2": bright["green"], "G3": bright["yellow"],
            "M1": base["yellow"], "M2": base["aqua"],
            "D1": bright["aqua"], "D2": base["blue"], "D3": bright["blue"],
            "N1": base["purple"], "N2": bright["purple"], "N3": ch["fgDim"],
        },
        "lecdem": base["violet"],
        "lecdemBg": lecdem_bg,
        "lecdemText": lecdem_text,
        "lecdemGlyph": bright["violet"],
        "lecdemHoverBg": _mix(
            ch["panel"], base["violet"], 0.28 if is_dark else 0.20
        ),
        "herBg": base["slate"],
        "herAccent": bright["slate"],
        "herText": on(base["slate"]),
        "onSelect": on(bright["yellow"]),
        "onComp": on(base["yellow"]),
        "onRaga": on(bright["blue"]),
        "onDanger": on(danger),
        "nodeBorder": _mix(ch["canvas"], ch["canvasFg"], 0.55),
        "edge": _mix(ch["canvas"], ch["canvasFg"], 0.28),
    }


# ── Compiled palette ──────────────────────────────────────────────────────────


@dataclass
class CompiledPalette:
    id: str
    name: str
    source: str
    description: str
    is_dark: bool
    offered: bool
    chrome: dict[str, RGB] = field(repr=False)
    vocab: dict = field(repr=False)
    ramp: dict = field(repr=False)
    snapped: list[str] = field(default_factory=list)
    delta: float = 0.0
    unmet: list[str] = field(default_factory=list)
    split: bool = False

    def hex_map(self) -> dict:
        """Expose the palette as plain hex dicts for JSON injection."""
        ch = {k: _hex(v) for k, v in self.chrome.items() if not k.startswith("_")}
        v = {}
        for k, val in self.vocab.items():
            if isinstance(val, dict):
                v[k] = {kk: _hex(vv) for kk, vv in val.items()}
            else:
                v[k] = _hex(val)
        ramp = {
            side: {h: _hex(self.ramp[side][h]) for h in HUES}
            for side in ("base", "bright")
        }
        return {
            "id": self.id,
            "name": self.name,
            "source": self.source,
            "description": self.description,
            "isDark": self.is_dark,
            "offered": self.offered,
            "chrome": ch,
            "vocab": v,
            "ramp": ramp,
        }


def _compile_house() -> CompiledPalette:
    ch = _chrome_house()
    base = {n: _opaque(HOUSE_RAMP[n][0]) for n in HUES}
    bright = {n: _opaque(HOUSE_RAMP[n][1]) for n in HUES}
    v = _vocabulary(ch, base, bright, True)
    # House keeps its literal look (hand-tuned Gruvbox Hard values).
    v["link"] = _opaque("#458588")
    v["danger"] = _opaque("#cc241d")
    v["lecdemBg"] = _opaque("#2a2233")
    v["lecdemText"] = _opaque("#e8def3")
    v["lecdemHoverBg"] = _opaque("#352a40")
    v["herText"] = _opaque("#ffffff")
    v["nodeBorder"] = _opaque("#a89984")
    v["edge"] = _opaque("#504945")
    v["onSelect"] = _opaque("#1d2021")
    v["onComp"] = _opaque("#1d2021")
    v["onRaga"] = _opaque("#1d2021")
    v["onDanger"] = _opaque("#ffffff")
    return CompiledPalette(
        id="house",
        name="Gruvbox Hard",
        source="Bani Flow",
        description="House palette (current default)",
        is_dark=True,
        offered=True,
        chrome=ch,
        vocab=v,
        ramp={"base": base, "bright": bright},
    )


def _compile_tw(pid: str, palette: dict) -> CompiledPalette:
    ch = _chrome_from_tw(pid, palette)
    is_dark = ch["_isDark"]
    split = abs(oklch(ch["canvas"]).L - oklch(ch["panel"]).L) > 0.35
    ramp = _fit_ramp([ch["canvas"], ch["panel"]], _harvest(pid, palette, ch["panel"]), is_dark)
    v = _vocabulary(ch, ramp["base"], ramp["bright"], is_dark)
    return CompiledPalette(
        id=pid,
        name=palette.get("name", pid),
        source="TiddlyWiki",
        description=palette.get("description", ""),
        is_dark=is_dark,
        offered=pid not in EXCLUDED,
        chrome=ch,
        vocab=v,
        ramp=ramp,
        snapped=ramp["snapped"],
        delta=ramp["delta"],
        unmet=ramp["unmet"],
        split=split,
    )


@lru_cache(maxsize=1)
def compile_all() -> tuple[CompiledPalette, ...]:
    """House palette first, then every TW palette (offered flag marks curation)."""
    data = load_palettes()
    out = [_compile_house()]
    for pid in sorted(data["palettes"]):
        out.append(_compile_tw(pid, data["palettes"][pid]))
    return tuple(out)


def offered_palettes() -> list[CompiledPalette]:
    return [p for p in compile_all() if p.offered]


# ── Audit (D6 render gate) ────────────────────────────────────────────────────


@dataclass
class Finding:
    palette: str
    check: str
    value: float
    threshold: float
    ok: bool

    def __str__(self) -> str:
        return (
            f"{self.palette}: {self.check} {self.value:.2f} "
            f"{'<' if not self.ok else '≥'} {self.threshold:.2f}"
        )


def audit(compiled: CompiledPalette) -> list[Finding]:
    ch, v = compiled.chrome, compiled.vocab
    surf = [ch["canvas"], ch["panel"]]
    findings: list[Finding] = []

    def check(name, value, threshold):
        findings.append(Finding(compiled.id, name, value, threshold, value >= threshold))

    check("ink/panel", contrast(ch["fg"], ch["panel"]), 4.5)
    check("ink/canvas", contrast(ch["canvasFg"], ch["canvas"]), 4.5)
    check("muted/panel", contrast(ch["fgMuted"], ch["panel"]), 3.0)

    vocab = list(v["era"].values()) + [
        v["accent"], v["accentSelect"], v["accentSub"], v["raga"],
        v["lecdem"], v["herBg"], v["warn"], v["danger"],
    ]
    check("vocab min", min(min_contrast(c, surf) for c in vocab), 3.0)

    eras = list(v["era"].values())
    min_era = min(
        dE(eras[i], eras[j]) for i in range(len(eras)) for j in range(i + 1, len(eras))
    )
    check("era ΔE", min_era, 0.06)

    pairs = (
        ("comp↔raga", v["accent"], v["raga"]),
        ("comp↔golden", v["accent"], v["era"]["golden_age"]),
        ("raga↔golden", v["raga"], v["era"]["golden_age"]),
    )
    for name, a, b in pairs:
        check(name, dE(a, b), 0.06)

    return findings


def audit_all(offered_only: bool = True) -> list[Finding]:
    palettes = offered_palettes() if offered_only else list(compile_all())
    out: list[Finding] = []
    for p in palettes:
        out.extend(audit(p))
    return out


# ── CSS + JS emission (D6) ────────────────────────────────────────────────────


def _var_map(compiled: CompiledPalette) -> dict[str, str]:
    ch, v = compiled.chrome, compiled.vocab
    m = {
        "--bg-deep": _hex(ch["canvas"]),
        "--bg": _hex(ch["bg"]),
        "--bg-panel": _hex(ch["panel"]),
        "--bg-input": _hex(ch["input"]),
        "--bg-hover": _hex(ch["hover"]),
        "--bg-active": _hex(ch["active"]),
        "--fg": _hex(ch["fg"]),
        "--fg-sub": _hex(ch["fgSub"]),
        "--fg-dim": _hex(ch["fgDim"]),
        "--fg-muted": _hex(ch["fgMuted"]),
        "--canvas-fg": _hex(ch["canvasFg"]),
        "--canvas-fg-dim": _hex(_mix(ch["canvasFg"], ch["canvas"], 0.25)),
        "--canvas-fg-muted": _hex(_mix(ch["canvasFg"], ch["canvas"], 0.42)),
        "--border": _hex(ch["border"]),
        "--border-strong": _hex(ch["borderStrong"]),
        "--border-muted": _hex(ch["borderMuted"]),
        "--border-faint": _hex(ch["borderFaint"]),
        "--accent": _hex(v["accent"]),
        "--accent-sub": _hex(v["accentSub"]),
        "--accent-link": _hex(v["link"]),
        "--accent-warn": _hex(v["warn"]),
        "--accent-danger": _hex(v["danger"]),
        "--accent-select": _hex(v["accentSelect"]),
        "--accent-match": _hex(v["raga"]),
        "--on-select": _hex(v["onSelect"]),
        "--on-comp": _hex(v["onComp"]),
        "--on-raga": _hex(v["onRaga"]),
        "--on-danger": _hex(v["onDanger"]),
        "--her-chip-bg": _hex(v["herBg"]),
        "--her-chip-accent": _hex(v["herAccent"]),
        "--her-chip-text": _hex(v["herText"]),
        "--lecdem-bg": _hex(v["lecdemBg"]),
        "--lecdem-border": _hex(v["lecdem"]),
        "--lecdem-text": _hex(v["lecdemText"]),
        "--lecdem-glyph": _hex(v["lecdemGlyph"]),
        "--lecdem-hover-bg": _hex(v["lecdemHoverBg"]),
        "--chip-meta-bg": _hex(ch["chipMetaBg"]),
        "--chip-meta-fg": _hex(ch["chipMetaFg"]),
        "--chip-meta-border": _hex(ch["chipMetaBorder"]),
        "--search-bg": _hex(ch["searchBg"]),
        "--search-border": _hex(ch["borderStrong"]),
        "--search-ring": f"color-mix(in srgb, {_hex(v['accent'])} 20%, transparent)",
        "--node-default": _hex(v["nodeBorder"]),
        "--node-has-tracks": _hex(v["accentSub"]),
        "--node-hovered": _hex(v["accent"]),
        "--node-selected": _hex(ch["fg"]),
        "--node-bani-match": _hex(v["raga"]),
        "--edge-line": _hex(v["edge"]),
        "--edge-arrow": _hex(ch["borderStrong"]),
    }
    for era, col in v["era"].items():
        m[f"--era-{era}"] = _hex(col)
    for key, col in v["swara"].items():
        m[f"--swara-{key}"] = _hex(col)
    return m


def css_block(css_vars: dict[str, str], selector: str) -> str:
    body = "\n".join(f"  {k}: {v};" for k, v in css_vars.items())
    return f"{selector} {{\n{body}\n}}"


def palette_css() -> str:
    """Emit the house :root palette and one selector block per offered palette."""
    offered = offered_palettes()
    house = offered[0]
    parts = [
        "/* ADR-216: palette blocks compiled by carnatic/render/palettes.py */",
        css_block(_var_map(house), ":root"),
    ]
    for p in offered:
        parts.append(css_block(_var_map(p), f':root[data-palette="{p.id}"]'))
    return "\n".join(parts)


def palettes_json() -> str:
    """JSON payload injected into theme.js: all offered palettes by id."""
    payload = {
        "default": "house",
        "palettes": {p.id: p.hex_map() for p in offered_palettes()},
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def head_bootstrap_js() -> str:
    """Inline <head> script: restore the saved palette before first paint."""
    ids = [p.id for p in offered_palettes()]
    check = ",".join(json.dumps(i) for i in ids)
    return (
        "(function(){try{var p=localStorage.getItem('bani.palette');"
        f"if(p&&[{check}].indexOf(p)!==-1)document.documentElement.dataset.palette=p;"
        "}catch(e){}})();"
    )


def validate_palettes() -> list[str]:
    """Return human-readable findings for every offered palette gate failure.

    The house palette is the reference and is measured, not fitted: its lecdem
    violet sits at 2.74:1 (ADR-216 Context) and is reported, not gated.
    """
    errors: list[str] = []
    for p in offered_palettes():
        for f in audit(p):
            if f.ok:
                continue
            if p.id == "house" and f.check == "vocab min":
                continue  # known shortfall; ADR-216 leaves the house palette as-is
            errors.append(f"Palette {p.id}: {f}")
        if p.unmet:
            errors.append(f"Palette {p.id}: ramp could not satisfy every hue ({p.unmet})")
    return errors
