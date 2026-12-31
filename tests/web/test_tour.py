"""Contract for the front door and the guided tour (docs/SHOWCASE_SPIKE.md).

A bare address greets the visitor with the dispute and offers a tour; any
parameter means the link points somewhere, and nothing stands in its way. The
tour is choreography over real data: every figure it shows is the atlas's own,
its columns and film are measured in pixels, and leaving it at any step puts
the map back exactly as a visitor expects to find it.

Written test-first per TDD_CONTRACT.md.
"""

import io
import json
from urllib.request import urlopen

import pytest
from PIL import Image, ImageChops

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.effort.gears import EFFORT_LAYER_LABEL
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = [pytest.mark.visual, pytest.mark.integration]


def _ground(lat0: int, lon0: int, hours: float) -> OverlapResult:
    """A 0.4-degree fishing ground on mapped carbon, and an unmapped one beside it."""
    return OverlapResult(
        trawled=tuple(
            TrawledCell(
                cell=GridCell(lat_index=lat0 + i, lon_index=lon0 + j),
                fishing_hours_by_gear={"trawlers": hours},
                carbon=CarbonDensity(mean=1.5, uncertainty=2.5),
            )
            for i in range(40)
            for j in range(40)
        ),
        unmapped_effort={
            GridCell(lat_index=lat0 + i, lon_index=lon0 + 60 + j): {"trawlers": 2.0}
            for i in range(40)
            for j in range(40)
        },
    )


@pytest.fixture
def atlas(live_server, transactional_db):
    from django.db import connection

    from carbon_atlas.db.store import store_overlap

    connection.ensure_connection()
    # The fleet moves between years, so the film has something to show.
    for year, lat0, hours in ((2012, 5450, 20.0), (2018, 5500, 40.0), (2024, 5550, 60.0)):
        store_overlap(
            connection.connection,
            _ground(lat0, 500, hours),
            effort_source="e",
            carbon_source="c",
            effort_year=year,
        )
    return live_server.url


@pytest.fixture
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        yield browser
        browser.close()


def _page(browser, **context):
    page = browser.new_context(viewport={"width": 1100, "height": 800}, **context).new_page()
    page.set_default_timeout(20_000)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    # No third-party network: a bare address asks for the real basemap.
    blank = {"version": 8, "sources": {}, "layers": []}
    page.route("**/tiles.openfreemap.org/**", lambda route: route.fulfill(json=blank))
    return page


def _open(page, url: str) -> None:
    page.goto(url)
    page.wait_for_function("window.__atlas && window.__atlas.estimate")


def _step(page, name: str) -> None:
    """Arrive at a step once its choreography has settled."""
    page.wait_for_function(f"window.__atlas.tour.settled === '{name}'")


def _changed(png_a: bytes, png_b: bytes, box=(480, 0, 1100, 740)) -> int:
    a = Image.open(io.BytesIO(png_a)).convert("RGB").crop(box)
    b = Image.open(io.BytesIO(png_b)).convert("RGB").crop(box)
    return sum(1 for v in ImageChops.difference(a, b).convert("L").tobytes() if v > 16)


def _estimate(atlas: str) -> dict:
    with urlopen(atlas + "/api/runs/") as r:
        newest = max(json.load(r)["runs"], key=lambda run: run["effort_year"])
    with urlopen(f"{atlas}/api/runs/{newest['id']}/estimate/") as r:
        return json.load(r)


def test_a_bare_address_opens_on_the_dispute_in_the_atlas_own_numbers(atlas, browser):
    page = _page(browser)
    _open(page, atlas + "/")

    intro = page.locator("#intro")
    intro.wait_for(state="visible")
    ends = _estimate(atlas)["range"]
    factor = ends["high"]["aqueous_co2"]["mean_kg"] / ends["low"]["aqueous_co2"]["mean_kg"]
    page.wait_for_function("document.getElementById('intro-factor').innerText.length > 0")
    shown = page.locator("#intro-factor").inner_text().replace(",", "")[:-1]
    assert float(shown) == float(f"{factor:.2g}")

    assert page.locator("#panel").is_hidden()  # nothing shows through the headline
    assert page.locator("#attrib").is_visible()

    page.locator("#intro-explore").click()
    assert intro.is_hidden()
    assert page.locator("#panel").is_visible()
    assert page.errors == []


@pytest.mark.parametrize("query", ["?year=2012", "?cell=5550,500", "?basemap=none"])
def test_a_link_to_somewhere_is_never_blocked_by_the_front_door(atlas, browser, query):
    page = _page(browser)
    _open(page, f"{atlas}/{query}")
    assert page.locator("#intro").is_hidden()


