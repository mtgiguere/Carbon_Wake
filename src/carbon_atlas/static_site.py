"""The atlas as plain files, for a host with no server (docs/STATIC_SPIKE.md).

The JSON files are the API's own responses, so the static site cannot drift
from the live one. ``fetch`` is injected: it answers an app path with its
bytes, or None for a 404. A summary that was never computed therefore has no
file, which a file host answers with the same 404.
"""

import gzip
import json
import shutil
from collections.abc import Callable
from pathlib import Path

import psycopg

from carbon_atlas.db.store import RunRecord, iter_static_tiles, list_runs

_STATIC_ASSETS = Path(__file__).parent / "web" / "static"


def _newest_run_per_year(conn: psycopg.Connection) -> list[RunRecord]:
    newest: dict[int, RunRecord] = {}
    for run in list_runs(conn):  # newest first
        newest.setdefault(run.effort_year, run)
    return [newest[year] for year in sorted(newest)]


def _static_page(html: bytes) -> str:
    """The map page, told it is static, with links that work under any path."""
    page = html.decode("utf-8")
    return page.replace("<html ", "<html data-static ", 1).replace('"/static/', '"static/')


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def export_static(
    conn: psycopg.Connection,
    fetch: Callable[[str], bytes | None],
    out: Path,
    say: Callable[[str], None],
) -> None:
    """Write the whole site into ``out``, which must be absent or empty: stale
    files must not mix in, and nobody's files are deleted to make room."""
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out} is not empty; export into a new folder")
    runs = _newest_run_per_year(conn)
    if not runs:
        raise ValueError("no ETL runs in the database; nothing to export")

    _write(out / "index.html", _static_page(fetch("/")).encode("utf-8"))
    shutil.copytree(_STATIC_ASSETS, out / "static")

    paths = ["runs", "presets", "footprint", "zones/wind-farms"]
    for run in runs:
        paths += [f"runs/{run.id}/estimate", f"runs/{run.id}/zone-contrast"]
    for path in paths:
        body = fetch(f"/api/{path}/")
        if body is not None:
            _write(out / "api" / f"{path}.json", body)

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
        say(f"{run.effort_year}: {len(index)} tiles, {size / 1e6:.1f} MB")
