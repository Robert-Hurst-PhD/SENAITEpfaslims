# -*- coding: utf-8 -*-
"""Project specs: a project's differences from its method.

A Project (client QAPP) may override parts of a method profile for the
batches linked to it: added analytes, extra surrogates / internal standards,
LFSM recovery tiers, Dup and LFSMD RPD, reporting limits. The editor shows
the method's OWN declared sections (method_profile_sections.PROJECT_SECTIONS)
pre-filled from the method; only the cells that differ are stored:

    specs = {method_id: {scope: {section id: patch}}}      scope: "*" | matrix

    Table       {"<json row key>": {column name: value}}
    Collection  {"changed": {row name: {column: value}}, "added": [full rows],
                 "removed": [row names]}
    Section     {field name: value}   (a list field: {"add": [...], "remove": [...]})

The effective profile for a batch is the method profile, then the "*"
patches, then its matrix's patches -- each section applied through its own
write adapter, so a project changes nothing a method save would not. A cell
the project never touched keeps following the method when the lab edits it;
a patch whose row the method no longer has is reported as stale, never
guessed onto another row.

Departures: every value looser than the lab's method is listed, judged on
what the QC engine would actually apply (the resolved tier per analyte x
matrix), and against the published method only where a verified baseline is
on file (method_baselines) -- otherwise "published limit not on file".

Pure: plain dicts in and out, no Zope; the storage helpers at the end defer
their imports. Python 2.7.
"""
from __future__ import absolute_import, unicode_literals

import copy
import json

from senaite.pfas import config_forms as cf
from senaite.pfas import method_profile_sections as mps

KEY = "senaite.pfas.project.specs"
ALL = "*"


# ── cells: a section's values in one comparable shape ───────────────────────

def _norm(field, value):
    """For COMPARING only: an unticked box and an unset one are the same, and
    so are a blank and a missing value. Never written back."""
    if field.kind == cf.BOOL:
        return bool(value)
    if field.kind == cf.MULTI:
        return list(value or [])
    return None if value in (u"", "", None) else value


def _tok(key):
    return json.dumps(list(key))


def _untok(tok):
    return tuple(json.loads(tok))


def _raw_cells(section, profile, env=None):
    """{row token or name: {column name: stored value}} (Section: {name: value})."""
    profile = profile or {}
    if isinstance(section, cf.Table):
        t = cf._bound(section, profile)
        _groups, rows = cf._rows(t, profile, env)
        return dict((_tok(r["key"]), cf._cells(t, profile, r["key"])) for r in rows)
    if isinstance(section, cf.Collection):
        c = cf._bound(section, profile)
        key = c.key.path[0]
        return dict((row[key], dict((f.path[0], row.get(f.path[0])) for f in c.columns))
                    for row in c.read(profile))
    return cf.current(section, profile)


def _columns(section, profile):
    if isinstance(section, cf.Table):
        return dict((c.name, c) for c in cf._bound(section, profile).columns)
    if isinstance(section, cf.Collection):
        return dict((c.path[0], c) for c in cf._bound(section, profile).columns)
    return dict((f.name, f) for f in section.fields())


def _same(field, a, b):
    return _norm(field, a) == _norm(field, b)


# ── diff / apply ─────────────────────────────────────────────────────────────

def diff(section, base, new, env=None):
    """The patch that turns `base` into `new` for this section, or None."""
    cols = _columns(section, new)
    a, b = _raw_cells(section, base, env), _raw_cells(section, new, env)
    if isinstance(section, cf.Collection):
        key = section.key.path[0]
        changed = {}
        for name, vals in b.items():
            if name in a:
                d = dict((k, v) for k, v in vals.items() if not _same(cols[k], a[name].get(k), v))
                if d:
                    changed[name] = d
        added = [dict(row) for row in cf._bound(section, new).read(new or {}) if row[key] not in a]
        removed = sorted(n for n in a if n not in b)
        patch = dict((k, v) for k, v in (("changed", changed), ("added", added),
                                         ("removed", removed)) if v)
        return patch or None
    if isinstance(section, cf.Table):
        patch = {}
        for tok, vals in b.items():
            old = a.get(tok) or {}
            d = dict((k, v) for k, v in vals.items() if not _same(cols[k], old.get(k), v))
            if d:
                patch[tok] = d
        return patch or None
    patch = {}
    for name, value in b.items():
        f = cols[name]
        if f.kind == cf.MULTI:
            old, cur = list(a.get(name) or []), list(value or [])
            add = [x for x in cur if x not in old]
            rem = [x for x in old if x not in cur]
            if add or rem:
                patch[name] = {"add": add, "remove": rem}
        elif not _same(f, a.get(name), value):
            patch[name] = value
    return patch or None


