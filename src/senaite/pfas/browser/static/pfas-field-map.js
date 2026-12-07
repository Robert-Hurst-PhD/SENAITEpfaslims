/* pfas-field-map.js -- the map editor of a project's field plan
 * (@@pfas-field-map?project=): its sample points, their sample locations and
 * the areas whose presets the phone fills in when it is inside one.
 *
 * It talks only to the field JSON views: GET pfas-field-plan-json for the
 * plan, the client's points and the choices; POST pfas-field-point-json for a
 * point (its position, matrix, defaults and locations); POST
 * pfas-field-plan-json for the plan's areas and its points; and the map
 * view's own ?layer=search for the regulator's point list. Every request
 * carries X-PFAS-Field: 1 and Content-Type: application/json.
 *
 * What a save posts is built by the pure functions at the top (state in, body
 * out): the plan goes back as it was loaded with only its areas and points
 * changed, a point with every one of its locations. The map itself is drawn
 * by an adapter over Leaflet and Geoman (leafletMap below); the tests give
 * the controller a fake one. The basemap is OpenStreetMap's tiles, fetched
 * as they are viewed and never ahead; another basemap (an offline tile
 * archive) registers itself with registerBasemap.
 *
 * ES5; runs in a browser and, with a fake fetch and map, under Node. */
