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

## What it does

For the North Sea, 2012 to 2024, the atlas joins Global Fishing Watch's
satellite-tracked trawling effort to Diesing 2021's map of seafloor organic
carbon, and shows:

- **The disputed CO2 figure as a range**, never one number: each published
  reading with its citation, its uncertainty, and the model's caveats.
- **What is unknown.** Trawled seabed with no carbon value is drawn grey and
  left out of the estimate, and the atlas says how much of it there is.
- **Every year since 2012**, and how much of the mapped seabed has been trawled
  at least once, as a bracket with both biases stated (ADR-0017).
- **Your own area.** Draw a box for that area's range, or click one cell and
  share a link to it.
- **Offshore wind farms**, and the trawling inside them against around them, per
  country and year (ADR-0018).

The public atlas is plain files on GitHub Pages, exported from the full stack
here: PostGIS, Django, and MapLibre (ADR-0021).

**Before citing any number,** read the current scientific status in
[`docs/RIGOR.md`](docs/RIGOR.md) and "Known limitations" in
[`docs/SCIENCE_BASIS.md`](docs/SCIENCE_BASIS.md). The limits include fleet-average
gear widths, midwater trawlers counted in the effort, thin early satellite
coverage, and uncertainty that is a stated convention, not a confidence
interval. They are also served inside every estimate.

**Data licenses:** fishing effort is CC BY-NC 4.0 (non-commercial use only);
carbon and wind farms are CC BY 4.0.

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

The checks every change must pass are in [`CONTRIBUTING.md`](CONTRIBUTING.md).
