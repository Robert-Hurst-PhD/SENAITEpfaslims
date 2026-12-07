# -*- coding: utf-8 -*-
"""What the shared stage renderer draws one stage from.

    stage_view(stage, rows, matrix, mode, locks, form_text, width) -> dict
    example_rows(qc_roles)                                       -> [row]
    entry_for(session, nom)                                      -> how the amount is entered
    reading_criteria(stage)                                      -> the criteria a stage's Readings freeze

The guide (mode "bench") and the form designer (mode "design") both draw a
stage through the macro `stage` of extraction_stage_macros.pt, which reads
the dict `stage_view` gives. Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

WIDTHS = (u"desktop", u"tablet-l", u"tablet-p")
# the narrow widths fold the per-sample table as the guide does below 1100 px
FOLD_CLASS = {u"desktop": u"", u"tablet-l": u"ef-fold-narrow", u"tablet-p": u"ef-fold-narrow"}
TEXT_CLASS = {u"normal": u"", u"large": u"ef-text-large", u"larger": u"ef-text-larger"}
MODES = (u"bench", u"design")


def has_layout(stage):
    """A stage carries layout keys when its questions have element ids or it
    has blocks laid out: only such a stage is drawn by the form. Any other
    stage draws as the guide always has."""
    from senaite.pfas import stage_form
    stage = stage or {}
    return bool(stage.get("blocks")) or any(
        isinstance(f, dict) and f.get("eid") for f in stage_form.stage_fields(stage))


def lock_class(value):
    """The class a lock key maps to ("results", "method", "system" or
    "outside"), with or without its icon's "lock-" prefix; u"" for any other."""
    from senaite.pfas import result_inputs
    cls = (value or u"")
    cls = cls[5:] if cls.startswith(u"lock-") else cls
    return cls if cls in result_inputs.CLASSES else u""


def _lock_html(cls):
    from senaite.pfas import icons, result_inputs
    return icons.tip(result_inputs.CLASS_ICON[cls], result_inputs.CLASS_WORDS[cls]) if cls else u""


def _first_lock(locks, keys):
    for k in keys:
        if k and locks.get(k):
            cls = lock_class(locks[k])
            if cls:
                return cls
    return u""


def _classes(*names):
    return u" ".join(n for n in names if n)


def _block_classes(layout):
    layout = layout or {}
    return _classes(
        u"ef-size-%s" % layout["size"] if layout.get("size") in (u"fit", u"full") else u"",
        u"ef-rows-tall" if layout.get("rows") == u"tall" else u"",
        TEXT_CLASS.get(layout.get("text"), u""))


BOTTLE_NEEDS_BALANCE = u"Bottle masses need a balance. Add the balance to this stage in the method profile."
PORTION_NEEDED = u"Say when the portion was taken."
# the amount columns the form posts beside `amount`, kept with the capture
ENTRY_POSTED = (u"bottle_full_g", u"bottle_empty_g")


def entry_columns(entry):
    """The columns an amount is drawn with, by how it is entered: [{"key",
    "heading", "unit", "kind"}], `kind` being "typed" (a box), "worked" (read
    only, worked out) or "derived" (the method's target and the check).
    `amount` is the stored key in every mode."""
    target = [{"key": u"target", "heading": u"Target", "unit": u"", "kind": u"derived"},
              {"key": u"check", "heading": u"Check", "unit": u"", "kind": u"derived"}]
    if entry == u"weighed_bottle":
        return [{"key": u"bottle_full_g", "heading": u"Full bottle", "unit": u"g", "kind": u"typed"},
                {"key": u"bottle_empty_g", "heading": u"Empty bottle", "unit": u"g", "kind": u"typed"},
                {"key": u"amount", "heading": u"Volume", "unit": u"mL", "kind": u"worked"},
                dict(target[0], unit=u"mL"), target[1]]
    if entry == u"cylinder":
        return [{"key": u"amount", "heading": u"Volume", "unit": u"mL", "kind": u"typed"},
                dict(target[0], unit=u"mL"), target[1]]
    if entry == u"mass":
        return [{"key": u"amount", "heading": u"Portion", "unit": u"g", "kind": u"typed"},
                dict(target[0], unit=u"g"), target[1]]
    return [{"key": u"amount", "heading": u"Amount", "unit": u"", "kind": u"typed"},
            {"key": u"amount_unit", "heading": u"Unit", "unit": u"", "kind": u"typed"}] + target


