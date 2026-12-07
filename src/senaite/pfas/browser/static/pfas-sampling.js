/* pfas-sampling.js -- the phone page @@pfas-sampling (templates/sampling.pt).
 *
 * A field sampler records the chain of custody here, with signal or none.
 * The parts that hold the rules run under Node (tests/js/sampling_*_test.js)
 * and in the service worker as well as on the page:
 *   PFAS.sampling.util     dates with the phone's offset, ids, escaping
 *   PFAS.sampling.net      one request and what its answer means
 *   PFAS.sampling.store    the phone's IndexedDB, mirrored in memory
 *   PFAS.sampling.trips    a trip and the items saved on it
 *   PFAS.sampling.rules    what a sample card asks and what the EDD needs
 *   PFAS.sampling.screens  each screen drawn as markup from a plain model
 *   PFAS.sampling.queue    sending the saved items, one at a time
 *   PFAS.sampling.scan     reading a planned bottle's label
 *   PFAS.sampling.App      the page itself, started when #smp-app is present
 * Every request carries X-PFAS-Field: 1. The phone shows words, never an
 * EDD code. Plain ES5 with Promises, as every page script here. */
(function (g) {
  "use strict";
  var P = g.PFAS = g.PFAS || {};
  var S = P.sampling = P.sampling || {};

  /* ── util ─────────────────────────────────────────────────────────── */
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function pad(n, w) { var s = String(Math.abs(n)); while (s.length < (w || 2)) { s = "0" + s; } return s; }
  /* the phone's own time with its offset, as the server reads collection
     times: never converted to UTC, never corrected */
  function offsetMin(d) { return -d.getTimezoneOffset(); }
  function localIso(d) {
    var off = offsetMin(d);
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + "T" +
      pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds()) +
      (off < 0 ? "-" : "+") + pad(Math.floor(Math.abs(off) / 60)) + ":" + pad(Math.abs(off) % 60);
  }
  function ymd(d) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
  function hhmm(d) { return pad(d.getHours()) + ":" + pad(d.getMinutes()); }
  /* "10:42" of an ISO time the phone wrote: its own clock, read back as written */
  function isoTime(iso) { var m = /T(\d\d:\d\d)/.exec(iso || ""); return m ? m[1] : ""; }
  function isoDate(iso) { return String(iso || "").slice(0, 10); }
  function uuid4(rand) {
    var b = [], i, h = "";
    if (rand) { b = rand(); }
    else if (g.crypto && g.crypto.getRandomValues) { b = Array.prototype.slice.call(g.crypto.getRandomValues(new Uint8Array(16))); }
    else { for (i = 0; i < 16; i++) { b.push(Math.floor(Math.random() * 256)); } }
    b[6] = (b[6] & 0x0f) | 0x40; b[8] = (b[8] & 0x3f) | 0x80;
    for (i = 0; i < 16; i++) { h += (b[i] < 16 ? "0" : "") + b[i].toString(16); if (i === 3 || i === 5 || i === 7 || i === 9) { h += "-"; } }
    return h;
  }
  function clone(o) { return o == null ? o : JSON.parse(JSON.stringify(o)); }
  function byId(list, key, value) {
    for (var i = 0; list && i < list.length; i++) { if (list[i] && list[i][key] === value) { return list[i]; } }
    return null;
  }
  /* "1 sample", "2 samples": a count with its noun in the right number */
  function plural(n, one, many) { return n + " " + (n === 1 ? one : (many || one + "s")); }
  S.util = { plural: plural, esc: esc, pad: pad, offsetMin: offsetMin, localIso: localIso, ymd: ymd, hhmm: hhmm,
             isoTime: isoTime, isoDate: isoDate, uuid4: uuid4, clone: clone, byId: byId };

  /* ── net: one request, and what its answer means ─────────────────────
     The wall answers a signed-out phone with a redirect to the sign-in page;
     the scripts tell that from a refusal by the body, never by the status:
     a redirect, a 401 or any answer that is not JSON means "Sign in to send"
     and keeps what was being sent; a JSON body with ok false is a refusal,
     final, never resent on its own; no answer at all is no signal. */
  var HEADER = "X-PFAS-Field";
  function request(fetchFn, url, body) {
    var opts = { method: body === undefined ? "GET" : "POST", credentials: "same-origin",
                 headers: { "Accept": "application/json" } };
    opts.headers[HEADER] = "1";
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    var resp;
    try { resp = fetchFn(url, opts); } catch (e) { return Promise.resolve({ kind: "offline" }); }
    return Promise.resolve(resp).then(function (r) {
      var type = (r.headers && r.headers.get ? r.headers.get("Content-Type") : "") || "";
      if (r.redirected || r.status === 401 || type.indexOf("application/json") < 0) { return { kind: "signin", status: r.status }; }
      return r.json().then(function (data) {
        /* a server error is no answer: kept, sent again later */
        if (r.status >= 500) { return { kind: "error", status: r.status, body: data }; }
        if (data && data.ok === false) { return { kind: "refused", status: r.status, body: data, message: data.message || "" }; }
        return { kind: "ok", status: r.status, body: data };
      }, function () { return { kind: "signin", status: r.status }; });
    }, function () { return { kind: "offline" }; });
  }
  S.net = { HEADER: HEADER, request: request };

  /* ── store: IndexedDB pfas-sampling, version 1 ───────────────────────
     meta (device, last), packs (by project uid), trips (by trip_id) and
     items (by item_id, index by_trip_seq). Everything is mirrored in memory
     and read from there; a write goes to memory first, then to the phone in
     one transaction. If the phone's store cannot be opened or refuses a
     write, nothing is dropped: the item stays in memory, `lost` is set and
     the page says to keep it open until everything is sent. */
  var DB = "pfas-sampling", DB_VERSION = 1, STORES = ["meta", "packs", "trips", "items"];
  var KEY_PATH = { trips: "trip_id", items: "item_id" };
  function Store(db) {
    this.db = db || null; this.lost = !db; this.mem = { meta: {}, packs: {}, trips: {}, items: {} };
    this.onLost = null;
  }
  Store.prototype.get = function (name, key) { return clone(this.mem[name][key]); };
  Store.prototype.all = function (name) {
    var m = this.mem[name], out = [];
    for (var k in m) { if (Object.prototype.hasOwnProperty.call(m, k)) { out.push(clone(m[k])); } }
    return out;
  };
  Store.prototype.markLost = function () {
    var was = this.lost; this.lost = true;
    if (!was && this.onLost) { this.onLost(); }
  };
  /* writes: [{store, key, value}], value null deletes; one transaction */
  Store.prototype.write = function (writes) {
    var self = this, names = [], i, w;
    for (i = 0; i < writes.length; i++) {
      w = writes[i];
      if (w.value === null) { delete this.mem[w.store][w.key]; } else { this.mem[w.store][w.key] = clone(w.value); }
      if (names.indexOf(w.store) < 0) { names.push(w.store); }
    }
    if (!this.db) { return Promise.resolve(false); }
    return new Promise(function (resolve) {
      var tx;
      try {
        tx = self.db.transaction(names, "readwrite");
        for (var j = 0; j < writes.length; j++) {
          var x = writes[j], os = tx.objectStore(x.store);
          if (x.value === null) { os["delete"](x.key); }
          else if (KEY_PATH[x.store]) { os.put(clone(x.value)); }
          else { os.put(clone(x.value), x.key); }
        }
      } catch (e) { self.markLost(); resolve(false); return; }
      tx.oncomplete = function () { resolve(true); };
      tx.onerror = tx.onabort = function () { self.markLost(); resolve(false); };
    });
  };
  /* The trip row as the phone's storage holds it now, which another open tab
     may have counted on: its seq and field numbers are taken from the larger,
     so two tabs never hand out one seq or one F-number twice. Resolves to the
     row (memory's, when the storage cannot be read). */
  Store.prototype.counters = function (tripId) {
    var self = this, mem = this.mem.trips[tripId];
    if (!this.db || !mem) { return Promise.resolve(clone(mem)); }
    return new Promise(function (resolve) {
      var req;
      try { req = self.db.transaction(["trips"], "readonly").objectStore("trips").get(tripId); } catch (e) { resolve(clone(mem)); return; }
      req.onsuccess = function () {
        var row = req.result;
        if (row) {
          mem.next_seq = Math.max(mem.next_seq || 1, row.next_seq || 1);
          mem.next_field_number = Math.max(mem.next_field_number || 1, row.next_field_number || 1);
        }
        resolve(clone(mem));
      };
      req.onerror = function () { resolve(clone(mem)); };
    });
  };
  Store.prototype.put = function (name, value, key) {
    return this.write([{ store: name, key: key === undefined ? value[KEY_PATH[name]] : key, value: value }]);
  };
  Store.prototype.del = function (name, key) { return this.write([{ store: name, key: key, value: null }]); };
  Store.prototype.clear = function (name) {
    var ws = [], k;
    for (k in this.mem[name]) { if (Object.prototype.hasOwnProperty.call(this.mem[name], k)) { ws.push({ store: name, key: k, value: null }); } }
    return ws.length ? this.write(ws) : Promise.resolve(true);
  };
  function loadStore(db, name, mem) {
    return new Promise(function (resolve, reject) {
      var os = db.transaction([name], "readonly").objectStore(name), vals, keys;
      var rv = os.getAll(), rk = os.getAllKeys();
      rv.onsuccess = function () { vals = rv.result; if (keys) { fill(); } };
      rk.onsuccess = function () { keys = rk.result; if (vals) { fill(); } };
      rv.onerror = rk.onerror = function () { reject(new Error("read")); };
      function fill() { for (var i = 0; i < keys.length; i++) { mem[keys[i]] = vals[i]; } resolve(); }
    });
  }
  function openStore(idb) {
    idb = idb === undefined ? g.indexedDB : idb;
    if (!idb) { return Promise.resolve(new Store(null)); }
    return new Promise(function (resolve) {
      var req;
      try { req = idb.open(DB, DB_VERSION); } catch (e) { resolve(new Store(null)); return; }
      req.onupgradeneeded = function () {
        var db = req.result;
        if (!db.objectStoreNames.contains("meta")) { db.createObjectStore("meta"); }
        if (!db.objectStoreNames.contains("packs")) { db.createObjectStore("packs"); }
        if (!db.objectStoreNames.contains("trips")) { db.createObjectStore("trips", { keyPath: "trip_id" }); }
        if (!db.objectStoreNames.contains("items")) {
          db.createObjectStore("items", { keyPath: "item_id" }).createIndex("by_trip_seq", ["trip_id", "seq"]);
        }
      };
      req.onerror = function () { resolve(new Store(null)); };
      req.onsuccess = function () {
        var st = new Store(req.result), n = 0;
        STORES.forEach(function (name) {
          loadStore(req.result, name, st.mem[name]).then(function () { if (++n === STORES.length) { resolve(st); } },
            function () { st.db = null; st.lost = true; resolve(st); });
        });
      };
    });
  }
  S.store = { open: openStore, Store: Store, DB: DB, VERSION: DB_VERSION };

  /* ── trips: a trip and the items saved on it ─────────────────────────
     A trip id and every item id are the phone's own; the server issues the
     CoC number when start_trip reaches it. seq counts up per trip, and the
     item and the trip's next seq are written together. Field numbers count
     per trip on this phone, F-01 upwards. */
  function newTrip(project, user, id) {
    return { trip_id: id, project: project, user: user, coc: null, next_seq: 1, next_field_number: 1, status: "open" };
  }
  function fieldNumber(n) { return "F-" + pad(n, 2); }
  function takeFieldNumber(trip) { var fn = fieldNumber(trip.next_field_number); trip.next_field_number += 1; return fn; }
  /* ctx: device_id, user, now (a Date), uuid(), gps, position */
  function envelope(trip, kind, data, ctx) {
    var now = ctx.now, item = {
      version: 1, item_id: ctx.uuid(), trip_id: trip.trip_id, device_id: ctx.device_id, seq: trip.next_seq,
      kind: kind, saved_at: ctx.saved_at || localIso(now), device_offset_min: offsetMin(now),
      gps: ctx.gps || null, position: ctx.position || null, data: data,
      user: ctx.user, state: "saved", answer: null };
    trip.next_seq += 1;
    return item;
  }
  function addItem(store, trip, kind, data, ctx) {
    return store.counters(trip.trip_id).then(function (fresh) {
      if (fresh) {
        trip.next_seq = Math.max(trip.next_seq, fresh.next_seq);
        trip.next_field_number = Math.max(trip.next_field_number, fresh.next_field_number);
      }
      var item = envelope(trip, kind, data, ctx);
      return store.write([{ store: "trips", key: trip.trip_id, value: trip },
                          { store: "items", key: item.item_id, value: item }]).then(function () { return item; });
    });
  }
  /* what is posted: the envelope, without what only the phone keeps, and
     sent_at, the phone's time as it sends (beside the server's time of
     receipt, a phone clock running slow or fast shows) */
  function wire(item, now) {
    var out = {}, k;
    for (k in item) {
      if (Object.prototype.hasOwnProperty.call(item, k) && k !== "user" && k !== "state" && k !== "answer" && k !== "failures" && k !== "retry_at" && k !== "failing_since") { out[k] = clone(item[k]); }
    }
    if (now) { out.sent_at = localIso(now); }
    return out;
  }
  function itemsOf(store, tripId) {
    return store.all("items").filter(function (i) { return i.trip_id === tripId; })
      .sort(function (a, b) { return a.seq - b.seq; });
  }
  S.trips = { newTrip: newTrip, fieldNumber: fieldNumber, takeFieldNumber: takeFieldNumber,
              envelope: envelope, addItem: addItem, wire: wire, itemsOf: itemsOf };

  /* ── rules: what a card asks, prefills and needs ─────────────────────
     Everything the sampler would otherwise type is prefilled from the
     plan: collection method from the point, else the plan's default;
     treatment from the sample location, else the point; filtered from the
     plan's default. A point with one sample location asks none. */
  var POINT_QC = ["field_blank", "trip_blank", "source_water_blank"];   /* field_contract.POINT_QC_KINDS */
  function pointOf(pack, uid) { return byId(pack && pack.points, "uid", uid); }
  function locations(point) {
    return ((point && point.locations) || []).filter(function (l) { return l.active !== false; });
  }
  function locationOf(point, id) { return byId(locations(point), "id", id); }
  function analysesFor(pack, point) {
    var st = point && point.sample_type && point.sample_type.uid;
    return ((pack && pack.analyses) || []).filter(function (a) { return a.sample_type === st; });
  }
  function prefill(pack, point) {
    var locs = locations(point), loc = locs.length === 1 ? locs[0] : null, d = (pack && pack.defaults) || {};
    return {
      location_id: loc ? loc.id : null,
      collection_method: (point && point.collection_method) || d.collection_method || "",
      treatment: (loc && loc.treatment) || (point && point.treatment) || "",
      filtered: d.filtered || "",
      field_qc: "normal", bottles: bottles(pack, point).count, note: ""
    };
  }
  /* choosing a sample location sets the treatment its plan gives it */
  function pickLocation(card, point, id) {
    var loc = locationOf(point, id);
    card.location_id = loc ? loc.id : null;
    if (loc && loc.treatment) { card.treatment = loc.treatment; }
    else if (point && point.treatment) { card.treatment = point.treatment; }
    return card;
  }
  function bottles(pack, point) {
    var n = 0, parts = [], titles = [];
    analysesFor(pack, point).forEach(function (a) {
      titles.push(a.title);
      (a.bottles || []).forEach(function (b) {
        n += b.count || 0;
        parts.push((b.container || "") + (b.preservation ? " · " + b.preservation : ""));
      });
    });
    return { count: n || 1, words: parts.join(", "), title: titles.join(", ") };
  }
  /* the field QC kinds the pack offers (the lab's list, words only), and none */
  function qcKinds(pack) {
    var out = [{ kind: "normal", words: "None" }];
    (((pack && pack.words) || {}).field_qc_kinds || []).forEach(function (k) {
      if (k.kind && k.kind !== "normal") { out.push({ kind: k.kind, words: k.words }); }
    });
    return out;
  }
  function wordsOf(list, code, key) {
    var hit = byId(list || [], key || "code", code);
    return hit ? hit.words : "";
  }
  /* an item's data with every later change of it applied */
  function merged(item, items) {
    var data = clone(item.data);
    (items || []).forEach(function (c) {
      if (c.kind === "change" && c.data.target_item_id === item.item_id && c.seq > item.seq) {
        for (var k in c.data.fields) { if (Object.prototype.hasOwnProperty.call(c.data.fields, k)) { data[k] = c.data.fields[k]; } }
      }
    });
    return data;
  }
  /* the sample a duplicate duplicates: the last ordinary sample saved at
     the same point on this trip */
  function parentSample(items, pointUid) {
    var best = null;
    (items || []).forEach(function (i) {
      if (i.kind !== "sample" || i.state === "attention") { return; }
      var d = merged(i, items);
      if (d.point === pointUid && d.field_qc === "normal" && (!best || i.seq > best.seq)) { best = i; }
    });
    return best;
  }
  /* "What the EDD needs": one line per fact, complete or missing */
  function needs(card, point, pack, items) {
    var out = [], locs = locations(point);
    function add(key, t, ok) { out.push({ key: key, t: t, ok: !!ok }); }
    add("lab", "Lab sample", card.planned || (card.created && (card.created.lab_id || card.created.field_number)));
    add("point", "Point " + (point ? point.title : ""), !!point);
    add("matrix", "Matrix" + (point && point.sample_type ? ": " + point.sample_type.title : ""), point && point.sample_type && point.sample_type.uid);
    add("collection_method", "Collection method", card.collection_method);
    if (locs.length > 1) { add("location_id", "Sample location", locationOf(point, card.location_id)); }
    add("treatment", "Treatment", card.treatment);
    add("filtered", "Filtered", card.filtered);
    add("field_qc", "Field QC", card.field_qc);
    if (card.field_qc === "duplicate") { add("parent", "The sample it duplicates", parentSample(items, point && point.uid)); }
    add("time", "Date and time", card.collected);
    return out;
  }
  function missingText(list, point) {
    var miss = list.filter(function (n) { return !n.ok; })[0];
    if (!miss) { return ""; }
    if (miss.key === "lab") { return "Create the lab sample, or scan the bottle label, to save"; }
    if (miss.key === "parent") { return "Save the sample at " + (point ? point.title : "this point") + " first: its duplicate names it"; }
    if (miss.key === "matrix") { return "This point has no matrix in the plan. Ask the lab"; }
    return "Choose the " + miss.t.toLowerCase() + " to save";
  }
  /* the sample item's data (I3 "sample"), from a card */
  function sampleData(card, point, items, complete) {
    var parent = card.field_qc === "duplicate" ? parentSample(items, point.uid) : null;
    var d = {
      complete: !!complete, point: point.uid, location_id: card.location_id || null,
      field_qc: card.field_qc || "normal", field_qc_of_item: parent ? parent.item_id : null,
      qc_sources: card.field_qc === "equipment_blank" ? [point.uid] : [],
      collection_method: card.collection_method, treatment: card.treatment, filtered: card.filtered,
      bottles: card.bottles, planned_uid: card.planned ? card.planned.uid : null,
      field_number: card.created && card.created.field_number ? card.created.field_number : null,
      note: card.note || "", area: card.area || null
    };
    /* the area goes with a sample's first save; a change never carries it
       (the lab corrects an area, the phone does not) */
    if (card.editing || (card.created && card.created.item_id)) { delete d.area; }
    return d;
  }
  function qcNote(kind, point) {
    if (kind === "duplicate") { return "A duplicate keeps the point " + point.title + "."; }
    if (kind === "equipment_blank") { return "Saved under point QC, with " + point.title + " named in the comment."; }
    if (POINT_QC.indexOf(kind) >= 0) { return "Saved under point QC."; }
    return "";
  }
  /* the keys whose values differ, for a change item */
  function diff(before, after) {
    var out = {}, k, n = 0;
    for (k in after) {
      if (Object.prototype.hasOwnProperty.call(after, k) && JSON.stringify(after[k]) !== JSON.stringify(before[k])) { out[k] = after[k]; n++; }
    }
    return n ? out : null;
  }
  /* field QC due, from the plan's frequency and the pack's counts, counted
     on with what this trip saved; a prompt, never a block */
  var EVERY = { per_10: 10, per_20: 20 };
  /* the laboratory's day (YYYY-MM-DD) of an instant: the pack names the
     lab's zone, and a day counts there, not on the phone's own clock or the
     day the pack was fetched */
  function labDay(zone, date) {
    try {
      if (zone && typeof Intl !== "undefined" && Intl.DateTimeFormat) {
        return new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(date);
      }
    } catch (e) { /* an unknown zone: the phone's own day */ }
    return ymd(date);
  }
  function qcDue(pack, items, today) {
    var out = [];
    ((pack && pack.field_qc) || []).forEach(function (q) {
      var since = q.since_last || 0, day = q.today || 0, trip = q.trip || 0, every;
      (items || []).forEach(function (i) {
        if (i.kind !== "sample" || i.state === "attention") { return; }
        var d = merged(i, items);
        if (d.field_qc === q.kind) {
          since = 0; trip += 1; if (labDay(pack && pack.lab_zone, new Date(i.saved_at)) === today) { day += 1; }
        } else if (d.field_qc === "normal") { since += 1; }
      });
      every = q.frequency === "custom" ? q.n : EVERY[q.frequency];
      if (q.frequency === "per_day" && day === 0) { out.push({ kind: q.kind, words: q.words + " due: first sample today" }); }
      else if (q.frequency === "per_trip" && trip === 0) { out.push({ kind: q.kind, words: q.words + " due: one on this trip" }); }
      else if (every && since >= every) { out.push({ kind: q.kind, words: q.words + " due: " + S.util.plural(since, "sample") + " since the last" }); }
    });
    return out;
  }
  /* a reading as the measurements item sends it. "Below range" is a
     reading with no number: state below_range, value null, with the lower
     range it was below. A measurement with no lower range has no Below range. */
  var NUMBER = /^-?\d+(\.\d+)?$/;
  function lowerRange(m) {
    var v = m ? m.lower_range : null;
    if (v === null || v === undefined || v === "") { return null; }
    return isFinite(Number(v)) ? v : null;
  }
  function reading(m, entry) {
    var r = { parameter: m.parameter, value: null, unit: m.unit, state: "read" };
    if (entry.state === "not_measured") { r.state = "not_measured"; }
    else if (entry.state === "below_range") { r.state = "below_range"; r.below_range = true; r.lower_range = lowerRange(m); }
    else { r.value = entry.value; }
    return r;
  }
  function entryDone(m, entry) {
    if (!entry) { return false; }
    if (entry.state === "not_measured") { return true; }
    if (entry.state === "below_range") { return lowerRange(m) !== null; }
    return NUMBER.test(entry.value || "");
  }
  S.rules = { POINT_QC: POINT_QC, pointOf: pointOf, locations: locations, locationOf: locationOf, prefill: prefill,
              pickLocation: pickLocation, bottles: bottles, qcKinds: qcKinds, wordsOf: wordsOf, merged: merged,
              parentSample: parentSample, needs: needs, missingText: missingText, sampleData: sampleData,
              qcNote: qcNote, diff: diff, qcDue: qcDue, reading: reading, entryDone: entryDone, NUMBER: NUMBER, lowerRange: lowerRange,
              analysesFor: analysesFor, labDay: labDay };

  /* ── queue: sending the saved items ──────────────────────────────────
     One item at a time, in the order saved (trip, then seq), only under
     the user who saved it, and only one send in flight. A run stops at the
     first "Sign in to send" or when there is no signal, and keeps every
     item. A refusal or a conflict is final: "Needs attention", never resent
     on its own. An end_trip answered "waiting" is sent again once more of
     its trip has gone, never in a loop. An item found "sending" when the
     page opens (the answer was lost) is sent again with the same item id;
     the server answers it from what it stored. */
  /* a server error (a 5xx, a timeout) is no answer and never a refusal: the item stays
     saved and is tried again after a pause that grows to a cap; any success ends the
     pause, and "Send again" ends it at once */
  var BACKOFF_FIRST_MS = 30 * 1000, BACKOFF_CAP_MS = 15 * 60 * 1000;
  /* an item the lab has failed on this long has no way in: the sampler may end the trip and
     keep it on the phone (the lab then lists it as still to come) */
  var STUCK_MS = 60 * 60 * 1000;
  function stuckItems(items, nowMs) {
    return items.filter(function (i) {
      return i.state === "saved" && i.failing_since && nowMs - i.failing_since >= STUCK_MS && i.kind !== "end_trip";
    });
  }
  /* End trip data that keeps the unsent items on the phone: what the lab has goes in item_ids,
     the rest are named (id, kind, seq only) so the lab lists them as still to come */
  function keepSplit(items) {
    var mine = items.filter(function (i) { return i.kind !== "end_trip" && i.state !== "attention"; });
    return { item_ids: mine.filter(function (i) { return i.state === "sent"; }).map(function (i) { return i.item_id; }),
             still_to_come: mine.filter(function (i) { return i.state !== "sent"; })
               .map(function (i) { return { item_id: i.item_id, kind: i.kind, seq: i.seq }; }) };
  }
  function backoff(n) { return Math.min(BACKOFF_CAP_MS, BACKOFF_FIRST_MS * Math.pow(2, Math.max(0, n - 1))); }
  /* the ids an item depends on being at the lab first */
  function dependsOn(i) {
    var d = i.data || {}, out = [];
    ["target_item_id", "sample_item_id", "field_qc_of_item", "point"].forEach(function (k) { if (d[k]) { out.push(d[k]); } });
    return out.concat(d.qc_sources || []);
  }
  var ANSWERS = ["done", "refused", "conflict", "waiting"];   /* field_contract.ANSWER_STATUSES */
  function Queue(opts) {
    this.o = opts; this.store = opts.store; this.running = null; this.again = false;
    this.listeners = []; this.skip = {};
    this.timer = opts.setTimeout || function (f, ms) { return setTimeout(f, ms); };
  }
  Queue.prototype.url = function () { return this.o.base + "/@@pfas-sampling-sync"; };
  /* on open: an item left "sending" is unanswered, so it is sent again */
  Queue.prototype.recover = function () {
    var ws = this.store.all("items").filter(function (i) { return i.state === "sending"; }).map(function (i) {
      i.state = "saved"; return { store: "items", key: i.item_id, value: i };
    });
    return ws.length ? this.store.write(ws) : Promise.resolve(true);
  };
  Queue.prototype.waitingFor = function (user) {
    var all = this.store.all("items"), first = {}, self = this;
    all.forEach(function (i) { if (!first[i.trip_id] || i.saved_at < first[i.trip_id]) { first[i.trip_id] = i.saved_at; } });
    /* a trip whose start the lab refused sends nothing more until it is started again */
    var held = {};
    all.forEach(function (i) { if (i.kind === "start_trip" && i.state === "attention") { held[i.trip_id] = true; } });
    var now = this.nowMs(), unsent = {};
    all.forEach(function (i) { if (i.state === "saved" || i.state === "sending") { unsent[i.item_id] = true; } });
    return all.filter(function (i) {
      if (i.user !== user || i.state !== "saved" || self.skip[i.item_id] || held[i.trip_id]) { return false; }
      if (i.retry_at && i.retry_at > now) { return false; }                      /* backing off */
      return !dependsOn(i).some(function (id) { return id !== i.item_id && unsent[id]; });   /* its parent is not yet at the lab */
    })
      .sort(function (a, b) {
        if (a.trip_id !== b.trip_id) { return first[a.trip_id] < first[b.trip_id] ? -1 : 1; }
        return a.seq - b.seq;
      });
  };
  /* "Start again": the refused start goes once more, under the same ids, and the held items follow it */
  Queue.prototype.restart = function (tripId) {
    var self = this, ws = [];
    this.store.all("items").forEach(function (i) {
      if (i.trip_id === tripId && i.kind === "start_trip" && i.state === "attention") { i.state = "saved"; i.answer = null; i.failures = 0; ws.push({ store: "items", key: i.item_id, value: i }); }
    });
    return (ws.length ? this.store.write(ws) : Promise.resolve(true)).then(function () { return self.run(); });
  };
  /* on the page: when items are waiting out a pause, run again as the first one is due */
  Queue.prototype.retrySoon = function () {
    var self = this, user = this.o.user(), now = this.nowMs();
    if (!this.o.autoRetry || !user || this.retryTimer) { return; }
    /* a pause that a success elsewhere ended (retry_at 0) is tried again at once */
    var due = this.backingOff(user).map(function (i) { return i.retry_at || now; });
    if (!due.length) { return; }
    var wait = Math.max(1000, Math.min.apply(null, due) - now);
    this.retryTimer = this.timer(function () { self.retryTimer = null; self.run(); }, wait);
  };
  Queue.prototype.nowMs = function () { return this.o.now ? this.o.now().getTime() : Date.now(); };
  /* items the lab has not taken because it failed, waiting for their next try */
  Queue.prototype.backingOff = function (user) {
    return this.store.all("items").filter(function (i) { return i.user === user && i.state === "saved" && (i.failures > 0 || i.failing_since); });
  };
  /* any success ends every pause: the lab is answering */
  Queue.prototype.resetBackoff = function () {
    var ws = [];
    this.store.all("items").forEach(function (i) {
      if (i.failures || i.retry_at) { i.failures = 0; i.retry_at = 0; ws.push({ store: "items", key: i.item_id, value: i }); }
    });
    return ws.length ? this.store.write(ws) : Promise.resolve(true);
  };
  /* "Send again": try every waiting item now */
  Queue.prototype.sendAgain = function () {
    var self = this;
    return this.resetBackoff().then(function () { return self.run(); });
  };
  Queue.prototype.on = function (fn) { this.listeners.push(fn); };
  Queue.prototype.emit = function (item, status) {
    this.listeners.slice().forEach(function (fn) { fn(item, status); });
    if (this.o.onChange) { this.o.onChange(item, status); }
  };
  /* the answer to one item: when it comes, or null when the run stops
     without it or the time runs out */
  Queue.prototype.answerFor = function (itemId, ms) {
    var self = this;
    return new Promise(function (resolve) {
      var done = false;
      function fin(v) { if (done) { return; } done = true; var i = self.listeners.indexOf(fn); if (i >= 0) { self.listeners.splice(i, 1); } resolve(v); }
      function fn(item, status) {
        if (item && item.item_id === itemId && item.answer && item.state !== "saved") { fin(item.answer); }
        else if (!item && status !== "idle") { fin(null); }
      }
      self.listeners.push(fn);
      self.timer(function () { fin(null); }, ms);
    });
  };
  Queue.prototype.run = function () {
    var self = this;
    if (this.running) { this.again = true; return this.running; }
    /* a trigger (open, signal, Send now) sends a waiting End trip once more */
    if (!this.rerun) { this.skip = {}; }
    this.again = false;
    this.running = this.loop().then(function (status) {
      self.running = null;
      self.emit(null, status);
      self.retrySoon();
      if (self.again && status === "idle") { self.rerun = true; return self.run().then(function (s) { self.rerun = false; return s; }); }
      return status;
    }, function (e) { self.running = null; throw e; });
    return this.running;
  };
  Queue.prototype.mark = function (item, state, answer) {
    item.state = state;
    if (answer !== undefined) { item.answer = answer; }
    return this.store.put("items", item);
  };
  Queue.prototype.loop = function () {
    var self = this, user = this.o.user();
    if (!user) { return Promise.resolve("signin"); }
    var next = this.waitingFor(user)[0];
    if (!next) { return Promise.resolve("idle"); }
    this.mark(next, "sending");
    return request(this.o.fetch, this.url(), wire(next, this.o.now ? this.o.now() : new Date())).then(function (r) {
      var st = r.kind === "ok" && r.body ? r.body.status : null;
      if (r.kind === "offline" || r.kind === "signin" || r.kind === "error" || (r.kind === "ok" && ANSWERS.indexOf(st) < 0)) {
        /* no answer the contract knows: nothing is final, the item waits. After a server error it
           waits a growing pause (to a cap) and the rest of the queue goes on; only a refusal the
           lab itself gives is final */
        if (r.kind === "error") {
          next.failures = (next.failures || 0) + 1;
          if (!next.failing_since) { next.failing_since = self.nowMs(); }
          self.skip[next.item_id] = true;      /* once per run, whatever the pause: a run never loops on one item */
          next.retry_at = self.nowMs() + (self.o.backoff || backoff)(next.failures);
          return self.mark(next, "saved").then(function () { return self.loop(); });
        }
        return self.mark(next, "saved").then(function () { return r.kind === "ok" ? "error" : r.kind; });
      }
      if (r.kind === "refused") {
        return self.mark(next, "attention", { item_id: next.item_id, status: "refused", message: r.message || "Refused by the lab.", result: {} })
          .then(function () { self.emit(next); return self.loop(); });
      }
      return self.answered(next, r.body).then(function () { return self.loop(); });
    });
  };
  Queue.prototype.answered = function (item, ans) {
    var self = this, status = ans && ans.status;
    if (status === "waiting") {
      this.skip[item.item_id] = true;
      return this.mark(item, "saved", ans).then(function () { self.emit(item); });
    }
    if (status !== "done") {
      return this.mark(item, "attention", ans).then(function () { self.emit(item); });
    }
    /* more of this trip has gone: an end_trip that was waiting may go again */
    var all = this.store.all("items");
    all.forEach(function (i) { if (i.trip_id === item.trip_id && i.kind === "end_trip" && self.skip[i.item_id]) { delete self.skip[i.item_id]; } });
    item.failing_since = 0;
    return this.mark(item, "sent", ans).then(function () { return self.resetBackoff(); })
      .then(function () { return self.effects(item, ans); }).then(function () { self.emit(item); });
  };
  /* what a done answer changes on the phone */
  Queue.prototype.effects = function (item, ans) {
    var trip = this.store.get("trips", item.trip_id), res = ans.result || {}, store = this.store;
    if (!trip) { return Promise.resolve(); }
    if (res.coc) { trip.coc = res.coc; }
    if (item.kind !== "end_trip") { return store.put("trips", trip); }
    /* End trip, every item in: the trip's items and its pack go; the trip
       row stays, so a trip the lab returns keeps its numbering */
    trip.status = "submitted";
    var ws = [{ store: "trips", key: trip.trip_id, value: trip }];
    /* only what the lab has confirmed goes: the items the End trip listed (all
       sent) and the End trip itself. A refused item, one saved after the End
       tap, one another tab saved: each stays, with its data, on the phone. */
    var listed = {};
    ((item.data && item.data.item_ids) || []).forEach(function (id) { listed[id] = true; });
    listed[item.item_id] = true;
    store.all("items").forEach(function (i) {
      if (i.trip_id === trip.trip_id && listed[i.item_id] && (i.state === "sent" || i.item_id === item.item_id)) {
        ws.push({ store: "items", key: i.item_id, value: null });
      }
    });
    var others = store.all("trips").some(function (t) { return t.trip_id !== trip.trip_id && t.project === trip.project && t.status === "open"; });
    if (!others) { ws.push({ store: "packs", key: trip.project, value: null }); }
    return store.write(ws);
  };
  S.queue = { create: function (opts) { return new Queue(opts); }, Queue: Queue, STUCK_MS: STUCK_MS, stuckItems: stuckItems, keepSplit: keepSplit };

  if (typeof module !== "undefined" && module.exports) { module.exports = S; }
})(typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : globalThis));

