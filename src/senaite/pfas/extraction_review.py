# -*- coding: utf-8 -*-
"""What the guided extraction shows, and the summary of what it recorded
for Data Review and the logbook.

    mode(session, orders, view_order)  -> "edit" | "view" | "review" | "done"
    next_stage(orders, session)        -> the first stage not yet completed
    reopen(session, order, reason, by, at) -> (session, "") or (session, why)
    stage_summary(order, name, data)   -> one stage as the review shows it
    done_on(data)                      -> the day a stage was FIRST completed
    measured_table(session, members, log) -> one row per member, what was measured
    criteria_lines(session)            -> the accepted range each stage was judged by
    review_tables(session, stages_def, members, log) -> the tables the Review screen draws
    unconfirmed(stage_def, ticked)     -> the stage's checks left unticked
    review(session, stages_def)        -> every stage, in order
    finalise_refusal(session, stages_def, locks=None, members=None, rows=None, member_values=None,
                     matrix=None, reported_unit=None) -> why it may not be finalised, or None

A completed stage is corrected by reopening it with a reason: the previous
version is kept under "corrections" and travels with the stage (logbook PDF,
Data Review). After finalizing, a stage is never reopened here -- that is a
deviation. Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy


def _done(session):
    return set(u"%s" % k for k in ((session or {}).get("stages") or {}))


def next_stage(orders, session):
    done = _done(session)
    for o in sorted(orders or []):
        if u"%s" % o not in done:
            return o
    return None


def mode(session, orders, view_order=None):
    session = session or {}
    if session.get("finalized"):
        return u"done"
    if session.get("reopened") is not None:
        return u"edit"
    if view_order is not None and u"%s" % view_order in _done(session):
        return u"view"
    return u"review" if orders and next_stage(orders, session) is None else u"edit"


def reopen(session, order, reason, by, at):
    """Reopen a completed stage for correction, keeping what it held."""
    session = copy.deepcopy(session or {})
    key = u"%s" % order
    stage = (session.get("stages") or {}).get(key)
    if session.get("finalized"):
        return session, u"The extraction is finalised, so record a deviation instead."
    if stage is None:
        return session, u"That stage has not been completed."
    if not (reason or u"").strip():
        return session, u"Say why the stage is being corrected."
    previous = dict((k, v) for k, v in stage.items() if k != "corrections")
    stage.setdefault("corrections", []).append(
        {"at": at, "by": by, "reason": reason.strip(), "previous": previous})
    session["reopened"] = order
    session["current_stage"] = order
    return session, u""


def done_on(data):
    """"YYYY-MM-DD" the stage was first completed -- the day the work was
    done, which a correction does not move -- or "" when never."""
    data = data or {}
    first = ((data.get("corrections") or [{}])[0].get("previous") or {}).get("completed_at")
    at = u"%s" % (first or data.get("completed_at") or u"")
    # the stamp is UTC; the day is the laboratory's
    from senaite.pfas import print_doc
    return print_doc.lab_or(at, at[:10], u"%Y-%m-%d")


def unconfirmed(stage_def, ticked):
    """The checks the method's stage asks the chemist to tick
    (`confirmations`, set in the stage editor) that were not ticked."""
    ticked = set((t or u"").strip() for t in ticked or [])
    return [c for c in (stage_def or {}).get("confirmations") or []
            if (c or u"").strip() and c.strip() not in ticked]


def _rows(data, group):
    return [r for r in (data.get("reagents") or [])
            if isinstance(r, dict) and (r.get("group") or u"reagent") == group]


def _lot(r):
    row = {"role": r.get("role") or u"", "name": r.get("name") or u"",
           "lot": r.get("lot") or u"", "qty": r.get("qty_used") or u"",
           "from_inventory": bool(r.get("from_inventory"))}
    for key, source in ((u"per", u"qty_per"), (u"unit", u"qty_unit"), (u"basis", u"qty_basis"),
                        (u"members", u"qty_members"), (u"method", u"qty_method")):
        value = r.get(source)
        if value not in (None, u""):
            row[key] = value
    return row


def stage_summary(order, name, data, stage_def=None):
    """`stage_def`: the stage as the extraction's plan has it (its own
    questions name the answers)."""
    data = data or {}
    from senaite.pfas.stage_form import answer_rows
    out = {
        "order": order, "name": name or u"Stage %s" % order,
        "completed_at": data.get("completed_at") or u"",
        "analyst": data.get("analyst") or u"",
        "reagents": [_lot(r) for r in _rows(data, u"reagent")],
        "consumables": [_lot(r) for r in _rows(data, u"consumable")],
        "equipment": sorted((k, v) for k, v in (data.get("equipment_sns") or {}).items()),
        "samples": [{"sample_id": s.get("sample_id") or u"", "value": s.get("value") or u"",
                     "unit": s.get("unit") or u""} for s in data.get("samples") or []],
        "deviations": data.get("deviations") or u"",
        "confirmed": list(data.get("confirmed") or []),
        "answers": [list(r) for r in answer_rows(stage_def, data.get("answers"))],
        "homogenisation": list(data.get("homogenisation") or []),
        "warnings": list(data.get("warnings") or []),
        "corrections": [{"at": c.get("at") or u"", "by": c.get("by") or u"",
                         "reason": c.get("reason") or u""}
                        for c in data.get("corrections") or []],
    }
    # a key enters only when the stage record holds it, so a record finalised
    # before it existed hashes as it always did
    for key in (u"measured", u"criteria", u"portion_taken"):
        value = data.get({u"measured": u"members"}.get(key, key))
        if value:
            out[key] = copy.deepcopy(value)
    return out


def review(session, stages_def):
    """Every stage in order: recorded ones summarised, the rest marked
    missing; plus the counts the review screen and Data Review flag."""
    done = (session or {}).get("stages") or {}
    out = []
    for st in sorted(stages_def or [], key=lambda s: s.get("order", 0)):
        data = done.get(u"%s" % st.get("order"))
        row = stage_summary(st.get("order"), st.get("name"), data, st)
        row["recorded"] = data is not None
        out.append(row)
    return {
        "stages": out,
        "missing": [s["order"] for s in out if not s["recorded"]],
        "noted": sum(1 for s in out if s["warnings"]),
        "unnoted": [s["order"] for s in out if s["warnings"] and not s["deviations"]],
        "corrections": sum(len(s["corrections"]) for s in out),
    }


def _named(stages):
    return u" and ".join(u"%s %s" % (s.get("order"), s.get("name") or u"") for s in stages).replace(u"  ", u" ")


# what a missing value is called, and the stage field that records it
_VALUE_WORDS = {u"amount": u"sample amount (mL)", u"amount_unit": u"amount unit",
                u"final_volume": u"final volume (mL)", u"native_spike": u"native spike lot and volume",
                u"chlorine": u"chlorine check"}
_RECORDED_BY = {u"amount": (u"sample_capture", u"amount"), u"amount_unit": (u"sample_capture", u"amount"),
                u"final_volume": (u"sample_capture", u"final_volume"),
                u"chlorine": (u"member_column", u"chlorine")}
# the members' links a spike recovery is calculated from (extraction_batch.problems)
_LINK_PROBLEMS = (u"Choose the sample ", u"Choose the LFSM that ")


def _stage_of(stages_def, key):
    """The order of the stage whose form records the value, or None."""
    kind, binding = _RECORDED_BY.get(key, (None, None))
    for st in sorted(stages_def or [], key=lambda s: s.get("order", 0)):
        for f in st.get("fields") or []:
            if isinstance(f, dict) and f.get("type") == kind and f.get("binding") == binding:
                return st.get("order")
    return None


def _value_refusal(session, stages_def, locks, members, rows, member_values, matrix, reported_unit,
                   renames=None):
    """Why a pinned extraction lacks a value its results are calculated from:
    a missing results-class value (result_inputs.missing), or the lot or
    volume of a native spike, or the parent link of a spiked or duplicate
    member (extraction_batch.problems); None when none is lacking."""
    from senaite.pfas import extraction_batch as eb
    from senaite.pfas import result_inputs
    from senaite.pfas.doc_fields import utext
    held = set(l.get("key") for l in locks or [])
    found = result_inputs.missing(locks, rows, members, member_values, session, matrix, reported_unit,
                                  renames=renames)
    # a lot the results are calculated with (the internal standard) and no lot recorded: no
    # deviation note stands in for it
    lots = [g for g in found if g[1].startswith(u"lot:")]
    if lots:
        key = lots[0][1]
        lock = [l for l in locks or [] if l.get("key") == key][0]
        order = [s.get("order") for s in stages_def or [] if s.get("id") == lock.get("stage")]
        return (u"The extraction can't be finalised, because no %s lot is recorded. The method's results are calculated "
                u"with it, so record it at stage %s." % (utext(lock.get("role")), order[0] if order else utext(lock.get("stage"))))
    gaps = [g for g in found if g[1] in _VALUE_WORDS]
    if gaps:
        name, key = utext(gaps[0][0]), gaps[0][1]
        order = _stage_of(stages_def, key)
        where = u"Record it at stage %s" % order if order is not None else u"Record it on the worksheet"
        return (u"The extraction can't be finalised, because %s has no %s. %s, or remove the member from the worksheet."
                % (name, _VALUE_WORDS[key], where))
    if u"spike_links" in held:
        for why in eb.problems(members or [], presets=True):
            if any(why.startswith(head) for head in _LINK_PROBLEMS):
                return u"The extraction can't be finalised yet. %s" % utext(why)
    return None


def finalise_refusal(session, stages_def, locks=None, members=None, rows=None, member_values=None,
                     matrix=None, reported_unit=None, renames=None):
    """Why the extraction may not be finalised yet, or None. Finalised means
    every stage of its plan recorded: one missing, or one open for
    correction, refuses it, named; so does a plan with no stages. With the
    plan's `locks` given (a pinned extraction) it also needs the values the
    results are calculated from: the rows, members and member values in
    force, the matrix and its reporting unit. With none, it is as it was."""
    session = session or {}
    stages = sorted(stages_def or [], key=lambda s: s.get("order", 0))
    if not stages:
        return u"The extraction can't be finalised, because it has no planned stages."
    done = _done(session)
    missing = [s for s in stages if u"%s" % s.get("order") not in done]
    if missing:
        return u"The extraction can't be finalised, because %s %s %s not recorded." % (
            u"stages" if len(missing) > 1 else u"stage", _named(missing).strip(),
            u"are" if len(missing) > 1 else u"is")
    if session.get("reopened") is not None:
        open_ = [s for s in stages if u"%s" % s.get("order") == u"%s" % session["reopened"]] or \
            [{"order": session["reopened"]}]
        return u"The extraction can't be finalised, because stage %s is open for correction. Record it again first." % \
            _named(open_).strip()
    if locks is None:
        return None
    return _value_refusal(session, stages_def, locks, members, rows, member_values, matrix, reported_unit,
                          renames)


# ── What was measured, and the criteria it was judged by ─────────────────────

MEASURED_COLUMNS = ("name", "role", "made_from", "matrix", "amount", "amount_unit", "measured_by",
                    "measured_by_label", "bottle_full_g", "bottle_empty_g", "water", "spikes", "native_spike", "final_volume", "spe_port",
                    "note")


def _num(value):
    """A number as the lab reads it: 240.0 is "240", 2.5 stays "2.5"."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return u"%s" % (value if value is not None else u"")
    return (u"%d" % f) if f == int(f) else (u"%s" % round(f, 6))


