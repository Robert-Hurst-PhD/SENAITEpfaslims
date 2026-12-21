/* The extraction form designer: select, move, resize, add, remove and undo on a
   form's draft, redrawn through the shared stage renderer.

   The page holds the draft as one JSON definition. Every edit changes that
   definition in the page, marks the draft unsaved and asks the server to draw
   the selected stage again (render_stage, which writes nothing). Save draft is
   the only call that stores it.

   PFAS.formDesigner:
     model(definition, opts)  the edits, with no page: selection, moves, widths,
                              stages, the palette, one level of undo
     init(opts)               wires a designer page (#ef-layout)
   ES5; tested in node on tests/js/minidom.js. */
(function () {
  "use strict";
  var doc = document;

  /* The stage column's width at each preview: the viewport less the rail (72 px),
     the open panel (230 px, only above 1024 px), the guide's 220 px stage list
     (only above 1100 px) and the gutters and padding. */
  var CANVAS = { "desktop": 786, "tablet-l": 856, "tablet-p": 652 };
  var COMPACT = { "desktop": false, "tablet-l": true, "tablet-p": true };
  var NARROW = 1100;
  var SHARES = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60];
  var MIN_SHARE = 5, MAX_SHARE = 60, STEP = 5;
  var DEBOUNCE = 300;

  var BLOCK_OF = { sample_capture: "samples", member_column: "samples", reagent_role: "reagents", consumable: "consumables",
                   equipment: "equipment", confirmation: "checks", solutions: "solutions", pedigree: "pedigree" };
  var BLOCK_WORDS = { samples: "per-sample table", reagents: "reagents table", consumables: "consumables table",
                      equipment: "equipment list", checks: "checks", solutions: "solutions", pedigree: "pedigree" };
  /* the cells of a lot row, in drawn order: a lot table takes a width for each */
  var LOT_CELLS = [{ key: "lot", label: "Lot" }, { key: "left", label: "Stock left" },
                   { key: "qty", label: "Quantity used" }, { key: "total", label: "Total consumed" },
                   { key: "source", label: "Source" }, { key: "status", label: "Lot status" }];
  function isLotBlock(kind) { return kind === "reagents" || kind === "consumables"; }
  function lotCell(key) { return LOT_CELLS.some(function (c) { return c.key === key; }); }
  var CAPTURE_LABELS = { amount: "Sample amount", final_volume: "Final extract volume", spe_port: "SPE port" };
  var MEMBER_LABELS = { water_added: "Water added", ph: "pH", chlorine: "Chlorine check", is_volume: "IS volume", reading: "Reading" };

  var WORDS = {
    locked: "Needed for the results, so it can't be removed.",
    lockedMethod: "Required by the method, so it can't be removed.",
    stageLocked: "Move its locked values to another stage first.",
    lastStage: "A form needs at least one stage.",
    moveCapture: "Moving the amount capture moves the processing stage, and homogenisation with it.",
    sampleId: "Every table starts with Sample ID.",
    part: "Part of every stage.",
    saveFirst: "Save the draft first",
    capture: "A stage records one of Sample amount, Final volume and SPE port.",
    hasIt: "The form already has this column.",
    hasSolutions: "This stage already has it."
  };

  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function isInt(n) { return typeof n === "number" && n === Math.floor(n); }
  function hex8() {
    var s = "";
    while (s.length < 8) { s += Math.floor(Math.random() * 16).toString(16); }
    return s;
  }
  function freshId(prefix, taken) {
    var id;
    do { id = prefix + "_" + hex8(); } while (taken.indexOf(id) >= 0);
    return id;
  }
  function slug(label, taken) {
    var base = String(label || "item").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "item";
    var name = base, n = 2;
    while (taken.indexOf(name) >= 0) { name = base + "_" + n; n += 1; }
    return name;
  }
  function blockOf(f) { return BLOCK_OF[f.type] || ""; }

  /* a column's keys, as the per-sample table names them */
  function columnKeys(f) {
    if (f.type === "sample_capture") {
      return f.binding === "amount" ? ["amount", "amount_unit"] : (f.binding === "final_volume" ? ["final_volume_ml"] : [f.binding]);
    }
    if (f.type !== "member_column") { return []; }
    if (f.binding === "chlorine") { return ["chlorine_primary", "chlorine_secondary"]; }
    if (f.binding === "is_volume") { return ["is_volume:" + f.role]; }
    if (f.binding === "reading") { return ["reading:" + f.name]; }
    return [f.binding];
  }

  /* the stage's drawn units: a block's contiguous items, or one question */
  /* what a reading measures, and the one equipment label of the stage that fits it
     (stage_form.default_read_with); kinds = {label: "mass" | "volume"} from the page */
  var READ_BINDINGS = { water_added: "volume", is_volume: "volume", reading: "", amount: "", final_volume: "volume" };
  var MASS_UNITS = ["g", "mg", "kg"], VOLUME_UNITS = ["ml", "l", "ul", "\u00b5l", "\u03bcl"];
  function readable(f) {
    return !!f && ((f.type === "member_column" && (f.binding === "water_added" || f.binding === "is_volume" || f.binding === "reading")) ||
                   (f.type === "sample_capture" && (f.binding === "amount" || f.binding === "final_volume")));
  }
  function readKind(f) {
    var u;
    if (f.binding === "reading") {
      u = String(f.unit || "").toLowerCase();
      return MASS_UNITS.indexOf(u) >= 0 ? "mass" : (VOLUME_UNITS.indexOf(u) >= 0 ? "volume" : "");
    }
    return READ_BINDINGS[f.binding] || "";
  }
  /* the labels a reading can be read with: the stage's own, plus the type of each named
     item that measures when no label already answers its kind (stage_form.read_labels) */
  function readLabels(s, kinds) {
    var labels = ((s && s.equipment) || []).filter(function (l) { return l; }), have = {};
    labels.forEach(function (l) { if (kinds && kinds[l]) { have[kinds[l]] = true; } });
    ((s && s.equipment_items) || []).forEach(function (i) {
      var k = kinds && kinds[i.type];
      if (i.type && k && !have[k]) { labels.push(i.type); have[k] = true; }
    });
    return labels;
  }
  function defaultReadWith(f, labels, kinds) {
    if (!readable(f)) { return ""; }
    var kind = readKind(f), fits = (labels || []).filter(function (l) { return kinds && kinds[l] && (!kind || kinds[l] === kind); });
    return fits.length === 1 ? fits[0] : "";
  }

  function unitsOf(fields) {
    var units = [], last, kind;
    fields.forEach(function (f, i) {
      kind = blockOf(f);
      last = units[units.length - 1];
      if (kind && last && last.block === kind) { last.idx.push(i); } else { units.push({ block: kind, idx: [i] }); }
    });
    return units;
  }
  function rebuild(fields, units) {
    var out = [];
    units.forEach(function (u) { u.idx.forEach(function (i) { out.push(fields[i]); }); });
    return out;
  }

  /* ── the model ─────────────────────────────────────────────────────────── */
  function Model(definition, opts) {
    opts = opts || {};
    this.def = definition;
    this.original = JSON.stringify(definition);
    this.locked = opts.locked || {};        /* eid -> "results" | "method" */
    this.reasons = opts.reasons || {};
    this.readKinds = opts.readKinds || {};   /* equipment label -> "mass" | "volume" */      /* palette reasons from the method */
    this.stageId = opts.stageId || (definition.stages[0] && definition.stages[0].id) || "";
    this.selection = { kind: "form" };
    this.changes = [];                      /* words of what changed since the last save */
    this.undoState = null;
    this.pending = null;                    /* a move waiting for its second press */
    this.listeners = [];
    this.say = "";                          /* the last refusal's words */
  }
  var M = Model.prototype;

  M.onChange = function (fn) { this.listeners.push(fn); };
  M.fire = function (what) { var self = this; this.listeners.forEach(function (fn) { fn(self, what); }); };
  M.unsaved = function () { return JSON.stringify(this.def) !== this.original; };
  M.saved = function () { this.original = JSON.stringify(this.def); this.changes = []; this.undoState = null; this.fire("saved"); };
  M.reset = function () {
    this.def = JSON.parse(this.original);
    this.changes = []; this.undoState = null; this.pending = null;
    if (!this.stage()) { this.stageId = this.def.stages[0] ? this.def.stages[0].id : ""; }
    this.selection = { kind: "form" };
    this.fire("reset");
  };
  M.stage = function (id) {
    var want = id || this.stageId, i;
    for (i = 0; i < this.def.stages.length; i++) { if (this.def.stages[i].id === want) { return this.def.stages[i]; } }
    return null;
  };
  M.stageIndex = function (id) {
    var i;
    for (i = 0; i < this.def.stages.length; i++) { if (this.def.stages[i].id === id) { return i; } }
    return -1;
  };
  M.takenEids = function () {
    var out = [];
    this.def.stages.forEach(function (s) { (s.fields || []).forEach(function (f) { if (f.eid) { out.push(f.eid); } }); });
    return out;
  };
  M.field = function (eid) {
    var found = null;
    this.def.stages.forEach(function (s) { (s.fields || []).forEach(function (f) { if (f.eid === eid) { found = { stage: s, field: f }; } }); });
    return found;
  };
  M.lockOf = function (field) { return field && field.eid ? (this.locked[field.eid] || "") : ""; };
  M.refuse = function (words) { this.say = words; this.fire("say"); return false; };
  M.mark = function (what) { if (this.changes.indexOf(what) < 0) { this.changes.push(what); } };
  M.remember = function () { this.undoState = JSON.stringify(this.def); };
  M.undo = function () {
    if (!this.undoState) { return false; }
    this.def = JSON.parse(this.undoState);
    this.undoState = null;
    if (!this.stage()) { this.stageId = this.def.stages[0] ? this.def.stages[0].id : ""; }
    this.fire("undo");
    return true;
  };
  M.stageWords = function (stage) { return "stage " + (stage ? stage.order : ""); };

  M.select = function (sel) {
    this.selection = sel || { kind: "form" };
    this.say = "";
    if (sel && sel.stage && this.stage(sel.stage)) { this.stageId = sel.stage; }
    this.fire("select");
  };
  M.selectStage = function (id) {
    if (!this.stage(id)) { return; }
    this.stageId = id;
    this.selection = { kind: "stage", stage: id };
    this.fire("stage");
  };

  /* what the selection stands for in the stage's fields */
  M.target = function () {
    var s = this.stage(), sel = this.selection, fields, i;
    if (!s) { return null; }
    fields = s.fields || [];
    if (sel.kind === "element") {
      for (i = 0; i < fields.length; i++) { if (fields[i].eid === sel.eid) { return { stage: s, kind: "field", idx: [i] }; } }
    }
    if (sel.kind === "block") {
      var idx = [];
      fields.forEach(function (f, j) { if (blockOf(f) === sel.block) { idx.push(j); } });
      if (idx.length) { return { stage: s, kind: "block", block: sel.block, idx: idx }; }
    }
    if (sel.kind === "column") {
      for (i = 0; i < fields.length; i++) {
        if (columnKeys(fields[i]).indexOf(sel.col) >= 0) { return { stage: s, kind: "column", idx: [i], key: sel.col }; }
      }
    }
    return null;
  };

  M.moveSelected = function (delta) {
    var sel = this.selection, s, units, u, v, fields, t;
    if (sel.kind === "stage") { return this.moveStage(this.stageId, delta); }
    t = this.target();
    if (!t) { return false; }
    s = t.stage; fields = s.fields; units = unitsOf(fields);
    if (t.kind === "block") {
      u = this.unitIndex(units, t.idx[0]);
      v = u + delta;
      if (v < 0 || v >= units.length) { return false; }
      this.remember();
      units.splice(v, 0, units.splice(u, 1)[0]);
      s.fields = rebuild(fields, units);
      this.mark(this.stageWords(s) + " order"); this.fire("edit");
      return true;
    }
    var f = fields[t.idx[0]], kind = blockOf(f);
    u = this.unitIndex(units, t.idx[0]);
    if (!kind) {
      v = u + delta;
      if (v < 0 || v >= units.length) { return false; }
      this.remember();
      units.splice(v, 0, units.splice(u, 1)[0]);
      s.fields = rebuild(fields, units);
      this.mark(this.stageWords(s) + " order"); this.fire("edit");
      return true;
    }
    /* an item of a block moves inside it; the capture stays first in the per-sample table */
    var at = t.idx[0], to = at + delta, block = units[u].idx;
    if (to < block[0] || to > block[block.length - 1]) { return false; }
    if (f.type === "sample_capture" || fields[to].type === "sample_capture") { return false; }
    this.remember();
    var tmp = fields[at]; fields[at] = fields[to]; fields[to] = tmp;
    this.mark(this.stageWords(s) + (kind === "samples" ? " columns" : " order")); this.fire("edit");
    return true;
  };
  M.unitIndex = function (units, i) {
    var k;
    for (k = 0; k < units.length; k++) { if (units[k].idx.indexOf(i) >= 0) { return k; } }
    return -1;
  };

  /* the share of a per-sample column: 5 to 60 in steps of 5, or Auto (none) */
  M.shareOf = function (stage, key, block) {
    var cols = (((stage.blocks || {})[block || "samples"] || {}).columns) || {}, v = cols[key];
    return isInt(v) ? v : null;
  };
  M.setShare = function (key, share, stageId, block) {
    var s = this.stage(stageId), kind = block || "samples";
    if (!s || (kind !== "samples" && !(isLotBlock(kind) && lotCell(key)))) { return false; }
    s.blocks = s.blocks || {};
    s.blocks[kind] = s.blocks[kind] || {};
    var cols = s.blocks[kind].columns = s.blocks[kind].columns || {};
    if (share === null || share === "auto" || share === undefined) { delete cols[key]; } else {
      share = Math.max(MIN_SHARE, Math.min(MAX_SHARE, Math.round(share / STEP) * STEP));
      cols[key] = share;
    }
    if (!Object.keys(cols).length) {
      delete s.blocks[kind].columns;
      if (!Object.keys(s.blocks[kind]).length) { delete s.blocks[kind]; }
    }
    this.mark(this.stageWords(s) + " table widths");
    this.fire("edit");
    return share;
  };
  M.widen = function (delta) {
    var sel = this.selection, s = this.stage(), cur, next;
    if (sel.kind !== "column" || !s || sel.col === "sample_id" && false) { return false; }
    cur = this.shareOf(s, sel.col);
    if (cur === null) { next = delta > 0 ? MIN_SHARE : null; } else { next = cur + delta; if (next < MIN_SHARE) { next = null; } }
    if (next === null && cur === null) { return false; }
    if (next !== null && next > MAX_SHARE) { next = MAX_SHARE; }
    if (next === cur) { return false; }
    this.remember();
    this.setShare(sel.col, next);
    return true;
  };

  /* what Delete does on the selection: the words it refuses with, or the removal */
  M.remove = function () {
    var t = this.target(), sel = this.selection, s, words;
    if (sel.kind === "stage") { return this.removeStage(this.stageId); }
    if (sel.kind === "column" && sel.col === "sample_id") { return this.refuse(WORDS.sampleId); }
    if (!t) { return false; }
    s = t.stage;
    var self = this, blocked = null;
    t.idx.forEach(function (i) { var l = self.lockOf(s.fields[i]); if (l && !blocked) { blocked = l; } });
    if (blocked) { return this.refuse(blocked === "results" ? WORDS.locked : WORDS.lockedMethod); }
    this.remember();
    var drop = t.idx;
    s.fields = s.fields.filter(function (f, i) { return drop.indexOf(i) < 0; });
    if (t.kind === "block" && s.blocks) { delete s.blocks[t.block]; }
    this.selection = { kind: "stage", stage: s.id };
    words = this.stageWords(s) + " removed items";
    this.mark(words); this.fire("edit");
    return true;
  };

  /* ── stages ── */
  M.renumber = function () { this.def.stages.forEach(function (s, i) { s.order = i + 1; }); };
  M.addStage = function (name) {
    var ids = this.def.stages.map(function (s) { return s.id; });
    var stage = { id: freshId("s", ids), order: this.def.stages.length + 1, name: name || ("Stage " + (this.def.stages.length + 1)),
                  description: "", media: "", media_alt: "", fields: [], blocks: {} };
    this.remember();
    this.def.stages.push(stage);
    this.stageId = stage.id;
    this.selection = { kind: "stage", stage: stage.id };
    this.mark("stage added"); this.fire("edit");
    return stage;
  };
  M.renameStage = function (id, name) {
    var s = this.stage(id);
    if (!s || !String(name).trim()) { return false; }
    s.name = String(name).trim();
    this.mark(this.stageWords(s) + " name"); this.fire("edit");
    return true;
  };
  M.stageLocked = function (s) {
    var self = this;
    return (s.fields || []).some(function (f) { return !!self.lockOf(f); });
  };
  M.duplicateStage = function (id) {
    var i = this.stageIndex(id), self = this, taken = this.takenEids();
    if (i < 0) { return null; }
    var src = this.def.stages[i], copy = clone(src), ids = this.def.stages.map(function (s) { return s.id; });
    copy.id = freshId("s", ids);
    copy.name = src.name + " copy";
    /* a locked value is recorded once in the form: the copy takes the rest */
    copy.fields = copy.fields.filter(function (f) { return !self.lockOf(f); });
    copy.fields.forEach(function (f) { f.eid = freshId("e", taken); taken.push(f.eid); });
    this.remember();
    this.def.stages.splice(i + 1, 0, copy);
    this.renumber();
    this.stageId = copy.id;
    this.selection = { kind: "stage", stage: copy.id };
    this.mark("stage duplicated"); this.fire("edit");
    return copy;
  };
  M.moveStage = function (id, delta) {
    var i = this.stageIndex(id), j = i + delta;
    if (i < 0 || j < 0 || j >= this.def.stages.length) { return false; }
    this.remember();
    this.def.stages.splice(j, 0, this.def.stages.splice(i, 1)[0]);
    this.renumber();
    this.mark("stage order"); this.fire("edit");
    return true;
  };
  M.removeStage = function (id) {
    var i = this.stageIndex(id);
    if (i < 0) { return false; }
    if (this.def.stages.length < 2) { return this.refuse(WORDS.lastStage); }
    if (this.stageLocked(this.def.stages[i])) { return this.refuse(WORDS.stageLocked); }
    this.remember();
    this.def.stages.splice(i, 1);
    this.renumber();
    if (this.stageId === id) { this.stageId = this.def.stages[Math.min(i, this.def.stages.length - 1)].id; }
    this.selection = { kind: "form" };
    this.mark("stage removed"); this.fire("edit");
    return true;
  };

  /* A move of an element to another stage. Moving the amount capture moves the
     processing stage and homogenisation with it, so the first press only says
     so and the second does it. */
  M.moveToStage = function (eid, stageId, confirmed) {
    var at = this.field(eid), to = this.stage(stageId), fields, kind, self = this;
    if (!at || !to || at.stage.id === to.id) { return false; }
    var f = at.field, isCapture = f.type === "sample_capture" && f.binding === "amount";
    if (isCapture && !(confirmed || (this.pending && this.pending.eid === eid && this.pending.stage === stageId))) {
      this.pending = { eid: eid, stage: stageId };
      this.say = WORDS.moveCapture;
      this.fire("say");
      return "confirm";
    }
    this.pending = null;
    kind = blockOf(f);
    /* the per-sample table moves whole: its capture and columns stay together */
    var moving = kind === "samples" ? at.stage.fields.filter(function (g) { return blockOf(g) === "samples"; }) : [f];
    this.remember();
    at.stage.fields = at.stage.fields.filter(function (g) { return moving.indexOf(g) < 0; });
    if (kind === "samples" && at.stage.blocks && at.stage.blocks.samples) {
      to.blocks = to.blocks || {};
      to.blocks.samples = at.stage.blocks.samples;
      delete at.stage.blocks.samples;
    }
    fields = to.fields = to.fields || [];
    var last = -1;
    fields.forEach(function (g, i) { if (kind && blockOf(g) === kind) { last = i; } });
    var place = last >= 0 ? last + 1 : fields.length;
    moving.forEach(function (g, i) { fields.splice(place + i, 0, g); });
    this.mark("moved to " + this.stageWords(to)); this.fire("edit");
    return true;
  };

  /* ── adding ── */
  var QUESTIONS = [["text", "Text"], ["number", "Number"], ["date", "Date"], ["time", "Time"], ["datetime", "Date and time"],
                   ["textarea", "Long text"], ["checkbox", "Checkbox"], ["choice", "Choice"], ["section", "Section heading"]];
  var BOUND = [["reagent_role", "Reagent or standard lot"], ["consumable", "Consumable lot"], ["equipment", "Equipment"],
               ["confirmation", "Check to tick"], ["solutions", "Solutions made at this stage"]];
  var CAPTURES = [["amount", "Sample amount"], ["final_volume", "Final volume"], ["spe_port", "SPE port"]];
  var COLUMNS = [["water_added", "Water added"], ["ph", "pH"], ["chlorine", "Chlorine check"], ["is_volume", "IS volume"],
                 ["reading", "Reading"]];

  M.formHas = function (test) {
    var yes = false;
    this.def.stages.forEach(function (s) { (s.fields || []).forEach(function (f) { if (test(f)) { yes = true; } }); });
    return yes;
  };

  /* the palette for a stage: three groups, each item with the reason it is off, or "" */
  M.palette = function (stageId) {
    var s = this.stage(stageId), self = this, hasCapture = (s.fields || []).some(function (f) { return f.type === "sample_capture"; });
    var why = this.reasons || {};
    var groups = [{ title: "Questions", items: QUESTIONS.map(function (q) { return { id: q[0], label: q[1], off: "" }; }) },
                  { title: "Bound items", items: BOUND.map(function (b) {
                      var off = "";
                      if (b[0] === "solutions" && (s.fields || []).some(function (f) { return f.type === "solutions"; })) { off = WORDS.hasSolutions; }
                      return { id: b[0], label: b[1], off: off };
                    }) },
                  { title: "Per-sample columns", items: CAPTURES.map(function (c) {
                      var off = "";
                      if (hasCapture) { off = WORDS.capture; } else if (self.formHas(function (f) { return f.type === "sample_capture" && f.binding === c[0]; })) { off = WORDS.hasIt; }
                      return { id: "capture:" + c[0], label: c[1], off: off };
                    }).concat(COLUMNS.map(function (c) {
                      var off = "";
                      if (c[0] === "chlorine" || c[0] === "water_added") { off = why[c[0]] || ""; }
                      if (!off && c[0] !== "reading" && c[0] !== "is_volume" &&
                          self.formHas(function (f) { return f.type === "member_column" && f.binding === c[0]; })) { off = WORDS.hasIt; }
                      return { id: "column:" + c[0], label: c[1], off: off };
                    })) }];
    return groups;
  };

  M.add = function (itemId, stageId, role) {
    var s = this.stage(stageId), taken = this.takenEids(), names = [], f, kind, parts = itemId.split(":"), label;
    if (!s) { return null; }
    this.def.stages.forEach(function (st) { (st.fields || []).forEach(function (g) { if (g.name) { names.push(g.name); } }); });
    var eid = freshId("e", taken);
    if (parts[0] === "capture") {
      label = CAPTURE_LABELS[parts[1]];
      f = { name: slug(label, names), type: "sample_capture", binding: parts[1], label: label, eid: eid };
    } else if (parts[0] === "column") {
      label = MEMBER_LABELS[parts[1]];
      f = { name: slug(label, names), type: "member_column", binding: parts[1], eid: eid };
      if (parts[1] === "reading") { f.label = label; f.unit = ""; f.decimals = null; f.required = false; f.rows = "all"; }
      if (parts[1] === "is_volume") { f.role = role || ""; }
    } else {
      label = (QUESTIONS.concat(BOUND).filter(function (q) { return q[0] === parts[0]; })[0] || [0, "New item"])[1];
      f = { name: slug(label, names), type: parts[0], label: label, eid: eid };
    }
    if (readable(f)) {
      var link = defaultReadWith(f, readLabels(s, this.readKinds), this.readKinds);
      if (link) { f.read_with = link; }
    }
    kind = blockOf(f);
    s.fields = s.fields || [];
    var at = s.fields.length, sel = this.selection;
    if (sel.kind === "element" || sel.kind === "block" || sel.kind === "column") {
      var t = this.target();
      if (t && t.stage === s) { at = t.idx[t.idx.length - 1] + 1; }
    }
    if (kind) {
      var last = -1;
      s.fields.forEach(function (g, i) { if (blockOf(g) === kind) { last = i; } });
      if (last >= 0) { at = last + 1; } else if (at < s.fields.length) {
        /* a new block lands between units, never inside one */
        var units = unitsOf(s.fields), k = this.unitIndex(units, at - 1);
        at = k >= 0 ? units[k].idx[units[k].idx.length - 1] + 1 : at;
      }
    }
    this.remember();
    s.fields.splice(at, 0, f);
    if (kind && !(s.blocks && s.blocks[kind])) {
      s.blocks = s.blocks || {};
      s.blocks[kind] = {};
    }
    this.selection = { kind: "element", eid: eid, stage: s.id };
    this.mark(this.stageWords(s) + " added " + (BLOCK_WORDS[kind] || "question")); this.fire("edit");
    return f;
  };

  /* an edit from the tools panel */
  M.setStage = function (key, value) {
    var s = this.stage();
    if (!s) { return false; }
    s[key] = value;
    this.mark(this.stageWords(s) + " " + (key === "name" ? "name" : "text")); this.fire("edit");
    return true;
  };
  M.setField = function (eid, key, value) {
    var at = this.field(eid);
    if (!at) { return false; }
    if (value === "" || value === null || value === undefined) { delete at.field[key]; } else { at.field[key] = value; }
    this.mark(this.stageWords(at.stage) + " " + (key === "label" ? "labels" : "settings")); this.fire("edit");
    return true;
  };
  M.setBlock = function (kind, key, value) {
    var s = this.stage();
    if (!s) { return false; }
    s.blocks = s.blocks || {};
    var b = s.blocks[kind] = s.blocks[kind] || {};
    if (value === "" || value === null || value === undefined) { delete b[key]; } else { b[key] = value; }
    this.mark(this.stageWords(s) + " " + (key === "heading" || key === "help" ? "words" : "table layout")); this.fire("edit");
    return true;
  };
  /* the equipment a stage names from the pool: by UID, with a name, serial and type
     kept for the paper. `rows` are the pool's items that were ticked. */
  M.equipmentOf = function (stageId) { var s = this.stage(stageId); return s ? (s.equipment_items || []) : []; };
  M.setEquipment = function (rows, pool) {
    var s = this.stage();
    if (!s) { return false; }
    var inPool = {}, kept;
    (pool || []).forEach(function (g) { g.items.forEach(function (i) { inPool[i.uid] = true; }); });
    kept = (s.equipment_items || []).filter(function (i) { return !inPool[i.uid]; });   /* an item the pool no longer holds stays until removed */
    var next = kept.concat(rows.map(function (r) {
      return { uid: r.uid, name: r.name, serial: r.serial, type: r.type, unit_type: r.unit_type };
    }));
    if (JSON.stringify(next) === JSON.stringify(s.equipment_items || [])) { return false; }
    this.remember();
    if (next.length) { s.equipment_items = next; } else { delete s.equipment_items; }
    this.relink(s);
    this.mark(this.stageWords(s) + " equipment named"); this.fire("edit");
    return true;
  };
  /* a readable column with no "Read with" yet takes the one instrument that now fits it; a chosen value is never changed */
  M.relink = function (s) {
    var self = this;
    (s.fields || []).forEach(function (f) {
      if (!readable(f) || f.read_with) { return; }
      var link = defaultReadWith(f, readLabels(s, self.readKinds), self.readKinds);
      if (link) { f.read_with = link; }
    });
  };
  M.removeEquipment = function (uid) {
    var s = this.stage();
    if (!s || !(s.equipment_items || []).some(function (i) { return i.uid === uid; })) { return false; }
    this.remember();
    s.equipment_items = s.equipment_items.filter(function (i) { return i.uid !== uid; });
    if (!s.equipment_items.length) { delete s.equipment_items; }
    this.mark(this.stageWords(s) + " equipment named"); this.fire("edit");
    return true;
  };
  M.setFormText = function (value) {
    if (value === "normal") { delete this.def.text; this.def.text = "normal"; } else { this.def.text = value; }
    this.mark("text size"); this.fire("edit");
  };

  /* ── the page ──────────────────────────────────────────────────────────── */
  function $(sel, root) { return (root || doc).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || doc).querySelectorAll(sel)); }
  function text(el, words) { el.textContent = words; return el; }
  function make(tag, cls, words) {
    var e = doc.createElement(tag);
    if (cls) { e.className = cls; }
    if (words !== undefined) { e.textContent = words; }
    return e;
  }

  function Designer(opts) {
    this.opts = opts;
    this.root = opts.root || doc;
    this.timers = { set: opts.setTimeout || function (f, n) { return setTimeout(f, n); },
                    clear: opts.clearTimeout || function (t) { clearTimeout(t); } };
    this.post = opts.post || defaultPost;
    this.width = opts.width || "desktop";
    this.matrix = opts.matrix || "";
    this.methodId = opts.methodId || "";
    this.formId = opts.formId || "";
    this.stamp = opts.stamp || "";
    this.readOnly = !!opts.readOnly;
    this.pool = opts.pool || [];             /* the equipment pool, grouped by type */
    this.model = new Model(opts.definition, { locked: opts.locked, reasons: opts.reasons, stageId: opts.stageId, readKinds: opts.readKinds });
    this.timer = null;
    this.seq = 0;
  }
  var P = Designer.prototype;

  function defaultPost(action, params, done) {
    var form = $("#ef-form"), body = [], k, xhr = new XMLHttpRequest();
    params = params || {};
    params.action = action;
    params.method_id = params.method_id || (form ? form.querySelector("[name=method_id]").value : "");
    params._authenticator = form ? form.querySelector("[name=_authenticator]").value : "";
    for (k in params) { if (Object.prototype.hasOwnProperty.call(params, k)) { body.push(encodeURIComponent(k) + "=" + encodeURIComponent(params[k])); } }
    xhr.open("POST", form ? form.getAttribute("action") : "");
    xhr.setRequestHeader("Content-Type", "application/x-www-form-urlencoded");
    xhr.onload = function () { done(xhr.status, xhr.responseText); };
    xhr.onerror = function () { done(0, ""); };
    xhr.send(body.join("&"));
  }

  P.canvas = function () { return $("#ef-canvas", this.root); };
  P.tools = function () { return $("#ef-tools", this.root); };

  /* the unsaved line, and what is off until the draft is saved */
  P.paintUnsaved = function () {
    var m = this.model, un = m.unsaved(), line = $("[data-unsaved-for]", this.root), first = this.formId;
    if (line) {
      text(line, un ? "Unsaved changes in " + first + (m.changes.length ? ": " + m.changes.join(", ") : "") : "No unsaved changes");
      line.setAttribute("data-unsaved", un ? "true" : "false");
    }
    $$('#ef-preview-pdf, #ef-issue-sign, [data-modal-open="ef-issue"]', this.root).forEach(function (b) {
      if (un) {
        b.setAttribute("disabled", "disabled"); b.setAttribute("aria-disabled", "true"); b.title = WORDS.saveFirst;
      } else if (!b.hasAttribute("data-problems")) {
        b.removeAttribute("disabled"); b.removeAttribute("aria-disabled"); b.title = "";
      }
    });
    var save = $("#ef-save-draft", this.root);
    if (save) { if (un) { save.removeAttribute("disabled"); } else { save.setAttribute("disabled", "disabled"); } }
    var json = $("#ef-definition", this.root);
    if (json) { json.value = JSON.stringify(m.def); }
  };

  /* redraw the selected stage: debounced, one call after the last edit */
  P.schedule = function () {
    var self = this;
    if (this.timer !== null) { this.timers.clear(this.timer); }
    this.timer = this.timers.set(function () { self.timer = null; self.redraw(); }, DEBOUNCE);
  };
  P.redraw = function () {
    var self = this, m = this.model, seq = ++this.seq;
    if (!m.stage()) { return; }
    this.post("render_stage", {
      method_id: this.methodId, definition_json: JSON.stringify(m.def), stage_id: m.stageId,
      matrix: this.matrix, width: this.width
    }, function (status, html) {
      if (seq !== self.seq || status !== 200) { return; }
      var holder = doc.createElement("div"), frag;
      holder.innerHTML = html;
      frag = holder.querySelector("#ef-stage-fragment");
      if (!frag) { return; }
      var box = self.canvas();
      box.innerHTML = "";
      box.appendChild(frag);
      self.afterDraw();
    });
  };
  P.afterDraw = function () {
    var box = this.canvas(), self = this, stage = window.PFAS && window.PFAS.stage;
    box.setAttribute("data-preview", this.width);
    box.setAttribute("data-width", String(CANVAS[this.width]));
    $$("[data-element], [data-block], th[data-col], [data-part], [data-stage-text]", box).forEach(function (f) {
      f.setAttribute("tabindex", "0");
    });
    this.sortable();
    if (stage && stage.applyShares) { $$("table[data-form-layout]", box).forEach(function (t) { stage.applyShares(t); }); }
    this.paintSelection();
    void self;
  };
  P.paintSelection = function () {
    var box = this.canvas(), sel = this.model.selection;
    $$(".is-selected", box).forEach(function (n) { n.classList.remove("is-selected"); n.removeAttribute("aria-current"); });
    var hit = null;
    if (sel.kind === "element") { hit = $('[data-element="' + sel.eid + '"]', box); }
    if (sel.kind === "block") { hit = $('[data-block="' + sel.block + '"]', box); }
    if (sel.kind === "column") { hit = $('th[data-col="' + sel.col + '"]', box); }
    if (sel.kind === "stage") {
      $$("[data-stage-text]", box).forEach(function (n) { n.classList.add("is-selected"); n.setAttribute("aria-current", "true"); });
    }
    if (hit) { hit.classList.add("is-selected"); hit.setAttribute("aria-current", "true"); }
    $$("[data-stage-row]", this.root).forEach(function (r) { r.classList.toggle("is-viewing", r.getAttribute("data-stage-row") === this.model.stageId); }, this);
  };

  /* the tools panel: the section that fits the selection, its values filled in */
  P.paintTools = function () {
    var t = this.tools(), m = this.model, sel = m.selection, show = "form", s = m.stage(), at = null, fieldType = "", kind = "";
    if (!t) { return; }
    if (sel.kind === "stage") { show = "stage"; }
    if (sel.kind === "element") {
      at = m.field(sel.eid);
      fieldType = at ? at.field.type : "";
      show = at && BLOCK_OF[fieldType] ? "item" : "question";
      if (at && (fieldType === "member_column" || fieldType === "sample_capture")) { show = "column"; }
    }
    if (sel.kind === "block") { show = "block"; kind = sel.block; }
    if (sel.kind === "column") { show = sel.col === "sample_id" ? "sample_id" : "column"; }
    if (sel.kind === "part") { show = "part"; }
    $$("[data-tools-for]", t).forEach(function (sec) {
      if (sec.getAttribute("data-tools-for") === show) { sec.removeAttribute("hidden"); } else { sec.setAttribute("hidden", "hidden"); }
    });
    var sec = $('[data-tools-for="' + show + '"]', t);
    var say = $("#ef-tools-say", t);
    if (say) { if (m.say) { text(say, m.say); say.removeAttribute("hidden"); } else { text(say, ""); say.setAttribute("hidden", "hidden"); } }
    if (!sec) { return; }
    function put(name, value) {
      $$('[data-tool="' + name + '"]', sec).forEach(function (c) {
        if (c.classList.contains("pfas-seg")) {
          $$(".pfas-seg-item", c).forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-value") === String(value || "") ? "true" : "false"); });
        } else if (c.type === "checkbox") { c.checked = !!value; } else { c.value = value === undefined || value === null ? "" : value; }
      });
    }
    if (show === "form") { put("text", m.def.text || "normal"); }
    if (show === "stage" && s) { put("stage_name", s.name); put("stage_description", s.description || ""); }
    if (show === "question" && at) {
      var caps = (this.opts.caps || {})[fieldType] || [];
      $$("[data-cap]", sec).forEach(function (n) {
        if (caps.indexOf(n.getAttribute("data-cap")) >= 0) { n.removeAttribute("hidden"); } else { n.setAttribute("hidden", "hidden"); }
      });
      put("label", at.field.label); put("help", at.field.help); put("required", at.field.required);
      put("min", at.field.min); put("max", at.field.max); put("pattern", at.field.pattern); put("message", at.field.message);
      put("display", at.field.display); put("width", at.field.width); put("text", at.field.text || "");
    }
    if (show === "item" && at) {
      put("item_label", at.field.label);
      var lock = m.lockOf(at.field), lockLine = $("#ef-i-lock", sec);
      if (lockLine) { text(lockLine, lock === "results" ? WORDS.locked : (lock ? WORDS.lockedMethod : "")); }
    }
    if (show === "block" && s) {
      var b = (s.blocks || {})[kind] || {};
      put("heading", b.heading); put("block_help", b.help); put("text", b.text || ""); put("size", b.size || "fit"); put("rows", b.rows || "normal");
      $$("[data-cap]", sec).forEach(function (n) {
        var cap = n.getAttribute("data-cap"), on = kind === "samples" || cap === "size" || cap === "rows" && kind !== "samples" && false;
        if (cap === "size" || cap === "rows") { on = kind === "samples"; }
        if (cap === "columns") { on = kind === "samples" || isLotBlock(kind); }
        if (on) { n.removeAttribute("hidden"); } else { n.setAttribute("hidden", "hidden"); }
      });
      this.paintColumns(sec, kind);
    }
    if (show === "column" && s) {
      var key = sel.kind === "column" ? sel.col : columnKeys(at.field)[0], el = at ? at.field : null;
      if (!el) {
        var t2 = m.target();
        el = t2 ? s.fields[t2.idx[0]] : null;
      }
      put("column_heading", el ? el.label : ""); put("share", m.shareOf(s, key));
      var isReading = el && el.type === "member_column" && el.binding === "reading";
      var canRead = readable(el);
      $$("[data-cap=readable]", sec).forEach(function (n) { if (canRead) { n.removeAttribute("hidden"); } else { n.setAttribute("hidden", "hidden"); } });
      $$('[data-tool="read_with"]', sec).forEach(function (sel2) {
        var labels = readLabels(s, m.readKinds), cur = el ? (el.read_with || "") : "";
        if (cur && labels.indexOf(cur) < 0) { labels.push(cur); }
        sel2.innerHTML = "";
        [""].concat(labels).forEach(function (l) {
          var o = doc.createElement("option"); o.value = l; o.textContent = l || "Not linked"; sel2.appendChild(o);
        });
        sel2.value = cur;
      });
      $$("[data-cap=reading]", sec).forEach(function (n) { if (isReading) { n.removeAttribute("hidden"); } else { n.setAttribute("hidden", "hidden"); } });
      if (isReading) {
        put("unit", el.unit); put("decimals", el.decimals); put("column_min", el.min); put("column_max", el.max);
        put("column_required", el.required); put("column_rows", el.rows || "all");
      }
      var cl = $("#ef-c-lock", sec);
      if (cl) { text(cl, el && m.lockOf(el) ? WORDS.locked : ""); }
      sec.setAttribute("data-col", key);
    }
  };
  /* the per-sample table's columns, each with its width stepper */
  P.paintColumns = function (sec, kind) {
    var m = this.model, s = m.stage(), box = $("#ef-b-columns", sec), self = this;
    if (!box || !s) { return; }
    box.innerHTML = "";
    if (isLotBlock(kind)) {
      LOT_CELLS.forEach(function (c) {
        var row = make("div", "ef-col-row"), label = make("span", "", c.label), inp = make("input", "pfas-input"), cur = m.shareOf(s, c.key, kind);
        inp.type = "number"; inp.setAttribute("min", "5"); inp.setAttribute("max", "60"); inp.setAttribute("step", "5");
        inp.setAttribute("aria-label", "Width of " + c.label);
        inp.value = cur === null ? "" : cur;
        inp.setAttribute("data-col-share", c.key);
        inp.addEventListener("change", function () {
          m.remember();
          m.setShare(c.key, inp.value === "" ? null : Number(inp.value), undefined, kind);
          self.afterEdit();
        });
        row.appendChild(label); row.appendChild(inp);
        box.appendChild(row);
      });
      return;
    }
    var seen = [];
    (s.fields || []).forEach(function (f) {
      columnKeys(f).forEach(function (key) {
        if (seen.indexOf(key) >= 0) { return; }
        seen.push(key);
        var row = make("div", "ef-col-row"), label = make("span", "", f.label || MEMBER_LABELS[f.binding] || key);
        var inp = make("input", "pfas-input");
        inp.type = "number"; inp.setAttribute("min", "5"); inp.setAttribute("max", "60"); inp.setAttribute("step", "5");
        inp.setAttribute("aria-label", "Width of " + (f.label || key));
        var cur = m.shareOf(s, key);
        inp.value = cur === null ? "" : cur;
        inp.setAttribute("data-col-share", key);
        inp.addEventListener("change", function () {
          m.remember();
          m.setShare(key, inp.value === "" ? null : Number(inp.value));
          self.afterEdit();
        });
        row.appendChild(label); row.appendChild(inp);
        box.appendChild(row);
      });
    });
  };

  /* the stage list, as rows, and a select above the canvas when the window is narrow */
  P.paintStages = function () {
    var list = $("#ef-stage-list", this.root), m = this.model, self = this;
    if (list) {
      list.innerHTML = "";
      m.def.stages.forEach(function (s) {
        var li = make("li", s.id === m.stageId ? "is-viewing" : ""), grip = make("span", "grip"), a = make("button", "stage-item"),
            dots = make("button", "ef-dots", "");
        li.setAttribute("data-stage-row", s.id);
        grip.setAttribute("aria-hidden", "true");
        a.type = "button";
        a.appendChild(make("span", "stage-name", s.name));
        a.addEventListener("click", function () { m.selectStage(s.id); });
        /* the three dots are the drawn mark (icons.py "more"); the words alone without the page's drawings */
        var I = window.PFAS && window.PFAS.components && window.PFAS.components.icon, mark = I ? I.svg("more", {}) : "";
        if (mark) { dots.innerHTML = mark; } else { dots.textContent = "More"; }
        dots.type = "button"; dots.setAttribute("aria-label", "Stage actions"); dots.setAttribute("aria-haspopup", "menu");
        dots.addEventListener("click", function (e) { e.stopPropagation(); self.stageMenu(s.id, { anchor: dots, opener: dots }); });
        li.addEventListener("contextmenu", function (e) { e.preventDefault(); self.stageMenu(s.id, { x: e.clientX, y: e.clientY, opener: li }); });
        li.appendChild(grip); li.appendChild(a); li.appendChild(dots);
        list.appendChild(li);
      });
    }
    this.paintStageSelect();
  };
  P.narrow = function () { return (window.innerWidth || 1400) < NARROW; };
  P.paintStageSelect = function () {
    var m = this.model, host = $("#ef-stage-select-host", this.root), self = this, sel;
    if (!host) { return; }
    host.innerHTML = "";
    if (!this.narrow()) { return; }
    sel = make("select", "pfas-select");
    sel.id = "ef-stage-select";
    sel.setAttribute("aria-label", "Stage");
    m.def.stages.forEach(function (s) {
      var o = make("option", "", s.name);
      o.value = s.id;
      if (s.id === m.stageId) { o.setAttribute("selected", "selected"); }
      sel.appendChild(o);
    });
    sel.addEventListener("change", function () { m.selectStage(sel.value); });
    host.appendChild(sel);
    void self;
  };

  /* menus: the component's menu when the page has it */
  /* every item a designer menu draws carries a stable action id (data-action on its button), so a tool
   * clicks it without reading its words */
  function actionId(label) {
    return String(label || "").toLowerCase().split("...").join("").replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "").replace(/-+$/, "");
  }
  P.openMenu = function (items, at) {
    var menu = window.PFAS && window.PFAS.components && window.PFAS.components.menu;
    var tagged = false;
    items.forEach(function (it) {
      if (it.sep || it.id) { return; }
      it.action = it.action || actionId(it.label);
      it.id = it.action;
      tagged = true;
    });
    this.lastMenu = items;
    if (menu && menu.open) { menu.open(items, at || {}); }
    if (tagged) {
      $$(".pfas-menu-item[data-id]").forEach(function (b) {
        if (!b.hasAttribute("data-action")) { b.setAttribute("data-action", b.getAttribute("data-id")); }
      });
    }
  };
  P.stageMenu = function (id, at) {
    var m = this.model, self = this, ro = this.readOnly;
    this.openMenu([
      { label: "Rename", disabled: ro, act: function () { var n = window.prompt ? window.prompt("Stage name", (m.stage(id) || {}).name) : null; if (n) { m.renameStage(id, n); } } },
      { label: "Duplicate", disabled: ro, act: function () { m.duplicateStage(id); } },
      { label: "Move up", disabled: ro, act: function () { m.moveStage(id, -1); } },
      { label: "Move down", disabled: ro, act: function () { m.moveStage(id, 1); } },
      { sep: true },
      { label: "Remove", disabled: ro, act: function () { if (!m.removeStage(id)) { self.say(); } } }
    ], at);
  };
  P.say = function () { this.paintTools(); };
  P.frameMenu = function (at) {
    var m = this.model, self = this, ro = this.readOnly, col = m.selection.kind === "column";
    var items = [
      { label: "Move up", disabled: ro, act: function () { m.moveSelected(-1); } },
      { label: "Move down", disabled: ro, act: function () { m.moveSelected(1); } }
    ];
    if (col) {
      items.push({ label: "Wider", disabled: ro, act: function () { m.widen(STEP); } });
      items.push({ label: "Narrower", disabled: ro, act: function () { m.widen(-STEP); } });
    }
    items.push({ label: "Move to stage...", disabled: ro, act: function () { self.moveDialog(); } });
    items.push({ label: "Add after this...", disabled: ro, act: function () { self.addDialog(); } });
    items.push({ sep: true });
    items.push({ label: "Remove", disabled: ro, act: function () { self.removeSelected(); } });
    this.openMenu(items, at);
  };

  /* dialogs built here: a centred .pfas-modal, one at a time */
  P.dialog = function (id, title, body) {
    var old = doc.getElementById(id), modal, box;
    if (old && old.parentNode) { old.parentNode.removeChild(old); }
    modal = make("div", "pfas-modal"); modal.id = id;
    box = make("div", "pfas-modal-box is-narrow");
    box.appendChild(make("h2", "", title));
    box.appendChild(body);
    var actions = make("div", "form-actions is-end"), close = make("button", "btn btn-secondary", "Cancel");
    close.type = "button";
    close.addEventListener("click", function () { modal.classList.remove("open"); });
    actions.appendChild(close); box.appendChild(actions);
    modal.appendChild(box);
    doc.body.appendChild(modal);
    modal.classList.add("open");
    return modal;
  };
  P.addDialog = function () {
    var m = this.model, self = this, body = make("div", "ef-palette"), modal;
    m.palette(m.stageId).forEach(function (g) {
      body.appendChild(make("h4", "", g.title));
      g.items.forEach(function (it) {
        var b = make("button", "btn-sm btn-secondary ef-add-item", it.label);
        b.type = "button";
        b.setAttribute("data-add", it.id);
        if (it.off) {
          b.setAttribute("disabled", "disabled"); b.setAttribute("aria-disabled", "true");
          body.appendChild(b);
          body.appendChild(make("span", "pfas-muted ef-add-why", it.off));
          return;
        }
        b.addEventListener("click", function () {
          var role = "";
          if (it.id === "column:is_volume") {
            var roles = (m.stage().fields || []).filter(function (f) { return f.type === "reagent_role"; });
            role = roles.length ? roles[0].label : "";
          }
          m.add(it.id, m.stageId, role);
          modal.classList.remove("open");
        });
        body.appendChild(b);
      });
    });
    modal = this.dialog("ef-add", "Add", body);
    return modal;
  };
  /* Add equipment: the pool grouped by type; ticked items are named on the stage */
  P.equipmentDialog = function () {
    var m = this.model, self = this, body = make("div", "ef-palette ef-eq-list"), modal, named = {}, boxes = [], n = 0;
    (m.equipmentOf(m.stageId)).forEach(function (i) { named[i.uid] = true; });
    if (!this.pool.length) { body.appendChild(make("p", "pfas-muted", "The equipment pool is empty. Add equipment under Equipment first.")); }
    this.pool.forEach(function (g) {
      var grp = make("div", "ef-eq-group");
      grp.appendChild(make("h4", "", g.type));
      g.items.forEach(function (it) {
        var id = "ef-eq-" + (n++), row = make("div", "eq-field ef-eq-row"), lab = make("div", "pfas-check"), cb = make("input"),
            name = make("label", "", it.name + " · S/N " + it.serial);
        cb.type = "checkbox"; cb.value = it.uid; cb.id = id; name.setAttribute("for", id);
        if (named[it.uid]) { cb.setAttribute("checked", "checked"); cb.checked = true; }
        if (!it.usable) { cb.setAttribute("disabled", "disabled"); row.setAttribute("aria-disabled", "true"); }
        lab.appendChild(cb); lab.appendChild(name);
        row.appendChild(lab);
        row.appendChild(make("span", "pfas-muted", (it.reason || (it.usable ? "Usable" : "Not usable")) + (it.units.length ? " · " + it.units.join(", ") : "")));
        row.setAttribute("data-find", (it.name + " " + it.serial + " " + g.type).toLowerCase());
        grp.appendChild(row);
        boxes.push([cb, it]);
      });
      body.appendChild(grp);
    });
    modal = this.dialog("ef-equipment", "Add equipment", body);
    /* the title and the filter stay at the top and the buttons at the bottom while the list scrolls */
    var box = modal.querySelector(".pfas-modal-box"), find = make("input", "pfas-input ef-eq-find");
    box.classList.add("ef-eq-box");
    find.type = "search"; find.placeholder = "Filter by name, serial number or type"; find.setAttribute("aria-label", "Filter the equipment pool");
    find.addEventListener("input", function () {
      var q = find.value.trim().toLowerCase();
      $$(".ef-eq-group", body).forEach(function (grp) {
        var any = false;
        $$(".ef-eq-row", grp).forEach(function (row) {
          var show = !q || (row.getAttribute("data-find") || "").indexOf(q) >= 0;
          if (show) { row.removeAttribute("hidden"); any = true; } else { row.setAttribute("hidden", "hidden"); }
        });
        if (any) { grp.removeAttribute("hidden"); } else { grp.setAttribute("hidden", "hidden"); }
      });
    });
    box.insertBefore(find, body);
    var actions = modal.querySelector(".form-actions"), ok = make("button", "btn btn-primary", "Done");
    ok.type = "button";
    ok.addEventListener("click", function () {
      var rows = boxes.filter(function (b) { return b[0].checked; }).map(function (b) { return b[1]; });
      m.setEquipment(rows, self.pool);
      modal.classList.remove("open");
    });
    if (actions) { actions.insertBefore(ok, actions.firstChild); }
    return modal;
  };
  P.equipmentMenu = function (uid, at) {
    var m = this.model, ro = this.readOnly;
    this.openMenu([{ label: "Remove", disabled: ro, act: function () { m.removeEquipment(uid); } }], at);
  };
  P.moveDialog = function () {
    var m = this.model, sel = m.selection, body = make("div", "ef-move"), modal, self = this;
    var eid = sel.kind === "element" ? sel.eid : null;
    if (!eid) {
      var t = m.target();
      eid = t && m.stage().fields[t.idx[0]] ? m.stage().fields[t.idx[0]].eid : null;
    }
    m.def.stages.forEach(function (s) {
      if (s.id === m.stageId) { return; }
      var b = make("button", "btn-sm btn-secondary", s.name);
      b.type = "button";
      b.addEventListener("click", function () {
        var r = m.moveToStage(eid, s.id);
        if (r === "confirm") { self.paintTools(); return; }
        modal.classList.remove("open");
      });
      body.appendChild(b);
    });
    modal = this.dialog("ef-move", "Move to stage", body);
    return modal;
  };

  P.removeSelected = function () {
    var m = this.model, ok = m.remove();
    if (!ok) { this.paintTools(); return; }
    this.toast("Removed.");
  };
  P.toast = function (words) {
    var box = $("#ef-toast", this.root) || make("div", "pfas-toast"), self = this, undo = make("button", "btn btn-sm pfas-toast-undo", "Undo");
    box.id = "ef-toast";
    box.innerHTML = "";
    box.setAttribute("role", "status");
    box.appendChild(make("span", "", words));
    undo.type = "button";
    undo.addEventListener("click", function () { self.model.undo(); if (box.parentNode) { box.parentNode.removeChild(box); } });
    box.appendChild(undo);
    if (!box.parentNode) { (this.canvas() || doc.body).parentNode.appendChild(box); }
  };

  /* every edit: unsaved, redrawn, the panels repainted */
  P.afterEdit = function () {
    this.paintUnsaved();
    this.paintStages();
    this.paintTools();
    this.schedule();
  };

  function closest(node, sel) {
    var n = node;
    while (n && n !== doc && n.nodeType === 1) {
      if (n.matches ? n.matches(sel) : (n.hasAttribute && n.hasAttribute(sel.replace(/[\[\]]/g, "")))) { return n; }
      n = n.parentNode;
    }
    return null;
  }

  /* the selection a click or key lands on */
  function selectionAt(target) {
    var n = target;
    while (n && n !== doc && n.nodeType === 1) {
      if (n.hasAttribute && n.hasAttribute("data-stage-text")) { return { kind: "stage" }; }   /* the stage's name and its instruction text */
      if (n.hasAttribute && n.hasAttribute("data-part")) { return { kind: "part" }; }
      if (n.hasAttribute && n.hasAttribute("data-element")) { return { kind: "element", eid: n.getAttribute("data-element") }; }
      if (n.localName === "th" && n.hasAttribute("data-col")) { return { kind: "column", col: n.getAttribute("data-col") }; }
      if (n.hasAttribute && n.hasAttribute("data-block")) {
        if (n.getAttribute("data-block") === "homogenisation") { return { kind: "part" }; }
        return { kind: "block", block: n.getAttribute("data-block") };
      }
      if (n.classList && n.classList.contains("ef-frame-part")) { return { kind: "part" }; }
      n = n.parentNode;
    }
    return null;
  }

  P.keydown = function (e) {
    var m = this.model, k = e.key, handled = true;
    if (this.readOnly && k !== "Enter" && k !== " " && k !== "Escape") { return; }
    if (k === "Enter" || k === " ") {
      var sel = selectionAt(e.target);
      if (!sel) { return; }
      m.select(sel);
      var first = $("[data-tools-for]:not([hidden]) [data-tool]", this.tools());
      if (first && first.focus) { first.focus(); }
    } else if (k === "Escape") {
      if (m.selection.kind === "form") { return; }
      if (m.selection.kind === "stage") { m.select({ kind: "form" }); } else { m.select({ kind: "stage", stage: m.stageId }); }
    } else if (e.altKey && (k === "ArrowUp" || k === "ArrowDown") && !e.shiftKey) {
      if (m.moveSelected(k === "ArrowUp" ? -1 : 1)) { this.toastMove(); }
    } else if (e.altKey && e.shiftKey && (k === "ArrowLeft" || k === "ArrowRight")) {
      m.widen(k === "ArrowLeft" ? -STEP : STEP);
    } else if (k === "Delete") {
      this.removeSelected();
    } else { handled = false; }
    if (handled && e.preventDefault) { e.preventDefault(); }
  };
  P.toastMove = function () { return null; };

  P.wire = function () {
    var self = this, m = this.model, canvas = this.canvas(), root = this.root;
    m.onChange(function (model, what) {
      if (what === "select" || what === "stage" || what === "say" || what === "reset" || what === "undo") {
        self.paintSelection(); self.paintTools();
        if (what === "stage") { self.paintStages(); self.schedule(); }
      }
      if (what === "edit" || what === "undo" || what === "reset" || what === "saved") { self.afterEdit(); }
    });
    if (canvas) {
      canvas.addEventListener("click", function (e) {
        var sel = selectionAt(e.target) || { kind: "stage", stage: m.stageId };
        m.select(sel);
        /* a left click only selects; the equipment button is the one thing here that acts */
        if (closest(e.target, "[data-equip-add]") && !self.readOnly) { self.equipmentDialog(); }
      });
      canvas.addEventListener("keydown", function (e) {
        var item = closest(e.target, "[data-equip-item]");
        if (item && (e.key === "Delete" || e.key === "Backspace") && !self.readOnly) {
          m.removeEquipment(item.getAttribute("data-equip-item"));
          if (e.preventDefault) { e.preventDefault(); }
          return;
        }
        self.keydown(e);
      });
      /* the menu opens on a right click, never on a left one: a named item's own (Remove),
         the stage's (its name and text) or the frame's */
      canvas.addEventListener("contextmenu", function (e) {
        var item = closest(e.target, "[data-equip-item]");
        if (item) {
          e.preventDefault();
          self.equipmentMenu(item.getAttribute("data-equip-item"), { x: e.clientX, y: e.clientY, opener: item });
          return;
        }
        var sel = selectionAt(e.target);
        if (!sel || sel.kind === "part") { return; }
        e.preventDefault();
        m.select(sel);
        if (sel.kind === "stage") { self.stageMenu(m.stageId, { x: e.clientX, y: e.clientY, opener: e.target }); return; }
        self.frameMenu({ x: e.clientX, y: e.clientY, opener: e.target });
      });
    }
    var tools = this.tools();
    if (tools) { tools.addEventListener("keydown", function (e) { if (e.key === "Escape") { self.keydown(e); } }); }
    $$("[data-add-stage]", root).forEach(function (b) { b.addEventListener("click", function () { m.addStage(); }); });
    $$("[data-preview]", root).forEach(function (b) {
      b.addEventListener("click", function () {
        self.width = b.getAttribute("data-preview");
        $$("[data-preview]", root).forEach(function (o) { o.setAttribute("aria-pressed", o === b ? "true" : "false"); });
        self.schedule();
      });
    });
    var mat = $("#ef-matrix", root);
    if (mat) { mat.addEventListener("change", function () { self.matrix = mat.value; self.schedule(); }); }
    var marks = $("[data-design-marks]", root);
    if (marks) { marks.addEventListener("change", function () { var c = self.canvas(); if (c) { c.classList.toggle("ef-plain", !marks.checked); } }); }
    var save = $("#ef-save-draft", root);
    if (save) { save.addEventListener("click", function () { self.save(); }); }
    $$("[data-ef-discard]", root).forEach(function (b) { b.addEventListener("click", function () { m.reset(); }); });
    var menuBtn = $("#ef-menu-btn", root);
    if (menuBtn) {
      menuBtn.addEventListener("click", function () {
        var items = $$("#ef-menu-items [data-menu-item]", root).map(function (b) {
          return { label: b.textContent, id: b.getAttribute("data-menu-item"),
                   act: function () { b.click(); } };
        });
        self.openMenu(items, { anchor: menuBtn, opener: menuBtn });
      });
    }
    this.wireTools();
    this.wireLocks();
    window.addEventListener && window.addEventListener("resize", function () { self.paintStageSelect(); });
  };

  /* SortableJS on four lists, each with the shared .grip: the stages, the blocks and
     questions of a stage, the items of a block, and the per-sample columns. A drop
     is the same move the keys make, step by step, so the rules are one. */
  P.sortable = function () {
    var S = window.Sortable, m = this.model;
    if (!S || !S.create || this.readOnly) { return; }
    function steps(sel, from, to) {
      var n = Math.abs(to - from), dir = to > from ? 1 : -1, i;
      m.select(sel);
      for (i = 0; i < n; i++) { if (!m.moveSelected(dir)) { break; } }
    }
    var list = $("#ef-stage-list", this.root);
    if (list) {
      S.create(list, { handle: ".grip", animation: (window.PFAS && window.PFAS.motionMs ? window.PFAS.motionMs("--t-fast") : 150), onEnd: function (e) {
        var id = m.def.stages[e.oldIndex] && m.def.stages[e.oldIndex].id;
        if (id) { m.selectStage(id); steps({ kind: "stage", stage: id }, e.oldIndex, e.newIndex); }
      } });
    }
    var body = $(".eg-stage-body", this.canvas());
    if (body) {
      S.create(body, { handle: ".grip", draggable: "[data-element], [data-block]", animation: (window.PFAS && window.PFAS.motionMs ? window.PFAS.motionMs("--t-fast") : 150), onEnd: function (e) {
        var el = body.children[e.newIndex], sel = el && selectionAt(el);
        if (sel) { steps(sel, e.oldIndex, e.newIndex); }
      } });
      $$("[data-block] tbody, [data-block] .eg-items", body).forEach(function (box) {
        S.create(box, { handle: ".grip", animation: (window.PFAS && window.PFAS.motionMs ? window.PFAS.motionMs("--t-fast") : 150), onEnd: function (e) {
          var item = box.children[e.newIndex], sel = item && selectionAt(item);
          if (sel) { steps(sel, e.oldIndex, e.newIndex); }
        } });
      });
      $$("table[data-form-layout] thead tr", body).forEach(function (row) {
        S.create(row, { handle: ".grip", draggable: "th[data-col]", animation: (window.PFAS && window.PFAS.motionMs ? window.PFAS.motionMs("--t-fast") : 150), onEnd: function (e) {
          var th = row.children[e.newIndex];
          if (th && th.getAttribute("data-col")) { steps({ kind: "column", col: th.getAttribute("data-col") }, e.oldIndex - 1, e.newIndex - 1); }
        } });
      });
    }
  };

  /* the tools panel's controls write into the definition */
  P.wireTools = function () {
    var self = this, m = this.model, t = this.tools();
    if (!t) { return; }
    function on(name, fn) {
      $$('[data-tool="' + name + '"]', t).forEach(function (c) {
        if (c.classList.contains("pfas-seg")) {
          $$(".pfas-seg-item", c).forEach(function (b) { b.addEventListener("click", function () { m.remember(); fn(b.getAttribute("data-value"), c); }); });
        } else if (c.type === "checkbox") {
          c.addEventListener("change", function () { m.remember(); fn(c.checked, c); });
        } else {
          c.addEventListener("change", function () { m.remember(); fn(c.value, c); });
        }
      });
    }
    function eid() { return m.selection.kind === "element" ? m.selection.eid : null; }
    function num(v) { return v === "" || v === null ? "" : Number(v); }
    on("stage_name", function (v) { m.renameStage(m.stageId, v); });
    on("stage_description", function (v) { m.setStage("description", v); });
    on("label", function (v) { m.setField(eid(), "label", v); });
    on("item_label", function (v) { m.setField(eid(), "label", v); });
    on("help", function (v) { m.setField(eid(), "help", v); });
    on("required", function (v) { m.setField(eid(), "required", v ? true : ""); });
    on("min", function (v) { m.setField(eid(), "min", num(v)); });
    on("max", function (v) { m.setField(eid(), "max", num(v)); });
    on("pattern", function (v) { m.setField(eid(), "pattern", v); });
    on("message", function (v) { m.setField(eid(), "message", v); });
    on("display", function (v) { m.setField(eid(), "display", v); });
    on("width", function (v) { m.setField(eid(), "width", v); });
    on("heading", function (v) { m.setBlock(m.selection.block, "heading", v); });
    on("block_help", function (v) { m.setBlock(m.selection.block, "help", v); });
    on("size", function (v) { m.setBlock(m.selection.block, "size", v); });
    on("rows", function (v) { m.setBlock(m.selection.block, "rows", v); });
    on("column_heading", function (v) { m.setField(columnEid(m), "label", v); });
    on("unit", function (v) { m.setField(columnEid(m), "unit", v); });
    on("read_with", function (v) { m.setField(columnEid(m), "read_with", v); });
    on("decimals", function (v) { m.setField(columnEid(m), "decimals", num(v)); });
    on("column_min", function (v) { m.setField(columnEid(m), "min", num(v)); });
    on("column_max", function (v) { m.setField(columnEid(m), "max", num(v)); });
    on("column_required", function (v) { m.setField(columnEid(m), "required", v ? true : ""); });
    on("column_rows", function (v) { m.setField(columnEid(m), "rows", v); });
    on("share", function (v) { m.setShare(columnKey(m), v === "" ? null : Number(v)); });
    on("share_auto", function () { m.setShare(columnKey(m), null); });
    $$('[data-tool="share_auto"]', t).forEach(function (b) { b.addEventListener("click", function () { m.remember(); m.setShare(columnKey(m), null); }); });
    /* the text size: the form's, a block's or an element's */
    $$('[data-tool="text"]', t).forEach(function (c) {
      $$(".pfas-seg-item", c).forEach(function (b) {
        b.addEventListener("click", function () {
          var v = b.getAttribute("data-value"), scope = c.getAttribute("data-scope");
          m.remember();
          if (scope === "form") { m.setFormText(v); } else if (scope === "block") { m.setBlock(m.selection.block, "text", v); } else { m.setField(eid(), "text", v); }
        });
      });
    });
  };
  function columnKey(m) {
    if (m.selection.kind === "column") { return m.selection.col; }
    var at = m.selection.kind === "element" ? m.field(m.selection.eid) : null;
    return at ? columnKeys(at.field)[0] : "";
  }
  function columnEid(m) {
    if (m.selection.kind === "element") { return m.selection.eid; }
    var t = m.target();
    return t ? m.stage().fields[t.idx[0]].eid : null;
  }

  /* a value the results need: its button selects where it sits */
  P.wireLocks = function () {
    var self = this, m = this.model;
    $$("[data-select-lock]", this.root).forEach(function (b) {
      b.addEventListener("click", function () {
        var eid = b.getAttribute("data-eid"), stage = b.getAttribute("data-stage");
        if (!eid) { return; }
        if (stage && m.stageId !== stage) { m.selectStage(stage); self.redraw(); }
        m.select({ kind: "element", eid: eid, stage: stage });
      });
    });
    $$("[data-problem], [data-warning]", this.root).forEach(function (b) {
      b.addEventListener("click", function () {
        var words = b.getAttribute("data-words") || "", hit = null;
        m.def.stages.forEach(function (s) {
          (s.fields || []).forEach(function (f) { if (!hit && f.label && words.indexOf(f.label) >= 0) { hit = { eid: f.eid, stage: s.id }; } });
        });
        if (hit) { m.selectStage(hit.stage); self.redraw(); m.select({ kind: "element", eid: hit.eid, stage: hit.stage }); }
      });
    });
  };

  P.save = function () {
    var self = this, m = this.model;
    this.post("save_draft", { method_id: this.methodId, definition_json: JSON.stringify(m.def), stamp: this.stamp }, function (status, body) {
      var out = {};
      try { out = JSON.parse(body); } catch (e) { out = { ok: false, message: "The draft was not saved." }; }
      if (out.ok) {
        self.stamp = out.stamp;
        var stamp = $("#ef-stamp", self.root);
        if (stamp) { stamp.value = out.stamp; }
        var issueStamp = $("#ef-issue-stamp", self.root);
        if (issueStamp) { issueStamp.value = out.stamp; }
        m.saved();
        self.paintProblems(out.problems || [], out.warnings || []);
      } else {
        m.say = out.message || "The draft was not saved.";
        self.paintTools();
      }
    });
  };
  P.paintProblems = function (problems, warnings) {
    var section = $('[data-tools-for="form"]', this.tools()), self = this;
    if (!section) { return; }
    $$(".ef-problem, .ef-warning", section).forEach(function (n) { n.parentNode.removeChild(n); });
    function line(words, cls, attr) {
      var b = make("button", "btn-sm btn-secondary " + cls, words);
      b.type = "button"; b.setAttribute(attr, attr); b.setAttribute("data-words", words);
      section.appendChild(b);
    }
    problems.forEach(function (p) { line(p, "ef-problem", "data-problem"); });
    warnings.forEach(function (w) { line(w, "ef-warning", "data-warning"); });
    $$("[data-modal-open=\"ef-issue\"], #ef-issue-sign", this.root).forEach(function (b) {
      if (problems.length) { b.setAttribute("data-problems", "1"); b.setAttribute("disabled", "disabled"); } else { b.removeAttribute("data-problems"); }
    });
    this.paintUnsaved();
    this.wireLocks();
    void self;
  };

  function parseJson(el, name, fallback) {
    var raw = el && el.getAttribute(name);
    try { return raw ? JSON.parse(raw) : fallback; } catch (e) { return fallback; }
  }

  function init(opts) {
    opts = opts || {};
    var root = opts.root || doc, layout = $("#ef-layout", root);
    if (!layout) { return null; }
    var def = opts.definition || parseJson($("#ef-definition", root) && { getAttribute: function () { return $("#ef-definition", root).value; } }, "x", null);
    if (!def) { return null; }
    var form = $("#ef-form", root);
    var d = new Designer({
      root: root, definition: def, setTimeout: opts.setTimeout, clearTimeout: opts.clearTimeout, post: opts.post,
      stageId: layout.getAttribute("data-stage"), matrix: layout.getAttribute("data-matrix") || "",
      methodId: form && form.querySelector("[name=method_id]") ? form.querySelector("[name=method_id]").value : "",
      formId: ($("[data-unsaved-for]", root) || { getAttribute: function () { return ""; } }).getAttribute("data-unsaved-for") || "",
      stamp: $("#ef-stamp", root) ? $("#ef-stamp", root).value : "",
      caps: parseJson(layout, "data-caps", {}), locked: parseJson(layout, "data-locked", {}),
      reasons: parseJson(layout, "data-palette", {}), readKinds: parseJson(layout, "data-read-kinds", {}), pool: parseJson(layout, "data-equipment-pool", []), readOnly: layout.hasAttribute("data-readonly")
    });
    d.wire();
    d.paintStages(); d.paintUnsaved(); d.paintSelection(); d.paintTools(); d.sortable();
    return d;
  }

  window.PFAS = window.PFAS || {};
  window.PFAS.formDesigner = { LOT_CELLS: LOT_CELLS, model: function (definition, opts) { return new Model(definition, opts); }, init: init,
                               CANVAS: CANVAS, COMPACT: COMPACT, WORDS: WORDS, columnKeys: columnKeys, unitsOf: unitsOf, defaultReadWith: defaultReadWith, readLabels: readLabels };

  if (typeof window.addEventListener === "function" && !window.__pfasNoAutoInit) {
    doc.addEventListener("DOMContentLoaded", function () { init(); });
  }
}());