def portion_block(taken):
    """The words that stop a mass amount stage with no "portion taken" answer."""
    from senaite.pfas import amount_checks
    return u"" if (taken or u"") in dict(amount_checks.PORTION_TAKEN) else PORTION_NEEDED


def amount_edits(edits, nom, balance_listed):
    """(edits, blocks): each posted amount turned into what is stored. `nom` is
    the nominal of the edits' matrix with the session's pinned `measured_by`
    set (entry_for). A weighed bottle's masses become the volume (to 0.1 mL),
    a cylinder keeps its typed figures, a portion in g is weighed to 0.01 g;
    a typed amount keeps the decimals typed. Every edit carries
    `amount_decimals`, `amount_sig_figs` and `measured_by`, and the masses
    where weighed. A bottle needs a balance on the stage. An edit with no
    nominal is typed."""
    from senaite.pfas import amount_checks as ac
    mode = ac.entry(nom)
    out, blocks = [], []
    if mode == u"weighed_bottle" and not balance_listed:
        blocks.append(BOTTLE_NEEDS_BALANCE)
    for e in edits or []:
        e = dict(e)
        sid = e.get("sample_id")
        raw = (e.get("value") or u"")
        if mode == u"weighed_bottle":
            value, places, figs, error = ac.bottle_volume(e.get("bottle_full_g"), e.get("bottle_empty_g"))
            e["bottle_full_g"] = ac._text(e.get("bottle_full_g"))
            e["bottle_empty_g"] = ac._text(e.get("bottle_empty_g"))
        elif mode == u"cylinder":
            value, places, figs, error = ac.cylinder_volume(raw)
        elif mode == u"mass":
            value, places, figs, error = ac.mass_portion(raw)
        else:
            value = ac._text(raw)
            figs = ac.figures(value) if value else None
            places = max(0, len(value.split(u".")[1])) if value and u"." in value else (0 if value else None)
            error = u""
        if error:
            blocks.append(u"%s: %s" % (sid, error))
        e["value"] = value
        if mode != u"typed":
            e["unit"] = (nom or {}).get("unit") or e.get("unit") or u""
        e["amount_decimals"], e["amount_sig_figs"], e["measured_by"] = places, figs, mode if mode != u"typed" else u""
        out.append(e)
    return out, blocks


# the columns a bench table draws beside the designed ones: derived from the stage's own
# columns and the record, never designer elements, so no issued revision moves
CHLORINE_DERIVED = ((u"chlorine_result", u"Result"), (u"chlorine_by", u"By"), (u"chlorine_at", u"At"))
SPIKE_DERIVED = ((u"spike_lot", u"Native spike lot"), (u"spike_volume", u"Native spike"))


def _derived(key, heading, unit=u""):
    return {"key": key, "heading": heading, "unit": unit, "binding": u"", "eid": u"", "rows": u"all",
            "read_with": u"", "unit_key": u"", "read_key": u"", "derived": u"stage"}


def bench_extras(stage, columns):
    """`columns` (stage_form.sample_columns) with the bench's derived columns put
    after the ones they belong to: the chlorine Result, By and At, the final volume's
    Target, and the native spike's lot and volume where the stage lists a native spike."""
    out = []
    for c in columns:
        out.append(c)
        if c["key"] == u"chlorine_secondary":
            out += [_derived(k, h) for k, h in CHLORINE_DERIVED]
        elif c["key"] == u"final_volume_ml":
            out.append(_derived(u"target", u"Target", u"mL"))
    native = [r for r, q in (stage.get("quantities") or {}).items()
              if isinstance(q, dict) and q.get("kind") == u"native_spike"]
    if native and out:
        out += [_derived(k, h, u"\u00b5L" if k == u"spike_volume" else u"") for k, h in SPIKE_DERIVED]
    return out


def _columns(stage, locks, entry=None, extras=False):
    """The per-sample table's columns, each with its set share (None for Auto),
    its lock and its words with the unit."""
    from senaite.pfas import stage_form
    shares = (((stage.get("blocks") or {}).get("samples") or {}).get("columns")) or {}
    out = []
    base = stage_form.sample_columns(stage, entry)
    for c in (bench_extras(stage, base) if extras else base):
        c = dict(c)
        share = shares.get(c["key"])
        c["share"] = share if isinstance(share, int) and not isinstance(share, bool) else None
        c["label"] = u"%s (%s)" % (c["heading"], c["unit"]) if c.get("unit") else c["heading"]
        c["lock"] = _first_lock(locks, [c["key"], c.get("eid")])
        c["lock_html"] = _lock_html(c["lock"])
        c["draw"] = (u"chlorine" if c["key"] in (u"chlorine_primary", u"chlorine_secondary") else
                     u"result" if c["key"] == u"chlorine_result" else
                     u"port" if c["key"] == u"spe_port" else u"")
        out.append(c)
    return out


