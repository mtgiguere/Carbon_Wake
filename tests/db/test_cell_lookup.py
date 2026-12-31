"""Behavioral contract for looking up ONE stored cell (IDEAS.md #7).

A cell permalink asks a precise question: what does this run hold for exactly
this cell? There are three honest answers and they must stay distinct: effort
on mapped carbon, effort where carbon is unmapped (None, never zero), and no
recorded effort at all.

Written test-first per TDD_CONTRACT.md.
"""

import pytest

from carbon_atlas.carbon.density import CarbonDensity
from carbon_atlas.db.store import StoredCell, load_cell, store_overlap
from carbon_atlas.effort.grid import GridCell
from carbon_atlas.overlap import OverlapResult, TrawledCell

pytestmark = pytest.mark.integration

_MAPPED = GridCell(lat_index=5390, lon_index=764)
_UNMAPPED = GridCell(lat_index=5390, lon_index=765)
_CARBON = CarbonDensity(mean=1.5652642, uncertainty=2.4579988)

_RESULT = OverlapResult(
    trawled=(
        TrawledCell(
            cell=_MAPPED,
            fishing_hours_by_gear={"trawlers": 15.0057, "dredge_fishing": 0.5},
            carbon=_CARBON,
        ),
    ),
    unmapped_effort={_UNMAPPED: {"dredge_fishing": 7.25}},
)


@pytest.fixture
def run_id(conn):
    return store_overlap(conn, _RESULT, effort_source="e", carbon_source="c", effort_year=2012)


def test_a_mapped_cell_comes_back_exactly_as_stored(conn, run_id):
    assert load_cell(conn, run_id, _MAPPED) == StoredCell(
        cell=_MAPPED,
        fishing_hours_by_gear={"trawlers": 15.0057, "dredge_fishing": 0.5},
        carbon=_CARBON,
    )


def test_an_unmapped_cell_has_no_carbon_rather_than_zero_carbon(conn, run_id):
    """And a gear with no record stays absent, not zero (ADR-0013)."""
    assert load_cell(conn, run_id, _UNMAPPED) == StoredCell(
        cell=_UNMAPPED, fishing_hours_by_gear={"dredge_fishing": 7.25}, carbon=None
    )


def test_a_cell_with_no_recorded_effort_is_none(conn, run_id):
    """The next cell along touches a stored one; it must not borrow its data."""
    assert load_cell(conn, run_id, GridCell(lat_index=5391, lon_index=764)) is None


def test_a_cell_is_looked_up_in_its_own_run_only(conn, run_id):
    other = store_overlap(
        conn,
        OverlapResult(trawled=(), unmapped_effort={}),
        effort_source="e",
        carbon_source="c",
        effort_year=2013,
    )
    assert load_cell(conn, other, _MAPPED) is None


def test_an_unknown_run_raises_naming_itself(conn):
    """An unknown run must not read as "nothing was trawled here"."""
    with pytest.raises(KeyError, match="4242"):
        load_cell(conn, 4242, _MAPPED)