def _spikes(values):
    """{role: text}: each per-member internal standard or surrogate volume
    (µL) under its own role, rounded as the checks round, in role order."""
    from collections import OrderedDict
    prefix = u"is_volume:"
    out = OrderedDict()
    for column in sorted(c for c in (values or {}) if c.startswith(prefix)):
        value = (values or {}).get(column)
        if value not in (None, u""):
            out[column[len(prefix):]] = _num(value)
    return out


def _text(value):
    return u"" if value is None else u"%s" % value


def _note(values, row):
    """The member's confirmation notes for the values as recorded now."""
    from senaite.pfas import amount_checks, member_record
    out = []
    for field, held in ((u"amount", row.get("amount")), (u"final_volume", row.get("final_volume_ml"))):
        c = member_record.confirmation({u"m": values}, u"m", field, _text(held))
        if c:
            out.append(amount_checks.CONFIRMED % (c.get("by") or u"", c.get("note") or u""))
    return u"; ".join(out)


def measured_table(session, members, log):
    """One row per member, an OrderedDict in MEASURED_COLUMNS order. Cells are
    text; a unit belongs in the column heading, "X (unit)", never in a cell:
    `amount` is the bare number and `amount_unit` its unit (it varies by row),
    `measured_by` is the key and `measured_by_label` its words, `spikes` an
    OrderedDict {role: volume} with one entry per internal standard or
    surrogate role. The samples rows (`log["samples"]`) are keyed by the
    injection name."""
    from collections import OrderedDict
    from senaite.pfas.extraction_batch import spike_of
    from senaite.pfas.method_profile_sections import MEASURED_BY
    labels = dict(MEASURED_BY)
    log = log or {}
    rows = dict(((r.get("sample_id") or u"").strip(), r) for r in log.get("samples") or []
                if isinstance(r, dict))
    ports = log.get("spe_ports") or {}
    values = log.get("member_values") or {}
    by_id = dict((m.get("id"), m) for m in members or [])
    pinned = (session or {}).get("measured_by") or u""
    out = []
    for m in members or []:
        name = m.get("injection") or m.get("id") or u""
        row = rows.get(name) or {}
        mine = values.get(name) or {}
        amount = _text(row.get("amount"))
        by = row.get("measured_by") or (pinned if amount else u"")
        parent = by_id.get(m.get("parent")) or {}
        spike = spike_of(m, members)[1]
        out.append(OrderedDict(zip(MEASURED_COLUMNS, (
            name, m.get("role") or u"", parent.get("injection") or parent.get("id") or u"",
            m.get("matrix") or u"", amount, (row.get("amount_unit") or u"") if amount else u"",
            by, labels.get(by, u""),
            _text(row.get("bottle_full_g")), _text(row.get("bottle_empty_g")),
            _text(mine.get("water_added")), _spikes(mine), _text(spike),
            _text(row.get("final_volume_ml")), _text(ports.get(name)), _note(mine, row)))))
    return out