def _layout(stage, locks):
    from senaite.pfas import form_definition, stage_form
    out = []
    for it in stage_form.layout(stage):
        it = dict(it)
        if it.get("block"):
            lay = it.get("layout") or {}
            it["heading"] = lay.get("heading") or None
            it["help"] = lay.get("help") if u"help" in lay else None
            it["classes"] = _block_classes(lay)
            it["lock"] = _first_lock(locks, [it["block"]])
            if it["block"] == u"samples":
                capture = next((f.get("binding") for f in it.get("items") or [] if f.get("type") == "sample_capture"), u"")
                it["words"] = form_definition.SAMPLE_CARD_WORDS.get(capture, form_definition.SAMPLE_CARD_WORDS[u""])
        else:
            f = it["field"]
            it["eid"] = f.get("eid") or u""
            it["classes"] = _classes(
                u"ef-w-%s" % f["width"] if f.get("width") in (u"sm", u"md", u"lg", u"full") else u"",
                TEXT_CLASS.get(f.get("text"), u""))
            it["lock"] = _first_lock(locks, [f.get("eid"), f.get("name"), stage_form.column_key(f)])
        it["lock_html"] = _lock_html(it["lock"])
        out.append(it)
    return out


NOT_USED = u"Not used"
NO_CHECK = u"\u2014"


def _number_text(value):
    if value is None:
        return u""
    return u"%d" % value if float(value) == int(value) else u"%s" % round(float(value), 6)


def cells(stage, rows, recorded=None, water_added_ml=None, entry=None, done=None, final_target=None,
          port_preset=None):
    """What each per-sample cell holds: {sample_id: {column key: {"value",
    "text", "placeholder"}}}. `recorded` is {sample_id: {column key: value}}
    (what is recorded or kept as a draft); a blank cell takes the method's
    prefill, the row's own: the water added on a member with a test portion
    (`water_added_ml`, a number or None), the quantity of an internal standard
    role for the member's matrix, and the unit of the amount. A blank water
    value with no prefill reads "Not used" as a hint; the chlorine check of a
    QC row reads as a dash and takes nothing. `done` is {"by", "at"} from the
    stage record, `final_target` the stage's final volume (a number or None) and
    `port_preset` {sample_id: port}. Never writes."""
    from senaite.pfas import amount_checks, stage_form, stage_quantities
    recorded = recorded or {}
    out = {}
    for row in rows or []:
        sid = row.get("sample_id")
        mine = {}
        sample = row.get("role") in (None, u"", u"Sample")
        for c in bench_extras(stage, stage_form.sample_columns(stage, entry))[1:]:
            key = c["key"]
            value = (recorded.get(sid) or {}).get(key) or u""
            cell = {"value": value, "text": u"", "placeholder": u""}
            if c.get("derived") and row.get("no_portion"):
                # a QC type the method gives no portion: nothing is asked of it
                cell["text"], cell["value"] = NO_CHECK, u""
            elif key in (u"chlorine_result", u"chlorine_by", u"chlorine_at"):
                held = recorded.get(sid) or {}
                state = chlorine_state(held.get(u"chlorine_primary"), held.get(u"chlorine_secondary")) if sample else u""
                cell["state"] = state
                if key == u"chlorine_result":
                    cell["text"] = u"" if sample else NO_CHECK
                else:
                    stamp = (done or {}).get(u"by" if key == u"chlorine_by" else u"at") or u""
                    cell["text"] = stamp if state and stamp else NO_CHECK
            elif key in (u"spike_lot", u"spike_volume"):
                cell["text"] = (row.get(key) or NO_CHECK) if sample or row.get(key) else NO_CHECK
            elif key == u"target":
                if final_target is not None:
                    cell["text"] = _number_text(final_target)
                else:
                    cell["text"] = row.get("target") or NO_CHECK
            elif key == u"check":
                held = recorded.get(sid) or {}
                shown = held.get(u"amount") or u""
                if not shown and entry == u"weighed_bottle":
                    shown = amount_checks.bottle_volume(held.get(u"bottle_full_g"), held.get(u"bottle_empty_g"))[0]
                cell["state"] = amount_checks.check_state(shown, row.get("nominal"))
                cell["text"] = dict((k, w) for k, _i, w in amount_checks.CHECK_STATES).get(cell["state"], NO_CHECK)
            elif key == u"amount" and c.get("derived") == u"worked" and not value:
                held = recorded.get(sid) or {}
                cell["value"] = amount_checks.bottle_volume(held.get(u"bottle_full_g"), held.get(u"bottle_empty_g"))[0]
            elif key in (u"chlorine_primary", u"chlorine_secondary") and not sample:
                cell["text"], cell["value"] = NO_CHECK, u""
            elif key == u"water_added" and not value:
                if row.get("portion", sample) and water_added_ml is not None:
                    cell["value"] = _number_text(water_added_ml)
                else:
                    cell["placeholder"] = NOT_USED
            elif key == u"final_volume_ml" and not value and final_target is not None:
                cell["value"], cell["source"] = _number_text(final_target), u"method"
            elif key == u"spe_port" and not value and (port_preset or {}).get(sid):
                cell["value"] = port_preset[sid]
            elif key == u"amount_unit" and not value:
                cell["value"] = row.get("unit") or u""
            elif key.startswith(u"is_volume:") and not value:
                q = stage_quantities.quantity(stage, key[len(u"is_volume:"):], row.get("matrix") or u"")
                if q and q.get("amount") is not None:
                    cell["value"] = _number_text(q["amount"])
            if key in (u"chlorine_primary", u"chlorine_secondary") and not cell["text"]:
                # one check's answer as its icon: the failure mark only when the Result is positive
                held = recorded.get(sid) or {}
                cell["state"] = chlorine_check_state(
                    value, chlorine_state(held.get(u"chlorine_primary"), held.get(u"chlorine_secondary")))
            if c.get("unit_key"):
                # the unit recorded beside a reading linked to an instrument
                cell["unit"] = cell["value"] if key == c["unit_key"] else (recorded.get(sid) or {}).get(c["unit_key"]) or u""
            mine[key] = cell
        out[sid] = mine
    return out


