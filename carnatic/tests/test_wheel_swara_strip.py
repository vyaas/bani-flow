"""
test_wheel_swara_strip.py — WDP header arohana-strip guard.

The raga panel (``#wheel-detail-panel``) header fills its top grid row with the
selected melakarta's arohana: S R G M P D N, one coloured cell per swara. The
cell hue comes from ``THEME.swara`` (the wheel's own decode palette) so the strip
legends the lit rings; the achala S and P take the neutral chrome token. Ring navigation now lives in the global #wheel-nav-frame dock.

Failure here means the strip drifted: it stopped deriving its swaras from the
mela tuple, stopped wearing the wheel's colours, or moved out of the header's
top row. Update raga_wheel.js / base.html (and UIMAP.md §4) in the same commit.
"""
from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).parent.parent.parent / "carnatic" / "render" / "templates"
BASE = TEMPLATES / "base.html"
WHEEL = TEMPLATES / "raga_wheel.js"


def _wheel_src() -> str:
    return WHEEL.read_text(encoding="utf-8")


def _fn(src: str, name: str) -> str:
    """Return the source of a top-level ``function name`` up to the next one."""
    marker = f"function {name}("
    a = src.index(marker)
    b = src.find("\nfunction ", a + 1)
    if b == -1:
        b = len(src)
    return src[a:b]


def test_raga_panel_header_carries_the_arohana_strip():
    body = _fn(_wheel_src(), "_openWheelDetailPanel")
    assert "_buildWdpSwaras(raga.melakarta)" in body, (
        "the melakarta header must render the arohana strip"
    )
    # Guarded so a janya raga (no melakarta) never draws a stale strip.
    assert "if (raga.melakarta)" in body


def test_strip_derives_swaras_from_the_mela_tuple():
    body = _fn(_wheel_src(), "_melaArohana")
    assert "_melaToTuple(melaNum)" in body, (
        "swaras must come from the ADR-124 mela tuple, never a hand-written table"
    )
    # The full melakarta arohana — S, R, G, M, P, D, N.
    for swara in ("'S'", "'R'", "'G'", "'M'", "'P'", "'D'", "'N'"):
        assert swara in body, f"the arohana is missing its {swara} cell"


def test_strip_wears_the_wheel_decode_palette():
    src = _wheel_src()
    body = _fn(src, "_melaArohana")
    for family in ("R", "G", "M", "D", "N"):
        assert f"THEME.swara['{family}'" in body, (
            f"{family} cells must wear the wheel's own decode colour"
        )
    # The achala S / P take the neutral chrome token (no family colour).
    build = _fn(src, "_buildWdpSwaras")
    assert "THEME.fgMuted" in build
    # Colours are never hardcoded in the strip.
    assert "#" not in body.replace("\\u2014", ""), "no literal hex in the strip builder"


def test_strip_builds_the_documented_dom_hooks():
    build = _fn(_wheel_src(), "_buildWdpSwaras")
    assert "wdp-swaras" in build, "the strip needs its container class for styling"
    assert "wdp-swara" in build, "each swara cell needs its class"
    assert "wdp-swaras" in _wheel_src() and "wdp-swaras" in BASE.read_text(encoding="utf-8")


def test_strip_sits_in_the_header_top_row():
    html = BASE.read_text(encoding="utf-8")
    assert "#wheel-detail-panel .wdp-swaras" in html
    assert "grid-column: 1; grid-row: 1;" in html, (
        "the strip must fill the header's full-width top row"
    )
    assert ".wdp-swara {" in html


def test_strip_keeps_cream_glyphs_and_swara_hue_on_the_cell():
    """The strip's hue rides the border/tint, never the text colour.

    Colouring the glyph with the raw swara fill dropped contrast to 2.75:1 on
    R1 and ~3.3:1 on D2/N1 over the dark panel; cream THEME.fg clears 7:1
    against the 24% tint for every fill.
    """
    build = _fn(_wheel_src(), "_buildWdpSwaras")
    assert "box.style.color" not in build, "glyph colour must come from the CSS cream token"
    assert "box.style.borderColor = col" in build
    assert "THEME.hexToRgba(col, 0.24)" in build
    html = BASE.read_text(encoding="utf-8")
    swara_rule = html[html.index(".wdp-swara {"):]
    swara_rule = swara_rule[:swara_rule.index("}")]
    assert "color: var(--fg);" in swara_rule


def test_inner_ring_fonts_scale_with_the_resized_decoding_rings():
    """The mala pivot shrank the decoding rings to ~0.61x; the labels must
    scale with them so cakra names like Brahma stay inside their wedge."""
    src = _wheel_src()
    assert "const madFontSize = Math.max(6, minDim * 0.011);" in src
    assert "'font-size': Math.max(5, minDim * 0.0104) + 'px'" in src
    assert "const rigaFontSize = Math.max(6, minDim * 0.0122);" in src
    assert "const daniFontSize = Math.max(5, minDim * 0.0092);" in src


def test_wheel_swara_labels_are_lifted_and_haloed():
    """Option A: labels leave the dimmed band group and wear a bgDeep halo."""
    src = _wheel_src()
    assert "'data-ring': 'riga-label'" in src, "missing ri-ga sibling label group"
    assert "'data-ring': 'dani-label'" in src, "missing da-ni sibling label group"
    # Labels are appended to vp (not the band group) and carry the halo.
    assert "rigaLblG.appendChild(rlbl)" in src
    assert "vp.appendChild(rigaLblG)" in src
    assert "daniLblG.appendChild(dlbl)" in src
    assert "vp.appendChild(daniLblG)" in src
    assert "stroke: THEME.bgDeep, 'stroke-width': rigaFontSize * 0.25" in src
    assert "stroke: THEME.bgDeep, 'stroke-width': daniFontSize * 0.25" in src
    assert src.count("'paint-order': 'stroke'") >= 3
    # Light-up restores the label groups in step with their bands.
    assert "[data-ring=\"riga-label\"][data-cakra=" in src
    assert "[data-ring=\"dani-label\"][data-mela=" in src
