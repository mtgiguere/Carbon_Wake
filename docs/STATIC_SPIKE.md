# Static hosting spike — can the atlas run with no server?

> Run 2026-12-31. **Answer: yes, on size.** The first slice (the exporter and
> the map running from files) and the second (cell details and area estimates
> in the browser) followed the same day; publishing has not. The owner
> has no budget for a VM; GitHub Pages is free and needs no server.

## Measured (2024, the largest year: 1,231,264 cells)

Read-only against the working database, gzip level 9.

| What | Size |
|---|---|
| Detailed map tiles (z8), every field the API tiles carry today | 25.2 MB |
| Detailed map tiles (z8), only the fields the map draws or clicks | 12.4 MB |
| Zoomed-out tiles (0.1-degree squares) | about 0.5 MB per zoom level |
| Raw effort per cell, exact float64, in 1-degree blocks | 6.9 MB |
| Raw carbon pair per cell, exact, in 1-degree blocks | 4.0 MB |

## Estimated for all 13 years (scaled by 12,829,403 cells)

Slim tiles 129 MB, zoomed-out tiles about 30 MB, effort 72 MB, carbon at most
42 MB (it does not change by year, so storing it once should cost less):
**about 275 MB**, against a reported 1 GB limit for a Pages site.

## Proposed shape

- **PostGIS and Django stay** as the pipeline and the local app. A new
  `python -m carbon_atlas export-static` writes the site (RIGOR rule 7).
- **Precomputed JSON:** runs, presets, region estimates, footprint, zones,
  zone contrasts, written from the same API responses.
- **Slim tiles draw the map; raw blocks answer questions.** Cell links and
  "draw your own area" read the exact stored numbers, not rounded tile data.
- **The area estimate moves to JavaScript.** It is the only science that
  leaves Python, so it needs tests comparing it with the Python core over
  many boxes, to a stated tolerance (the two languages' `exp` may differ in
  the last digit).

## Risks to settle first

1. Pages will not label our compressed files as compressed, so the page must
   decompress them itself. Prove this on a real Pages site early.
2. The current tile query took seconds per tile with 13 years loaded. The
   exporter should build a zoom level in one pass (the z8 pass took 34-46 s).
   This also affects anyone running the VM stack with all years.
3. Tiles are generated files. They should be published as a Pages artifact,
   never committed to the repository's history.
4. GFW data is CC BY-NC: the site stays non-commercial and attributed.
