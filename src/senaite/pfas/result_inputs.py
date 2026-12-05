# -*- coding: utf-8 -*-
"""The values a method's results are calculated from, derived from its settings.

A value is locked for exactly the members whose result, or QC recovery, the
worker computes from it under the method's settings (never by a method id):

    needed(profile, matrix=None) -> [lock]     the lock set; without a matrix, the union
    union(a, b)                  -> [lock]     by key, the stronger class winning
    prerequisites(profile, matrix) -> [words]  method facts the sample correction needs
    form_problems(definition, locks, renames=None) -> [words]   what a form lacks, to refuse
    results_gaps(definition, locks, renames=None)  -> [label]   the results-class labels it lacks
    missing(locks, rows, members, member_values, session, matrix, reported_unit, run=None)
                                 -> [(sample_id, key, words)]   what a record lacks
    untagged_words(profile), waiting(profile, matrix)

Classes: "results" (a calculation reads it), "method" (documented, not read),
"system" (set by Start and Finalise) and "outside" (recorded on its own page).
A lock is {"key", "label", "class", "where", "binding", "role", "stage",
"matrices", "per", "why", "store"}; `where` is "stage", "outside" or "system"
and `store` is the place the value is kept, for the checks that read it.

Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, division, unicode_literals

import copy

from senaite.pfas import sample_correction as SC

CLASSES = (u"results", u"method", u"system", u"outside")
CLASS_WORDS = {"results": u"Needed for results", "method": u"Required by the method",
               "system": u"Set by the system", "outside": u"Recorded outside the stages"}
CLASS_ICON = {"results": "lock-results", "method": "lock-method", "system": "set-by-system",
              "outside": "recorded-outside"}
WHERE = {u"results": u"stage", u"method": u"stage", u"system": u"system", u"outside": u"outside"}
TAGGED_KINDS = (u"internal_standard", u"surrogate")
UNTAGGED = u"No role is marked as the internal standard in the method profile, so its lot cannot be locked."
WAITING = u"Locked once the sample correction is LIMS"
WHY_SPIKE = u"Its spike recovery is calculated from it."
WHY_RESULT = u"Its results are calculated from it."
WHY_METHOD = u"The method records it for every sample."
WHY_RECORD = u"The method records it."


def _t(value):
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


def _mode(profile):
    mode = _t((profile or {}).get("sample_correction"))
    return mode if mode in SC.MODES else SC.NOMINAL


def _lock(key, label, cls, store, why, per=u"member", binding=None, role=None, stage=None):
    return {"key": key, "label": label, "class": cls, "where": WHERE[cls], "binding": binding,
            "role": role, "stage": stage, "matrices": None, "per": per, "why": why, "store": store}


def _stages(profile):
    return [s for s in (profile or {}).get("extraction_stages") or [] if isinstance(s, dict)]


def _tagged(profile, matrix):
    """[(stage, role, quantity entry)] of the roles tagged internal standard or surrogate."""
    from senaite.pfas import stage_quantities as sq
    out = []
    for st in _stages(profile):
        quantities = st.get("quantities")
        if not isinstance(quantities, dict):
            continue
        for role in sorted(quantities):
            e = quantities[role]
            if isinstance(e, dict) and e.get("kind") in TAGGED_KINDS and (
                    matrix is None or sq.applies(st, role, matrix)):
                out.append((st, _t(role), e))
    return out


def _spe_port_used(profile, matrix):
    from senaite.pfas import stage_quantities as sq
    from senaite.pfas.bench_queue import equipment_family, SPE_MANIFOLD
    if ((profile or {}).get("extraction_batch") or {}).get("rotate_blank_port"):
        return True
    return any(equipment_family(_t(e)) == SPE_MANIFOLD
               for st in _stages(profile) for e in sq.equipment_for(st, matrix))


def _for_matrix(profile, matrix):
    from senaite.pfas.method_profile_sections import bench_checks
    from senaite.pfas.extraction_batch import SPIKED
    mode = _mode(profile)
    out = []
    if mode == SC.LIMS:
        out.append(_lock("amount", u"Sample amount", u"results", u"samples[].amount", WHY_RESULT,
                         binding=u"amount"))
        out.append(_lock("amount_unit", u"Amount unit", u"results", u"samples[].amount_unit", WHY_RESULT,
                         binding=u"amount"))
        out.append(_lock("amount_figures", u"Amount figures", u"results", u"samples[].amount_sig_figs",
                         WHY_RESULT, binding=u"amount"))
        out.append(_lock("final_volume", u"Final volume (mL)", u"results", u"samples[].final_volume_ml",
                         WHY_RESULT, binding=u"final_volume"))
    elif mode == SC.INSTRUMENT:
        out.append(_lock("amount", u"Sample amount", u"results", u"samples[].amount", WHY_SPIKE,
                         per=u"spiked", binding=u"amount"))
        out.append(_lock("amount_unit", u"Amount unit", u"results", u"samples[].amount_unit", WHY_SPIKE,
                         per=u"spiked", binding=u"amount"))
        out.append(_lock("amount_figures", u"Amount figures", u"results", u"samples[].amount_sig_figs",
                         WHY_SPIKE, per=u"spiked", binding=u"amount"))
        out.append(_lock("final_volume", u"Final volume (mL)", u"method", u"samples[].final_volume_ml",
                         WHY_METHOD, binding=u"final_volume"))
    qca = (profile or {}).get("qc_acceptance") or {}

    def runs(*roles):
        return any((qca.get(r) or {}).get("enabled") for r in roles)
    if runs(*sorted(SPIKED)):
        out.append(_lock("native_spike", u"Native spike lot and volume", u"outside", u"members[].spike_lot",
                         WHY_SPIKE, per=u"spiked"))
    if runs(u"LFSM", u"LFSMD", u"Dup", u"MxB"):
        out.append(_lock("spike_links", u"Spike parent, level and LFSM link", u"outside", u"members[].parent",
                         WHY_RESULT))
    out.append(_lock("dilution", u"Dilution parent, fold and route", u"outside", u"samples[].dilution_of",
                     WHY_RESULT, per=u"dilution"))
    out.append(_lock("extraction_date", u"Extraction date", u"system", u"table.extraction_date", WHY_RECORD))
    out.append(_lock("finalised_at", u"Finalised time", u"system", u"session.finalized_at", WHY_RECORD))
    if bench_checks(profile, matrix)["chlorine"]:
        out.append(_lock("chlorine", u"Chlorine check", u"results", u"member_values.chlorine_primary",
                         WHY_RESULT, per=u"sample", binding=u"chlorine"))
    for st, role, e in _tagged(profile, matrix):
        sid = _t(st.get("id"))
        out.append(_lock(u"lot:" + role, u"%s lot" % role, u"results", u"stages.reagents", WHY_RESULT,
                         binding=u"reagent_role", role=role, stage=sid))
        if e.get("basis") == u"member":
            out.append(_lock(u"is_volume:" + role, u"%s volume (µL)" % role, u"method",
                             u"member_values.is_volume:" + role, WHY_METHOD, binding=u"is_volume",
                             role=role, stage=sid))
    if (profile or {}).get("blank_subtraction"):
        out.append(_lock("subtraction_blank", u"The subtraction blank", u"outside", u"members[].subtract",
                         WHY_RESULT, per=u"worksheet"))
    if _spe_port_used(profile, matrix):
        out.append(_lock("spe_port", u"SPE port", u"method", u"log.spe_ports", WHY_METHOD,
                         binding=u"spe_port"))
    return out


def _rank(cls):
    return CLASSES.index(cls) if cls in CLASSES else len(CLASSES)


def union(a, b):
    """The locks of two sets, by key, the stronger class winning and the
    matrices joined (None, every matrix, wins)."""
    out, order = {}, []
    for lock in list(a or []) + list(b or []):
        key = lock["key"]
        if key not in out:
            out[key] = copy.deepcopy(lock)
            order.append(key)
            continue
        have = out[key]
        if _rank(lock["class"]) < _rank(have["class"]):
            keep = have["matrices"]
            have.update(copy.deepcopy(lock))
            have["matrices"] = keep
        if have["matrices"] is None or lock["matrices"] is None:
            have["matrices"] = None
        else:
            have["matrices"] = sorted(set(have["matrices"]) | set(lock["matrices"]))
    return [out[k] for k in order]


def needed(profile, matrix=None):
    """The locks for one matrix, or without a matrix the union over the
    method's matrices (`matrices` then names those that lock a value, None
    where every matrix does)."""
    if matrix is not None:
        return _for_matrix(profile, matrix)
    matrices = [m for m in (profile or {}).get("supported_matrices") or [] if _t(m)]
    if not matrices:
        return _for_matrix(profile, None)
    merged = []
    for m in matrices:
        sets = _for_matrix(profile, m)
        for lock in sets:
            lock["matrices"] = [m]
        merged = union(merged, sets)
    for lock in merged:
        if lock["matrices"] is not None and set(lock["matrices"]) >= set(matrices):
            lock["matrices"] = None
    return merged


def prerequisites(profile, matrix):
    """The method facts the sample correction needs for a matrix, as the
    words of what is missing."""
    profile, out = profile or {}, []
    mode = _mode(profile)
    if mode == SC.NOMINAL:
        factors = [e for e in profile.get("matrix_factors") or []
                   if isinstance(e, dict) and e.get("matrix") == matrix]
        if not any(_positive(e.get("factor")) for e in factors):
            out.append(u"the method sets no matrix factor for %s, so its results would stay on the "
                       u"extract basis" % _t(matrix))
    if mode == SC.LIMS:
        unit = _t((profile.get("unit_map") or {}).get(matrix)).lower()
        if unit not in SC._PER_GRAM and unit not in SC._PER_ML:
            out.append(u"the method sets no reporting unit for %s that the sample correction knows" % _t(matrix))
    if _t(profile.get("spike_basis")) == u"before":
        from senaite.pfas import amount_checks
        if amount_checks.nominal(profile, matrix) is None:
            out.append(u"the method sets no nominal amount for %s, so spike levels cannot be scaled" % _t(matrix))
    return out


def untagged_words(profile):
    """UNTAGGED when no stage quantity tags an internal standard or surrogate role."""
    return u"" if _tagged(profile, None) else UNTAGGED


def waiting(profile, matrix):
    """Why the amount is not locked yet: the method sets no sample correction."""
    return {"amount": WAITING, "amount_unit": WAITING} if _mode(profile) == SC.NOMINAL else {}


# ── what a form lacks ────────────────────────────────────────────────────────

def role_names(lock, renames):
    """The labels a lock's role goes by on its stage: the method's own, the
    label a form renamed it to and the older labels that now read it
    (form_definition.aliases over the composed `renames`). A form, a Start
    and a record all recognise the role by these, never by one label alone."""
    from senaite.pfas.form_definition import aliases
    role = lock.get("role")
    moved = (renames or {}).get(lock.get("stage")) or {}
    return set(_t(n) for n in [role, moved.get(role)] + aliases(renames, lock.get("stage"), role) if n)


def _satisfied(definition, lock, renames):
    stages = [s for s in (definition or {}).get("stages") or [] if isinstance(s, dict)]
    fields = [f for s in stages for f in s.get("fields") or [] if isinstance(f, dict)]
    binding = lock.get("binding")
    if binding in (u"amount", u"final_volume", u"spe_port"):
        return any(f.get("type") == "sample_capture" and f.get("binding") == binding for f in fields)
    if binding == u"chlorine":
        return any(f.get("type") == "member_column" and f.get("binding") == u"chlorine" for f in fields)
    names = role_names(lock, renames)
    if binding == u"is_volume":
        return any(f.get("type") == "member_column" and f.get("binding") == u"is_volume"
                   and _t(f.get("role")) in names for f in fields)
    if binding == u"reagent_role":
        return any(f.get("type") == "reagent_role" and _t(f.get("label")) in names for f in fields)
    return True


def _lacking(definition, locks, renames, classes):
    seen, out = set(), []
    for lock in locks or []:
        if lock["class"] not in classes or not lock.get("binding"):
            continue
        share = (lock["binding"], lock.get("role"))
        if share in seen or _satisfied(definition, lock, renames):
            continue
        seen.add(share)
        out.append(lock)
    return out


def form_problems(definition, locks, renames=None):
    """One refusal for each results-class or method-class value the form does not record."""
    out = []
    for lock in _lacking(definition, locks, renames, (u"results", u"method")):
        label = lock["label"] if lock["key"] != u"amount_unit" else u"Sample amount"
        why = (u"the method's results are calculated from it" if lock["class"] == u"results"
               else u"the method requires it")
        out.append(u"The form must record %s: %s." % (label, why))
    return out


def results_gaps(definition, locks, renames=None):
    """The labels of the results-class values the form does not record."""
    return [(l["label"] if l["key"] != u"amount_unit" else u"Sample amount")
            for l in _lacking(definition, locks, renames, (u"results",))]


# ── what a record lacks ──────────────────────────────────────────────────────

def _positive(value):
    from senaite.pfas.amount_checks import _number
    n = _number(value)
    return n is not None and n > 0


def _name(m):
    return _t(m.get("injection")) or _t(m.get("id"))


def _kind_words(unit, reported):
    reported = _t(reported).lower()
    if unit == u"g" and reported in SC._PER_ML:
        return u"a mass but the reporting unit is per litre"
    if unit == u"ml" and reported in SC._PER_GRAM:
        return u"a volume but the reporting unit is per kilogram"
    if reported not in SC._PER_ML and reported not in SC._PER_GRAM:
        return u"judged against a reporting unit the correction does not know"
    return u""


def _amount_gaps(by_key, members, rows, reported_unit):
    from senaite.pfas import extraction_batch as eb
    out, lock = [], by_key.get("amount")
    if lock is None or lock["class"] != u"results":
        return out
    spiked_only = lock["per"] == u"spiked"
    fv = by_key.get("final_volume")
    for m in members:
        if spiked_only and m.get("role") not in eb.SPIKED:
            continue
        name = _name(m)
        row = rows.get(name) or {}
        if not _positive(row.get("amount")):
            out.append((name, u"amount", u"%s: the sample amount is missing or not above zero." % name))
            continue
        unit = _t(row.get("amount_unit")).lower()
        if unit not in (u"g", u"ml"):
            out.append((name, u"amount_unit", u"%s: the amount's unit must be g or mL." % name))
            continue
        if spiked_only:
            continue
        kind = _kind_words(unit, reported_unit)
        if kind:
            out.append((name, u"amount", u"%s: the amount is %s." % (name, kind)))
            continue
        if fv is not None and fv["class"] == u"results" and not _positive(row.get("final_volume_ml")):
            out.append((name, u"final_volume", u"%s: the final volume is missing or not above zero." % name))
            continue
        if SC.factor_for(row, reported_unit) is None:
            out.append((name, u"amount", u"%s: the results cannot be put on the sample basis from "
                                         u"these values." % name))
    return out


def _lot_gaps(locks, session, renames=None):
    """A role whose lot the results are calculated with (a results-class
    `lot:` lock, the internal standard) and that its stage records no lot
    for. Only a session whose own pinned plan holds that lock is asked: one
    started before the method marked the role keeps what it was started with.
    A row is the role's under any label the role goes by (role_names), so a
    form that renamed it records it under its own label."""
    plan = (session or {}).get("plan") or {}
    pinned = set(l.get("key") for l in plan.get("locks") or [] if isinstance(l, dict)
                 and l.get("class") == u"results")
    orders = dict((_t(s.get("id")), s) for s in plan.get("stages") or [] if isinstance(s, dict))
    done = (session or {}).get("stages") or {}
    out = []
    for lock in locks or []:
        key = lock.get("key") or u""
        if not key.startswith(u"lot:") or lock.get("class") != u"results" or key not in pinned:
            continue
        role, st = _t(lock.get("role")), orders.get(_t(lock.get("stage"))) or {}
        names = role_names(lock, renames)
        where = (u"%s %s" % (st.get("order"), _t(st.get("name")))).strip() if st else _t(lock.get("stage"))
        rows = ((done.get(u"%s" % st.get("order")) or {}).get("reagents") or []) if st else []
        if any(isinstance(r, dict) and _t(r.get("role")) in names and
               (_t(r.get("lot")) or _t(r.get("inventory_uid"))) for r in rows):
            continue
        out.append((where, key, u"The %s lot is not recorded at stage %s." % (role, where)))
    return out


def missing(locks, rows_in_force, members_in_force, member_values, session, matrix, reported_unit, run=None,
            renames=None):
    """[(sample_id, lock key, words)] for the values a record lacks. The expected
    members are enumerated, never a dict's keys; a value is read as the worker
    reads it, by the injection name; the rows are the ones in force."""
    from senaite.pfas import extraction_batch as eb
    from senaite.pfas import member_checks as mc
    by_key = dict((l["key"], l) for l in locks or [])
    members = [m for m in members_in_force or [] if isinstance(m, dict) and not m.get("withheld")]
    rows = dict((_t(r.get("sample_id")), r) for r in rows_in_force or []
                if isinstance(r, dict) and not _t(r.get("dilution_of")))
    values = member_values or {}
    out = _amount_gaps(by_key, members, rows, reported_unit)
    fv = by_key.get("final_volume")
    if fv is not None and fv["class"] == u"results" and by_key.get("amount") is None:
        for m in members:
            name = _name(m)
            if not _positive((rows.get(name) or {}).get("final_volume_ml")):
                out.append((name, u"final_volume", u"%s: the final volume is missing or not above zero." % name))
    spike = by_key.get("native_spike")
    if spike is not None:
        unread = set((run or {}).get("lot_unread") or [])
        for m in members:
            if m.get("role") not in eb.SPIKED or not (eb.records_spike(m) or m.get("role") == eb.FOLLOWS_LFSM):
                continue
            lot, volume = eb.spike_of(m, members_in_force)
            name = _name(m)
            if not lot or not volume:
                out.append((name, u"native_spike", u"%s: the native spike lot or volume is not recorded." % name))
            elif m.get("lot_unread") or name in unread:
                out.append((name, u"native_spike", u"%s: the spike lot's concentrations cannot be read." % name))
    if by_key.get("chlorine") is not None:
        for m in mc.chlorine_rows(members):
            name = _name(m)
            v = values.get(name) or {}
            level, words, _q = mc.chlorine_verdict(name, v.get("chlorine_primary"), v.get("chlorine_secondary"))
            if level == u"refuse":
                out.append((name, u"chlorine", words))
    out.extend(_lot_gaps(locks, session, renames))
    if by_key.get("subtraction_blank") is not None and run is not None:
        names = [_t(n) for n in run.get("method_blanks") or []]
        marked = eb.subtraction_blank(members)
        marked_name = _name(marked) if marked else u""
        if len(names) > 1 and marked_name not in names:
            out.append((marked_name or u"Method blank", u"subtraction_blank",
                        u"%s: the marked method blank did not run, so none is subtracted." %
                        (marked_name or u"The run")))
    return out
