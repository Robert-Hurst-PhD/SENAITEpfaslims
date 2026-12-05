# -*- coding: utf-8 -*-
"""A Lab workflow stage as a form.

A method's extraction stage is designed like a logbook: an ordered list of
questions, `stage["fields"]`. Two families:

  * Questions the lab writes (text, number, date, time, date and time, long
    text, checkbox, choice, section): answered at the bench, kept in the
    stage's record under "answers", judged by logbook_schema's rules
    (required, ranges, patterns, show-if).
  * Questions that record into the extraction record, with their binding
    fixed by the type:
        reagent_role    a reagent or standard picked by lot from the inventory
        consumable      a consumable picked by lot
        equipment       a piece of equipment by serial (a balance must have
                        passed its verification that day)
        confirmation    a check the chemist ticks
        sample_capture  the per-sample column: amount, final volume or SPE port
        solutions       solutions prepared at this stage (with labels)
        pedigree        the standard's parentage (CRM > stock > working)

The keys every other part of the system reads -- reagent_roles,
consumables, equipment, confirmations, captures_samples, creates_solution,
capture_pedigree -- are DERIVED from the fields when a stage is saved
(apply_fields), so the sidecar, the extraction record, the traceability chain and the
review read those keys. A stage with no "fields" has them derived from its
keys (stage_fields), in the guide's block order; nothing is written until a
manager saves the stage.

Pure. Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy

from senaite.pfas import logbook_schema as LS

# bound type -> (the derived list key, the editor's label)
LISTED = {
    "reagent_role": ("reagent_roles", u"Reagent or standard (lot)"),
    "consumable": ("consumables", u"Consumable (lot)"),
    "equipment": ("equipment", u"Equipment"),
    "confirmation": ("confirmations", u"Check to tick"),
}
# bound type -> (the derived key, the editor's label); at most one each
SINGLE = {
    "sample_capture": ("captures_samples", u"Per-sample record"),
    "solutions": ("creates_solution", u"Solutions prepared"),
    "pedigree": ("capture_pedigree", u"Standard pedigree"),
}
BOUND_TYPES = tuple(LISTED) + tuple(SINGLE) + ("member_column",)
# what a per-sample column can record: the binding is the kind of column
MEMBER_BINDINGS = (u"water_added", u"ph", u"chlorine", u"is_volume", u"reading")
TEXT_SIZES = (u"normal", u"large", u"larger")
ROW_SETS = (u"all", u"samples")
UNIT_MAX = 12
MEMBER_LABELS = {u"water_added": u"Water added", u"ph": u"pH", u"chlorine": u"Chlorine check",
                 u"is_volume": u"IS volume", u"reading": u"Reading"}
MEMBER_UNITS = {u"water_added": u"mL", u"is_volume": u"\u00b5L"}
CHLORINE_KEYS = (u"chlorine_primary", u"chlorine_secondary")
CAPTURE_BINDINGS = (u"amount", u"final_volume", u"spe_port")
CAPTURE_LABELS = {u"amount": u"Sample amount", u"final_volume": u"Final extract volume",
                  u"spe_port": u"SPE port"}
GENERIC_TYPES = ("text", "number", "date", "time", "datetime", "textarea", "checkbox",
                 "choice", "section")
DERIVED_KEYS = ("reagent_roles", "consumables", "equipment", "confirmations",
                "captures_samples", "creates_solution", "capture_pedigree")

# the guide's own form parameters: a question may not take one of these names
RESERVED_NAMES = frozenset(("action", "batch_uid", "stage_order", "reagents_json",
                            "equipment_sns_json", "solutions_prepared_json", "stage_analyst",
                            "samples_json", "deviations", "pedigree_json_stage", "method_id",
                            "analyst", "reason", "stage", "error", "ok", "members_json"))

# the guide's blocks, in its order
BLOCK_OF = {"sample_capture": "samples", "member_column": "samples", "reagent_role": "reagents", "consumable": "consumables",
            "equipment": "equipment", "confirmation": "checks", "solutions": "solutions",
            "pedigree": "pedigree"}
BLOCK_WORDS = {"samples": u"per-sample table", "reagents": u"reagents table",
               "consumables": u"consumables table", "equipment": u"equipment list",
               "checks": u"checks", "solutions": u"solutions", "pedigree": u"pedigree"}
LEGACY_ORDER = ("sample_capture", "reagent_role", "consumable", "equipment", "confirmation",
                "solutions", "pedigree")


def type_labels():
    """[(type, label)] for the editor's type picker: the lab's questions,
    then the ones that record into the extraction."""
    generic = [(t["type"], t["label"]) for t in LS.FIELD_TYPES if t["type"] in GENERIC_TYPES]
    bound = [(k, v[1]) for k, v in sorted(LISTED.items())] + [(k, v[1]) for k, v in sorted(SINGLE.items())]
    return generic + bound


def _name(prefix, label, taken):
    n = LS.column_name(u"%s %s" % (prefix, label or u""), taken)
    taken.add(n)
    return n


def fields_from_legacy(stage):
    """The questions a stage without "fields" amounts to, in the order the
    guide draws its blocks."""
    stage = stage or {}
    taken, out = set(), []
    cap = (stage.get("captures_samples") or u"").strip()
    if cap in CAPTURE_BINDINGS:
        out.append({"name": _name(u"capture", cap, taken), "type": "sample_capture",
                    "label": CAPTURE_LABELS[cap], "binding": cap})
    for t in ("reagent_role", "consumable", "equipment", "confirmation"):
        key = LISTED[t][0]
        for label in stage.get(key) or []:
            label = (label or u"").strip()
            if label:
                out.append({"name": _name(t, label, taken), "type": t, "label": label})
    if stage.get("creates_solution"):
        out.append({"name": _name(u"solutions", u"", taken), "type": "solutions",
                    "label": SINGLE["solutions"][1]})
    if stage.get("capture_pedigree"):
        out.append({"name": _name(u"pedigree", u"", taken), "type": "pedigree",
                    "label": SINGLE["pedigree"][1]})
    return out


def stage_fields(stage):
    """The stage's questions: its own, else derived from its keys."""
    fields = (stage or {}).get("fields")
    if isinstance(fields, list):
        return fields
    return fields_from_legacy(stage)