def criteria_lines(session):
    """The accepted range each matrix was judged by, read from the stage
    records and never from the profile. One line per matrix."""
    stages = (session or {}).get("stages") or {}
    out = []
    for key in sorted(stages, key=lambda k: (len(u"%s" % k), u"%s" % k)):
        c = ((stages[key] or {}).get("criteria") or {}).get("amount")
        if not c:
            continue
        matrix, unit = c.get("matrix") or u"", c.get("unit") or u""
        if c.get("low") is None or c.get("high") is None:
            line = u"%s: no accepted range was entered" % matrix
        else:
            line = u"%s: accepted %s to %s %s, nominal %s %s" % (
                matrix, _num(c["low"]), _num(c["high"]), unit, _num(c.get("nominal")), unit)
        if line not in out:
            out.append(line)
    return out


def review_tables(session, stages_def, members, log):
    """What Review draws above the stage list, as plain data: the Extracted
    table (`measured_columns` [(key, heading)] and `measured` [{key: text}], as
    Data Review draws it), the pH and chlorine entries ([{sample, result}] and
    [{sample, primary, secondary}], in member order, chlorine as its words)
    and the accepted range each matrix was judged by. A sample with no pH or
    chlorine entry has no row; with no members every table is empty."""
    from senaite.pfas import extraction_logbook
    from senaite.pfas.member_checks import CHLORINE
    members, log = members or [], log or {}
    if not members:
        return {"measured_columns": [], "measured": [], "ph": [], "chlorine": [],
                "criteria_lines": criteria_lines(session)}
    columns, rows = extraction_logbook.measured_view(measured_table(session, members, log),
                                                     stages_def, members, log)
    words = dict(CHLORINE)
    values = log.get("member_values") or {}
    ph, chlorine = [], []
    for m in members:
        name = m.get("injection") or m.get("id") or u""
        mine = values.get(name) or {}
        if mine.get("ph") not in (None, u""):
            ph.append({"sample": name, "result": _text(mine["ph"])})
        first, second = mine.get("chlorine_primary"), mine.get("chlorine_secondary")
        if first not in (None, u"") or second not in (None, u""):
            chlorine.append({"sample": name, "primary": words.get(first, _text(first)),
                             "secondary": words.get(second, _text(second))})
    return {"measured_columns": columns, "measured": rows, "ph": ph, "chlorine": chlorine,
            "criteria_lines": criteria_lines(session)}


def per_sample_text(row):
    """What one sample used of a lot row, from a stage summary's row: "5 mL".
    Empty where the row records none or the quantity was for the worksheet."""
    per = row.get("per")
    if per in (None, u"") or (row.get("basis") or u"member") != u"member":
        return u""
    return (u"%s %s" % (per, row.get("unit") or u"")).strip()
