"""What the browser draws and says must MEAN what the data says.

Coverage does not see JavaScript. On 2026-12-31 nine deliberate breaks to the
page and the tour passed the whole browser suite, among them unmapped seabed
drawn as light trawling (RIGOR.md, second mutation audit). Each test here was
seen failing with its break put back.
"""

import io
import json
from itertools import pairwise
from urllib.request import urlopen

import pytest
from PIL import Image

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = [pytest.mark.visual, pytest.mark.integration]

_BACKGROUND = (0xDF, 0xE8, 0xEE)  # ?basemap=none
#: Trawling density (h/km2) -> the south-west corner of its 0.4-degree ground.
_GROUNDS = {5: (5400, 300), 20: (5400, 400), 50: (5500, 300), 80: (5500, 400), 200: (5600, 300)}
_UNMAPPED_CORNER = (5600, 400)
_BUSIEST_CORNER = (5650, 500)  # one 0.1-degree square, the busiest of all
_HALF_FULL_CORNER = (5700, 300)  # squares only half covered: same density, half the area


def _km2(cell: GridCell) -> float:
    return cell.area_m2 / 1e6


def _ground(corner, density, rows=40, columns=40, step=1):
    for i in range(rows):
        for j in range(0, columns, step):
            cell = GridCell(lat_index=corner[0] + i, lon_index=corner[1] + j)
            yield cell, {"trawlers": density * _km2(cell)}


@pytest.fixture
def atlas(live_server, transactional_db):
    from django.db import connection

    from carbon_atlas.db.store import store_overlap

    mapped = [pair for density, at in _GROUNDS.items() for pair in _ground(at, density)]
    mapped += _ground(_BUSIEST_CORNER, 300, rows=10, columns=10)
    mapped += _ground(_HALF_FULL_CORNER, 50, step=2)
    connection.ensure_connection()
    store_overlap(
        connection.connection,
        OverlapResult(
            trawled=tuple(
                TrawledCell(
                    cell=cell,
                    fishing_hours_by_gear=hours,
                    carbon=CarbonDensity(mean=1.5, uncertainty=0.5),
                )
                for cell, hours in mapped
            ),
            # Trawled hard, so drawing it by its hours would paint it red.
            unmapped_effort=dict(_ground(_UNMAPPED_CORNER, 100)),
        ),
        effort_source="e",
        carbon_source="c",
        effort_year=2024,
    )
    return live_server.url


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        # Reduced motion: these tests are about meaning, not choreography.
        page = browser.new_page(viewport={"width": 1100, "height": 800}, reduced_motion="reduce")
        page.set_default_timeout(20_000)
        yield page
        browser.close()


def _json(url: str) -> dict:
    with urlopen(url) as response:
        return json.load(response)


def _go(page, url: str, step: str | None = None) -> None:
    page.goto(url)
    page.wait_for_function("window.__atlas && window.__atlas.estimate")
    if step:
        _settled(page, step)


def _settled(page, step: str) -> None:
    page.wait_for_function(f"window.__atlas.tour.settled === '{step}'")


def _next(page, step: str) -> None:
    page.locator("#tour-next").click()
    _settled(page, step)


def _ramp(density: float) -> tuple[int, ...]:
    """The published color ramp, interpolated here independently of the page."""
    stops = [(0, (0xFE, 0xE0, 0x8B)), (20, (0xF4, 0x6D, 0x43)), (80, (0xA5, 0x00, 0x26))]
    if density >= 80:
        return stops[-1][1]
    (d0, c0), (d1, c1) = next(p for p in pairwise(stops) if density < p[1][0])
    part = (density - d0) / (d1 - d0)
    return tuple(round(a + (b - a) * part) for a, b in zip(c0, c1, strict=True))


def _over_background(color, opacity: float) -> tuple[float, ...]:
    return tuple(c * opacity + b * (1 - opacity) for c, b in zip(color, _BACKGROUND, strict=True))


def _painted(page, layer: str, prop: str) -> list[dict]:
    """Every drawn feature of a layer with the paint value MapLibre gave it."""
    return page.evaluate(
        """([layer, prop]) => window.__atlas.map.queryRenderedFeatures({layers: [layer]})
            .map(f => ({...f.properties, painted: f.layer.paint[prop]}))""",
        [layer, prop],
    )


def _assert_unmapped_is_grey_and_mapped_is_not(features: list[dict]) -> None:
    spread = {True: [], False: []}
    for f in features:
        channels = [f["painted"][c] for c in "rgb"]
        spread[bool(f["mapped"])].append(max(channels) - min(channels))
    assert max(spread[False]) < 0.1
    assert min(spread[True]) > 0.3


