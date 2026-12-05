# -*- coding: utf-8 -*-
"""Values entered per member at the bench, kept beside the samples rows.

    KEY                         the log key: log["member_values"]
    merge(values, edits)        -> {injection: {column: unicode}}
    of_stage(edits)             -> the edits a stage record keeps, cleaned
    frozen(stage_record, live)  -> the criteria a stage is judged against
    confirm(values, sample_id, field, value, by, at, note) -> (values, error)
    confirmation(values, sample_id, field, value) -> the confirmation, or None

Columns: water_added, ph, chlorine_primary, chlorine_secondary,
is_volume:<role> and reading:<name>. The values never enter the members (extraction_batch.KEY),
which are hashed. A blank value clears the column. A stage that was completed
is judged against the criteria its own record froze, never the live profile.
Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy

KEY = "member_values"
COLUMNS = (u"water_added", u"ph", u"chlorine_primary", u"chlorine_secondary")
IS_PREFIX = u"is_volume:"
READING_PREFIX = u"reading:"
# a slip (a value five times off) is confirmed with a note, on the member:
# values[member]["confirmations"][field] = {"by", "at", "note", "value"}
CONFIRMATIONS = u"confirmations"
CONFIRMABLE_FIELDS = (u"amount", u"final_volume")


def _text(value):
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


UNIT_PREFIX = u"unit:"


def known(column):
    column = _text(column)
    if column.startswith(UNIT_PREFIX) and len(column) > len(UNIT_PREFIX):
        # the unit a value was read in: beside its column, never alone
        return known(column[len(UNIT_PREFIX):]) or column[len(UNIT_PREFIX):] == u"final_volume_ml"
    return (column in COLUMNS or (column.startswith(IS_PREFIX) and len(column) > len(IS_PREFIX))
            or (column.startswith(READING_PREFIX) and len(column) > len(READING_PREFIX)))


def merge(values, edits):
    """The values with each edit applied; other members and columns are left
    alone, a blank value clears its column and an emptied member goes."""
    out = dict((k, copy.deepcopy(v)) for k, v in (values or {}).items() if isinstance(v, dict))
    for e in edits or []:
        sid, column = _text(e.get("sample_id")), _text(e.get("column"))
        if not sid or not known(column):
            continue
        value = _text(e.get("value"))
        if value:
            out.setdefault(sid, {})[column] = value
        else:
            out.get(sid, {}).pop(column, None)
            if sid in out and not out[sid]:
                del out[sid]
    return out


def of_stage(edits):
    """The entries a stage record keeps: [{"sample_id", "column", "value"}]
    for each known column, in the order made, with the method's figure as
    `method` where the analyst changed a prefilled value."""
    out = []
    for e in edits or []:
        if not isinstance(e, dict):
            continue
        sid, column = _text(e.get("sample_id")), _text(e.get("column"))
        if sid and known(column):
            entry = {"sample_id": sid, "column": column, "value": _text(e.get("value"))}
            if _text(e.get("method")):
                # the method's own figure, kept beside a value the analyst changed
                entry["method"] = _text(e.get("method"))
            out.append(entry)
    return out


def frozen(stage_record, live):
    """The criteria the stage was completed under; the live ones only for a
    stage that kept none."""
    kept = (stage_record or {}).get("criteria")
    return dict(kept) if kept else dict(live or {})


def confirm(values, sample_id, field, value, by, at, note):
    """Record that the analyst confirmed `value` for a member's `field` with
    a note. (values, u"") on success; the values untouched and the reason
    otherwise. The confirmation holds for the same number only, and none is
    kept for a value that is refused outright (not a number, 0 or less)."""
    sid, field, note, by = _text(sample_id), _text(field), _text(note), _text(by)
    if not sid or field not in CONFIRMABLE_FIELDS:
        return values, u"That value cannot be confirmed."
    from senaite.pfas.amount_checks import refused_outright
    if refused_outright(value):
        return values, u"That value is refused and cannot be confirmed."
    if not note:
        return values, u"Say why the value is right."
    if not by or not _text(at) or not _text(value):
        return values, u"Say who confirmed it, when, and which value."
    out = dict((k, dict(v)) for k, v in (values or {}).items() if isinstance(v, dict))
    held = dict(out.setdefault(sid, {}).get(CONFIRMATIONS) or {})
    held[field] = {"by": by, "at": _text(at), "note": note, "value": _text(value)}
    out[sid][CONFIRMATIONS] = held
    return out, u""


def confirmation(values, sample_id, field, value):
    """The confirmation given for this number ("40" and "40.0" are the same),
    else None: a changed value needs a new confirmation."""
    held = (((values or {}).get(_text(sample_id)) or {}).get(CONFIRMATIONS) or {}).get(_text(field))
    from senaite.pfas.amount_checks import same_value
    if isinstance(held, dict) and _text(held.get("note")) and same_value(held.get("value"), value):
        return dict(held)
    return None


def converted(edits, spec):
    """(edits, refusals, entered) with each linked reading brought to its expected
    unit. `spec` is {column key: {"unit_key", "expected" or "expected_for" {sample id: unit}, "weighed", "label"}};
    `edits` are [{"sample_id", "column", "value"}] holding the values and the
    units posted beside them. A value read in a unit of the expected dimension is
    replaced by its conversion and its unit entry by the expected unit; another
    dimension is refused (the entry left as typed). `entered` lists what was
    typed where a conversion changed it: [{"sample_id", "column", "value", "unit"}]."""
    from senaite.pfas import amount_checks as ac
    units = {}
    for e in edits or []:
        units[(_text(e.get("sample_id")), _text(e.get("column")))] = _text(e.get("value"))
    out, refusals, entered = [], [], []
    for e in edits or []:
        e = dict(e)
        sid, column = _text(e.get("sample_id")), _text(e.get("column"))
        rule = spec.get(column)
        if rule and _text(e.get("value")):
            unit = units.get((sid, rule["unit_key"]), u"")
            expected = _text((rule.get("expected_for") or {}).get(sid) or rule.get("expected"))
            value, words = ac.convert(e.get("value"), unit, expected, bool(rule.get("weighed")))
            if words:
                refusals.append(u"%s: %s %s" % (sid, _text(rule.get("label")) or column, words) if words != ac.NOT_A_NUMBER else
                                u"%s: %s" % (sid, words))
            elif unit and expected and not ac._same_unit(unit, expected):
                entered.append({"sample_id": sid, "column": column, "value": _text(e.get("value")), "unit": unit})
                e["value"] = value
                units[(sid, rule["unit_key"])] = expected
        out.append(e)
    for e in out:
        key = (_text(e.get("sample_id")), _text(e.get("column")))
        if key in units and any(r["unit_key"] == key[1] for r in spec.values()) and units[key] != _text(e.get("value")):
            e["value"] = units[key]
    return out, refusals, entered