/* ── screens ─────────────────────────────────────────────────────────────
   Each screen is markup drawn from a plain model; the App wires its
   buttons by data-act. Words only: a choice shows its words from the pack,
   never its EDD code. States are icons from icons.py, their words beside. */
(function (g) {
  "use strict";
  var S = g.PFAS.sampling, U = S.util, R = S.rules, esc = U.esc;

  function attrs(extra) {
    var out = "", k;
    for (k in (extra || {})) { if (Object.prototype.hasOwnProperty.call(extra, k) && extra[k] != null) { out += " " + k + '="' + esc(extra[k]) + '"'; } }
    return out;
  }
  /* a button: words escaped; html, when given, is the markup inside it */
  function btn(act, words, cls, extra, html) {
    return '<button type="button" class="btn ' + (cls || "btn-secondary") + '" data-act="' + act + '"' + attrs(extra) + ">" +
      (html || esc(words)) + "</button>";
  }
  function bar(title, sub, right) {
    return '<div class="smp-bar" role="banner"><span class="smp-bar-text"><span class="smp-bar-title">' + esc(title) + "</span>" +
      (sub ? '<span class="smp-bar-sub">' + esc(sub) + "</span>" : "") + "</span>" + (right || "") + "</div>";
  }
  function notice(kind, words, act) {
    return '<div class="smp-notice is-' + kind + '" role="status"><span>' + esc(words) + "</span>" + (act || "") + "</div>";
  }
  function notices(list) { return (list || []).map(function (n) { return notice(n.kind, n.words, n.act); }).join(""); }
  function page(head, body, foot) {
    return head + '<main class="smp-body">' + body + "</main>" + (foot ? '<div class="smp-foot">' + foot + "</div>" : "");
  }
  /* the signal chip in the bar; on the trip's screens it opens the queue */
  function signal(m, act) {
    var words = m.net === "signin" ? "Sign in to send" : m.online ? "Signal" : "No signal";
    if (m.waiting) { words += " · " + m.waiting + " to send"; }
    return act ? '<button type="button" class="smp-pill" data-act="' + act + '">' + esc(words) + "</button>"
               : '<span class="smp-pill">' + esc(words) + "</span>";
  }
  /* a one-tap group: the shared segmented control, each choice its words */
  function group(name, label, options, value, note) {
    var h = '<div class="smp-group"><span class="smp-lbl" id="smp-g-' + name + '">' + esc(label) + "</span>" +
      '<div class="pfas-seg smp-seg" role="group" aria-labelledby="smp-g-' + name + '">';
    options.forEach(function (o) {
      h += '<button type="button" class="pfas-seg-item" data-act="pick" data-group="' + name + '" data-value="' + esc(o.value) +
        '" aria-pressed="' + (o.value === value ? "true" : "false") + '">' + esc(o.words) + "</button>";
    });
    return h + "</div>" + (note ? '<span class="smp-mut">' + esc(note) + "</span>" : "") + "</div>";
  }
  function codes(list) { return (list || []).map(function (w) { return { value: w.code, words: w.words }; }); }

  /* board 2: signed in as, the project remembered, today, the plan's
     summary, works without signal, Start sampling, the full portal */
  function start(m) {
    var b = notices(m.notices);
    (m.returned || []).forEach(function (r) {
      b += '<div class="smp-card is-warn"><span class="smp-lbl">' + m.icon("field-returned", { hidden: true }) +
        "Returned by the lab</span><b>" + esc(r.coc || "") + "</b><span>" + esc(r.reason || "") + "</span>" +
        (r.here ? btn("resume", "Change this trip", "btn-primary smp-wide", { "data-trip": r.trip_id })
                : '<span class="smp-mut">This trip was started on another phone.</span>') + "</div>";
    });
    if (m.choosing) {
      b += '<div class="smp-card"><span class="smp-lbl">Project</span><div class="smp-list">';
      m.projects.forEach(function (p) {
        b += '<button type="button" class="smp-row" data-act="project" data-uid="' + esc(p.uid) + '" aria-pressed="' +
          (m.project && p.uid === m.project.uid ? "true" : "false") + '"><span class="smp-row-text"><b>' + esc(p.title) + "</b></span></button>";
      });
      b += "</div></div>";
    } else if (m.project) {
      b += '<div class="smp-card"><span class="smp-lbl">Project</span><div class="smp-line"><b class="smp-title">' + esc(m.project.title) + "</b>" +
        (m.projects.length > 1 ? btn("choose", "Change") : "") + "</div>" +
        (m.remembered ? '<span class="smp-mut">Remembered from your last trip.</span>' : "") + "</div>";
      b += '<div class="smp-card"><span class="smp-lbl">Today</span><b class="smp-big">' + esc(m.today) + "</b>" +
        (m.project.summary ? '<span class="smp-mut">' + esc(m.project.summary) + "</span>" : "") + "</div>";
    } else if (!m.notices || !m.notices.length) {
      b += notice("info", "No project has a field plan for you yet. Ask the person who keeps your sampling plan.");
    }
    b += '<div class="smp-card is-info"><span class="smp-mut">Works without signal. Samples stay on the phone and are sent when there is signal.</span></div>';
    b += '<span class="smp-fill"></span>';
    if (m.project && m.canStart) {
      b += m.openTrip ? btn("continue", "Continue the trip", "btn-primary smp-big-btn") : btn("start", "Start sampling", "btn-primary smp-big-btn");
    }
    b += '<a class="btn btn-secondary smp-wide" href="' + esc(m.portal) + '">Open the full portal</a>';
    if (m.signedIn) { b += btn("signout", "Sign out", "btn-secondary smp-wide"); }
    return page(bar("Field sampling", m.who ? "Signed in as " + m.who : ""), b);
  }

  /* where the phone asks for the location: said before the browser asks */
  function locate(m) {
    var b = '<div class="smp-card"><span class="smp-lbl">Location</span><b class="smp-title">Where each sample was taken</b>' +
      '<span>The phone\'s position is kept with each sample and each attempt, for the lab and your organisation. ' +
      "It is not shown on the tracker or the certificate, and no other site learns it.</span></div>" +
      '<span class="smp-fill"></span>' + btn("locate-yes", "Use the phone's location", "btn-primary smp-big-btn") +
      btn("locate-no", "Not now", "btn-secondary smp-wide");
    return page(bar("Field sampling", m.project ? m.project.title : ""), b);
  }

  /* board 3, phase 1: find a point by name; what each point has had today */
  function points(m) {
    var b = notices(m.notices);
    m.due.forEach(function (d) { b += notice("info", d.words); });
    b += '<label class="smp-lbl" for="smp-find">Find a point</label>' +
      '<input id="smp-find" class="smp-search" type="search" autocomplete="off" placeholder="Point name" data-input="find" value="' + esc(m.find || "") + '" />' +
      '<div class="smp-list">';
    m.points.forEach(function (p) {
      b += '<button type="button" class="smp-row" data-act="point" data-uid="' + esc(p.uid) + '" data-name="' + esc(p.title.toLowerCase()) + '"' +
        (p.hidden ? " hidden" : "") + '><span class="smp-row-text"><b>' + esc(p.title) + '</b><span class="smp-mut">' + esc(p.sub) + "</span></span>" +
        (p.done ? '<span class="smp-row-end">' + m.icon("pass", { hidden: true }) + esc(p.done) + "</span>" : "") + "</button>";
    });
    b += "</div>";
    if (!m.points.length) { b += notice("warn", "This project's plan lists no sample points."); }
    return page(bar(m.project ? m.project.title : "Field sampling", m.coc ? "Trip " + m.coc : "Trip started on this phone", signal(m, "queue")), b,
      btn("queue", "Today's queue", "btn-secondary smp-wide"));
  }

  /* a point: what to do there */
  function point(m) {
    var p = m.point, b = notices(m.notices);
    m.due.forEach(function (d) { b += notice("info", d.words); });
    b += '<div class="smp-card"><span class="smp-lbl">Sample point</span><b class="smp-title">' + esc(p.title) + "</b>" +
      '<span class="smp-mut">' + esc(m.sub) + "</span>" +
      (p.needs_registration ? '<span class="smp-mut">' + m.icon("note", { hidden: true }) + "Needs registration before its results reach the EDD.</span>" : "") +
      (m.done.length ? '<span class="smp-mut">Today: ' + esc(m.done.join(" · ")) + "</span>" : "") + "</div>";
    b += '<span class="smp-fill"></span>';
    if (m.measurements) { b += btn("measure", "Field measurements", "btn-secondary smp-big-btn"); }
    b += btn("sample", "Take a sample", "btn-primary smp-big-btn") + btn("attempt", "No sample taken", "btn-secondary smp-wide") +
      btn("points", "Another point", "btn-secondary smp-wide");
    return page(bar(p.title, m.sub, signal(m, "queue")), b);
  }

  /* board 4: the sample card */
  function sample(m) {
    var p = m.point, c = m.card, b = notices(m.notices), lab = "";
    m.due.forEach(function (d) { b += notice("info", d.words); });
    /* the lab sample: scanned, created online (its lab ID), or a field number */
    if (c.planned) {
      lab = '<b class="smp-labid">' + esc(c.planned.lab_id) + '</b><span class="smp-mut">scanned · planned for ' + esc(p.title) + "</span>" +
        btn("scan", "Scan again", "btn-secondary smp-wide");
    } else if (c.created && c.created.lab_id) {
      lab = '<b class="smp-labid">' + esc(c.created.lab_id) + '</b><span class="smp-write">Write this on the bottle</span>' +
        '<span class="smp-mut">New lab sample, created now for ' + esc(p.title) + ".</span>";
    } else if (c.created && c.created.field_number) {
      lab = '<b class="smp-labid">' + esc(c.created.field_number) + '</b><span class="smp-write">Write this on the bottle</span>' +
        '<span class="smp-mut">Field number. Lab ID given when sent.</span>';
    } else if (c.creating) {
      lab = '<span class="smp-mut">Creating the lab sample.</span>';
    } else {
      if (m.canScan) {
        lab += '<span class="smp-mut">The lab prepared this trip\'s bottles with printed labels. Scan the bottle you are filling.</span>' +
          btn("scan", "Scan bottle label", "btn-primary smp-big-btn");
      }
      lab += btn("create", "No label: create lab sample", m.canScan ? "btn-secondary smp-wide" : "btn-primary smp-big-btn");
    }
    if (c.refusal) { lab += '<div class="smp-refusal" role="alert">' + esc(c.refusal) + "</div>"; }
    if (m.scanBox) { lab += m.scanBox; }
    b += '<div class="smp-card"><span class="smp-lbl">Lab sample</span>' + lab + "</div>";
    var locs = R.locations(p);
    if (locs.length > 1) {
      b += group("location_id", "Sample location", locs.map(function (l) { return { value: l.id, words: l.label }; }), c.location_id,
        p.title + " has " + U.plural(locs.length, "sample location") + ", so the EDD needs one.");
    }
    b += group("collection_method", "Collection method", codes(m.words.collection_methods), c.collection_method);
    b += group("treatment", "Treatment", codes(m.words.treatments), c.treatment);
    b += group("filtered", "Filtered", codes(m.words.filtered), c.filtered);
    b += group("field_qc", "Field QC", R.qcKinds(m.pack).map(function (k) { return { value: k.kind, words: k.words }; }), c.field_qc, R.qcNote(c.field_qc, p));
    var bt = m.bottles;
    b += '<div class="smp-group"><span class="smp-lbl">Bottles</span><div class="smp-card smp-line">' +
      '<span class="smp-row-text"><b>' + esc(c.bottles) + (bt.words ? " × " + esc(bt.words) : "") + "</b>" +
      (bt.title ? '<span class="smp-mut">' + esc(bt.title) + "</span>" : "") + "</span>" +
      '<span class="pfas-num smp-num"><button type="button" class="pfas-num-btn is-dec" data-act="bottles-dec" aria-label="One bottle fewer"' +
      (c.bottles <= 1 ? " disabled" : "") + ">−</button>" +
      '<output class="pfas-num-in" aria-live="polite">' + esc(c.bottles) + "</output>" +
      '<button type="button" class="pfas-num-btn is-inc" data-act="bottles-inc" aria-label="One bottle more">+</button></span></div></div>';
    b += '<div class="smp-group"><label class="smp-lbl" for="smp-note">Note, optional</label>' +
      '<textarea id="smp-note" class="smp-note" rows="2" data-input="note" placeholder="Anything the lab should know">' + esc(c.note || "") + "</textarea></div>";
    b += '<div class="smp-card"><span class="smp-lbl">What the EDD needs</span><div class="smp-checks">';
    m.needs.forEach(function (n) {
      b += '<div class="smp-check">' + m.icon(n.ok ? "pass" : "unjudged", { label: n.ok ? "Complete" : "Missing" }) + "<span>" + esc(n.t) + "</span></div>";
    });
    b += "</div></div>";
    var foot = (m.missing ? '<span class="smp-missing">' + esc(m.missing) + "</span>" : "") +
      btn("save-sample", m.editing ? "Save the change" : "Save sample", "btn-primary smp-big-btn", m.missing ? { disabled: "disabled" } : null) +
      btn(m.editing ? "queue" : "back-point", m.editing ? "Back to the queue" : "Back", "btn-secondary smp-wide");
    return page(bar(p.title, "Collected " + U.isoTime(c.collected) + " · " + U.isoDate(c.collected) + " · taken from the phone's clock", signal(m, null)), b, foot);
  }

  /* board 5: no sample taken */
  function attempt(m) {
    var a = m.attempt, b = '<span class="smp-lbl" id="smp-why">Why</span><div class="smp-grid2" role="group" aria-labelledby="smp-why">';
    m.reasons.forEach(function (r) {
      b += '<button type="button" class="pfas-seg-item" data-act="reason" data-value="' + esc(r.id) + '" aria-pressed="' +
        (a.reason === r.id ? "true" : "false") + '">' + esc(r.words) + "</button>";
    });
    b += '</div><span class="smp-mut">The EDD still lists the attempt, so the regulator sees the point was visited.</span>' +
      '<label class="smp-lbl" for="smp-anote">Note, optional</label>' +
      '<textarea id="smp-anote" class="smp-note" rows="3" data-input="anote" placeholder="Anything the lab should know">' + esc(a.note || "") + "</textarea>";
    var foot = btn("save-attempt", a.reason ? "Save the attempt" : "Choose a reason to save", "btn-primary smp-big-btn", a.reason ? null : { disabled: "disabled" }) +
      btn("back-point", "Back", "btn-secondary smp-wide");
    return page(bar(m.point.title + " · No sample taken", "Attempted " + U.isoTime(a.at) + " · " + U.isoDate(a.at) + " · taken from the phone's clock"), b, foot);
  }

  /* board 6: one reading per plan measurement, in the plan's unit */
  function shownValue(e) {
    if (!e || !e.state && !e.value) { return ""; }
    if (e.state === "not_measured") { return "Not measured"; }
    if (e.state === "below_range") { return "Below range"; }
    return String(e.value).replace(/^-/, "−");
  }
  function measure(m) {
    var r = m.round, cur = m.measurements[r.cur], e = r.entries[r.cur], b = '<div class="smp-params">';
    m.measurements.forEach(function (x, i) {
      var v = shownValue(r.entries[i]);
      b += '<button type="button" class="smp-param" data-act="param" data-i="' + i + '" aria-pressed="' + (i === r.cur ? "true" : "false") + '">' +
        "<span>" + esc(x.name) + '</span><span class="smp-param-v">' + esc(v ? (r.entries[i].state ? v : v + " " + x.unit) : "To read") + "</span></button>";
    });
    b += "</div>";
    var shown = shownValue(e);
    b += '<div class="smp-card smp-line"><b class="smp-big" aria-live="polite">' + esc(shown || "0") + "</b>" +
      '<span class="smp-mut">' + esc(e.state ? "" : cur.unit) + "</span></div>";
    var low = R.lowerRange(cur);
    var below = low !== null
      ? '<button type="button" class="pfas-keypad-key is-tall" data-act="below" aria-pressed="' + (e.state === "below_range" ? "true" : "false") +
        '">Below range<span class="smp-mut">under ' + esc(low + " " + cur.unit) + "</span></button>"
      : "";
    b += m.keypad.markup({ label: "Number pad for " + cur.name, side: below });
    b += '<button type="button" class="btn btn-secondary smp-wide" data-act="not-measured" aria-pressed="' +
      (e.state === "not_measured" ? "true" : "false") + '">Not measured</button>';
    var last = r.cur === m.measurements.length - 1;
    var foot = last
      ? btn("save-readings", m.missing ? m.missing : "Save readings", "btn-primary smp-big-btn", m.missing ? { disabled: "disabled" } : null)
      : btn("next", "Next: " + m.measurements[r.cur + 1].name, "btn-primary smp-big-btn");
    foot += btn("back-point", "Back", "btn-secondary smp-wide");
    return page(bar(m.point.title + " · Field measurements", "Read at " + U.isoTime(r.at) + " · " + U.isoDate(r.at) + " · units chosen in the field plan"), b, foot);
  }

  /* board 7: today's queue, per item saved on the phone or sent */
  var STATE_ICON = { saved: "field-saved", sending: "field-sending", sent: "field-sent", attention: "field-attention" };
  var STATE_WORDS = { saved: "Saved on phone", sending: "Sending", sent: "Sent", attention: "Needs attention" };
  function queue(m) {
    var b = notices(m.notices);
    if (m.returned) {
      b += '<div class="smp-card is-warn"><span class="smp-lbl">' + m.icon("field-returned", { hidden: true }) + "Returned by the lab</span>" +
        "<span>" + esc(m.returned) + "</span></div>";
    }
    if (m.waitingLab) {
      b += '<div class="smp-card is-warn"><span class="smp-lbl">' + m.icon("field-sending", { hidden: true }) + "Waiting for the lab</span>" +
        "<span>" + esc(U.plural(m.waitingLab, "item")) + " could not be taken just now. " + (m.waitingLab === 1 ? "It is" : "They are") +
        " tried again on their own; nothing is lost.</span>" + btn("send-again", "Send again", "btn-primary smp-wide") + "</div>";
    }
    if (m.startRefused) {
      b += '<div class="smp-card is-warn"><span class="smp-lbl">' + m.icon("field-attention", { hidden: true }) + "The lab did not start this trip</span>" +
        "<span>" + esc(m.startRefused) + "</span><span class=\"smp-mut\">Nothing is lost. What you saved waits on this phone until the trip is started.</span>" +
        btn("restart", "Start again", "btn-primary smp-wide") + "</div>";
    }
    b += '<span class="smp-lbl">' + esc(m.count) + "</span><div class=\"smp-list\">";
    m.rows.forEach(function (r) {
      var inner = '<span class="smp-row-text"><b>' + esc(r.title) + '</b><span class="smp-mut">' + esc(r.sub) + "</span>" +
        (r.message ? '<span class="smp-mut">' + esc(r.message) + "</span>" : "") + "</span>" +
        '<span class="smp-row-end">' + m.icon(STATE_ICON[r.state], { hidden: true }) + esc(STATE_WORDS[r.state]) + "</span>";
      b += r.edit ? '<button type="button" class="smp-row" data-act="edit" data-item="' + esc(r.item_id) + '">' + inner + "</button>"
                  : '<div class="smp-row">' + inner + "</div>";
    });
    b += "</div>";
    if (!m.rows.length) { b += '<span class="smp-mut">Nothing saved on this trip yet.</span>'; }
    b += '<span class="smp-fill"></span><span class="smp-mut">Each saved item is sent on its own as soon as there is signal. Nothing is lost if the phone goes off.</span>';
    if (m.hint) { b += '<span class="smp-mut">' + esc(m.hint) + "</span>"; }
    var foot = btn("send", "Send now", "btn-primary smp-big-btn", m.left ? null : { disabled: "disabled" });
    foot += m.ending ? '<span class="smp-mut">The trip is ending. It\'s sent to the lab once every item has reached it.</span>'
                     : btn("end", "End trip", "btn-secondary smp-wide");
    if (m.stuck) { foot += keepButton(m); }
    foot += btn("points", "Back to the points", "btn-secondary smp-wide");
    return page(bar("Today · " + m.today, m.coc ? "Trip " + m.coc : "", signal(m, null)), b, foot);
  }

  /* the way out for an item the lab keeps failing on: nothing is deleted */
  function keepButton(m) {
    return '<span class="smp-mut">' + esc(U.plural(m.stuck, "item")) + " could not reach the lab for over an hour. The trip can end now: " +
      (m.stuck === 1 ? "it stays" : "they stay") + " on this phone and the lab lists " + (m.stuck === 1 ? "it" : "them") + " as still to come.</span>" +
      btn("end-keep", "End and keep these on the phone", "btn-secondary smp-wide");
  }

  /* End trip: the signed-in tap is the sampler's relinquish */
  function endtrip(m) {
    var b = '<div class="smp-card"><span class="smp-lbl">End trip</span><b class="smp-title">Hand the samples to the lab</b>' +
      "<span>Your tap ends the trip and relinquishes its samples to the laboratory, as " + esc(m.who) + ", now, where the phone is.</span>" +
      '<span class="smp-mut">' + esc(m.summary) + "</span></div>" + notices(m.notices);
    return page(bar("End trip", m.coc ? "Trip " + m.coc : ""), b,
      btn("end-confirm", "End trip", "btn-primary smp-big-btn") + (m.stuck ? keepButton(m) : "") +
      btn("queue", "Keep sampling", "btn-secondary smp-wide"));
  }

  S.screens = { btn: btn, bar: bar, notice: notice, group: group, start: start, locate: locate, points: points, point: point,
                sample: sample, attempt: attempt, measure: measure, queue: queue, endtrip: endtrip,
                STATE_ICON: STATE_ICON, STATE_WORDS: STATE_WORDS };
})(typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : globalThis));

