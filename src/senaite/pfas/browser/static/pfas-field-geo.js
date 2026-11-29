/* pfas-field-geo.js -- where a position falls among a project's areas and
 * points, for the map editor and the phone.
 *
 * The rules:
 *   - the smallest active area that holds the position wins;
 *   - within the fix's accuracy of an area's edge the position may be on
 *     either side, so every area that could hold it is offered and the
 *     sampler picks (ambiguous);
 *   - outside every area the nearest points are offered, with distance;
 *   - a dropped pin inside an area snaps into it (its presets follow) and
 *     keeps its offset from the GPS fix.
 *
 * Coordinates are WGS84 degrees; an area is a GeoJSON Feature (Polygon or
 * MultiPolygon, [lon, lat] order) with properties.active; a point is any
 * object with numeric lat and lon. Turf (vendor/turf-modules-*.min.js, the
 * global `turf`) does the inside test and the distances.
 *
 * Pure: no page, no request. ES5; a browser global PFAS.fieldGeo and, under
 * Node, module.exports. */
(function (global) {
  "use strict";

  var R = 6371008.8;                  /* mean Earth radius, metres (as Turf) */
  var RAD = Math.PI / 180;

  function T() {
    var t = G.turf || global.turf;
    if (!t) { throw new Error("pfas-field-geo needs turf-modules loaded first"); }
    return t;
  }
  function isNum(v) { return typeof v === "number" && isFinite(v); }
  function hasPos(p) { return !!p && isNum(p.lat) && isNum(p.lon); }

  function polygonsOf(feature) {
    var g = feature && feature.geometry;
    if (!g) { return []; }
    if (g.type === "Polygon") { return [g.coordinates]; }
    if (g.type === "MultiPolygon") { return g.coordinates; }
    return [];
  }
  function isArea(feature) { return polygonsOf(feature).length > 0; }
  function isActive(feature) { return !feature.properties || feature.properties.active !== false; }

  /* the area of one ring on the sphere, m² (the formula Turf's area uses) */
  function ringArea(ring) {
    var n = ring.length, total = 0, i;
    if (n < 3) { return 0; }
    for (i = 0; i < n; i++) {
      var a = ring[i], b = ring[(i + 1) % n];
      total += (b[0] - a[0]) * RAD * (2 + Math.sin(a[1] * RAD) + Math.sin(b[1] * RAD));
    }
    return Math.abs(total * R * R / 2);
  }
  /* an area's size in m², holes taken out */
  function areaM2(feature) {
    var sum = 0;
    polygonsOf(feature).forEach(function (poly) {
      poly.forEach(function (ring, k) { sum += k === 0 ? ringArea(ring) : -ringArea(ring); });
    });
    return Math.max(sum, 0);
  }

  /* metres from (lat, lon) to the nearest edge of an area, on a flat plane
     about the position: true to well under a metre over a farm's width */
  function edgeDistanceM(lat, lon, feature) {
    var kx = Math.cos(lat * RAD) * RAD * R, ky = RAD * R, best = Infinity;
    function xy(c) { return [(c[0] - lon) * kx, (c[1] - lat) * ky]; }
    polygonsOf(feature).forEach(function (poly) {
      poly.forEach(function (ring) {
        for (var i = 0; i + 1 < ring.length; i++) {
          var a = xy(ring[i]), b = xy(ring[i + 1]);
          var dx = b[0] - a[0], dy = b[1] - a[1], len = dx * dx + dy * dy;
          var t = len ? Math.max(0, Math.min(1, -(a[0] * dx + a[1] * dy) / len)) : 0;
          var px = a[0] + t * dx, py = a[1] + t * dy;
          best = Math.min(best, Math.sqrt(px * px + py * py));
        }
      });
    });
    return best;
  }

  function contains(feature, lat, lon) {
    return isArea(feature) && T().booleanPointInPolygon([lon, lat], feature);
  }

  function features(areas) {
    var list = areas && areas.features ? areas.features : (areas || []);
    return list.filter(function (f) { return isArea(f) && isActive(f); });
  }
  function bySize(list) {
    return list.map(function (f) { return { f: f, size: areaM2(f) }; })
      .sort(function (a, b) { return a.size - b.size; })
      .map(function (x) { return x.f; });
  }

  /* {area, candidates, ambiguous}: `area` the smallest active area holding
     the position (null outside every one); `candidates` every area that
     holds it or whose edge is within `accuracy_m`, smallest first;
     `ambiguous` true when more than one could hold it and an edge is that
     close, so the sampler is asked */
  function areasAt(lat, lon, accuracyM, areas) {
    var acc = isNum(accuracyM) && accuracyM > 0 ? accuracyM : 0;
    var inside = [], near = [], all = [];
    features(areas).forEach(function (f) {
      var isIn = contains(f, lat, lon), close = acc > 0 && edgeDistanceM(lat, lon, f) <= acc;
      if (isIn) { inside.push(f); }
      if (close) { near.push(f); }
      if (isIn || close) { all.push(f); }
    });
    inside = bySize(inside);
    all = bySize(all);
    return { area: inside.length ? inside[0] : null, candidates: all,
             ambiguous: near.length > 0 && all.length > 1 };
  }

  /* metres between two {lat, lon} */
  function distanceM(a, b) {
    return T().distance([a.lon, a.lat], [b.lon, b.lat], { units: "meters" });
  }

  /* [{point, distance_m}] nearest first, at most `limit` (all when absent);
     points without a position are left out */
  function nearestPoints(lat, lon, points, limit) {
    var here = { lat: lat, lon: lon };
    var out = (points || []).filter(hasPos).map(function (p) {
      return { point: p, distance_m: distanceM(here, p) };
    }).sort(function (a, b) { return a.distance_m - b.distance_m; });
    return isNum(limit) ? out.slice(0, limit) : out;
  }

  /* {point, distance_m} of the one nearest point, or null when none has a position */
  function nearest(lat, lon, points) {
    var placed = (points || []).filter(hasPos), t = T();
    if (!placed.length) { return null; }
    var fc = t.featureCollection(placed.map(function (p, i) { return t.point([p.lon, p.lat], { i: i }); }));
    var hit = t.nearestPoint(t.point([lon, lat]), fc, { units: "meters" });
    return { point: placed[hit.properties.i], distance_m: hit.properties.distanceToPoint };
  }

  /* where a sample is said to be taken from a pin dropped at `pin`: the
     position record ({lat, lon, how, offset_m}) and the area it snaps into
     (the smallest holding it, or null). Without a pin the GPS fix stands. */
  function positionFrom(gps, pin, areas) {
    var at = hasPos(pin) ? pin : gps;
    if (!hasPos(at)) { return { position: null, area: null }; }
    var how = hasPos(pin) ? "pin" : "gps";
    var offset = how === "pin" && hasPos(gps) ? distanceM(gps, pin) : 0;
    var hit = areasAt(at.lat, at.lon, 0, areas).area;
    return { position: { lat: at.lat, lon: at.lon, how: how, offset_m: Math.round(offset * 10) / 10 },
             area: hit };
  }

  var G = {
    turf: null, areaM2: areaM2, edgeDistanceM: edgeDistanceM, contains: contains,
    areasAt: areasAt, distanceM: distanceM, nearestPoints: nearestPoints, nearest: nearest,
    positionFrom: positionFrom
  };
  global.PFAS = global.PFAS || {};
  global.PFAS.fieldGeo = G;
  if (typeof module !== "undefined" && module.exports) { module.exports = G; }
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this));
