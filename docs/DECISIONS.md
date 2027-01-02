# Decision Log (ADRs)

Lightweight architecture decision records. Newest at the bottom. Each entry is
immutable once written; if we change our mind, we add a new record that supersedes
the old one rather than editing history. This is the "why did they do it this way"
file that saves a future maintainer a week.

Format: **Date — Title** / Context / Decision / Consequences.

---

## 2026-07-20 — ADR-0001: Strict TDD is the working discipline

**Context.** A prior project (documented in `TDD_CONTRACT.md`) ran with
Test-After-Development and accumulated a specific, catalogued set of bugs that all
shared one root cause: tests that confirmed the code just written instead of
specifying the behavior required.

**Decision.** This project runs strict TDD: one test → confirm RED → minimum code
→ confirm GREEN → refactor → commit. No production function is written before a
failing test specifies its behavior. `TDD_CONTRACT.md` is binding, including its
red-flag list (no hollow guards, no `is True`/`is False` on numpy, no
seed-specific assertions, no mechanism-named tests).

**Consequences.** Slower first draft of each function; far cheaper change later.
Coverage is reported but never treated as evidence of verification.

---

## 2026-07-20 — ADR-0002: A pure science core, isolated from all I/O

**Context.** The contract's own addenda prove unit tests are airtight on pure
Python and blind at every I/O boundary. The scientifically load-bearing part of
this project (the disputed CO2 estimate) is small and pure; the rest is I/O.

**Decision.** `carbon_atlas.reactivity` computes every disputed number as pure
functions with no framework, DB, or geospatial import. I/O layers sit above it and
depend downward only. See `docs/ARCHITECTURE.md` §3.

**Consequences.** The must-be-correct code lives entirely on the testable side.
Some glue code is needed to move data from the I/O layers into pure quantities;
that glue is where integration tests focus.

---

## 2026-07-20 — ADR-0003: Region-first scope (North Sea) for v1

**Context.** `PROJECT_SPEC.md` open question: global vs. one well-documented
region. Global is more impressive; regional sedimentary-organic-carbon data is far
better validated and more likely redistributable.

**Decision.** v1 targets one well-studied region (North Sea leading candidate).
The overlap/ETL contract is proven on one region before any global expansion.
Global remains an explicit later goal, not a v1 requirement.

**Consequences.** Smaller, more defensible first dataset; the contract-required
integration test against real external data (Blind spot A) is tractable early.

---

## 2026-07-20 — ADR-0004: Dependencies arrive with their module

**Context.** Speculative dependency lists rot and make "what does this need?"
unanswerable.

**Decision.** `pyproject.toml` runtime dependencies start empty; each is added in
the same PR as the first module importing it. See `docs/ARCHITECTURE.md` §4.

**Consequences.** The first vertical slice (pure reactivity math) installs only the
test toolchain. GeoPandas/Django/DRF/psycopg enter later, each with its layer.

---

## 2026-07-20 — ADR-0005: First vertical slice is the reactivity math, not the ETL

**Context.** Tempting to start with data ingestion. But ingestion sits in the I/O
blind-spot zone, while the reactivity math is the pure, deterministic heart the
whole project exists to get right.

**Decision.** The first RED test targets the reactivity-preset CO2 calculation.
Prove the science core before touching Global Fishing Watch or PostGIS.

**Consequences.** Early tests are fast, deterministic, Hypothesis-friendly, and
independent of any external data situation being resolved first.

---

## 2026-07-22 — ADR-0006: CI quality gates from the first commit

**Context.** Gates added after code exists tend to be retrofitted around whatever
already fails. Adding them before the first commit means the very first commit is
already green, and the bar only ever moves up.

**Decision.** GitHub Actions (`.github/workflows/ci.yml`) runs four gates on every
push and PR, each reproducible locally via the `dev` extra (see `CONTRIBUTING.md`):
lint (`ruff check`), format (`ruff format --check`), tests + a 100% coverage floor
(`pytest --cov`), and vulnerability scanning of both dependencies (`pip-audit`) and
our own source (`bandit`). Tooling choice was left open; these are standard,
zero-config, and installable as plain dev dependencies.

**Consequences.** The coverage floor is a floor, not a verification proxy (see
ADR-0001 and `TDD_CONTRACT.md`); `# pragma: no cover` with a reason is the escape
hatch for unreachable defensive code. `pip-audit` can fail the build on a CVE in a
*dependency we don't control* — that is the intended behavior of a vuln gate and
forces a conscious pin/upgrade rather than silent exposure. As Django/PostGIS
arrive, coverage `omit` patterns (settings, migrations, wsgi/asgi) will be added
here as their own recorded decision.