def apply_patch(section, base, patch, env=None):
    """(profile, stale [text]) -- `base` with the patch written in through the
    section's own adapters. Touched rows are written COMPLETE (untouched cells
    from `base`): the adapters treat a row as a whole, e.g. a labelled
    standard whose row arrives without "used" is dropped."""
    stale = []
    if not patch:
        return copy.deepcopy(base), stale
    cols = _columns(section, base)
    if isinstance(section, cf.Collection):
        c = cf._bound(section, base)
        key = c.key.path[0]
        rows = c.read(base or {})
        names = set(r[key] for r in rows)
        changed = patch.get("changed") or {}
        removed = set(patch.get("removed") or [])
        out = []
        for row in rows:
            if row[key] in removed:
                continue
            r = dict(row)
            r.update(changed.get(row[key]) or {})
            out.append(r)
        for name in sorted(changed):
            if name not in names:
                stale.append(u"For %s, %s is no longer in the method, so its change isn't applied."
                             % (section.title, name))
        for row in patch.get("added") or []:
            if row.get(key) in names:
                stale.append(u"%s: the method now has its own %s; the project's is not applied."
                             % (section.title, row.get(key)))
            else:
                out.append(dict(row))
        return c.write(copy.deepcopy(base or {}), out), stale
    if isinstance(section, cf.Table):
        current = _raw_cells(section, base, env)
        updates = {}
        for tok, vals in sorted(patch.items()):
            if tok not in current:
                stale.append(u"For %s, %s is no longer listed, so its change isn't applied."
                             % (section.title, u" / ".join(u"%s" % x for x in _untok(tok))))
                continue
            row = dict(current[tok])
            row.update(dict((k, v) for k, v in vals.items() if k in cols))
            updates[_untok(tok)] = dict((cols[k].path, v) for k, v in row.items() if k in cols)
        return cf.apply(section, base, updates, env), stale
    now = cf.current(section, base)
    updates = {}
    for name, value in patch.items():
        f = cols.get(name)
        if f is None:
            continue
        if f.kind == cf.MULTI:
            cur = list(now.get(name) or [])
            value = ([x for x in cur if x not in (value.get("remove") or [])] +
                     [x for x in (value.get("add") or []) if x not in cur])
        updates[f.path] = value
    return cf.apply(section, base, updates), stale


def scope_base(profile, method_specs, scope, sections, env=None):
    """What a scope's patches are measured against: the method for "*", the
    method plus the "*" patches for a matrix."""
    if scope == ALL:
        return copy.deepcopy(profile), []
    return _apply_scopes(profile, method_specs, [ALL], sections, env)


def _apply_scopes(profile, method_specs, scopes, sections, env=None):
    p, stale = copy.deepcopy(profile), []
    for scope in scopes:
        patches = (method_specs or {}).get(scope) or {}
        for s in sections:
            if patches.get(s.id):
                p, st = apply_patch(s, p, patches[s.id], env)
                stale.extend(st)
    return p, stale


def effective(profile, method_specs, matrix=None, sections=None, env=None):
    """(profile, stale) for a batch of this method in `matrix` (None: the "*"
    scope only)."""
    sections = sections if sections is not None else mps.PROJECT_SECTIONS
    scopes = [ALL] + ([matrix] if matrix and matrix != ALL else [])
    return _apply_scopes(profile, method_specs, scopes, sections, env)


def scope_patches(base, new, sections, env=None):
    """{section id: patch} for one scope, only the sections that differ."""
    out = {}
    for s in sections:
        d = diff(s, base, new, env)
        if d:
            out[s.id] = d
    return out