def units_for_blank_matrix(rows):
    """A QC row with no matrix (a blank, a fortified blank) has no nominal of its own, so
    its amount unit would be left blank; it takes the unit the batch's samples share
    (one unit among them), else stays blank. Returns the same rows, mutated."""
    units = set(r.get("unit") for r in rows if r.get("role") in (None, u"", u"Sample") and r.get("unit"))
    if len(units) == 1:
        only = list(units)[0]
        for r in rows:
            if not r.get("unit") and not r.get("matrix"):
                r["unit"] = only
    return rows


def described_with_nominal(text, nom):
    """The stage's instruction with the figure of a "Weigh <n> <unit>" phrase read
    from the method profile's nominal for the matrix, so the instruction and the
    slip text give one number. `nom` is amount_checks.nominal's dict, or None
    (then the text stands as written)."""
    import re
    text = text or u""
    if not nom or nom.get("amount") is None or not nom.get("unit"):
        return text
    from senaite.pfas import amount_checks
    figure = u"%s %s" % (amount_checks._num(nom["amount"]), nom["unit"])
    return re.sub(r"(?<=\bWeigh )(?:a )?\d+(?:\.\d+)?\s*(?:mg|kg|g|mL)\b", figure, text, count=1)


def _chlorine_choices():
    from senaite.pfas import member_checks
    return member_checks.CHLORINE


def source_icons():
    """{"method", "changed"}: the Source icon of a value preset by the method, and of one changed."""
    from senaite.pfas import icons
    return {u"method": icons.tip(u"src-method", u"From the method"), u"changed": icons.tip(u"src-changed", u"Changed")}


def check_icons():
    """{state: the Check cell's icon} for the amount's Check column."""
    from senaite.pfas import amount_checks, icons
    return dict((k, icons.tip(i, w)) for k, i, w in amount_checks.CHECK_STATES)