---

## 2026-08-14 — ADR-0007: Markdown is excluded from ruff

**Context.** ruff ≥ 0.16 formats fenced Python code blocks inside `.md` files by
default. CI (which installs latest ruff per ADR-0004's no-speculative-pins spirit)
started failing `ruff format --check` on `TDD_CONTRACT.md` — a document whose code
snippets are *verbatim historical specimens* of real past bugs (one is literally
about comment spacing). Docs also carry deliberately abbreviated pseudo-code that
is illustrative, not executable.

**Decision.** `exclude = ["*.md"]` in `[tool.ruff]`. Ruff lints and formats
Python source; it does not touch documentation. We keep `ruff>=0.5` unpinned —
tracking the latest formatter on real source is desirable; rewriting quoted
history is not.

**Consequences.** Code blocks in docs are never auto-formatted, so their style
may drift from the source style — acceptable, since their job is fidelity to what
was written (or readable abbreviation), not conformance. If a future doc wants
enforced formatting, it can be carved back in as its own decision.

---

## 2026-08-14 — ADR-0008: v1 data sources — Diesing 2021 + GFW bulk v3

**Context.** The PROJECT_SPEC step-1 data spike (docs/DATA_SPIKE.md) verified
access, formats, and licenses for trawling-effort and sediment-carbon data.

**Decision.** v1 (North Sea, per ADR-0003) builds on:

1. **Carbon:** Diesing 2021, PANGAEA 10.1594/PANGAEA.928272 — 500 m GeoTIFFs of
   OC density and OC accumulation rate **with per-pixel uncertainty**, full
   North Sea + Skagerrak, CC-BY-4.0, ~53 MB anonymous download.
2. **Effort:** GFW Apparent Fishing Effort **v3 bulk files** (Zenodo
   10.5281/zenodo.14982712), fleet-daily 0.01° by flag + gear type, 2012–2024,
   CC BY-NC 4.0. The ETL takes the static files, not the API — no token, no
   rate limits, reproducible inputs. The v3 API (token required) is deferred to
   future interactive/tile features.

**Consequences.** (a) The atlas is **non-commercial** while it carries
GFW-derived layers (CC BY-NC 4.0), and must carry an attribution stack (GFW +
Diesing + per-preset citations) passed on to downstream users. (b) GFW's public
gear class is "trawlers, all types" — bottom vs. midwater is NOT distinguished;
whichever isolation strategy the ETL adopts (as-is + honest labeling vs.
registry cross-reference) is its own future ADR, and the UI must state what the
layer actually shows. (c) Per-pixel carbon uncertainty is available from day
one, so the never-a-bare-number rule extends to the map layer itself.

---

## 2026-08-23 — ADR-0009: v1 shows GFW gear classes as-is, honestly labeled

**Context.** ADR-0008 consequence (b): GFW's public taxonomy lumps bottom and
midwater trawlers into one "trawlers" class. The literature's remedy (the
Sala/Pristine Seas lineage) cross-references GFW vessels against official fleet
registries to strip out midwater/pelagic trawlers — more defensible, but a
substantial workstream (registry acquisition, vessel matching) that would sit
in front of any overlap existing at all.

**Decision** (project owner, 2026-08-23). v1 uses GFW `trawlers` +
`dredge_fishing` effort **as published**, and every surface that shows the
layer (map UI, API responses, docs) must label it as *"all trawlers (bottom
and midwater) plus dredgers"* — never as "bottom trawling". The registry
cross-reference remains on the roadmap as a swap-in refinement with its own
future ADR; the gear filter is kept a single, replaceable seam in the code so
that swap stays cheap.

**Consequences.** (a) The overlap ships sooner and the honest-labeling burden
moves into the UI/API contract, which fits the project's ethos — the whole tool
is an exercise in labeling uncertainty. (b) v1's effort layer *overstates*
bottom-contact effort wherever midwater trawling is common; the label carries
that caveat. (c) The set of included gear classes is a named constant in one
place, so the future registry-refined filter replaces one seam, not a scatter
of string literals.

---

## 2026-08-23 — ADR-0010: ETL-owned PostGIS schema is raw SQL + psycopg, honesty rules as constraints