def legacy_from_fields(fields):
    """The keys the rest of the system reads, from the questions."""
    out = {"reagent_roles": [], "consumables": [], "equipment": [], "confirmations": [],
           "captures_samples": u"", "creates_solution": False, "capture_pedigree": False}
    for f in fields or []:
        t = (f or {}).get("type")
        if t in LISTED:
            label = (f.get("label") or u"").strip()
            if label:
                out[LISTED[t][0]].append(label)
        elif t == "sample_capture":
            out["captures_samples"] = f.get("binding") if f.get("binding") in CAPTURE_BINDINGS else u""
        elif t == "solutions":
            out["creates_solution"] = True
        elif t == "pedigree":
            out["capture_pedigree"] = True
    return out


def legacy_view(stage):
    """A stage's derived keys as they stand (for the equivalence check)."""
    stage = stage or {}
    return {"reagent_roles": [x for x in (stage.get("reagent_roles") or []) if (x or u"").strip()],
            "consumables": [x for x in (stage.get("consumables") or []) if (x or u"").strip()],
            "equipment": [x for x in (stage.get("equipment") or []) if (x or u"").strip()],
            "confirmations": [x for x in (stage.get("confirmations") or []) if (x or u"").strip()],
            "captures_samples": (stage.get("captures_samples") or u"")
            if (stage.get("captures_samples") or u"") in CAPTURE_BINDINGS else u"",
            "creates_solution": bool(stage.get("creates_solution")),
            "capture_pedigree": bool(stage.get("capture_pedigree"))}


def apply_fields(stage, fields):
    """The stage with these questions and the keys derived from them."""
    out = copy.deepcopy(stage or {})
    out["fields"] = copy.deepcopy(fields or [])
    out.update(legacy_from_fields(fields))
    columns = _member_columns(fields)
    # a stage with no questions at all (no "fields" key: the method profile's
    # own stage list) keeps the columns it carries; any stage that has
    # questions derives them from its elements, so the last column can go
    if "fields" in (stage or {}) or any(_is_column(f) for f in fields or []) \
            or "member_columns" not in out:
        out["member_columns"] = columns
    out["readings"] = _readings(fields)
    return out