def stage_view(stage, rows, matrix, mode, locks=None, form_text=u"normal", width=None, entry=None,
               portion_taken=u"", notice=None, ports=None, final=None, spike_url=None):
    """The dict the macro draws a stage from. `rows` are [{"sample_id",
    "role"}]; `locks` maps a column or element key to its class; `width` is
    one of WIDTHS, or None (any other value folds nothing: the guide folds by
    its own viewport rules). A stage with no layout keys, drawn at the bench,
    gets no `columns`: the guide's own table draws it."""
    from senaite.pfas import amount_checks
    stage = stage or {}
    locks = dict(locks or {})
    mode = mode if mode in MODES else u"bench"
    drawn = mode == u"design" or has_layout(stage)
    return {
        "stage": stage,
        "layout": _layout(stage, locks),
        "columns": _columns(stage, locks, entry, extras=(mode == u"bench")) if drawn else [],
        "ports": ports or {},
        "final": final or {},
        "spike_url": spike_url or u"",
        "entry": entry or u"",
        "portion_taken": portion_taken or u"",
        "notice": notice,
        "lot_headers": [list(h) for h in LOT_HEADERS],
        "portion_choices": [list(c) for c in amount_checks.PORTION_TAKEN],
        "check_icons": check_icons() if entry else {},
        "chlorine_icons": chlorine_icons(),
        "chlorine_choices": [list(c) for c in _chlorine_choices()],
        "source_icons": source_icons(),
        "locks": locks,
        "rows": list(rows or []),
        "matrix": matrix or u"",
        "mode": mode,
        "text_class": TEXT_CLASS.get(form_text, u""),
        "fold_class": FOLD_CLASS.get(width, u""),
    }


CAPTURE_COLUMNS = (u"amount", u"amount_unit", u"final_volume_ml", u"spe_port") + ENTRY_POSTED


def split_capture(edits):
    """(capture edits, member edits): the entries a form-drawn table posts,
    the capture columns kept apart from the per-sample ones."""
    capture = [e for e in edits or [] if e.get("column") in CAPTURE_COLUMNS]
    return capture, [e for e in edits or [] if e.get("column") not in CAPTURE_COLUMNS]


def sample_edits(capture, column):
    """[{"sample_id", "value", "unit"}] for the capture column the stage
    records, from a form-drawn table's capture entries."""
    units = dict((e["sample_id"], e.get("value") or u"") for e in capture if e.get("column") == u"amount_unit")
    out = []
    for e in capture:
        if e.get("column") != column:
            continue
        row = {"sample_id": e["sample_id"], "value": e.get("value") or u""}
        if column == u"amount":
            row["unit"] = units.get(e["sample_id"]) or u""
            for key in ENTRY_POSTED:
                held = [x for x in capture if x.get("sample_id") == e["sample_id"] and x.get("column") == key]
                if held:
                    row[key] = held[0].get("value") or u""
        out.append(row)
    return out


def member_verdicts(stage, edits, roles, matrices, ph_range_of):
    """(refusals, notes) from the per-sample values a stage posts: a Reading
    judged by its own limits and decimals, pH by the matrix's range, the
    chlorine check of each sample (a blank primary is refused, never a note).
    `roles` and `matrices` are {sample_id: role / matrix}; `ph_range_of`
    maps a matrix to (low, high) or None. A refusal is never lifted by a
    deviation note; a note is."""
    from senaite.pfas import member_checks as mc
    values = {}
    for e in edits or []:
        values.setdefault(e["sample_id"], {})[e["column"]] = e.get("value") or u""
    readings = dict((u"reading:%s" % r.get("name"), r) for r in (stage or {}).get("readings") or [])
    from senaite.pfas import stage_form
    columns = set(c["key"] for c in stage_form.sample_columns(stage or {}))
    refusals, notes = [], []

    def take(level, words):
        if level == u"refuse":
            refusals.append(words)
        elif level == u"note" and words:
            notes.append(words)
    for sid in _unique(edits):
        sample = (roles.get(sid) or u"Sample") == u"Sample"
        mine = values.get(sid, {})
        for key, reading in readings.items():
            if key in mine and (reading.get("rows") != u"samples" or sample):
                take(*mc.reading_verdict(sid, mine[key], reading))
        if u"ph" in mine:
            take(*mc.ph_verdict(sid, mine[u"ph"], ph_range_of(matrices.get(sid) or u"")))
        if sample and u"chlorine_primary" in columns:
            level, words, _q = mc.chlorine_verdict(sid, mine.get(u"chlorine_primary"), mine.get(u"chlorine_secondary"))
            take(level, words)
    return refusals, notes