def set_scope(specs, method_id, scope, patches):
    """A copy of `specs` with one scope replaced (empty scopes/methods go)."""
    specs = copy.deepcopy(specs or {})
    m = specs.setdefault(method_id, {})
    if patches:
        m[scope] = patches
    else:
        m.pop(scope, None)
    if not m:
        specs.pop(method_id, None)
    return specs


# ── the worker's view: a path patch on the method profile ───────────────────

def profile_patch(base, eff, path=()):
    """[{"path": [...], "value": v} | {"path": [...], "delete": True}] turning
    `base` into `eff`. Dicts recurse; a changed list is replaced whole (the
    add-on re-exports whenever the method or the project changes)."""
    ops = []
    if isinstance(base, dict) and isinstance(eff, dict):
        for k in sorted(set(base) | set(eff)):
            if k not in eff:
                ops.append({"path": list(path) + [k], "delete": True})
            elif k not in base:
                ops.append({"path": list(path) + [k], "value": copy.deepcopy(eff[k])})
            elif base[k] != eff[k]:
                ops.extend(profile_patch(base[k], eff[k], tuple(path) + (k,)))
        return ops
    if base != eff:
        ops.append({"path": list(path), "value": copy.deepcopy(eff)})
    return ops


# ── departures: looser than the lab's method ─────────────────────────────────

_PUBLISHED_NONE = u"published limit not on file"


def _published(method_id, key, value, matrix=None):
    """The published-method verdict where a baseline is on file."""
    if not key:
        return _PUBLISHED_NONE
    from senaite.pfas import method_baselines as mb
    b = mb.get_baseline(method_id, key, matrix=matrix)
    if b is None:
        return _PUBLISHED_NONE
    verdict, _v = mb.compare(b, value)
    return u"published method: %s (%s)" % (verdict.lower(), b.citation)


def _fmt(v):
    return u"not set" if v is None else u"%g" % v


# ── what a project stores, in words ─────────────────────────────────────────

ALL_MATRICES = u"All matrices"


def _labels(section):
    """{the key a patch names a value by: the field's label}."""
    try:
        fields = section.fields()
    except Exception:                                    # noqa: BLE001 (a table built from a profile)
        fields = []
    out = {}
    for f in fields:
        out[f.name] = f.label
        out[f.path[0]] = out.get(f.path[0], f.label)
    return out


def _value_words(labels, vals):
    parts = []
    for k, v in sorted((vals or {}).items(), key=lambda kv: kv[0]):
        name = labels.get(k) or k.split("__")[-1].replace("_", " ")
        if isinstance(v, dict):
            v = u"+%s -%s" % (u",".join(v.get("add") or []) or u"0", u",".join(v.get("remove") or []) or u"0")
        parts.append(u"%s %s" % (name, u"blank" if v in (None, u"") else v))
    return u"; ".join(parts)


def opening_method(asked, ids, specs):
    """The method the project's page shows: the one asked for; else the
    first the project stores a difference for, so the page opens on it;
    else the first method."""
    if asked in ids:
        return asked
    stored = [m for m in ids if any(any(p for p in (patches or {}).values())
                                    for patches in ((specs or {}).get(m) or {}).values())]
    return (stored or list(ids) or [u""])[0]


