"""Behavioral contract for the 0.01-degree effort grid.

GFW fleet-daily rows locate a cell by the latitude/longitude of its lower-left
corner, as decimal-degree floats (see data/gfw/fleet-daily-v3.schema.json). The
grid model's job is to turn those floats into exact integer cell identities —
float noise must never split one real cell into two — and to reject coordinates
that are not on the 0.01-degree grid at all, loudly, because a file on a
different grid is a wrong input, not a rounding problem.

Written test-first per TDD_CONTRACT.md.
"""

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from carbon_atlas.effort.grid import BoundingBox, GridCell, cell_from_key, cell_from_lower_left

# Every lower-left corner the grid can have: latitude corners span [-90, 90)
# and longitude corners [-180, 180) — a corner AT +90 or +180 would name a cell
# lying outside the world.
_lat_indices = st.integers(min_value=-9000, max_value=8999)
_lon_indices = st.integers(min_value=-18000, max_value=17999)


def test_lower_left_corner_maps_to_centidegree_indices():
    """A lower-left corner at (55.55 N, 3.01 E) is the cell whose integer
    identity is (5555, 301) — the corner coordinates in centidegrees."""
    assert cell_from_lower_left(55.55, 3.01) == GridCell(lat_index=5555, lon_index=301)


def test_southern_and_western_hemispheres_keep_negative_indices():
    """A corner south of the equator / west of Greenwich has negative indices;
    the sign must survive the float-to-integer snap exactly."""
    assert cell_from_lower_left(-0.01, -0.01) == GridCell(lat_index=-1, lon_index=-1)


@given(lat_index=_lat_indices, lon_index=_lon_indices)
def test_every_representable_corner_round_trips_exactly(lat_index, lon_index):
    """Property: for EVERY corner the grid can express, converting the integer
    identity to decimal degrees (as a GFW CSV would print it) and back recovers
    the identity exactly. 55.55 * 100 being 5554.999... in binary must never
    split one real cell into two."""
    cell = cell_from_lower_left(lat_index / 100, lon_index / 100)

    assert cell == GridCell(lat_index=lat_index, lon_index=lon_index)


@pytest.mark.parametrize(("lat", "lon"), [(55.555, 3.01), (55.55, 3.014), (55.5549, 3.01)])
def test_coordinates_off_the_grid_are_rejected(lat, lon):
    """A coordinate that is not a 0.01-degree corner means the input is on a
    DIFFERENT grid — silently snapping it would relocate real effort. Raise."""
    with pytest.raises(ValueError):
        cell_from_lower_left(lat, lon)


@pytest.mark.parametrize(
    ("lat", "lon"),
    [(90.0, 0.0), (-90.01, 0.0), (0.0, 180.0), (0.0, -180.01), (550.55, 3.01)],
)
def test_corners_outside_the_world_are_rejected(lat, lon):
    """A lower-left corner at or beyond +90 lat / +180 lon (or below -90/-180)
    names a cell outside the world — corrupt input, not a cell. Raise."""
    with pytest.raises(ValueError):
        cell_from_lower_left(lat, lon)


@pytest.mark.parametrize(("lat", "lon"), [(-90.0, -180.0), (89.99, 179.99)])
def test_extreme_but_valid_corners_are_accepted(lat, lon):
    """The world's own corner cells are valid — the bounds are rejected only
    just PAST them, in both directions (the mutation-audit discipline)."""
    cell = cell_from_lower_left(lat, lon)

    assert cell == GridCell(lat_index=round(lat * 100), lon_index=round(lon * 100))


def test_a_cell_center_is_half_a_cell_in_from_its_lower_left_corner():
    """The center of the cell whose corner is (55.55, 3.01) is (55.555, 3.015)
    — where the carbon layer gets sampled for this cell."""
    cell = GridCell(lat_index=5555, lon_index=301)

    assert math.isclose(cell.center_lat, 55.555, rel_tol=1e-12)
    assert math.isclose(cell.center_lon, 3.015, rel_tol=1e-12)


@given(lat_index=_lat_indices, lon_index=_lon_indices)
def test_every_cell_center_lies_strictly_inside_its_own_cell(lat_index, lon_index):
    """Property: for EVERY cell, the center is strictly between the cell's
    edges — never on a boundary, where a sample could land in a neighbor."""
    cell = GridCell(lat_index=lat_index, lon_index=lon_index)

    assert lat_index / 100 < cell.center_lat < (lat_index + 1) / 100
    assert lon_index / 100 < cell.center_lon < (lon_index + 1) / 100


# --- Cell area: the saturation bound's ceiling ---------------------------------
# The bounded disturbance model (ADR-0014) needs each cell's true seabed area:
# a 0.01-degree cell shrinks with latitude, and using a fixed area would bias
# the bound. Spherical-quad formula, R = 6,371,000 m (mean Earth radius).


def test_an_equator_cell_has_the_full_centidegree_area():
    """At the equator a 0.01 x 0.01 degree quad is ~1.2364 km^2 (spherical
    Earth, R = 6371 km) — pinned against the independently computed value."""
    assert math.isclose(GridCell(lat_index=0, lon_index=0).area_m2, 1.2364e6, rel_tol=1e-3)


