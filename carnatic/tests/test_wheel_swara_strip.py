"""
test_wheel_swara_strip.py — WDP header arohana-strip guard.

The raga panel (``#wheel-detail-panel``) header fills its top grid row with the
selected melakarta's arohana as wheel-facet buttons: |S|R2G2|M1|P|D2N2|. The
groupings mirror the wheel's own decode rings (ri-ga pair, madhyama, da-ni pair)
and the active buttons perform the same action as clicking that ring facet on the
wheel. Cell hues come from ``THEME.swara``; achala S and P take the neutral
chrome token and are inert (no ring facet). Ring navigation lives in the global
#wheel-nav-frame dock.

Failure here means the strip drifted: it stopped deriving its swaras from the
mela tuple, stopped wearing the wheel's colours, stopped mirroring the wheel's
facet click actions, or moved out of the header's top row. Update raga_wheel.js /
base.html (and UIMAP.md §4) in the same commit.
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


def test_strip_groups_swaras_like_the_wheel_rings():
    body = _fn(_wheel_src(), "_melaArohana")
    # The wheel's own pair table resolves the grouped R-G and D-N facets.
    assert "_PAIRS.findIndex" in body
    assert "kind: 'riga'" in body and "kind: 'dani'" in body
    assert "kind: 'madhyama'" in body
    assert body.count("kind: 'achala'") == 2, "S and P are the two achala cells"
    # Fill opacity mirrors the wheel's own ring bands, not a flat tint.
    assert "RIGA_OP = 0.62" in body and "DANI_OP = 0.50" in body
    assert "t.madhyama === 1 ? 0.80 : 0.40" in body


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
    assert "wdp-swara-part" in build, "grouped pair cells need split-colour parts"
    assert "wdp-swara-facet" in build and "wdp-swara-achala" in build
    assert "wdp-swaras" in _wheel_src() and "wdp-swaras" in BASE.read_text(encoding="utf-8")


def test_strip_buttons_repeat_the_wheel_facet_actions():
    src = _wheel_src()
    build = _fn(src, "_buildWdpSwaras")
    assert "document.createElement('button')" in build, "strip cells are real buttons"
    assert "box.type = 'button'" in build
    assert "box.disabled = true" in build, "achala S/P have no ring facet and must be inert"
    assert "_applyWdpSwaraFacet(c, melaNum)" in build
    act = _fn(src, "_applyWdpSwaraFacet")
    assert "_closeWheelDetailPanel()" in act
    assert "_litMelaId = null" in act
    for kind in ("riga", "dani", "madhyama"):
        assert f"cell.kind === '{kind}'" in act
        assert f"window.melasForFacet('{kind}'" in act
        assert f"applyBaniFilter('{kind}'" in act
        assert f"Radio.onWheelFacet('{kind}'" in act


def test_strip_buttons_zoom_into_the_highlighted_selection():
    """A strip press must zoom the wheel onto the lit facet sector, not only
    light it up, so the highlight change is unmistakable."""
    src = _wheel_src()
    build = _fn(src, "_buildWdpSwaras")
    assert "_applyWdpSwaraFacet(c, melaNum)" in build, "click must pass the source mela"
    act = _fn(src, "_applyWdpSwaraFacet")
    assert "_zoomWheelToFacet(cell.kind" in act, (
        "the strip facet action must animate the wheel zoom onto its selection"
    )
    region = _fn(src, "_facetZoomRegion")
    for kind in ("madhyama", "riga", "dani"):
        assert f"kind === '{kind}'" in region
    # Geometry comes from the wheel's own stored radii, not hardcoded pixels.
    assert "g.rMela" in region
    assert "_melaToTuple(melaNum)" in region, "riga zoom anchors on the mela's cakra"
    # Paired facets must frame every lit instance, not just one local slice.
    assert "t.cakra + 6 : t.cakra - 6" in region, (
        "R/G pair zoom must frame both opposite cakra wedges (both hemispheres)"
    )
    assert "window.melasForFacet('dani', val)" in region, (
        "da-ni zoom must frame all twelve lit 5° spokes"
    )
    zoom = _fn(src, "_zoomWheelToFacet")
    assert "_sectorBounds" in zoom
    assert "regions.forEach" in zoom, "the fit must use the union of all lit sectors"
    assert "RagaWheel._clampScale(" in zoom
    assert "RagaWheel._state" in zoom
    assert "RagaWheel._applyTransform()" in zoom
    assert "prefers-reduced-motion: reduce" in zoom
    assert "_animRafId" in zoom, "zoom must reuse the shared animation slot"
    # Native radii recorded each draw so the zoom regions scale with the wheel.
    assert "RagaWheel._geometry.rMadhyama = R_MADHYAMA" in src
    assert "RagaWheel._geometry.rCakra    = R_CAKRA" in src
    assert "RagaWheel._geometry.rRiga     = R_RIGA" in src


def test_strip_sits_in_the_header_top_row():
    html = BASE.read_text(encoding="utf-8")
    assert "#wheel-detail-panel .wdp-swaras" in html
    assert "grid-column: 1; grid-row: 1;" in html, (
        "the strip must fill the header's full-width top row"
    )
    assert ".wdp-swara {" in html
    assert ".wdp-swara-facet {" in html and ".wdp-swara-achala {" in html
    assert ".wdp-swara-part {" in html


def test_strip_keeps_cream_glyphs_with_the_wheel_label_halo():
    """The strip mirrors the wheel's swara fills and label treatment.

    Parts use the wheel's solid swara fill at the ring's band opacity; the
    glyph stays cream THEME.fg and gains the bgDeep halo the wheel labels use
    to stay legible over every fill.
    """
    build = _fn(_wheel_src(), "_buildWdpSwaras")
    assert "box.style.color" not in build, "glyph colour must come from the CSS cream token"
    assert "span.style.background = THEME.hexToRgba(col, part.opacity)" in build
    assert "boxShadow" not in build, "no extra bottom bar — match the wheel's solid fills"
    html = BASE.read_text(encoding="utf-8")
    swara_rule = html[html.index(".wdp-swara {"):]
    swara_rule = swara_rule[:swara_rule.index("}")]
    assert "color: var(--fg);" in swara_rule
    assert "font-weight: 700;" in swara_rule
    part_rule = html[html.index(".wdp-swara-part {"):]
    part_rule = part_rule[:part_rule.index("}")]
    # Crisp 1px bgDeep outline (all 8 directions), not a soft blur-only halo.
    assert "text-shadow:" in part_rule and "var(--bg-deep)" in part_rule
    assert "1px 0 0 var(--bg-deep)" in part_rule
    assert "border-left: 1px solid var(--bg-deep);" in html


def test_inner_ring_fonts_scale_with_the_resized_decoding_rings():
    """The mala pivot shrank the decoding rings to ~0.61x; the labels must
    scale with them so cakra names like Brahma stay inside their wedge, while
    keeping phone floors high enough for the swara labels to stay legible."""
    src = _wheel_src()
    assert "const madFontSize = Math.max(7, minDim * 0.011) * wheelScale;" in src
    assert "'font-size': Math.max(5.5, minDim * 0.0104) * wheelScale + 'px'" in src
    assert "const rigaFontSize = Math.max(7, minDim * 0.0122) * wheelScale;" in src
    assert "const daniFontSize = Math.max(6, minDim * 0.0092) * wheelScale;" in src
    # Mela numbers sit a rank below the swara labels, not above them.
    assert "const numFontSize = Math.max(5.5, minDim * 0.0105) * wheelScale;" in src


def test_dani_labels_are_never_hidden_on_narrow_viewports():
    src = _wheel_src()
    assert "if (arcLen >= 7)" not in src, (
        "da-ni labels must always render; phones under ~390px were dropping them"
    )
    assert "dlbl.textContent = midDeg <= 180 ? _DANI_LABELS[daniIdx]" in src


def test_mobile_touch_floor_excludes_the_dense_arohana_strip():
    html = BASE.read_text(encoding="utf-8")
    assert ":not(.wdp-swara)" in html, (
        "the 44px mobile button floor must not stretch the 26px arohana strip "
        "onto the mela chip"
    )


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
