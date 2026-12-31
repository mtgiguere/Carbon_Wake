"""Contract for the static site: the atlas as plain files (STATIC_SPIKE.md).

``python -m carbon_atlas export-static OUT`` writes a folder that any file
host can serve, under any path. The proof is a browser pointed at a bare file
server with no database behind it.

Written test-first per TDD_CONTRACT.md.
"""

import gzip
import io
import json

import mapbox_vector_tile
import pytest
from PIL import Image, ImageChops

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.cli import main
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = pytest.mark.integration


def _result(hours: float) -> OverlapResult:
    return OverlapResult(
        trawled=tuple(
            TrawledCell(
                cell=GridCell(lat_index=5390 + i, lon_index=700 + j),
                fishing_hours_by_gear={"trawlers": hours},
                carbon=CarbonDensity(mean=1.5, uncertainty=2.5),
            )
            for i in range(20)
            for j in range(20)
        ),
        unmapped_effort={GridCell(lat_index=5415, lon_index=710): {"trawlers": 7.0}},
    )


@pytest.fixture
def runs(transactional_db):
    """{year: run id}, with 2024 loaded twice: the newer run is the one shown."""
    from django.db import connection

    from carbon_atlas.db.store import store_overlap

    connection.ensure_connection()
    return {
        year: store_overlap(
            connection.connection,
            _result(hours),
            effort_source=f"effort {year}",
            carbon_source="carbon",
            effort_year=year,
        )
        for year, hours in ((2012, 5.0), (2024, 1.0), (2024, 50.0))
    }


@pytest.fixture
def site(runs, tmp_path):
    out = tmp_path / "Carbon_Wake"
    assert main(["export-static", str(out)]) == 0
    return out


def test_the_files_are_the_api_responses(site, runs, client):
    for file, url in (
        ("runs", "runs"),
        ("presets", "presets"),
        ("zones/wind-farms", "zones/wind-farms"),
        (f"runs/{runs[2012]}/estimate", f"runs/{runs[2012]}/estimate"),
        (f"runs/{runs[2024]}/estimate", f"runs/{runs[2024]}/estimate"),
    ):
        saved = json.loads((site / "api" / f"{file}.json").read_text(encoding="utf-8"))
        assert saved == client.get(f"/api/{url}/").json(), file


def test_what_was_never_computed_has_no_file(site, runs):
    """The API answers 404 for these; a missing file is the same answer."""
    assert not (site / "api" / "footprint.json").exists()
    assert not (site / "api" / "runs" / str(runs[2012]) / "zone-contrast.json").exists()


def test_a_superseded_run_is_not_exported(site, runs):
    exported = {p.name for p in (site / "api" / "runs").iterdir() if p.is_dir()}
    assert exported == {str(runs[2012]), str(runs[2024])}


def test_the_tile_index_lists_exactly_the_tiles_on_disk(site, runs):
    folder = site / "api" / "runs" / str(runs[2024])
    index = json.loads((folder / "tiles.json").read_text(encoding="utf-8"))
    on_disk = {
        p.relative_to(folder / "tiles").as_posix().removesuffix(".mvt.gz")
        for p in (folder / "tiles").rglob("*.mvt.gz")
    }
    assert len(index) == len(set(index)) > 8
    assert set(index) == on_disk
    deepest = next(key for key in index if key.startswith("8/"))
    data = gzip.decompress((folder / "tiles" / f"{deepest}.mvt.gz").read_bytes())
    hours = {
        f["properties"]["fishing_hours"]
        for f in mapbox_vector_tile.decode(data)["cells"]["features"]
    }
    assert 50.0 in hours


def test_the_same_data_always_exports_to_the_same_bytes(site):
    """The published data is pinned by checksum, so no file may carry the time
    it was compressed (gzip header bytes 4 to 7)."""
    for kind in ("*.mvt.gz", "*.bin.gz"):
        assert {path.read_bytes()[4:8] for path in site.rglob(kind)} == {bytes(4)}, kind