/* ── App: the page ───────────────────────────────────────────────────── */
(function (g) {
  "use strict";
  var S = g.PFAS.sampling, U = S.util, T = S.trips;

  /* deps: root, base, fetch, store, now(), uuid(), online(), icon(name, opts),
     go(url) */
  function App(deps) {
    this.d = deps; this.base = deps.base; this.store = deps.store;
    this.state = { screen: "start", startAnswer: null, user: null, net: "unknown", project: null, choosing: false };
    var self = this;
    deps.root.addEventListener("click", function (e) {
      var t = e.target && e.target.closest ? e.target.closest("[data-act], [data-key]") : null;
      if (!t || !deps.root.contains(t) || t.disabled) { return; }
      if (t.hasAttribute("data-key")) { self.act("key", t); } else { self.act(t.getAttribute("data-act"), t); }
    });
    /* typing never redraws the screen (the keyboard stays up) */
    deps.root.addEventListener("input", function (e) {
      var t = e.target;
      if (t && t.getAttribute && t.getAttribute("data-input")) { self.typed(t.getAttribute("data-input"), t); }
    });
  }
  App.prototype.typed = function () {};   /* the trip's screens add theirs */
  App.prototype.url = function (view, query) { return this.base + "/@@" + view + (query ? "?" + query : ""); };
  App.prototype.icon = function (name, opts) { return this.d.icon ? this.d.icon(name, opts) : ""; };
  App.prototype.device = function () {
    var dev = this.store.get("meta", "device");
    if (!dev) { dev = { device_id: this.d.uuid() }; this.store.put("meta", dev, "device"); }
    return dev.device_id;
  };
  /* the user the phone saves under: the signed-in one, else the last one
     signed in on this phone (no signal); items are sent only under their own */
  App.prototype.saver = function () {
    var last = this.store.get("meta", "last");
    return this.state.user || (last && last.user) || null;
  };
  App.prototype.ctx = function (extra) {
    var c = { device_id: this.device(), user: this.saver(), now: this.d.now(), uuid: this.d.uuid, gps: null, position: null }, k;
    for (k in (extra || {})) { if (Object.prototype.hasOwnProperty.call(extra, k)) { c[k] = extra[k]; } }
    return c;
  };
  App.prototype.openTrip = function (project) {
    var user = this.saver();
    return this.store.all("trips").filter(function (t) {
      return t.status === "open" && t.user === user && (!project || t.project === project);
    })[0] || null;
  };

  App.prototype.boot = function () {
    var self = this;
    this.render();
    /* the sender: only under the user a live start answer names */
    this.queue = S.queue.create({
      store: this.store, fetch: this.d.fetch, base: this.base, setTimeout: this.d.setTimeout, now: this.d.now,
      user: function () { return self.state.net === "ok" ? self.state.user : null; },
      autoRetry: this.d.autoRetry === true,
      onChange: function (item, status) { self.sent(item, status); }
    });
    return this.queue.recover().then(function () { return self.whoami(); }).then(function () {
      self.render();
      if (self.afterBoot) { self.afterBoot(); }
      self.kick();
      return self;
    });
  };
  /* who is signed in, asked again on open and whenever signal returns */
  App.prototype.whoami = function () {
    var self = this;
    return S.net.request(this.d.fetch, this.url("pfas-sampling-start")).then(function (r) {
      self.state.net = r.kind;
      if (r.kind === "ok") {
        var a = r.body, last = self.store.get("meta", "last");
        self.state.startAnswer = a; self.state.user = a.sampler.userid;
        /* another person signed in on this phone: the last one's packs go */
        if (last && last.user && last.user !== a.sampler.userid) { self.store.clear("packs"); }
      } else if (r.kind === "refused") {
        self.state.refusal = r.message || "This account may not record field samples.";
      }
      return r;
    });
  };
  /* send what waits; a stop says why (no signal, sign in) */
  App.prototype.kick = function () {
    var self = this;
    if (!this.queue) { return Promise.resolve(); }
    return this.queue.run().then(function (status) {
      if (status === "signin" && self.state.net === "ok") { self.state.net = "signin"; }
      if (status === "offline" && self.state.net === "ok") { self.state.net = "offline"; }
      self.state.serverError = status === "error";
      self.quietRender();
      return status;
    });
  };
  App.prototype.refresh = function () {
    var self = this;
    return this.whoami().then(function () { self.quietRender(); return self.kick(); });
  };
  /* a redraw that never takes a half-filled card from under the sampler's thumb */
  App.prototype.quietRender = function () {
    if (["sample", "attempt", "measure", "locate"].indexOf(this.state.screen) < 0) { this.render(); }
  };
  /* an item answered: a trip whose End trip went is closed on the phone */
  App.prototype.sent = function (item) {
    if (item && item.kind === "end_trip" && item.state === "sent" && this.state.trip === item.trip_id) {
      var trip = this.store.get("trips", item.trip_id);
      this.state.trip = null; this.state.screen = "start";
      this.say("ok", "Trip " + ((trip && trip.coc) || "") + " sent to the lab.");
      this.render();
    }
  };

  App.prototype.projects = function () {
    var a = this.state.startAnswer, out = [];
    if (a) { return a.projects; }
    /* no signal: the projects whose plan is on the phone */
    this.store.all("packs").forEach(function (p) {
      out.push({ uid: p.project.uid, title: p.project.title, plan_revision: p.plan_revision, summary: "" });
    });
    return out;
  };
  App.prototype.chosenProject = function () {
    var list = this.projects(), a = this.state.startAnswer, last = this.store.get("meta", "last");
    var want = this.state.project || (a && a.last_project) || (last && last.project);
    return { project: U.byId(list, "uid", want) || list[0] || null, remembered: !this.state.project && !!U.byId(list, "uid", want) };
  };

  App.prototype.startModel = function () {
    var st = this.state, a = st.startAnswer, ch = this.chosenProject(), self = this, notices = [];
    var who = a ? a.sampler.name + (a.sampler.client ? " · " + a.sampler.client : "") : "";
    if (st.net === "offline") { notices.push({ kind: "info", words: "No signal. The plans saved on this phone are used, and samples are sent later." }); }
    if (st.net === "signin") {
      notices.push({ kind: "warn", words: "Sign in to send. What you save stays on this phone until then.",
                     act: '<a class="btn btn-primary" href="' + U.esc(this.base + "/login?came_from=" + encodeURIComponent(this.url("pfas-sampling"))) + '">Sign in</a>' });
    }
    if (st.refusal) { notices.push({ kind: "warn", words: st.refusal }); }
    if (st.message) { notices.push({ kind: st.message.kind, words: st.message.words }); }
    if (this.store.lost) { notices.push({ kind: "warn", words: "This phone is not keeping saved items. Keep this page open until everything is sent." }); }
    var returned = [];
    ((a && a.open_trips) || []).forEach(function (t) {
      if (t.returned_reason) {
        var mine = self.store.get("trips", t.trip_id);
        returned.push({ trip_id: t.trip_id, coc: t.coc, reason: t.returned_reason, here: !!mine });
      }
    });
    var hasPack = ch.project && !!this.store.get("packs", ch.project.uid);
    return {
      who: who, signedIn: !!a, notices: notices, returned: returned, projects: this.projects(), project: ch.project,
      remembered: ch.remembered, choosing: st.choosing, today: (a && a.today) || U.ymd(this.d.now()),
      openTrip: ch.project ? this.openTrip(ch.project.uid) : null,
      canStart: !st.refusal && (st.net === "ok" || hasPack || !!(ch.project && this.openTrip(ch.project.uid))),
      portal: this.url("pfas-track"), icon: this.icon.bind(this)
    };
  };

  App.prototype.render = function () {
    var sc = S.screens, name = this.state.screen, m = name !== "start" && sc[name] ? this.model(name) : null;
    if (!m) { this.state.screen = name = "start"; }
    this.d.root.innerHTML = m ? sc[name](m) : sc.start(this.startModel());
  };
  App.prototype.model = function () { return null; };   /* the trip's screens add theirs */

  App.prototype.say = function (kind, words) { this.state.message = words ? { kind: kind, words: words } : null; };

  App.prototype.act = function (name, el) {
    var h = this.acts[name];
    if (h) { return h.call(this, el); }
  };
  App.prototype.acts = {
    choose: function () { this.state.choosing = true; this.render(); },
    project: function (el) { this.state.project = el.getAttribute("data-uid"); this.state.choosing = false; this.render(); },
    start: function () { var self = this; return this.withLocation(function () { return self.startTrip(); }); },
    "continue": function () {
      var self = this, trip = this.openTrip(this.chosenProject().project.uid);
      return this.withLocation(function () {
        /* a sign-out clears the packs: the trip's comes back before its screens */
        return self.fetchPack(trip.project).then(function (got) {
          if (!got.pack) { self.say("warn", got.why); self.render(); return null; }
          return self.openTripScreen(trip);
        });
      });
    },
    "locate-yes": function () { var go = this.state.afterLocate; this.state.afterLocate = null; this.watch(); return go ? go() : null; },
    "locate-no": function () { var go = this.state.afterLocate; this.state.afterLocate = null; this.state.located = "no"; return go ? go() : null; },
    signout: function () {
      var self = this;
      /* signing out clears the packs; unsent items stay, bound to their user */
      return this.store.clear("packs").then(function () { self.d.go(self.base + "/logout"); });
    }
  };

  /* the location: the page says why before the browser asks, once; a
     phone that has said yes is watched while the page is open */
  App.prototype.withLocation = function (next) {
    var self = this, d = this.d;
    if (!d.geo || this.state.located) { return next(); }
    var ask = function () { self.state.afterLocate = next; self.state.screen = "locate"; self.render(); return null; };
    if (!d.permissions || !d.permissions.query) { return ask(); }
    return Promise.resolve(d.permissions.query({ name: "geolocation" })).then(function (p) {
      if (p && p.state === "granted") { self.watch(); return next(); }
      if (p && p.state === "denied") { self.state.located = "no"; return next(); }
      return ask();
    }, function () { return ask(); });
  };
  App.prototype.watch = function () {
    var self = this;
    this.state.located = "yes";
    if (!this.d.geo || !this.d.geo.watchPosition) { return; }
    try {
      this.d.geo.watchPosition(function (pos) {
        var c = pos.coords;
        self.state.fix = { lat: c.latitude, lon: c.longitude, accuracy_m: c.accuracy, at: U.localIso(new Date(pos.timestamp || Date.now())) };
      }, function () { self.state.fix = null; }, { enableHighAccuracy: true, maximumAge: 30000, timeout: 20000 });
    } catch (e) { this.state.fix = null; }
  };

  /* the trip pack: fetched when there is signal, else the one on the phone */
  App.prototype.fetchPack = function (project) {
    var self = this;
    return S.net.request(this.d.fetch, this.url("pfas-sampling-pack", "project=" + encodeURIComponent(project))).then(function (r) {
      if (r.kind === "ok") {
        var pack = r.body, now = self.d.now(), off;
        pack.fetched_at = U.localIso(now);
        /* a phone clock off the lab's is said, never corrected: it is the
           collection time holding times run from */
        off = Math.round((now.getTime() - Date.parse(pack.server_time)) / 60000);
        self.state.clockOff = isFinite(off) && Math.abs(off) > (pack.clock_tolerance_min || 5) ? off : 0;
        return self.store.put("packs", pack, project).then(function () { return { pack: pack }; });
      }
      var kept = self.store.get("packs", project);
      if (kept && r.kind !== "refused") { return { pack: kept, stale: true }; }
      return { pack: null, why: r.kind === "refused" ? (r.message || "The lab refused this project's plan.")
        : r.kind === "signin" ? "Sign in to fetch this project's plan." : "No signal, and this project's plan is not on this phone yet. Open this page once with signal." };
    });
  };

  App.prototype.startTrip = function () {
    var self = this, project = this.chosenProject().project;
    if (!project) { return Promise.resolve(); }
    return this.fetchPack(project.uid).then(function (got) {
      if (!got.pack) { self.say("warn", got.why); self.render(); return null; }
      var trip = T.newTrip(project.uid, self.saver(), self.d.uuid());
      self.store.put("meta", { project: project.uid, user: self.saver() }, "last");
      return T.addItem(self.store, trip, "start_trip", { project: project.uid, plan_revision: got.pack.plan_revision }, self.ctx())
        .then(function () { self.say(null); return self.openTripScreen(trip); });
    });
  };

  /* the trip's screens (points, sample, attempt, measure, queue) are drawn
     from here on; until they load the start screen stays */
  App.prototype.openTripScreen = function (trip) {
    this.state.trip = trip ? trip.trip_id : null;
    this.state.screen = trip ? "points" : "start";
    this.render();
    if (this.kick) { this.kick(); }
    return Promise.resolve(trip);
  };

  S.App = App;

  /* the service worker: the shell kept for no signal, scoped to this page
     alone; background sync where the browser has it (not on iOS: the
     queue then says to open the page when there is signal) */
  S.SW_TAG = "pfas-sampling-send";
  S.register = function (app, nav, base, asset) {
    if (!nav || !nav.serviceWorker || !nav.serviceWorker.register) { return Promise.resolve(null); }
    nav.serviceWorker.addEventListener("message", function (e) { if (e.data && e.data.pfas === "send") { app.refresh(); } });
    return nav.serviceWorker.register(base + "/@@pfas-sampling-sw?v=" + encodeURIComponent(asset || "0"),
                                      { scope: base + "/@@pfas-sampling" }).then(function (reg) {
      if (reg && reg.sync && reg.sync.register) {
        app.backgroundSync = function () { return reg.sync.register(S.SW_TAG).then(null, function () { return null; }); };
      }
      return reg;
    }, function () { return null; });
  };

  /* the page: started when it holds #smp-app */
  S.boot = function (doc) {
    var root = doc.getElementById("smp-app");
    if (!root) { return null; }
    return S.store.open().then(function (store) {
      var C = g.PFAS.components || {};
      var app = new App({
        root: root, base: root.getAttribute("data-base"), asset: root.getAttribute("data-asset"),
        fetch: function (u, o) { return g.fetch(u, o); }, store: store,
        now: function () { return new Date(); }, uuid: function () { return U.uuid4(); },
        online: function () { return g.navigator ? g.navigator.onLine !== false : true; },
        icon: C.icon && C.icon.svg ? function (n, o) { return C.icon.svg(n, o); } : null,
        go: function (u) { g.location.href = u; },
        geo: g.navigator && g.navigator.geolocation, permissions: g.navigator && g.navigator.permissions,
        /* the browser's own barcode reader, for the formats it reads of the label designs' */
        detector: g.BarcodeDetector ? function (want) {
          var make = function (f) { return f.length ? new g.BarcodeDetector({ formats: f }) : null; };
          return g.BarcodeDetector.getSupportedFormats
            ? g.BarcodeDetector.getSupportedFormats().then(function (have) { return make(want.filter(function (f) { return have.indexOf(f) >= 0; })); })
            : make(want);
        } : null,
        camera: g.navigator && g.navigator.mediaDevices && g.navigator.mediaDevices.getUserMedia
          ? function () { return g.navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false }); } : null,
        setTimeout: function (f, ms) { return g.setTimeout(f, ms); }, autoRetry: true
      });
      store.onLost = function () { app.render(); };
      S.page = app;
      /* signal back: who is signed in, then send */
      g.addEventListener("online", function () { app.refresh(); });
      S.register(app, g.navigator, root.getAttribute("data-base"), root.getAttribute("data-asset"));
      return app.boot();
    });
  };
})(typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : globalThis));

