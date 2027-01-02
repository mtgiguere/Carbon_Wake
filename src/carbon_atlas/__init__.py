"""Trawl Carbon Atlas.

A public, honest visualization layer over the *disputed* science of how much CO2
bottom trawling releases from seafloor sedimentary organic carbon.

The pure science, which may import no framework, database or file library:

- ``reactivity``: the disputed part, CO2 from disturbed carbon under each
  published assumption. The most-tested code in the project by design.
- ``effort``, ``carbon``, ``overlap``: the 0.01-degree grid, carbon density with
  its uncertainty, and the join of the two.
- ``disturbance``, ``estimates``, ``footprint``, ``anchors``, ``zones``: disturbed
  carbon, CO2 ranges, cumulative coverage, everyday units, wind farms.

Everything with I/O is layered around it and covered by integration and visual
tests, never by unit tests alone:

- ``ingest``, ``etl``, ``db``: source files into PostGIS.
- ``api``, ``web``: the read-only API and the map page.
- ``static_site``: the same atlas as plain files, which is what is published.
- ``dataops``, ``cli``: verified downloads, and ``python -m carbon_atlas``.

docs/ARCHITECTURE.md has the whole map.
"""

__version__ = "0.0.1"