def difference_lines(specs, sections=None, method_name=None):
    """[(method id, scope, line)]: every difference a project stores, in
    words, method by method, "All matrices" before each matrix, in the
    sections' order. Each line names the method and the scope, then the
    section and each value by its own label ("EPA 537.1, All matrices.
    QC composition: LFSM every N field samples 18; LRB per worksheet 2").
    A section the method no longer offers is still listed under its stored
    id: a stored difference is never left out."""
    sections = list(sections if sections is not None else mps.PROJECT_SECTIONS)
    order = [s.id for s in sections]
    by_id = dict((s.id, s) for s in sections)
    name = method_name or (lambda m: m)
    out = []
    for mid in sorted(specs or {}):
        scopes = specs.get(mid) or {}
        # ALL ("*") sorts before every matrix name
        for scope in sorted(scopes):
            where = u"%s, %s" % (name(mid), ALL_MATRICES if scope == ALL else scope)
            patches = scopes.get(scope) or {}
            for sid in sorted(patches, key=lambda x: (order.index(x) if x in order else len(order), x)):
                patch = patches.get(sid)
                if not patch:
                    continue
                s = by_id.get(sid)
                title, labels = (s.title, _labels(s)) if s is not None else (sid, {})
                lines = []
                rows = isinstance(patch, dict) and set(patch) <= set(("changed", "added", "removed"))
                if isinstance(s, cf.Collection) or (s is None and rows):
                    # a retired section's rows are named by what they hold
                    key = s.key.path[0] if s is not None else u"name"
                    lines += [u"%s: %s" % (rname, _value_words(labels, vals))
                              for rname, vals in sorted((patch.get("changed") or {}).items())]
                    lines += [u"added %s" % row.get(key) for row in patch.get("added") or []]
                    lines += [u"removed %s" % rname for rname in patch.get("removed") or []]
                elif isinstance(s, cf.Table):
                    lines += [u"%s: %s" % (u" / ".join(u"%s" % x for x in _untok(tok)), _value_words(labels, vals))
                              for tok, vals in sorted(patch.items())]
                else:
                    lines.append(_value_words(labels, patch))
                out += [(mid, scope, u"%s. %s: %s" % (where, title, line)) for line in lines]
    return out


def departures(profile, eff, method_id=None, matrices=None):
    """[{"what", "method", "project", "where", "published"}] for every value
    in `eff` looser than in `profile` (the method), in `matrices` (default:
    all the method's)."""
    method_id = method_id or profile.get("method_id")
    no_m, no_e = mps.no_std_set(profile), mps.no_std_set(eff)   # each profile's own links
    out, grouped = [], {}
    keys_m, keys_e = set(mps.key_analytes(profile)), set(mps.key_analytes(eff))
    panel = [kw for kw in profile.get("master_analyte_set") or []]
    matrices = [m for m in profile.get("supported_matrices") or []
                if matrices is None or m in matrices]
    checks = [(u"LFSM", u"recovery_min", u"LFSM recovery min %", "lower"),
              (u"LFSM", u"recovery_max", u"LFSM recovery max %", "higher"),
              (u"LFSM", u"rsd_max", u"LFSM RSD max %", "higher"),
              (u"LFSMD", u"rpd_max", u"LFSMD RPD max %", "higher")]
    for kw in panel:
        for m in matrices:
            for qc, field, label, looser in checks:
                tm = mps.resolve_tier(profile, kw in keys_m, kw in no_m, m, qc)
                te = mps.resolve_tier(eff, kw in keys_e, kw in no_e, m, qc)
                a = (tm or {}).get(field)
                b = (te or {}).get(field)
                if a is None or a == b:
                    continue                    # the method sets nothing to loosen
                if b is None or (b < a if looser == "lower" else b > a):
                    grouped.setdefault((label, a, b), {}).setdefault(kw, []).append(m)
    for (label, a, b), by_kw in sorted(grouped.items(), key=lambda i: (i[0][0], i[0][1])):
        # one row per exact matrix set, so no analyte is named for a matrix
        # where it is not loosened
        sets = {}
        for kw in panel:
            if kw in by_kw:
                sets.setdefault(tuple(by_kw[kw]), []).append(kw)
        for ms, kws in sorted(sets.items(), key=lambda i: -len(i[0])):
            where = (u"all matrices" if list(ms) == matrices and len(matrices) > 1
                     else u", ".join(ms))
            out.append({"what": label, "method": _fmt(a), "project": _fmt(b),
                        "where": u"%s in %s" % (u", ".join(kws), where),
                        "published": _PUBLISHED_NONE})
    # low-level tiers (<= N x RL), matched by name: a looser window or RPD,
    # a larger N, or the tier dropped
    low_checks = [(u"LFSM", u"recovery_min", "lower"), (u"LFSM", u"recovery_max", "higher"),
                  (u"LFB", u"recovery_min", "lower"), (u"LFB", u"recovery_max", "higher"),
                  (u"LFSMD", u"rpd_max", "higher"), (u"LFSM", mps.LOW_LEVEL_KEY, "higher"),
                  (u"LFB", mps.LOW_LEVEL_KEY, "higher"), (u"LFSMD", mps.LOW_LEVEL_KEY, "higher")]
    low = lambda p, qc: dict((t.get("name"), t) for t in mps._tiers(p, qc)       # noqa: E731
                             if t.get(mps.LOW_LEVEL_KEY) is not None)
    for qc, field, looser in low_checks:
        lm, le = low(profile, qc), low(eff, qc)
        for name in sorted(lm):
            a = lm[name].get(field)
            b = (le.get(name) or {}).get(field)
            if a is None or a == b:
                continue
            if b is None or (b < a if looser == "lower" else b > a):
                out.append({"what": u"%s low-level tier %s: %s" % (qc, name, field.replace("_", " ")),
                            "method": _fmt(a), "project": _fmt(b) if name in le else u"removed",
                            "where": u"spikes at the low level", "published": _PUBLISHED_NONE})
    dm = (((profile.get("qc_acceptance") or {}).get("Dup") or {}).get("tiers") or [{}])[0].get("rpd_max")
    de = (((eff.get("qc_acceptance") or {}).get("Dup") or {}).get("tiers") or [{}])[0].get("rpd_max")
    if dm is not None and dm != de and (de is None or de > dm):
        out.append({"what": u"Dup RPD max %", "method": _fmt(dm), "project": _fmt(de),
                    "where": u"all analytes and matrices",
                    "published": _published(method_id, "dup_rpd_max", de)})
    from senaite.pfas.report_limits import limits_for
    for m in matrices:
        for kw in panel:
            for field in (u"rl", u"mdl"):
                # effective values: a typed RL, else the lowest calibrator
                a = limits_for(profile, m, kw).get(field)
                b = limits_for(eff, m, kw).get(field)
                if a is not None and a != b and (b is None or b > a):
                    out.append({"what": u"%s %s" % (field.upper(), kw), "method": _fmt(a),
                                "project": _fmt(b), "where": m, "published": _PUBLISHED_NONE})
    out.extend(_instrument_departures(profile, eff, method_id))
    grid_m = profile.get("labelled_standards") or {}
    grid_e = eff.get("labelled_standards") or {}
    for name in sorted(grid_m):
        if name not in grid_e:
            out.append({"what": u"Isotope standard %s" % name, "method": u"used",
                        "project": u"not used", "where": u"all matrices",
                        "published": _PUBLISHED_NONE})
    return out


