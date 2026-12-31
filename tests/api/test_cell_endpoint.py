"""HTTP contract for one cell with its full provenance (IDEAS.md #7).

This is what a shared cell link opens: that cell's hours, its carbon pair or
an explicit "unmapped", and where every number came from. The three failures
are told apart: a malformed key is a 400, an unknown run is a 404 naming the
run, and a cell with no recorded effort is a 404 saying what that absence does
and does not mean.

Written test-first per TDD_CONTRACT.md.
"""

import math

import pytest

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.db.store import store_overlap
from carbon_atlas.effort.gears import EFFORT_LAYER_LABEL
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

_RESULT = OverlapResult(
    trawled=(
        TrawledCell(
            cell=GridCell(lat_index=5390, lon_index=764),
            fishing_hours_by_gear={"trawlers": 15.0, "dredge_fishing": 0.5},
            carbon=CarbonDensity(mean=1.5652642, uncertainty=2.4579988),
        ),
    ),
    unmapped_effort={GridCell(lat_index=5390, lon_index=-12): {"trawlers": 7.25}},
)


@pytest.fixture
def run_id(raw_conn):
    return store_overlap(
        raw_conn, _RESULT, effort_source="GFW v3", carbon_source="Diesing 2021", effort_year=2012
    )


def test_a_mapped_cell_is_served_with_its_full_provenance(client, run_id):
    response = client.get(f"/api/runs/{run_id}/cell/?cell=5390,764")

    assert response.status_code == 200
    body = response.json()
    area_km2 = body.pop("area_km2")
    density = body.pop("fishing_hours_per_km2")
    assert body == {
        "run_id": run_id,
        "effort_year": 2012,
        "cell": {"lat_index": 5390, "lon_index": 764},
        "bounds": {"lon_min": 7.64, "lat_min": 53.9, "lon_max": 7.65, "lat_max": 53.91},
        "fishing_hours": 15.5,
        "fishing_hours_by_gear": {"trawlers": 15.0, "dredge_fishing": 0.5},
        "mapped": True,
        "oc_density": {"mean": 1.5652642, "uncertainty": 2.4579988, "unit": "kg/m3"},
        "effort_layer_label": EFFORT_LAYER_LABEL,
        "effort_source": "GFW v3",
        "carbon_source": "Diesing 2021",
    }
    # 0.01 deg is 1.112 km of latitude, and cos(53.905 deg) of that in longitude.
    assert math.isclose(area_km2, 1.112**2 * math.cos(math.radians(53.905)), rel_tol=1e-3)
    assert math.isclose(density, 15.5 / area_km2, rel_tol=1e-12)


def test_an_unmapped_cell_says_so_and_carries_no_carbon_number(client, run_id):
    """Null, never zero. This cell is also west of Greenwich, so its key
    carries a minus sign."""
    body = client.get(f"/api/runs/{run_id}/cell/?cell=5390,-12").json()

    assert body["mapped"] is False
    assert body["oc_density"] is None
    assert body["fishing_hours"] == 7.25
    assert body["bounds"] == {"lon_min": -0.12, "lat_min": 53.9, "lon_max": -0.11, "lat_max": 53.91}


def test_a_cell_without_recorded_effort_is_a_404_that_does_not_claim_no_fishing(client, run_id):
    response = client.get(f"/api/runs/{run_id}/cell/?cell=5391,764")

    assert response.status_code == 404
    detail = response.json()["detail"]
    assert "5391,764" in detail
    assert "2012" in detail
    assert "not proof" in detail


def test_an_unknown_run_is_a_404_naming_the_run(client, db):
    response = client.get("/api/runs/4242/cell/?cell=5390,764")

    assert response.status_code == 404
    assert "4242" in response.json()["detail"]


@pytest.mark.parametrize("query", ["", "?cell=", "?cell=5390", "?cell=53.9,7.64", "?cell=9000,0"])
def test_a_missing_or_broken_cell_key_is_a_400_showing_the_format(client, run_id, query):
    response = client.get(f"/api/runs/{run_id}/cell/{query}")

    assert response.status_code == 400
    assert "cell" in response.json()["detail"]
