# -*- coding: utf-8 -*-
"""A stage's settings that vary by matrix or by member.

A stage keeps four keys beside its roles, held in the method profile's
`extraction_stages` and pinned with the session plan:

    quantities          {name: {"unit", "basis", "kind", "amounts": {matrix: number | "none"}}}
                        one entry per reagent role or consumable of the stage
    member_columns      the columns recorded per member beside the capture
    final_volume_ml     the final extract volume the lab aims for
    equipment_matrices  {label: [matrix, ...]}: the matrices a piece of equipment is
                        used for; a label with no entry is used for every matrix

A stage without these keys reads as it always did: nothing is preset, nothing
is excluded. No value is ever supplied here: a blank amount stays blank and
"none" is the lab's own statement that the role is not used for a matrix.

Pure: Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy

from senaite.pfas import doc_fields

UNITS = ("mL", "µL", "g", "each")
KIND = {"mL": "volume", "µL": "volume", "g": "mass", "each": "count"}
KINDS = ("reagent", "native_spike", "surrogate", "internal_standard")
BASES = ("member", "worksheet")
COLUMNS = ("water_added", "ph", "chlorine")
IS_VOLUME = "is_volume:"
NONE = "none"

try:                                   # Python 2
    _TEXT = (basestring,)              # noqa: F821
except NameError:                      # Python 3
    _TEXT = (str,)


def _text(v):
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v


def _is_text(v):
    return isinstance(v, _TEXT + (bytes,))


def _number(v):
    """The value as a float; None for blank, text, a flag or a non-finite number."""
    if isinstance(v, bool) or v is None or _is_text(v):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return f


def _names(stage, key):
    out = []
    for n in (stage or {}).get(key) or []:
        n = _text(n)
        if _is_text(n) and n.strip():
            out.append(n.strip())
    return out


def _entry(stage, name):
    q = (stage or {}).get("quantities")
    e = q.get(name) if isinstance(q, dict) else None
    return e if isinstance(e, dict) else None


def _amount(entry, matrix):
    amounts = entry.get("amounts")
    return amounts.get(matrix) if isinstance(amounts, dict) else None


def units_of_kind(unit):
    """The units that measure what this one does, in the order offered."""
    kind = KIND.get(unit)
    return tuple(u for u in UNITS if kind and KIND[u] == kind)


def quantity(stage, name, matrix):
    """The role's quantity for a matrix, or None when the stage sets none for
    it. `amount` is None for a blank cell and for Not used."""
    e = _entry(stage, name)
    if e is None:
        return None
    return {"amount": _number(_amount(e, matrix)),
            "unit": _text(e.get("unit")) or "",
            "basis": _text(e.get("basis")) or "",
            "kind": _text(e.get("kind")) or ""}


def applies(stage, name, matrix):
    """False only when the stage says Not used for the role in this matrix."""
    e = _entry(stage, name)
    return not (e is not None and _amount(e, matrix) == NONE)


def native_spike_volume(stages, matrix):
    """The native spike's volume in µL for a matrix, an mL amount converted to
    µL: the first native spike role, in stage order, that has an amount for it."""
    if isinstance(stages, dict):
        stages = [stages]
    for st in stages or []:
        quantities = (st or {}).get("quantities")
        if not isinstance(quantities, dict):
            continue
        listed = _names(st, "reagent_roles") + _names(st, "consumables")
        for name in listed + sorted(n for n in quantities if n not in listed):
            e = quantities.get(name)
            if not isinstance(e, dict) or e.get("kind") != "native_spike":
                continue
            amount = _number(_amount(e, matrix))
            if amount is None:
                continue
            if e.get("unit") == "µL":
                return amount
            if e.get("unit") == "mL":
                return amount * 1000.0
    return None


def equipment_for(stage, matrix):
    """The stage's equipment that is used for this matrix."""
    out = []
    held = (stage or {}).get("equipment_matrices")
    held = held if isinstance(held, dict) else {}
    for label in _names(stage, "equipment"):
        used = held.get(label)
        if isinstance(used, list) and matrix not in used:
            continue
        out.append(label)
    return out


def _column_ok(stage, col, roles=None):
    if col in COLUMNS:
        return True
    held = _names(stage, "reagent_roles") if roles is None else roles
    return col.startswith(IS_VOLUME) and col[len(IS_VOLUME):] in held


def member_columns(stage):
    """The per-member columns the stage records, in the order chosen."""
    cols = (stage or {}).get("member_columns")
    if not isinstance(cols, list):
        return []
    out = []
    for c in cols:
        c = _text(c)
        if _is_text(c) and _column_ok(stage, c) and c not in out:
            out.append(c)
    return out


def final_volume_target(stage):
    """The final volume the lab aims for in mL, or None."""
    v = _number((stage or {}).get("final_volume_ml"))
    return v if v is not None and v > 0 else None


def total(amount, basis, members):
    """The quantity used by the whole worksheet: per member times the members,
    or the worksheet's own figure. None when either is not known."""
    a = _number(amount)
    if a is None:
        return None
    if basis == "worksheet":
        return a
    n = _number(members)
    return a * n if n is not None else None


def _shown(v):
    s = ("%.6f" % v).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def total_text(amount, unit, basis, members):
    """The total with its unit, "35 mL"; empty when the amount is blank."""
    t = total(amount, basis, members)
    if t is None:
        return ""
    return ("%s %s" % (_shown(t), unit or "")).strip()


def _u(value):
    return doc_fields.utext(value)


def _listed(values):
    out = []
    for n in values or []:
        n = _text(n)
        if _is_text(n) and n.strip():
            out.append(n.strip())
    return out


