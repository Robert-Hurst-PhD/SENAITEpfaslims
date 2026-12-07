# -*- coding: utf-8 -*-
"""Data Review's Spike QC and Blanks tabs, as data: every spiked pair or
replicate set of the run and every blank, each value drawn with the QC
Summary's cells (qc_cells) and the limit it was judged by cited ONCE per
table as a superscript letter, the letters listed under the table.

Spike QC. An LFSM pairs with the LFSMD the extraction batch records as its
duplicate (the LFSMD's lfsm_of); a record that names none pairs by the
shared parent where exactly one LFSM has that parent, as the worker pairs
them (run_queue). Spikes whose precision the worker judged by one RSD (a
level-wide RSD, or a replicate set: LFSMs of one parent with the same
spike, run_queue.replicate_sets) are one set, read from the stored rows
("RSD <level> <injection>"). Nothing is hidden: every LFSM the run holds or
the record names is a pair or in a set.

Blanks. A column for each blank kind the method uses (its QC acceptance
enables it) that the run holds; the kinds with one blank each share one
table, a kind with several has its own, one column per blank.

    refs()                                 a table's reference letters
    value_state(v, cell_status)            one stored value's verdict
    spike_sets(rows, spikes, run, times, spiked, places, rule)
                                           [set]: the strip, the select and
                                           each set's table
    fortified(rows, spiked, kinds, places, rule)
                                           the LFB / LCS table
    blank_tables(rows, used, places)       the Blanks tab's tables

Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

from senaite.pfas import qc_cells
from senaite.pfas.extraction_batch import ROLE_TITLES
from senaite.pfas.rounding import number as _num

LETTERS = u"abcdefghijklmnopqrstuvwxyz"
RANK = {"ok": 0, "warn": 1, "qualified": 2, "unevaluated": 3, "fail": 4}
VERDICT = {"ok": (u"Pass", u"qv-plain"), "warn": (u"Review", u"qv-review"),
           "qualified": (u"Review", u"qv-review"), "unevaluated": (u"Review", u"qv-review"),
           "fail": (u"Fail", u"qv-fail")}
NONE_IN_RUN = u"No LFSMD in this run"
REPLICATES_NOTE = u"%d replicates sharing the same parent · RSD criteria now evaluated"
LEVEL_NOTE = u"%d spikes at level %s · RSD criteria now evaluated"
NO_LEVEL = u"Level not recorded"
NOT_RECORDED = u"Not recorded"
RECORDED_SPIKE = (u"Spike recorded on the extraction batch. The extraction log doesn't hold every "
                  u"term needed to work it out")


class Refs(object):
    """The reference letters of one table: each distinct limit text gets the
    next letter the first time a cell cites it."""

    def __init__(self):
        self.order = []

    def letter(self, text):
        text = text or qc_cells.NOT_RECORDED
        if text not in self.order:
            self.order.append(text)
        i = self.order.index(text)
        return LETTERS[i] if i < len(LETTERS) else u"%d" % (i + 1)

    def notes(self):
        return [(self.letter(t), t) for t in list(self.order)]


def refs():
    return Refs()


def value_state(v, cell_status):
    """The verdict of one stored value: a failure is the cell's own state
    (qualified, held for a criterion) where the cell says so, an advisory
    failure is for review; a value that passed is a pass unless it was not
    evaluated or is flagged for reanalysis."""
    if not v.get("passed", True):
        if v.get("advisory"):
            return "warn"
        return cell_status if cell_status in ("fail", "qualified", "unevaluated") else "fail"
    if v.get("result_status") == "unevaluated":
        return "unevaluated"
    if v.get("result_status") == "flagged_reanalysis":
        return "warn"
    return "ok"


def _worst_state(states):
    out = "ok"
    for s in states:
        if RANK.get(s, 0) > RANK.get(out, 0):
            out = s
    return out


def _cell(qc_type, vals, cell_status, table, places, rule):
    """A value's cell for a set's table, its limit cited by letter."""
    vals = list(vals or [])
    if not vals:
        return {"text": u"—", "word": u"", "cls": u"pfas-muted", "tip": u"", "notes": [], "prov": None}
    status = _worst_state(value_state(v, cell_status) for v in vals)
    d = qc_cells.cell_display(qc_type, vals, status, places, rule)
    return {"text": d["text"], "word": d["word"], "cls": d["cls"], "tip": d["tip"], "n": d["n"],
            "notes": [table.letter(b) for b in d["bases"]], "prov": d.get("prov") or None,
            "state": status}


def _values(row, qc_type, level):
    c = (row.get("cells") or {}).get(qc_type) or {}
    return [v for v in c.get("values") or [] if (v.get("level") or u"") == level], c.get("status") or "ok"


def _rsd_values(row, members):
    c = (row.get("cells") or {}).get("LFSMD") or {}
    for name in members:
        got = [v for v in c.get("values") or [] if (v.get("level") or u"").startswith(u"RSD ")
               and (v.get("level") or u"").endswith(u" " + name)]
        if got:
            return got[:1], c.get("status") or "ok"
    return [], c.get("status") or "ok"


def _rsd_members(rows, names):
    """{level: [injections]} from the stored RSD rows: "RSD <level> <name>"
    for each spike an RSD judged, `names` the spiked injections."""
    out = {}
    for row in rows or []:
        for v in ((row.get("cells") or {}).get("LFSMD") or {}).get("values") or []:
            lv = v.get("level") or u""
            if not lv.startswith(u"RSD "):
                continue
            for name in sorted(names, key=len, reverse=True):
                if lv.endswith(u" " + name):
                    level = lv[4:len(lv) - len(name) - 1].strip()
                    got = out.setdefault(level, [])
                    if name not in got:
                        got.append(name)
                    break
    return out


def pairs(spikes, lfsms, lfsmds):
    """{LFSM: [LFSMDs]}: each LFSMD with the LFSM its record names (lfsm_of);
    one that names none with the one LFSM of its parent, never guessed
    between two."""
    from senaite.pfas.spike_presets import lfsm_of
    out = dict((n, []) for n in lfsms)
    for d in lfsmds:
        lfsm = lfsm_of(spikes, lfsms, d)[0]
        if lfsm in out:
            out[lfsm].append(d)
    return out


def _span(times, names):
    """"YYYY-MM-DD HH:MM", or a range "YYYY-MM-DD HH:MM–HH:MM" (another day
    written in full) for several injections; u"" with no time."""
    got = sorted(t for t in (times.get(n) for n in names) if t)
    if not got:
        return u""
    if len(got) == 1 or got[0] == got[-1]:
        return got[0]
    end = got[-1][11:] if got[-1][:10] == got[0][:10] else got[-1]
    return u"%s–%s" % (got[0], end)


def spiked_text(value):
    """An amount spiked, as the table shows it: grouped thousands at 100 and
    above, else three significant figures."""
    if value is None:
        return NOT_RECORDED
    if abs(value) >= 100:
        return u"{0:,.0f}".format(value)
    return u"%.3g" % value


def _not_spiked(spiked, name, analyte):
    """Whether the worker recorded `analyte` as not spiked in `name` (outside
    the spike it was given: spike_presets)."""
    rec = (spiked or {}).get((name, analyte)) or {}
    return (rec.get("rule") or {}).get("from") == u"not_spiked"


def _spiked_cell(spiked, name, analyte, table):
    rec = (spiked or {}).get((name, analyte))
    if rec and _not_spiked(spiked, name, analyte):
        from senaite.pfas.spike_presets import NOT_SPIKED
        return {"text": NOT_SPIKED, "word": u"", "cls": u"pfas-muted", "prov": [rec.get("key")], "notes": [],
                "tip": u"Not in the spike this sample was given: not judged"}
    if not rec:
        return {"text": u"—", "word": u"", "cls": u"pfas-muted", "prov": None, "notes": [],
                "tip": NOT_RECORDED}
    note = source_note(rec.get("rule") or {})
    text = spiked_text(_num(rec.get("value")))
    return {"text": text, "word": u"", "cls": u"qv-plain", "prov": [rec.get("key")],
            "notes": [table.letter(note)] if note else [], "tip": u"How %s was worked out" % text}


def source_note(rule):
    """The spike source a table's spiked values cite: the lot, the volume
    and the sample amount from the extraction log; a spike the log could
    not give (a term missing) is the one recorded on the extraction batch,
    said so: the recovery was judged against it."""
    if rule.get("from") == "record":
        return RECORDED_SPIKE
    if rule.get("from") == "lfsm":
        # an LFSMD judged against its LFSM's spike: its record says so
        return rule.get("text") or u""
    if not rule.get("lot"):
        return u""
    parts = [u"lot %s" % rule["lot"]]
    vol = _num(rule.get("volume_ul"))
    conc = _num(rule.get("conc"))
    amount = _num(rule.get("amount"))
    if vol is not None:
        parts.append(u"%g µL%s" % (vol, (u" of %g ng/mL" % conc) if conc is not None else u""))
    if amount is not None:
        parts.append(u"into %g %s" % (amount, rule.get("amount_unit") or u"g"))
    salt = _num(rule.get("salt"))
    # a lot stated as a salt is put on the acid by the method's salt factor
    said = (u"salt-corrected to the acid (factor %g)" % salt if salt not in (None, 1.0)
            else u"stated as the acid")
    return u"Spiked amount from the extraction log: %s, %s" % (u", ".join(parts), said)


def _member(spikes, name):
    e = (spikes or {}).get(name) or {}
    return {"name": name, "code": e.get("qc_type") or u"LFSM"}


def _worst_of(found):
    """(analyte, value dict, state) of the worst stored value: a failure
    first, then the value nearest, or furthest outside, its window."""
    if not found:
        return None

    def key(f):
        v = f[1]
        x = _num(v.get("value"))
        mg = qc_cells.margin(x, _num(v.get("limit_low")), _num(v.get("limit_high")))
        return (-RANK.get(f[2], 0), mg if mg is not None else float("inf"))
    return sorted(found, key=key)[0]


def _strip_cell(found, qc_type, places, rule, what):
    w = _worst_of(found)
    if w is None:
        return {"text": u"—", "cls": u"pfas-muted", "tip": u""}
    an, v, state = w
    d = qc_cells.cell_display(qc_type, [v], state, places, rule)
    return {"text": d["text"], "cls": d["cls"], "tip": u"%s, %s" % (an, what)}


def spike_sets(rows, spikes, run=(), times=None, spiked=None, places=0, rule=None):
    """Every spiked pair and replicate set of the run, in run order.
    `rows`: the QC Summary's rows; `spikes`: the extraction record
    (dilution_ref.get_spikes); `run`: the spiked injections the run holds,
    [(name, qc_type)]; `times`: {injection: "YYYY-MM-DD HH:MM"}; `spiked`:
    {(injection, analyte): {"value", "key", "rule"}} (the worker's
    spiked-amount records). Each set:
    {"key", "kind": "pair" | "set", "level", "option", "members", "n",
     "acquired", "parent", "rec", "prec", "verdict", "meta", "note",
     "heads", "rows", "refs"}."""
    times = times or {}
    spikes = spikes or {}
    names = []
    for name, qt in list(run or []) + [(n, (e or {}).get("qc_type")) for n, e in sorted(spikes.items())]:
        if qt in ("LFSM", "LFSMD") and (name, qt) not in names:
            names.append((name, qt))
    for row in rows or []:
        for qt, pre in (("LFSM", u""), ("LFSMD", u"Recovery ")):
            for v in ((row.get("cells") or {}).get(qt) or {}).get("values") or []:
                lv = v.get("level") or u""
                if lv.startswith(pre) and not lv.startswith(u"RSD ") and not lv.startswith(u"RPD "):
                    n = lv[len(pre):]
                    if n and (n, qt) not in names:
                        names.append((n, qt))
    lfsms = [n for n, qt in names if qt == "LFSM"]
    lfsmds = [n for n, qt in names if qt == "LFSMD"]
    paired = pairs(spikes, lfsms, lfsmds)
    lone = [d for d in lfsmds if not any(d in v for v in paired.values())]
    pooled = _rsd_members(rows, lfsms + lfsmds)
    in_set = {}
    for level, members in pooled.items():
        for m in members:
            in_set[m] = level
    order = sorted(lfsms + lone, key=lambda n: (times.get(n) or u"￿", n))
    out, done = [], set()
    analytes = [r.get("analyte") for r in rows or [] if r.get("analyte")]
    for name in order:
        if name in done:
            continue
        if name in in_set:
            level = in_set[name]
            members = list(pooled[level])
            for m in members:
                if m in paired:
                    members += [d for d in paired[m] if d not in members]
            members.sort(key=lambda n: (times.get(n) or u"￿", n))
            done.update(members)
            out.append(_replicate_set(rows, analytes, spikes, members, level, times, spiked, places, rule))
            continue
        dups = paired.get(name) if name in paired else []
        lfsm = name if name in paired else u""
        members = ([lfsm] if lfsm else []) + list(dups or ([] if lfsm else [name]))
        done.update(members)
        out.append(_pair(rows, analytes, spikes, lfsm, [d for d in members if d != lfsm],
                         times, spiked, places, rule))
    _options(out)
    for s in out:
        # a pair is chosen by its first spike's name, never its place: a
        # spike added before it never turns a link to another pair
        s["key"] = (s.get("members") or [{}])[0].get("name") or u""
        s["query"] = _quoted(s["key"])
    return out


def _quoted(text):
    try:
        from urllib import quote                        # Python 2
    except ImportError:                                 # pragma: no cover
        from urllib.parse import quote
    return quote((text or u"").encode("utf-8"), safe="")


def _options(sets):
    """The select's words: the level alone, with " · k" for each of the
    sets sharing a level."""
    for s in sets:
        same = [x for x in sets if x["level"] == s["level"]]
        k = same.index(s) + 1
        s["option"] = u"%s · %d" % (s["level"], k) if len(same) > 1 else s["level"]


def _level(spikes, names):
    # a spike level, else the amount entered (what the worker pools by)
    from senaite.pfas.spike_presets import group_key
    for n in names:
        lv = group_key((spikes or {}).get(n) or {})
        if lv:
            return lv
    return NO_LEVEL


def _parents(spikes, names):
    out = []
    for n in names:
        p = ((spikes or {}).get(n) or {}).get("parent") or u""
        if p and p not in out:
            out.append(p)
    return out


def _verdict(states):
    s = _worst_state(states)
    word, cls = VERDICT.get(s, VERDICT["warn"])
    return {"word": word, "cls": cls, "state": s}


def _pair(rows, analytes, spikes, lfsm, dups, times, spiked, places, rule):
    table = refs()
    dup = dups[0] if dups else u""
    members = [_member(spikes, n) for n in ([lfsm] if lfsm else []) + dups]
    heads = [{"text": u"Spiked", "code": u""},
             {"text": u"%s recovery" % (lfsm or u"LFSM"), "code": u"LFSM"},
             {"text": u"%s recovery" % (dup or u"LFSMD"), "code": u"LFSMD"},
             {"text": u"RPD", "code": u""}]
    out_rows, recs, precs, states = [], [], [], []
    for row in rows or []:
        a = row.get("analyte")
        r_vals, r_st = _values(row, "LFSM", lfsm) if lfsm else ([], "ok")
        d_vals, d_st = _values(row, "LFSMD", u"Recovery " + dup) if dup else ([], "ok")
        p_vals, p_st = _values(row, "LFSMD", u"RPD " + dup) if dup else ([], "ok")
        if not (r_vals or d_vals or p_vals or _not_spiked(spiked, lfsm or dup, a)):
            continue
        cells = [_spiked_cell(spiked, lfsm or dup, a, table),
                 _cell("LFSM", r_vals, r_st, table, places, rule),
                 _cell("LFSMD", d_vals, d_st, table, places, rule),
                 _cell("LFSMD RPD", p_vals, p_st, table, places, rule)]
        for vals, st, bucket in ((r_vals, r_st, recs), (d_vals, d_st, recs), (p_vals, p_st, precs)):
            for v in vals:
                s = value_state(v, st)
                bucket.append((a, v, s))
                states.append(s)
        out_rows.append({"analyte": a, "cells": cells, "state": qc_cells.row_state(cells[1:])})
    parents = _parents(spikes, [lfsm] + dups if lfsm else dups)
    meta = [{"code": m["code"], "name": m["name"], "first": i == 0,
             "text": u"injected %s" % (times.get(m["name"]) or u"")[11:16] if times.get(m["name"]) else u""}
            for i, m in enumerate(members)]
    return {"kind": u"pair", "level": _level(spikes, [m["name"] for m in members]), "members": members,
            "n": len(members), "acquired": _span(times, [m["name"] for m in members]),
            "parent": u", ".join(parents) or u"—",
            "rec": _strip_cell(recs, "LFSM", places, rule, u"recovery"),
            "prec": _strip_cell(precs, "LFSMD RPD", 0, None, u"RPD") if precs
            else {"text": u"—", "cls": u"pfas-muted", "tip": u"No LFSMD in this run" if not dup else u""},
            "verdict": _verdict(states), "meta": meta, "none": not dup,
            "note": u"", "heads": heads, "rows": out_rows, "refs": table.notes()}


def _replicate_set(rows, analytes, spikes, members, level, times, spiked, places, rule):
    table = refs()
    lfsm_names = [m for m in members if ((spikes or {}).get(m) or {}).get("qc_type") != "LFSMD"]
    heads = [{"text": u"Spiked", "code": u""}]
    for i, m in enumerate(members):
        heads.append({"text": u"R%d %s" % (i + 1, m), "code": _member(spikes, m)["code"]})
    heads += [{"text": u"Mean", "code": u""}, {"text": u"RSD", "code": u""}]
    out_rows, recs, precs, states = [], [], [], []
    for row in rows or []:
        a = row.get("analyte")
        cells, xs, any_value = [_spiked_cell(spiked, (lfsm_names or members)[0], a, table)], [], False
        for m in members:
            qt, pre = ("LFSMD", u"Recovery ") if _member(spikes, m)["code"] == "LFSMD" else ("LFSM", u"")
            vals, st = _values(row, qt, pre + m)
            cells.append(_cell(qt, vals, st, table, places, rule))
            for v in vals:
                any_value = True
                s = value_state(v, st)
                recs.append((a, v, s))
                states.append(s)
                if _num(v.get("value")) is not None:
                    xs.append(_num(v.get("value")))
        rsd, rsd_st = _rsd_values(row, members)
        if not any_value and not rsd and not _not_spiked(spiked, (lfsm_names or members)[0], a):
            continue
        # the mean is shown, never judged: no verdict is stored for it
        mean = sum(xs) / len(xs) if xs else None
        cells.append({"text": qc_cells.fmt("LFSM", mean, places, rule) if mean is not None else u"—",
                      "word": u"", "cls": u"qv-plain", "tip": u"", "notes": [], "prov": None})
        cells.append(_cell("LFSMD RPD", rsd, rsd_st, table, 0, None))
        for v in rsd:
            s = value_state(v, rsd_st)
            precs.append((a, v, s))
            states.append(s)
        out_rows.append({"analyte": a, "cells": cells, "state": qc_cells.row_state(cells[1:])})
    parents = _parents(spikes, members)
    n = len(members)
    note = (REPLICATES_NOTE % n) if len(parents) <= 1 else (LEVEL_NOTE % (n, level))
    return {"kind": u"set", "level": level or NO_LEVEL, "members": [_member(spikes, m) for m in members],
            "n": n, "acquired": _span(times, members), "parent": u", ".join(parents) or u"—",
            "rec": _strip_cell(recs, "LFSM", places, rule, u"recovery"),
            "prec": _strip_cell(precs, "LFSMD RPD", 0, None, u"RSD"),
            "verdict": _verdict(states), "meta": [], "none": False, "note": note,
            "heads": heads, "rows": out_rows, "refs": table.notes()}


def fortified(rows, spiked, kinds=("LFB", "LCS"), places=0, rule=None):
    """The fortified blanks' table: per analyte, for each fortified blank
    of the run (in kind order, then by name), the amount spiked into it and
    its own recovery side by side, cited by letter: a recovery is never
    shown beside another blank's spike.
    {"kinds": [code], "members": [{"name", "code"}], "rows": [{"analyte",
    "cells"}], "refs"} or None."""
    table = refs()
    members = []
    for k in kinds:
        names = sorted(set(v.get("level") for r in rows or []
                           for v in (((r.get("cells") or {}).get(k) or {}).get("values") or []) if v.get("level")))
        members += [{"name": n, "code": k} for n in names]
    if not members:
        return None
    out = []
    for r in rows or []:
        c = r.get("cells") or {}
        a = r.get("analyte")
        cells, held = [], False
        for m in members:
            vals, st = _values(r, m["code"], m["name"])
            held = held or bool(vals) or _not_spiked(spiked, m["name"], a)
            cells.append(_spiked_cell(spiked, m["name"], a, table))
            cells.append(_cell(m["code"], vals, st, table, places, rule))
        if not held:
            continue
        out.append({"analyte": a, "cells": cells, "state": qc_cells.row_state(cells[1::2])})
    present = [k for k in kinds if any(m["code"] == k for m in members)]
    return {"kinds": present, "members": members, "names": [m["name"] for m in members], "rows": out,
            "refs": table.notes()}


# ── the Blanks tab ─────────────────────────────────────────────────────────
KIND_NAMES = dict(ROLE_TITLES, FRB=u"Field reagent blank", TB=u"Trip blank")


def kind_name(code, several=False):
    name = KIND_NAMES.get(code) or code
    return name + u"s" if several else name


def blank_tables(rows, used, times=None, unit=u""):
    """The Blanks tab: [table], each {"title", "code", "several", "columns":
    [{"code", "kind", "name", "time"}], "rows": [{"analyte", "cells",
    "state"}], "refs"}. A column for each blank of a kind the method uses
    (`used`) that the run holds; the kinds with one blank share the first
    table, a kind with several has its own, one column per blank in run
    order. Each cell is the stored value with its verdict, its limit cited
    by letter."""
    times = times or {}
    kinds = [k for k in qc_cells.BLANK_COLUMNS if k in (used or ())]
    blanks = dict((k, []) for k in kinds)
    for r in rows or []:
        for k in kinds:
            for v in ((r.get("cells") or {}).get(k) or {}).get("values") or []:
                n = v.get("level") or u""
                if n and n not in blanks[k]:
                    blanks[k].append(n)
    for k in kinds:
        blanks[k].sort(key=lambda n: (times.get(n) or u"￿", n))
    single = [(k, blanks[k][0]) for k in kinds if len(blanks[k]) == 1]
    out = []
    if single:
        out.append(_blank_table(rows, single, u"", False, times, unit))
    for k in kinds:
        if len(blanks[k]) > 1:
            out.append(_blank_table(rows, [(k, n) for n in blanks[k]], k, True, times, unit))
    if len(out) == 1 and not out[0]["several"]:
        out[0]["title"] = u"Blanks"
    return [t for t in out if t["rows"]]


def _blank_table(rows, columns, code, several, times, unit):
    table = refs()
    out = []
    for r in rows or []:
        cells, any_value = [], False
        for k, n in columns:
            c = (r.get("cells") or {}).get(k) or {}
            vals = [v for v in c.get("values") or [] if (v.get("level") or u"") == n]
            any_value = any_value or bool(vals)
            for v in vals:
                unit = unit or (v.get("units") or u"").strip()
            cells.append(_cell(k, vals, c.get("status") or "ok", table, 0, None))
        if any_value:
            out.append({"analyte": r.get("analyte"), "cells": cells, "state": qc_cells.row_state(cells)})
    title = (u"%s · %d" % (kind_name(code, True), len(columns))) if several \
        else u"Blanks with one in this run"
    return {"title": title, "code": code, "several": several, "unit": unit,
            "columns": [{"code": k, "kind": kind_name(k), "name": n, "time": (times.get(n) or u"")[11:16]}
                        for k, n in columns],
            "rows": out, "refs": [(l, _named(t)) for l, t in table.notes()]}


def _named(text):
    """A blank limit as cited: its kind's name before the rule, "Method
    blank: MB ≤ 0.5 x RL"."""
    code = (text or u"").split(u" ")[0]
    return u"%s: %s" % (kind_name(code), text) if code in KIND_NAMES else text
