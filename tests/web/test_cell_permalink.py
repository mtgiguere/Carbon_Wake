"""Behavioral contract for cell permalinks (IDEAS.md #7).

A link like /?cell=5390,764&year=2012 opens the map AT that cell in that year,
outlined, with its numbers and their sources. Clicking a cell puts it in the
URL, so whatever the visitor is looking at can be passed on. A link that cannot
be honored says so; it never quietly shows something else.

Clicks here are real mouse clicks at projected positions, and the outline is
measured in pixels (Blind spot B).

Written test-first per TDD_CONTRACT.md.
"""

import io
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image, ImageChops

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = [pytest.mark.visual, pytest.mark.integration]

_MAP_REGION = (420, 0, 1100, 760)  # right of the panel, above the attribution


def _run(hours: float) -> OverlapResult:
    return OverlapResult(
        trawled=(
            TrawledCell(
                cell=GridCell(lat_index=5390, lon_index=764),
                fishing_hours_by_gear={"trawlers": hours},
                carbon=CarbonDensity(mean=1.5652642, uncertainty=2.4579988),
            ),
        ),
        unmapped_effort={GridCell(lat_index=5390, lon_index=767): {"dredge_fishing": 7.25}},
    )


@pytest.fixture
def two_years(live_server, transactional_db):
    """2012 and 2024 with different hours in the same cell; 2024 is the default."""
    from django.db import connection

    from carbon_atlas.db.store import store_overlap

    connection.ensure_connection()
    for year, hours in ((2012, 15.5), (2024, 42.0)):
        store_overlap(
            connection.connection,
            _run(hours),
            effort_source=f"effort source {year}",
            carbon_source="carbon source",
            effort_year=year,
        )
    return live_server.url


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1100, "height": 800})
        page.set_default_timeout(10_000)  # a RED should take seconds, not minutes
        yield page
        browser.close()


def _open(page, base: str, query: str = "") -> None:
    page.goto(f"{base}/?basemap=none{query}")
    page.wait_for_function("window.__atlas && window.__atlas.estimate")


def _query(page) -> dict[str, list[str]]:
    return parse_qs(urlsplit(page.url).query)


def _settle(page, mutation_js: str = "0") -> None:
    page.evaluate(f"{mutation_js}; window.__atlasIdle = false; window.__atlas.map.triggerRepaint()")
    page.wait_for_function("window.__atlasIdle === true")


def _click_at(page, lat: float, lon: float) -> None:
    point = page.evaluate(f"window.__atlas.map.project([{lon}, {lat}])")
    page.mouse.click(point["x"], point["y"])


def _popup_text(page) -> str:
    page.wait_for_selector(".cell-popup")
    return page.locator(".cell-popup").inner_text()


def _changed_pixels(png_a: bytes, png_b: bytes) -> int:
    a = Image.open(io.BytesIO(png_a)).convert("RGB").crop(_MAP_REGION)
    b = Image.open(io.BytesIO(png_b)).convert("RGB").crop(_MAP_REGION)
    return sum(1 for v in ImageChops.difference(a, b).convert("L").tobytes() if v > 16)


def test_a_link_opens_its_cell_in_its_year_with_sources(two_years, page):
    _open(page, two_years, "&cell=5390,764&year=2012")

    text = _popup_text(page)
    assert "2012" in text
    assert "15.5" in text  # 2012's hours, not the default year's 42
    assert "1.57 ± 2.46 kg/m³" in text
    assert "effort source 2012" in text
    assert "carbon source" in text
    assert "midwater" in text  # the ADR-0009 effort label travels with the number
    assert page.evaluate("window.__atlas.currentRun.effort_year") == 2012
    assert page.locator("#year-label").inner_text() == "2012"
    assert page.locator("#year-slider").input_value() == "0"
    assert page.locator("#link-notice").is_hidden()

    # The cell is on screen, clear of the panel, at a zoom that draws cells.
    point = page.evaluate("window.__atlas.map.project([7.645, 53.905])")
    assert _MAP_REGION[0] < point["x"] < _MAP_REGION[2]
    assert _MAP_REGION[1] < point["y"] < _MAP_REGION[3]
    assert page.evaluate("window.__atlas.map.getZoom()") >= 8


def test_the_linked_cell_is_visibly_outlined(two_years, page):
    """Signal: a cell's perimeter in a dark line. Noise floor: the same view
    settled twice, measured here rather than assumed (Blind spot C)."""
    _open(page, two_years, "&cell=5390,764&year=2012")
    _popup_text(page)
    page.add_style_tag(content=".maplibregl-popup { visibility: hidden }")
    _settle(page)
    outlined = page.screenshot()
    _settle(page)
    noise = _changed_pixels(outlined, page.screenshot())
    _settle(page, "window.__atlas.map.setLayoutProperty('cell-outline', 'visibility', 'none')")
    signal = _changed_pixels(outlined, page.screenshot())

    assert signal > 100
    assert signal > 5 * noise


def test_an_unmapped_cell_reads_unmapped_not_zero(two_years, page):
    _open(page, two_years, "&cell=5390,767&year=2012")

    text = _popup_text(page)
    assert "7.25" in text
    assert "unmapped" in text
    assert "not zero" in text
    assert "kg/m³" not in text


