/* pfas-sampling-map.js -- the phone page's map (boards 3 and 10): where the
 * sampler is among the project's areas and points, the dropped pin, and
 * "New point here". Loaded after pfas-sampling.js, before the page starts;
 * it adds to PFAS.sampling and its App.
 *
 * The rules (pfas-field-geo.js decides the geometry):
 *   - with a GPS fix, "You are near" shows the area holding the position
 *     (the smallest wins), both areas when an edge is within the fix's
 *     accuracy, else the nearest points with their distance;
 *   - on the map the sampler may tap another point or area, or drag the pin
 *     to where the sample was really taken: the pin snaps into the area
 *     holding it, that area's presets follow, and the pin's offset from the
 *     fix goes with the item; "Use GPS position" takes the pin away;
 *   - "New point here" makes a new_point item at the pin or the fix, with
 *     the next free own name; the point needs registration, and until the
 *     lab answers, the phone's items name it by the new_point's item id.
 * The map draws the areas and points on a plain ground: no tile is fetched
 * from any host in field mode (a tile request tells its host where the
 * phone is), and none is fetched ahead. Only when the lab has allowed an
 * online basemap on the phone does the pack carry one (its "basemap": the
 * lab's choices and default): the sampler may switch to one while online, a
 * tile is fetched as it is viewed, and offline the plain ground stays.
 *
 *   PFAS.sampling.near     the pure parts, run under Node
 * Plain ES5 with Promises, as pfas-sampling.js. */