**Context.** Step 3 needs the overlap persisted. Django arrives at step 4 and
brings its own migration machinery — but only for the tables it owns (curation:
sources, citations, confidence tiers). Letting a future framework own the ETL's
tables now would invert the dependency arrows (ARCHITECTURE §2) and stall step
3 on step 4's stack.

**Decision.**

1. The ETL-owned tables (`etl_run`, `overlap_cell`) are defined in a plain,
   idempotent `schema.sql` applied by `carbon_atlas.db` via **psycopg 3** (the
   dependency arrives with this module, ADR-0004). Django will own only its
   curation tables; if it needs the ETL tables it maps them unmanaged.
2. The project's honesty rules are enforced **in the database as CHECK
   constraints**, not only in Python: fishing hours non-negative, carbon
   mean/uncertainty non-negative and — the never-half-a-pair rule —
   `(mean IS NULL) = (uncertainty IS NULL)`. A mapped cell has the full pair;
   an unmapped cell has neither; nothing else can exist in the table.
3. One table holds both sides of the join (`oc_density_* IS NULL` = unmapped),
   so unmapped effort is stored with the same fidelity as mapped effort —
   reported, never dropped, all the way into persistence.
4. Every `etl_run` row records provenance: sources, the ADR-0009 effort-layer
   label verbatim, and both sides' cell/hour totals.
5. Cell geometry is stored as `geometry(Polygon, 4326)` with a GiST index,
   built in SQL from the integer cell indices — the WGS84 0.01° grid is the
   storage geometry; projection to LAEA or web-mercator is a query/tile-time
   concern.

**Consequences.** (a) A corrupt half-pair cannot be inserted even by a buggy
future writer — the schema is the last line of the honesty defense and is
integration-tested directly. (b) Two schema-management regimes will coexist
once Django lands (SQL for ETL tables, migrations for curation tables); the
boundary is "who writes the table". (c) The dev stack gains docker-compose.yml
(PostGIS on host port 5434 — 5432/5433 are taken on the dev machine).

---

## 2026-08-24 — ADR-0011: The v1 API is a thin, read-only DRF layer over the tested store

**Context.** Step 4 (Django + DRF). The temptation at this layer is to grow a
parallel data-access stack: ORM models for the ETL tables, GeoDjango for the
geometry, and computed CO2 figures in every response.

**Decision.**

1. **Views call the store, not an ORM.** DRF views obtain Django's underlying
   psycopg connection (`django.db.connection.connection` — Django's postgres
   backend is psycopg 3) and call the already-tested `carbon_atlas.db.store`
   functions. No Django models exist for the ETL tables; ORM models arrive
   only with the curation tables they own (step 5, per ADR-0010).
2. **No GeoDjango.** `django.contrib.gis` would drag GDAL/GEOS system
   libraries into every install (a swamp on Windows) to do what the store's
   PostGIS SQL already does, where it is integration-tested. Cell polygons in
   API responses are built from the integer cell indices in Python.
3. **Read-only v1.** GET endpoints only: the preset catalog, run provenance,
   and bbox-scoped trawled cells. Auth arrives with contributor features
   (PROJECT_SPEC step 8), not before.
4. **No CO2 numbers over the wire — yet.** The reactivity presets convert
   *disturbed carbon mass* to CO2, and no citable disturbed-carbon model
   (gear penetration depth, swept-volume ratio) is encoded yet. Until that
   model exists with SCIENCE_BASIS provenance and its own ADR, the API serves
   the presets' fractions, citations, and derivation notes — never a CO2
   figure it cannot source. Serving one anyway would be inventing science in
   the serializer.
5. Django settings read the same `CARBON_ATLAS_DB_URL` DSN as everything else
   (parsed with `psycopg.conninfo`, no extra dependency); `pytest-django`
   joins the dev toolchain and API tests run against a schema.sql-initialized
   test database on the same PostGIS server.

**Consequences.** (a) The API layer contains no query logic of its own to get
wrong — its tests are about HTTP contracts (shapes, errors, honesty labels),
not re-proofs of SQL. (b) When the disturbed-carbon model lands, estimate
endpoints get added alongside it, citations first. (c) GeoDjango can still be
adopted later by its own ADR if tile serving demands it.

**Amendment 2027-01-01.** The bbox-scoped cells endpoint is removed: tiles
(ADR-0015) and the single-cell endpoint replaced it, and nothing called it.

---

## 2026-08-24 — ADR-0012: The v1 disturbed-carbon model — Sala's chain, honestly downscaled

