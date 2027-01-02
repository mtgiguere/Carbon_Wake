/* Exact cell values and area estimates from files (docs/STATIC_SPIKE.md).
 *
 * The static site has no server to ask, so this answers the two questions the
 * API otherwise would, in the API's own words and shapes. The API is the
 * oracle: tests/web/test_static_cells.py holds the two to the same answers.
 *
 * The only science here is the disturbed carbon of a box, the bounded
 * per-cell model of ADR-0014 (carbon_atlas/disturbance.py). Every CO2 figure
 * is a fixed multiple of that mass, so the box's figures are the region's own
 * published ones, scaled. No preset arithmetic is repeated here.
 */

window.AtlasCells = (function () {
  "use strict";

  var EARTH_RADIUS_M = 6371000;        // effort/grid.py
  var METERS_PER_NAUTICAL_MILE = 1852; // disturbance.py
  var CELL_KEY = /^(0|-?[1-9][0-9]{0,4}),(0|-?[1-9][0-9]{0,4})$/;

  // static_site.pack_block: count, keys, then four columns of doubles, each
  // split into byte planes. NaN means "no record", never zero.
  function decodeBlock(name, buffer) {
    var degrees = name.split("/").map(Number);
    var count = new DataView(buffer).getUint32(0, true);
    var keys = new DataView(buffer, 4, 2 * count);
    function column(c) {
      var planes = new Uint8Array(buffer, 4 + 2 * count + c * 8 * count, 8 * count);
      var bytes = new DataView(new ArrayBuffer(8));
      var values = new Array(count);
      for (var i = 0; i < count; i++) {
        for (var b = 0; b < 8; b++) bytes.setUint8(b, planes[b * count + i]);
        var value = bytes.getFloat64(0, true);
        values[i] = isNaN(value) ? null : value;
      }
      return values;
    }
    var trawlers = column(0), dredge = column(1), mean = column(2), uncertainty = column(3);
    return trawlers.map(function (hours, i) {
      var key = keys.getUint16(2 * i, true);
      var byGear = {};
      if (hours !== null) byGear.trawlers = hours;
      if (dredge[i] !== null) byGear.dredge_fishing = dredge[i];
      return {
        lat: degrees[0] * 100 + Math.floor(key / 100),
        lon: degrees[1] * 100 + (key % 100),
        byGear: byGear,
        carbon: mean[i] === null ? null : { mean: mean[i], uncertainty: uncertainty[i] },
      };
    });
  }

  // A cell's hours over all gears.
  function hoursOf(cell) {
    return Object.keys(cell.byGear).reduce(function (sum, g) { return sum + cell.byGear[g]; }, 0);
  }

  // The true area of a 0.01-degree cell, by its latitude (GridCell.area_m2).
  function areaM2(lat) {
    var rad = Math.PI / 180;
    return EARTH_RADIUS_M * EARTH_RADIUS_M * (0.01 * rad) *
      (Math.sin((lat + 1) / 100 * rad) - Math.sin(lat / 100 * rad));
  }

  // Disturbed volume (m3) in one cell: per gear, the footprint swept at least
  // once under random tow placement, times that gear's penetration depth.
  function disturbedVolumeM3(cell, profiles) {
    var area = areaM2(cell.lat);
    return Object.keys(cell.byGear).reduce(function (sum, gear) {
      var p = profiles[gear];
      if (!p) throw new Error("no gear profile for " + gear);
      var swept = cell.byGear[gear] * p.towing_speed_knots * METERS_PER_NAUTICAL_MILE * p.gear_width_m;
      return sum + area * -Math.expm1(-swept / area) * p.penetration_depth_m;
    }, 0);
  }

  // The 1-degree block a cell is stored in, named by its south-west corner.
  function blockName(lat, lon) { return Math.floor(lat / 100) + "/" + Math.floor(lon / 100); }

  // `load` answers a path under api/ with a promise: `load.json(path)` for a
  // .json file, `load.bytes(path)` for an unpacked binary one.
  return function (load) {
    var indexes = {}, blocks = {};

    function once(cache, key, make) {
      if (!cache[key]) {
        cache[key] = make();
        cache[key].catch(function () { delete cache[key]; });
      }
      return cache[key];
    }

    function index(run) {
      return once(indexes, run.id, function () {
        return load.json("runs/" + run.id + "/blocks").then(function (names) { return new Set(names); });
      });
    }

    // A block that is not listed holds no recorded effort. One that is listed
    // and fails to load is an error, never empty sea.
    function block(run, name) {
      return index(run).then(function (names) {
        if (!names.has(name)) return [];
        return once(blocks, run.id + "/" + name, function () {
          return load.bytes("runs/" + run.id + "/blocks/" + name + ".bin.gz")
            .then(function (buffer) { return decodeBlock(name, buffer); });
        });
      });
    }

    function refuse(detail) { return Promise.resolve({ status: 400, body: { detail: detail } }); }

    function cell(run, key) {
      var match = CELL_KEY.exec(key);
      if (!match) {
        return refuse("cell must be lat_index,lon_index in whole hundredths of a degree, " +
          "like 5390,764; got '" + key + "'");
      }
      var lat = Number(match[1]), lon = Number(match[2]);
      if (lat < -9000 || lat > 8999 || lon < -18000 || lon > 17999) {
        return refuse("cell '" + key + "' is outside the world");
      }
      return block(run, blockName(lat, lon)).then(function (cells) {
        var found = cells.find(function (c) { return c.lat === lat && c.lon === lon; });
        if (!found) {
          return { status: 404, body: { detail: "No trawling effort is recorded in cell " + key +
            " for " + run.effort_year + ". This atlas holds AIS-detected effort in the North Sea " +
            "only; a missing record is not proof that nobody fished here." } };
        }
        var hours = hoursOf(found), km2 = areaM2(lat) / 1e6;
        return { status: 200, body: {
          run_id: run.id,
          effort_year: run.effort_year,
          cell: { lat_index: lat, lon_index: lon },
          bounds: { lon_min: lon / 100, lat_min: lat / 100,
                    lon_max: (lon + 1) / 100, lat_max: (lat + 1) / 100 },
          area_km2: km2,
          fishing_hours: hours,
          fishing_hours_per_km2: hours / km2,
          fishing_hours_by_gear: found.byGear,
          mapped: found.carbon !== null,
          oc_density: found.carbon && { mean: found.carbon.mean,
            uncertainty: found.carbon.uncertainty, unit: "kg/m3" },
          effort_layer_label: run.effort_layer_label,
          effort_source: run.effort_source,
          carbon_source: run.carbon_source,
        } };
      });
    }

    function cellsTouching(run, box) {
      return index(run).then(function (names) {
        return Promise.all(Array.from(names).filter(function (name) {
          var d = name.split("/").map(Number);
          return d[0] <= box.lat_max && d[0] + 1 >= box.lat_min &&
                 d[1] <= box.lon_max && d[1] + 1 >= box.lon_min;
        }).map(function (name) { return block(run, name); }));
      }).then(function (lists) {
        return [].concat.apply([], lists).filter(function (c) {
          return c.lat / 100 <= box.lat_max && (c.lat + 1) / 100 >= box.lat_min &&
                 c.lon / 100 <= box.lon_max && (c.lon + 1) / 100 >= box.lon_min;
        });
      });
    }

    function scaled(quantity, by) {
      return quantity && { mean_kg: quantity.mean_kg * by.mean,
                           uncertainty_kg: quantity.uncertainty_kg * by.uncertainty };
    }

    function area(run, box) {
      return Promise.all([
        cellsTouching(run, box), load.json("runs/" + run.id + "/estimate"), load.json("area-caveats"),
      ]).then(function (got) {
        var cells = got[0], region = got[1], profiles = {};
        region.gear_profiles.forEach(function (p) { profiles[p.key] = p; });
        var mapped = cells.filter(function (c) { return c.carbon; });
        var unmapped = cells.filter(function (c) { return !c.carbon; });
        function hours(list) { return list.reduce(function (sum, c) { return sum + hoursOf(c); }, 0); }
        var disturbed = { mean_kg: 0, uncertainty_kg: 0 };
        mapped.forEach(function (c) {
          var volume = disturbedVolumeM3(c, profiles);
          disturbed.mean_kg += volume * c.carbon.mean;
          disturbed.uncertainty_kg += volume * c.carbon.uncertainty;
        });
        function share(part, whole) { return part === 0 ? 0 : part / whole; }
        var by = {
          mean: share(disturbed.mean_kg, region.disturbed_carbon.mean_kg),
          uncertainty: share(disturbed.uncertainty_kg, region.disturbed_carbon.uncertainty_kg),
        };
        var coverage = {
          cells_mapped: mapped.length,
          cells_unmapped: unmapped.length,
          fishing_hours_mapped: hours(mapped),
          fishing_hours_unmapped: hours(unmapped),
        };
        function end(which) {
          return { preset_key: region.range[which].preset_key,
                   aqueous_co2: scaled(region.range[which].aqueous_co2, by) };
        }
        return Object.assign({}, region, {
          effort_coverage: coverage,
          disturbed_carbon: disturbed,
          estimates: region.estimates.map(function (e) {
            return Object.assign({}, e, {
              aqueous_co2: scaled(e.aqueous_co2, by),
              atmospheric_co2: scaled(e.atmospheric_co2, by),
              anchors: e.anchors.map(function (a) {
                return Object.assign({}, a, { mean_units: a.mean_units * by.mean,
                  uncertainty_units: a.uncertainty_units * by.uncertainty });
              }),
            });
          }),
          range: { low: end("low"), high: end("high") },
          caveats: got[2].map(function (c) { return c.replace("{cells_mapped}", mapped.length); }),
          area: Object.assign({ bbox: { lon_min: box.lon_min, lat_min: box.lat_min,
            lon_max: box.lon_max, lat_max: box.lat_max } }, coverage),
        });
      });
    }

    return { cell: cell, area: area };
  };
})();
