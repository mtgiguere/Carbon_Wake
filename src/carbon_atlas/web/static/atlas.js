/* Trawl Carbon Atlas map page (ADR-0015, ADR-0016).
 *
 * Visual-honesty rules this file implements (docs/SHOWCASE_SPIKE.md §3):
 * color encodes measured hours per km2 only; unmapped cells get their own
 * distinct treatment (never the ocean background — unknown is not zero); the
 * effort layer label and full attribution stack render on the page; the
 * estimate's RANGE is the default view; every run is titled and priced with
 * its own year (ADR-0016).
 *
 * Test hooks (the Blind-spot-B pixel and behavior tests drive these):
 *   window.__atlasIdle              — true once the map has fully rendered
 *   window.__atlas.map              — the MapLibre map
 *   window.__atlas.hasOverlay       — overlay layers exist
 *   window.__atlas.runs             — every run the site knows
 *   window.__atlas.data             — {cell(run, key), area(run, box)}: live or from files
 *   window.__atlas.currentRun       — the run being displayed
 *   window.__atlas.estimate         — the estimate on the panel (region, or the drawn area's)
 *   window.__atlas.regionEstimate   — the current run's whole-region estimate
 *   window.__atlas.area             — {bbox, estimate} for the drawn box, or null
 *   window.__atlas.footprint        — the cumulative-footprint payload (null: none computed)
 *   window.__atlas.zones            — the wind-farm zones GeoJSON payload (count may be 0)
 *   window.__atlas.zoneContrast     — the current run's zone contrast (null: not measured)
 *   window.__atlas.setZonesVisible(bool)
 *   window.__atlas.setOverlayVisible(bool)
 * ?year=2012&cell=5390,764 opens that year at that cell (IDEAS.md #7); the
 * page keeps both current as the visitor clicks, so the address is shareable.
 * ?basemap=none renders without the external basemap so tests exercise OUR
 * layers with zero third-party network dependence.
 */