def test_each_ground_is_painted_the_color_of_its_density_and_unmapped_is_grey(atlas, page):
    _go(page, atlas + "/?basemap=none")
    page.evaluate(
        "window.__atlas.map.jumpTo({center: [4, 55.5], zoom: 6.5});"
        "window.__atlasIdle = false; window.__atlas.map.triggerRepaint()"
    )
    page.wait_for_function("window.__atlasIdle === true")
    shot = Image.open(io.BytesIO(page.screenshot())).convert("RGB")

    def seen(corner):
        # The middle of a 0.1-degree square near the ground's middle.
        lat, lon = (corner[0] + 25) / 100, (corner[1] + 25) / 100
        at = page.evaluate("p => window.__atlas.map.project(p)", [lon, lat])
        return shot.getpixel((round(at["x"]), round(at["y"])))

    for density, corner in _GROUNDS.items():
        expected = _over_background(_ramp(density), 0.75)
        assert seen(corner) == pytest.approx(expected, abs=4), f"{density} h/km2"
    grey = _over_background((0x9A, 0xA5, 0xAD), 0.55)
    assert seen(_UNMAPPED_CORNER) == pytest.approx(grey, abs=4)


def test_the_tour_colors_and_heights_mean_what_the_card_says(atlas, page):
    _go(page, atlas + "/?basemap=none&tour=1", "film")
    _assert_unmapped_is_grey_and_mapped_is_not(_painted(page, "tour-film-2024", "fill-color"))

    _next(page, "columns")
    _assert_unmapped_is_grey_and_mapped_is_not(
        _painted(page, "tour-columns", "fill-extrusion-color")
    )
    # Height is hours per km2: one scale for every column, full square or half.
    columns = _painted(page, "tour-columns", "fill-extrusion-height")
    assert max(c["area_km2"] for c in columns) > 1.5 * min(c["area_km2"] for c in columns)
    scales = [c["painted"] / (c["fishing_hours"] / c["area_km2"]) for c in columns]
    assert scales == pytest.approx([scales[0]] * len(scales), rel=1e-3)

    # The square it names is the busiest, and is where the view goes.
    square = list(_ground(_BUSIEST_CORNER, 300, rows=10, columns=10))
    hours = sum(by_gear["trawlers"] for _, by_gear in square)
    area = sum(_km2(cell) for cell, _ in square)
    named = page.locator("#tour-busiest").inner_text()
    assert f"{hours:,.0f} hours over {area:,.0f} km²" in named
    center = page.evaluate("window.__atlas.map.getCenter()")
    assert (center["lat"], center["lng"]) == pytest.approx((56.55, 5.05), abs=0.01)


def test_the_tour_says_the_stored_numbers(atlas, page):
    def cars(end: dict) -> str:
        entry = next(e for e in estimate["estimates"] if e["preset"]["key"] == end["preset_key"])
        count = float(f"{entry['anchors'][0]['mean_units']:.2g}")
        return f"{count:,.0f}" if count >= 1000 else f"{count:g}"

    run = _json(atlas + "/api/runs/")["runs"][0]
    estimate = _json(f"{atlas}/api/runs/{run['id']}/estimate/")
    _go(page, atlas + "/?basemap=none&tour=1", "film")
    _next(page, "columns")
    _next(page, "dispute")
    low, high = (cars(estimate["range"][end]) for end in ("low", "high"))
    assert low != high
    assert f"about {low} cars driven for a year, or about {high}." in (
        page.locator("#tour-body").inner_text()
    )

    _next(page, "unknown")
    unmapped, mapped = run["fishing_hours_unmapped"], run["fishing_hours_mapped"]
    percent = round(100 * unmapped / (unmapped + mapped))
    assert percent != 50  # or the two shares could not be told apart
    text = page.locator("#tour-body").inner_text()
    assert f"{unmapped:,.0f} fishing hours in 2024, {percent}% of the total" in text


def test_the_tour_goes_back_by_button_and_by_key(atlas, page):
    _go(page, atlas + "/?basemap=none&tour=1", "film")
    assert page.locator("#tour-back").is_disabled()
    for go_back in (
        lambda: page.locator("#tour-back").click(),
        lambda: page.keyboard.press("ArrowLeft"),
    ):
        _next(page, "columns")
        go_back()
        _settled(page, "film")
        assert page.locator("#tour-count").inner_text() == "1 of 5"
        assert page.evaluate("window.__atlas.map.getLayer('tour-columns') === undefined")
