"""Contract for cell details and area estimates with no server behind them.

The static site ships every cell's exact stored values, and the browser
answers from those. The live API is the oracle: asked the same question, the
two must give the same answer, down to the wording. Floating-point figures
may differ by one part in a billion, because the two languages' math libraries
need not agree on the last digit; everything else must be identical.

Written test-first per TDD_CONTRACT.md.
"""

import gzip
import json
import math
import struct
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

import pytest

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.cli import main
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = [pytest.mark.visual, pytest.mark.integration]


def _patch(lat0: int, lon0: int, scale: float) -> list[TrawledCell]:
    """10 x 10 cells, no two alike, from idle to far past saturation."""
    return [
        TrawledCell(
            cell=GridCell(lat_index=lat0 + i, lon_index=lon0 + j),
            fishing_hours_by_gear=(
                {"trawlers": scale * (i * 10 + j) ** 2 / 7}
                if j % 3
                else {"trawlers": scale * i / 3, "dredge_fishing": 0.1 * j}
            ),
            carbon=CarbonDensity(mean=0.7 + i / 9, uncertainty=0.3 + j / 11),
        )
        for i in range(10)
        for j in range(10)
    ]


_UNMAPPED = GridCell(lat_index=5411, lon_index=700)


def _result(scale: float) -> OverlapResult:
    return OverlapResult(
        # One patch across the 54 N / 7 E degree lines, one across Greenwich.
        trawled=(*_patch(5395, -5, scale), *_patch(5395, 695, scale)),
        unmapped_effort={_UNMAPPED: {"dredge_fishing": 7.25}},
    )


@pytest.fixture
def runs(transactional_db):
    from django.db import connection

    from carbon_atlas.db.store import store_overlap

    connection.ensure_connection()
    return {
        year: store_overlap(
            connection.connection,
            _result(scale),
            effort_source=f"effort {year}",
            carbon_source="carbon source",
            effort_year=year,
        )
        for year, scale in ((2012, 0.01), (2024, 1.0))
    }


@pytest.fixture
def site(runs, tmp_path):
    out = tmp_path / "Carbon_Wake"
    assert main(["export-static", str(out)]) == 0
    return out


@pytest.fixture
def page(site, serve_folder):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1100, "height": 800})
        page.set_default_timeout(15_000)
        page.site_url = serve_folder(site)
        yield page
        browser.close()


def _live(live_server, path: str) -> tuple[int, dict]:
    """The live API over real HTTP: Playwright's event loop rules out calling
    Django from the test's own thread."""
    try:
        with urlopen(live_server.url + path) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def _open(page, query: str = "") -> None:
    page.goto(f"{page.site_url}?basemap=none{query}")
    page.wait_for_function("window.__atlas && window.__atlas.estimate")


def _assert_same(static, live, path="") -> None:
    if isinstance(live, dict):
        assert set(static) == set(live), path
        for key in live:
            _assert_same(static[key], live[key], f"{path}.{key}")
    elif isinstance(live, list):
        assert len(static) == len(live), path
        for i, (s, v) in enumerate(zip(static, live, strict=True)):
            _assert_same(s, v, f"{path}[{i}]")
    elif isinstance(live, (int, float)) and not isinstance(live, bool):
        assert math.isclose(static, live, rel_tol=1e-9), f"{path}: {static} != {live}"
    else:
        assert static == live, path