/* ── App: the trip's screens ─────────────────────────────────────────────
   Points, a point, the sample card, no sample taken, the measurements
   round, the queue and End trip. A saved item is never edited: a later
   correction is a change item naming it, so an item the server may already
   hold is never sent again with other data under its id. */
(function (g) {
  "use strict";
  var S = g.PFAS.sampling, U = S.util, T = S.trips, R = S.rules, A = S.App.prototype;

  A.trip = function () { return this.state.trip ? this.store.get("trips", this.state.trip) : null; };
  A.pack = function () { var t = this.trip(); return t ? this.store.get("packs", t.project) : null; };
  A.tripItems = function () { var t = this.trip(); return t ? T.itemsOf(this.store, t.trip_id) : []; };
  A.isOnline = function () { return this.state.net === "ok" && this.d.online(); };
  A.pointNow = function () { return R.pointOf(this.pack(), this.state.point); };
  A.keypad = function () { return (g.PFAS.components && g.PFAS.components.keypad) || null; };
  /* the fix and the position an item carries: the phone's GPS fix, else
     the point's own place; none when neither is known */
  A.where = function (point) {
    var f = this.state.fix, out = { gps: null, position: null };
    if (f) {
      out.gps = { lat: f.lat, lon: f.lon, accuracy_m: f.accuracy_m, at: f.at };
      out.position = { lat: f.lat, lon: f.lon, how: "gps", offset_m: 0 };
    } else if (point && typeof point.lat === "number" && typeof point.lon === "number") {
      out.position = { lat: point.lat, lon: point.lon, how: "point", offset_m: 0 };
    }
    return out;
  };
  A.unsent = function () {
    var user = this.state.user || this.saver();
    return this.store.all("items").filter(function (i) { return i.user === user && (i.state === "saved" || i.state === "sending"); }).length;
  };
  A.common = function (m) {
    var n = [];
    if (this.store.lost) { n.push({ kind: "warn", words: "This phone is not keeping saved items. Keep this page open until everything is sent." }); }
    if (this.state.clockOff) {
      n.push({ kind: "warn", words: "This phone's clock is " + U.plural(Math.abs(this.state.clockOff), "minute") + " off the lab's. Set the phone's clock: collection times come from it." });
    }
    if (this.state.serverError) { n.push({ kind: "warn", words: "The lab's server did not answer properly. Everything stays on the phone and is sent again later." }); }
    if (this.state.message) { n.push(this.state.message); }
    m.notices = n; m.icon = this.icon.bind(this); m.net = this.state.net; m.online = this.isOnline();
    m.waiting = this.unsent(); m.pack = this.pack(); m.project = m.pack ? m.pack.project : null;
    var trip = this.trip(); m.coc = trip ? trip.coc : null;
    return m;
  };
  function doneAt(items, uid) {
    var out = [];
    items.forEach(function (i) {
      var d = i.kind === "sample" ? R.merged(i, items) : i.data;
      if (!d || d.point !== uid) { return; }
      if (i.kind === "sample" && out.indexOf("Sample") < 0) { out.push("Sample"); }
      if (i.kind === "measurements" && out.indexOf("Measured") < 0) { out.push("Measured"); }
      if (i.kind === "attempt" && out.indexOf("No sample") < 0) { out.push("No sample"); }
    });
    return out;
  }
  function pointSub(p) {
    var n = R.locations(p).length, parts = [p.sample_type ? p.sample_type.title : ""];
    if (n > 1) { parts.push(U.plural(n, "sample location")); }
    if (p.needs_registration) { parts.push("needs registration"); }
    return parts.filter(Boolean).join(" · ");
  }

  var MODELS = {
    locate: function () { return { project: this.chosenProject().project }; },
    points: function () {
      var m = this.common({}), items = this.tripItems(), find = (this.state.find || "").toLowerCase();
      if (!m.pack) { return null; }
      m.find = this.state.find || "";
      m.due = R.qcDue(m.pack, items, R.labDay(m.pack.lab_zone, this.d.now()));
      m.points = (m.pack.points || []).slice().sort(function (a, b) { return a.title < b.title ? -1 : a.title > b.title ? 1 : 0; })
        .map(function (p) {
          return { uid: p.uid, title: p.title, sub: pointSub(p), done: doneAt(items, p.uid).join(" · "),
                   hidden: !!find && p.title.toLowerCase().indexOf(find) < 0 };
        });
      return m;
    },
    point: function () {
      var m = this.common({}), p = this.pointNow();
      if (!p) { return null; }
      m.point = p; m.sub = pointSub(p); m.done = doneAt(this.tripItems(), p.uid);
      m.due = R.qcDue(m.pack, this.tripItems(), R.labDay(m.pack.lab_zone, this.d.now()));
      m.measurements = (m.pack.measurements || []).length > 0;
      return m;
    },
    sample: function () {
      var m = this.common({}), p = this.pointNow(), c = this.state.card, items = this.tripItems();
      if (!p || !c) { return null; }
      m.point = p; m.card = c; m.words = m.pack.words || {}; m.bottles = R.bottles(m.pack, p);
      m.needs = R.needs(c, p, m.pack, items); m.missing = R.missingText(m.needs, p);
      m.due = c.editing ? [] : R.qcDue(m.pack, items, R.labDay(m.pack.lab_zone, this.d.now()));
      m.editing = !!c.editing;
      m.canScan = !c.editing && this.canScan ? this.canScan(m.pack, p) : false;
      m.scanBox = this.scanBox ? this.scanBox(m.pack, p) : "";
      return m;
    },
    attempt: function () {
      var m = this.common({}), p = this.pointNow();
      if (!p || !this.state.attempt) { return null; }
      m.point = p; m.attempt = this.state.attempt; m.reasons = (m.pack.words && m.pack.words.reasons) || [];
      return m;
    },
    measure: function () {
      var m = this.common({}), p = this.pointNow(), r = this.state.round, ms;
      if (!p || !r || !this.keypad()) { return null; }
      ms = m.pack.measurements || [];
      m.point = p; m.round = r; m.measurements = ms; m.keypad = this.keypad();
      var first = -1;
      ms.forEach(function (x, i) { if (first < 0 && !R.entryDone(x, r.entries[i])) { first = i; } });
      m.missing = first < 0 ? "" : "Read " + ms[first].name + ", or mark it not measured";
      return m;
    },
    queue: function () {
      var m = this.common({}), trip = this.trip(), items = this.tripItems(), pack = m.pack, rows = [], left = 0;
      if (!trip) { return null; }
      var targets = {};
      items.forEach(function (i) { if (i.kind === "change") { (targets[i.data.target_item_id] = targets[i.data.target_item_id] || []).push(i); } });
      var RANK = { attention: 3, sending: 2, saved: 1, sent: 0 };
      items.forEach(function (i) {
        if (i.state === "saved" || i.state === "sending") { left += 1; }
        var shown = i.kind === "sample" || i.kind === "attempt" || i.kind === "measurements";
        if (!shown && i.state !== "attention") { return; }
        var row = rowFor(i, items, pack), worst = i;
        (targets[i.item_id] || []).forEach(function (c) { if (RANK[c.state] > RANK[worst.state]) { worst = c; } });
        row.state = worst.state;
        if (worst.state === "attention") { row.message = (worst.answer && worst.answer.message) || "The lab could not take this item."; }
        else if (worst.state === "saved" && (worst.failures > 0 || worst.failing_since)) { row.message = "Waiting for the lab"; }
        rows.push(row);
      });
      m.rows = rows; m.left = left; m.today = pack ? R.labDay(pack.lab_zone, this.d.now()) : U.ymd(this.d.now());
      m.count = rows.length + " saved today · " + left + " waiting to send";
      m.ending = items.some(function (i) { return i.kind === "end_trip" && i.state !== "attention"; }) && trip.status === "open";
      items.forEach(function (i) {
        if (i.kind === "end_trip" && i.state === "saved" && i.answer && i.answer.status === "waiting") {
          m.notices.push({ kind: "info", words: i.answer.message || "The lab is waiting for more of this trip's items." });
        }
      });
      m.returned = this.state.returnedReason || "";
      /* the lab refused this trip's start: its items are held, and the sampler may start again */
      m.waitingLab = items.filter(function (i) { return i.state === "saved" && (i.failures > 0 || i.failing_since); }).length;
      m.stuck = S.queue.stuckItems(items, this.d.now().getTime()).length;
      var refusedStart = items.filter(function (i) { return i.kind === "start_trip" && i.state === "attention"; })[0];
      m.startRefused = refusedStart ? ((refusedStart.answer && refusedStart.answer.message) || "The lab did not start this trip.") : "";
      m.hint = left && !this.backgroundSync ? "Open this page when you have signal, because this phone only sends while it's open." : "";
      rows.forEach(function (r) { r.edit = r.kind === "sample" && r.state !== "attention" && !m.ending; });
      return m;
    },
    endtrip: function () {
      var m = this.common({}), items = this.tripItems(), a = this.state.startAnswer;
      if (!this.trip()) { return null; }
      var n = { sample: 0, attempt: 0, measurements: 0 };
      items.forEach(function (i) { if (n[i.kind] !== undefined) { n[i.kind] += 1; } });
      m.stuck = S.queue.stuckItems(items, this.d.now().getTime()).length;
      m.who = (a && a.sampler && a.sampler.name) || this.saver() || "";
      m.summary = U.plural(n.sample, "sample") + " · " + U.plural(n.measurements, "measurement round") + " · " +
        U.plural(n.attempt, "point") + " with no sample";
      return m;
    }
  };
  /* one queue row: words only; the lab ID once the lab has given it */
  function rowFor(i, items, pack) {
    var d = i.kind === "sample" ? R.merged(i, items) : i.data, p = d && d.point ? R.pointOf(pack, d.point) : null;
    var title = p ? p.title : "", sub = "", time = U.isoTime(i.saved_at), res = (i.answer && i.answer.result) || {};
    if (i.kind === "sample") {
      var qc = d.field_qc !== "normal" ? R.wordsOf(R.qcKinds(pack), d.field_qc, "kind") : "";
      if (qc && R.POINT_QC.indexOf(d.field_qc) >= 0) { title = qc; }
      var labId = res.lab_id || (d.planned_uid && pack ? (U.byId(pack.planned, "uid", d.planned_uid) || {}).lab_id : "");
      var id = labId && d.field_number ? labId + ", written on the bottle as " + d.field_number
        : labId ? labId : d.field_number ? "field number " + d.field_number + ", lab ID given when sent" : "lab ID given when sent";
      sub = (qc ? "QC · " + qc : "Sample") + " · " + time + " · " + id + (d.complete ? "" : " · Created, not saved");
    } else if (i.kind === "measurements") {
      sub = "Field measurements · " + time + " · " + d.readings.length + (d.readings.length === 1 ? " reading" : " readings");
    } else if (i.kind === "attempt") {
      sub = "No sample taken · " + R.wordsOf((pack && pack.words && pack.words.reasons) || [], d.reason, "id") + " · " + time;
    } else {
      title = i.kind === "start_trip" ? "Trip start" : i.kind === "end_trip" ? "End trip" : "A change";
      sub = time;
    }
    return { item_id: i.item_id, kind: i.kind, title: title, sub: sub };
  }
  S.rules.rowFor = rowFor;
  A.model = function (name) { return MODELS[name] ? MODELS[name].call(this) : null; };

  A.show = function (screen) { this.state.screen = screen; this.render(); };
  A.newCard = function (point) {
    var c = R.prefill(this.pack(), point);
    c.collected = U.localIso(this.d.now()); c.created = null; c.planned = null; c.refusal = ""; c.editing = null;
    return c;
  };
  /* the trip and its next item, written together */
  A.save = function (kind, data, point, extra) {
    var trip = this.trip(), w = this.where(point), ctx = this.ctx({ gps: w.gps, position: w.position });
    for (var k in (extra || {})) { if (Object.prototype.hasOwnProperty.call(extra, k)) { ctx[k] = extra[k]; } }
    var self = this;
    return T.addItem(this.store, trip, kind, data, ctx).then(function (item) {
      if (self.backgroundSync) { self.backgroundSync(); }
      if (self.kick) { self.kick(); }
      return item;
    });
  };

  A.typed = function (name, el) {
    if (name === "find") {
      var q = (el.value || "").toLowerCase();
      this.state.find = el.value;
      var rows = this.d.root.querySelectorAll('[data-act="point"]');
      for (var i = 0; i < rows.length; i++) { rows[i].hidden = !!q && (rows[i].getAttribute("data-name") || "").indexOf(q) < 0; }
    } else if (name === "note" && this.state.card) { this.state.card.note = el.value; }
    else if (name === "anote" && this.state.attempt) { this.state.attempt.note = el.value; }
  };

  /* no label: online, the sample is sent at once, not yet complete, so its
     lab ID can be written on the bottle; offline, or when no answer comes,
     the next field number of this trip is written instead */
  A.createLab = function () {
    var self = this, card = this.state.card, point = this.pointNow();
    if (!card || card.created || card.creating) { return Promise.resolve(); }
    function fieldNumber(itemId) {
      return self.store.counters(self.trip().trip_id).then(function (fresh) {
        var trip = self.trip();
        if (fresh) { trip.next_field_number = Math.max(trip.next_field_number, fresh.next_field_number); }
        var fn = T.takeFieldNumber(trip);
        card.created = { item_id: itemId || null, field_number: fn };
        return self.store.put("trips", trip);
      });
    }
    if (!(this.queue && this.isOnline())) { return fieldNumber(null).then(function () { self.render(); }); }
    card.creating = true; this.render();
    var data = R.sampleData(card, point, this.tripItems(), false);
    return this.save("sample", data, point, { saved_at: card.collected }).then(function (item) {
      card.created = { item_id: item.item_id };
      return self.queue.answerFor(item.item_id, self.answerWait || 6000).then(function (ans) {
        card.creating = false;
        if (ans && ans.status === "done" && ans.result && ans.result.lab_id) { card.created.lab_id = ans.result.lab_id; return null; }
        if (ans && (ans.status === "refused" || ans.status === "conflict")) {
          card.created = null; card.refusal = ans.message || "The lab could not create this sample."; return null;
        }
        return fieldNumber(item.item_id);
      });
    }).then(function () { self.render(); });
  };

  A.saveSample = function () {
    var self = this, card = this.state.card, point = this.pointNow(), items = this.tripItems();
    if (!card || !point || R.missingText(R.needs(card, point, this.pack(), items), point)) { return Promise.resolve(); }
    var data = R.sampleData(card, point, items, true), done;
    var targetId = card.editing || (card.created && card.created.item_id);
    if (targetId) {
      var target = this.store.get("items", targetId), before = R.merged(target, items);
      if (card.editing) { data.complete = before.complete || data.complete; data.field_number = before.field_number || data.field_number; }
      var fields = R.diff(before, data);
      done = fields ? this.save("change", { target_item_id: targetId, fields: fields }, point) : Promise.resolve();
    } else {
      done = this.save("sample", data, point, { saved_at: card.collected });
    }
    return done.then(function () {
      var was = card.editing;
      self.state.card = null;
      self.say("ok", was ? "Change saved." : "Sample saved at " + point.title + ".");
      self.show(was ? "queue" : "point");
    });
  };

  /* the one planned bottle at a point not claimed on this trip, named by an
     attempt so the lab can cancel it at receipt */
  A.plannedHere = function (uid) {
    var pack = this.pack(), used = {};
    this.tripItems().forEach(function (i) { if (i.kind === "sample" && i.data.planned_uid) { used[i.data.planned_uid] = 1; } });
    var left = ((pack && pack.planned) || []).filter(function (p) { return p.point === uid && !used[p.uid]; });
    return left.length === 1 ? left[0].uid : null;
  };

  A.acts.points = function () { this.say(null); this.state.find = ""; this.show("points"); };
  A.acts.point = function (el) { this.say(null); this.state.point = el.getAttribute("data-uid"); this.show("point"); };
  A.acts["back-point"] = function () { if (this.stopCamera) { this.stopCamera(); } this.state.scanning = null; this.state.card = null; this.show("point"); };
  A.acts.queue = function () { this.say(null); this.show("queue"); };
  A.acts.sample = function () { this.say(null); this.state.scanning = null; this.state.card = this.newCard(this.pointNow()); this.show("sample"); };
  A.acts.pick = function (el) {
    var c = this.state.card, group = el.getAttribute("data-group"), v = el.getAttribute("data-value");
    if (!c) { return; }
    if (group === "location_id") { R.pickLocation(c, this.pointNow(), v); } else { c[group] = v; }
    this.render();
  };
  A.acts["bottles-inc"] = function () { if (this.state.card) { this.state.card.bottles += 1; this.render(); } };
  A.acts["bottles-dec"] = function () { var c = this.state.card; if (c && c.bottles > 1) { c.bottles -= 1; this.render(); } };
  A.acts.create = function () { return this.createLab(); };
  A.acts["save-sample"] = function () { return this.saveSample(); };
  A.acts.edit = function (el) {
    var id = el.getAttribute("data-item"), item = this.store.get("items", id), items = this.tripItems();
    if (!item) { return; }
    var d = R.merged(item, items);
    this.state.point = d.point;
    var c = { location_id: d.location_id, collection_method: d.collection_method, treatment: d.treatment, filtered: d.filtered,
              field_qc: d.field_qc, bottles: d.bottles, note: d.note, collected: item.saved_at, refusal: "", editing: id,
              planned: d.planned_uid ? U.byId(this.pack().planned, "uid", d.planned_uid) : null,
              created: { item_id: id, field_number: d.field_number, lab_id: item.answer && item.answer.result ? item.answer.result.lab_id : null } };
    this.state.card = c; this.say(null); this.show("sample");
  };

  A.acts.attempt = function () { this.say(null); this.state.attempt = { reason: null, note: "", at: U.localIso(this.d.now()) }; this.show("attempt"); };
  A.acts.reason = function (el) { this.state.attempt.reason = el.getAttribute("data-value"); this.render(); };
  A.acts["save-attempt"] = function () {
    var self = this, a = this.state.attempt, p = this.pointNow();
    if (!a || !a.reason) { return Promise.resolve(); }
    return this.save("attempt", { point: p.uid, reason: a.reason, note: a.note || "", planned_uid: this.plannedHere(p.uid) }, p, { saved_at: a.at })
      .then(function () { self.state.attempt = null; self.say("ok", "No sample taken at " + p.title + ": saved."); self.show("point"); });
  };

  A.acts.measure = function () {
    var ms = this.pack().measurements || [];
    this.say(null);
    this.state.round = { cur: 0, at: U.localIso(this.d.now()), entries: ms.map(function () { return { value: "", state: null }; }) };
    this.show("measure");
  };
  A.acts.param = function (el) { this.state.round.cur = Number(el.getAttribute("data-i")); this.render(); };
  A.acts.key = function (el) {
    var r = this.state.round, kp = this.keypad();
    if (!r || !kp) { return; }
    var e = r.entries[r.cur];
    if (e.state) { e.state = null; e.value = ""; }
    e.value = kp.press(e.value, el.getAttribute("data-key"));
    this.render();
  };
  A.acts.below = function () {
    var e = this.state.round.entries[this.state.round.cur];
    e.state = e.state === "below_range" ? null : "below_range"; e.value = ""; this.render();
  };
  A.acts["not-measured"] = function () {
    var e = this.state.round.entries[this.state.round.cur];
    e.state = e.state === "not_measured" ? null : "not_measured"; e.value = ""; this.render();
  };
  A.acts.next = function () { var r = this.state.round; if (r.cur < r.entries.length - 1) { r.cur += 1; } this.render(); };
  A.acts["save-readings"] = function () {
    var self = this, r = this.state.round, p = this.pointNow(), ms = this.pack().measurements || [], items = this.tripItems();
    if (!r || ms.some(function (m, i) { return !R.entryDone(m, r.entries[i]); })) { return Promise.resolve(); }
    var parent = R.parentSample(items, p.uid);
    var data = { point: p.uid, sample_item_id: parent ? parent.item_id : null,
                 readings: ms.map(function (m, i) { return R.reading(m, r.entries[i]); }) };
    return this.save("measurements", data, p, { saved_at: r.at }).then(function () {
      self.state.round = null; self.say("ok", "Readings saved at " + p.title + "."); self.show("point");
    });
  };

  /* Send now: who is signed in first (signal may be back), then send */
  A.acts.send = function () { return this.refresh(); };
  A.acts["send-again"] = function () { return this.queue ? this.queue.sendAgain() : Promise.resolve(); };
  /* Start again: a start the lab refused goes once more and the held items follow it */
  A.acts.restart = function () {
    var trip = this.trip();
    if (!trip || !this.queue) { return Promise.resolve(); }
    this.say("ok", "Starting the trip again.");
    return this.queue.restart(trip.trip_id);
  };
  A.acts.end = function () { this.say(null); this.show("endtrip"); };
  /* End trip: no password; the signed-in tap is the relinquish, with the
     phone's time and its position at the tap. An item the lab refused is
     final and settled: only items still to be sent are listed, and the
     lab lists the refused ones it holds on its receipt panel. */
  A.acts["end-confirm"] = function () {
    var self = this, ids = this.tripItems().filter(function (i) { return i.kind !== "end_trip" && i.state !== "attention"; }).map(function (i) { return i.item_id; });
    return this.save("end_trip", { item_ids: ids }, null).then(function () { self.show("queue"); });
  };
  /* End and keep: the trip ends with what the lab has; the stuck items stay on the phone, named
     on the End trip for the lab, and go on being tried */
  A.acts["end-keep"] = function () {
    var self = this, items = this.tripItems(), data = S.queue.keepSplit(items), q = this.queue;
    var pending = items.filter(function (i) { return i.kind === "end_trip" && i.state === "saved"; })[0];
    if (!pending) { return this.save("end_trip", data, null).then(function () { self.show("queue"); }); }
    pending.data = data; pending.answer = null;
    if (q) { delete q.skip[pending.item_id]; }
    return this.store.put("items", pending).then(function () { return q ? q.run() : null; }).then(function () { self.show("queue"); });
  };
  A.acts.resume = function (el) {
    var trip = this.store.get("trips", el.getAttribute("data-trip")), self = this;
    if (!trip) { return; }
    trip.status = "open";
    var reason = U.byId((this.state.startAnswer || {}).open_trips || [], "trip_id", trip.trip_id);
    this.state.returnedReason = reason ? reason.returned_reason : "";
    return this.fetchPack(trip.project).then(function (got) {
      if (!got.pack) { self.say("warn", got.why); self.render(); return null; }
      return self.store.put("trips", trip).then(function () { return self.openTripScreen(trip); });
    });
  };
})(typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : globalThis));