def amount_verdicts(sample_edits, noms, held, skip=()):
    """(refusals, notes, slips) for the sample amounts of a stage read with an
    instrument. `noms` is {sample_id: the method's nominal}, `held` the kept
    member values. A sample in `skip` (its unit was already refused) is not judged
    again: one message per sample. A refused amount that a note can clear is also
    returned in `slips` as {"sample_id", "value", "words"}, so the screen can ask
    for the note; a confirmation kept for the same number clears it."""
    from senaite.pfas import amount_checks, member_record
    refusals, notes, slips = [], [], []
    for e in sample_edits or []:
        sid = e["sample_id"]
        if sid in skip:
            continue
        v = amount_checks.verdict(sid, e.get("value"), e.get("unit"), (noms or {}).get(sid),
                                  member_record.confirmation(held, sid, u"amount", e.get("value")))
        if v["outcome"] == u"refused":
            refusals.append(v["words"])
            if v.get("confirmable"):
                slips.append({"sample_id": sid, "value": e.get("value"), "words": v["words"]})
        elif v["outcome"] == u"note":
            notes.append(v["words"])
    return refusals, notes, slips


def volume_verdicts(sample_edits, target, held):
    """(refusals, notes, slips) for the final volumes of a stage against its target
    (mL). Only a slip is refused; it is returned in `slips` with its field so the one
    "Amount to confirm" note can clear it, and a confirmation kept for the same number
    clears it too. `held` is the kept member values."""
    from senaite.pfas import amount_checks, member_record
    refusals, notes, slips = [], [], []
    for e in sample_edits or []:
        sid = e["sample_id"]
        v = amount_checks.volume_verdict(sid, e.get("value"), target,
                                         member_record.confirmation(held, sid, u"final_volume", e.get("value")))
        if v["outcome"] == u"refused":
            refusals.append(v["words"])
            if v.get("confirmable"):
                slips.append({"sample_id": sid, "value": e.get("value"), "words": v["words"], "field": u"final_volume"})
        elif v["outcome"] == u"note":
            notes.append(v["words"])
    return refusals, notes, slips


def slip_confirmations(sample_edits, notes, slips, held, by, at, field=u"amount"):
    """(held, errors): the confirmations the posted notes earn. A note was typed against the
    value the screen showed as a slip (`slips`, as kept with the stage's draft), so it confirms
    only a posted value equal to that one; a changed value is judged afresh and gets no
    confirmation. `notes` is {sample_id: note}."""
    from senaite.pfas import amount_checks, member_record
    slipped = dict((s.get("sample_id"), s.get("value")) for s in slips or [] if isinstance(s, dict))
    errors = []
    for e in sample_edits or []:
        sid = e["sample_id"]
        note = ((notes or {}).get(sid) or u"").strip()
        if not note or sid not in slipped or not amount_checks.same_value(slipped[sid], e.get("value")):
            continue
        held, why = member_record.confirm(held, sid, field, e.get("value"), by, at, note)
        if why:
            errors.append(u"%s: %s" % (sid, why))
    return held, errors


# the lots table's six cells, in order, with the words of their header; scanning a label
# and receiving a new lot are entries of the row's menu, so no cell holds a button, and the
# lot's expiry and in-date chip sit under its number in the Lot cell
LOT_HEADERS = ((u"lot", u"Lot"), (u"left", u"Stock left"), (u"qty", u"Quantity used"),
               (u"total", u"Total consumed"), (u"source", u"Source"), (u"status", u"Lot status"))


def lot_quantities(stage, roles, matrix):
    """(quantities, not_used, per_sample) for the roles of a stage drawn on the
    lots table: {role: {"amount", "unit", "basis", "kind", "units"}} for each
    role the method sets a quantity for (`amount` None for a blank cell), the
    roles the method does not use for the matrix, and whether any quantity is
    per member (when none is, no figure is per sample)."""
    from senaite.pfas import stage_quantities
    out, off = {}, []
    for role in roles:
        if not stage_quantities.applies(stage, role, matrix):
            off.append(role)
        q = stage_quantities.quantity(stage, role, matrix)
        if q is not None:
            out[role] = dict(q, units=list(stage_quantities.units_of_kind(q["unit"])))
    return out, off, any(q["basis"] == u"member" for q in out.values())