**Context.** The reactivity presets convert *disturbed carbon mass* to CO2;
nothing computed that mass. Sala 2021's methods (now verified from the
publisher PDF — see SCIENCE_BASIS.md "The disturbed-carbon model") define the
chain: AIS effort → swept area (distance × gear width) → swept volume
(× penetration depth) → disturbed carbon (× carbon stock).

**Decision.** `carbon_atlas.disturbance` (pure) encodes
`hours × speed × width × penetration_depth × OC_density` per cell, with every
parameter travelling in a `GearProfile` that carries its provenance, and the
mass inheriting the carbon density's per-pixel uncertainty exactly. The
default profiles, one per ADR-0009 gear class:

| | trawlers (as otter trawls) | dredge_fishing (as towed dredges) |
|---|---|---|
| width | **77.28 m** | **26.02 m** |
| speed | 3.0 kn | 2.25 kn |
| penetration | 2.44 cm | 5.47 cm |

Width computation: Sala's own Eigaard 2016 relationships
(`W = 10.6608·KW^0.2921` for otter trawls, `W = 0.3142·LOA^1.2454` for
dredges) evaluated **per vessel** in GFW's `fishing-vessels-v3.csv` (year
2012: 5,654 trawlers with engine power, 105 dredgers with length), then
**weighted by each vessel's fishing hours** — the width that represents an
hour of effort, avoiding the Jensen error of plugging an average vessel into
a nonlinear formula. Speeds are the midpoints of Sala's per-gear plausibility
ranges (otter 2–4 kn, dredges 2–2.5 kn); penetration depths are Hiddink
2017's means as quoted verbatim by Sala 2021 and Atwood 2024.

