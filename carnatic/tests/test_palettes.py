"""test_palettes.py — ADR-216 palette compiler, audit, and render-gate guards."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from carnatic.render import palettes as P
from carnatic.render import theme as T

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMPLATES = PROJECT_ROOT / "carnatic" / "render" / "templates"
GRAPH_HTML = PROJECT_ROOT / "carnatic" / "graph.html"


# ── resolve / colour parsing ──────────────────────────────────────────────────


def test_resolve_macro_chain():
    # ContrastDark blockquote-bar → <<colour muted-foreground>> → <<colour foreground>> → #ffffff
    assert P.resolve("ContrastDark", "blockquote-bar").lower() == "#ffffff"


def test_resolve_vanilla_fallback():
    # Blanca does not set diff-delete-background; Vanilla does.
    assert P.resolve("Blanca", "diff-delete-background").lower() == "#ffc9c9"


def test_resolve_unknown_key_returns_none():
    assert P.resolve("Blanca", "definitely-not-a-tw-key") is None


def test_parse_css_rgba_transparent_and_3_digit_hex():
    rgba = P.parse_css("rgba(10, 20, 30, 0.5)")
    assert rgba is not None and rgba.a == pytest.approx(0.5)
    assert (rgba.r, rgba.g, rgba.b) == pytest.approx((10 / 255, 20 / 255, 30 / 255))
    assert P.parse_css("transparent") is None
    assert P.parse_css("inherit") is None
    short = P.parse_css("#abc")
    assert short is not None
    assert P._hex(short) == "#aabbcc"


# ── Curation and audit ────────────────────────────────────────────────────────


def test_offered_palettes_are_house_plus_18():
    offered = P.offered_palettes()
    assert len(offered) == 19
    assert offered[0].id == "house"
    ids = {p.id for p in offered}
    assert "DarkPhotos" not in ids and "Muted" not in ids
    assert {"GruvboxDark", "SolarizedLight", "Nord", "Vanilla"} <= ids


@pytest.mark.parametrize("palette", [p for p in P.offered_palettes() if p.id != "house"], ids=lambda p: p.id)
def test_offered_tw_palettes_pass_audit(palette):
    findings = P.audit(palette)
    bad = [str(f) for f in findings if not f.ok]
    assert bad == [], f"Palette {palette.id} failed audit: {bad}"
    assert palette.unmet == []


def test_house_audit_reports_known_lecdem_shortfall_without_gating():
    house = P.compile_all()[0]
    findings = P.audit(house)
    vocab_min = [f for f in findings if f.check == "vocab min"][0]
    assert not vocab_min.ok  # known 2.74:1 lecdem violet on the house panel
    assert vocab_min.value < 3.0
    # Everything else on the house palette passes.
    assert all(f.ok for f in findings if f.check != "vocab min")
    # The gate itself does not fail on the documented house exception.
    assert P.validate_palettes() == []


@pytest.mark.parametrize("pid", ["DarkPhotos", "Muted"])
def test_excluded_palettes_fail_audit(pid):
    compiled = next(p for p in P.compile_all() if p.id == pid)
    assert compiled.offered is False
    findings = P.audit(compiled)
    assert any(not f.ok for f in findings), f"{pid} should fail the vocabulary audit"


def test_compile_all_order_and_count():
    allp = P.compile_all()
    assert len(allp) == 21  # house + 20 TiddlyWiki palettes
    assert allp[0].id == "house"
    assert all(p.source == "Bani Flow" for p in allp[:1])
    assert {p.id for p in allp[1:]} == set(P.load_palettes()["palettes"])


# ── House regression parity ───────────────────────────────────────────────────


HOUSE_PAIRS = {
    "bgDeep": ("chrome", "canvas"),
    "bg": ("chrome", "bg"),
    "bgPanel": ("chrome", "panel"),
    "bgInput": ("chrome", "input"),
    "bgHover": ("chrome", "hover"),
    "bgActive": ("chrome", "active"),
    "fg": ("chrome", "fg"),
    "fgSub": ("chrome", "fgSub"),
    "fgDim": ("chrome", "fgDim"),
    "fgMuted": ("chrome", "fgMuted"),
    "canvasFg": ("chrome", "canvasFg"),
    "border": ("chrome", "border"),
    "borderStrong": ("chrome", "borderStrong"),
    "borderMuted": ("chrome", "borderMuted"),
    "borderFaint": ("chrome", "borderFaint"),
    "accent": ("vocab", "accent"),
    "accentSub": ("vocab", "accentSub"),
    "accentLink": ("vocab", "link"),
    "accentWarn": ("vocab", "warn"),
    "accentDanger": ("vocab", "danger"),
    "accentSelect": ("vocab", "accentSelect"),
    "accentMatch": ("vocab", "raga"),
    "nodeDefault": ("vocab", "nodeBorder"),
    "nodeHasTracks": ("vocab", "accentSub"),
    "nodeHovered": ("vocab", "accent"),
    "nodeBaniMatch": ("vocab", "raga"),
    "edgeLine": ("vocab", "edge"),
    "edgeArrow": ("chrome", "borderStrong"),
    "edgeHighlight": ("vocab", "accent"),
    "labelColor": ("chrome", "canvasFg"),
    "labelOutline": ("chrome", "canvas"),
    "chipMetaBg": ("chrome", "chipMetaBg"),
    "chipMetaFg": ("chrome", "chipMetaFg"),
    "chipMetaBorder": ("chrome", "chipMetaBorder"),
    "searchFieldBg": ("chrome", "searchBg"),
    "searchFieldBorder": ("chrome", "borderStrong"),
    "lecdem": ("vocab", "lecdem"),
    "lecdemBg": ("vocab", "lecdemBg"),
    "lecdemText": ("vocab", "lecdemText"),
    "lecdemGlyph": ("vocab", "lecdemGlyph"),
    "lecdemHoverBg": ("vocab", "lecdemHoverBg"),
    "herBg": ("vocab", "herBg"),
    "herAccent": ("vocab", "herAccent"),
    "herText": ("vocab", "herText"),
    "onSelect": ("vocab", "onSelect"),
    "onComp": ("vocab", "onComp"),
    "onRaga": ("vocab", "onRaga"),
    "onDanger": ("vocab", "onDanger"),
}


def test_house_compiled_palette_matches_theme_tokens():
    house = P.compile_all()[0]
    for token_key, (group, key) in HOUSE_PAIRS.items():
        expected = T.TOKENS[token_key].lower()
        actual = (
            P._hex(house.chrome[key])
            if group == "chrome"
            else P._hex(house.vocab[key])
        )
        assert actual == expected, f"house {token_key}: {actual} != {expected}"

    assert {e: P._hex(c) for e, c in house.vocab["era"].items()} == {
        e: c.lower() for e, c in T.ERA_COLORS.items()
    }
    assert {k: P._hex(c) for k, c in house.vocab["swara"].items()} == {
        k: c.lower() for k, c in T.SWARA_COLORS.items()
    }
    expected_ring = f"color-mix(in srgb, {T.TOKENS['accent']} 20%, transparent)"
    assert expected_ring == T.TOKENS["searchFieldRing"]


# ── Literal guard (colour literals must stay tokenised) ───────────────────────

_HEX_RE = re.compile(r"(?<!&)#[0-9a-fA-F]{6}\b")
_RGBA_RE = re.compile(r"rgba?\(\s*\d")
_BLACK_SHADOW_RE = re.compile(r"rgba?\(\s*0\s*,\s*0\s*,\s*0")


def _strip_root_blocks(text: str) -> str:
    return re.sub(r":root\s*\{[^}]*\}", "", text)


def test_no_colour_literals_outside_root_in_templates():
    offenders = []
    for path in sorted(TEMPLATES.iterdir()):
        if path.suffix not in (".html", ".js"):
            continue
        text = path.read_text(encoding="utf-8")
        if path.name == "base.html":
            text = _strip_root_blocks(text)
        for lineno, line in enumerate(text.splitlines(), 1):
            for m in _HEX_RE.finditer(line):
                offenders.append(f"{path.name}:{lineno}: {m.group(0)}")
            for m in _RGBA_RE.finditer(line):
                snippet = line[m.start():m.start() + 24]
                if not _BLACK_SHADOW_RE.match(snippet):
                    offenders.append(f"{path.name}:{lineno}: {snippet.strip()}")
    assert offenders == [], "Colour literals outside :root/theme.py:\n" + "\n".join(offenders)


# ── Render integration ────────────────────────────────────────────────────────


def test_render_contains_19_palette_blocks_and_head_bootstrap_before_style():
    assert GRAPH_HTML.exists(), "run bani-render before the test suite"
    html = GRAPH_HTML.read_text(encoding="utf-8")
    blocks = re.findall(r':root\[data-palette="([^"]+)"\]', html)
    assert len(blocks) == 19
    assert "house" in blocks
    assert "DarkPhotos" not in blocks and "Muted" not in blocks

    first_style = html.index("<style>")
    bootstrap = html.index("localStorage.getItem('bani.palette')")
    assert bootstrap < first_style
    assert "const PALETTES" in html
    assert "THEME.applyPalette" in html or "applyPalette" in html