def test_the_blocks_hold_every_stored_value_exactly(site, runs):
    """Read back by this test's own decoder, not the exporter's: count, cell
    keys, then trawl hours, dredge hours, carbon mean, and uncertainty as
    doubles split into byte planes; NaN means "no record", never zero."""
    folder = site / "api" / "runs" / str(runs[2024])
    names = json.loads((folder / "blocks.json").read_text(encoding="utf-8"))
    found = {}
    for name in names:
        lat_deg, lon_deg = (int(part) for part in name.split("/"))
        data = gzip.decompress((folder / "blocks" / f"{name}.bin.gz").read_bytes())
        (n,) = struct.unpack_from("<I", data)
        keys = struct.unpack_from(f"<{n}H", data, 4)
        columns = []
        for c in range(4):
            planes = data[4 + 2 * n + c * 8 * n :][: 8 * n]
            columns.append([struct.unpack("<d", planes[i::n])[0] for i in range(n)])
        assert len(data) == 4 + 2 * n + 32 * n
        for key, *values in zip(keys, *columns, strict=True):
            cell = GridCell(lat_deg * 100 + key // 100, lon_deg * 100 + key % 100)
            found[cell] = [None if math.isnan(v) else v for v in values]

    expected = {
        t.cell: [
            t.fishing_hours_by_gear.get("trawlers"),
            t.fishing_hours_by_gear.get("dredge_fishing"),
            t.carbon.mean,
            t.carbon.uncertainty,
        ]
        for t in _result(1.0).trawled
    }
    expected[_UNMAPPED] = [None, 7.25, None, None]
    assert found == expected
    assert {"53/-1", "53/0", "53/6", "53/7", "54/7"} <= set(names)


def test_a_cell_question_gets_the_live_answer(page, runs, live_server):
    _open(page)
    run = runs[2024]
    keys = [
        "5395,-5", "5399,-1", "5400,0", "5404,704", "5399,699", "5411,700",  # stored
        "5411,701", "4800,300",  # nothing recorded
        "", "5390", "53.9,7.64", " 5390,764", "05390,764", "-0,764", "<img>", "9000,0", "0,-18001",
    ]  # fmt: skip
    for key in keys:
        status, live = _live(live_server, f"/api/runs/{run}/cell/?cell={quote(key)}")
        static = page.evaluate(
            "([id, key]) => window.__atlas.data.cell("
            "window.__atlas.runs.find(r => r.id === id), key)",
            [run, key],
        )
        assert static["status"] == status, key
        _assert_same(static["body"], live, key)


def test_an_area_question_gets_the_live_answer(page, runs, live_server):
    _open(page)
    boxes = {
        "across 54 N and 7 E": (6.963, 53.971, 7.027, 54.018),
        "across Greenwich": (-0.033, 53.962, 0.027, 54.021),
        "inside one cell": (6.992, 53.982, 6.998, 53.988),
        "exactly one cell, edges touching its neighbours": (6.99, 53.98, 7.0, 53.99),
        "mapped and unmapped": (6.99, 53.99, 7.02, 54.15),
        "unmapped only": (7.001, 54.111, 7.009, 54.119),
        "everything": (-5.0, 50.0, 12.0, 60.0),
        "empty sea": (2.0, 55.0, 2.5, 55.5),
    }
    for year, run in runs.items():
        for name, box in boxes.items():
            query = ",".join(map(str, box))
            _, live = _live(live_server, f"/api/runs/{run}/estimate/?bbox={query}")
            static = page.evaluate(
                "([id, b]) => window.__atlas.data.area("
                "window.__atlas.runs.find(r => r.id === id),"
                " {lon_min: b[0], lat_min: b[1], lon_max: b[2], lat_max: b[3]})",
                [run, list(box)],
            )
            if live["disturbed_carbon"]["mean_kg"] == 0:
                # Zero times every preset ties; which one is "low" is arbitrary.
                for end in ("low", "high"):
                    live["range"][end].pop("preset_key")
                    static["range"][end].pop("preset_key")
            _assert_same(static, live, f"{year} {name}")


def test_a_shared_cell_link_works_from_files(page, runs):
    _open(page, "&cell=5404,704&year=2012")
    page.wait_for_selector(".cell-popup")

    text = page.locator(".cell-popup").inner_text()
    assert "2012" in text
    assert "effort 2012" in text
    assert "1.70 ± 1.12 kg/m³" in text
    assert page.locator("#link-notice").is_hidden()


def test_drawing_an_area_works_from_files(page, runs):
    _open(page)
    page.evaluate(
        "window.__atlas.map.jumpTo({center: [6.95, 54.0], zoom: 9.5});"
        "window.__atlasIdle = false; window.__atlas.map.triggerRepaint()"
    )
    page.wait_for_function("window.__atlasIdle === true")
    page.locator("#draw-area").click()
    corners = page.evaluate(
        "[[6.963, 54.018], [7.027, 53.971]].map(p => window.__atlas.map.project(p))"
    )
    page.mouse.move(corners[0]["x"], corners[0]["y"])
    page.mouse.down()
    page.mouse.move(corners[1]["x"], corners[1]["y"], steps=5)
    page.mouse.up()
    page.wait_for_function("window.__atlas.area && window.__atlas.area.estimate")

    text = page.locator("#estimate-range").inner_text()
    assert "Your area" in text
    assert "mapped cells" in text
    page.locator("#caveats summary").click()
    assert "displace" in page.locator("#caveats").inner_text().lower()


def test_a_block_that_failed_to_load_is_asked_for_again(page, runs):
    """One dropped connection must not leave a cell unanswerable until reload."""
    _open(page)
    ask = (
        "id => window.__atlas.data.cell(window.__atlas.runs.find(r => r.id === id), '5404,704')"
        ".then(answer => answer.status, () => 'failed')"
    )
    page.route("**/blocks/54/7.bin.gz", lambda route: route.abort())
    assert page.evaluate(ask, runs[2024]) == "failed"
    page.unroute("**/blocks/54/7.bin.gz")
    assert page.evaluate(ask, runs[2024]) == 200