def _dig(d, path):
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
    return d


# Instrument criteria Project Specs can override (Calibration & CCV, QC
# composition, SUR limits): (label, path, which way is looser, baseline key)
_INSTRUMENT_CHECKS = [
    (u"Calibration R\u00b2 min", ("instrument_verification", "calibration", "r2_min"), "lower", "cal_r2_min"),
    (u"Calibration point % deviation max", ("instrument_verification", "calibration", "point_pct_dev_max"), "higher", None),
    (u"S/N min (quantitation)", ("instrument_verification", "confirmation", "sn_quan_min"), "lower", "sn_quan_min"),
    (u"S/N min (confirmation ion)", ("instrument_verification", "confirmation", "sn_confirm_min"), "lower", None),
    (u"Ion ratio tolerance %", ("instrument_verification", "confirmation", "ion_ratio_tol_pct"), "higher", None),
    (u"CCV recovery min %", ("instrument_verification", "ccv", "recovery_min"), "lower", None),
    (u"CCV recovery max %", ("instrument_verification", "ccv", "recovery_max"), "higher", None),
    (u"CCV every N samples", ("instrument_verification", "ccv", "frequency"), "higher", "ccv_frequency"),
    (u"ICV % deviation max", ("instrument_verification", "icv", "pct_dev_max"), "higher", None),
    (u"LFSM every N field samples", ("qc_acceptance", "LFSM", "frequency"), "higher", "lfsm_frequency"),
]


