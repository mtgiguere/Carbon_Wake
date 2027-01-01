"""A late answer must never replace a newer one.

Answers can arrive out of order. Until 2026-12-31 the panel showed whichever
came last, so moving the year slider quickly could leave one year's CO2
figures beside another year's map.

Written test-first per TDD_CONTRACT.md.
"""

import re

import pytest

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = [pytest.mark.visual, pytest.mark.integration]


@pytest.fixture
def runs(transactional_db):
    from django.db import connection

    from carbon_atlas.db.store import store_overlap

    connection.ensure_connection()
    return {
        year: store_overlap(
            connection.connection,
            OverlapResult(
                trawled=tuple(
                    TrawledCell(
                        cell=GridCell(lat_index=5500 + i, lon_index=400),
                        fishing_hours_by_gear={"trawlers": hours},
                        carbon=CarbonDensity(mean=1.5, uncertainty=0.5),
                    )
                    for i in range(40)
                ),
                unmapped_effort={},
            ),
            effort_source="e",
            carbon_source="c",
            effort_year=year,
        )
        for year, hours in ((2018, 0.1), (2024, 0.5))
    }


@pytest.fixture
def page(live_server, runs):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1100, "height": 800})
        page.set_default_timeout(15_000)
        page.goto(live_server.url + "/?basemap=none")
        page.wait_for_function("window.__atlas && window.__atlas.estimate")
        yield page
        browser.close()


def _hold(page, pattern: str) -> list:
    """Keep back matching requests; each is let go with ``.continue_()``."""
    held = []
    page.route(re.compile(pattern), lambda route: held.append(route))
    return held


def _until(page, held: list, count: int) -> None:
    for _ in range(100):
        if len(held) >= count:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"{len(held)} of {count} requests were made")


def _release(page, route) -> None:
    with page.expect_response(route.request.url):
        route.continue_()
    page.wait_for_timeout(200)  # room for a wrong render to happen


def _slide(page, stop: int) -> None:
    page.evaluate(
        "i => { const s = document.getElementById('year-slider'); s.value = i;"
        " s.dispatchEvent(new Event('input')); }",
        stop,
    )


@pytest.mark.parametrize("what", ["estimate", "zone-contrast"])
def test_an_earlier_years_late_answer_is_ignored(page, runs, what):
    held = _hold(page, rf"/api/runs/{runs[2018]}/{what}/$")
    _slide(page, 0)
    _until(page, held, 1)
    with page.expect_response(re.compile(rf"/api/runs/{runs[2024]}/zone-contrast/$")):
        _slide(page, 1)
    page.wait_for_function("window.__atlas.estimate.effort_year === 2024")
    page.wait_for_timeout(200)  # 2024's own contrast has been handled by now
    page.evaluate("window.__atlas.zoneContrast = 'the 2024 answer'")

    if what == "estimate":
        _release(page, held[0])
        assert page.evaluate("window.__atlas.regionEstimate.effort_year") == 2024
        assert "2024" in page.locator("#estimate-range").inner_text()
    else:
        _release(page, held[0])
        assert page.evaluate("window.__atlas.zoneContrast") == "the 2024 answer"


def test_a_late_failure_of_an_earlier_year_says_nothing(page, runs):
    held = _hold(page, rf"/api/runs/{runs[2018]}/estimate/$")
    _slide(page, 0)
    _until(page, held, 1)
    _slide(page, 1)
    page.wait_for_function("window.__atlas.estimate.effort_year === 2024")
    held[0].abort()
    page.wait_for_timeout(200)
    assert page.locator("#status").inner_text().startswith("2024")


def _draw(page, south: float, north: float) -> None:
    page.locator("#draw-area").click()
    corners = page.evaluate(
        "([s, n]) => [[3.9, n], [4.1, s]].map(p => window.__atlas.map.project(p))", [south, north]
    )
    page.mouse.move(corners[0]["x"], corners[0]["y"])
    page.mouse.down()
    page.mouse.move(corners[1]["x"], corners[1]["y"], steps=4)
    page.mouse.up()


def test_only_the_last_box_drawn_is_answered(page):
    page.evaluate("window.__atlas.map.jumpTo({center: [4, 55.2], zoom: 9})")
    held = _hold(page, r"/estimate/\?bbox=")
    _draw(page, 55.02, 55.12)
    _until(page, held, 1)
    _draw(page, 55.22, 55.32)
    _until(page, held, 2)
    _release(page, held[1])
    _release(page, held[0])
    assert page.evaluate("window.__atlas.area.bbox.lat_min") == pytest.approx(55.22, abs=0.02)


def test_a_cleared_box_does_not_come_back(page):
    page.evaluate("window.__atlas.map.jumpTo({center: [4, 55.2], zoom: 9})")
    _draw(page, 55.02, 55.12)
    page.wait_for_function("window.__atlas.area !== null")
    held = _hold(page, r"/estimate/\?bbox=")
    _draw(page, 55.22, 55.32)
    _until(page, held, 1)
    page.locator("#clear-area").click()
    _release(page, held[0])
    assert page.evaluate("window.__atlas.area") is None
    assert page.locator("#clear-area").is_hidden()