Deviations from Sala, each recorded in SCIENCE_BASIS.md: fleet-average width
instead of per-vessel (fleet-daily effort has no vessel identities); GFW
"trawlers" treated as otter trawls (Sala's own default for unclassified
vessels — with ADR-0009's midwater caveat attached to every derived figure);
regional surficial OC density instead of a global first-meter stock (gear
penetrates 2–6 cm, within the surficial layer, so the disturbed volume is
priced at the density of the sediment actually penetrated); and uncertainty
propagated from the carbon layer only (gear-parameter spread is real but
unquantified in v1 — stated, not ignored).

**Consequences.** (a) The chain to CO2 is now closable with zero new science:
`disturbed_mass × preset.remineralization_fraction × 44/12` — Sala's 29.7% is
verified to be the mean pixel-level efficiency of *disturbed* carbon
(resettlement included), so no extra 0.87 factor may be applied on top.
(b) **Blocking gap for the wiring slice:** the ETL currently SUMS trawler and
dredge hours into one per-cell total (ADR-0009's seam feeds aggregation), but
this model prices the two classes differently — per-gear aggregation and
storage must land before any cell-level CO2 estimate is computed. (c) The
2012-weighted widths are period-appropriate for the stored 2012 run; a run
over another year should recompute them from that year's vessel table (the
computation is one documented script pass).

---

## 2026-08-24 — ADR-0013: Effort is per-gear end to end; pre-1.0 schema evolves by recreate

**Context.** ADR-0012 consequence (b): the disturbed-carbon model prices
trawler and dredge hours differently, so gear identity must survive from the
CSV row to the database and the API.

**Decision.**

1. **Per-gear everywhere.** Aggregation returns hours per cell PER GEAR
   CLASS; the overlap join, the store, and the API cells payload all carry
   `fishing_hours_by_gear`, with totals derived, never stored independently.
2. **Two explicit gear columns** in `overlap_cell`
   (`fishing_hours_trawlers`, `fishing_hours_dredge_fishing`) rather than a
   normalized child table: the ADR-0009 inclusion set is pinned at exactly
   these two classes, and admitting a third is an ADR plus a schema change by
   design. `NULL` in a gear column means "no record of this gear here" — a
   different claim from a recorded `0.0`, preserved all the way down. A row
   with every gear column NULL is refused by CHECK.
3. **The total is a GENERATED column**
   (`coalesce(trawlers,0)+coalesce(dredge,0)`), so no writer can ever store a
   total that disagrees with its parts — existing total-based queries keep
   working and cannot drift.
4. **Pre-1.0 schema evolution is drop-and-recreate + ETL rerun.** schema.sql
   stays the single authoritative definition for fresh installs; no migration
   framework exists yet. The 2012 run is reproducible in ~6 minutes, so
   recreating is cheaper and safer than hand migrations. First release with
   data anyone else depends on brings a real migration story (its own ADR).

**Consequences.** (a) Cell-level CO2 estimates are now unblocked. (b) Real
2012 German Bight fact surfaced by the per-gear pins: ALL dredge effort in
the fixture region sits on unmapped nearshore cells — gear-blind storage
would have hidden that. (c) The local database was recreated and the 2012
full-region run re-executed under the new schema.

---

## 2026-08-26 — ADR-0014: Within-year saturation via the Poisson footprint bound

**Context.** The 2026-08-24 retrospective's headline flaw: disturbed carbon
was linear in effort, so hotspot cells (real swept-area ratios in the
hundreds) counted the same sediment repeatedly, inflating regional totals.

**Decision.**

1. Per cell and per gear, the disturbed footprint is
   **cell_area × (1 − e^(−SAR))** — the trawling-footprint literature's
   estimator under the assumption, quoted verbatim from Amoroso et al. 2018
   (PNAS 10.1073/pnas.1802379115, PMC6205437), that "the number of times that
   any point within the cell is trawled is randomly (Poisson) distributed".
   Disturbed volume is that footprint times the gear's penetration depth;
   properties pin the two envelopes (never above the linear model, never
   above the cell's penetrated volume) and the low-effort limit (equal to
   the linear model within 0.1% at SAR ≈ 0.001).
2. Cell areas use the true spherical-quad area per latitude
   (`GridCell.area_m2`, R = 6,371 km) — a fixed area would bias the bound.
3. **The linear moment-path shortcut is removed** (store
   `effort_density_moments`, disturbance
   `disturbed_carbon_from_effort_density_sum`): a nonlinear bound cannot be
   expressed as a linear moment. The estimate endpoint now loads the run's
   cells and computes per cell in the pure layer (~5 s for the 371k-row 2012
   run — acceptable for v1; caching is a future decision if it hurts).
4. Amoroso 2018 also documents that real trawling is *aggregated*, and that
   repeated passes disturb less than first passes — so the Poisson bound
   still overstates freshly swept area and the estimate stays
   conservative-high. Disclosed in ESTIMATE_CAVEATS, which now describe the
   bound's own assumptions instead of a known flaw. Year-to-year depletion
   and recovery remain unmodeled.

**Consequences.** (a) **The naive model had overstated 2012 North Sea
disturbed carbon by 3.41×**: 12.47 Mt → 3.66 Mt ± 2.02 Mt under the bound;
the served range becomes 3,982 t (Hiddink-low, inferred) to 3.98 Mt (Sala)
of first-year aqueous CO2. (b) No ETL rerun was needed — the bound applies
at estimate time from stored per-cell data. (c) The closed form 1 − e^(−SAR)
is our derivation from Amoroso's verbatim Poisson assumption (the paper
states the assumption; the exponential form is its standard consequence) —
flagged quoted-vs-derived in SCIENCE_BASIS.

---

## 2026-08-26 — ADR-0015: The map stack — MapLibre, a no-key basemap, MVT tiles from PostGIS, no build system

**Context.** The showcase spike (docs/SHOWCASE_SPIKE.md) verified the
foundations; the frontend step needs them decided. PROJECT_SPEC said "Mapbox
GL JS (or similar WebGL map library)" — since then Mapbox GL JS v2+ went
proprietary (token + usage billing), against the self-hosted ethos.

**Decision.**

1. **Map library: MapLibre GL JS** — BSD-3, Linux Foundation governance,
   fork of Mapbox GL JS 1.13, provider-independent, no token (verified
   2026-08-26). Its dist files are **vendored** into Django static files —
   no CDN at runtime, no npm build system. Vanilla JS until complexity
   demands otherwise (that would be its own ADR).
2. **Basemap: OpenFreeMap's public style for development** (free, no key,
   OSM ODbL attribution required); **self-hosted Protomaps PMTiles** (one
   static regional extract, HTTP range requests, no tile server) is the
   deployment-time target, decided with step 7 — it fits the single-VM
   story exactly.
3. **Our data layer is served as Mapbox Vector Tiles from PostGIS**:
   `GET /api/runs/<id>/tiles/<z>/<x>/<y>.mvt`, built by `ST_AsMVT` /
   `ST_AsMVTGeom` / `ST_TileEnvelope` over the GiST-indexed cell geometry —
   the index was built for this. Tiles carry BOTH sides of the join
   (per-gear hours, the carbon pair where mapped, and a `mapped` flag), so
   the visual-honesty rule "unmapped ≠ zero" is expressible in the style.
   ST_AsMVT is a rendering-format encoder, not science — the tested
   store/pure layers remain the single source of every number the UI prints.