def _is_column(f):
    return isinstance(f, dict) and f.get("type") == "member_column"


def _utext(value):
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


def column_key(field):
    """The key a per-sample column has in the table: u"water_added", u"ph",
    u"chlorine", u"is_volume:<role>" or u"reading:<name>"; u"" for any other
    element."""
    if not _is_column(field):
        return u""
    b = field.get("binding")
    if b == u"is_volume":
        return u"is_volume:" + _utext(field.get("role"))
    if b == u"reading":
        return u"reading:" + _utext(field.get("name"))
    return b if b in (u"water_added", u"ph", u"chlorine") else u""


def stored_keys(field):
    """The member_values keys a per-sample column writes."""
    key = column_key(field)
    if not key:
        return []
    return list(CHLORINE_KEYS) if key == u"chlorine" else [key]


def _member_columns(fields):
    out = []
    for f in fields or []:
        key = column_key(f)
        if key and not key.startswith(u"reading:") and key not in out:
            out.append(key)
    return out


def _bound(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _readings(fields):
    out = []
    for f in fields or []:
        if _is_column(f) and f.get("binding") == u"reading":
            out.append({"name": _utext(f.get("name")), "label": _utext(f.get("label")),
                        "unit": _utext(f.get("unit")), "decimals": f.get("decimals"),
                        "min": _bound(f.get("min")), "max": _bound(f.get("max")),
                        "required": bool(f.get("required")),
                        "rows": f.get("rows") if f.get("rows") in ROW_SETS else u"all"})
    return out


def generic_fields(stage):
    """The lab's own questions of a stage (answered, judged, kept as answers)."""
    return [f for f in stage_fields(stage) if (f or {}).get("type") in GENERIC_TYPES]


def validate(fields):
    """Sentences for what is wrong with a stage's questions; [] when fine."""
    errors = []
    if not isinstance(fields, list):
        return [u"A stage's questions must be a list."]
    singles, names = {}, set()
    for i, f in enumerate(fields):
        where = u"Question %d" % (i + 1)
        if not isinstance(f, dict):
            errors.append(u"%s: not a question." % where)
            continue
        t = f.get("type") or "text"
        name = (f.get("name") or u"").strip()
        if t not in GENERIC_TYPES and t not in BOUND_TYPES:
            errors.append(u"%s ('%s'): unknown type '%s'." % (where, name or u"?", t))
            continue
        if name in RESERVED_NAMES or name.startswith(u"confirmed_"):
            errors.append(u"%s ('%s'): the name is used by the guide itself; choose another." % (where, name))
        if name and name in names:
            errors.append(u"%s: duplicate name '%s'." % (where, name))
        names.add(name)
        if t == "member_column":
            errors += _column_problems(where, f)
            continue
        if f.get("text") not in (None, u"") and f.get("text") not in TEXT_SIZES:
            errors.append(u"%s: the text size is normal, large or larger." % where)
        if t in BOUND_TYPES and t not in ("solutions", "pedigree") and not (f.get("label") or u"").strip():
            errors.append(u"%s: a %s needs its name." % (where, (LISTED.get(t) or SINGLE.get(t))[1].lower()))
        if t in SINGLE:
            singles[t] = singles.get(t, 0) + 1
            if singles[t] == 2:
                errors.append(u"%s: a stage has one %s." % (where, SINGLE[t][1].lower()))
        if t == "sample_capture" and f.get("binding") not in CAPTURE_BINDINGS:
            errors.append(u"%s: the per-sample record must be the amount, the final volume or the SPE port." % where)
    errors += _block_problems(fields)
    generic = [f for f in fields if isinstance(f, dict) and f.get("type") in GENERIC_TYPES]
    errors += [u"%s" % e for e in LS.validate_schema(generic)]
    return errors


def _bracketed(text):
    return any(c in text for c in u"()[]")


def _column_problems(where, f):
    """What is wrong with one per-sample column."""
    errors = []
    b = f.get("binding")
    if b not in MEMBER_BINDINGS:
        return [u"%s: a per-sample column records water added, pH, the chlorine check, an internal "
                u"standard volume or a reading." % where]
    label, unit = _utext(f.get("label")), _utext(f.get("unit"))
    if b == u"is_volume" and not _utext(f.get("role")):
        errors.append(u"%s: an internal standard volume column needs its reagent." % where)
    if b == u"reading":
        if not label:
            errors.append(u"%s: a reading needs its name." % where)
        if not _utext(f.get("name")):
            errors.append(u"%s: a reading needs a key." % where)
        elif not LS.NAME_RE.match(_utext(f.get("name"))) or _utext(f.get("name")) in RESERVED_NAMES:
            errors.append(u"%s: the reading's key is not usable." % where)
    if label.endswith(u")") and u"(" in label:
        errors.append(u"Put the unit in Unit.")
    if len(unit) > UNIT_MAX:
        errors.append(u"%s: the unit holds at most %d characters." % (where, UNIT_MAX))
    if _bracketed(unit):
        errors.append(u"%s: the unit takes no bracket." % where)
    d = f.get("decimals")
    if d not in (None, u"") and (isinstance(d, bool) or not isinstance(d, int) or d < 0 or d > 4):
        errors.append(u"%s: decimals are 0 to 4." % where)
    lo, hi = f.get("min"), f.get("max")
    for v in (lo, hi):
        if v not in (None, u"") and _bound(v) is None:
            errors.append(u"%s: the limits are numbers." % where)
            break
    else:
        if _bound(lo) is not None and _bound(hi) is not None and _bound(lo) > _bound(hi):
            errors.append(u"%s: the lowest value is above the highest." % where)
    if f.get("rows") not in (None, u"") and f.get("rows") not in ROW_SETS:
        errors.append(u"%s: rows are all or samples." % where)
    if f.get("text") not in (None, u"") and f.get("text") not in TEXT_SIZES:
        errors.append(u"%s: the text size is normal, large or larger." % where)
    return errors


def _block_problems(fields):
    """A block's elements stay together, and a column key is used once."""
    errors, last, closed, keys = [], None, set(), set()
    for f in fields:
        if not isinstance(f, dict):
            continue
        b = BLOCK_OF.get(f.get("type"))
        if b != last:
            if b and b in closed:
                errors.append(u"The %s must be kept together, with no question or other block "
                              u"between its items." % BLOCK_WORDS[b])
            if last:
                closed.add(last)
            last = b
        key = column_key(f)
        if key:
            if key in keys:
                errors.append(u"%s is recorded twice on this stage." % column_heading(f))
            keys.add(key)
    return errors


def layout(stage):
    """What the guide draws, in order: {"block": name} for the extraction
    blocks (each at its first question's place; homogenisation after the
    equipment, or after the last sample / lot block) and {"field": f} for
    the lab's own questions."""
    items, seen = [], {}
    blocks = (stage or {}).get("blocks") or {}
    for f in stage_fields(stage):
        t = (f or {}).get("type")
        if t in BLOCK_OF:
            b = BLOCK_OF[t]
            if b not in seen:
                seen[b] = {"block": b, "layout": dict(blocks.get(b) or {}), "items": []}
                items.append(seen[b])
            seen[b]["items"].append(f)
        elif t in GENERIC_TYPES:
            items.append({"field": f})
    anchor = None
    for i, it in enumerate(items):
        if it.get("block") == "equipment":
            anchor = i
    if anchor is None:
        for i, it in enumerate(items):
            if it.get("block") in ("samples", "reagents", "consumables"):
                anchor = i
    items.insert(0 if anchor is None else anchor + 1,
                 {"block": "homogenisation", "layout": {}, "items": []})
    return items


# a reading that carries a unit can be read with one of the stage's equipment types
READ_COLUMNS = (u"water_added", u"is_volume", u"reading")
READ_CAPTURES = (u"amount", u"final_volume")
_MASS_UNITS = (u"g", u"mg", u"kg")
_VOLUME_UNITS = (u"ml", u"l", u"ul", u"\u00b5l", u"\u03bcl")


def readable(field):
    """True for an element whose value is a measured amount (it has a unit)."""
    f = field or {}
    if f.get("type") == "member_column":
        return f.get("binding") in READ_COLUMNS
    return f.get("type") == "sample_capture" and f.get("binding") in READ_CAPTURES


def instrument_kind(label):
    """What an equipment label measures: u"mass" (a balance), u"volume" (a
    pipette or a cylinder) or u""."""
    from senaite.pfas import bench_queue as bq
    fam = bq.equipment_family(label)
    if fam == u"balance":
        return u"mass"
    if fam == u"pipette" or any(w.startswith(u"cylinder") for w in bq._tokens(label)):
        return u"volume"
    return u""


def read_kind(field):
    """What a reading measures: u"mass", u"volume" or u"" when it cannot be told
    from the element (the sample amount is either, the method decides)."""
    f = field or {}
    b = f.get("binding")
    if b in (u"water_added", u"is_volume", u"final_volume"):
        return u"volume"
    if b == u"reading":
        unit = _utext(f.get("unit")).lower()
        return u"mass" if unit in _MASS_UNITS else (u"volume" if unit in _VOLUME_UNITS else u"")
    return u""


def read_labels(stage):
    """The equipment labels a reading of the stage can be read with: the stage's
    own labels, plus the type of each named item that measures (a balance, a
    pipette) when no label of the stage already answers its kind. A draft names
    items without listing labels, so the types of the items are what it offers."""
    labels = [l for l in (stage or {}).get("equipment") or [] if (l or u"").strip()]
    kinds = set(instrument_kind(l) for l in labels)
    for it in (stage or {}).get("equipment_items") or []:
        t = _utext(it.get("type")).strip() if isinstance(it, dict) else u""
        k = instrument_kind(t) if t else u""
        if k and k not in kinds:
            labels.append(t)
            kinds.add(k)
    return labels


def link_family(stage, link):
    """The one key a linked equipment type has on both sides: its family (u"balance",
    u"pipette", ...). The designer stores the TITLE of a named item's type, the guide lists
    the stage's equipment LABEL; the two read differently, so neither is compared as text.
    A title is looked up in the stage's named items and read through the item's own type;
    a label (or a title no item carries) through bench_queue.equipment_family."""
    from senaite.pfas import bench_queue as bq
    link = _utext(link).strip()
    if not link:
        return u""
    for it in (stage or {}).get("equipment_items") or []:
        if isinstance(it, dict) and _utext(it.get("type")).strip() == link:
            fam = bq.unit_family(_utext(it.get("unit_type")))
            if fam:
                return fam
    return bq.equipment_family(link)


def link_kind(stage, link):
    """What a linked type measures: u"mass", u"volume" or u"" (see instrument_kind),
    read through the key the two sides share."""
    fam = link_family(stage, link)
    if fam == u"balance":
        return u"mass"
    if fam == u"pipette":
        return u"volume"
    return instrument_kind(link)


def default_read_with(field, labels):
    """The one equipment label that fits the reading's kind, else u"" (never
    chosen for the lab when two fit or none does). The sample amount takes the
    only measuring instrument the stage lists."""
    if not readable(field):
        return u""
    kind = read_kind(field)
    fits = [l for l in labels or [] if instrument_kind(l) and (not kind or instrument_kind(l) == kind)]
    return fits[0] if len(fits) == 1 else u""


def column_heading(field):
    """The words of a per-sample column without its unit: the lab's label,
    else the binding's own."""
    return _utext((field or {}).get("label")) or MEMBER_LABELS.get((field or {}).get("binding"), u"")


def column_unit(field):
    """The unit a per-sample column shows: the binding's, or the Reading's own."""
    b = (field or {}).get("binding")
    return _utext(field.get("unit")) if b == u"reading" else MEMBER_UNITS.get(b, u"")


# the columns an amount is drawn with, beyond the stored ones, by how it is entered
DERIVED_AMOUNT_KEYS = (u"bottle_full_g", u"bottle_empty_g", u"target", u"check")


def sample_columns(stage, entry=None):
    """The per-sample table's columns in drawn order: [{"key", "heading",
    "unit", "binding", "eid", "rows"}]. Sample ID first, then the capture's
    columns, then the per-sample columns and Readings in element order (the
    chlorine check as two). With `entry` (how the amount is entered: see
    extraction_stage.entry_columns) an amount that no instrument reads is
    drawn as that entry's columns; without it, or for an amount read with an
    instrument, the columns are the stored ones."""
    out, rest = [], []

    def col(key, heading, unit, f, rows=u"all"):
        # a reading linked to an instrument shows the unit of the item picked, per row
        link = _utext(f.get("read_with")) if readable(f) and key != u"amount" else u""
        unit_key = u""
        if link:
            unit_key = key if key == u"amount_unit" else u"unit:" + key
            unit = u""
        return {"key": key, "heading": heading, "unit": unit, "binding": f.get("binding"),
                "eid": f.get("eid") or u"", "rows": rows, "read_with": link, "unit_key": unit_key,
                "read_key": link_family(stage, link) if link else u""}

    first = None
    for f in stage_fields(stage):
        if not isinstance(f, dict):
            continue
        t = f.get("type")
        if t == "sample_capture" and f.get("binding") in CAPTURE_BINDINGS:
            b = f["binding"]
            if b == u"amount":
                first = [col(u"amount", u"Amount", u"", f), col(u"amount_unit", u"Unit", u"", f)]
                if entry and not first[1]["read_with"]:
                    first = _entry_swap(first, entry, f)
            elif b == u"final_volume":
                first = [col(u"final_volume_ml", u"Final volume", u"mL", f)]
            else:
                first = [col(u"spe_port", u"SPE port", u"", f)]
        elif t == "member_column":
            key, b = column_key(f), f.get("binding")
            if not key:
                continue
            if b == u"chlorine":
                rest += [col(u"chlorine_primary", u"Primary chlorine check", u"", f, u"samples"),
                         col(u"chlorine_secondary", u"Secondary chlorine check", u"", f, u"samples")]
            else:
                rows = f.get("rows") if b == u"reading" and f.get("rows") in ROW_SETS else u"all"
                rest.append(col(key, column_heading(f), column_unit(f), f, rows))
    if first is None and not rest:
        return []
    head = {"key": u"sample_id", "heading": u"Sample ID", "unit": u"", "binding": u"",
            "eid": u"", "rows": u"all", "read_with": u"", "unit_key": u"", "read_key": u""}
    return [head] + (first or []) + rest


def _entry_swap(stored, entry, f):
    """The amount's columns drawn as the entry mode asks. The `amount` column
    stays the stored key; the others are derived and are never designer elements."""
    from senaite.pfas import extraction_stage
    out = []
    for spec in extraction_stage.entry_columns(entry):
        base = dict(stored[0])
        base.update({"key": spec["key"], "heading": spec["heading"], "unit": spec["unit"],
                     "binding": f.get("binding"), "eid": f.get("eid") or u"" if spec["key"] == u"amount" else u"",
                     "read_with": u"", "unit_key": u"", "read_key": u"",
                     "derived": spec["kind"]})
        if spec["key"] == u"amount_unit":
            base["eid"] = f.get("eid") or u""
        out.append(base)
    return out


def answer_rows(stage, answers):
    """[(label, text)] for a stage record's answers to its own questions, in
    the stage's order: a choice by its options' labels, a checkbox Yes / No,
    headings and unanswered questions left out."""
    answers = answers or {}
    out = []
    for f in generic_fields(stage):
        t, name = f.get("type"), f.get("name")
        if t == "section" or name not in answers:
            continue
        v = answers.get(name)
        if t == "checkbox":
            text = u"Yes" if v in (True, u"yes", u"on", u"1", 1) else u"No"
        elif t == "choice":
            labels = dict((u"%s" % o.get("value"), o.get("label") or o.get("value"))
                          for o in f.get("options") or [] if isinstance(o, dict))
            picked = v if isinstance(v, (list, tuple)) else ([v] if v not in (None, u"") else [])
            text = u", ".join(u"%s" % labels.get(u"%s" % p, p) for p in picked)
        elif isinstance(v, (list, tuple)):
            text = u", ".join(u"%s" % x for x in v)
        else:
            text = u"%s" % (v if v is not None else u"")
        if text.strip():
            out.append((f.get("label") or name, text))
    return out