(function (global) {
  "use strict";

  var HEADERS = { "X-PFAS-Field": "1", "Content-Type": "application/json", "Accept": "application/json" };
  var STAMPS = ["version", "revision", "updated_by", "updated_at"];
  var AREA_COLOURS = 6;                  /* --area-1 ... --area-6 in pfas-tokens.css */
  var PREFIX_MAX = 8;                    /* letters and digits before the closing dash */

  /* ── pure: text, copies, lookups ───────────────────────────────────── */
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function copy(o) { return JSON.parse(JSON.stringify(o)); }
  function find(list, key, val) {
    for (var i = 0; i < (list || []).length; i++) { if (list[i][key] === val) { return list[i]; } }
    return null;
  }
  function codeWords(list, code) {
    var f = find(list, "code", code);
    return f ? f.words + " · " + code : (code || "");
  }
  function isNum(v) { return typeof v === "number" && isFinite(v); }

  /* ── pure: areas ───────────────────────────────────────────────────── */
  function colourOf(index) { return (index % AREA_COLOURS) + 1; }

  /* letters and digits in capitals, closed by one dash ("nhf" -> "NHF-") */
  function normalisePrefix(text) {
    var core = String(text || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
    return core ? core + "-" : "";
  }

  /* an id no area of this plan has had: a phone's record names its area by it */
  function newAreaId(features, now) {
    var used = {}, n = 0, id;
    (features || []).forEach(function (f) { used[(f.properties || {}).id] = true; });
    do { id = "a" + Number(now || 0).toString(36) + (n ? "-" + n : ""); n += 1; } while (used[id]);
    return id;
  }

  /* the area drawn as `geometry`, with nothing preset yet */
  function newArea(features, geometry, now) {
    return { type: "Feature", geometry: copy(geometry),
             properties: { id: newAreaId(features, now), name: "Area " + ((features || []).length + 1),
                           sample_type: "", collection_method: "", id_prefix: "", point: null, active: true } };
  }

  function areaProblems(features, choices, planPoints) {
    var out = [], prefixes = {};
    (features || []).forEach(function (f) {
      var p = f.properties || {}, name = String(p.name || "").trim() || "an area";
      if (!String(p.name || "").trim()) { out.push("Under Areas, give every area a name"); }
      if (p.sample_type && !find(choices.sample_types, "uid", p.sample_type)) {
        out.push("Under Areas, " + name + " has a sample type this client's EDD cannot report");
      }
      if (p.collection_method && !find(choices.collection_methods, "code", p.collection_method)) {
        out.push("Under Areas, " + name + " has a collection method that is not offered");
      }
      if (p.id_prefix) {
        if (!new RegExp("^[A-Z0-9]{1," + PREFIX_MAX + "}-$").test(p.id_prefix)) {
          out.push("Under Areas, the ID prefix of " + name + " must be letters and digits, at most " + PREFIX_MAX + ", and a dash");
        } else if (p.active !== false && prefixes[p.id_prefix]) {
          out.push("Under Areas, " + name + " and " + prefixes[p.id_prefix] + " both number from " + p.id_prefix);
        } else if (p.active !== false) {
          prefixes[p.id_prefix] = name;
        }
      }
      if (p.point && (planPoints || []).indexOf(p.point) < 0) {
        out.push("Under Areas, the sample point of " + name + " is not in this plan");
      }
    });
    return out;
  }

  /* ── pure: what a save posts ───────────────────────────────────────── */
  /* the plan as it was loaded, every key kept, with this page's areas and
     points; only the stamps the server writes are left out */
  function planBody(S) {
    var plan = copy(S.plan);
    STAMPS.forEach(function (k) { delete plan[k]; });
    plan.points = S.planPoints.slice();
    plan.areas = { type: "FeatureCollection", features: copy(S.areas) };
    return { project: S.project.uid, revision: S.revision, plan: plan };
  }
  /* a point with every one of its locations: one left out would be made inactive */
  function pointBody(S, pt) {
    var f = pt.facts || {};
    return { project: S.project.uid, point: {
      uid: pt.uid || null, title: pt.title, sample_type: pt.sample_type, lat: isNum(pt.lat) ? pt.lat : null,
      lon: isNum(pt.lon) ? pt.lon : null, water_source: f.water_source || "",
      collection_method: f.collection_method || "", treatment: f.treatment || "",
      origin: f.origin || "own", feature_id: f.feature_id || "",
      locations: (f.locations || []).map(function (l) {
        return { id: l.id || null, label: l.label, code: l.code, treatment: l.treatment, active: l.active !== false };
      }) } };
  }
  /* a point made from the regulator's list: its name and position exactly as the layer gives them */
  function pointFromLayer(hit, defaults) {
    return { uid: null, title: hit.name, lat: hit.lat, lon: hit.lon, sample_type: "", in_plan: true,
             facts: { origin: "regulator", feature_id: hit.feature_id, needs_registration: false, water_source: "",
                      collection_method: (defaults && defaults.collection_method) || "", treatment: "",
                      locations: [] } };
  }

  /* ── pure: the answer of a request, whatever came back ─────────────── */
  var SIGN_IN = "Sign in again to continue. Nothing was lost on this page.";
  var OFFLINE = "The laboratory could not be reached. Check the connection and try again.";
  function readAnswer(res) {
    var type = (res.headers && res.headers.get && res.headers.get("content-type")) || "";
    if (res.redirected || res.status === 401 || type.indexOf("application/json") < 0) {
      return Promise.resolve({ ok: false, signin: true, status: res.status, data: {}, message: SIGN_IN });
    }
    return res.json().then(function (data) {
      var msg = data.message || (data.problems && data.problems.join(" ")) || (res.status >= 400 ? "The request was refused." : "");
      return { ok: res.status < 400 && data.ok !== false, status: res.status, data: data, message: msg };
    }, function () {
      return { ok: false, signin: true, status: res.status, data: {}, message: SIGN_IN };
    });
  }

  /* ── drawing pieces ────────────────────────────────────────────────── */
  function iconHtml(name, words) {
    var C = global.PFAS && global.PFAS.components;
    var svg = C && C.icon && C.icon.tip ? C.icon.tip(name, words) : "";
    return svg || esc(words);
  }
  function glyph(name) {
    var C = global.PFAS && global.PFAS.components;
    return C && C.icon && C.icon.svg ? C.icon.svg(name, { hidden: true }) : "";
  }
  function button(act, words, opts) {
    var o = opts || {};
    return '<button type="button" class="' + (o.primary ? "btn btn-primary" : "btn-sm btn-secondary") + '" data-act="' + act + '"' +
      (o.arg != null ? ' data-arg="' + esc(o.arg) + '"' : "") + (o.disabled ? ' disabled="disabled"' : "") +
      (o.pressed != null ? ' aria-pressed="' + (o.pressed ? "true" : "false") + '"' : "") + ">" +
      (o.icon ? glyph(o.icon) : "") + esc(words) + "</button>";
  }
  function options(items, value, idKey, wordKey, blank) {
    var h = blank != null ? '<option value=""' + (value ? "" : ' selected="selected"') + ">" + esc(blank) + "</option>" : "";
    (items || []).forEach(function (it) {
      h += '<option value="' + esc(it[idKey]) + '"' + (it[idKey] === value ? ' selected="selected"' : "") + ">" +
        esc(typeof wordKey === "function" ? wordKey(it) : it[wordKey]) + "</option>";
    });
    return h;
  }
  function field(label, id, control) {
    return '<div class="pfas-form-field"><label for="' + id + '">' + esc(label) + "</label>" + control + "</div>";
  }
  function sw(f, label, on, disabled) {
    return '<label class="pfas-switch"><input type="checkbox" data-f="' + f + '" aria-label="' + esc(label) + '"' +
      (on ? ' checked="checked"' : "") + (disabled ? ' disabled="disabled"' : "") + ' /><span class="pfas-switch-track"></span></label>';
  }
  /* a point's marker: the pin and its name, the name as text */
  function markerHtml(title, selected) {
    return '<span class="pfas-fm-marker' + (selected ? " is-selected" : "") + '">' + glyph("pin") +
      '<span class="pfas-fm-marker-name">' + esc(title) + "</span></span>";
  }
  function areaLabel(name) { return esc(name); }

  /* ── the basemaps ──────────────────────────────────────────────────── */
  /* The lab keeps the list (a site administrator's setting): each entry is a
     tile address with its credit, highest zoom and whether tiles may be kept
     offline. A tile is fetched as it is viewed and never ahead; a Google
     entry has no address until the server makes its session. */
  var FALLBACK = { id: "osm", name: "OpenStreetMap", kind: "xyz", url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                   attribution: "\u00a9 OpenStreetMap contributors", max_zoom: 19, offline: false };
  var BASEMAPS = {};
  function registerBasemap(id, factory) { BASEMAPS[id] = factory; }
  /* the tile layer of one entry; `url` is the session address of a Google entry */
  function tileLayerOf(L, entry, url) {
    var factory = BASEMAPS[entry.id];
    if (factory) { return factory(L, entry); }
    /* a tile request tells the tile host nothing of this page: no referrer,
       except to our own server (Google's tiles come through it) */
    var layer = L.tileLayer(url || entry.url, { maxZoom: entry.max_zoom || 18, crossOrigin: false, referrerPolicy: url ? "origin" : "no-referrer",
                                                attribution: esc(entry.attribution || "") });
    if (url) { retryTiles(layer); }
    return layer;
  }
  /* A tile this server refused for being asked too fast (429) is asked for again
     after a short, spread pause, twice at most: a pan makes several at once. */
  function retryTiles(layer, later) {
    if (!layer || !layer.on) { return; }
    var wait = later || function (f, ms) { return setTimeout(f, ms); };
    layer.on("tileerror", function (ev) {
      var tile = ev && ev.tile;
      if (!tile || (tile.__retries || 0) >= 2) { return; }
      tile.__retries = (tile.__retries || 0) + 1;
      var base = String(tile.src || "").replace(/([?&])_r=\d+&?/, "$1").replace(/[?&]$/, "");
      wait(function () { tile.src = base + (base.indexOf("?") < 0 ? "?" : "&") + "_r=" + tile.__retries; },
           500 * tile.__retries + Math.floor(Math.random() * 400));
    });
  }

  /* ── the map: Leaflet with Geoman ──────────────────────────────────── */
  function leafletMap(el, L, opts) {
    var map = L.map(el, { zoomControl: true });
    map.attributionControl.setPrefix(false);
    var baseLayer = null;
    function setBasemap(entry, url) {
      if (baseLayer) { map.removeLayer(baseLayer); baseLayer = null; }
      if (!entry) { return; }
      baseLayer = tileLayerOf(L, entry, url).addTo(map);
      if (baseLayer.bringToBack) { baseLayer.bringToBack(); }
    }
    setBasemap(opts.entry || FALLBACK);
    var areaLayer = L.layerGroup().addTo(map), pointLayer = L.layerGroup().addTo(map), byId = {};
    var h = opts.handlers, pending = null;
    function cancel() {
      if (map.pm) { map.pm.disableDraw(); }
      map.off("pm:create");
      Object.keys(byId).forEach(function (id) { if (byId[id].pm) { byId[id].pm.disable(); } });
      if (pending) { map.off("click", pending); pending = null; }
      map.getContainer().classList.remove("is-placing");
    }
    function latlngs(f) {
      var g = f.geometry, flip = function (ring) { return ring.map(function (c) { return [c[1], c[0]]; }); };
      return g.type === "MultiPolygon" ? g.coordinates.map(function (p) { return p.map(flip); }) : g.coordinates.map(flip);
    }
    return {
      basemap: setBasemap,
      areas: function (features, selectedId) {
        areaLayer.clearLayers(); byId = {};
        features.forEach(function (f, i) {
          var p = f.properties || {};
          var layer = L.polygon(latlngs(f), { weight: 2, fillOpacity: 0.18,
            className: "pfas-fm-area pfas-fm-c" + colourOf(i) + (p.active === false ? " is-off" : "") +
                       (p.id === selectedId ? " is-selected" : "") });
          layer.bindTooltip(areaLabel(p.name), { permanent: true, direction: "center", className: "pfas-fm-area-label" });
          layer.on("click", function () { h.pickArea(p.id); });
          layer.addTo(areaLayer); byId[p.id] = layer;
        });
      },
      points: function (points, selectedKey, editable) {
        pointLayer.clearLayers();
        points.forEach(function (pt) {
          if (!isNum(pt.lat) || !isNum(pt.lon)) { return; }
          var m = L.marker([pt.lat, pt.lon], { draggable: !!editable, keyboard: true, title: pt.title,
            icon: L.divIcon({ className: "pfas-fm-pin", html: markerHtml(pt.title, pt.key === selectedKey), iconSize: null }) });
          m.on("click", function () { h.pickPoint(pt.key); });
          m.on("dragend", function () { var ll = m.getLatLng(); h.movePoint(pt.key, ll.lat, ll.lng); });
          m.addTo(pointLayer);
        });
      },
      draw: function (done) {
        cancel();
        map.once("pm:create", function (e) { var g = e.layer.toGeoJSON().geometry; map.removeLayer(e.layer); done(g); });
        map.pm.enableDraw("Polygon", { snappable: true, allowSelfIntersection: false });
      },
      reshape: function (id, done) {
        cancel();
        var layer = byId[id];
        if (!layer) { return; }
        layer.pm.enable({ allowSelfIntersection: false });
        layer.on("pm:edit", function () { done(id, layer.toGeoJSON().geometry); });
      },
      place: function (done) {
        cancel();
        map.getContainer().classList.add("is-placing");
        pending = function (e) { cancel(); done(e.latlng.lat, e.latlng.lng); };
        map.on("click", pending);
      },
      cancel: cancel,
      fit: function (features, points) {
        var b = L.latLngBounds([]);
        features.forEach(function (f) { b.extend(L.polygon(latlngs(f)).getBounds()); });
        points.forEach(function (p) { if (isNum(p.lat) && isNum(p.lon)) { b.extend([p.lat, p.lon]); } });
        if (b.isValid()) { map.fitBounds(b.pad(0.15), { maxZoom: 17 }); } else { map.setView([20, 0], 2); }
      }
    };
  }

  /* ── the controller ────────────────────────────────────────────────── */
  function mount(root, o) {
    var doFetch = o.fetch || (global.fetch ? global.fetch.bind(global) : null);
    var base = o.base || "";
    var now = o.now || function () { return Date.now(); };
    var S = { loaded: false, error: "", problems: [], notice: "", conflict: false, saving: false,
              project: null, plan: null, choices: null, points: [], planPoints: [], areas: [], revision: 0,
              mayEdit: false, isLab: false, sel: null, mode: null, dirtyPlan: false, dirtyPts: {},
              newKey: 0, finder: null, layer: null,
              bm: { options: [FALLBACK], pick: FALLBACK.id, admin: null, draft: null, message: "", problems: [] } };
    var api = { state: S }, map = null, els = {};

    function call(path, query, body) {
      var url = base + "/@@" + path + (query ? "?" + query : "");
      var init = { method: body ? "POST" : "GET", credentials: "same-origin", headers: HEADERS };
      if (body) {
        init.body = JSON.stringify(body);
        if (o.token) { init.headers = copy(HEADERS); init.headers["X-CSRF-TOKEN"] = o.token; }
      }
      return doFetch(url, init).then(readAnswer, function () {
        return { ok: false, offline: true, status: 0, data: {}, message: OFFLINE };
      });
    }
    function point(key) { return find(S.points, "key", key); }
    function area(id) {
      for (var i = 0; i < S.areas.length; i++) { if (S.areas[i].properties.id === id) { return S.areas[i]; } }
      return null;
    }
    function dirty() { return S.dirtyPlan || Object.keys(S.dirtyPts).length > 0; }

    /* loading */
    api.load = function () {
      return call("pfas-field-plan-json", "project=" + encodeURIComponent(o.project || "")).then(function (r) {
        if (!r.ok) { S.error = r.message || "The plan could not be loaded."; draw(); return; }
        var d = r.data;
        S.project = d.project; S.plan = copy(d.plan); S.choices = d.choices; S.revision = d.plan.revision;
        S.points = copy(d.points).map(function (p) { p.key = p.uid; return p; });
        S.planPoints = (d.plan.points || []).slice();
        S.areas = copy((d.plan.areas && d.plan.areas.features) || []);
        S.mayEdit = !!d.may_edit; S.isLab = !!d.is_lab;
        S.error = ""; S.problems = []; S.conflict = false; S.dirtyPlan = false; S.dirtyPts = {}; S.loaded = true;
        draw();
        if (map) { map.fit(S.areas, S.points); }
        return api.loadBasemaps().then(function () { if (S.isLab) { return api.loadLayer(); } });
      });
    };

    /* the basemaps the lab offers, and for a site administrator their editor */
    api.loadBasemaps = function () {
      return call("pfas-field-map", "layer=basemaps").then(function (r) {
        if (r.ok && r.data && (r.data.options || []).length) {
          S.bm.options = r.data.options; S.bm.pick = r.data.default; S.bm.admin = r.data.admin || null;
          S.bm.draft = S.bm.admin ? copy(S.bm.admin) : null;
        }
        drawTools(); drawBasemaps();
        return api.useBasemap(S.bm.pick);
      });
    };
    /* draw with the chosen basemap; Google's tiles come through this server (the lab's key never leaves it) */
    api.useBasemap = function (id) {
      var entry = find(S.bm.options, "id", id) || S.bm.options[0] || FALLBACK;
      S.bm.pick = entry.id;
      if (!map || !map.basemap) { return Promise.resolve(); }
      map.basemap(entry, entry.kind === "google" ? base + "/@@pfas-field-map?layer=tile&z={z}&x={x}&y={y}" : undefined);
      return Promise.resolve();
    };
    api.saveBasemaps = function () {
      var d = S.bm.draft, presets = {};
      d.presets.forEach(function (p) { presets[p.id] = !!p.on; });
      var body = { action: "basemaps", basemaps: { entries: d.entries.map(function (e) {
        return { name: e.name, kind: "xyz", url: e.url, attribution: e.attribution, max_zoom: Number(e.max_zoom), offline: !!e.offline };
      }), presets: presets, default: d.default, phone_online: !!d.phone_online } };
      if (d.google_key_new) { body.basemaps.google_key = d.google_key_new; }
      if (d.google_key_clear) { body.basemaps.google_key = ""; }
      S.bm.message = ""; S.bm.problems = []; S.bm.busy = true; drawBasemaps();
      return call("pfas-field-map", "", body).then(function (r) {
        S.bm.busy = false;
        if (r.ok && r.data && r.data.ok) {
          S.bm.options = r.data.options; S.bm.pick = r.data.default; S.bm.admin = r.data.admin;
          S.bm.draft = copy(r.data.admin); S.bm.message = "Saved.";
          drawTools(); drawBasemaps(); return api.useBasemap(S.bm.pick);
        }
        S.bm.problems = r.data && r.data.problems ? r.data.problems : [r.message || "The basemaps were not saved."];
        drawBasemaps();
      });
    };

    /* the regulator's point list, as a lab manager sets and fetches it */
    api.loadLayer = function () {
      return call("pfas-field-map", "layer=status").then(function (r) {
        S.layer = r.ok && r.data.may_manage ? { st: r.data, message: "", problems: [] } : null;
        drawLayer();
      });
    };
    api.layerPost = function (body) {
      S.layer.message = ""; S.layer.problems = []; S.layer.busy = true; drawLayer();
      return call("pfas-field-map", "", body).then(function (r) {
        S.layer.busy = false;
        if (r.ok) { S.layer.st = r.data; S.layer.message = body.action === "refresh" ? "Fetched." : "Saved."; }
        else { S.layer.problems = r.data && r.data.problems ? r.data.problems : [r.message]; }
        drawLayer();
      });
    };

    /* saving: changed points first (a new one gets its uid), then the plan */
    api.save = function () {
      if (!S.mayEdit || S.saving || !dirty()) { return Promise.resolve(); }
      S.problems = areaProblems(S.areas, S.choices, S.planPoints);
      if (S.problems.length) { draw(); return Promise.resolve(); }
      S.saving = true; S.notice = ""; draw();
      var keys = Object.keys(S.dirtyPts);
      function next(i) {
        if (i >= keys.length) { return S.dirtyPlan ? savePlan() : done(""); }
        var pt = point(keys[i]);
        return call("pfas-field-point-json", "", pointBody(S, pt)).then(function (r) {
          if (!r.ok) { return stop(r); }
          var saved = copy(r.data.point), was = pt.key;
          saved.key = saved.uid;
          S.points[S.points.indexOf(pt)] = saved;
          delete S.dirtyPts[was];
          if (!pt.uid && pt.in_plan !== false && S.planPoints.indexOf(saved.uid) < 0) {
            S.planPoints.push(saved.uid); S.dirtyPlan = true;
          }
          if (S.sel && S.sel.key === was) { S.sel = { kind: "point", key: saved.key }; }
          return next(i + 1);
        });
      }
      function savePlan() {
        return call("pfas-field-plan-json", "", planBody(S)).then(function (r) {
          if (r.status === 409 || (r.data && r.data.conflict)) {
            S.conflict = true; S.saving = false; S.notice = r.data.message || "Someone saved this plan since you opened it.";
            draw(); return;
          }
          if (!r.ok) { return stop(r); }
          S.revision = r.data.revision; S.dirtyPlan = false;
          return done("Saved.");
        });
      }
      function stop(r) { S.saving = false; S.problems = r.data && r.data.problems ? r.data.problems : [r.message]; draw(); }
      function done(msg) { S.saving = false; S.notice = msg || "Saved."; S.problems = []; draw(); }
      return next(0);
    };

    /* the regulator's point list */
    api.search = function (q) {
      S.finder = { q: q, results: S.finder ? S.finder.results : [], message: "" };
      return call("pfas-field-map", "layer=search&q=" + encodeURIComponent(q || "")).then(function (r) {
        S.finder.results = r.ok ? r.data.results || [] : [];
        S.finder.message = r.ok ? (S.finder.results.length ? "" : "No point in the regulator's list has that name.") : r.message;
        drawFinder();
      });
    };

    /* changes */
    function markPoint(pt) { S.dirtyPts[pt.key] = true; S.notice = ""; }
    function markPlan() { S.dirtyPlan = true; S.notice = ""; }
    api.addPoint = function (pt) {
      S.newKey += 1; pt.key = "new-" + S.newKey; S.points.push(pt); markPoint(pt);
      S.sel = { kind: "point", key: pt.key }; S.mode = null; draw();
      return pt;
    };
    api.addArea = function (geometry) {
      var f = newArea(S.areas, geometry, now());
      S.areas.push(f); markPlan(); S.sel = { kind: "area", id: f.properties.id }; S.mode = null; draw();
      return f;
    };
    api.reshape = function (id, geometry) { var f = area(id); if (f) { f.geometry = copy(geometry); markPlan(); drawLists(); } };
    api.movePoint = function (key, lat, lon) {
      var pt = point(key);
      if (pt) { pt.lat = Math.round(lat * 1e6) / 1e6; pt.lon = Math.round(lon * 1e6) / 1e6; markPoint(pt); draw(); }
    };
    api.pick = function (kind, id) {
      if (S.mode === "reshape") { S.mode = null; if (map) { map.cancel(); } }
      S.sel = kind === "area" ? { kind: "area", id: id } : { kind: "point", key: id }; draw();
    };
    api.deleteSelected = function () {
      if (!S.sel) { return; }
      if (S.sel.kind === "area") {
        S.areas = S.areas.filter(function (f) { return f.properties.id !== S.sel.id; });
        markPlan();
      } else {
        var pt = point(S.sel.key);
        if (pt && pt.uid) { S.planPoints = S.planPoints.filter(function (u) { return u !== pt.uid; }); markPlan(); }
        if (pt && !pt.uid) { S.points.splice(S.points.indexOf(pt), 1); delete S.dirtyPts[pt.key]; }
      }
      S.sel = null; draw();
    };

    function setArea(f, key, value) {
      var p = f.properties;
      if (key === "active") { p.active = !!value; }
      else if (key === "id_prefix") { p.id_prefix = normalisePrefix(value); }
      else if (key === "point") { p.point = value || null; }
      else { p[key] = value; }
      markPlan();
    }
    function setPoint(pt, key, value, index) {
      var f = pt.facts = pt.facts || {};
      f.locations = f.locations || [];
      if (key === "title") { pt.title = value; }
      else if (key === "sample_type") { pt.sample_type = value; }
      else if (key === "in_plan") {
        pt.in_plan = !!value;
        if (pt.uid) {
          S.planPoints = S.planPoints.filter(function (u) { return u !== pt.uid; });
          if (value) { S.planPoints.push(pt.uid); }
          markPlan();
        }
        return;
      }
      else if (key === "loc_label" || key === "loc_code" || key === "loc_treatment") {
        f.locations[index][key.slice(4)] = value;
      }
      else if (key === "loc_remove") { f.locations[index].active = false; }
      else if (key === "loc_add") { f.locations.push({ id: null, label: "", code: "", treatment: "", active: true }); }
      else { f[key] = value; }
      markPoint(pt);
    }

    /* ── drawing ── */
    function hint() {
      if (S.mode === "draw") { return "Tap the map to place corners. Tap the first corner to finish."; }
      if (S.mode === "place") { return "Tap the map to place the point."; }
      if (S.mode === "reshape") { return "Drag a corner to move it. Choose Done when the shape is right."; }
      return "";
    }
    /* the layer switcher: which basemap the map is drawn on */
    function switcherHtml() {
      if (S.bm.options.length < 2) { return ""; }
      return '<label class="pfas-fm-switcher">Map background <select class="pfas-select" data-f="bm_pick" aria-label="Map background">' +
        S.bm.options.map(function (o) {
          return '<option value="' + esc(o.id) + '"' + (o.id === S.bm.pick ? ' selected="selected"' : "") + ">" + esc(o.name) + "</option>";
        }).join("") + "</select></label>";
    }
    function drawTools() {
      if (!S.mayEdit) { els.tools.innerHTML = '<p class="pfas-muted">You may look at this map. The client\'s QAPP manager or the lab edits it.</p>' + switcherHtml(); return; }
      var selArea = S.sel && S.sel.kind === "area", selPoint = S.sel && S.sel.kind === "point", busy = !!S.mode;
      var h = button("new-area", "New area", { icon: "add", disabled: busy }) +
        button("add-point", "Add point", { icon: "pin", disabled: busy }) +
        button("find", "Add from map list", { icon: "search", disabled: busy }) +
        button("reshape", S.mode === "reshape" ? "Done" : "Edit shape", { icon: "edit", disabled: !selArea || (busy && S.mode !== "reshape"),
                                                                          pressed: S.mode === "reshape" }) +
        button("delete", selPoint ? "Remove from plan" : "Delete", { icon: "delete", disabled: !(selArea || selPoint) || busy });
      if (busy && S.mode !== "reshape") { h += button("cancel", "Cancel"); }
      els.tools.innerHTML = h + switcherHtml();
      els.hint.textContent = hint();
    }
    function drawSide() {
      var sel = S.sel, h = "";
      if (sel && sel.kind === "area" && area(sel.id)) { h = areaForm(area(sel.id)); }
      else if (sel && sel.kind === "point" && point(sel.key)) { h = pointForm(point(sel.key)); }
      else { h = '<p class="pfas-muted">Choose an area or a sample point on the map or in the lists below.</p>'; }
      els.side.innerHTML = h;
    }
    function areaForm(f) {
      var p = f.properties, ro = !S.mayEdit, dis = ro ? ' disabled="disabled"' : "", i = S.areas.indexOf(f);
      var pts = S.points.filter(function (x) { return x.uid && S.planPoints.indexOf(x.uid) >= 0; });
      return '<div class="pfas-fm-head"><span class="pfas-fm-swatch pfas-fm-c' + colourOf(i) + '"></span><b>' + esc(p.name) + "</b></div>" +
        '<p class="pfas-muted">Prefilled on the phone whenever it is inside this area.</p>' +
        field("Name", "fm-an", '<input id="fm-an" class="pfas-input" data-f="name" value="' + esc(p.name) + '"' + dis + " />") +
        field("Sample type", "fm-st", '<select id="fm-st" class="pfas-select" data-f="sample_type"' + dis + ">" +
              options(S.choices.sample_types, p.sample_type, "uid", "title", "Not preset") + "</select>") +
        field("Collection method", "fm-cm", '<select id="fm-cm" class="pfas-select" data-f="collection_method"' + dis + ">" +
              options(S.choices.collection_methods, p.collection_method, "code", function (c) { return c.words + " · " + c.code; },
                      "Not preset") + "</select>") +
        field("Sample ID prefix", "fm-px", '<input id="fm-px" class="pfas-input" data-f="id_prefix" value="' + esc(p.id_prefix) +
              '" placeholder="NHF-" maxlength="' + (PREFIX_MAX + 1) + '"' + dis + " />") +
        field("Sample point", "fm-sp", '<select id="fm-sp" class="pfas-select" data-f="point"' + dis + ">" +
              options(pts, p.point, "uid", "title", "None") + "</select>") +
        '<div class="pfas-form-field"><span>Active</span>' + sw("active", "Active", p.active !== false, ro) + "</div>";
    }
    function pointForm(pt) {
      var f = pt.facts || {}, ro = !S.mayEdit, dis = ro ? ' disabled="disabled"' : "";
      var st = find(S.choices.sample_types, "uid", pt.sample_type);
      var locs = (f.locations || []), live = locs.filter(function (l) { return l.active !== false; });
      var inPlan = pt.uid ? S.planPoints.indexOf(pt.uid) >= 0 : pt.in_plan !== false;
      var source = f.origin === "regulator" ? "From the regulator's list" : "Own point";
      var h = '<div class="pfas-fm-head">' + glyph("pin") + "<b>" + esc(pt.title || "New point") + '</b><span class="pfas-muted">' +
        esc(source) + "</span>" + (f.needs_registration ? iconHtml("warn", "Needs registration with the regulator") +
        '<span class="pfas-muted">Needs registration</span>' : "") + "</div>";
      if (!isNum(pt.lat) || !isNum(pt.lon)) {
        h += '<p class="pfas-muted">Not on the map yet.</p>' + (ro ? "" : button("place", "Place on map", { icon: "pin", arg: pt.key }));
      }
      h += field("Point name", "fm-pn", '<input id="fm-pn" class="pfas-input" data-p="title" value="' + esc(pt.title) + '"' + dis + " />") +
        field("Default matrix", "fm-pm", '<select id="fm-pm" class="pfas-select" data-p="sample_type"' + dis + ">" +
              options(S.choices.sample_types, pt.sample_type, "uid", "title", "Choose") + "</select>");
      if (st && st.needs_source) {
        h += '<div class="pfas-form-field"><span>Water source</span><div class="pfas-seg pfas-seg-sm is-fit" role="group" aria-label="Water source">' +
          [["well", "Well"], ["surface", "Surface"]].map(function (w) {
            return '<button type="button" class="pfas-seg-item" data-p="water_source" data-value="' + w[0] + '" aria-pressed="' +
              (f.water_source === w[0] ? "true" : "false") + '"' + dis + ">" + w[1] + "</button>";
          }).join("") + "</div></div>";
      }
      h += field("Collection method", "fm-pc", '<select id="fm-pc" class="pfas-select" data-p="collection_method"' + dis + ">" +
              options(S.choices.collection_methods, f.collection_method, "code", function (c) { return c.words + " · " + c.code; }, "Plan default") + "</select>") +
        field("Treatment", "fm-pt", '<select id="fm-pt" class="pfas-select" data-p="treatment"' + dis + ">" +
              options(S.choices.treatments, f.treatment, "code", function (c) { return c.words + " · " + c.code; }, "Not set") + "</select>") +
        '<div class="pfas-form-field"><span>In this plan</span>' + sw("in_plan", "In this plan", inPlan, ro) + "</div>" +
        '<h3 class="pfas-fm-sub">Sample locations</h3>';
      locs.forEach(function (l, j) {
        if (l.active === false) { return; }
        h += '<div class="pfas-fm-loc">' +
          '<input class="pfas-input" data-p="loc_label" data-i="' + j + '" value="' + esc(l.label) + '" placeholder="Location name" aria-label="Sample location"' + dis + " />" +
          '<select class="pfas-select" data-p="loc_code" data-i="' + j + '" aria-label="Location code"' + dis + ">" +
          options(S.choices.locations, l.code, "code", function (c) { return c.words + " · " + c.code; }, "Choose") + "</select>" +
          '<select class="pfas-select" data-p="loc_treatment" data-i="' + j + '" aria-label="Before or after treatment"' + dis + ">" +
          options(S.choices.treatments, l.treatment, "code", function (c) { return c.words + " · " + c.code; }, "Choose") + "</select>" +
          (ro ? "" : '<button type="button" class="btn-sm btn-secondary" data-p="loc_remove" data-i="' + j + '" aria-label="Remove ' + esc(l.label) + '">' +
                     glyph("close") + "</button>") + "</div>";
      });
      if (!ro) { h += button("loc-add", "Add location", { icon: "add" }); }
      h += '<p class="pfas-muted">' + (live.length > 1 ? "The phone offers these " + live.length + " as choices; the sampler taps one."
                                                      : "There's one location or none, so the phone doesn't ask.") +
        (locs.length > live.length ? " " + (locs.length - live.length) + " no longer in use." : "") + "</p>";
      return h;
    }
    function drawLists() {
      var h = '<h2 class="pfas-fm-title">Areas</h2>';
      if (!S.areas.length) {
        h += '<p class="pfas-empty">No areas yet.' + (S.mayEdit ? " Choose New area and draw one on the map." : "") + "</p>";
      } else {
        h += '<div class="table-wrap"><table class="pfas-table" data-col-resize="fm-areas"><thead><tr><th>Area</th><th>Sample type</th><th>Collection method</th>' +
          "<th>ID prefix</th><th>Sample point</th><th>Active</th></tr></thead><tbody>";
        S.areas.forEach(function (f, i) {
          var p = f.properties, st = find(S.choices.sample_types, "uid", p.sample_type), pt = find(S.points, "uid", p.point);
          var cur = S.sel && S.sel.kind === "area" && S.sel.id === p.id;
          h += '<tr class="pfas-fm-row' + (cur ? " is-current" : "") + '" tabindex="0" data-act="pick-area" data-arg="' + esc(p.id) + '"' +
            (cur ? ' aria-selected="true"' : "") + '><td><span class="pfas-fm-swatch pfas-fm-c' + colourOf(i) + '"></span>' + esc(p.name) + "</td>" +
            "<td>" + esc(st ? st.title : "Not preset") + "</td><td>" + esc(p.collection_method ? codeWords(S.choices.collection_methods, p.collection_method) : "Not preset") +
            "</td><td>" + esc(p.id_prefix || "Not set") + "</td><td>" + esc(pt ? pt.title : "None") + "</td><td>" +
            sw("row_active", p.name + " active", p.active !== false, !S.mayEdit).replace('data-f="row_active"', 'data-f="row_active" data-arg="' + esc(p.id) + '"') +
            "</td></tr>";
        });
        h += "</tbody></table></div>";
      }
      h += '<p class="pfas-muted">Areas can overlap, and the smallest area that holds the phone wins. Near an edge, within the GPS accuracy, ' +
        "the phone shows both areas and the sampler taps one.</p>";
      h += '<h2 class="pfas-fm-title">Sample points</h2><div class="table-wrap"><table class="pfas-table" data-col-resize="fm-points"><thead><tr><th>Point</th><th>Matrix</th>' +
        "<th>On the map</th><th>In this plan</th></tr></thead><tbody>";
      S.points.forEach(function (pt) {
        var st = find(S.choices.sample_types, "uid", pt.sample_type), cur = S.sel && S.sel.kind === "point" && S.sel.key === pt.key;
        var inPlan = pt.uid ? S.planPoints.indexOf(pt.uid) >= 0 : pt.in_plan !== false;
        h += '<tr class="pfas-fm-row' + (cur ? " is-current" : "") + '" tabindex="0" data-act="pick-point" data-arg="' + esc(pt.key) + '"' +
          (cur ? ' aria-selected="true"' : "") + "><td>" + esc(pt.title || "New point") + "</td><td>" + esc(st ? st.title : "Not set") + "</td><td>" +
          (isNum(pt.lat) && isNum(pt.lon) ? "Yes" : "Not yet") + "</td><td>" + (inPlan ? "Yes" : "No") + "</td></tr>";
      });
      h += "</tbody></table></div>";
      els.lists.innerHTML = h;
    }
    function drawStatus() {
      var h = "";
      if (S.problems.length) {
        h += '<div class="alert alert-danger" role="alert"><ul>' + S.problems.map(function (p) { return "<li>" + esc(p) + "</li>"; }).join("") + "</ul></div>";
      }
      if (S.conflict) {
        h += '<div class="alert alert-danger" role="alert">' + esc(S.notice) + " " + button("reload", "Reload the plan") + "</div>";
      } else if (S.notice) {
        h += '<div class="alert alert-success" role="status">' + esc(S.notice) + "</div>";
      }
      els.status.innerHTML = h;
      if (o.saveButton) {
        o.saveButton.hidden = !S.mayEdit;
        o.saveButton.disabled = !S.mayEdit || S.saving || !dirty();
      }
    }
    function drawFinder() {
      if (!S.finder) { els.finder.innerHTML = ""; return; }
      var F = S.finder, h = '<div class="pfas-modal open" role="presentation"><div class="pfas-modal-box is-narrow" role="dialog" aria-modal="true" aria-labelledby="fm-find-t">' +
        '<h2 id="fm-find-t" class="pfas-fm-title">Add from map list</h2>' +
        '<p class="pfas-muted">Search the regulator\'s list of sample points by name.</p>' +
        field("Name", "fm-q", '<input id="fm-q" class="pfas-input" data-act="find-q" value="' + esc(F.q) + '" autocomplete="off" />') +
        button("find-go", "Search", { icon: "search" });
      if (F.message) { h += '<p class="pfas-muted" role="status">' + esc(F.message) + "</p>"; }
      if (F.results.length) {
        h += '<ul class="pfas-fm-hits">' + F.results.map(function (r, i) {
          var have = find(S.points, "title", r.name);
          return "<li><span>" + esc(r.name) + "</span>" + (have ? '<span class="pfas-muted">Already a point of this client</span>'
                                                                : button("find-pick", "Add", { arg: i, icon: "add" })) + "</li>";
        }).join("") + "</ul>";
      }
      h += '<div class="form-actions">' + button("find-close", "Close") + "</div></div></div>";
      els.finder.innerHTML = h;
    }
    function drawLayer() {
      if (!S.layer) { els.layer.innerHTML = ""; return; }
      var st = S.layer.st, set = st.settings || {}, rep = st.report || {}, h = '<h2 class="pfas-fm-title">The regulator\'s point list</h2>' +
        '<p class="pfas-muted">One list for every client, fetched by the server when you ask. "Add from map list" searches it.</p>' +
        (st.may_set_source
          ? field("Address of the list", "fm-lu", '<input id="fm-lu" class="pfas-input" value="' + esc(set.source_url) + '" placeholder="https://" />') +
            field("Property holding each point's name", "fm-ln", '<input id="fm-ln" class="pfas-input" value="' + esc(set.name_field) + '" />') +
            field("Property holding each point's ID", "fm-li", '<input id="fm-li" class="pfas-input" value="' + esc(set.id_field) + '" placeholder="The feature\'s own" />')
          : "") +
        '<div class="form-actions">' + (st.may_set_source ? button("layer-save", "Save the address", { disabled: S.layer.busy }) : "") +
        button("layer-fetch", "Fetch now", { disabled: S.layer.busy || (st.may_set_source && !set.source_url) }) + "</div>";
      if (S.layer.problems.length) {
        h += '<div class="alert alert-danger" role="alert"><ul>' + S.layer.problems.map(function (p) { return "<li>" + esc(p) + "</li>"; }).join("") + "</ul></div>";
      } else if (S.layer.message) { h += '<div class="alert alert-success" role="status">' + esc(S.layer.message) + "</div>"; }
      h += '<p class="pfas-muted">' + (st.fetched_at ? "Last fetched " + esc(st.fetched_at) + " by " + esc(st.fetched_by) + ": " + esc(st.count) + (st.count === 1 ? " point." : " points.") :
                                      "Not fetched yet.") + "</p>";
      [["cleared", "Now listed, no longer needing registration"], ["gone", "Regulator points the list no longer holds"]].forEach(function (k) {
        if ((rep[k[0]] || []).length) { h += "<p><b>" + esc(k[1]) + ":</b> " + rep[k[0]].map(esc).join(", ") + "</p>"; }
      });
      if ((rep.moved || []).length) {
        h += "<p><b>Moved in the list:</b> " + rep.moved.map(function (m) { return esc(m.title) + " by " + esc(m.distance_m) + " m"; }).join(", ") + "</p>";
      }
      els.layer.innerHTML = h;
    }
    /* the site administrator's list of basemaps */
    function drawBasemaps() {
      var d = S.bm.draft;
      if (!els.basemaps) { return; }
      if (!d) { els.basemaps.innerHTML = ""; return; }
      var h = '<h2 class="pfas-fm-title">Map backgrounds</h2>' +
        '<p class="pfas-muted">The backgrounds the map and, if you allow it, the phone can show. Tiles are fetched as they are viewed.</p>' +
        '<div class="table-wrap"><table class="pfas-table" data-col-resize="fm-basemaps"><thead><tr><th>On</th><th>Name</th><th>Tile address</th>' +
        "<th>Credit</th><th>Highest zoom</th><th>Offline</th><th>Default</th><th></th></tr></thead><tbody>";
      d.presets.forEach(function (p, i) {
        h += "<tr><td>" + sw("bm_on", "Show " + p.name, p.on) + '</td><td data-bm-i="' + i + '">' + esc(p.name) + "</td><td>" +
          (p.kind === "google" ? "Google Map Tiles API, with your key" : esc(p.url)) + "</td><td>" + esc(p.attribution) + "</td><td>" + esc(p.max_zoom) +
          "</td><td>" + (p.offline ? "Allowed" : "Never") + '</td><td><input type="radio" name="bm_default" data-f="bm_default" value="' + esc(p.id) +
          '" aria-label="Default: ' + esc(p.name) + '"' + (d.default === p.id ? ' checked="checked"' : "") + " /></td><td></td></tr>";
      });
      d.entries.forEach(function (e, i) {
        var at = ' data-i="' + i + '"';
        h += "<tr><td></td><td><input type=\"text\" class=\"pfas-input\" data-f=\"bm_name\"" + at + ' value="' + esc(e.name) + '" aria-label="Name" /></td>' +
          '<td><input type="text" class="pfas-input" data-f="bm_url"' + at + ' value="' + esc(e.url) + '" placeholder="Address with {z}, {x} and {y}" aria-label="Tile address" /></td>' +
          '<td><input type="text" class="pfas-input" data-f="bm_attr"' + at + ' value="' + esc(e.attribution) + '" aria-label="Credit" /></td>' +
          '<td><input type="number" min="1" max="22" data-f="bm_zoom"' + at + ' value="' + esc(e.max_zoom) + '" aria-label="Highest zoom" /></td>' +
          "<td>" + sw("bm_offline", "Offline caching allowed", e.offline).replace("<input ", "<input" + at + " ") + '</td><td><input type="radio" name="bm_default" data-f="bm_default" value="' +
          esc(e.id) + '" aria-label="Default: ' + esc(e.name) + '"' + (d.default === e.id ? ' checked="checked"' : "") + " /></td><td>" +
          button("bm-remove", "Remove", { arg: i }) + "</td></tr>";
      });
      h += "</tbody></table></div>" + '<div class="form-actions">' + button("bm-add", "Add a basemap") + "</div>" +
        field("Google Map Tiles API key", "fm-gk", '<input id="fm-gk" type="password" class="pfas-input" autocomplete="off" placeholder="' +
          (d.google_key_set ? "A key is kept. Type a new one to replace it" : "Paste the lab's own key") + '" data-f="bm_key" />') +
        '<p class="pfas-muted">' + esc(d.terms) + "</p>" +
        (d.google_key_set ? button("bm-key-clear", d.google_key_clear ? "The key will be removed" : "Remove the key", { pressed: !!d.google_key_clear }) : "") +
        '<div class="pfas-form-field"><label>Allow an online basemap on the phone ' + sw("bm_phone", "Allow an online basemap on the phone", d.phone_online) +
        '</label><span class="pfas-muted">When it\'s off, the phone asks no other site for anything and shows a plain ground.</span></div>' +
        '<div class="form-actions">' + button("bm-save", "Save backgrounds", { primary: true, disabled: S.bm.busy }) + "</div>";
      if (S.bm.problems.length) {
        h += '<div class="alert alert-danger" role="alert"><ul>' + S.bm.problems.map(function (p) { return "<li>" + esc(p) + "</li>"; }).join("") + "</ul></div>";
      } else if (S.bm.message) { h += '<div class="alert alert-success" role="status">' + esc(S.bm.message) + "</div>"; }
      els.basemaps.innerHTML = h;
    }
    function draw() {
      if (S.error) { els.status.innerHTML = '<div class="alert alert-danger" role="alert">' + esc(S.error) + "</div>"; return; }
      if (!S.loaded) { return; }
      drawTools(); drawSide(); drawLists(); drawStatus(); drawFinder(); drawLayer(); drawBasemaps();
      /* while a shape is being reshaped its polygon keeps its handles */
      if (map && S.mode !== "reshape") {
        map.areas(S.areas, S.sel && S.sel.kind === "area" ? S.sel.id : null);
        map.points(S.points, S.sel && S.sel.kind === "point" ? S.sel.key : null, S.mayEdit && !S.mode);
      }
    }

    /* an edit in the basemap editor, kept in the draft until Save */
    function basemapEdit(t, f, value) {
      var d = S.bm.draft, i = Number(t.getAttribute("data-i"));
      if (f === "bm_on") { var row = t.closest("tr").querySelector("[data-bm-i]"); d.presets[Number(row.getAttribute("data-bm-i"))].on = !!value; }
      else if (f === "bm_default") { d.default = value; }
      else if (f === "bm_phone") { d.phone_online = !!value; }
      else if (f === "bm_key") { d.google_key_new = value; }
      else if (d.entries[i]) {
        var e = d.entries[i];
        if (f === "bm_name") { e.name = value; } else if (f === "bm_url") { e.url = value; }
        else if (f === "bm_attr") { e.attribution = value; } else if (f === "bm_zoom") { e.max_zoom = value; }
        else if (f === "bm_offline") { e.offline = !!value; }
      }
    }

    /* ── events ── */
    function act(name, arg) {
      if (name === "new-area") { S.mode = "draw"; drawTools(); if (map) { map.draw(function (g) { api.addArea(g); }); } }
      else if (name === "add-point" || name === "place") {
        S.mode = "place"; drawTools();
        if (map) {
          map.place(function (lat, lon) {
            S.mode = null;
            if (name === "place") { api.movePoint(arg, lat, lon); return; }
            api.addPoint({ uid: null, title: "", lat: Math.round(lat * 1e6) / 1e6, lon: Math.round(lon * 1e6) / 1e6,
                           sample_type: "", in_plan: true, facts: { origin: "own", needs_registration: true, water_source: "",
                           collection_method: "", treatment: "", locations: [] } });
          });
        }
      }
      else if (name === "reshape") {
        if (S.mode === "reshape") { S.mode = null; if (map) { map.cancel(); } draw(); return; }
        S.mode = "reshape"; drawTools(); if (map) { map.reshape(S.sel.id, function (id, g) { api.reshape(id, g); }); }
      }
      else if (name === "cancel") { S.mode = null; if (map) { map.cancel(); } draw(); }
      else if (name === "delete") { api.deleteSelected(); }
      else if (name === "pick-area") { api.pick("area", arg); }
      else if (name === "pick-point") { api.pick("point", arg); }
      else if (name === "loc-add") { setPoint(point(S.sel.key), "loc_add"); draw(); }
      else if (name === "find") { S.finder = { q: "", results: [], message: "" }; drawFinder(); }
      else if (name === "find-go") { var q = root.querySelector("#fm-q"); api.search(q ? q.value : ""); }
      else if (name === "find-pick") {
        var hit = S.finder.results[Number(arg)];
        S.finder = null; drawFinder();
        if (hit) { api.addPoint(pointFromLayer(hit, S.plan.defaults)); }
      }
      else if (name === "find-close") { S.finder = null; drawFinder(); }
      else if (name === "reload") { api.load(); }
      else if (name === "layer-save") {
        api.layerPost({ action: "settings", settings: { source_url: root.querySelector("#fm-lu").value,
                        name_field: root.querySelector("#fm-ln").value, id_field: root.querySelector("#fm-li").value } });
      }
      else if (name === "layer-fetch") { api.layerPost({ action: "refresh" }); }
      else if (name === "bm-add") {
        S.bm.draft.entries.push({ id: "", name: "", kind: "xyz", url: "", attribution: "", max_zoom: 18, offline: false }); drawBasemaps();
      }
      else if (name === "bm-remove") { S.bm.draft.entries.splice(Number(arg), 1); drawBasemaps(); }
      else if (name === "bm-key-clear") { S.bm.draft.google_key_clear = !S.bm.draft.google_key_clear; drawBasemaps(); }
      else if (name === "bm-save") { api.saveBasemaps(); }
    }
    root.addEventListener("click", function (e) {
      var t = e.target.closest ? e.target.closest("[data-act], [data-p]") : null;
      if (!t || t.disabled) { return; }
      /* a switch acts on its change; picking its row here would redraw the
         row and drop the switch before its change is seen */
      if (e.target.closest(".pfas-switch")) { return; }
      if (t.getAttribute("data-p") === "water_source") { setPoint(point(S.sel.key), "water_source", t.getAttribute("data-value")); draw(); return; }
      if (t.getAttribute("data-p") === "loc_remove") { setPoint(point(S.sel.key), "loc_remove", null, Number(t.getAttribute("data-i"))); draw(); return; }
      if (t.tagName === "INPUT") { return; }
      act(t.getAttribute("data-act"), t.getAttribute("data-arg"));
    });
    root.addEventListener("keydown", function (e) {
      var t = e.target;
      if (e.key === "Enter" && t.getAttribute && /^pick-/.test(t.getAttribute("data-act") || "")) {
        e.preventDefault(); act(t.getAttribute("data-act"), t.getAttribute("data-arg"));
      }
      if (e.key === "Enter" && t.id === "fm-q") { e.preventDefault(); api.search(t.value); }
      if (e.key === "Escape" && S.finder) { S.finder = null; drawFinder(); }
    });
    root.addEventListener("change", function (e) {
      var t = e.target, f = t.getAttribute("data-f"), p = t.getAttribute("data-p");
      var value = t.type === "checkbox" ? t.checked : t.value;
      if (f === "bm_pick") { api.useBasemap(value); drawTools(); return; }
      if (f && f.indexOf("bm_") === 0 && S.bm.draft) { basemapEdit(t, f, value); return; }
      if (f === "row_active") { var ra = area(t.getAttribute("data-arg")); if (ra) { setArea(ra, "active", value); draw(); } return; }
      if (f && S.sel && S.sel.kind === "area") { setArea(area(S.sel.id), f, value); draw(); return; }
      if (f === "in_plan" && S.sel && S.sel.kind === "point") { setPoint(point(S.sel.key), "in_plan", value); draw(); return; }
      if (p && S.sel && S.sel.kind === "point") {
        setPoint(point(S.sel.key), p, value, Number(t.getAttribute("data-i"))); draw();
      }
    });
    if (o.saveButton) { o.saveButton.addEventListener("click", function () { api.save(); }); }

    /* the frame: drawn once, so the map keeps its element */
    root.innerHTML = '<div class="pfas-fm">' +
      '<div class="pfas-fm-status"></div>' +
      '<div class="pfas-fm-tools" role="toolbar" aria-label="Map tools"></div>' +
      '<p class="pfas-fm-hint pfas-muted" role="status"></p>' +
      '<div class="pfas-fm-main"><div class="pfas-fm-map" aria-label="Map of the project\'s sample points and areas"></div>' +
      '<section class="pfas-fm-side" aria-label="Chosen area or point"></section></div>' +
      '<section class="pfas-fm-lists"></section><section class="pfas-fm-layer"></section><section class="pfas-fm-basemaps"></section><div class="pfas-fm-finder"></div></div>';
    els = { status: root.querySelector(".pfas-fm-status"), tools: root.querySelector(".pfas-fm-tools"),
            hint: root.querySelector(".pfas-fm-hint"), side: root.querySelector(".pfas-fm-side"),
            lists: root.querySelector(".pfas-fm-lists"), finder: root.querySelector(".pfas-fm-finder"),
            layer: root.querySelector(".pfas-fm-layer"), basemaps: root.querySelector(".pfas-fm-basemaps") };
    var handlers = { pickArea: function (id) { api.pick("area", id); }, pickPoint: function (k) { api.pick("point", k); },
                     movePoint: function (k, lat, lon) { api.movePoint(k, lat, lon); } };
    if (o.map) { map = o.map(handlers); }
    else if (global.L) { map = leafletMap(root.querySelector(".pfas-fm-map"), global.L, { entry: FALLBACK, handlers: handlers }); }
    api.ready = api.load();
    return api;
  }

  var FM = { mount: mount, planBody: planBody, pointBody: pointBody, pointFromLayer: pointFromLayer,
             areaProblems: areaProblems, tileLayerOf: tileLayerOf, retryTiles: retryTiles, normalisePrefix: normalisePrefix, newAreaId: newAreaId, newArea: newArea,
             markerHtml: markerHtml, areaLabel: areaLabel, colourOf: colourOf, registerBasemap: registerBasemap,
             basemaps: BASEMAPS, esc: esc };
  global.PFAS = global.PFAS || {};
  global.PFAS.fieldMap = FM;
  if (typeof module !== "undefined" && module.exports) { module.exports = FM; }

  if (typeof document !== "undefined" && typeof module === "undefined") {
    var boot = function () {
      var root = document.getElementById("pfas-field-map");
      if (!root) { return; }
      mount(root, { base: root.getAttribute("data-base"), project: root.getAttribute("data-project"),
                    token: root.getAttribute("data-token") || "",
                    saveButton: document.getElementById("pfas-fm-save") });
    };
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", boot); } else { boot(); }
  }
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this));
