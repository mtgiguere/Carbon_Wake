"""The atlas as plain files, for a host with no server (docs/STATIC_SPIKE.md).

The JSON files are the API's own responses, so the static site cannot drift
from the live one. ``fetch`` is injected: it answers an app path with its
bytes, or None for a 404. A summary that was never computed therefore has no
file, which a file host answers with the same 404.
"""

import gzip
import json
import shutil
import struct
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path

import psycopg

from carbon_atlas.db.store import RunRecord, iter_static_tiles, list_runs, load_overlap
from carbon_atlas.estimates import AREA_CAVEAT_TEMPLATES
from carbon_atlas.overlap import OverlapResult

_STATIC_ASSETS = Path(__file__).parent / "web" / "static"


def _newest_run_per_year(conn: psycopg.Connection) -> list[RunRecord]:
    """The runs the map shows: one a year, oldest year first."""
    newest: dict[int, RunRecord] = {}
    for run in list_runs(conn):  # newest first
        newest.setdefault(run.effort_year, run)
    return [newest[year] for year in sorted(newest)]


def _static_page(html: bytes) -> str:
    """The map page, told it is static, with links that work under any path."""
    page = html.decode("utf-8")
    return page.replace("<html ", "<html data-static ", 1).replace('"/static/', '"static/')


#: One cell in a block: its key, then trawl hours, dredge hours, carbon mean,
#: carbon uncertainty; NaN where there is no record.
_BlockRow = tuple[int, float, float, float, float]


def _pack_block(rows: Sequence[_BlockRow]) -> bytes:
    """Rows as a count, the keys, then each column's exact doubles split into
    byte planes (all first bytes, all second bytes...), which gzip far better.
    ``cells.js`` reads this back."""
    keys, *columns = zip(*rows, strict=True)
    count = len(keys)
    packed = struct.pack(f"<I{count}H", count, *keys)
    for column in columns:
        raw = struct.pack(f"<{count}d", *column)
        packed += b"".join(raw[plane::8] for plane in range(8))
    return packed


def _cell_blocks(result: OverlapResult) -> dict[str, bytes]:
    """Every cell of a run, exactly as stored, in 1-degree blocks named
    ``lat/lon`` by their south-west corner."""
    nan = float("nan")
    blocks: dict[str, list[_BlockRow]] = defaultdict(list)
    cells = [(t.cell, t.fishing_hours_by_gear, t.carbon) for t in result.trawled]
    cells += [(cell, by_gear, None) for cell, by_gear in result.unmapped_effort.items()]
    for cell, by_gear, carbon in cells:
        lat, lat_rest = divmod(cell.lat_index, 100)
        lon, lon_rest = divmod(cell.lon_index, 100)
        blocks[f"{lat}/{lon}"].append(
            (
                lat_rest * 100 + lon_rest,
                by_gear.get("trawlers", nan),
                by_gear.get("dredge_fishing", nan),
                nan if carbon is None else carbon.mean,
                nan if carbon is None else carbon.uncertainty,
            )
        )
    return {name: _pack_block(sorted(blocks[name])) for name in sorted(blocks)}


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _refuse_occupied(out: Path) -> None:
    """Stale files must not mix in, and nobody's files are deleted to make room."""
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out} is not empty; export into a new folder")


def export_page(fetch: Callable[[str], bytes | None], out: Path) -> None:
    """Write only the page and its assets. Needs no database: publishing
    rebuilds the page from the repository and adds data exported earlier."""
    _refuse_occupied(out)
    _write(out / "index.html", _static_page(fetch("/")).encode("utf-8"))
    shutil.copytree(_STATIC_ASSETS, out / "static")


def export_static(
    conn: psycopg.Connection,
    fetch: Callable[[str], bytes | None],
    out: Path,
    say: Callable[[str], None],
) -> None:
    """Write the whole site, page and data, into ``out``: absent or empty."""
    _refuse_occupied(out)
    runs = _newest_run_per_year(conn)
    if not runs:
        raise ValueError("no ETL runs in the database; nothing to export")

    export_page(fetch, out)

    paths = ["runs", "presets", "footprint", "zones/wind-farms"]
    for run in runs:
        paths += [f"runs/{run.id}/estimate", f"runs/{run.id}/zone-contrast"]
    for path in paths:
        body = fetch(f"/api/{path}/")
        if body is not None:
            _write(out / "api" / f"{path}.json", body)

    _write(out / "api" / "area-caveats.json", json.dumps(AREA_CAVEAT_TEMPLATES).encode("utf-8"))

    for run in runs:
        folder = out / "api" / "runs" / str(run.id)
        index, size = [], 0
        for z, x, y, tile in iter_static_tiles(conn, run.id):
            # mtime=0: the same data always exports to the same bytes.
            packed = gzip.compress(tile, 9, mtime=0)
            _write(folder / "tiles" / str(z) / str(x) / f"{y}.mvt.gz", packed)
            index.append(f"{z}/{x}/{y}")
            size += len(packed)
        _write(folder / "tiles.json", json.dumps(index).encode("utf-8"))
        blocks = _cell_blocks(load_overlap(conn, run.id))
        for name, block in blocks.items():
            packed = gzip.compress(block, 9, mtime=0)
            _write(folder / "blocks" / f"{name}.bin.gz", packed)
            size += len(packed)
        _write(folder / "blocks.json", json.dumps(list(blocks)).encode("utf-8"))
        say(
            f"{run.effort_year}: {len(index)} tiles, {len(blocks)} cell blocks, {size / 1e6:.1f} MB"
        )
