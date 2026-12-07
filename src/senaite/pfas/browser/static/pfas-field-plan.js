/* pfas-field-plan.js -- the client project page (@@pfas-client-project): its
 * Overview, QAPP and Field plan tabs, and the lab's field parameters editor.
 *
 * It talks only to the field JSON views (pfas-field-plan-json,
 * pfas-field-point-json, pfas-field-people-json, pfas-field-params-json);
 * every request carries X-PFAS-Field: 1 and Content-Type: application/json.
 * What each screen posts is built by the pure functions at the top (state in,
 * body out); the drawing below only reads the state and edits it.
 *
 * ES5; runs in a browser and, with a fake fetch, under Node (tests/js). */
(function (global) {
  "use strict";

  var HEADERS = { "X-PFAS-Field": "1", "Content-Type": "application/json", "Accept": "application/json" };
  /* the one key a measurement's lower range is kept under (blank: absent) */
  var LOWER = "lower_range";

  var NAME_MAX = 100;                    /* the longest point name: field_contract.NAME_MAX, pinned by a test */

  /* ── pure: text, copies, lookups ───────────────────────────────────── */
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function copy(o) { return JSON.parse(JSON.stringify(o)); }
  function find(list, key, val) {
    for (var i = 0; i < (list || []).length; i++) { if (list[i][key] === val) { return list[i]; } }
    return null;
  }
  function wordsOf(list, key, val) { var f = find(list, key, val); return f ? f.words : val; }
  function nameOf(choices, id) { var p = find(choices.parameters, "id", id); return p ? p.name : id; }
  function isNumber(text) { return /^-?\d+(\.\d+)?$/.test(String(text).trim()); }

  /* ── pure: what a screen posts ─────────────────────────────────────── */
  function planBody(S) {
    var p = S.plan;
    return { project: S.project.uid, revision: S.revision, plan: {
      site: p.site, points: p.points.slice(), defaults: copy(p.defaults), analyses: copy(p.analyses),
      measurements: copy(p.measurements), field_qc: copy(p.field_qc), areas: copy(p.areas) } };
  }
  function pointBody(S, pt) {
    var f = pt.facts;
    return { project: S.project.uid, point: {
      uid: pt.uid, title: pt.title, sample_type: pt.sample_type, lat: pt.lat, lon: pt.lon,
      water_source: f.water_source || "", collection_method: f.collection_method || "", treatment: f.treatment || "",
      locations: (f.locations || []).map(function (l) {
        return { id: l.id || null, label: l.label, code: l.code, treatment: l.treatment, active: l.active !== false };
      }) } };
  }
  function problemsOf(S) {
    var out = [], seen = {};
    S.plan.measurements.forEach(function (m) {
      if (seen[m.parameter]) { out.push("Under Field measurements, " + nameOf(S.choices, m.parameter) + " is listed twice"); }
      seen[m.parameter] = true;
      if (m[LOWER] != null && !isNumber(m[LOWER])) {
        out.push("Field measurements: the lower range of " + nameOf(S.choices, m.parameter) + " must be a number");
      }
    });
    S.plan.field_qc.forEach(function (q) {
      var fr = find(S.choices.frequencies, "id", q.frequency);
      if (fr && fr.needs_n && !(q.n >= 1)) { out.push("Field QC: say how many samples one " + wordsOf(S.choices.field_qc_kinds, "kind", q.kind) + " covers"); }
    });
    return out;
  }
  function paramsBody(rows) {
    return { parameters: rows.map(function (r) {
      return { id: r.id, name: r.name, units: r.units.slice(), kind: r.kind, active: !!r.active };
    }) };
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
  function seg(name, label, items, value, attrs) {
    var h = '<div class="pfas-seg pfas-seg-sm is-fit" role="group" data-quiet="data-quiet" aria-label="' + esc(label) + '">';
    items.forEach(function (it) {
      h += '<button type="button" class="pfas-seg-item" data-act="seg" data-seg="' + name + '" data-value="' + esc(it.value) + '"' +
        (attrs || "") + ' aria-pressed="' + (it.value === value ? "true" : "false") + '">' + esc(it.words) + '</button>';
    });
    return h + "</div>";
  }
  function codeWords(list, code) {
    var f = find(list, "code", code);
    return f ? f.words + " · " + code : code;
  }
  function options(items, value, idKey, wordKey, blank) {
    var h = blank ? '<option value=""' + (value ? "" : ' selected="selected"') + ">" + esc(blank) + "</option>" : "";
    items.forEach(function (it) {
      h += '<option value="' + esc(it[idKey]) + '"' + (it[idKey] === value ? ' selected="selected"' : "") + ">" + esc(it[wordKey]) + "</option>";
    });
    return h;
  }
  function sw(field, label, on, attrs) {
    return '<label class="pfas-switch"><input type="checkbox" data-f="' + field + '" aria-label="' + esc(label) + '"' + (attrs || "") +
      (on ? ' checked="checked"' : "") + ' /><span class="pfas-switch-track"></span></label>';
  }
  function field(label, id, control) {
    return '<div class="pfas-form-field"><label for="' + id + '">' + esc(label) + "</label>" + control + "</div>";
  }
  function iconHtml(name, words) {
    var C = global.PFAS && global.PFAS.components;
    var svg = C && C.icon && C.icon.tip ? C.icon.tip(name, words) : "";
    return svg || '<span class="pfas-fp-flag">' + esc(words) + "</span>";
  }

  /* ── the controller ────────────────────────────────────────────────── */
  function mount(root, o) {
    var doFetch = o.fetch || (global.fetch ? global.fetch.bind(global) : null);
    var base = o.base || "";
    var S = { mode: o.mode || "project", tab: o.tab || "overview", loaded: false, error: "", problems: [], notice: "",
              conflict: false, saving: false, project: null, plan: null, choices: null, points: [], history: [],
              revision: 0, mayEdit: false, isLab: false, dirtyPlan: false, dirtyPts: {}, people: null, peopleMsg: "",
              params: null, paramsMsg: "", adding: false, addDraft: null, newKey: 0 };
    var api = { state: S };

    function call(path, query, body) {
      var url = base + "/@@" + path + (query ? "?" + query : "");
      var init = { method: body ? "POST" : "GET", credentials: "same-origin", headers: HEADERS };
      if (body) { init.body = JSON.stringify(body); }
      return doFetch(url, init).then(readAnswer, function () {
        return { ok: false, offline: true, status: 0, data: {}, message: OFFLINE };
      });
    }
    var q = function () { return "project=" + encodeURIComponent(o.project || ""); };

    /* loading */
    api.load = function () {
      if (S.mode === "parameters") {
        return call("pfas-field-params-json").then(function (r) {
          if (!r.ok) { S.error = r.message; } else { S.params = copy(r.data.parameters); S.error = ""; S.loaded = true; }
          draw();
        });
      }
      return call("pfas-field-plan-json", q()).then(function (r) {
        if (!r.ok) { S.error = r.message || "The plan could not be loaded."; draw(); return; }
        var d = r.data;
        S.project = d.project; S.plan = copy(d.plan); S.choices = d.choices; S.points = copy(d.points);
        S.history = d.history || []; S.revision = d.plan.revision; S.mayEdit = !!d.may_edit; S.isLab = !!d.is_lab;
        S.error = ""; S.dirtyPlan = false; S.dirtyPts = {}; S.loaded = true;
        draw();
        return call("pfas-field-people-json", q()).then(function (p) {
          if (p.ok) { S.people = p.data; draw(); }
        });
      });
    };

    /* editing: the state only, no redraw unless the shape of the screen changes */
    function dirty() { S.dirtyPlan = true; }
    function pointAt(i) { return S.points[Number(i)]; }
    function touch(pt) { S.dirtyPts[pt.uid] = true; }

    function onSeg(b) {
      var name = b.getAttribute("data-seg"), v = b.getAttribute("data-value"), i = b.getAttribute("data-i"), pt;
      if (name === "default_collection") { S.plan.defaults.collection_method = v; dirty(); }
      else if (name === "default_filtered") { S.plan.defaults.filtered = v; dirty(); }
      else if (name === "unit") { S.plan.measurements[Number(i)].unit = v; dirty(); }
      else if (name === "water_source") { pt = pointAt(i); pt.facts.water_source = v; touch(pt); }
      else if (name === "draft_source") { S.addDraft.water_source = v; }
      else if (name === "param_kind") { S.params[Number(i)].kind = v; }
      else { return; }
      draw();
    }

    function onField(el) {
      var f = el.getAttribute("data-f"), i = el.getAttribute("data-i"), j = el.getAttribute("data-j"), v = el.value, pt, m, qc, loc, fr, mt, cur;
      if (f === "site") { S.plan.site = v; dirty(); }
      else if (f === "method") {
        S.plan.analyses = S.plan.analyses.filter(function (a) { return a.sample_type !== i; });
        if (v) { S.plan.analyses.push({ sample_type: i, method: v }); }
        dirty();
      } else if (f === "lower") {
        m = S.plan.measurements[Number(i)];
        if (String(v).trim() === "") { delete m[LOWER]; } else { m[LOWER] = String(v).trim(); }
        dirty();
      } else if (f === "qc_kind") { S.plan.field_qc[Number(i)].kind = v; dirty(); }
      else if (f === "qc_frequency") {
        qc = S.plan.field_qc[Number(i)]; qc.frequency = v; fr = find(S.choices.frequencies, "id", v);
        qc.n = fr && fr.needs_n ? (qc.n || 10) : null; dirty(); draw();
      } else if (f === "qc_n") { S.plan.field_qc[Number(i)].n = v === "" ? null : Number(v); dirty(); }
      else if (f === "in_plan") {
        pt = pointAt(i); pt.in_plan = !!el.checked;
        S.plan.points = S.plan.points.filter(function (u) { return u !== pt.uid; });
        if (pt.in_plan) { S.plan.points.push(pt.uid); }
        dirty();
      } else if (f === "pt_method") { pt = pointAt(i); pt.facts.collection_method = v; touch(pt); }
      else if (f === "pt_treatment") { pt = pointAt(i); pt.facts.treatment = v; touch(pt); }
      else if (f === "loc_label" || f === "loc_code" || f === "loc_treatment") {
        pt = pointAt(i); loc = pt.facts.locations[Number(j)];
        loc[f.slice(4)] = v; touch(pt);
      } else if (f === "draft_title") { S.addDraft.title = v; }
      else if (f === "draft_type") { S.addDraft.sample_type = v; draw(); }
      else if (f === "staff" || f === "manager") { return togglePerson(el); }
      else if (f === "param_name") { S.params[Number(i)].name = v; }
      else if (f === "param_units") { cur = S.params[Number(i)]; cur.units = String(v).split(",").map(function (u) { return u.trim(); }).filter(Boolean); }
      else if (f === "param_active") { S.params[Number(i)].active = !!el.checked; }
    }

    function onAct(b) {
      var act = b.getAttribute("data-act"), i = Number(b.getAttribute("data-i")), j = Number(b.getAttribute("data-j")), pt, sel, choice;
      if (act === "tab") { S.tab = b.getAttribute("data-tab"); if (o.onTab) { o.onTab(S.tab); } draw(); }
      else if (act === "seg") { onSeg(b); }
      else if (act === "add-meas") {
        sel = root.querySelector('[data-f="new_param"]'); choice = find(S.choices.parameters, "id", sel && sel.value);
        if (choice) { S.plan.measurements.push({ parameter: choice.id, unit: choice.units[0] }); dirty(); draw(); }
      } else if (act === "rm-meas") { S.plan.measurements.splice(i, 1); dirty(); draw(); }
      else if (act === "add-qc") {
        S.plan.field_qc.push({ kind: unusedQc()[0].kind, frequency: S.choices.frequencies[0].id, n: null }); dirty(); draw();
      } else if (act === "rm-qc") { S.plan.field_qc.splice(i, 1); dirty(); draw(); }
      else if (act === "add-loc") {
        pt = pointAt(i);
        pt.facts.locations.push({ id: null, label: "", code: S.choices.locations[0] ? S.choices.locations[0].code : "",
                                  treatment: pt.facts.treatment || "N", active: true });
        touch(pt); draw();
      } else if (act === "off-loc" || act === "on-loc") {
        pt = pointAt(i);
        if (act === "off-loc" && !pt.facts.locations[j].id) { pt.facts.locations.splice(j, 1); }
        else { pt.facts.locations[j].active = act === "on-loc"; }
        touch(pt); draw();
      } else if (act === "add-point") {
        S.adding = true; S.addDraft = { title: "", sample_type: S.choices.sample_types[0] ? S.choices.sample_types[0].uid : "", water_source: "" }; draw();
      } else if (act === "cancel-point") { S.adding = false; S.addDraft = null; draw(); }
      else if (act === "make-point") { makePoint(); }
      else if (act === "save") { save(); }
      else if (act === "reload") { S.conflict = false; S.problems = []; S.notice = ""; api.load(); }
      else if (act === "save-params") { saveParams(); }
    }

    function unusedQc() {
      var used = S.plan.field_qc.map(function (q) { return q.kind; });
      return S.choices.field_qc_kinds.filter(function (k) { return used.indexOf(k.kind) < 0; });
    }

    /* an own point is created at once: its uid is the plan's to list */
    function makePoint() {
      var d = S.addDraft, t = find(S.choices.sample_types, "uid", d.sample_type);
      if (!d.title.trim()) { S.problems = ["Name the point"]; draw(); return Promise.resolve(); }
      var pt = { uid: null, title: d.title.trim(), sample_type: d.sample_type, lat: null, lon: null,
                 facts: { water_source: t && t.needs_source ? d.water_source : "", collection_method: S.plan.defaults.collection_method, treatment: "N", locations: [] } };
      return call("pfas-field-point-json", "", pointBody(S, pt)).then(function (r) {
        if (!r.ok) { S.problems = r.data.problems || [r.message]; draw(); return; }
        S.points.push(r.data.point); S.plan.points.push(r.data.point.uid);
        S.adding = false; S.addDraft = null; S.problems = []; dirty(); draw();
      });
    }

    /* Save: the changed points first, then the plan with its revision */
    function save() {
      var chain = Promise.resolve(true), found = problemsOf(S);
      if (S.saving) { return chain; }
      if (found.length) { S.problems = found; draw(); return chain; }
      S.saving = true; S.problems = []; S.notice = ""; S.conflict = false;
      S.points.forEach(function (pt) {
        if (!S.dirtyPts[pt.uid]) { return; }
        chain = chain.then(function (go) {
          if (!go) { return false; }
          return call("pfas-field-point-json", "", pointBody(S, pt)).then(function (r) {
            if (!r.ok) { S.problems = r.data.problems || [r.message]; return false; }
            S.points[S.points.indexOf(pt)] = r.data.point; delete S.dirtyPts[pt.uid]; return true;
          });
        });
      });
      return chain.then(function (go) {
        if (!go) { return false; }
        return call("pfas-field-plan-json", "", planBody(S)).then(function (r) {
          if (r.data && r.data.conflict) { S.conflict = true; S.problems = [r.message]; return false; }
          if (!r.ok) { S.problems = r.data.problems || [r.message]; return false; }
          S.revision = r.data.revision; S.plan.revision = r.data.revision; S.dirtyPlan = false; S.notice = "Field plan saved.";
          return true;
        });
      }).then(function (saved) {
        S.saving = false;
        if (saved) { return api.load().then(function () { S.notice = "Field plan saved."; draw(); }); }
        draw();
      });
    }

    function togglePerson(el) {
      var i = Number(el.getAttribute("data-i")), c = S.people.contacts[i], key = el.getAttribute("data-f") === "staff" ? "field_staff" : "qapp_manager";
      var body = { project: S.project.uid, contact: c.uid }, before = c[key];
      if (c[key] === !!el.checked) { return Promise.resolve(); }   /* input and change both fire */
      body[key] = !!el.checked; c[key] = !!el.checked; S.peopleMsg = "";
      return call("pfas-field-people-json", "", body).then(function (r) {
        if (r.ok && r.data.contact) { S.people.contacts[i] = r.data.contact; }
        else { c[key] = before; S.peopleMsg = r.message || "The change was refused."; }
        draw();
      });
    }

    function saveParams() {
      S.paramsMsg = "";
      return call("pfas-field-params-json", "", paramsBody(S.params)).then(function (r) {
        S.paramsMsg = r.ok ? "Field parameters saved." : (r.data.problems || [r.message]).join(" ");
        S.paramsOk = r.ok; draw();
      });
    }

    /* ── drawing ───────────────────────────────────────────────────── */
    function draw() {
      var h;
      if (S.error) { h = '<div class="alert alert-danger" role="alert">' + esc(S.error) + "</div>"; }
      else if (!S.loaded) { h = '<div class="pfas-empty">Loading</div>'; }
      else if (S.mode === "parameters") { h = paramsHtml(); }
      else { h = tabsHtml() + paneHtml(); }
      root.innerHTML = h;
      initComponents();
    }
    /* What is drawn here is made after the page's own init ran, so each
       component is started again on the new markup: the segmented controls
       (their pill and pressed state) first, whatever else init does; a
       segment drawn in a tab that was hidden is placed once it shows. */
    function initComponents() {
      var C = global.PFAS && global.PFAS.components;
      if (!C) { return; }
      var segs = root.querySelectorAll(".pfas-seg");
      function start() {
        for (var i = 0; i < segs.length; i++) {
          if (C.seg) { C.seg(segs[i]); }
          if (C.placePill) { C.placePill(segs[i]); }
        }
      }
      try { if (C.init) { C.init(root); } } catch (e) { /* the segments below still start */ }
      start();
      if (global.requestAnimationFrame) { global.requestAnimationFrame(start); }
    }

    function tabsHtml() {
      var tabs = [["overview", "Overview"], ["qapp", "QAPP"], ["field", "Field plan"]], h = '<nav class="pfas-seg pfas-seg-strip is-spaced" role="tablist" aria-label="Project sections">';
      tabs.forEach(function (t) {
        h += '<button type="button" class="pfas-seg-item" role="tab" data-act="tab" data-tab="' + t[0] + '" aria-selected="' + (S.tab === t[0] ? "true" : "false") + '">' + t[1] + "</button>";
      });
      return h + "</nav>";
    }

    function paneHtml() {
      var p = S.project, h = "";
      if (S.tab === "qapp") {
        h = '<div class="pfas-fp-card"><dl class="pfas-fp-facts"><dt>Document</dt><dd>' + esc(p.qapp_document_id || "None recorded") + "</dd></dl></div>";
        return '<div class="pfas-fp-pane" data-pane="qapp">' + h + "</div>";
      }
      if (S.tab === "field") { return '<div class="pfas-fp-pane" data-pane="field">' + fieldHtml() + "</div>"; }
      h = '<div class="pfas-fp-card"><h2>' + esc(p.title) + '</h2><dl class="pfas-fp-facts"><dt>Code</dt><dd>' + esc(p.code) +
        "</dd><dt>Status</dt><dd>" + esc(p.status) + "</dd><dt>Field plan</dt><dd>Revision " + esc(S.plan.revision) +
        (S.plan.updated_by ? ", saved by " + esc(S.plan.updated_by) + " " + esc(S.plan.updated_at) : "") + "</dd></dl></div>";
      return '<div class="pfas-fp-pane" data-pane="overview">' + h + "</div>";
    }

    function section(title, note, body) {
      return '<section class="pfas-fp-sec"><h3>' + esc(title) + "</h3>" + (note ? '<p class="pfas-muted">' + esc(note) + "</p>" : "") + body + "</section>";
    }

    function fieldHtml() {
      var ro = !S.mayEdit, h = "";
      h += '<p class="pfas-lead">Set once for the project. On the phone these come prefilled, so the sampler only taps.' +
           (ro ? " You can read this plan. The project’s QAPP managers change it." : "") + "</p>";
      h += section("Site", "", ro ? "<p>" + esc(S.plan.site || "None") + "</p>" :
        field("Project or site", "fp-site", '<input type="text" id="fp-site" class="pfas-input" data-f="site" value="' + esc(S.plan.site) + '" />'));
      h += section("Defaults", "", defaultsHtml(ro));
      h += section("Analyses to request", "The bottles and their preservation follow from the analyses ticked.", analysesHtml(ro));
      h += section("Field measurements", "The unit chosen here is the one the phone uses. A lower range is the lowest value the meter reads. Below it, the sampler taps Below range.", measurementsHtml(ro));
      h += section("Field QC expected", "", qcHtml(ro));
      h += section("Sample points", "The point name is the regulator’s point ID, not a sample ID.", pointsHtml(ro));
      if (S.people) { h += section("Field staff", "Who may record samples on the phone for this client.", peopleHtml()); }
      return h + footHtml(ro);
    }

    function defaultsHtml(ro) {
      var d = S.plan.defaults, c = S.choices;
      var cm = c.collection_methods.map(function (x) { return { value: x.code, words: x.words + " · " + x.code }; });
      var fl = c.filtered.map(function (x) { return { value: x.code, words: x.words + " · " + x.code }; });
      if (ro) { return "<p>Collection method: " + esc(codeWords(c.collection_methods, d.collection_method)) + "</p><p>Filtered: " + esc(codeWords(c.filtered, d.filtered)) + "</p>"; }
      return '<div class="pfas-form-row"><div class="pfas-form-field"><span class="pfas-fp-lab">Collection method</span>' +
        seg("default_collection", "Collection method", cm, d.collection_method) + '</div><div class="pfas-form-field"><span class="pfas-fp-lab">Filtered in the field</span>' +
        seg("default_filtered", "Filtered in the field", fl, d.filtered) + "</div></div>";
    }

    function analysesHtml(ro) {
      var h = "";
      S.choices.sample_types.forEach(function (t) {
        var cur = find(S.plan.analyses, "sample_type", t.uid), ms = S.choices.methods.filter(function (m) { return m.sample_types.indexOf(t.uid) >= 0; });
        h += '<div class="pfas-fp-row"><span class="pfas-fp-name">' + esc(t.title) + "</span>";
        if (ro) { h += "<span>" + esc(cur ? ((find(S.choices.methods, "id", cur.method) || {}).title || cur.method) : "None") + "</span>"; }
        else { h += '<select class="pfas-select" data-f="method" data-i="' + esc(t.uid) + '" aria-label="Method for ' + esc(t.title) + '">' + options(ms, cur ? cur.method : "", "id", "title", "None") + "</select>"; }
        h += "</div>";
      });
      return h || '<div class="pfas-empty is-boxed">No sample type has an EDD code yet.</div>';
    }

    function measurementsHtml(ro) {
      var h = "", free;
      if (!S.plan.measurements.length) { h += '<div class="pfas-empty is-boxed">There are no field measurements, so the phone skips the measurements step.</div>'; }
      S.plan.measurements.forEach(function (m, i) {
        var par = find(S.choices.parameters, "id", m.parameter), units = par ? par.units : [m.unit], low = m[LOWER] == null ? "" : m[LOWER];
        h += '<div class="pfas-fp-row" data-meas="' + esc(m.parameter) + '"><span class="pfas-fp-name">' + esc(par ? par.name : m.parameter) + "</span>";
        if (ro) { h += "<span>" + esc(m.unit) + (low !== "" ? ", lower range " + esc(low) : "") + "</span>"; }
        else {
          if (units.length > 1) { h += seg("unit", "Unit of " + (par ? par.name : m.parameter), units.map(function (u) { return { value: u, words: u }; }), m.unit, ' data-i="' + i + '"'); }
          else { h += '<span class="pfas-fp-unit">' + esc(m.unit) + "</span>"; }
          h += '<label class="pfas-fp-low"><span>Lower range</span><input type="number" step="any" class="pfas-input" data-f="lower" data-i="' + i + '" value="' + esc(low) + '" placeholder="Optional" aria-label="Lower range of ' + esc(par ? par.name : m.parameter) + '" /></label>';
          h += '<button type="button" class="btn-sm btn-secondary" data-act="rm-meas" data-i="' + i + '" aria-label="Remove ' + esc(par ? par.name : m.parameter) + '">Remove</button>';
        }
        h += "</div>";
      });
      if (!ro) {
        free = S.choices.parameters.filter(function (p) { return !find(S.plan.measurements, "parameter", p.id); });
        if (free.length) {
          h += '<div class="pfas-fp-add"><select class="pfas-select" data-f="new_param" aria-label="Measurement to add">' + options(free, "", "id", "name") +
               '</select><button type="button" class="btn-sm btn-secondary" data-act="add-meas">Add measurement</button></div>';
        }
      }
      return h;
    }

    function qcHtml(ro) {
      var h = "", c = S.choices;
      if (!S.plan.field_qc.length) { h += '<div class="pfas-empty is-boxed">No field QC samples are expected.</div>'; }
      S.plan.field_qc.forEach(function (q, i) {
        var fr = find(c.frequencies, "id", q.frequency), kind = wordsOf(c.field_qc_kinds, "kind", q.kind);
        h += '<div class="pfas-fp-row" data-qc="' + esc(q.kind) + '">';
        if (ro) { h += '<span class="pfas-fp-name">' + esc(kind) + "</span><span>" + esc(wordsOf(c.frequencies, "id", q.frequency)) + (q.n ? ", 1 per " + esc(q.n) + (q.n === 1 ? " sample" : " samples") : "") + "</span>"; }
        else {
          h += '<select class="pfas-select" data-f="qc_kind" data-i="' + i + '" aria-label="Kind of field QC">' + options(c.field_qc_kinds.filter(function (k) { return k.kind === q.kind || !find(S.plan.field_qc, "kind", k.kind); }), q.kind, "kind", "words") + "</select>" +
               '<select class="pfas-select" data-f="qc_frequency" data-i="' + i + '" aria-label="How often">' + options(c.frequencies, q.frequency, "id", "words") + "</select>";
          if (fr && fr.needs_n) { h += '<label class="pfas-fp-low"><span>1 per</span><input type="number" min="1" step="1" class="pfas-input" data-f="qc_n" data-i="' + i + '" value="' + esc(q.n == null ? "" : q.n) + '" aria-label="Samples covered by one" /><span>samples</span></label>'; }
          h += '<button type="button" class="btn-sm btn-secondary" data-act="rm-qc" data-i="' + i + '" aria-label="Remove ' + esc(kind) + '">Remove</button>';
        }
        h += "</div>";
      });
      if (!ro && unusedQc().length) { h += '<div class="pfas-fp-add"><button type="button" class="btn-sm btn-secondary" data-act="add-qc">Add field QC</button></div>'; }
      return h;
    }

    function pointsHtml(ro) {
      var h = "", c = S.choices;
      if (!S.points.length) { h += '<div class="pfas-empty is-boxed">This client has no sample points yet.</div>'; }
      S.points.forEach(function (pt, i) {
        var type = find(c.sample_types, "uid", pt.sample_type), f = pt.facts, needs = !!(type && type.needs_source);
        h += '<div class="pfas-fp-point" data-point="' + esc(pt.title) + '"><div class="pfas-fp-row">';
        h += ro ? '<span class="pfas-fp-name">' + esc(pt.title) + "</span><span>" + (pt.in_plan ? "In this plan" : "Not in this plan") + "</span>"
                : sw("in_plan", "In this plan: " + pt.title, pt.in_plan, ' data-i="' + i + '"') + '<span class="pfas-fp-name">' + esc(pt.title) + "</span>";
        h += "<span>" + esc(type ? type.title : "") + "</span>";
        if (f.needs_registration) { h += iconHtml("warn", "Needs registration"); }
        if (pt.position_bad) { h += iconHtml("warn", "The stored position isn't usable. Set it again"); }
        if (f.added_in_field) {
          h += '<span class="pfas-muted pfas-fp-added">Added in the field by ' + esc(f.added_in_field.by) + ", " + esc(f.added_in_field.at) + "</span>";
        }
        if (needs) {
          h += ro ? "<span>" + esc(f.water_source || "Source not set") + "</span>"
                  : seg("water_source", "Water source of " + pt.title, [{ value: "well", words: "Well" }, { value: "surface", words: "Surface" }], f.water_source, ' data-i="' + i + '"');
        }
        if (!ro) {
          h += '<select class="pfas-select" data-f="pt_method" data-i="' + i + '" aria-label="Collection method of ' + esc(pt.title) + '">' + options(c.collection_methods.map(function (x) { return { code: x.code, words: x.words + " · " + x.code }; }), f.collection_method, "code", "words", "Plan default") + "</select>" +
               '<select class="pfas-select" data-f="pt_treatment" data-i="' + i + '" aria-label="Treatment at ' + esc(pt.title) + '">' + options(c.treatments, f.treatment, "code", "words", "Not set") + "</select>";
        }
        h += "</div>" + locationsHtml(pt, i, ro) + "</div>";
      });
      if (!ro) { h += '<div class="pfas-fp-add"><button type="button" class="btn-sm btn-secondary" data-act="add-point">Add own point</button></div>' + (S.adding ? addPointHtml() : ""); }
      return h;
    }

    function locationsHtml(pt, i, ro) {
      var h = '<div class="pfas-fp-locs">', c = S.choices;
      (pt.facts.locations || []).forEach(function (l, j) {
        var at = ' data-i="' + i + '" data-j="' + j + '"', off = l.active === false;
        h += '<div class="pfas-fp-row pfas-fp-loc' + (off ? " is-off" : "") + '">';
        if (ro || off) { h += '<span class="pfas-fp-name">' + esc(l.label) + "</span><span>" + esc(codeWords(c.locations, l.code)) + ", " + esc(wordsOf(c.treatments, "code", l.treatment)) + (off ? ", inactive" : "") + "</span>"; }
        else {
          h += '<input type="text" class="pfas-input" data-f="loc_label"' + at + ' value="' + esc(l.label) + '" aria-label="Sample location of ' + esc(pt.title) + '" placeholder="Kitchen tap" />' +
               '<select class="pfas-select" data-f="loc_code"' + at + ' aria-label="Location code">' + options(c.locations.map(function (x) { return { code: x.code, words: x.words + " · " + x.code }; }), l.code, "code", "words") + "</select>" +
               '<select class="pfas-select" data-f="loc_treatment"' + at + ' aria-label="Before or after treatment">' + options(c.treatments, l.treatment, "code", "words") + "</select>";
        }
        if (!ro) { h += '<button type="button" class="btn-sm btn-secondary" data-act="' + (off ? "on-loc" : "off-loc") + '"' + at + ">" + (off ? "Reactivate" : (l.id ? "Deactivate" : "Remove")) + "</button>"; }
        h += "</div>";
      });
      if (!ro) { h += '<button type="button" class="btn-sm btn-secondary" data-act="add-loc" data-i="' + i + '">Add sample location</button>'; }
      return h + "</div>";
    }

    function addPointHtml() {
      var d = S.addDraft, t = find(S.choices.sample_types, "uid", d.sample_type), c = S.choices;
      return '<div class="pfas-modal open" id="pfas-fp-add"><div class="pfas-modal-box is-narrow" role="dialog" aria-modal="true" aria-labelledby="pfas-fp-add-h"><h2 id="pfas-fp-add-h">Add own point</h2>' +
        field("Point name", "fp-new-title", '<input type="text" id="fp-new-title" class="pfas-input" data-f="draft_title" maxlength="' + NAME_MAX + '" value="' + esc(d.title) + '" />') +
        field("Matrix", "fp-new-type", '<select id="fp-new-type" class="pfas-select" data-f="draft_type">' + options(c.sample_types, d.sample_type, "uid", "title") + "</select>") +
        (t && t.needs_source ? '<div class="pfas-form-field"><span class="pfas-fp-lab">Water source</span>' + seg("draft_source", "Water source", [{ value: "well", words: "Well" }, { value: "surface", words: "Surface" }], d.water_source) + "</div>" : "") +
        probsHtml() + '<div class="form-actions"><button type="button" class="btn btn-primary" data-act="make-point">Add point</button><button type="button" class="btn btn-secondary" data-act="cancel-point">Cancel</button></div></div></div>';
    }

    function peopleHtml() {
      var P = S.people, h = "";
      if (S.peopleMsg) { h += '<div class="alert alert-danger" role="alert">' + esc(S.peopleMsg) + "</div>"; }
      if (!P.contacts.length) { return h + '<div class="pfas-empty is-boxed">This client has no contacts yet.</div>'; }
      h += '<div class="pfas-fp-people">';
      P.contacts.forEach(function (c, i) {
        var at = ' data-i="' + i + '"';
        h += '<div class="pfas-fp-row" data-contact="' + esc(c.uid) + '"><span class="pfas-fp-name">' + esc(c.name) + '</span><span class="pfas-muted">' + esc(c.email) + "</span>";
        if (P.may_mark_staff) { h += '<label class="pfas-fp-low"><span>Field staff</span>' + sw("staff", "Field staff: " + c.name, c.field_staff, at) + "</label>"; }
        else { h += "<span>" + (c.field_staff ? "Field staff" : "") + "</span>"; }
        if (P.may_mark_manager) { h += '<label class="pfas-fp-low"><span>QAPP manager</span>' + sw("manager", "QAPP manager: " + c.name, c.qapp_manager, at) + "</label>"; }
        h += "</div>";
      });
      return h + "</div>";
    }

    function probsHtml() {
      if (!S.problems.length) { return ""; }
      return '<div class="alert alert-danger" role="alert"><ul>' + S.problems.map(function (p) { return "<li>" + esc(p) + "</li>"; }).join("") + "</ul></div>";
    }

    function footHtml(ro) {
      var h = "";
      if (S.notice) { h += '<div class="alert alert-success" role="status">' + esc(S.notice) + "</div>"; }
      if (!S.adding) { h += probsHtml(); }
      if (S.conflict) { h += '<div class="form-actions"><button type="button" class="btn btn-primary" data-act="reload">Reload the plan</button></div>'; }
      if (ro) { return h; }
      return h + '<div class="form-actions"><button type="button" class="btn btn-primary" data-act="save"' + (S.saving ? ' disabled="disabled"' : "") + '>Save field plan</button>' +
        '<button type="button" class="btn btn-secondary" data-act="reload">Cancel</button></div>';
    }

    function paramsHtml() {
      var h = '<p class="pfas-lead">The measurements a QAPP can ask the phone for. Units are what a plan may choose between, and an inactive parameter isn\'t offered.</p>';
      if (S.paramsMsg) { h += '<div class="alert ' + (S.paramsOk ? "alert-success" : "alert-danger") + '" role="status">' + esc(S.paramsMsg) + "</div>"; }
      h += '<div class="table-wrap"><table class="pfas-table" data-col-resize="fp-params"><thead><tr><th>Parameter</th><th>Units</th><th>Kind</th><th>Active</th></tr></thead><tbody>';
      S.params.forEach(function (r, i) {
        var at = ' data-i="' + i + '"';
        h += '<tr data-param="' + esc(r.id) + '"><td><input type="text" class="pfas-input" data-f="param_name"' + at + ' value="' + esc(r.name) + '" aria-label="Name of ' + esc(r.id) + '" /></td>' +
          '<td><input type="text" data-chips="list" data-f="param_units"' + at + ' value="' + esc(r.units.join(", ")) + '" aria-label="Units of ' + esc(r.name) + '" /></td><td>' +
          seg("param_kind", "Kind of " + r.name, [{ value: "reading", words: "Reading" }, { value: "water_level", words: "Water level" }], r.kind, at) + "</td><td>" + sw("param_active", "Active: " + r.name, r.active, at) + "</td></tr>";
      });
      return h + '</tbody></table></div><div class="form-actions"><button type="button" class="btn btn-primary" data-act="save-params">Save field parameters</button></div>';
    }

    /* ── events ────────────────────────────────────────────────────── */
    root.addEventListener("click", function (e) {
      var b = e.target && e.target.closest ? e.target.closest("[data-act]") : null;
      if (b && root.contains(b)) { onAct(b); }
    });
    function changed(e) {
      var el = e.target && e.target.closest ? e.target.closest("[data-f]") : null;
      if (el && root.contains(el)) { onField(el); }
    }
    root.addEventListener("input", changed);
    root.addEventListener("change", changed);

    api.draw = draw;
    api.ready = api.load();
    return api;
  }

  var FieldPlan = { mount: mount, planBody: planBody, pointBody: pointBody, paramsBody: paramsBody, LOWER: LOWER, readAnswer: readAnswer };
  if (typeof module !== "undefined" && module.exports) { module.exports = FieldPlan; }
  global.PFAS = global.PFAS || {};
  global.PFAS.fieldPlan = FieldPlan;

  /* the page: <div id="pfas-field-plan" data-*> */
  if (typeof document !== "undefined" && document.getElementById) {
    var start = function () {
      var el = document.getElementById("pfas-field-plan");
      if (!el || el.__mounted) { return; }
      el.__mounted = true;
      mount(el, { base: el.getAttribute("data-base") || "", project: el.getAttribute("data-project") || "",
                  tab: el.getAttribute("data-tab") || "overview", mode: el.getAttribute("data-mode") || "project",
                  onTab: function (t) { try { history.replaceState(null, "", "?project=" + encodeURIComponent(el.getAttribute("data-project") || "") + "&tab=" + t); } catch (e) { /* the address stays */ } } });
    };
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
  }
})(typeof window !== "undefined" ? window : globalThis);