(function () {
  "use strict";

  var params = new URLSearchParams(window.location.search);
  var statusBox = document.getElementById("status");

  /* ---------- where the data comes from ---------- */

  // The exported site (docs/STATIC_SPIKE.md) is plain files under any path:
  // the same responses, saved as .json beside the page.
  var isStatic = document.documentElement.hasAttribute("data-static");

  // Where an API answer lives: a saved file on the static site, the server otherwise.
  function api(path) {
    return isStatic ? "api/" + path + ".json" : "/api/" + path + "/";
  }

  // Static tiles are stored gzipped and most file hosts do not say so, so the
  // page unpacks them itself, unless a host already did (the magic bytes tell).
  function unpack(buffer) {
    var head = new Uint8Array(buffer, 0, Math.min(2, buffer.byteLength));
    if (head[0] !== 0x1f || head[1] !== 0x8b) return Promise.resolve(buffer);
    var stream = new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip"));
    return new Response(stream).arrayBuffer();
  }

  // Each run ships the list of its tiles; one not listed is empty sea, and is
  // never requested. A listed tile that fails to load is an error, not sea.
  var tileIndexes = {};

  // The set of tiles a run has, fetched once; a failed fetch is tried again.
  function tileIndex(runId) {
    if (!tileIndexes[runId]) {
      tileIndexes[runId] = fetch(api("runs/" + runId + "/tiles"))
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
        .then(function (keys) { return new Set(keys); });
      tileIndexes[runId].catch(function () { delete tileIndexes[runId]; });
    }
    return tileIndexes[runId];
  }

  if (isStatic) {
    maplibregl.addProtocol("atlas", function (request, abort) {
      var parts = request.url.replace("atlas://", "").split("/");
      var runId = parts.shift(), key = parts.join("/");
      return tileIndex(runId).then(function (index) {
        if (!index.has(key)) return { data: new ArrayBuffer(0) };
        return fetch("api/runs/" + runId + "/tiles/" + key + ".mvt.gz", { signal: abort.signal })
          .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.arrayBuffer(); })
          .then(unpack)
          .then(function (data) { return { data: data }; });
      });
    });
  }

  // A response's JSON; an error status is a failure, never an empty answer.
  function json(response) {
    if (!response.ok) throw new Error("HTTP " + response.status);
    return response.json();
  }

  // The two questions a visitor can ask: one cell, one box. The API answers
  // them live; cells.js answers them the same way from files.
  var data = isStatic ? window.AtlasCells({
    json: function (path) { return fetch(api(path)).then(json); },
    bytes: function (path) {
      return fetch("api/" + path)
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.arrayBuffer(); })
        .then(unpack);
    },
  }) : {
    cell: function (run, key) {
      return fetch("/api/runs/" + run.id + "/cell/?cell=" + encodeURIComponent(key))
        .then(function (r) {
          if (!r.ok && r.status !== 400 && r.status !== 404) throw new Error("HTTP " + r.status);
          return r.json().then(function (body) { return { status: r.status, body: body }; });
        });
    },
    area: function (run, box) {
      var query = [box.lon_min, box.lat_min, box.lon_max, box.lat_max].join(",");
      return fetch("/api/runs/" + run.id + "/estimate/?bbox=" + query).then(json);
    },
  };

  /* ---------- helpers ---------- */

  // A new element. Text is set as text, never as HTML.
  function el(tag, text, attrs) {
    var node = document.createElement(tag);
    if (text) node.textContent = text;
    if (attrs) Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }

  // A mass in t, kt or Mt, to three significant digits.
  function tonnes(kg) {
    var t = kg / 1000.0;
    if (t >= 1e6) return (t / 1e6).toPrecision(3) + " Mt";
    if (t >= 1e3) return (t / 1e3).toPrecision(3) + " kt";
    return t.toLocaleString("en-US", { maximumSignificantDigits: 3 }) + " t";
  }

  // Compact units alone once hid a 1000x disagreement behind one letter
  // (3.98 kt vs 3.98 Mt — same digits). The exact tonne count with thousands
  // separators makes the order of magnitude impossible to miss.
  function exactTonnes(kg) {
    return Math.round(kg / 1000.0).toLocaleString("en-US") + " t";
  }

  // A CO2 mass with its uncertainty, and the exact tonnes when it is large.
  function co2Text(quantity) {
    var text = tonnes(quantity.mean_kg) + " ± " + tonnes(quantity.uncertainty_kg);
    if (quantity.mean_kg >= 1e6) text += " (" + exactTonnes(quantity.mean_kg) + ")";
    return text;
  }

  // Everyday-unit anchors (backlog #6): two significant figures — a familiar
  // scale, never a precise-looking count — with the uncertainty alongside in
  // the same unit. The server computes the counts and ships each with its
  // citation and its "for scale only" basis; this only formats them.
  function unitsText(n) {
    var rounded = Number(n.toPrecision(2));
    return rounded >= 1000 ? Math.round(rounded).toLocaleString("en-US") : String(rounded);
  }

  // An everyday-unit count with its uncertainty.
  function anchorCountText(anchor) {
    return unitsText(anchor.mean_units) + " ± " + unitsText(anchor.uncertainty_units);
  }

  /* ---------- the map ---------- */

  // The ?basemap=none background: a plain sea, nothing fetched.
  function blankStyle() {
    return {
      version: 8,
      sources: {},
      layers: [{ id: "bg", type: "background", paint: { "background-color": "#dfe8ee" } }],
    };
  }

  var map = new maplibregl.Map({
    container: "map",
    style: params.get("basemap") === "none"
      ? blankStyle()
      : "https://tiles.openfreemap.org/styles/positron",
    center: [4.0, 55.5],
    zoom: 5.2,
    attributionControl: { compact: false },
  });

  // A run's cells as a tile source: the overlay's, and the tour's.
  function cellSource(runId) {
    return {
      type: "vector",
      tiles: [isStatic
        ? "atlas://" + runId + "/{z}/{x}/{y}"
        : window.location.origin + "/api/runs/" + runId + "/tiles/{z}/{x}/{y}.mvt"],
      minzoom: 0,
      maxzoom: isStatic ? 8 : 14,  // static cell tiles stop at z8 and overzoom
    };
  }

  // Hours per km2 of seabed, so one ramp is honest at every zoom — low-zoom
  // tiles are 0.1-degree aggregates, high-zoom tiles are the 0.01-degree
  // cells, and both carry their true area.
  var densityColor = [
    "interpolate",
    ["linear"],
    ["/", ["get", "fishing_hours"], ["get", "area_km2"]],
    0, "#fee08b",
    20, "#f46d43",
    80, "#a50026",
  ];

  // Takes the displayed run's cells off the map.
  function removeOverlay() {
    ["cells-mapped", "cells-unmapped"].forEach(function (id) {
      if (map.getLayer(id)) map.removeLayer(id);
    });
    if (map.getSource("cells")) map.removeSource("cells");
  }

  // Draws a run's cells, replacing the last run's. Unmapped cells are their own
  // grey layer: no carbon value is not a low one.
  function addOverlay(runId) {
    removeOverlay();
    map.addSource("cells", cellSource(runId));
    map.addLayer({
      id: "cells-unmapped",
      type: "fill",
      source: "cells",
      "source-layer": "cells",
      filter: ["!", ["to-boolean", ["get", "mapped"]]],
      paint: { "fill-color": "#9aa5ad", "fill-opacity": 0.55 },
    });
    map.addLayer({
      id: "cells-mapped",
      type: "fill",
      source: "cells",
      "source-layer": "cells",
      filter: ["to-boolean", ["get", "mapped"]],
      paint: { "fill-color": densityColor, "fill-opacity": 0.75 },
    });
    // Reference zones stay on top of the effort cells across run switches.
    if (map.getLayer("zones-fill")) { map.moveLayer("zones-fill"); map.moveLayer("zones-outline"); }
    if (map.getLayer("cell-outline")) map.moveLayer("cell-outline");
    window.__atlas.hasOverlay = true;
  }

  /* ---------- reference zones: offshore wind farms (ADR-0018) ---------- */

  // Draws the wind farms and shows their on/off control.
  function addZones(collection) {
    map.addSource("zones", { type: "geojson", data: collection });
    // A faint categorical fill (this is a ZONE, not a measured quantity —
    // the legend says so) plus a dashed outline that survives any zoom.
    map.addLayer({
      id: "zones-fill", type: "fill", source: "zones",
      paint: { "fill-color": "#1b4f72", "fill-opacity": 0.15 },
    });
    map.addLayer({
      id: "zones-outline", type: "line", source: "zones",
      paint: { "line-color": "#1b4f72", "line-width": 2, "line-dasharray": [2, 1.5] },
    });
    var toggle = document.getElementById("zones-toggle");
    toggle.addEventListener("change", function () { window.__atlas.setZonesVisible(toggle.checked); });
    document.getElementById("zones-control").hidden = false;
    // The farms may arrive after a tour has started; it shows them when it ends.
    if (document.body.classList.contains("touring")) window.__atlas.setZonesVisible(false);
  }

  window.__atlas = {
    map: map,
    data: data,
    runs: [],
    years: [],                 // loaded years, oldest first
    runForYear: null,          // (year) -> the run shown for it
    selectYear: null,          // (year) -> show it, slider and all
    el: el,
    co2Text: co2Text,
    unitsText: unitsText,
    cellSource: cellSource,
    densityColor: densityColor,
    hasOverlay: false,
    currentRun: null,
    estimate: null,
    regionEstimate: null,
    area: null,
    setOverlayVisible: function (visible) {
      var value = visible ? "visible" : "none";
      ["cells-mapped", "cells-unmapped"].forEach(function (id) {
        if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", value);
      });
    },
    setZonesVisible: function (visible) {
      var value = visible ? "visible" : "none";
      ["zones-fill", "zones-outline"].forEach(function (id) {
        if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", value);
      });
    },
  };

  // Settles once a run is on the map; the tour starts from there.
  var markReady;
  window.__atlas.ready = new Promise(function (resolve) { markReady = resolve; });

  map.on("idle", function () { window.__atlasIdle = true; });
  map.on("render", function () { window.__atlasIdle = false; });

  /* ---------- the estimate panel ---------- */

  var presetStops = [];

  // The panel's default view: both ends of the published range, never one number.
  function renderRange() {
    var estimate = window.__atlas.estimate;
    var box = document.getElementById("estimate-range");
    box.replaceChildren();
    var byKey = {};
    estimate.estimates.forEach(function (e) { byKey[e.preset.key] = e; });
    var low = byKey[estimate.range.low.preset_key];
    var high = byKey[estimate.range.high.preset_key];
    function endText(entry) {
      // The derived/quoted flag comes from the preset's `derivation`; a label
      // that already says "inferred" must not be stuttered "(inferred) (inferred)".
      var flag = entry.preset.derivation && !/inferred/i.test(entry.preset.label)
        ? " (inferred)" : "";
      return co2Text(entry.aqueous_co2) + " — " + entry.preset.label + flag;
    }
    var scope = estimate.area ? "Your area — first-year aqueous CO₂, " : "First-year aqueous CO₂, ";
    box.appendChild(el("strong", scope + estimate.effort_year + " (mapped effort only)"));
    if (estimate.area) {
      box.appendChild(
        el("div", "your box rests on " + estimate.area.cells_mapped.toLocaleString("en-US") +
          " mapped cells; " + estimate.area.cells_unmapped.toLocaleString("en-US") +
          " unmapped cells (" + Math.round(estimate.area.fishing_hours_unmapped).toLocaleString("en-US") +
          " h) are excluded", { style: "color:#555" })
      );
    }
    box.appendChild(el("div", "low: " + endText(low)));
    box.appendChild(el("div", "high: " + endText(high)));
    // Anchor BOTH ends in the same everyday unit: the range is the message.
    low.anchors.forEach(function (anchor, i) {
      var node = el("div", null, { class: "anchor", style: "color:#555;margin-top:4px" });
      node.appendChild(
        el("div", "As " + anchor.unit_label + ": low ≈ " + anchorCountText(anchor) +
          ", high ≈ " + anchorCountText(high.anchors[i]) + " — the disagreement is the story.")
      );
      node.appendChild(el("div", anchor.basis, { style: "font-size:11px;color:#777" }));
      box.appendChild(node);
    });
    box.appendChild(
      el("div", "disturbed organic carbon: " +
        tonnes(estimate.disturbed_carbon.mean_kg) + " ± " +
        tonnes(estimate.disturbed_carbon.uncertainty_kg), { style: "color:#555" })
    );
    box.hidden = false;
    document.getElementById("preset-detail").hidden = true;
  }

  // One preset's figures, with what its source did and did not claim.
  function renderPreset(entry) {
    var box = document.getElementById("preset-detail");
    box.replaceChildren();
    box.appendChild(el("strong", entry.preset.label));
    box.appendChild(el("div", "aqueous CO₂: " + co2Text(entry.aqueous_co2)));
    box.appendChild(
      el("div", "atmospheric CO₂: " +
        (entry.atmospheric_co2 ? co2Text(entry.atmospheric_co2)
                               : "unknown — not quantified by the source"))
    );
    if (entry.preset.derivation) {
      box.appendChild(el("div", "inferred: " + entry.preset.derivation, { style: "color:#8a5a00" }));
    }
    entry.anchors.forEach(function (anchor) {
      var node = el("div", null, { class: "anchor", style: "color:#555;margin-top:4px" });
      node.appendChild(el("div", "≈ " + anchorCountText(anchor) + " " + anchor.unit_label));
      node.appendChild(el("div", anchor.basis, { style: "font-size:11px;color:#777" }));
      node.appendChild(el("div", anchor.citation, { style: "font-size:11px;color:#777" }));
      box.appendChild(node);
    });
    box.appendChild(
      el("div", (entry.preset.accounts_for_additionality
        ? "credits natural background remineralization (additionality)"
        : "does not credit additionality"), { style: "color:#555" })
    );
    box.appendChild(el("div", entry.preset.citation, { style: "color:#555;font-size:11px" }));
    box.appendChild(
      el("div", "Note: the map's spatial pattern does not change with the preset — " +
        "every cell scales by the same factor; only the magnitude moves.",
        { style: "color:#777;font-size:11px;margin-top:4px" })
    );
    document.getElementById("estimate-range").hidden = true;
    box.hidden = false;
  }

  // Puts an estimate, the region's or a drawn box's, on the panel: its range,
  // caveats and coverage, and the slider over its presets.
  function renderEstimate(estimate) {
    window.__atlas.estimate = estimate;
    if (!estimate.area) window.__atlas.regionEstimate = estimate;
    presetStops = estimate.estimates.slice().sort(function (a, b) {
      return (a.preset.remineralization_fraction - b.preset.remineralization_fraction) ||
             (a.preset.key < b.preset.key ? -1 : 1);
    });
    var slider = document.getElementById("preset-slider");
    slider.min = 0;
    slider.max = presetStops.length - 1;
    slider.value = Math.floor(presetStops.length / 2);

    var list = document.getElementById("caveat-list");
    list.replaceChildren();
    estimate.caveats.forEach(function (caveat) {
      list.appendChild(el("li", caveat, { style: "margin-bottom:4px" }));
    });
    list.appendChild(
      el("li", "coverage: " +
        Math.round(estimate.effort_coverage.fishing_hours_mapped).toLocaleString("en-US") +
        " fishing hours on mapped carbon; " +
        Math.round(estimate.effort_coverage.fishing_hours_unmapped).toLocaleString("en-US") +
        " hours on unmapped seafloor are excluded from this estimate.")
    );

    renderRange();
    document.getElementById("estimate").hidden = false;
  }

  // Wired ONCE — year switches re-render, they must not stack listeners.
  document.getElementById("preset-slider").addEventListener("input", function (event) {
    renderPreset(presetStops[Number(event.target.value)]);
  });
  document.getElementById("show-range").addEventListener("click", renderRange);

  /* ---------- the cumulative footprint (ADR-0017) ---------- */

  // A fraction as a percentage; one decimal below 10 %.
  function pct(fraction) {
    var value = fraction * 100;
    return (value < 10 ? value.toFixed(1) : value.toFixed(0)) + " %";
  }

  // Square meters as whole km².
  function km2(m2) {
    return Math.round(m2 / 1e6).toLocaleString("en-US") + " km²";
  }

  // A coverage claim, never a single number: floor, Poisson union, ceiling,
  // the years and the denominator on the headline; method, comparator, and
  // caveats one gesture away. The server did every division.
  function renderFootprint(fp) {
    var box = document.getElementById("footprint");
    var years = fp.years;
    var span = years.length > 1 ? years[0] + "–" + years[years.length - 1] : String(years[0]);
    var f = fp.mapped_seabed.fraction;
    box.replaceChildren();
    box.appendChild(
      el("strong", "Trawled at least once, " + span + ": ≈ " + pct(f.poisson) +
        " of the mapped seabed")
    );
    box.appendChild(
      el("div", "bracket — floor " + pct(f.lower) + " (largest single year) · ceiling " +
        pct(f.upper) + " (years never overlapping); headline = random-placement union across " +
        years.length + (years.length === 1 ? " year" : " years"), { style: "color:#555" })
    );
    box.appendChild(
      el("div", "denominator: " + km2(fp.mapped_seabed_area_m2) +
        " of carbon-mapped seabed (Diesing 2021). A coverage claim, independent of any CO₂ preset.",
        { style: "font-size:11px;color:#777" })
    );
    var details = el("details", null, { style: "margin-top:4px" });
    details.appendChild(el("summary", "method, comparator & caveats", { style: "cursor:pointer" }));
    details.appendChild(
      el("div", "per year: " + years.map(function (y) {
        return y + " " + pct(fp.per_year_mapped_fraction[String(y)]);
      }).join(", "), { style: "font-size:11px;color:#555;margin-top:4px" })
    );
    details.appendChild(el("div", fp.method.description, { style: "font-size:11px;color:#555;margin-top:4px" }));
    details.appendChild(el("div", fp.method.citation, { style: "font-size:11px;color:#555;margin-top:4px" }));
    details.appendChild(
      el("div", "Published comparator: " + fp.method.published_comparator,
        { style: "font-size:11px;color:#555;margin-top:4px" })
    );
    var list = el("ul", null, { style: "margin:6px 0 0 16px;padding:0;font-size:11px;color:#555" });
    fp.caveats.forEach(function (caveat) { list.appendChild(el("li", caveat, { style: "margin-bottom:3px" })); });
    details.appendChild(list);
    box.appendChild(details);
    box.hidden = false;
  }

  fetch(api("footprint"))
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (fp) {
      window.__atlas.footprint = fp;
      if (fp) renderFootprint(fp);
    })
    .catch(function () { window.__atlas.footprint = null; });

  /* ---------- the zone contrast line (ADR-0018) ---------- */

  // Hours per km², to two decimals.
  function density(value) { return value.toFixed(2) + " h/km²"; }

  // How many farms a row covers, and how many it could not measure.
  function farmsText(row) {
    var text = row.farms + (row.farms === 1 ? " farm" : " farms");
    if (row.farms_without_year) {
      text += " (" + row.farms_without_year + " with unknown commissioning year, not measured)";
    }
    return text;
  }

  // Inside against ring, with the ratio only when there is one.
  function contrastText(row) {
    if (row.inside_density === null) return "no farm measurable";
    var text = "inside " + density(row.inside_density) + " vs ring " + density(row.ring_density);
    if (row.ratio === null) return text + " — no effort in the surrounding ring, so no ratio";
    return text + " — ratio " + row.ratio.toFixed(2);
  }

  // The wind-farm comparison for the run on screen; hidden when not measured.
  function renderZoneContrast(zc) {
    var box = document.getElementById("zone-contrast");
    box.replaceChildren();
    if (!zc) { box.hidden = true; return; }
    box.appendChild(
      el("strong", "Trawling inside wind farms vs their " + Math.round(zc.ring_width_m / 1000) +
        " km surroundings, " + zc.effort_year)
    );
    box.appendChild(
      el("div", "farms commissioned by " + zc.cutoff_year + "; density over the FULL zone area, " +
        "zero-effort parts included", { style: "font-size:11px;color:#777" })
    );
    box.appendChild(el("div", "all countries: " + farmsText(zc.total) + " — " + contrastText(zc.total)));
    var list = el("ul", null, { style: "margin:4px 0 0 16px;padding:0;color:#555" });
    zc.countries.forEach(function (row) {
      list.appendChild(el("li", row.country + ": " + farmsText(row) + " — " + contrastText(row)));
    });
    box.appendChild(list);
    var details = el("details", null, { style: "margin-top:4px" });
    details.appendChild(el("summary", "what this contrast is not", { style: "cursor:pointer" }));
    var caveats = el("ul", null, { style: "margin:6px 0 0 16px;padding:0;font-size:11px;color:#555" });
    zc.caveats.forEach(function (c) { caveats.appendChild(el("li", c, { style: "margin-bottom:3px" })); });
    details.appendChild(caveats);
    details.appendChild(el("div", zc.source, { style: "font-size:11px;color:#777;margin-top:4px" }));
    box.appendChild(details);
    box.hidden = false;
  }

  /* ---------- draw your own area (IDEAS.md #1) ---------- */

  var drawing = false;
  var dragStart = null;
  var runStatus = "";  // the run's own status line, restored after draw-mode prompts

  // The rectangle between two corners, dragged in any direction.
  function boxGeoJSON(a, b) {
    var w = Math.min(a.lng, b.lng), e = Math.max(a.lng, b.lng);
    var s = Math.min(a.lat, b.lat), n = Math.max(a.lat, b.lat);
    return { type: "Feature", properties: {}, geometry: { type: "Polygon",
      coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } };
  }

  // Draws the visitor's box, or clears it when given null.
  function setBox(feature) {
    var data = feature ? { type: "FeatureCollection", features: [feature] }
                       : { type: "FeatureCollection", features: [] };
    if (map.getSource("area-box")) { map.getSource("area-box").setData(data); return; }
    map.addSource("area-box", { type: "geojson", data: data });
    map.addLayer({ id: "area-box-fill", type: "fill", source: "area-box",
      paint: { "fill-color": "#000000", "fill-opacity": 0.08 } });
    map.addLayer({ id: "area-box-outline", type: "line", source: "area-box",
      paint: { "line-color": "#111111", "line-width": 2.5 } });
  }

  // Gives dragging back to the map.
  function exitDrawMode() {
    drawing = false;
    dragStart = null;
    map.dragPan.enable();
    map.getCanvas().style.cursor = "";
  }

  var askedBox = null;  // the box on screen, answered or not; null for the whole region

  // Answers can arrive out of order. One for a year or box no longer on screen
  // is dropped, so a figure never stands beside a map it does not describe.
  function fetchAreaEstimate(run, bbox) {
    askedBox = bbox;
    function outdated() { return bbox !== askedBox || run !== window.__atlas.currentRun; }
    return data.area(run, bbox)
      .then(function (estimate) {
        if (outdated()) return;
        window.__atlas.area = { bbox: bbox, estimate: estimate };
        renderEstimate(estimate);
        document.getElementById("clear-area").hidden = false;
        statusBox.textContent = runStatus;
      })
      .catch(function (error) {
        if (!outdated()) statusBox.textContent = "failed to load area estimate: " + error;
      });
  }

  document.getElementById("draw-area").addEventListener("click", function () {
    drawing = true;
    map.dragPan.disable();
    map.getCanvas().style.cursor = "crosshair";
    statusBox.textContent = "drag a box on the map to estimate that area";
  });

  document.getElementById("clear-area").addEventListener("click", function () {
    window.__atlas.area = null;
    askedBox = null;
    setBox(null);
    document.getElementById("clear-area").hidden = true;
    if (window.__atlas.regionEstimate) renderEstimate(window.__atlas.regionEstimate);
  });

  var gestureDraws = false;  // the click that ends a draw gesture is not a cell pick

  map.on("mousedown", function (event) {
    gestureDraws = drawing;
    if (!drawing) return;
    dragStart = event.lngLat;
    setBox(boxGeoJSON(dragStart, dragStart));
  });
  map.on("mousemove", function (event) {
    if (!drawing || !dragStart) return;
    setBox(boxGeoJSON(dragStart, event.lngLat));
  });
  map.on("mouseup", function (event) {
    if (!drawing || !dragStart) return;
    var start = map.project(dragStart), end = event.point;
    var degenerate = Math.abs(end.x - start.x) < 3 || Math.abs(end.y - start.y) < 3;
    var box = boxGeoJSON(dragStart, event.lngLat);
    exitDrawMode();
    if (degenerate) { setBox(null); statusBox.textContent = runStatus; return; }
    setBox(box);
    var ring = box.geometry.coordinates[0];
    var bbox = { lon_min: ring[0][0], lat_min: ring[0][1], lon_max: ring[2][0], lat_max: ring[2][1] };
    fetchAreaEstimate(window.__atlas.currentRun, bbox);
  });

  /* ---------- cell permalinks (IDEAS.md #7) ---------- */

  var selectedCell = null;  // "lat_index,lon_index" of the open cell, or null
  var cellPopup = null;
  var cellRequest = 0;      // only the newest request may render

  // A message about the link that was opened; empty text hides it.
  function showNotice(text) {
    var box = document.getElementById("link-notice");
    box.textContent = text || "";
    box.hidden = !text;
  }

  // The address always names what is on screen: the year, and the open cell.
  function writeUrl() {
    var query = new URLSearchParams(window.location.search);
    query.set("year", window.__atlas.currentRun.effort_year);
    if (selectedCell) query.set("cell", selectedCell); else query.delete("cell");
    window.history.replaceState(
      null, "", "?" + query.toString().replace(/%2C/g, ",") + window.location.hash);
  }

  // Outlines the open cell, or clears the outline when given null.
  function setOutline(bounds) {
    var data = { type: "FeatureCollection", features: bounds ? [boxGeoJSON(
      { lng: bounds.lon_min, lat: bounds.lat_min }, { lng: bounds.lon_max, lat: bounds.lat_max })] : [] };
    if (map.getSource("cell-outline")) { map.getSource("cell-outline").setData(data); return; }
    map.addSource("cell-outline", { type: "geojson", data: data });
    map.addLayer({ id: "cell-outline", type: "line", source: "cell-outline",
      paint: { "line-color": "#111111", "line-width": 3 } });
  }

  // Takes the popup down without treating it as the visitor closing the cell.
  function removePopup() {
    var old = cellPopup;
    cellPopup = null;  // first, so its close event is not taken for the visitor's
    if (old) old.remove();
  }

  // Closes the open cell, and drops any answer still on its way.
  function closeCell() {
    cellRequest += 1;
    removePopup();
    setOutline(null);
    selectedCell = null;
  }

  // Hours, to three significant digits.
  function hoursText(hours) {
    return hours.toLocaleString("en-US", { maximumSignificantDigits: 3 }) + " h";
  }

  // The popup for one cell; `missing` says why there are no figures to show.
  function cellContent(key, year, cell, missing) {
    var box = el("div", null, { class: "cell-popup" });
    box.appendChild(el("strong", "Cell " + key + ", " + year));
    if (!cell) { box.appendChild(el("div", missing)); return box; }
    box.appendChild(el("div", "trawling: " + hoursText(cell.fishing_hours) + " (" +
      cell.fishing_hours_per_km2.toLocaleString("en-US", { maximumSignificantDigits: 3 }) + " h/km²)"));
    box.appendChild(el("div", Object.keys(cell.fishing_hours_by_gear).map(function (gear) {
      return gear.replace(/_/g, " ") + " " + hoursText(cell.fishing_hours_by_gear[gear]);
    }).join(" · "), { class: "fine" }));
    box.appendChild(el("div", cell.mapped
      ? "seafloor organic carbon: " + cell.oc_density.mean.toFixed(2) + " ± " +
        cell.oc_density.uncertainty.toFixed(2) + " kg/m³"
      : "seafloor organic carbon: unmapped here — unknown, not zero"));
    box.appendChild(el("div", "Effort layer: " + cell.effort_layer_label,
      { class: "fine", style: "margin-top:4px" }));
    box.appendChild(el("div", "Effort: " + cell.effort_source, { class: "fine" }));
    box.appendChild(el("div", "Carbon: " + cell.carbon_source, { class: "fine" }));
    return box;
  }

  // The corners, in degrees, of the cell a key names.
  function boundsOf(key) {
    var index = key.split(",").map(Number);
    return { lat_min: index[0] / 100, lat_max: (index[0] + 1) / 100,
             lon_min: index[1] / 100, lon_max: (index[1] + 1) / 100 };
  }

  // Brings a point into view, close enough to see a single cell.
  function centerOn(point) {
    // Center within the part of the map the panel leaves free, when there is one.
    var panel = document.getElementById("panel").getBoundingClientRect();
    var shift = window.innerWidth > 2 * panel.right ? panel.right / 2 : 0;
    map.easeTo({ center: point, zoom: Math.max(11, map.getZoom()), offset: [shift, 0], duration: 0 });
  }

  // The server is the one judge of a cell key: 400 is a broken link, 404 a
  // real cell with no recorded effort, which still opens and says so.
  function openCell(key, fromLink) {
    var run = window.__atlas.currentRun;
    var request = ++cellRequest;
    selectedCell = key;  // from the click on, so a year change mid-request keeps the pick
    return data.cell(run, key)
      .then(function (answer) {
        if (request !== cellRequest) return;
        if (answer.status === 400) {
          closeCell();
          showNotice("This link's cell could not be opened: " + answer.body.detail);
          return;
        }
        var bounds = boundsOf(key);
        var center = [(bounds.lon_min + bounds.lon_max) / 2, (bounds.lat_min + bounds.lat_max) / 2];
        var found = answer.status === 200 ? answer.body : null;
        removePopup();
        setOutline(bounds);
        if (fromLink) centerOn(center);
        var popup = new maplibregl.Popup({ closeOnClick: false, maxWidth: "320px", offset: 26 })
          .setLngLat(center)
          .setDOMContent(cellContent(key, run.effort_year, found, answer.body.detail))
          .addTo(map);
        popup.on("close", function () {
          if (popup !== cellPopup) return;
          cellPopup = null;
          closeCell();
          writeUrl();
        });
        cellPopup = popup;
        writeUrl();
      })
      .catch(function (error) {
        if (request !== cellRequest) return;
        closeCell();
        showNotice("Failed to load cell " + key + ": " + error.message);
      });
  }

  map.on("click", function (event) {
    if (gestureDraws || !window.__atlas.hasOverlay) return;
    var hit = map.queryRenderedFeatures(event.point, { layers: ["cells-mapped", "cells-unmapped"] })[0];
    showNotice(null);
    statusBox.textContent = runStatus;
    if (!hit) {
      closeCell();
      writeUrl();
    } else if (hit.properties.lat_index === undefined) {
      statusBox.textContent = "zoom in to pick a single cell — at this zoom each square sums many cells";
    } else {
      openCell(hit.properties.lat_index + "," + hit.properties.lon_index, false);
    }
  });

  /* ---------- runs and the year axis ---------- */

  // Show a run: its tiles at once, its figures when they arrive, unless the
  // visitor has moved to another year by then.
  function selectRun(run) {
    window.__atlas.currentRun = run;
    function outdated() { return run !== window.__atlas.currentRun; }
    addOverlay(run.id);
    runStatus =
      run.effort_year + ", run " + run.id + ": " +
      run.cells_mapped.toLocaleString("en-US") + " cells on mapped carbon, " +
      run.cells_unmapped.toLocaleString("en-US") +
      " on unmapped seafloor (shown grey — unknown, not zero)";
    statusBox.textContent = runStatus;
    fetch(api("runs/" + run.id + "/estimate"))
      .then(json)
      .then(function (estimate) {
        if (outdated()) return;
        window.__atlas.regionEstimate = estimate;
        if (askedBox) return fetchAreaEstimate(run, askedBox);
        renderEstimate(estimate);
      })
      .catch(function (error) {
        if (!outdated()) statusBox.textContent = "failed to load estimate: " + error;
      });
    fetch(api("runs/" + run.id + "/zone-contrast"))
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (zc) {
        if (outdated()) return;
        window.__atlas.zoneContrast = zc;
        renderZoneContrast(zc);
      });
  }

  // Sets up the year slider, then opens the year and cell the address asks for.
  function wireYears(runs) {
    // One run per year on the axis (the newest run wins a duplicate year).
    var byYear = {};
    runs.forEach(function (run) {
      if (!(run.effort_year in byYear) || run.id > byYear[run.effort_year].id) {
        byYear[run.effort_year] = run;
      }
    });
    var years = Object.keys(byYear).map(Number).sort(function (a, b) { return a - b; });
    var newest = byYear[years[years.length - 1]];
    var askedYear = params.get("year");
    var yearLoaded = askedYear === null || Object.prototype.hasOwnProperty.call(byYear, askedYear);
    var initial = askedYear !== null && yearLoaded ? byYear[askedYear] : newest;

    if (years.length > 1) {
      var slider = document.getElementById("year-slider");
      var label = document.getElementById("year-label");
      slider.min = 0;
      slider.max = years.length - 1;
      slider.value = years.indexOf(initial.effort_year);
      label.textContent = String(initial.effort_year);
      slider.addEventListener("input", function () {
        var run = byYear[years[Number(slider.value)]];
        label.textContent = String(run.effort_year);
        selectRun(run);
        showNotice(null);
        writeUrl();
        if (selectedCell) openCell(selectedCell, false);
      });
      document.getElementById("year-control").hidden = false;
    }
    window.__atlas.years = years;
    window.__atlas.runForYear = function (year) { return byYear[year]; };
    window.__atlas.selectYear = function (year) {
      if (window.__atlas.currentRun.effort_year === year) return;
      var slider = document.getElementById("year-slider");
      slider.value = years.indexOf(year);
      slider.dispatchEvent(new Event("input"));
    };
    selectRun(initial);
    markReady();
    if (!yearLoaded) {
      // Another year's numbers must not stand in for the ones the link named.
      showNotice("This link asks for year " + askedYear + ", which is not loaded (available: " +
        years.join(", ") + "). Showing " + initial.effort_year + " instead" +
        (params.has("cell") ? "; the linked cell was not opened." : "."));
    } else if (params.has("cell")) {
      openCell(params.get("cell"), true);
    }
  }

  // On a phone the panel folds to its title so the map can be seen.
  var panelToggle = document.getElementById("panel-toggle");
  panelToggle.addEventListener("click", function () {
    var open = document.getElementById("panel").classList.toggle("open");
    panelToggle.setAttribute("aria-expanded", String(open));
    panelToggle.textContent = open ? "Hide" : "Details";
  });

  map.on("load", function () {
    fetch(api("zones/wind-farms"))
      .then(function (r) { return r.json(); })
      .then(function (collection) {
        window.__atlas.zones = collection;
        if (collection.count > 0) addZones(collection);
      })
      .catch(function (error) { statusBox.textContent = "failed to load reference zones: " + error; });
    fetch(api("runs"))
      .then(function (r) { return r.json(); })
      .then(function (body) {
        if (!body.runs.length) {
          statusBox.textContent = "no ETL runs in the database yet";
          return;
        }
        window.__atlas.runs = body.runs;
        wireYears(body.runs);
      })
      .catch(function (error) { statusBox.textContent = "failed to load runs: " + error; });
  });
})();
