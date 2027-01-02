# Architecture — The Project Bible

> If you are picking this project up cold, read this file, then `TDD_CONTRACT.md`,
> then `docs/DECISIONS.md`. Those three tell you *how* we build and *why* the
> choices are what they are. `PROJECT_SPEC.md` tells you *what* we're building.

This document is the durable map of the system. It is updated in the same PR as
any change that alters the shape of the code. A change that makes this document
wrong is an incomplete change.

---

## 1. The one idea that shapes everything

The Trawl Carbon Atlas exists to visualize a **disputed** number honestly. The
central scientific figure — CO2 released from trawling-disturbed seafloor carbon
— is contested in the literature by **one to two orders of magnitude**. The
software's job is not to pick a winner; it is to hold the competing published
estimates side by side and show the range.

That single idea drives the most important architectural decision: the disputed
numbers are produced by a **pure, isolated science core** that can be tested to
exhaustion, and everything else (data ingestion, storage, the API, the map) is a
delivery mechanism layered around it.

---

## 2. Layers

```
                    ┌─────────────────────────────────────────────┐
   the map          │  Frontend — MapLibre GL JS (WebGL)          │  ← visual tests
                    └───────────────▲─────────────────────────────┘
                                    │ JSON (overlay + preset estimates)
                    ┌───────────────┴─────────────────────────────┐
   the API          │  Django + DRF                                │  ← API/contract tests
                    └───────────────▲─────────────────────────────┘
                                    │
                    ┌───────────────┴─────────────────────────────┐
   persistence      │  PostgreSQL + PostGIS (Docker)              │  ← integration tests
                    └───────────────▲─────────────────────────────┘
                                    │
                    ┌───────────────┴─────────────────────────────┐
   ETL              │  streaming ingest (stdlib csv + rasterio)    │  ← integration tests
                    │  + overlap join + runner (carbon_atlas.etl)  │     on real samples
                    └───────────────▲─────────────────────────────┘
                                    │ disturbed-carbon quantities
                    ┌───────────────┴─────────────────────────────┐
   SCIENCE CORE     │  reactivity · disturbance · estimates ·      │  ← unit + property tests
                    │  footprint · anchors · zones  (PURE)         │     (the most-tested code)
                    └─────────────────────────────────────────────┘
```

**The dependency arrow only points down.** The science core knows nothing about
databases, HTTP, rasters, or the map. You can compute every CO2 estimate in the
project with nothing installed but the standard library. This is what makes the
scientifically-load-bearing code trivially testable and safe to extend.

---

## 3. The pure-core rule (non-negotiable)

The pure modules — `carbon_atlas.reactivity` (the disputed science),
`carbon_atlas.effort` (the 0.01° grid model and effort aggregation),
`carbon_atlas.carbon` (carbon quantities that never travel without their
uncertainty), `carbon_atlas.overlap` (the effort↔carbon join, pure by
sampler injection), `carbon_atlas.disturbance` (Sala's swept-volume chain
with provenance-carrying gear profiles, ADR-0012),
`carbon_atlas.estimates` (CO2 with uncertainty, ranges attributed),
`carbon_atlas.footprint` (cumulative coverage), `carbon_atlas.anchors`
(everyday units) and `carbon_atlas.zones` (wind-farm contrasts) — must
never import:

- a web framework (Django, DRF, FastAPI),
- a database driver (psycopg, sqlalchemy),
- a geospatial or heavy-numeric I/O lib (geopandas, rasterio, netCDF) —
  plain numeric types are fine; *file/format* handling is not.

If a computation feels like it needs one of those, the computation is in the wrong
layer: pull the pure part down into the core and leave the I/O in the layer above.

**Why:** the addenda in `TDD_CONTRACT.md` prove, with real bugs, that unit tests
are airtight on pure Python and blind at every I/O boundary. So we make the code
that *must* be correct (the disputed science) live entirely on the airtight side.

---

## 4. Dependencies arrive with their module

`pyproject.toml` started with an **empty** runtime dependency list. We add a
dependency in the same PR as the first module that imports it, never speculatively.

Consequences:
- A fresh checkout at any point installs only what the code present actually uses.
- "What does this project depend on?" is answered by reading `pyproject.toml`, and
  the answer is always true.
- The science core stays provably dependency-free, because nothing forces a heavy
  import into its install footprint.

---

## 5. The blind spots — standing requirements, not afterthoughts