def test_the_tour_from_first_step_to_last(atlas, browser):
    page = _page(browser)
    _open(page, atlas + "/?basemap=none&tour=1")
    card = page.locator("#tour")

    # 1. The film ends on the newest year, having visibly moved the fleet.
    page.wait_for_function("window.__atlas.tour.filmYear === 2012")
    page.wait_for_function("window.__atlas.tour.filmYear === 2024")
    _step(page, "film")
    assert page.locator("#tour-year").inner_text() == "2024"
    assert EFFORT_LAYER_LABEL in card.inner_text()  # ADR-0009: wherever effort shows
    assert "coverage" in card.inner_text().lower()  # growth in AIS is not growth in fishing
    last = page.screenshot()
    page.evaluate("window.__atlas.tour.showFilmYear(2012)")
    page.wait_for_timeout(900)
    assert _changed(last, page.screenshot()) > 500
    page.evaluate("window.__atlas.tour.showFilmYear(2024)")

    # 2. Columns: height is hours per km2, stated, and visibly standing.
    page.locator("#tour-next").click()
    _step(page, "columns")
    assert "h/km²" in card.inner_text()
    assert page.evaluate("window.__atlas.map.getPitch()") > 30
    standing = page.screenshot()
    page.evaluate("window.__atlas.map.setLayoutProperty('tour-columns', 'visibility', 'none')")
    page.wait_for_timeout(500)
    assert _changed(standing, page.screenshot()) > 500

    # 3. The dispute: both ends in the panel's own words, bars to true scale.
    page.locator("#tour-next").click()
    _step(page, "dispute")
    estimate = _estimate(atlas)
    ends = estimate["range"]
    ratio = ends["high"]["aqueous_co2"]["mean_kg"] / ends["low"]["aqueous_co2"]["mean_kg"]
    widths = page.evaluate(
        "['tour-bar-low', 'tour-bar-high'].map("
        "id => document.getElementById(id).getBoundingClientRect().width)"
    )
    assert widths[1] / widths[0] == pytest.approx(ratio, rel=0.05)
    panel = page.evaluate("document.getElementById('estimate-range').textContent")
    for which in ("low", "high"):
        figure = page.locator(f"#tour-{which}").inner_text()
        assert "±" in figure
        assert figure in panel
        label = next(
            e["preset"]["label"]
            for e in estimate["estimates"]
            if e["preset"]["key"] == ends[which]["preset_key"]
        )
        assert label in card.inner_text()

    # 4. What nobody knows: the unmapped hours, as stored.
    page.locator("#tour-next").click()
    _step(page, "unknown")
    assert "3,200 fishing hours" in card.inner_text()
    # Our carbon map stops there; that is not a claim about all of science.
    assert "nobody" not in card.inner_text().lower()

    # 5. Your turn, then back to a normal map.
    page.locator("#tour-next").click()
    _step(page, "yours")
    page.locator("#tour-next").click()
    assert card.is_hidden()
    _assert_map_restored(page)
    assert page.errors == []


def _assert_map_restored(page) -> None:
    page.wait_for_function("window.__atlas.map.getPitch() === 0")
    layers = page.evaluate("window.__atlas.map.getStyle().layers.map(l => l.id)")
    assert not [layer for layer in layers if layer.startswith("tour-")]
    assert page.evaluate(
        "['cells-mapped', 'cells-unmapped'].map("
        "id => window.__atlas.map.getLayoutProperty(id, 'visibility') !== 'none')"
    ) == [True, True]
    assert page.locator("#panel").is_visible()
    assert page.locator("#year-label").inner_text() == "2024"


def test_the_tour_can_be_left_at_any_step_with_escape(atlas, browser):
    page = _page(browser)
    _open(page, atlas + "/?basemap=none&tour=1")
    page.wait_for_function("window.__atlas.tour.filmYear !== null")
    page.keyboard.press("Escape")  # mid-film
    assert page.locator("#tour").is_hidden()
    _assert_map_restored(page)


def test_a_visitor_who_asked_for_less_motion_gets_no_film(atlas, browser):
    page = _page(browser, reduced_motion="reduce")
    _open(page, atlas + "/?basemap=none&tour=1")
    _step(page, "film")
    assert page.evaluate("window.__atlas.tour.filmYearsPlayed") == [2024]


def test_on_a_phone_the_map_is_not_buried_under_the_panel(atlas, browser):
    page = browser.new_context(viewport={"width": 390, "height": 800}).new_page()
    page.set_default_timeout(20_000)
    _open(page, atlas + "/?basemap=none")

    toggle = page.locator("#panel-toggle")
    assert toggle.is_visible()
    assert page.locator("#panel").bounding_box()["height"] < 200
    toggle.click()
    assert page.locator("#panel").bounding_box()["height"] > 400


def test_wind_farms_that_load_late_stay_hidden_until_the_tour_ends(atlas, browser):
    page = _page(browser, reduced_motion="reduce")
    ring = [[5.0, 55.0], [5.5, 55.0], [5.5, 55.3], [5.0, 55.3], [5.0, 55.0]]
    farm = {
        "type": "Feature",
        "properties": {},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }
    held = []
    page.route("**/api/zones/wind-farms/", lambda route: held.append(route))
    _open(page, atlas + "/?basemap=none&tour=1")
    _step(page, "film")
    held[0].fulfill(json={"type": "FeatureCollection", "count": 1, "features": [farm]})
    page.wait_for_function("window.__atlas.map.getLayer('zones-fill') !== undefined")

    visibility = "window.__atlas.map.getLayoutProperty('zones-fill', 'visibility')"
    assert page.evaluate(visibility) == "none"
    page.keyboard.press("Escape")
    assert page.evaluate(visibility) == "visible"
