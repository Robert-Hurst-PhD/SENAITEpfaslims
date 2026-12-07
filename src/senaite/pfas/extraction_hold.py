# -*- coding: utf-8 -*-
"""The release verdict of an extraction record: does it hold every value the
results are calculated from?

    judge(plan_locks, live_locks, rows_in_force, members_in_force, member_values, session,
          matrix, reported_unit, form_issued, first_issue_at, run=None, lims=False,
          prerequisites=None)
        -> {"verdict": "pass"|"fail"|"blocked", "missing": [(sample_id, key, words)],
            "notes": [words], "words": words}
    run_of(members_in_force, ran, lot_unreadable) -> {"method_blanks", "lot_unread"}
    verified_before_gate(verified_at, gate_since) -> bool
    strip_rows(missing, rows_with=None) -> [{"words", "samples", "fix", "key"}]
    refusal_words(ws_id, missing) -> words

A pinned record (`plan_locks` given) is judged on the locks it was started
with, plus the values the worker reads from the live profile. An unpinned
record started after the method's first issue is judged on the live locks:
the absence of a pin is never trusted. One started before it lists its gaps
as notes, and under "lims" only the amount, its unit and the final volume
hold it. Nothing here names a method.

`prerequisites` is the words of `result_inputs.prerequisites(profile, matrix)`:
each one a gap (Sample ID "", key "prerequisite_<n>") on a pinned record and on
one judged on the live locks; a note on one started before the first
issue. `run` is `run_of(...)`: the method blanks that ran and the spiked
members whose lot cannot be read, which L14 and the spike check need.

Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import datetime
import re

from senaite.pfas import result_inputs as RI

NOT_HELD = u"No extraction form is issued for this method, so nothing is held"
NO_RECORD = u"No extraction record on this worksheet."
NOT_FINAL = u"Judged once the extraction record is finalised."
UNREADABLE = u"This isn't evaluated, because the extraction record can't be read."
BEFORE_FIRST = u"This extraction started before an extraction form was issued, so missing values are listed but not held."
ALL_PRESENT = u"Every value the results need is recorded."

# the values the worker reads from the live profile, whatever the pin says
LIVE_KEYS = (u"amount", u"amount_unit", u"final_volume")
# a value an amendment can correct: it lives on the samples row
AMENDABLE = frozenset(LIVE_KEYS)

LABELS = {u"amount": u"sample amount", u"amount_unit": u"amount unit", u"final_volume": u"final volume (mL)",
          u"native_spike": u"native spike lot or volume", u"chlorine": u"chlorine check",
          u"subtraction_blank": u"subtraction blank"}
PREREQUISITE = u"prerequisite"
GROUP_LABELS = {u"amount": u"Sample amount", u"amount_unit": u"Amount unit", u"final_volume": u"Final volume",
                u"native_spike": u"Native spike", u"chlorine": u"Chlorine check",
                u"subtraction_blank": u"Subtraction blank"}
SINGLE = {u"amount": u"no sample amount recorded, so its results cannot be calculated.",
          u"amount_unit": u"no amount unit recorded, so its results cannot be calculated.",
          u"final_volume": u"final volume not recorded, so its results cannot be calculated.",
          u"native_spike": u"no native spike volume recorded."}
SHOWN = 5


def _t(value):
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


def _keep(locks, keys):
    return [l for l in locks or [] if l.get("key") in keys]


def _before(a, b):
    try:
        return a < b
    except TypeError:
        return False


def _result(verdict, words, missing=None, notes=None):
    return {"verdict": verdict, "words": words, "missing": list(missing or []), "notes": list(notes or [])}


def _lines(missing):
    return [_t(w) for _s, _k, w in missing]


def judge(plan_locks, live_locks, rows_in_force, members_in_force, member_values, session, matrix,
          reported_unit, form_issued, first_issue_at, run=None, lims=False, prerequisites=None, renames=None):
    """The verdict on one extraction record (the module's docstring)."""
    if not form_issued:
        return _result("pass", NOT_HELD)
    if session is None:
        return _result("blocked", UNREADABLE)
    if not session.get("finalized"):
        return _result("blocked", NOT_FINAL)
    args = (rows_in_force, members_in_force, member_values, session, matrix, reported_unit)
    live = list(live_locks or [])
    needs = [(u"", u"%s_%d" % (PREREQUISITE, n), _t(w)[:1].upper() + _t(w)[1:] + u".")
             for n, w in enumerate(prerequisites or []) if _t(w)]
    if plan_locks is not None:
        return _verdict(RI.missing(RI.union(plan_locks, _keep(live, LIVE_KEYS)), *args, run=run,
                                   renames=renames) + needs, [])
    started = session.get("started_at")
    if not (bool(first_issue_at) and bool(started) and _before(started, first_issue_at)):
        return _verdict(RI.missing(live, *args, run=run, renames=renames) + needs, [])
    # started before the method's first issue, with no pin: its gaps are listed
    held = _keep(live, LIVE_KEYS) if lims else []
    rest = [l for l in live if l not in held]
    notes = _lines(RI.missing(rest, *args, run=run, renames=renames) + needs)
    return _verdict(RI.missing(held, *args, run=run, renames=renames), [BEFORE_FIRST] + notes if notes else [])


def run_of(members_in_force, ran, lot_unreadable):
    """What the run adds to the verdict: {"method_blanks": the names of the
    method blanks that ran, "lot_unread": the names of the spiked members whose
    spike lot's concentrations cannot be read}. `ran` is the injection names
    the run holds results for (None: unknown, so no blank is counted);
    `lot_unreadable(lot number)` is True for a lot that cannot be read."""
    from senaite.pfas import extraction_batch as eb
    members = [m for m in members_in_force or [] if isinstance(m, dict) and not m.get("withheld")]
    ran = set(_t(n) for n in ran or [])
    names = [RI._name(m) for m in members if m.get("role") == u"MB" and RI._name(m) in ran]
    unread = []
    for m in members:
        if m.get("role") not in eb.SPIKED or not (eb.records_spike(m) or m.get("role") == eb.FOLLOWS_LFSM):
            continue
        lot, _volume = eb.spike_of(m, members_in_force)
        if lot and lot_unreadable(lot):
            unread.append(RI._name(m))
    return {"method_blanks": names, "lot_unread": unread}


def _verdict(gaps, notes):
    if gaps:
        return _result("fail", u" ".join(_lines(gaps)), gaps, notes)
    return _result("pass", ALL_PRESENT, notes=notes)


# ── the clock: a worksheet verified before the gate keeps the five items ─────

_STAMP = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$")


def _moment(text):
    """A UTC datetime from an ISO stamp, or None."""
    m = _STAMP.match(_t(text))
    if not m:
        return None
    y, mo, d, h, mi, s, zone = m.groups()
    try:
        at = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    except ValueError:
        return None
    if zone and zone != u"Z":
        sign = -1 if zone[0] == u"-" else 1
        digits = zone[1:].replace(u":", u"")
        at -= sign * datetime.timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return at


def verified_before_gate(verified_at, gate_since):
    """True only when both times are set and the worksheet was verified before
    the gate was put in place. Data Review and the QC Review package both ask
    it, and neither draws nor prints the sixth item when it is True."""
    a, b = _moment(verified_at), _moment(gate_since)
    return a is not None and b is not None and a < b


# ── the words ────────────────────────────────────────────────────────────────

def _is_lot(key):
    """A results lot of a stage role (result_inputs: "lot:<role>")."""
    return _t(key).startswith(u"lot:")


def strip_rows(missing, rows_with=None):
    """One row per value, grouped when one value is missing on several samples:
    [{"words", "samples", "fix", "key"}]. The fix is "amend" for a value a
    samples row carries (rows_with: the Sample IDs that have one; None means
    every sample does), else "send_back" to the stage."""
    order, by_key = [], {}
    for sample_id, key, words in missing or []:
        if key not in by_key:
            by_key[key] = []
            order.append(key)
        by_key[key].append((_t(sample_id), _t(words)))
    out = []
    for key in order:
        found = by_key[key]
        names = []
        for s, _w in found:
            if s not in names:
                names.append(s)
        if len(names) > 1:
            label = GROUP_LABELS.get(key) or _t(key).capitalize()
            words = u"%s not recorded for %d samples: %s." % (label, len(names), u", ".join(names))
        else:
            tail = SINGLE.get(key)
            words = (u"%s: %s" % (names[0], tail)) if tail else found[0][1]
        amend = key in AMENDABLE and all(rows_with is None or s in rows_with for s in names)
        # a lot the results are calculated with is the stage's, never a sample's
        out.append({"words": words, "samples": [] if _is_lot(key) else names,
                    "fix": "amend" if amend else "send_back", "key": key})
    return out


def refusal_words(ws_id, missing):
    """The words an issue is refused with."""
    items = []
    for sample_id, key, _w in missing or []:
        label = u"method setting" if _t(key).startswith(PREREQUISITE) else (LABELS.get(key) or _t(key))
        item = (u"%s %s" % (_t(sample_id), label)).strip()
        if _is_lot(key):
            item = u"the %s lot at stage %s" % (_t(key)[4:], _t(sample_id))
        if item not in items:
            items.append(item)
    more = len(items) - SHOWN
    shown = u", ".join(items[:SHOWN]) + (u" and %d more" % more if more > 0 else u"")
    return (u"The extraction record of worksheet %s lacks a value the results need: %s. "
            u"Open Data Review, Extraction." % (_t(ws_id), shown))