**Consequences.** (a) Zero runtime dependence on any commercial map service;
the attribution stack grows OSM ODbL. (b) MVT payloads are verified in tests
by decoding real tiles (dev dependency `mapbox-vector-tile`), and every map
layer still owes a SwiftShader pixel test before it is called visible
(Blind spot B). (c) Vendored MapLibre is pinned and upgraded deliberately,
like any dependency.


---

## 2026-08-27 — ADR-0016: Runs carry their effort year; estimates price with that year's fleet

**Context.** ADR-0012(c) required per-year gear-width recomputation. Doing the
computation for all product years (2012–2024) surfaced a finding: 2012's
77.28 m effort-weighted trawler width is a coverage artifact (5,654 classified
vessels, early AIS skewed large) — the width settles at ~63–65 m once coverage
matures (39,419 vessels by 2024). Pricing any run with another year's fleet is
therefore a real error, and the estimate endpoint was one 2024 run away from
committing it silently.

**Decision.**

1. `etl_run` gains **`effort_year`** (NOT NULL, CHECK >= 2012 — AIS effort
   does not exist earlier). It is load-bearing provenance, not annotation.
2. The pure layer exposes **`gear_profiles_for_year(year)`** for every product
   year, each profile's provenance naming the year and its vessel count; an
   uncovered year raises, naming itself — never a silent fallback to another
   fleet. `DEFAULT_GEAR_PROFILES` remains as the 2012 seam.
3. **The estimate endpoint resolves profiles from the run's own year**, and
   serves them in the payload (test: a 2024 run shows 63.55 m / "39,419
   vessels", not 2012's 77.28 m).
4. The 2012 coverage artifact is recorded in SCIENCE_BASIS as a known mild
   high bias on the 2012 run's swept area.

**Consequences.** (a) Multi-year runs (the year slider, trend content) are
now safe to load. (b) Schema evolved by recreate per ADR-0013; the working
database was rebuilt and re-run. (c) Adding product years (GFW v4, 2025+)
means extending the width table with its documented one-script recomputation.

---

## 2026-09-08 — ADR-0017: The cumulative footprint is a bracketed coverage claim, computed offline

**Context.** With the 2013–2023 backfill under way, the atlas can answer a
question that needs no reactivity preset: *what fraction of the North Sea
seabed has been trawled at least once since 2012?* It is a coverage claim —
physics both camps of the CO2 dispute accept — and therefore the most
defensible headline the project can offer. Two temptations had to be
refused: serving it as one number, and computing it per request.

**Decision.**

1. **The per-cell footprint math lives in ONE place.** `swept_area_ratio` and
   `poisson_footprint_fraction` (1 − e^(−SAR), ADR-0014) now sit in
   `carbon_atlas.disturbance`; the bounded carbon model is built from them
   and the footprint module imports them. The CO2 chain and the coverage
   headline cannot disagree about what a footprint is.
2. **The headline is a bracket, never a point.** Per cell: the largest
   single-year footprint is the **floor** (no cross-year assumption); the
   annual footprints summed and capped at the cell are the **ceiling**; the
   **Poisson union** 1 − e^(−ΣSAR) — independent random placement across
   years — is the headline and sits between them (property-tested). Each
   year's SAR is priced with that year's gear profiles (ADR-0016).
3. **Both directions of bias are stated.** Aggregation (fleets revisit the
   same tows) pushes the truth BELOW the union; AIS under-coverage before
   2017 pushes every figure LOW; midwater contamination (ADR-0009) pushes
   swept area HIGH. IDEAS.md's "lower bound" framing was wrong and is
   retired — the honest statement is the bracket plus these caveats.
4. **The denominator comes from the carbon rasters themselves**:
   `DensityRasterPair.mapped_area_m2()` counts mapped pixels on Diesing's
   equal-area grid (a geographic grid is refused). Effort on unmapped
   seafloor is reported as an area only — it has no honest denominator.
5. **Computed offline, stored, served.** `run_footprint_summary` streams
   every stored year's cells through a server-side cursor (millions of rows)
   into the pure layer once and stores the result in `footprint_summary`,
   whose CHECK constraints enforce floor ≤ union ≤ ceiling. The API serves
   the newest summary (`/api/footprint/`) with the years and runs it rests
   on, the cited method, Amoroso 2018's published North Sea comparator, and
   the caveats; no summary is a 404, never a zero. Adding a table is a
   schema addition, not a recreate (ADR-0013 governs changes to existing
   tables).

**Consequences.** (a) The panel gains a footprint block: headline, bracket,
years, denominator, with method/comparator/caveats one gesture away.
(b) After every backfill or new year, the summary must be recomputed (one
documented command, DEPLOY.md); a stale summary names its own years, so
staleness is visible, not silent. (c) `tests/web` gained a fixture that
empties the ETL-owned tables between transactional page tests — Django's
flush never knew about them, a latent leak this slice exposed.

---

## 2026-09-10 — ADR-0018: Wind farms as reference zones, with a measured — never assumed — exclusion

**Context.** IDEAS.md #3 proposed offshore wind farms as "accidental
sanctuaries": de facto trawl exclosures that should appear as holes in the
effort layer, doubling as the reference zones the validation spike wants.
Its own honesty rule was to verify the exclusion in OUR data before narrating
it, and to label commissioning dates. The verification (spike 2026-09-08,
product measurement 2026-09-10 on the 2024 run: producing farms commissioned
by 2023, hours per km² of FULL zone area) found the effect real but national:
inside/ring density ratio 0.01 (Belgium), 0.04 (Germany), 0.07 (Denmark),
0.13 (Netherlands), **0.81 (United Kingdom, where many farms permit
fishing)**, 0.41 overall — and the UK ratio was 0.02 in 2016 before its giant
offshore farms of 2019–2023 entered the set. A blanket "sanctuary" story
would have been false for the largest national fleet of farms. (The spike's
looser rules — unknown-year and under-construction farms included — had
given 0.48 for the UK and a spurious 2012 "no deficit"; SCIENCE_BASIS records
both and why they differ.)

**Decision.**

1. **Source: EMODnet Human Activities "Wind Farms (Polygons)"**, WFS layer
   `emodnet:windfarmspoly`, CC-BY 4.0 (verified in its metadata record).
   Fetched as a GeoJSON file into `data/reference/` like every other source
   (never committed; a verbatim 5-farm sample lives in tests/fixtures/real/
   emodnet/). Loaded as a **replaceable snapshot** (`run_wind_farm_zones`),
   scoped to the carbon rasters' WGS84 envelope (+ an optional margin so
   farms just outside the mapped carbon still frame the map). Only
   **Production and Construction** statuses become zones; Planned, Approved,
   Dismantled, and Test site farms exclude nothing.
