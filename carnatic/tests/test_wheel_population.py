"""Population sketch A: mela-slot levels and exact hover breakdown.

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


def test_fill_reuses_slot_geometry_and_theme_without_stealing_pointer_events():
    src = WHEEL.read_text(encoding="utf-8")
    assert "class: 'mela-population-fill'" in src
    assert "d: sectorPath(cx, cy, populationInner, populationOuter, startDeg, endDeg)" in src
    assert "fill: THEME.fg, opacity: 0.82, 'pointer-events': 'none'" in src
    assert "_melaPopulationFraction(population.total, maxMelaPopulation)" in src
    assert "'data-mela': population.total" not in src, (
        "the fill must not enter the existing mela selection/light-up selector"
    )


def test_numbers_keep_a_dark_halo_over_the_cream_fill():
    src = WHEEL.read_text(encoding="utf-8")
    assert "stroke: THEME.bgDeep" in src
    assert "'paint-order': 'stroke'" in src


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