def quantity_rows(rows, stage, matrix, members):
    """The reagent rows with what the quantity says: `qty_per`, `qty_unit`,
    `qty_basis` and `qty_members` as the analyst posted them (the method's
    own unit and basis when they posted none), `qty_used` the total as text
    (stage_quantities.total_text), and `qty_method` the method's prefill, kept
    only when the analyst changed the figure: no reason is asked."""
    from senaite.pfas import stage_quantities
    out = []
    for r in rows or []:
        r = dict(r)
        q = stage_quantities.quantity(stage, r.get("role") or u"", matrix) or {}
        per = (u"%s" % (r.get("qty_per") if r.get("qty_per") is not None else u"")).strip()
        unit = (r.get("qty_unit") or q.get("unit") or u"").strip()
        basis = r.get("qty_basis") or q.get("basis") or u"worksheet"
        basis = basis if basis in stage_quantities.BASES else u"worksheet"
        r["qty_per"], r["qty_unit"], r["qty_basis"], r["qty_members"] = per, unit, basis, members
        figure = amount_checks_number(per)
        if per and figure is not None:
            r["qty_used"] = stage_quantities.total_text(figure, unit, basis, members)
        elif not (r.get("qty_used") or u"").strip():
            r["qty_used"] = u""
        method = q.get("amount")
        prefill = u"" if method is None else (u"%d" % method if float(method) == int(method) else u"%s" % method)
        r.pop("qty_method", None)
        if prefill and per and not _same_figure(per, prefill):
            r["qty_method"] = prefill
        out.append(r)
    return out


def amount_checks_number(text):
    """The figure of a typed quantity, or None."""
    from senaite.pfas import amount_checks
    return amount_checks._number(text)


def _same_figure(a, b):
    from senaite.pfas import amount_checks
    return amount_checks.same_value(a, b)


def unit_refused(refusals, sample_ids):
    """The sample ids whose reading was refused for its unit (each refusal starts with the Sample ID)."""
    return set(sid for sid in sample_ids if any((r or u"").startswith(sid + u": ") for r in refusals))


def _unique(edits):
    seen, out = set(), []
    for e in edits or []:
        if e["sample_id"] not in seen:
            seen.add(e["sample_id"])
            out.append(e["sample_id"])
    return out


def example_rows(qc_roles):
    """The rows the designer draws a table with: DEMO-1 to DEMO-3, then one
    row per planned QC role, named <role>-1, with no values."""
    out = [{"sample_id": u"DEMO-%d" % n, "role": u"Sample"} for n in (1, 2, 3)]
    for role in qc_roles or []:
        out.append({"sample_id": u"%s-1" % role, "role": role})
    return out


def entry_for(session, nom):
    """How the amount is entered at this session: what the session pinned at
    its start ("measured_by"), never the live profile. A session that pinned
    nothing enters it as typed (a mass stays a mass)."""
    from senaite.pfas import amount_checks
    nom = dict(nom or {})
    nom["measured_by"] = (session or {}).get("measured_by") or u""
    return amount_checks.entry(nom)


def reading_criteria(stage):
    """{"reading:<name>": {"min", "max", "decimals", "unit"}} for each Reading
    on the plan stage: what the stage is judged against once it is complete."""
    out = {}
    for r in (stage or {}).get("readings") or []:
        if isinstance(r, dict) and r.get("name"):
            out[u"reading:%s" % r["name"]] = {
                "min": r.get("min"), "max": r.get("max"),
                "decimals": r.get("decimals"), "unit": r.get("unit") or u""}
    return out


def read_spec(stage, amount_units=None):
    """{column key: {"unit_key", "expected", "weighed", "label"}} for each column
    of the stage read with an instrument: the unit the method expects there (the
    sample amount's is per sample, from `amount_units` {sample_id: unit}; the final
    volume is mL; water and IS volumes their column's; a Reading's its own), and
    whether a mass on a balance stands for a volume (weighed). member_record.converted
    brings the values to it."""
    from senaite.pfas import amount_checks, stage_form
    readings = dict((u"reading:%s" % r.get("name"), r) for r in stage_form._readings(stage_form.stage_fields(stage)))
    out = {}
    for c in stage_form.sample_columns(stage):
        if not c.get("read_with"):
            continue
        key = c["key"]
        rule = {"unit_key": c["unit_key"], "label": c["heading"], "expected": u""}
        if key == u"amount_unit":
            key, rule["label"], rule["expected_for"] = u"amount", u"Sample amount", dict(amount_units or {})
        elif key == u"final_volume_ml":
            rule["expected"] = u"mL"
        elif key.startswith(u"reading:"):
            rule["expected"] = (readings.get(key) or {}).get("unit") or u""
        else:
            rule["expected"] = stage_form.MEMBER_UNITS.get(c.get("binding"), u"")
        dim = amount_checks.dimension(rule["expected"])
        rule["weighed"] = bool(dim and dim[0] == u"volume" and stage_form.link_kind(stage, c["read_with"]) == u"mass")
        out[key] = rule
    return out


# ── chlorine, the IS prefill, the final volume and the SPE ports ───────────────

