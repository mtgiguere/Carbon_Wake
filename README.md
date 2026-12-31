# Trawl Carbon Atlas

**[Open the live atlas](https://mtgiguere.github.io/Carbon_Wake/)**, or go
straight to [the guided tour](https://mtgiguere.github.io/Carbon_Wake/?tour=1).

[![Hours of trawling per square kilometer in the North Sea, 2024, standing as columns](src/carbon_atlas/web/static/social.jpg)](https://mtgiguere.github.io/Carbon_Wake/?tour=1)

A public, interactive tool mapping the overlap between industrial bottom-trawling
grounds and seafloor organic-carbon deposition zones — visualizing a **live,
disputed scientific question** rather than presenting a single settled number.

See [`PROJECT_SPEC.md`](PROJECT_SPEC.md) for the full vision,
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how it's built, and
[`docs/RIGOR.md`](docs/RIGOR.md) for how the project earns — and audits — its
own trust (verification discipline, structural honesty rules, the incident
log, and the current scientific status including known flaws).

## Project principles (read before contributing)

This project optimizes for one thing above features: **a codebase someone can pick
up cold in two years and extend without fear.** In priority order:

1. **Strict TDD.** Every function is written test-first, RED before GREEN. The
   discipline, and the real bugs that earned it, are in [`TDD_CONTRACT.md`](TDD_CONTRACT.md).
   This is not negotiable and not decorative.
2. **A pure science core, isolated from I/O.** The disputed CO2 numbers are
   computed by pure functions with no database, network, or framework anywhere
   near them. They are the most-tested code in the repo.
3. **Documentation as a first-class artifact.** Architecture, decisions, and the
   *why* behind them are written down as we go — see `docs/`.
4. **Honesty about uncertainty.** The tool shows the competing published
   estimates and their range. It never launders a disputed figure into a
   confident one.

## Status (2026-08-24)

The full data spine is working end to end for the v1 region (North Sea):
a year of real Global Fishing Watch effort joins real Diesing 2021 seafloor
carbon in PostGIS, and a read-only API serves the overlap plus the disputed
CO2 estimate as a **cited, attributed range with uncertainty** — for 2012,
spanning the published 1000× disagreement (Hiddink to Sala), with the model's
caveats embedded in every payload.

**Scientific status:** the retrospective's saturation flaw is fixed
(ADR-0014: Poisson footprint bound; the naive model had overstated 2012
disturbed carbon 3.41×). Remaining limitations — fleet-average gear widths,
midwater contamination of the GFW trawler class, uncertainty as a stated
propagation convention rather than a CI, thin 2012 AIS coverage — are listed
in `docs/SCIENCE_BASIS.md` ("Known limitations") and served inside every
estimate payload. See `docs/RIGOR.md` before citing any number.

**2026-09-08:** the map, preset slider, year axis, and production stack are
in; the 2013–2023 backfill is loading; the panel now anchors both ends of the
range in everyday units (car-years, EPA factor) and carries the cumulative
footprint — "fraction of the mapped seabed trawled at least once since 2012"
as a bracket with both biases stated (ADR-0017). **2026-09-10:** offshore
wind farms (EMODnet, CC-BY 4.0) as reference zones, with the trawl-density
contrast inside vs around them measured per country and per year (ADR-0018)
— near-total where fishing is excluded (BE/DE/DK/NL ratios 0.01–0.13 in
2024); the UK's 2024 ratio of 0.81 is a single-year outlier against 0.10–0.48
in 2021–2023, cause unresolved.
Visitors can now draw their own box and get that area's cited range, with the
displacement caveat and the cell count it rests on (IDEAS #1). **2026-09-14:**
all thirteen years 2012–2024 are loaded (the last three via
`python -m carbon_atlas backfill`); the cumulative footprint reads floor
52.9 %, union 61.7 %, ceiling 65.2 % of the mapped seabed. **2026-12-31:** every cell has a shareable link
(`/?cell=5390,764&year=2024`) that opens it with its numbers and sources
(IDEAS #7). The atlas also runs with
no server at all, as plain files on GitHub Pages (docs/STATIC_SPIKE.md).

## Getting started (dev)

```sh
py -3.12 -m venv .venv
./.venv/Scripts/python.exe -m pip install -e ".[dev]" -c constraints.txt   # Windows
# source .venv/bin/activate  &&  pip install -e ".[dev]" -c constraints.txt # POSIX
playwright install chromium   # for the visual (pixel) tests
docker compose up -d          # PostGIS on localhost:5434
pytest
```

To load data (MD5-verified downloads + ETL; see DEPLOY.md step 2b):

```sh
python -m carbon_atlas backfill 2012 2024
```

To look at the map (after a year has been loaded):

```sh
python manage.py runserver    # then open http://localhost:8000/
```

Dependencies are added **only when the module that needs them is built** — so a
fresh checkout at this stage installs just the test toolchain. See
`docs/ARCHITECTURE.md` for why.
