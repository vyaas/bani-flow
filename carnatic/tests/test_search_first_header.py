"""
test_search_first_header.py — ADR-223 header behaviour in a real browser.

Skips without Playwright + Chromium + the Cytoscape CDN (see
test_mobile_touch_targets.py, whose harness this reuses). The static contract
lives in test_grand_search_editor.py and test_mobile_surface_layout.py.
"""
from __future__ import annotations

import pytest

from .test_mobile_touch_targets import _page, browser  # noqa: F401  (fixture)

SUBJECT = "document.getElementById('bani-subject-name').innerText"


def _visit(pg, *ragas):
    for raga in ragas:
        pg.evaluate("r => triggerBaniSearch('raga', r)", raga)
        pg.wait_for_timeout(400)


@pytest.mark.parametrize("width", [390, 360])
def test_back_works_repeatedly_with_the_panel_open(browser, width):  # noqa: F811
    ctx, pg = _page(browser, width, 780)
    try:
        assert not pg.locator("#panel-back-btn").is_visible(), "no history, no strip"
        _visit(pg, "kapi", "reetigowla", "mukhari")
        assert pg.locator("#left-sidebar.drawer-open").count() == 1
        back = pg.locator("#panel-back-btn")
        assert back.inner_text() == "Reetigowla"
        back.tap()
        pg.wait_for_timeout(500)
        assert back.inner_text() == "Kapi"
        assert pg.locator("#panel-fwd-btn").inner_text() == "Mukhari"
        back.tap()   # the drawer Back opened must not cover Back
        pg.wait_for_timeout(500)
        assert "Kapi" in pg.evaluate(SUBJECT)
        assert not back.is_visible(), "nowhere further back to go"
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [390, 360])
def test_header_controls_share_one_centre_line_and_fit(browser, width):  # noqa: F811
    ctx, pg = _page(browser, width, 780)
    try:
        boxes = [pg.locator(s).bounding_box() for s in
                 ("#view-selector", "#search-bar", "#palette-btn", "#help-btn")]
        for b in boxes:
            assert abs(b["y"] + b["height"] / 2 - 26) <= 0.5
        for left, right in zip(boxes, boxes[1:]):
            assert left["x"] + left["width"] <= right["x"] + 0.5, "header controls overlap"
        assert boxes[-1]["x"] + boxes[-1]["width"] <= width
        assert boxes[1]["width"] >= 120, "search must stay a field, not an icon"
    finally:
        ctx.close()


def test_search_fills_the_row_without_moving_the_view(browser):  # noqa: F811
    ctx, pg = _page(browser, 390, 780)
    try:
        before = pg.locator("#canvas-wrap").bounding_box()
        pg.locator("#track-search-input").tap()
        pg.wait_for_timeout(300)
        assert not pg.locator("#view-selector").is_visible()
        assert pg.locator("#search-bar").bounding_box()["width"] > 300
        assert pg.locator("#canvas-wrap").bounding_box() == before
        pg.locator("#search-close").tap()
        pg.wait_for_timeout(300)
        assert pg.locator("#view-selector").is_visible()
    finally:
        ctx.close()


def test_choosing_a_view_closes_the_open_panel(browser):  # noqa: F811
    ctx, pg = _page(browser, 390, 780)
    try:
        _visit(pg, "kapi")
        assert pg.locator("#left-sidebar.drawer-open").count() == 1
        pg.locator("#view-btn-graph").tap()
        pg.wait_for_timeout(500)
        assert pg.locator("#left-sidebar.drawer-open").count() == 0
        assert pg.evaluate("currentView") == "graph"
    finally:
        ctx.close()