def chlorine_state(primary, secondary):
    """u"clear" when the primary check is Negative, or Positive and the secondary
    Negative; u"present" when both are Positive; u"" while an answer is missing."""
    p, q = (primary or u"").strip().lower(), (secondary or u"").strip().lower()
    if p == u"negative":
        return u"clear"
    if p == u"positive":
        return u"present" if q == u"positive" else u"clear" if q == u"negative" else u""
    return u""


def chlorine_check_state(value, result=u""):
    """One check's answer as a state of chlorine_icons: u"clear" for Negative; for Positive
    u"present" (the failure mark) only when the Result is positive (`result`, chlorine_state,
    is u"present"), else u"positive" (the attention mark); u"" while it is not answered."""
    v = (value or u"").strip().lower()
    if v == u"negative":
        return u"clear"
    if v == u"positive":
        return u"present" if result == u"present" else u"positive"
    return u""


# a lot's status after the stage, by its value, as icons.status_mark draws a lot: nothing for
# a lot that is fine, used up dashed, quarantine flagged; its words are
# bench_queue.LOT_STATUS_CHOICES'
LOT_STATUS_SHAPES = {u"": None, u"exhausted": (u"lot-archived", None), u"quarantine": (u"lot", u"warn")}


def lot_status_icons():
    """{status value: the picture drawn before its word in the lot row's Lot status cell}."""
    from senaite.pfas import icons
    return dict((k, icons.svg(shape[0], hidden=True, mark=shape[1]) if shape else u"")
                for k, shape in LOT_STATUS_SHAPES.items())


def chlorine_icons():
    """{state: the Result cell's icon}: the diamond when both checks are Positive."""
    from senaite.pfas import icons
    return {u"present": icons.tip(u"fail", u"Chlorine present"), u"clear": icons.tip(u"pass", u"No chlorine"),
            u"positive": icons.tip(u"warn", u"Positive. The secondary check decides.")}


def is_prefills(stage, rows):
    """{sample_id: {column key: the method's text}} for each internal standard volume
    column of the stage: what the cell is prefilled with."""
    from senaite.pfas import stage_form, stage_quantities
    out = {}
    for c in stage_form.sample_columns(stage or {}):
        if not c["key"].startswith(u"is_volume:"):
            continue
        for r in rows or []:
            q = stage_quantities.quantity(stage, c["key"][len(u"is_volume:"):], r.get("matrix") or u"")
            if q and q.get("amount") is not None:
                out.setdefault(r["sample_id"], {})[c["key"]] = _number_text(q["amount"])
    return out


def with_methods(edits, prefills):
    """The member edits with the method's prefill kept as `method` on an internal
    standard volume the analyst changed. No reason is asked."""
    from senaite.pfas import amount_checks
    out = []
    for e in edits or []:
        e = dict(e)
        method = ((prefills or {}).get(e.get("sample_id")) or {}).get(e.get("column"))
        value = (e.get("value") or u"").strip()
        if method and value and not amount_checks.same_value(method, value):
            e["method"] = method
        out.append(e)
    return out


def _card_final_volume(rows, recorded, target):
    """What the final volume card draws: `target` as text, and per row its preset (the
    target, on a blank cell) with the source `method`, or the recorded value as it is."""
    out = []
    shown = _number_text(target) if target is not None else u""
    for r in rows or []:
        held = ((recorded or {}).get(r["sample_id"]) or {}).get(u"final_volume_ml") or u""
        out.append({"sample_id": r["sample_id"], "preset": held or shown,
                    "source": u"" if held or not shown else u"method"})
    return {"target": shown, "rows": out}


def same_for_all(rows, value):
    """{sample_id: value}: the one value for every row, once each."""
    value = (value or u"").strip()
    out = {}
    for r in rows or []:
        out[r["sample_id"]] = value
    return out


def _card_ports(rows, ports, rotate, last, blank):
    """{"prompt", "last_port", "preset"} for the SPE port card. With rotation on and
    ports listed, the blank takes the manifold's next port after `last` (None: no earlier
    blank; u"": the earlier one recorded no port) and the rest follow in order. Rotation
    off, or no ports, changes nothing."""
    from senaite.pfas import blank_ports
    none = {"prompt": u"", "last_port": u"", "preset": {}}
    if not rotate or not ports:
        return none
    port = blank_ports.next_port(ports, last or u"")
    names = [r["sample_id"] for r in rows or []]
    return {"prompt": blank_ports.prompt(blank, port) if blank in names else u"",
            "last_port": (u"Last blank: port %s" % last) if last else blank_ports.NO_EARLIER,
            "preset": blank_ports.fill(names, ports, blank, port)}
