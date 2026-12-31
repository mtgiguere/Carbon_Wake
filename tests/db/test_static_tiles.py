"""Behavioral contract for building ALL of a run's tiles in one pass.

The static site needs every tile of a year, and asking for them one by one
searches every loaded year each time. The one-pass builder must draw the same
map: at cell zoom, the same cells in the same tiles as the live endpoint, which
is the oracle here. Zoomed out it differs once, on purpose: a 0.1-degree square
crossing a tile edge carries its full total in both tiles, where the live
endpoint splits it.

Written test-first per TDD_CONTRACT.md.
"""

import math

import mapbox_vector_tile
import pytest

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.db.store import cells_tile_mvt, iter_static_tiles, store_overlap
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = pytest.mark.integration

_CARBON = CarbonDensity(mean=1.5, uncertainty=2.5)


def _mapped(lat: int, lon: int, hours: float) -> TrawledCell:
    return TrawledCell(
        cell=GridCell(lat_index=lat, lon_index=lon),
        fishing_hours_by_gear={"trawlers": hours},
        carbon=_CARBON,
    )


# Greenwich is a tile edge at every zoom from 1 up; 1.40625 E (inside cell
# lon 140) is one at z8, so that cell belongs to two tiles.
_RESULT = OverlapResult(
    trawled=(
        _mapped(5390, -1, 1.0),
        _mapped(5390, 0, 2.0),
        _mapped(5390, 140, 4.0),
        _mapped(5390, 145, 8.0),
        _mapped(5721, 764, 16.0),
    ),
    unmapped_effort={GridCell(lat_index=5391, lon_index=140): {"dredge_fishing": 32.0}},
)


@pytest.fixture
def run_id(conn):
    other = OverlapResult(trawled=(_mapped(5390, 0, 999.0),), unmapped_effort={})
    store_overlap(conn, other, effort_source="e", carbon_source="c", effort_year=2011 + 1)
    return store_overlap(conn, _RESULT, effort_source="e", carbon_source="c", effort_year=2013)


def _decoded(tiles) -> dict[tuple[int, int, int], list[dict]]:
    return {
        (z, x, y): [f["properties"] for f in mapbox_vector_tile.decode(data)["cells"]["features"]]
        for z, x, y, data in tiles
    }


def test_cell_tiles_hold_the_same_cells_as_the_live_endpoint(conn, run_id):
    built = {key: props for key, props in _decoded(iter_static_tiles(conn, run_id)).items()}
    cell_tiles = {key: props for key, props in built.items() if key[0] == 8}

    assert len(cell_tiles) >= 3
    keep = ("lat_index", "lon_index", "fishing_hours", "area_km2", "mapped")
    # The oracle is asked about every built tile AND its neighbours, so a tile
    # the builder forgot is caught as surely as a wrong one.
    around = {(x + dx, y + dy) for _, x, y in cell_tiles for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    for x, y in around:
        data = cells_tile_mvt(conn, run_id, z=8, x=x, y=y)
        live = mapbox_vector_tile.decode(data)["cells"]["features"] if data else []
        expected = [{name: f["properties"][name] for name in keep} for f in live]

        def order(p):
            return (p["lat_index"], p["lon_index"])

        assert sorted(cell_tiles.get((8, x, y), []), key=order) == sorted(expected, key=order)


def test_a_cell_across_a_tile_edge_is_in_both_tiles(conn, run_id):
    holders = [
        key
        for key, props in _decoded(iter_static_tiles(conn, run_id)).items()
        if key[0] == 8 and any((p["lat_index"], p["lon_index"]) == (5390, 140) for p in props)
    ]
    assert len(holders) == 2


def test_every_zoom_accounts_for_every_hour_of_this_run_only(conn, run_id):
    """Each square counted once per zoom: 63 h, never the other run's 999."""
    tiles = _decoded(iter_static_tiles(conn, run_id))

    assert {z for z, _, _ in tiles} == set(range(9))
    square_fields = {
        "bin_lat_index",
        "bin_lon_index",
        "mapped",
        "fishing_hours",
        "cells",
        "area_km2",
    }
    assert all(set(p) == square_fields for (z, _, _), ps in tiles.items() if z < 8 for p in ps)
    for zoom in range(8):
        squares = {
            (p["bin_lat_index"], p["bin_lon_index"], p["mapped"]): p["fishing_hours"]
            for (z, _, _), props in tiles.items()
            if z == zoom
            for p in props
        }
        assert math.isclose(sum(squares.values()), 63.0)


def test_a_square_across_a_tile_edge_carries_its_full_total_in_both(conn, run_id):
    """1.40625 E also splits the 1.4-1.5 E square at z8 only; at z7 the edge
    at 2.8125 E does the same to 2.8-2.9 E."""
    edge = OverlapResult(
        trawled=(_mapped(5390, 280, 3.0), _mapped(5390, 285, 5.0)), unmapped_effort={}
    )
    run = store_overlap(conn, edge, effort_source="e", carbon_source="c", effort_year=2014)

    totals = [
        p["fishing_hours"]
        for (z, _, _), props in _decoded(iter_static_tiles(conn, run)).items()
        if z == 7
        for p in props
    ]
    assert totals == [8.0, 8.0]


def test_an_unknown_run_raises_naming_itself(conn):
    with pytest.raises(KeyError, match="4242"):
        list(iter_static_tiles(conn, 4242))