def test_a_cell_without_recorded_effort_still_opens_and_says_so(two_years, page):
    _open(page, two_years, "&cell=5400,770&year=2012")

    text = _popup_text(page)
    assert "No trawling effort is recorded" in text
    assert "not proof" in text


def test_a_year_that_is_not_loaded_is_announced_and_its_cell_is_not_opened(two_years, page):
    """Another year's numbers must not stand in for the year the link named."""
    _open(page, two_years, "&cell=5390,764&year=2031")

    notice = page.locator("#link-notice").inner_text()
    assert "2031" in notice
    assert "2012, 2024" in notice
    assert "showing 2024" in notice.lower()
    page.wait_for_timeout(500)
    assert page.locator(".cell-popup").count() == 0


@pytest.mark.parametrize("cell", ["53.9,7.64", "<img src=x>", "9000,0"])
def test_a_broken_cell_link_is_announced_and_opens_nothing(two_years, page, cell):
    from urllib.parse import quote

    _open(page, two_years, f"&cell={quote(cell)}&year=2012")
    page.wait_for_selector("#link-notice:not([hidden])")

    assert cell in page.locator("#link-notice").inner_text()
    assert page.locator("#link-notice img").count() == 0
    assert page.locator(".cell-popup").count() == 0


def test_clicking_a_cell_makes_a_url_that_reopens_it(two_years, page):
    """The round trip: click, take the address, open it fresh, same cell."""
    _open(page, two_years, "&year=2012")
    _settle(page, "window.__atlas.map.jumpTo({center: [7.62, 53.905], zoom: 11})")
    _click_at(page, 53.905, 7.645)
    clicked = _popup_text(page)

    assert "cell=5390,764" in page.url  # readable, not %2C
    assert _query(page)["year"] == ["2012"]
    assert _query(page)["basemap"] == ["none"]  # other parameters survive

    page.goto(page.url)
    assert _popup_text(page) == clicked


def test_closing_the_popup_takes_the_cell_out_of_the_url(two_years, page):
    _open(page, two_years, "&cell=5390,764&year=2012")
    _popup_text(page)
    page.locator(".maplibregl-popup-close-button").click()

    assert page.locator(".cell-popup").count() == 0
    assert "cell" not in _query(page)
    assert _query(page)["year"] == ["2012"]


def test_changing_the_year_refreshes_the_open_cell_and_the_url(two_years, page):
    _open(page, two_years, "&cell=5390,764&year=2012")
    _popup_text(page)
    page.locator("#year-slider").evaluate(
        "el => { el.value = 1; el.dispatchEvent(new Event('input')) }"
    )
    page.wait_for_function("document.querySelector('.cell-popup')?.innerText.includes('2024')")

    assert "42" in _popup_text(page)
    assert "effort source 2024" in _popup_text(page)
    assert page.locator(".cell-popup").count() == 1
    assert _query(page)["year"] == ["2024"]
    assert _query(page)["cell"] == ["5390,764"]


def test_a_slow_answer_for_the_old_year_never_replaces_the_new_one(two_years, page):
    """Hold 2012's answer back until after 2024's has rendered."""
    held = []
    _open(page, two_years, "&year=2012")
    run_2012 = page.evaluate("window.__atlas.currentRun.id")
    page.route(f"**/api/runs/{run_2012}/cell/**", lambda route: held.append(route))
    _settle(page, "window.__atlas.map.jumpTo({center: [7.62, 53.905], zoom: 11})")
    with page.expect_request(f"**/api/runs/{run_2012}/cell/**"):
        _click_at(page, 53.905, 7.645)
    page.locator("#year-slider").evaluate(
        "el => { el.value = 1; el.dispatchEvent(new Event('input')) }"
    )
    assert "2024" in _popup_text(page)
    assert len(held) == 1
    with page.expect_response(f"**/api/runs/{run_2012}/cell/**"):
        held[0].continue_()
    page.wait_for_timeout(300)

    assert "effort source 2024" in _popup_text(page)
    assert page.locator(".cell-popup").count() == 1


def test_clicking_empty_sea_closes_the_cell(two_years, page):
    _open(page, two_years, "&cell=5390,764&year=2012")
    _popup_text(page)
    _click_at(page, 53.86, 7.70)

    assert page.locator(".cell-popup").count() == 0
    assert "cell" not in _query(page)


def test_clicking_an_aggregate_square_asks_the_visitor_to_zoom_in(two_years, page):
    """Zoomed out, a square is a 0.1-degree aggregate of many cells. Picking
    one of them for the visitor would be a guess."""
    _open(page, two_years)
    _settle(page, "window.__atlas.map.jumpTo({center: [7.4, 53.95], zoom: 7})")
    _click_at(page, 53.95, 7.65)
    page.wait_for_function("document.getElementById('status').innerText.includes('zoom in')")

    assert page.locator(".cell-popup").count() == 0
    assert "cell" not in _query(page)


def test_a_click_while_drawing_an_area_does_not_open_a_cell(two_years, page):
    _open(page, two_years)
    _settle(page, "window.__atlas.map.jumpTo({center: [7.62, 53.905], zoom: 11})")
    page.locator("#draw-area").click()
    _click_at(page, 53.905, 7.645)
    page.wait_for_timeout(500)
    assert page.locator(".cell-popup").count() == 0

    # Draw mode is over now, so the same click opens the cell.
    _click_at(page, 53.905, 7.645)
    assert "42" in _popup_text(page)