`TDD_CONTRACT.md` documents, from a previous project, exactly where green test
suites lie. This project lives disproportionately in those zones (it is mostly
external data + a WebGL map), so their remedies are **requirements from day one**,
not lessons to relearn:

- **Blind spot A — external formats.** Any code that parses a download, an API
  response, or a file schema gets an `@pytest.mark.integration` test against one
  real, small, committed sample under `tests/fixtures/real/`. A self-authored
  fixture only proves the parser agrees with itself.
- **Blind spot B — rendering.** DOM assertions ("the button exists", "the legend
  toggles") are not visual verification. A map layer gets a software-WebGL
  (SwiftShader) pixel smoke test, or at minimum a human eyeballs a screenshot,
  before it is called "working".
- **Blind spot C — threshold guards.** A pixel-diff or numeric-threshold guard is
  untrustworthy until the real signal and the noise floor are both *measured* and
  the threshold is shown to sit provably between them. "It passed" is not a
  measurement.

Periodic (not CI-gated) **mutation audits** on correctness-critical pure code
(the reactivity core, any validation) are how we hunt for hollow tests. Tooling
caveats for Windows are in `TDD_CONTRACT.md`.

---

## 6. Testing layout

```
tests/
  reactivity/            unit + Hypothesis property tests for the pure science core
  effort/                unit + property tests for the grid/aggregation pure core
  carbon/                unit + property tests for the carbon-quantity pure core
  overlap/               join contract tests + the real-data end-to-end milestone test
  disturbance/           unit + property tests for the disturbed-carbon pure core
  footprint/ anchors/ zones/   the same for the three newer pure modules
  estimates/             unit + property tests for CO2-with-uncertainty (pure)
  api/                   HTTP contract tests (shapes, errors, honesty labels) against a
                         schema.sql-initialized Django test DB on the same PostGIS server
  ingest/                parser contract tests + @integration tests on real samples
  db/                    @integration tests against a real PostGIS (docker compose up -d;
                         a service container in CI) — the schema's constraints are the
                         behavior under test, so no database means FAIL, not skip
  etl/                   the runner end to end: real zip -> scoped overlap -> stored run
  cli/ dataops/          the data commands and verified downloads, network injected
  tools/                 the repo's own rules: CI configuration, push guard, these documents
  web/                   the page in a real browser (headless Chromium on SwiftShader):
                         pixels with noise floor and signal measured in-test (Blind
                         spots B+C), what the map's colors and figures MEAN, the tour, and
                         the static site held to the live API's answers
  fixtures/
    real/                small, committed, redistributable real-format samples
      gfw/               verbatim head of a real GFW fleet-daily CSV (see its README)
      diesing2021/       windowed copies of the real OC-density raster pair (README)
```

`pytest` runs everything. The fast unit run is
`pytest -m "not integration and not visual"`.

---

## 7. What is built, in the order it was built

Numbers follow PROJECT_SPEC's "suggested build order".

1. Reactivity presets (pure core) — done. The science, provable, first.
2. Data-exploration spike — done (docs/DATA_SPIKE.md, ADR-0008): sources are
   GFW fleet-daily v3 bulk CSVs + Diesing 2021 GeoTIFFs, North Sea first.
3. ETL + PostGIS schema — done. The pure effort grid/aggregation core; the
   streaming GFW fleet-daily parser and year-zip iterator (stdlib csv — no
   pandas needed to ingest effort); the pure carbon-density type (mean +
   uncertainty inseparable); the Diesing paired-raster reader (rasterio;
   nodata means absence, corrupt pairing fails loudly); the overlap join,
   proven end to end on committed real samples (unmapped effort is reported,
   never dropped); the PostGIS store (ADR-0010: raw-SQL schema + psycopg,
   honesty rules as table constraints, exact round-trip, GiST-indexed cell
   polygons; docker-compose.yml provides the database); and
   **carbon_atlas.etl.run_overlap_etl** — one call from year zip to stored
   run, scoped to the carbon dataset's own WGS84 envelope.
4. **Django + DRF API** — done. Read-only endpoints (ADR-0011), starting with
   the preset catalog (`/api/presets/`) and run provenance (`/api/runs/`), as
   a thin layer whose views call the tested store over the raw psycopg
   connection (no ORM models for ETL tables, no GeoDjango). The estimate
   endpoint (`/api/runs/<id>/estimate/`, with `?bbox=` for a visitor's own
   box) serves CO2 as a cited, attributed range with uncertainty, wrapped in its own provenance — coverage disclosure (mapped vs unmapped hours), gear
   profiles with citations, and model caveats (ESTIMATE_CAVEATS). The pure
   chain: the run's cells → `carbon_atlas.disturbance` → `carbon_atlas.estimates`.
5. Django admin curation for sources/citations/confidence tiers — not built;
   nothing has needed it.
6. **Frontend map** — done (docs/SHOWCASE_SPIKE.md; ADR-0015: MapLibre
   vendored, no-key basemap, no build system). `atlas.js` draws
   `/api/runs/<id>/tiles/<z>/<x>/<y>.mvt`: MVT built by PostGIS over the GiST
   index, carrying both sides of the join and a `mapped` flag so "unmapped ≠
   zero" is expressible in the style. The panel opens on the CO2 range; a
   slider steps through the presets, another through the years (ADR-0016).
6b. **The cumulative footprint** (2026-09-08, ADR-0017): a coverage headline
   that needs no preset — per-cell Poisson footprints (the same primitives the
   CO2 chain uses, now in `carbon_atlas.disturbance`) unioned across years by
   `carbon_atlas.footprint` as a bracket (floor / union / ceiling); computed
   offline by `run_footprint_summary` over a server-side cursor, stored in
   `footprint_summary`, served at `/api/footprint/`, shown on the panel.
6c. **Reference zones** (2026-09-10, ADR-0018): EMODnet wind-farm polygons
   (CC-BY 4.0) loaded as a snapshot scoped to the carbon envelope, each with a
   precomputed 5 km ring; every run measured offline against farms
   commissioned before its year, per country (`carbon_atlas.zones` is the
   pure parser + contrast arithmetic; PostGIS does the apportioning); served
   as GeoJSON (`/api/zones/wind-farms/`) + `/api/runs/<id>/zone-contrast/`; a
   toggleable, pixel-tested layer and a per-country line on the panel.
6d. **Data operations as product code** (2026-09-10, RIGOR rule 7):
   `carbon_atlas.dataops` (Zenodo manifest, MD5 verification, verified
   downloads — pure by injection) and `carbon_atlas.cli` (`python -m
   carbon_atlas`: backfill, fetch-year, etl-year, footprint, zones,
   zone-contrasts), replacing the untested scripts and runbook snippets that
   produced the 2026-09-08 incidents.
6e. **Cell permalinks** (2026-12-31, IDEAS #7): `cell_from_key` (pure, one
   accepted spelling per cell) names a cell, `load_cell` reads it by primary
   key, and `/api/runs/<id>/cell/?cell=lat_index,lon_index` serves it with
   full provenance; 400 (broken key) and 404 (no recorded effort) stay
   distinct so the page can tell a bad link from an empty cell.
6f. **Static export** (2026-12-31, ADR-0021, docs/STATIC_SPIKE.md): `python -m
   carbon_atlas export-static OUT` writes the atlas as plain files for a host
   with no server. JSON files are the API's own responses
   (`carbon_atlas.static_site`); `iter_static_tiles` builds a run's tiles in
   one pass; `atlas.js` reads files when the page carries `data-static`.
   Cell details and "draw your own area" are answered in the browser by
   `cells.js` from every cell's exact stored values. It repeats one piece of
   science, the bounded disturbed carbon (ADR-0014); CO2 figures are the
   region's own, scaled. The live API is its test oracle.
6g. **The front door and guided tour** (2026-12-31, docs/SHOWCASE_SPIKE.md):
   `tour.js` is choreography over the atlas's own data: a film of the years,
   columns of hours per km2, both ends of the CO2 range to true scale, and
   the unmapped effort. Shown only at a bare address; any parameter is a deep
   link and opens the map. Reduced-motion visitors get no animation.
7. **Deployment.** The public atlas is the static export on GitHub Pages
   (ADR-0021): a job of the CI workflow rebuilds the page on every merge to
   main, after every other job has passed, and adds the exported data from a
   release whose checksum is committed. The server stack is complete but not
   in use: Dockerfile, docker-compose.prod.yml, Caddyfile and the DEPLOY.md
   runbook, run end to end locally, and CI builds the image.
8. (Later) Keycloak + contributor accounts.

Each step is its own set of RED→GREEN cycles. We do not start a step until the
one below it is green and documented.