def _instrument_departures(profile, eff, method_id):
    """The instrument criteria a project loosens: a lower floor, a higher ceiling or
    interval, a requirement removed."""
    out = []
    for label, path, looser, key in _INSTRUMENT_CHECKS:
        a, b = _dig(profile, path), _dig(eff, path)
        if a is None or a == b:
            continue
        if b is None or (b < a if looser == "lower" else b > a):
            out.append({"what": label, "method": _fmt(a), "project": _fmt(b),
                        "where": u"all matrices",
                        "published": _published(method_id, key, b) if b is not None else _PUBLISHED_NONE})
    dup_m = _dig(profile, ("qc_acceptance", "Dup", "duplicate_all_samples"))
    if dup_m and not _dig(eff, ("qc_acceptance", "Dup", "duplicate_all_samples")):
        out.append({"what": u"Duplicate every field sample", "method": u"yes",
                    "project": u"no", "where": u"all matrices", "published": _PUBLISHED_NONE})
    out.extend(_loosened_eis(profile, eff))
    return out


def _loosened_eis(profile, eff):
    """The SUR (EIS) limits a project loosens: per analyte, a lower min or a
    higher max, aqueous and per matrix class, and a class the method assesses
    that the project leaves not assessed (a requirement removed). A class the
    method leaves not assessed is never loosened."""
    out = []

    def rows(p):
        return dict((r.get("analyte"), r) for r in p.get("eis_overrides") or []
                    if isinstance(r, dict) and r.get("analyte"))
    em, ee = rows(profile), rows(eff)
    for analyte in sorted(em):
        for field, looser in (("recovery_min", "lower"), ("recovery_max", "higher")):
            a = em[analyte].get(field)
            b = (ee.get(analyte) or {}).get(field)
            if a is None or a == b:
                continue
            if b is None or (b < a if looser == "lower" else b > a):
                out.append({"what": u"SUR %s %s %%" % (analyte, field.replace("recovery_", "recovery ")),
                            "method": _fmt(a), "project": _fmt(b), "where": u"aqueous",
                            "published": _PUBLISHED_NONE})
    mine = profile.get("eis_matrix_overrides") or {}
    theirs = eff.get("eis_matrix_overrides") or {}
    pairs = set((cls, a) for cls, by in mine.items() for a in (by or {}))
    pairs |= set((cls, a) for cls, by in theirs.items() for a, lim in (by or {}).items()
                 if mps.not_assessed(lim))
    for cls, analyte in sorted(pairs):
        lim = (mine.get(cls) or {}).get(analyte)
        other = (theirs.get(cls) or {}).get(analyte)
        if mps.not_assessed(lim):
            continue
        if mps.not_assessed(other):
            judged = lim or em.get(analyte) or {}
            out.append({"what": u"SUR %s recovery" % analyte,
                        "method": u"%s \u2013 %s %%" % (_fmt(judged.get("recovery_min")),
                                                         _fmt(judged.get("recovery_max"))),
                        "project": u"not assessed", "where": cls, "published": _PUBLISHED_NONE})
            continue
        for field, looser in (("recovery_min", "lower"), ("recovery_max", "higher")):
            a = (lim or {}).get(field)
            b = (other or {}).get(field)
            if a is None or a == b:
                continue
            if b is None or (b < a if looser == "lower" else b > a):
                out.append({"what": u"SUR %s %s %%" % (analyte, field.replace("recovery_", "recovery ")),
                            "method": _fmt(a), "project": _fmt(b), "where": cls,
                            "published": _PUBLISHED_NONE})
    return out


# ── storage (Zope) ───────────────────────────────────────────────────────────

def read_specs(project):
    """A project's specs; raises when they cannot be read (a migration must
    not take an unreadable project for one with none)."""
    from zope.annotation.interfaces import IAnnotations
    raw = IAnnotations(project).get(KEY)
    return json.loads(raw) if raw else {}


def get_specs(project):
    if project is None:
        return {}
    try:
        return read_specs(project)
    except (ValueError, TypeError):
        return {}


def save_specs(project, specs):
    from zope.annotation.interfaces import IAnnotations
    IAnnotations(project)[KEY] = json.dumps(specs or {}, sort_keys=True)