/* ── scan: a planned bottle's label ──────────────────────────────────────
   The browser's own barcode reader where it has one (BarcodeDetector, the
   label designs' Code 128 and QR); where it has none, "Pick from this
   trip's bottles", by point, one tap, with the label's text typed as the
   last way. No third-party reader: nothing is loaded from another host. A
   bottle planned for another point, or not of this project, is refused
   with the planned point named; "Scan again". */
(function (g) {
  "use strict";
  var S = g.PFAS.sampling, U = S.util, R = S.rules, A = S.App.prototype;
  var FORMATS = ["code_128", "qr_code"];

  function norm(code) { return String(code == null ? "" : code).replace(/\s+/g, "").toUpperCase(); }
  /* the planned bottles a trip has used already */
  function used(items) {
    var out = {};
    (items || []).forEach(function (i) {
      if (i.kind === "sample" && i.state !== "attention") { var d = R.merged(i, items); if (d.planned_uid) { out[d.planned_uid] = i.item_id; } }
    });
    return out;
  }
  function match(code, pack, point, items) {
    var want = norm(code), hits = [];
    ((pack && pack.planned) || []).forEach(function (p) {
      var codes = (p.codes || []).concat([p.lab_id]);
      for (var i = 0; i < codes.length; i++) { if (want && norm(codes[i]) === want) { hits.push(p); return; } }
    });
    /* one text may name more than one bottle (kits made before numbering carried on): the free bottle of this point */
    var taken = used(items);
    var hit = hits.filter(function (h) { return (!point || h.point === point.uid) && !taken[h.uid]; })[0] || hits[0] || null;
    var here = point ? point.title : "this point";
    if (!hit) { return { ok: false, message: "This label is not one of this project's bottles. Use a bottle of this trip, or scan again." }; }
    if (point && hit.point !== point.uid) {
      var other = R.pointOf(pack, hit.point);
      return { ok: false, planned: hit, message: "This bottle was planned for " + (other ? other.title : "another point") + ", not " + here +
               ". Use the " + here + " bottle, or scan again." };
    }
    if (used(items)[hit.uid]) { return { ok: false, planned: hit, message: "This bottle is already saved for another sample on this trip." }; }
    return { ok: true, planned: hit, message: "" };
  }
  /* the bottles not yet used, by point: this point first, then by name */
  function pickList(pack, items, pointUid) {
    var u = used(items), groups = {}, order = [];
    ((pack && pack.planned) || []).forEach(function (p) {
      if (u[p.uid]) { return; }
      if (!groups[p.point]) { groups[p.point] = []; order.push(p.point); }
      groups[p.point].push(p);
    });
    return order.map(function (uid) {
      var pt = R.pointOf(pack, uid);
      return { point: uid, title: pt ? pt.title : "", bottles: groups[uid] };
    }).sort(function (a, b) {
      if (a.point === pointUid) { return -1; }
      if (b.point === pointUid) { return 1; }
      return a.title < b.title ? -1 : a.title > b.title ? 1 : 0;
    });
  }
  S.scan = { FORMATS: FORMATS, match: match, pickList: pickList, used: used, norm: norm };

  A.canScan = function (pack, point) {
    return pickList(pack, this.tripItems(), point && point.uid).length > 0;
  };
  /* what the card draws while a label is being read */
  A.scanBox = function (pack, point) {
    var sc = this.state.scanning;
    if (!sc) { return ""; }
    var esc = U.esc, h = '<div class="smp-group">';
    if (sc.camera) {
      h += '<video id="smp-camera" class="smp-camera" playsinline muted aria-label="The camera, reading the bottle label"></video>';
    }
    if (sc.note) { h += '<span class="smp-mut">' + esc(sc.note) + "</span>"; }
    h += '<span class="smp-lbl">Pick from this trip\'s bottles</span><div class="smp-list">';
    pickList(pack, this.tripItems(), point && point.uid).forEach(function (grp) {
      h += '<span class="smp-mut">' + esc(grp.title) + "</span>";
      grp.bottles.forEach(function (b) {
        h += '<button type="button" class="smp-row" data-act="scan-pick" data-uid="' + esc(b.uid) + '"><span class="smp-row-text"><b>' +
          esc(b.lab_id) + "</b>" + (b.client_sample_id ? '<span class="smp-mut">' + esc(b.client_sample_id) + "</span>" : "") + "</span></button>";
      });
    });
    h += '</div><label class="smp-lbl" for="smp-label">Or type the label</label>' +
      '<input id="smp-label" class="smp-search" type="text" autocomplete="off" autocapitalize="characters" data-input="label" value="' + esc(sc.typed || "") + '" />' +
      '<button type="button" class="btn btn-secondary smp-wide" data-act="scan-type">Use this label</button>' +
      '<button type="button" class="btn btn-secondary smp-wide" data-act="scan-cancel">Stop scanning</button></div>';
    return h;
  };
  A.useLabel = function (code) {
    var card = this.state.card, m = match(code, this.pack(), this.pointNow(), this.tripItems());
    this.stopCamera();
    this.state.scanning = null;
    if (m.ok) {
      card.planned = m.planned; card.created = null; card.refusal = "";
      if (m.planned.field_qc && R.qcKinds(this.pack()).some(function (k) { return k.kind === m.planned.field_qc; })) { card.field_qc = m.planned.field_qc; }
    } else {
      card.planned = null; card.refusal = m.message;
    }
    this.render();
    return m;
  };
  A.stopCamera = function () {
    var cam = this.camera;
    this.camera = null;
    if (cam && cam.stream && cam.stream.getTracks) { cam.stream.getTracks().forEach(function (t) { t.stop(); }); }
  };
  /* the camera and the browser's reader, when both are there */
  A.startCamera = function () {
    var self = this, d = this.d;
    if (!d.detector || !d.camera) { return Promise.resolve(false); }
    return Promise.resolve(d.detector(FORMATS)).then(function (det) {
      if (!det) { return false; }
      return d.camera().then(function (stream) {
        self.camera = { stream: stream, detector: det };
        self.state.scanning.camera = true; self.render();
        self.readFrame();
        return true;
      });
    }).then(null, function () {
      if (self.state.scanning) { self.state.scanning.note = "The camera could not be opened. Pick the bottle, or type its label."; self.render(); }
      return false;
    });
  };
  A.readFrame = function () {
    var self = this, cam = this.camera;
    if (!cam) { return; }
    var video = this.d.root.querySelector("#smp-camera");
    if (video && video.srcObject !== cam.stream) {
      video.srcObject = cam.stream;
      if (video.play) { try { video.play(); } catch (e) { /* the next frame tries */ } }
    }
    Promise.resolve(video ? cam.detector.detect(video) : []).then(function (codes) {
      if (!self.camera) { return; }
      if (codes && codes.length && codes[0].rawValue) { self.useLabel(codes[0].rawValue); return; }
      (self.d.setTimeout || setTimeout)(function () { self.readFrame(); }, 250);
    }, function () { (self.d.setTimeout || setTimeout)(function () { self.readFrame(); }, 250); });
  };
  A.acts.scan = function () {
    var c = this.state.card;
    if (!c) { return; }
    c.refusal = ""; c.planned = null;
    this.state.scanning = { camera: false, typed: "" };
    this.render();
    return this.startCamera();
  };
  A.acts["scan-pick"] = function (el) {
    var p = U.byId(this.pack().planned, "uid", el.getAttribute("data-uid"));
    return p ? this.useLabel(p.lab_id) : null;
  };
  A.acts["scan-type"] = function () { return this.useLabel((this.state.scanning && this.state.scanning.typed) || ""); };
  A.acts["scan-cancel"] = function () { this.stopCamera(); this.state.scanning = null; this.render(); };
  var typed = A.typed;
  A.typed = function (name, el) {
    if (name === "label" && this.state.scanning) { this.state.scanning.typed = el.value; return; }
    return typed.call(this, name, el);
  };
})(typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : globalThis));

/* ── the page starts once every part above is defined ────────────────── */
(function (g) {
  "use strict";
  var S = g.PFAS && g.PFAS.sampling;
  if (!S || typeof document === "undefined" || !document.getElementById || typeof module !== "undefined") { return; }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", function () { S.boot(document); }); }
  else { S.boot(document); }
})(typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : globalThis));
