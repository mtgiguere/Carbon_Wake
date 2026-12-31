"""Fixtures for the browser-driven page tests.

These tests run against ``live_server`` + ``transactional_db``. pytest-django's
flush between transactional tests covers Django-managed tables only — and the
ETL-owned tables (ADR-0010: raw SQL, no models) are not among them, so a run
or footprint summary seeded by one test would leak into the next and, for
instance, make a "no summary computed" test see the previous test's summary.
Every transactional page test therefore starts from empty ETL tables.
"""

import pytest


@pytest.fixture(autouse=True)
def _empty_etl_tables(request):
    if "transactional_db" not in request.fixturenames:
        yield
        return
    request.getfixturevalue("transactional_db")
    from django.db import connection

    from carbon_atlas.db.store import apply_schema

    connection.ensure_connection()
    apply_schema(connection.connection)
    connection.connection.execute(
        "TRUNCATE etl_run RESTART IDENTITY CASCADE; TRUNCATE footprint_summary RESTART IDENTITY;"
        " TRUNCATE reference_zone RESTART IDENTITY"
    )
    yield


@pytest.fixture
def serve_folder():
    """Serve a folder's PARENT with a bare file server, so the site sits one
    path down, as it does on GitHub Pages. Returns the site's URL."""
    import threading
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    servers = []

    def serve(folder) -> str:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(folder.parent)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append((server, thread))
        return f"http://127.0.0.1:{server.server_port}/{folder.name}/"

    yield serve
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        thread.join()