2. **The contrast is measured, offline, per run, per country**
   (`run_zone_contrasts`): hours inside farms commissioned before the run's
   effort year versus hours in a **5 km ring** (buffer minus every farm),
   both apportioned by the intersected fraction of each cell and divided by
   the FULL zone area — zero-effort seabed counts, that is the whole point.
   Farms whose commissioning year EMODnet does not record are **counted,
   never measured**. Rings are precomputed at load time; results are stored
   (`zone_contrast_summary`) so the API never re-measures.
3. **Served per country, never as one number.** `/api/runs/<id>/zone-contrast/`
   carries each country's farms, unmeasured farms, densities, and ratio (None
   when the ring saw no effort — no number rather than infinity), a total,
   the cutoff year, the source, and caveats naming the UK exception, the
   ring's non-matched-control status, midwater contamination, and AIS growth.
4. **The map layer is categorical**: a faint fill plus a dashed outline,
   labeled with source and license in the legend, toggleable, pixel-tested
   (Blind spot B) over a real farm. Color still encodes only measured
   quantities — the zone fill is a boundary, and the legend says so.
5. **Storytelling constraint.** "Trawling stops at the farm boundary" may be
   said only where the measured ratio for that country supports it; the UK's
   ratio is shown beside the others so the exception is visible, not hidden.

**Consequences.** (a) The atlas gains its first reference-zone layer and an
inside/outside instrument the validation spike can reuse. (b) Each new run
needs `run_zone_contrasts` (idempotent) — DEPLOY.md step 2c. (c) The ring is a
comparison area, not a control; a matched-control design (depth, sediment,
distance to port) is future work and is said so on the panel. (d) Areas in
this feature are PostGIS ellipsoidal (geography); the footprint's cell areas
are spherical — each metric is internally consistent, and they are never
mixed (they differ by ~0.4 %).