def problems(stage, matrices=None, roles=None, consumables=None, equipment=None):
    """Sentences for what is wrong with the stage's four keys; [] when fine.
    With `matrices`, an amount or a use for a matrix the method does not hold
    is refused. `roles`, `consumables` and `equipment` are the names the facts
    may be keyed by; each defaults to the stage's own, so a stage frozen in an
    issued form is judged by the names the form holds."""
    out = []
    st = stage or {}
    roles = _names(st, "reagent_roles") if roles is None else _listed(roles)
    consumables = _names(st, "consumables") if consumables is None else _listed(consumables)
    gear = _names(st, "equipment") if equipment is None else _listed(equipment)
    listed = roles + consumables
    held = None if matrices is None else [_text(m) for m in matrices]
    q = st.get("quantities")
    if q is not None and not isinstance(q, dict):
        out.append("Quantities must be a list of roles with their amounts.")
        q = {}
    for name in sorted((q or {}), key=lambda n: _u(n)):
        e = q[name]
        where = "Quantities: '%s'" % _u(name)
        if _text(name) not in listed:
            out.append("%s is not a role or consumable of this stage." % where)
            continue
        if not isinstance(e, dict):
            out.append("%s has no settings." % where)
            continue
        if e.get("unit") not in UNITS:
            out.append("%s needs a unit: %s." % (where, ", ".join(UNITS)))
        if e.get("basis") not in BASES:
            out.append("%s needs a basis: per member or per worksheet." % where)
        if e.get("kind") not in KINDS:
            out.append("%s needs a kind: reagent, native spike, surrogate or internal standard." % where)
        amounts = e.get("amounts")
        if amounts is None:
            amounts = {}
        if not isinstance(amounts, dict):
            out.append("%s: the amounts must be one per matrix." % where)
            continue
        for matrix in sorted(amounts, key=lambda m: _u(m)):
            v = amounts[matrix]
            if held is not None and _text(matrix) not in held:
                out.append("%s: the method does not hold the matrix '%s'." % (where, _u(matrix)))
            if v is None or v == NONE:
                continue
            n = _number(v)
            if n is None or n < 0:
                out.append("%s: the amount for %s must be a number, 0 or more, or Not used." % (where, _u(matrix)))
    cols = st.get("member_columns")
    if cols is not None and not isinstance(cols, list):
        out.append("Per-member columns must be a list.")
        cols = []
    for c in cols or []:
        c = _text(c)
        if not _is_text(c) or _column_ok(st, c, roles):
            continue
        if c.startswith(IS_VOLUME):
            out.append("Per-member columns: '%s' is not a reagent role of this stage." % _u(c[len(IS_VOLUME):]))
        else:
            out.append("Per-member columns: '%s' is not a column." % _u(c))
    if st.get("final_volume_ml") not in (None, ""):
        if final_volume_target(st) is None:
            out.append("The final volume target must be a number above 0.")
    em = st.get("equipment_matrices")
    if em is not None and not isinstance(em, dict):
        out.append("Used for matrices must be one list per equipment label.")
        em = {}
    for label in sorted((em or {}), key=lambda n: _u(n)):
        used = em[label]
        if _text(label) not in gear:
            out.append("Used for matrices: '%s' is not equipment of this stage." % _u(label))
        if not isinstance(used, list):
            out.append("Used for matrices: '%s' needs a list of matrices." % _u(label))
            continue
        for matrix in used:
            if held is not None and _text(matrix) not in held:
                out.append("Used for matrices: the method does not hold the matrix '%s'." % _u(matrix))
    return out


def _fact_names(stage):
    """[(what, name)] for every name the stage's facts are keyed by."""
    out = []
    for key, what in (("quantities", "Quantities"), ("equipment_matrices", "Used for matrices")):
        facts = (stage or {}).get(key)
        if isinstance(facts, dict):
            out.extend((what, _text(n)) for n in sorted(facts, key=lambda n: _u(n)))
    return out


def orphans(stored_stage, in_force_stage, draft_stage, aliases):
    """Sentences for the facts of the stored stage that no stage uses: not a
    role, consumable or equipment of the stage in force, nor of the draft, and
    not an older label of one the form renamed (`aliases` is {old: new} for the
    stage). Listed for removal, never refused."""
    held = set()
    for st in (in_force_stage, draft_stage):
        for key in ("reagent_roles", "consumables", "equipment"):
            held.update(_names(st, key))
    moved = aliases if isinstance(aliases, dict) else {}
    held.update(_text(old) for old, new in moved.items() if _text(new) in held)
    stored = stored_stage or {}
    place = stored.get("order")
    if place is None:
        place = (in_force_stage or {}).get("order")
    out = []
    for what, name in _fact_names(stored):
        if name not in held:
            out.append("%s for '%s' at stage %s: no stage uses it" % (what, _u(name), _u(place)))
    return out


def follow_rename(stage, old, new):
    """The stage with the facts kept under `old` moved to `new`. A fact already
    stored under `new` wins and the old one stays, as an orphan to remove;
    nothing is deleted."""
    out = copy.deepcopy(stage or {})
    old, new = _text(old), _text(new)
    for key in ("quantities", "equipment_matrices"):
        facts = out.get(key)
        if isinstance(facts, dict) and old in facts and old != new and new not in facts:
            facts[new] = facts.pop(old)
    cols = out.get("member_columns")
    if isinstance(cols, list):
        was, now = IS_VOLUME + old, IS_VOLUME + new
        if was in cols and now not in cols:
            out["member_columns"] = [now if _text(c) == was else c for c in cols]
    return out