def project_by_id(portal, uid):
    """The Project by its FOLDER id (what the Projects page calls "uid"; the
    batch link holds the real Plone UID, which differs)."""
    from senaite.pfas.browser.projects import _get_projects_folder
    try:
        return _get_projects_folder(portal).get(uid) if uid else None
    except RuntimeError:
        return None


def save_for_project(portal, uid, specs, request=None):
    """Save (history-tracked, revertible) and re-export the project's linked
    batches. Returns (refreshed, skipped)."""
    project = project_by_id(portal, uid)
    if project is None:
        raise ValueError(u"No project %s" % uid)
    # the change history is strict: when its entry cannot be prepared the
    # save does not happen
    from senaite.pfas import config_history
    config_history.track(portal, "project_specs", uid, lambda: get_specs(project),
                         label=u"Project specs: %s" % (getattr(project, "title", None) or uid))
    save_specs(project, specs)
    from senaite.pfas import resolved_criteria_store
    from bika.lims import api
    return resolved_criteria_store.refresh_linked_batches(
        portal, project_uid=api.get_uid(project), request=request)


def _qcc():
    from senaite.pfas import qc_consolidation as qcc
    return qcc


def migrate_tier_lists(portal, method_id, shared, projects=None, read=read_specs, write=None):
    """Every project's patches for `method_id` list their tight tiers' own
    matrices (qc_consolidation.patch_tiers_own_matrices), from the method's
    one Tier 1 list `shared`, before the method's migration drops it.
    `projects` defaults to the Projects folder's (none without a portal);
    `read` / `write` a project's specs. True when every project was read
    and written (the method may drop its list); False when one could not
    be, or there is no portal to find them by: the list is kept and the
    next save or start tries again."""
    qcc = _qcc()
    write = write or save_specs
    try:
        if projects is None:
            if portal is None:
                return False
            folder = getattr(portal, "pfas_projects", None)
            projects = folder.objectValues() if folder is not None else []
        for project in projects:
            specs = read(project) or {}
            if qcc.patch_tiers_own_matrices(specs.get(method_id), shared):
                write(project, specs)
    except Exception as exc:                  # noqa: BLE001
        import logging
        logging.getLogger("senaite.pfas.project_specs").warning(
            "project tier lists of %s not migrated (kept for the next start): %s", method_id, exc)
        return False
    return True


def as_saved_with_projects(portal, method_id, data, projects=None, read=read_specs, write=None):
    """`data` as save_profile stores it (qc_consolidation.as_saved): where
    the method still holds its one Tier 1 list, every project's patches
    take their copy first (migrate_tier_lists), and the list goes only if
    they all did. Returns the profile."""
    done = ("tight_matrices" not in data or
            migrate_tier_lists(portal, method_id, data.get("tight_matrices"), projects, read, write))
    return _qcc().as_saved(data, projects_migrated=done)


def site_env():
    from senaite.pfas.method_profile_store import service_index
    return {"services": service_index()}


def effective_for_project(project, method_id, matrix, profile, env=None):
    """(effective profile, stale, has_specs) -- `profile` itself when the
    project holds no specs for this method (no env is built then)."""
    specs = (get_specs(project) or {}).get(method_id)
    if not specs:
        return profile, [], False
    eff, stale = effective(profile, specs, matrix, env=env if env is not None else site_env())
    return eff, stale, True


def profile_for_batch(portal, batch, method_id, matrix=None):
    """The profile a batch runs to: the method's, with its project's specs
    applied when the batch is linked to a project that has some. Every READER
    of a batch's criteria (certificate, Data Review) uses this, so they agree
    with what the pipeline applied (the batch's resolved file). Writers of
    the METHOD keep using method_profile_store directly."""
    from senaite.pfas.method_profile_store import get_profile
    profile = get_profile(portal, method_id) or {} if method_id else {}
    if batch is None or not profile:
        return profile
    from senaite.pfas import project_ref
    project = project_ref.get_project(portal, batch)
    if project is None:
        return profile
    return effective_for_project(project, method_id, matrix, profile)[0]
