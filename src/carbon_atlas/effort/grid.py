"""The 0.01-degree effort grid.

GFW's fleet-daily product bins effort into cells 0.01 degrees on a side (WGS84),
identified by the decimal-degree coordinates of each cell's lower-left corner.
Floats are how the corners arrive, but they are a poor identity — 55.55 * 100 is
5554.999... in binary — so a cell's identity here is its corner in integer
centidegrees, snapped once at the boundary and exact forever after.
"""

import math
import re
from dataclasses import dataclass

#: Mean Earth radius (m), spherical approximation — adequate for 0.01-degree
#: cell areas (the spheroid correction is far below the model's other
#: uncertainties, which are disclosed rather than pretended away).
_EARTH_RADIUS_M = 6_371_000.0

#: How far (in centidegrees) a coordinate may sit from an exact 0.01-degree
#: corner and still be that corner. Float noise on a genuine corner is ~1e-12;
#: the nearest wrong-grid value (e.g. a 0.005-degree grid) is 0.5 away. Nine
#: orders of magnitude separate signal from noise, so the threshold provably
#: sits between them (the Blind-spot-C rule).
_SNAP_TOLERANCE = 1e-6

#: One index of a cell key, in its only accepted spelling: ASCII digits, no
#: sign on zero, no leading zeros. At most 5 digits — no cell needs more.
_KEY_INDEX = r"(0|-?[1-9][0-9]{0,4})"
_CELL_KEY = re.compile(f"{_KEY_INDEX},{_KEY_INDEX}")


@dataclass(frozen=True)
class GridCell:
    """One 0.01-degree grid cell, identified by its lower-left corner in
    integer centidegrees (latitude 55.55 N -> ``lat_index`` 5555)."""

    lat_index: int
    lon_index: int

    @property
    def center_lat(self) -> float:
        """The cell center's latitude — where point samples represent the cell."""
        return (self.lat_index + 0.5) / 100

    @property
    def center_lon(self) -> float:
        """The cell center's longitude — where point samples represent the cell."""
        return (self.lon_index + 0.5) / 100

    @property
    def area_m2(self) -> float:
        """The cell's seabed area (m^2): spherical-quad formula
        R^2 * dLon * (sin(lat_top) - sin(lat_bottom)) — shrinking with
        latitude, which the saturation bound (ADR-0014) must respect."""
        lat_bottom = math.radians(self.lat_index / 100)
        lat_top = math.radians((self.lat_index + 1) / 100)
        delta_lon = math.radians(0.01)
        return _EARTH_RADIUS_M**2 * delta_lon * (math.sin(lat_top) - math.sin(lat_bottom))


@dataclass(frozen=True)
class BoundingBox:
    """A WGS84 lat/lon box — the ETL's region scope (in practice, the carbon
    dataset's envelope). Bounds are inclusive."""

    lat_min: float
    lat_max: float
    lon_min: float
    lon_max: float

    def __post_init__(self) -> None:
        if self.lat_min > self.lat_max or self.lon_min > self.lon_max:
            raise ValueError(
                f"inverted bounding box: lat [{self.lat_min}, {self.lat_max}], "
                f"lon [{self.lon_min}, {self.lon_max}]"
            )

    def contains_cell(self, cell: GridCell) -> bool:
        """Whether ``cell`` is in scope — judged by its CENTER, the same
        representative point the carbon layer is sampled at, so scoping and
        sampling can never disagree about where a cell is."""
        return (
            self.lat_min <= cell.center_lat <= self.lat_max
            and self.lon_min <= cell.center_lon <= self.lon_max
        )


def _snap(value: float, axis: str, min_index: int, max_index: int) -> int:
    """``value`` (decimal degrees) as an exact centidegree index, or ValueError
    if it is not on the grid / not a possible lower-left corner."""
    scaled = value * 100
    index = round(scaled)
    if abs(scaled - index) > _SNAP_TOLERANCE:
        raise ValueError(
            f"{axis}={value!r} is not on the 0.01-degree grid; "
            f"refusing to snap a wrong-grid coordinate onto a cell"
        )
    if not min_index <= index <= max_index:
        raise ValueError(
            f"{axis}={value!r} cannot be a cell's lower-left corner; "
            f"valid range is [{min_index / 100}, {max_index / 100}]"
        )
    return index


def cell_from_lower_left(lat: float, lon: float) -> GridCell:
    """The cell whose lower-left corner is at (``lat``, ``lon``) decimal degrees.

    Raises ``ValueError`` for a coordinate that is not a 0.01-degree corner
    (wrong-grid input must fail loudly, never be silently relocated) or that
    names a cell outside the world (latitude corners span [-90, 90) and
    longitude corners [-180, 180) — a corner AT +90 or +180 would put the cell
    beyond the pole / antimeridian).
    """
    return GridCell(
        lat_index=_snap(lat, "lat", min_index=-9000, max_index=8999),
        lon_index=_snap(lon, "lon", min_index=-18000, max_index=17999),
    )


def cell_from_key(key: str) -> GridCell:
    """The cell named by a permalink key, ``"lat_index,lon_index"`` in integer
    centidegrees (``"5390,764"`` is the cell at 53.90 N, 7.64 E).

    Raises ``ValueError`` naming the key when it is malformed or names a cell
    outside the world: a broken link must never open some other cell.
    """
    match = _CELL_KEY.fullmatch(key)
    if match is None:
        raise ValueError(
            f"cell must be lat_index,lon_index in whole hundredths of a degree, "
            f"like 5390,764; got {key!r}"
        )
    lat_index, lon_index = (int(part) for part in match.groups())
    if not (-9000 <= lat_index <= 8999 and -18000 <= lon_index <= 17999):
        raise ValueError(f"cell {key!r} is outside the world")
    return GridCell(lat_index=lat_index, lon_index=lon_index)
