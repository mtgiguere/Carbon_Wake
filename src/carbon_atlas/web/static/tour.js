/* The front door and the guided tour (docs/SHOWCASE_SPIKE.md).
 *
 * Choreography only. Every figure shown is read from the atlas's own data at
 * the moment it is shown, colors mean what they mean on the map (hours per
 * km2, grey for unmapped), and column height is that same quantity. Leaving
 * at any step puts the map back.
 *
 * Test hooks: window.__atlas.tour = {settled, filmYear, filmYearsPlayed,
 * showFilmYear(year)}; `settled` names the step whose choreography is done.
 */

(function () {
  "use strict";

  var A = window.__atlas, map = A.map, el = A.el;
  var REPO = "https://github.com/mtgiguere/Carbon_Wake";
  var HOME = { center: [4.0, 55.5], zoom: 5.2, pitch: 0, bearing: 0 };  // the map as it opens
  // The whole sea, moved right of the card where there is room beside it.
  var SEA = { center: window.innerWidth > 800 ? [0.5, 57.4] : [3.5, 56.5],
              zoom: window.innerWidth > 800 ? 4.8 : 4.2, pitch: 0, bearing: 0 };
  var KM_PER_DENSITY = 0.5;  // column height: km drawn per hour/km2
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var intro = document.getElementById("intro");
  var card = document.getElementById("tour");
  var body = document.getElementById("tour-body");
  var next = document.getElementById("tour-next");
  var back = document.getElementById("tour-back");
  var tour = A.tour = { settled: null, filmYear: null, filmYearsPlayed: [], showFilmYear: showFilmYear };

  var density = ["/", ["get", "fishing_hours"], ["get", "area_km2"]];
  var isMapped = ["to-boolean", ["get", "mapped"]];
  var color = ["case", isMapped, A.densityColor, "#9aa5ad"];

  /* ---------- small tools ---------- */

  var at = -1;      // the current step, -1 when not touring
  var visit = 0;    // changes with every step; stale choreography checks it and stops
  var films = {};   // year -> layer id

  // A count with thousands separators.
  function whole(n) { return Math.round(n).toLocaleString("en-US"); }
  // A promise that settles after `ms`.
  function wait(ms) { return new Promise(function (done) { setTimeout(done, ms); }); }

  // Settles once `check` passes, or at the limit: a slow network delays the tour,
  // never strands it.
  function until(check, limitMs) {
    var started = Date.now();
    return new Promise(function (done) {
      (function poll() {
        if (check() || Date.now() - started > limitMs) done(); else setTimeout(poll, 50);
      })();
    });
  }

  // Settles when the map has finished drawing, or after six seconds.
  function drawn() {
    return new Promise(function (done) {
      var finish = function () { map.off("idle", finish); done(); };
      map.on("idle", finish);
      map.triggerRepaint();
      setTimeout(finish, 6000);
    });
  }

  // Moves the camera; at once for visitors who asked for reduced motion.
  function fly(camera, ms) {
    if (calm) { map.jumpTo(camera); return Promise.resolve(); }
    return new Promise(function (done) {
      map.once("moveend", done);
      map.easeTo(Object.assign({ duration: ms, essential: true }, camera));
    });
  }

  // Removes every layer and source whose name starts with `prefix`.
  function removeLayers(prefix) {
    var style = map.getStyle();
    style.layers.forEach(function (l) { if (l.id.indexOf(prefix) === 0) map.removeLayer(l.id); });
    Object.keys(style.sources).forEach(function (s) { if (s.indexOf(prefix) === 0) map.removeSource(s); });
  }

  // The latest year's run: the one the tour talks about.
  function newestRun() { return A.runForYear(A.years[A.years.length - 1]); }

  // Replaces the card's text. Paragraphs are strings or ready-made elements.
  function say(title, paragraphs) {
    body.replaceChildren(el("h2", title));
    paragraphs.forEach(function (p) { body.appendChild(typeof p === "string" ? el("p", p) : p); });
  }

  /* ---------- 1. the film ---------- */

  // Shows one year of the film and hides the others.
  function showFilmYear(year) {
    tour.filmYear = year;
    tour.filmYearsPlayed.push(year);
    Object.keys(films).forEach(function (y) {
      map.setPaintProperty(films[y], "fill-opacity", Number(y) === year ? 0.8 : 0);
    });
    document.getElementById("tour-year").textContent = String(year);
  }

  // Step 1: trawling, year by year.
  function film(mine) {
    var years = calm ? A.years.slice(-1) : A.years;
    say("Every year, trawlers comb this seabed", [
      el("div", "Loading…", { id: "tour-year" }),
      "Each square is colored by the hours of trawling it took that year, from satellite-tracked " +
        "ships. Red means heavy.",
      el("p", "Part of the growth is better satellite coverage of the fleet, not more fishing.",
        { class: "fine" }),
    ]);
    A.setOverlayVisible(false);
    films = {};
    tour.filmYearsPlayed = [];
    years.forEach(function (year) {
      var id = "tour-film-" + year;
      map.addSource(id, A.cellSource(A.runForYear(year).id));
      map.addLayer({ id: id, type: "fill", source: id, "source-layer": "cells",
        paint: { "fill-color": color, "fill-opacity": 0,
                 "fill-opacity-transition": { duration: calm ? 0 : 450, delay: 0 } } });
      films[year] = id;
    });
    return fly(SEA, 800)
      .then(function () {
        // Every year loaded before the first is shown: a film, not a slideshow of gaps.
        return until(function () {
          return mine !== visit || years.every(function (y) { return map.isSourceLoaded(films[y]); });
        }, 15000);
      })
      .then(function () {
        return years.reduce(function (before, year, i) {
          return before.then(function () {
            if (mine !== visit) return;
            showFilmYear(year);
            return wait(calm ? 0 : i === years.length - 1 ? 600 : 750);
          });
        }, Promise.resolve());
      });
  }

  /* ---------- 2. the columns ---------- */

  // The mapped square with the most hours among the tiles now loaded.
  function busiestSquare(source) {
    return map.querySourceFeatures(source, { sourceLayer: "cells", filter: isMapped })
      .map(function (f) { return f.properties; })
      .filter(function (p) { return p.bin_lat_index !== undefined; })
      .reduce(function (best, p) { return !best || p.fishing_hours > best.fishing_hours ? p : best; }, null);
  }

  // Column height by hours per km2, at `share` of its full size while rising.
  function columnHeight(share) { return ["*", density, KM_PER_DENSITY * 1000 * share]; }

  // Step 2: the newest year as columns, tilted toward the busiest square.
  function columns(mine) {
    var run = newestRun();
    say("Now stand it up", [
      "Height is hours of trawling per square kilometer (h/km²) in " + run.effort_year +
        ". Most of the sea is a low plain. A few grounds are skyscrapers.",
      el("p", "", { id: "tour-busiest" }),
    ]);
    A.setOverlayVisible(false);
    map.addSource("tour-columns", A.cellSource(run.id));
    map.addLayer({ id: "tour-columns", type: "fill-extrusion", source: "tour-columns",
      "source-layer": "cells",
      paint: { "fill-extrusion-color": color, "fill-extrusion-opacity": 0.92,
               "fill-extrusion-height": columnHeight(calm ? 1 : 0) } });
    return until(function () { return mine !== visit || map.isSourceLoaded("tour-columns"); }, 15000)
      .then(function () {
        if (mine !== visit) return;
        var top = busiestSquare("tour-columns");
        var center = top ? [(top.bin_lon_index + 0.5) / 10, (top.bin_lat_index + 0.5) / 10] : HOME.center;
        if (top) {
          document.getElementById("tour-busiest").textContent = "The view is centered on the busiest " +
            "square: " + whole(top.fishing_hours) + " hours over " + whole(top.area_km2) + " km² of seabed.";
        }
        var rise = calm ? Promise.resolve() : wait(500).then(function () {
          var steps = Array.from({ length: 16 }, function (_, i) { return (i + 1) / 16; });
          return steps.reduce(function (before, t) {
            return before.then(function () {
              if (mine !== visit) return;
              var eased = 1 - Math.pow(1 - t, 3);
              map.setPaintProperty("tour-columns", "fill-extrusion-height", columnHeight(eased));
              return wait(90);
            });
          }, Promise.resolve());
        });
        return Promise.all([fly({ center: center, zoom: 6.6, pitch: 58, bearing: -20 }, 3000), rise]);
      });
  }

  /* ---------- 3. the dispute ---------- */

  // The estimates at the two ends of the published range.
  function ends() {
    var estimate = A.regionEstimate, byKey = {};
    estimate.estimates.forEach(function (e) { byKey[e.preset.key] = e; });
    return { low: byKey[estimate.range.low.preset_key], high: byKey[estimate.range.high.preset_key] };
  }

  // How many times larger the high end is, to two significant digits.
  function factorText(e) {
    var ratio = e.high.aqueous_co2.mean_kg / e.low.aqueous_co2.mean_kg;
    return isFinite(ratio) ? Number(ratio.toPrecision(2)).toLocaleString("en-US") + "×" : "";
  }

  // Settles when the newest year's region estimate has arrived.
  function newestEstimate() {
    return until(function () {
      return A.regionEstimate && A.regionEstimate.effort_year === newestRun().effort_year;
    }, 60000);
  }

  // One end of the range as a figure and a bar, `share` of the full width.
  function bar(which, entry, share) {
    var box = el("div", null, { class: "tour-end" });
    box.appendChild(el("div", A.co2Text(entry.aqueous_co2), { id: "tour-" + which, class: "figure" }));
    box.appendChild(el("div", entry.preset.label, { class: "fine" }));
    var track = el("div", null, { class: "track" });
    track.appendChild(el("div", null, { id: "tour-bar-" + which, class: "bar",
      style: "width:" + share * 100 + "%" }));
    box.appendChild(track);
    return box;
  }

  // Step 3: both ends of the CO2 range, to scale.
  function dispute(mine) {
    say("So how much CO₂ is that?", ["Working it out…"]);
    A.setOverlayVisible(true);
    return newestEstimate().then(function () {
      if (mine !== visit) return;
      var e = ends(), anchor = e.low.anchors[0], highAnchor = e.high.anchors[0];
      say("So how much CO₂ is that?", [
        "Same ships, same mud, same year. Two readings of the published science:",
        bar("low", e.low, e.low.aqueous_co2.mean_kg / e.high.aqueous_co2.mean_kg),
        bar("high", e.high, 1),
        "The bars are to scale. They differ by " + factorText(e) + ": about " +
          A.unitsText(anchor.mean_units) + " cars driven for a year, or about " +
          A.unitsText(highAnchor.mean_units) + ".",
        el("p", "First-year CO₂ dissolved in seawater; how much reaches the air is a further open " +
          "question. Cars are for scale only.", { class: "fine" }),
      ]);
      return fly(SEA, 2200);
    });
  }

  /* ---------- 4. the unknown, 5. your turn ---------- */

  // Step 4: fades the mapped cells so the unmapped effort stands out.
  function unknown() {
    var run = newestRun();
    var share = run.fishing_hours_unmapped / (run.fishing_hours_unmapped + run.fishing_hours_mapped);
    say("And here is what this atlas can't tell you", [
      "The grey areas were trawled too: " + whole(run.fishing_hours_unmapped) + " fishing hours in " +
        run.effort_year + ", " + Math.round(share * 100) + "% of the total. The carbon map " +
        "used here stops short of them.",
      "Most maps would leave them blank. Blank looks like zero, and it isn't zero. So this one " +
        "shows them, and leaves them out of the estimate.",
    ]);
    A.setOverlayVisible(true);
    map.setPaintProperty("cells-mapped", "fill-opacity", 0.12);
    map.setPaintProperty("cells-unmapped", "fill-opacity", 0.9);
    return fly(SEA, 1200);
  }

  // Step 5: hands the map over.
  function yours() {
    var audit = el("p", "Our own review once caught this model overstating by 3.4×. The mistake and " +
      "the fix are both published. ");
    audit.appendChild(el("a", "Read the audit trail", { href: REPO + "/blob/main/docs/RIGOR.md" }));
    var built = el("p", "", { class: "fine" });
    built.appendChild(el("a", "See how it was built", { href: REPO }));
    say("Your turn", [
      "Slide through the years. Switch between the rival methods. Zoom in and click any square " +
        "for its numbers and sources, or draw a box around your own patch of sea.",
      audit, built,
    ]);
    A.setOverlayVisible(true);
    return fly(HOME, 800);
  }

  /* ---------- moving through it ---------- */

  var STEPS = [
    { name: "film", enter: film },
    { name: "columns", enter: columns },
    { name: "dispute", enter: dispute },
    { name: "unknown", enter: unknown },
    { name: "yours", enter: yours },
  ];

  // Undoes whatever a step did to the map.
  function tidy() {
    map.stop();
    removeLayers("tour-");
    films = {};
    map.setPaintProperty("cells-mapped", "fill-opacity", 0.75);
    map.setPaintProperty("cells-unmapped", "fill-opacity", 0.55);
  }

  // Opens a step. Work left over from the last one sees `visit` change and stops.
  function go(index) {
    var mine = ++visit;
    tour.settled = null;
    tidy();
    at = index;
    document.getElementById("tour-count").textContent = index + 1 + " of " + STEPS.length;
    back.disabled = index === 0;
    next.textContent = index === STEPS.length - 1 ? "Explore the map" : "Next";
    STEPS[index].enter(mine).then(drawn).then(function () {
      if (mine === visit) tour.settled = STEPS[index].name;
    });
  }

  // Puts the front door away.
  function closeIntro() {
    intro.hidden = true;
    document.body.classList.remove("greeting");
  }

  // Starts the tour on the newest year, with the wind farms out of the way.
  function start() {
    closeIntro();
    A.selectYear(newestRun().effort_year);
    A.setZonesVisible(false);
    document.body.classList.add("touring");
    card.hidden = false;
    next.focus();
    go(0);
  }

  // Ends the tour and gives the whole map back.
  function leave() {
    visit += 1;
    at = -1;
    tour.settled = null;
    tidy();
    A.setOverlayVisible(true);
    A.setZonesVisible(document.getElementById("zones-toggle").checked);
    card.hidden = true;
    document.body.classList.remove("touring");
    fly(HOME, 600);
    var query = new URLSearchParams(window.location.search);
    query.delete("tour");  // a link shared from here opens the map, not the tour
    window.history.replaceState(null, "", "?" + query.toString().replace(/%2C/g, ","));
  }

  next.addEventListener("click", function () { if (at === STEPS.length - 1) leave(); else go(at + 1); });
  back.addEventListener("click", function () { go(at - 1); });
  document.getElementById("tour-leave").addEventListener("click", leave);
  document.getElementById("intro-tour").addEventListener("click", start);
  document.getElementById("intro-explore").addEventListener("click", closeIntro);
  document.getElementById("tour-again").addEventListener("click", start);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && at >= 0) leave();
    if (event.key === "Escape") closeIntro();
    if (event.key === "ArrowRight" && at >= 0 && at < STEPS.length - 1) go(at + 1);
    if (event.key === "ArrowLeft" && at > 0) go(at - 1);
  });

  // Any parameter means the link points somewhere: nothing stands in its way.
  var bare = window.location.search === "";
  intro.hidden = !bare;
  document.body.classList.toggle("greeting", bare);
  A.ready.then(function () {
    if (new URLSearchParams(window.location.search).get("tour") === "1") start();
    if (bare) {
      newestEstimate().then(function () {
        document.getElementById("intro-factor").textContent = factorText(ends());
      });
    }
  });
})();