def test_a_north_sea_cell_shrinks_by_the_cosine_of_its_latitude():
    """The real 2012 hotspot cell (center 53.905 N) has ~cos(53.905 deg) of
    the equator area — the latitude dependence the bound must respect."""
    ratio = GridCell(lat_index=5390, lon_index=764).area_m2 / GridCell(0, 0).area_m2

    assert math.isclose(ratio, math.cos(math.radians(53.905)), rel_tol=1e-4)


def test_cell_area_is_symmetric_across_the_equator():
    """A southern cell mirrors its northern twin exactly."""
    assert math.isclose(
        GridCell(lat_index=-5391, lon_index=0).area_m2,
        GridCell(lat_index=5390, lon_index=0).area_m2,
        rel_tol=1e-12,
    )


@given(lat_index=_lat_indices, lon_index=_lon_indices)
def test_every_cell_has_positive_area_no_larger_than_an_equator_cell(lat_index, lon_index):
    """Property: every cell on the grid has strictly positive area, and none
    exceeds the equator cell — the poleward shrink never inverts."""
    area = GridCell(lat_index=lat_index, lon_index=lon_index).area_m2

    assert 0.0 < area <= GridCell(lat_index=0, lon_index=0).area_m2


# --- BoundingBox: the region scope -------------------------------------------
# The ETL scopes effort to a WGS84 bounding box (in practice, the carbon
# dataset's envelope): a cell is in scope when its CENTER is inside the box —
# the same representative point the carbon layer is sampled at, so scoping and
# sampling can never disagree about where a cell "is".


def test_a_cell_is_inside_a_box_when_its_center_is():
    """Cell (5390, 764) has center (53.905, 7.645) — inside a box spanning
    the German Bight, outside a box that stops just south of it."""
    cell = GridCell(lat_index=5390, lon_index=764)
    german_bight = BoundingBox(lat_min=53.66, lat_max=53.93, lon_min=7.45, lon_max=7.75)
    south_of_it = BoundingBox(lat_min=53.0, lat_max=53.9, lon_min=7.45, lon_max=7.75)

    assert german_bight.contains_cell(cell)
    assert not south_of_it.contains_cell(cell)


def test_a_center_exactly_on_the_box_edge_is_inside():
    """Bounds are inclusive: a center sitting exactly on the boundary is in
    scope. (Rejected just past it — pinned by the exclusion below.)"""
    box = BoundingBox(lat_min=53.905, lat_max=54.0, lon_min=7.645, lon_max=8.0)

    assert box.contains_cell(GridCell(lat_index=5390, lon_index=764))
    assert not box.contains_cell(GridCell(lat_index=5389, lon_index=764))
    assert not box.contains_cell(GridCell(lat_index=5390, lon_index=763))


def test_an_inverted_box_is_rejected_at_construction():
    """min above max is not a region; it would silently contain nothing."""
    with pytest.raises(ValueError):
        BoundingBox(lat_min=54.0, lat_max=53.0, lon_min=7.0, lon_max=8.0)
    with pytest.raises(ValueError):
        BoundingBox(lat_min=53.0, lat_max=54.0, lon_min=8.0, lon_max=7.0)


def test_a_degenerate_box_with_equal_bounds_is_accepted():
    """Mutation audit 2026-09-10: the inversion check is strict (`>`), so a box
    collapsed to a line or a point is legal — bounds are inclusive and a
    single-latitude scope is a real (if odd) request, not an inversion."""
    box = BoundingBox(lat_min=54.0, lat_max=54.0, lon_min=7.0, lon_max=7.0)
    assert box.lat_min == box.lat_max and box.lon_min == box.lon_max


def test_an_out_of_world_corner_names_the_valid_range():
    """The refusal tells the user the range it enforces — pinned so a wrong
    limit in the message cannot drift from the limit in the check."""
    with pytest.raises(ValueError, match=r"valid range is \[-90\.0, 89\.99\]"):
        cell_from_lower_left(90.0, 0.0)
    with pytest.raises(ValueError, match=r"valid range is \[-180\.0, 179\.99\]"):
        cell_from_lower_left(0.0, 180.0)


@given(lat=_lat_indices, lon=_lon_indices)
def test_every_possible_cell_is_named_by_its_key(lat, lon):
    """A permalink names a cell by its integer identity, "lat_index,lon_index"
    (IDEAS.md #7). Every cell on Earth is reachable, including the negative
    longitudes of the western North Sea."""
    assert cell_from_key(f"{lat},{lon}") == GridCell(lat_index=lat, lon_index=lon)


@pytest.mark.parametrize(
    "key",
    [
        "",
        "5390",
        "5390,",
        ",764",
        "5390,764,1",
        "53.90,7.64",
        "north,east",
        " 5390,764",
        "5390,764\n",
        "5_390,764",
        "+5390,764",
        "05390,764",
        "-0,764",
        "\u0665390,764",
    ],
)
def test_a_malformed_cell_key_is_refused_naming_itself(key):
    """A broken link is refused, never guessed onto some nearby cell. Python's
    int() would accept several of these (whitespace, underscores, Arabic
    digits); a key has exactly one spelling."""
    with pytest.raises(ValueError, match="lat_index,lon_index") as error:
        cell_from_key(key)
    assert repr(key) in str(error.value)


@pytest.mark.parametrize("key", ["9000,0", "-9001,0", "0,18000", "0,-18001"])
def test_a_cell_key_outside_the_world_is_refused(key):
    """The first index past each edge names no cell on Earth."""
    with pytest.raises(ValueError, match="outside the world") as error:
        cell_from_key(key)
    assert repr(key) in str(error.value)