**Amendment 2026-09-14 (complete series).** With all thirteen years loaded,
the UK ratio reads 0.48 / 0.26 / 0.10 for 2021–2023 and 0.81 for 2024: the
"giant farms entered the set" reading in the context above was an
interpretation of a single year and is withdrawn; 2024 is an outlier with an
unresolved cause (SCIENCE_BASIS "Reference zones"). The decision stands —
per-country, per-year, never one number — and this is why.

---

## 2026-12-31 — ADR-0019: An ignored vulnerability needs a reason and a daily recheck

**Context.** The `pip-audit` gate (ADR-0006) failed on CVE-2026-137940 in
Pillow 13.0.0, the newest release, with no fix published. The flaw is in
`ImageMath`, which we never use, and Pillow is a dev-only dependency. A gate
that stays red for something nobody can fix teaches people to ignore it; an
ignore nobody revisits outlives its reason.

**Decision.**

1. Exceptions live in one file, `.github/vuln-exceptions.toml`, each with an
   id, package, date, and reason. The CI gate ignores exactly those.
2. An entry is allowed only while no fixed release exists and the reason
   explains why it cannot hurt us. If a fix exists, upgrade instead.
3. `.github/workflows/vuln-recheck.yml` audits a fresh install without the
   exceptions, daily and on every push to main, and opens one issue when an
   entry has a fix or is no longer reported.
4. A package the audit did not examine is an error, never "resolved".

**Consequences.** (a) The gate stays strict for everything else. (b) Removing
an exception is still a human's pull request; the workflow only says when.
(c) GitHub disables scheduled workflows in public repositories after 60 days
without activity. The push trigger covers the next merge, but the schedule
must then be re-enabled by hand in the Actions tab.

---

## 2026-12-31 — ADR-0020: Pinned versions, and nothing publishes without CI

**Context.** Three of the project's first four CI failures were not our code:
a ruff release (2026-08-14, ADR-0007), an affine release (2026-09-07), and a
Pillow advisory (2026-12-31). ADR-0004 and ADR-0007 left versions open to
follow the latest; the cost was failures landing in unrelated pull requests.
Separately, the site published on every push to main without waiting for CI,
and six CI runs on main were cancelled by the next merge.

**Decision.**

1. `constraints.txt` pins every installed package. CI, the site build, and the
   image all install with it, and CI fails on an installed package it does not
   list. `pyproject.toml` keeps its open ranges: they say what we need.
   This supersedes the unpinned stance of ADR-0007.
2. Dependabot proposes updates weekly, grouped, through a pull request.
3. Publishing is a job of the CI workflow that needs every other job, on main
   only. Main's running checks are never cancelled.
4. `tools/pre_push.py` runs as an opt-in git hook. It replaces two written
   rules that were each broken twice: check the branch's pull request before
   any push, and never hide a gate's exit code.

**Consequences.** (a) A new advisory can still turn the audit gate red; that
is its job, and ADR-0019 covers the case with no fix. (b) Build tools fetched
in isolation (setuptools) are not pinned. (c) Every merge to main republishes,
documentation included; it costs a minute and keeps the rule simple. (d) If two
merges queue behind a running check, only the newest of them is checked.

---

## 2026-12-31 — ADR-0021: The public atlas is a static site

**Context.** The Docker Compose stack needs a server that is always on, and
there is no budget for one. New data arrives a year at a time. The spike
(docs/STATIC_SPIKE.md) measured that all thirteen years fit on GitHub Pages.

**Decision.**

1. The public atlas is plain files, written by `python -m carbon_atlas
   export-static` and hosted on GitHub Pages. PostGIS and Django stay as the
   pipeline, the local app, and the source of every exported answer.
2. JSON files are the API's own responses, saved. Cell details and drawn areas
   are answered in the browser from each cell's exact stored values.
3. That repeats one formula in JavaScript, the bounded disturbed carbon
   (ADR-0014). The live API is its test oracle. No preset arithmetic is
   repeated: a box's CO2 is the region's own figure, scaled.
4. Exported data is a release asset, never committed, and its checksum is.
   Publishing refuses data that does not match.

**Consequences.** (a) Hosting costs nothing, and no server can go down or be
attacked. (b) New data needs an export and a new release by hand; page changes
publish themselves. (c) The server stack stays in the repository, tested but
not in use. (d) Anything that must accept input from visitors would need a
server, and a new decision.
