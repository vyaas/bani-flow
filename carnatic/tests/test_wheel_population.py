"""Population sketch D (mala): bead orbits and exact hover breakdown.

The node scenarios exercise the shipped JavaScript roll-up and scale helpers;
the source guards keep those helpers connected to the actual SVG and tooltip.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
WHEEL = PROJECT_ROOT / "carnatic" / "render" / "templates" / "raga_wheel.js"
RUNNER = PROJECT_ROOT / "carnatic" / "tests" / "js" / "wheel_population_behaviour.js"
NODE = shutil.which("node")

SCENARIOS = [
    "rolls-janya-content-into-parent-mela",
    "deduplicates-lecdems-within-but-not-across-melas",
    "log-scale-has-empty-zero-visible-tail-and-full-maximum",
    "mala-orbit-maxima-use-per-kind-maximum",
    "mala-bead-radius-scales-log-and-keeps-hollow-empty",
    "mala-orbit-radii-fit-inside-window",
    "mela-chip-band-scales-inner-wheel-on-phones-only",
]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_population_scenario(scenario: str) -> None:
    proc = subprocess.run(
        [NODE, str(RUNNER), scenario],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, (
        f"wheel population scenario '{scenario}' failed:\n{proc.stdout}{proc.stderr}"
    )


def test_mala_layer_strings_bead_orbits_without_stealing_pointer_events():
    src = WHEEL.read_text(encoding="utf-8")
    assert "class: 'mela-population-fill'" not in src, (
        "the old cream slot histogram is retired — it fought the radio boundary"
    )
    assert "id: 'mela-mala'" in src
    assert "class: 'mala-strand'" in src
    assert "class: 'mala-bead'" in src
    assert "_renderMalaLayer(vp, cx, cy, minDim, melaCirleGroups, populationByMela)" in src
    assert "_malaOrbitRadii(minDim)" in src
    assert "_malaOrbitMaxima(populationByMela)" in src
    assert "_malaBeadRadius(count, maxima[kind], minDim)" in src
    assert "data-mala-mela" in src
    assert "'pointer-events': 'none'" in src
    assert "janyas: THEME.accentMatch" in src
    assert "compositions: THEME.accent" in src
    assert "recordings: THEME.swara.D1" in src
    assert "getPropertyValue('--lecdem-glyph')" in src


def test_numbers_keep_a_dark_halo():
    src = WHEEL.read_text(encoding="utf-8")
    assert "stroke: THEME.bgDeep" in src
    assert "'paint-order': 'stroke'" in src


def test_mala_fades_with_selection_and_light_up():
    src = WHEEL.read_text(encoding="utf-8")
    assert "function _applyMalaFocus" in src
    assert "_applyMalaFocus(svg, new Set([String(M)]))" in src
    assert "_applyMalaFocus(svg, litSet)" in src
    assert "_applyMalaFocus(svg, null)" in src


def test_hover_reports_total_and_all_four_population_categories():
    src = WHEEL.read_text(encoding="utf-8")
    for fragment in (
        "population.total + ' library items'",
        "population.janyas + ' janya raga'",
        "population.compositions + ' composition'",
        "population.recordings + ' recording'",
        "population.lecdems + ' lecdem'",
    ):
        assert fragment in src, f"mela tooltip is missing {fragment}"


def test_population_is_cached_with_the_existing_wheel_data():
    src = WHEEL.read_text(encoding="utf-8")
    assert "const populationByMela = _buildMelaPopulation(" in src
    assert "_wdpData = { janyasByMela, compsByRaga, melaByNum, populationByMela };" in src