def test_an_occupied_folder_is_refused_and_left_alone(runs, tmp_path, capsys):
    """No stale files mixed into a new site, and nobody's files deleted."""
    (tmp_path / "keep.txt").write_text("mine", encoding="utf-8")

    assert main(["export-static", str(tmp_path)]) == 2
    assert "not empty" in capsys.readouterr().err
    assert [p.name for p in tmp_path.iterdir()] == ["keep.txt"]


def test_an_empty_database_exports_nothing(transactional_db, tmp_path, capsys):
    out = tmp_path / "site"
    assert main(["export-static", str(out)]) == 2
    assert "no ETL runs" in capsys.readouterr().err
    assert not out.exists()


def _settle(page, mutation_js: str) -> None:
    page.evaluate(f"{mutation_js}; window.__atlasIdle = false; window.__atlas.map.triggerRepaint()")
    page.wait_for_function("window.__atlasIdle === true")


def _changed_pixels(png_a: bytes, png_b: bytes) -> int:
    box = (420, 0, 1100, 760)
    a = Image.open(io.BytesIO(png_a)).convert("RGB").crop(box)
    b = Image.open(io.BytesIO(png_b)).convert("RGB").crop(box)
    return sum(1 for v in ImageChops.difference(a, b).convert("L").tobytes() if v > 16)


@pytest.mark.visual
def test_the_atlas_works_from_plain_files(site, serve_folder):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1100, "height": 800})
        page.set_default_timeout(15_000)
        missing, errors = [], []
        page.on("response", lambda r: missing.append(r.url) if r.status >= 400 else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(serve_folder(site) + "?basemap=none")
        page.wait_for_function("window.__atlas && window.__atlas.estimate")

        # Year, estimate, and presets come from files.
        assert page.locator("#year-label").inner_text() == "2024"
        assert "2024" in page.locator("#estimate-range").inner_text()

        # The cells are really drawn, zoomed out (squares) and in (cells).
        for zoom in (6, 9.5):
            _settle(page, f"window.__atlas.map.jumpTo({{center: [6.9, 54.0], zoom: {zoom}}})")
            shown = page.screenshot()
            _settle(page, "window.__atlas.setOverlayVisible(false)")
            assert _changed_pixels(shown, page.screenshot()) > 500, zoom
            _settle(page, "window.__atlas.setOverlayVisible(true)")

        # Another year swaps in.
        page.locator("#year-slider").evaluate(
            "el => { el.value = 0; el.dispatchEvent(new Event('input')) }"
        )
        page.wait_for_function("window.__atlas.estimate.effort_year === 2012")

        assert errors == []
        # Only the never-computed summaries are absent; no tile was guessed at.
        assert all(url.endswith(("footprint.json", "zone-contrast.json")) for url in missing)
        browser.close()


def test_the_page_alone_can_be_written_without_a_database(tmp_path):
    """Publishing rebuilds the page from the repository and adds the data that
    was exported earlier, so the page must need no database: this DSN answers
    nothing. Run as its own process, as the publishing workflow does."""
    import subprocess
    import sys

    out = tmp_path / "site"
    flags = ["--page-only", "--dsn", "postgresql://nobody:x@127.0.0.1:1/none"]
    done = subprocess.run(
        [sys.executable, "-m", "carbon_atlas", "export-static", str(out), *flags],
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 0, done.stderr
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "data-static" in page
    for asset in ("static/atlas.js", "static/cells.js", "static/vendor/maplibre/maplibre-gl.js"):
        assert f'"{asset}"' in page
        assert (out / asset).is_file()
    assert not (out / "api").exists()


def test_the_page_alone_is_the_page_of_a_full_export(site, tmp_path):
    out = tmp_path / "page"
    assert main(["export-static", str(out), "--page-only"]) == 0

    def files(root):
        return {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.is_file() and not p.is_relative_to(root / "api")
        }

    assert files(out) == files(site)