(function (g) {
  "use strict";
  var S = g.PFAS && g.PFAS.sampling;
  if (!S || !S.App) { return; }
  var G = g.PFAS.fieldGeo, U = S.util, R = S.rules, SC = S.screens, A = S.App.prototype, esc = U.esc;
  var NEAREST = 5;                     /* points offered outside every area */
  var NAME_MAX = 100;                  /* the longest point name: field_contract.NAME_MAX, pinned by a test */
  var OWN = "OWN-";                    /* the stem of a point made on the phone */

  function isNum(v) { return typeof v === "number" && isFinite(v); }
  function hasPos(p) { return !!p && isNum(p.lat) && isNum(p.lon); }

  /* ── pure ── */
  function areasOf(pack) {
    var fc = pack && pack.areas;
    return ((fc && fc.features) || []).filter(function (f) { return f && f.properties && f.properties.active !== false; });
  }
  function areaOf(pack, id) {
    var list = areasOf(pack);
    for (var i = 0; i < list.length; i++) { if (list[i].properties.id === id) { return list[i]; } }
    return null;
  }
  function distanceWords(m) {
    if (!isNum(m)) { return ""; }
    if (m < 1000) { return Math.round(m) + " m"; }
    return (Math.round(m / 100) / 10) + " km";
  }
  /* what board 3 shows at a position: {area, candidates, ambiguous, nearest, areaPoint} */
  function nearAt(pack, at, accuracy) {
    if (!hasPos(at) || !G) { return null; }
    var hit = G.areasAt(at.lat, at.lon, accuracy, areasOf(pack));
    var pts = (pack.points || []).filter(hasPos);
    var areaPoint = hit.area && hit.area.properties.point ? R.pointOf(pack, hit.area.properties.point) : null;
    return { area: hit.area, candidates: hit.candidates, ambiguous: hit.ambiguous, areaPoint: areaPoint,
             nearest: G.nearestPoints(at.lat, at.lon, pts, NEAREST).map(function (n) {
               return { point: n.point, distance_m: n.distance_m, words: distanceWords(n.distance_m) };
             }) };
  }
  /* the fix and the position an item carries, and the area it falls in:
     the pin when one is dropped (its offset from the fix kept), else the
     fix, else the point's own place */
  function placeFor(fix, pin, point, pack) {
    var gps = hasPos(fix) ? { lat: fix.lat, lon: fix.lon, accuracy_m: fix.accuracy_m, at: fix.at } : null;
    if (hasPos(pin) || gps) {
      var p = G.positionFrom(gps, hasPos(pin) ? pin : null, areasOf(pack));
      return { gps: gps, position: p.position, area: p.area };
    }
    if (hasPos(point)) { return { gps: null, position: { lat: point.lat, lon: point.lon, how: "point", offset_m: 0 }, area: null }; }
    return { gps: null, position: null, area: null };
  }
  /* the next free own name: OWN- and a number one above any the pack has */
  function ownName(pack) {
    var top = 0, re = new RegExp("^" + OWN + "(\\d+)$", "i");
    ((pack && pack.points) || []).forEach(function (p) { var m = re.exec(p.title || ""); if (m) { top = Math.max(top, Number(m[1])); } });
    return (OWN + U.pad(top + 1, 2)).slice(0, NAME_MAX);
  }
  /* the matrices a new point may have: those the plan analyses that a point
     of the pack names; water asks its source where the pack's points of it carry one */
  function matrices(pack) {
    var out = [], seen = {};
    ((pack && pack.analyses) || []).forEach(function (a) {
      if (seen[a.sample_type]) { return; }
      var named = ((pack.points) || []).filter(function (p) { return p.sample_type && p.sample_type.uid === a.sample_type; });
      if (!named.length) { return; }
      seen[a.sample_type] = true;
      out.push({ uid: a.sample_type, title: named[0].sample_type.title,
                 needs_source: named.some(function (p) { return !!p.water_source; }) });
    });
    return out;
  }
  function newPointData(name, matrix, at, source) {
    return { proposed_title: name, sample_type: matrix, lat: Math.round(at.lat * 1e6) / 1e6, lon: Math.round(at.lon * 1e6) / 1e6,
             water_source: source || "" };
  }
  /* the pack's point for a new point not yet answered: named by its item id */
  function localPoint(item, matrix) {
    var d = item.data;
    return { uid: item.item_id, title: d.proposed_title, lat: d.lat, lon: d.lon,
             sample_type: { uid: d.sample_type, title: matrix ? matrix.title : "" }, water_source: d.water_source || "",
             needs_registration: true, collection_method: "", treatment: "", locations: [], made_here: true };
  }
  /* an area's presets on a new sample card */
  function withArea(card, area) {
    card.area = area ? area.properties.id : null;
    if (area && area.properties.collection_method) { card.collection_method = area.properties.collection_method; }
    return card;
  }
  /* the markers' and areas' names: text, never markup */
  function label(text) { return esc(text); }

  S.near = { areasOf: areasOf, areaOf: areaOf, distanceWords: distanceWords, nearAt: nearAt, placeFor: placeFor,
             ownName: ownName, matrices: matrices, newPointData: newPointData, localPoint: localPoint,
             withArea: withArea, label: label };

  /* a new point the lab named otherwise (its name was taken) takes the
     lab's name on the phone; its uid stays the item id the trip's items use */
  var effects = S.queue.Queue.prototype.effects;
  S.queue.Queue.prototype.effects = function (item, ans) {
    var store = this.store, res = (ans && ans.result) || {};
    return effects.call(this, item, ans).then(function (v) {
      if (item.kind !== "new_point" || !res.title) { return v; }
      var trip = store.get("trips", item.trip_id), pack = trip ? store.get("packs", trip.project) : null;
      var pt = pack ? R.pointOf(pack, item.item_id) : null;
      if (!pt || pt.title === res.title) { return v; }
      pt.title = res.title;
      return store.put("packs", pack, trip.project);
    });
  };

  /* ── the App ── */
  A.here = function () { return hasPos(this.state.pin) ? this.state.pin : this.state.fix; };
  /* the area a sample is taken in: the one tapped or snapped to, else the
     one holding the position, unless an edge is too close to tell */
  A.chosenArea = function () {
    var pack = this.pack();
    if (this.state.area) { return areaOf(pack, this.state.area); }
    var fix = this.state.fix, n = nearAt(pack, this.here(), hasPos(this.state.pin) ? 0 : fix && fix.accuracy_m);
    return n && !n.ambiguous ? n.area : null;
  };
  var where = A.where;
  A.where = function (point) {
    if (!G) { return where.call(this, point); }
    var p = placeFor(this.state.fix, this.state.pin, point, this.pack());
    return { gps: p.gps, position: p.position };
  };
  var newCard = A.newCard;
  A.newCard = function (point) { return withArea(newCard.call(this, point), this.chosenArea()); };

  var model = A.model;
  A.model = function (name) {
    if (name === "map") { return this.mapModel(); }
    if (name === "newpoint") { return this.newPointModel(); }
    var m = model.call(this, name);
    if (m && name === "points") {
      var at = this.here(), fix = this.state.fix;
      m.near = nearAt(m.pack, at, hasPos(this.state.pin) ? 0 : fix && fix.accuracy_m);
      m.accuracy = fix && isNum(fix.accuracy_m) ? Math.round(fix.accuracy_m) : null;
      m.pinned = hasPos(this.state.pin);
      m.chosenArea = this.chosenArea();
      m.hasAreas = areasOf(m.pack).length > 0;
    }
    return m;
  };
  A.mapModel = function () {
    var m = this.common({});
    if (!m.pack) { return null; }
    var p = placeFor(this.state.fix, this.state.pin, null, m.pack);
    m.fix = this.state.fix; m.pin = this.state.pin; m.place = p; m.area = this.chosenArea();
    m.bm = this.basemapChoices();
    return m;
  };
  /* the lab's online basemaps, when it allowed them on the phone: {options, pick} or null */
  A.basemapChoices = function () {
    var b = this.pack() && this.pack().basemap;
    if (!b || !(b.options || []).length) { return null; }
    var ids = b.options.map(function (o) { return o.id; }), pick = this.state.bm;
    if (pick !== "plain" && ids.indexOf(pick) < 0) { pick = b["default"]; }
    return { options: b.options, pick: pick, online: this.isOnline() };
  };
  A.newPointModel = function () {
    var m = this.common({}), np = this.state.np;
    if (!m.pack || !np) { return null; }
    m.np = np; m.at = this.here(); m.matrices = matrices(m.pack);
    m.matrix = U.byId(m.matrices, "uid", np.sample_type);
    m.ready = hasPos(m.at) && !!m.matrix && (!m.matrix.needs_source || !!np.water_source);
    return m;
  };

  /* ── screens ── */
  var points = SC.points;
  SC.points = function (m) {
    var html = points(m), near = "", n = m.near, icon = m.icon;
    if (n) {
      if (n.ambiguous) {
        near += '<div class="smp-card is-info"><span class="smp-lbl">Areas</span><b class="smp-title">You may be in more than one area</b>' +
          '<span class="smp-mut">The GPS is within ' + esc(m.accuracy) + " m of an edge: tap the area you are in.</span>" +
          n.candidates.map(function (f) {
            return SC.btn("area", f.properties.name, "btn-secondary smp-wide", { "data-id": f.properties.id,
              "aria-pressed": m.chosenArea && m.chosenArea.properties.id === f.properties.id ? "true" : "false" });
          }).join("") + "</div>";
      } else if (n.area) {
        near += '<div class="smp-card is-info"><span class="smp-lbl">Area</span><b class="smp-title">You are in ' + esc(n.area.properties.name) + "</b>" +
          '<span class="smp-mut">' + (m.pinned ? "At the pin" : "GPS ±" + esc(m.accuracy) + " m") + " · presets from the field plan</span>" +
          (n.areaPoint ? SC.btn("point", "Sample at " + n.areaPoint.title, "btn-primary smp-wide", { "data-uid": n.areaPoint.uid }) : "") + "</div>";
      } else if (m.hasAreas) {
        near += '<p class="smp-mut">Not inside any of the project\'s areas, so the nearest sample points are offered.</p>';
      }
      if (n.nearest.length) {
        near += '<span class="smp-lbl">Nearest points · GPS ±' + esc(m.accuracy) + ' m</span><div class="smp-list">' +
          n.nearest.map(function (x) {
            return '<button type="button" class="smp-row" data-act="point" data-uid="' + esc(x.point.uid) + '"><span class="smp-row-text"><b>' +
              esc(x.point.title) + '</b><span class="smp-mut">' + esc(x.point.sample_type ? x.point.sample_type.title : "") +
              (x.point.needs_registration ? " · needs registration" : "") + '</span></span><span class="smp-row-end">' + esc(x.words) + "</span></button>";
          }).join("") + "</div>";
      }
    } else {
      near += SC.notice("info", "No GPS position yet: find the point by name, or open the map.");
    }
    near += '<div class="smp-pair">' + SC.btn("map", "Map", "btn-secondary smp-wide", null, (icon ? icon("pin", { hidden: true }) : "") + "Map") +
      SC.btn("newpoint", "New point here", "btn-secondary smp-wide", n ? null : { disabled: "disabled" },
             (icon ? icon("add", { hidden: true }) : "") + "New point here") + "</div>";
    return html.replace('<main class="smp-body">', '<main class="smp-body">' + near);
  };
  SC.map = function (m) {
    var p = m.place, b = "";
    b += '<div id="smp-map" class="smp-map" role="application" aria-label="Map of the project\'s sample points and areas"></div>';
    if (m.bm) {
      b += '<label class="smp-lbl" for="smp-bm">Map background</label><select id="smp-bm" class="smp-select">' +
        '<option value="plain"' + (m.bm.pick === "plain" ? ' selected="selected"' : "") + ">Plain</option>" +
        m.bm.options.map(function (o) {
          return '<option value="' + esc(o.id) + '"' + (o.id === m.bm.pick ? ' selected="selected"' : "") + ">" + esc(o.name) + "</option>";
        }).join("") + "</select>" +
        (m.bm.online ? "" : '<span class="smp-mut">You\'re offline, so the plain background stays until the phone has signal.</span>');
    }
    b += '<div class="smp-card"><span class="smp-lbl">Where the sample is taken</span>';
    if (!p.position) {
      b += '<span class="smp-mut">No GPS position yet. Tap a point or an area to choose it.</span>';
    } else if (p.position.how === "pin") {
      b += '<b class="smp-title">At the pin</b><span class="smp-mut">' + esc(distanceWords(p.position.offset_m)) + " from the GPS position" +
        (m.fix ? "" : "; no GPS position yet") + "</span>";
    } else {
      b += '<b class="smp-title">At the GPS position</b><span class="smp-mut">Drag the pin to where the sample is really taken.</span>';
    }
    b += m.area ? '<span class="smp-mut">In ' + esc(m.area.properties.name) + ": its presets follow.</span>" : "";
    b += "</div>";
    return SC.bar("Map", m.project ? m.project.title : "", "") + '<main class="smp-body">' + b + "</main>" +
      '<div class="smp-foot">' + SC.btn("pin-reset", "Use GPS position", "btn-secondary smp-wide", m.pin && m.fix ? null : { disabled: "disabled" }) +
      SC.btn("points", "Done", "btn-primary smp-wide") + "</div>";
  };
  SC.newpoint = function (m) {
    var b = "", np = m.np;
    b += '<div class="smp-card"><span class="smp-lbl">New point</span><b class="smp-title">' + esc(np.name) + "</b>" +
      '<span class="smp-mut">' + (m.at ? "At " + (np.pinned ? "the pin" : "the GPS position") + "." : "Wait for a GPS position, or drop the pin on the map.") +
      " The point needs registration with the regulator before its results reach the EDD.</span></div>";
    if (m.matrices.length) {
      b += SC.group("np_matrix", "Matrix", m.matrices.map(function (x) { return { value: x.uid, words: x.title }; }), np.sample_type)
        .replace(/data-act="pick"/g, 'data-act="np-pick"');
    } else {
      b += SC.notice("warn", "The field plan names no matrix a new point can have.");
    }
    if (m.matrix && m.matrix.needs_source) {
      b += SC.group("np_source", "Water source", [{ value: "well", words: "Well" }, { value: "surface", words: "Surface water" }], np.water_source)
        .replace(/data-act="pick"/g, 'data-act="np-pick"');
    }
    return SC.bar("New point here", m.project ? m.project.title : "", "") + '<main class="smp-body">' + b + "</main>" +
      '<div class="smp-foot">' + SC.btn("save-newpoint", "Save the point", "btn-primary smp-big-btn", m.ready ? null : { disabled: "disabled" }) +
      SC.btn("points", "Cancel", "btn-secondary smp-wide") + "</div>";
  };

  /* ── acts ── */
  A.acts.map = function () { this.say(null); this.show("map"); };
  A.acts.area = function (el) {
    this.state.area = el.getAttribute("data-id");
    var a = this.chosenArea();
    if (a && a.properties.point && R.pointOf(this.pack(), a.properties.point)) { this.state.point = a.properties.point; }
    this.render();
  };
  A.acts["pin-reset"] = function () { this.state.pin = null; this.snapArea(); this.render(); };
  A.acts.newpoint = function () {
    var ms = matrices(this.pack());
    this.state.np = { name: ownName(this.pack()), sample_type: ms.length === 1 ? ms[0].uid : null, water_source: null,
                      pinned: hasPos(this.state.pin) };
    this.say(null); this.show("newpoint");
  };
  A.acts["np-pick"] = function (el) {
    var np = this.state.np, v = el.getAttribute("data-value");
    if (!np) { return; }
    if (el.getAttribute("data-group") === "np_matrix") { np.sample_type = v; np.water_source = null; } else { np.water_source = v; }
    this.render();
  };
  A.acts["save-newpoint"] = function () {
    var self = this, m = this.newPointModel();
    if (!m || !m.ready) { return Promise.resolve(); }
    var data = newPointData(m.np.name, m.matrix.uid, m.at, m.matrix.needs_source ? m.np.water_source : "");
    return this.save("new_point", data, null).then(function (item) {
      var pack = self.pack();
      pack.points = (pack.points || []).concat([localPoint(item, m.matrix)]);
      return self.store.put("packs", pack, self.trip().project).then(function () {
        self.state.np = null; self.state.point = item.item_id;
        self.say("ok", data.proposed_title + " saved: it needs registration with the regulator.");
        self.show("point");
      });
    });
  };
  /* the pin's or the fix's area becomes the chosen one: its presets follow */
  A.snapArea = function () {
    var p = placeFor(this.state.fix, this.state.pin, null, this.pack());
    this.state.area = p.area ? p.area.properties.id : null;
  };

  /* ── the map, drawn after the screen is ── */
  var render = A.render;
  A.render = function () {
    if (this.leaflet) { this.state.view = this.leaflet.view(); this.leaflet.remove(); this.leaflet = null; }
    render.call(this);
    if (this.state.screen === "map" && this.d.L !== null) {
      var el = this.d.root.querySelector("#smp-map"), L = this.d.L || g.L;
      if (el && L) { this.leaflet = drawMap(this, el, L); }
      var sel = this.d.root.querySelector("#smp-bm"), app = this;
      if (sel) { sel.addEventListener("change", function () { app.state.bm = sel.value; app.render(); }); }
    }
  };
  /* a tile this lab server refused for being asked too fast (429) is asked for again after a
     short, spread pause, twice at most */
  function retryTiles(layer) {
    if (!layer || !layer.on) { return; }
    layer.on("tileerror", function (ev) {
      var tile = ev && ev.tile;
      if (!tile || (tile.__retries || 0) >= 2) { return; }
      tile.__retries = (tile.__retries || 0) + 1;
      var base = String(tile.src || "").replace(/([?&])_r=\d+&?/, "$1").replace(/[?&]$/, "");
      setTimeout(function () { tile.src = base + (base.indexOf("?") < 0 ? "?" : "&") + "_r=" + tile.__retries; },
                 500 * tile.__retries + Math.floor(Math.random() * 400));
    });
  }
  /* the chosen online basemap under the areas; none offline or when "Plain" is chosen */
  function addBasemap(app, map, L) {
    var bm = app.basemapChoices();
    if (!bm || !bm.online || bm.pick === "plain" || !L.tileLayer) { return; }
    var entry = bm.options.filter(function (o) { return o.id === bm.pick; })[0];
    if (!entry) { return; }
    function add(url) {
      var layer = L.tileLayer(url, { maxZoom: entry.max_zoom || 18, crossOrigin: false, referrerPolicy: entry.kind === "google" ? "origin" : "no-referrer",
                                     attribution: esc(entry.attribution || "") });
      if (entry.kind === "google") { retryTiles(layer); }
      layer.addTo(map);
      if (layer.bringToBack) { layer.bringToBack(); }
    }
    /* Google's tiles come through the lab's own server, which holds the key */
    add(entry.kind === "google" ? app.url("pfas-field-map", "layer=tile&z={z}&x={x}&y={y}") : entry.url);
  }
  function drawMap(app, el, L) {
    var pack = app.pack(), map = L.map(el, { zoomControl: true, attributionControl: false });
    var bounds = L.latLngBounds([]), areas = areasOf(pack), here = app.here();
    areas.forEach(function (f, i) {
      var g2 = f.geometry, flip = function (r) { return r.map(function (c) { return [c[1], c[0]]; }); };
      var ll = g2.type === "MultiPolygon" ? g2.coordinates.map(function (p) { return p.map(flip); }) : g2.coordinates.map(flip);
      var chosen = app.state.area === f.properties.id;
      var layer = L.polygon(ll, { weight: chosen ? 4 : 2, fillOpacity: chosen ? 0.3 : 0.15,
                                  className: "smp-area smp-area-c" + ((i % 6) + 1) + (chosen ? " is-chosen" : "") }).addTo(map);
      layer.bindTooltip(label(f.properties.name), { permanent: true, direction: "center", className: "smp-area-label" });
      layer.on("click", function () { app.act("area", { getAttribute: function () { return f.properties.id; } }); });
      bounds.extend(layer.getBounds());
    });
    (pack.points || []).filter(hasPos).forEach(function (p) {
      var m = L.marker([p.lat, p.lon], { keyboard: true, title: p.title,
        icon: L.divIcon({ className: "smp-marker", iconSize: null,
                          html: '<span class="smp-marker-in">' + app.icon("pin", { hidden: true }) + '<span>' + label(p.title) + "</span></span>" }) });
      m.on("click", function () { app.state.point = p.uid; app.show("point"); });
      m.addTo(map); bounds.extend([p.lat, p.lon]);
    });
    if (hasPos(here)) {
      var pin = L.marker([here.lat, here.lon], { draggable: true, keyboard: true, title: "Where the sample is taken: drag to move",
        icon: L.divIcon({ className: "smp-pin", iconSize: null, html: '<span class="smp-pin-in" aria-hidden="true"></span>' }) });
      pin.on("dragend", function () {
        var ll = pin.getLatLng();
        app.state.pin = { lat: ll.lat, lon: ll.lng };
        app.snapArea(); app.render();
      });
      pin.addTo(map); bounds.extend([here.lat, here.lon]);
    }
    addBasemap(app, map, L);
    if (app.state.view) { map.setView(app.state.view.center, app.state.view.zoom); }
    else if (bounds.isValid()) { map.fitBounds(bounds.pad(0.2), { maxZoom: 18 }); }
    else { map.setView([20, 0], 2); }
    return { view: function () { var c = map.getCenter(); return { center: [c.lat, c.lng], zoom: map.getZoom() }; },
             remove: function () { map.remove(); } };
  }
})(typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : globalThis));
