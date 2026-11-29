# -*- coding: utf-8 -*-
"""The lab's bottle-kit planning: what a kit holds for a client's field plan,
the field QC the plan's frequency suggests, the rows the lab previews, and
how far the kit has been sampled.

    suggest_qc(field_qc, n_samples)      [{"kind", "count", "why"}] from the plan
    client_sample_id(prefix, n)          "WELL-01-02"
    kit_rows(points, qc)                 the rows plan_samples makes, in order
    bottles(rows)                        a point's containers as one line
    template_boxes(partitions, st)       container and preservative words of a template
    kit_state(samples)                   ("Planned · 2 of 5 sampled", counts)
    sample_status(state, coc)            one bottle's status words
    label_rows(samples, client)          the label values, a row per bottle

Pure; Plone is read only by the view (browser/field_kit.py). Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import math

from senaite.pfas import field_contract as fc

QC_PREFIX = {"duplicate": u"DUP", "field_blank": u"FRB", "trip_blank": u"TB",
             "equipment_blank": u"EB", "source_water_blank": u"SWB"}
COUNT_MAX = 50           # samples one row of the kit may ask for


def suggest_qc(field_qc, n_samples, days=1):
    """The field QC a plan's frequencies call for over `n_samples` of the
    kit: per day or per trip, one (a day each for `days`); one per N samples
    (field_contract.FREQUENCY_STEPS) rounded up; custom every `n`. Only the
    kinds the plan and the phone offer (field_plan.field_qc_kinds).
    [{"kind", "words", "count", "why"}]."""
    from senaite.pfas import field_plan
    words = dict((k["kind"], k["words"]) for k in field_plan.field_qc_kinds())
    steps = dict(fc.FREQUENCY_STEPS)
    out = []
    for q in field_qc or []:
        kind, freq = q.get("kind"), q.get("frequency")
        if kind not in words or kind == "normal" or freq in (None, "none"):
            continue
        step = steps.get(freq)
        if freq == "custom" and isinstance(q.get("n"), int) and not isinstance(q.get("n"), bool) and q["n"] > 0:
            step = q["n"]
        if freq == "per_day":
            count, why = days, dict(fc.FREQUENCY_WORDS)["per_day"]
        elif freq == "per_trip":
            count, why = 1, dict(fc.FREQUENCY_WORDS)["per_trip"]
        elif step:
            count, why = int(math.ceil(n_samples / float(step))), u"One per {0} samples".format(step)
        else:
            continue
        out.append({"kind": kind, "words": words[kind], "count": count if n_samples else 0, "why": why})
    return out


def count_of(value, limit=COUNT_MAX):
    """A count from a form value: a whole number from 0 to `limit`, else 0."""
    try:
        n = int(u"%s" % value)
    except (TypeError, ValueError):
        return 0
    return n if 0 <= n <= limit else 0


def client_sample_id(prefix, n):
    return u"{0}-{1:02d}".format(prefix, n)


def kit_rows(points, qc, used=()):
    """The rows of a kit, in order: each point's samples, then the QC.
    `points`: [{"uid", "title", "count", "method", "container", "preservation"}];
    `qc`: [{"kind", "count", "of"}] (`of`: the point title a duplicate is of).
    Row: {"point", "title", "field_qc", "client_sample_id", "method",
    "container", "preservation", "duplicate_of"}. `used`: the client sample
    IDs the project's earlier kits made: numbering carries on from them, so a
    second kit never repeats WELL-01-01 (a scanned or typed ID names one bottle)."""
    last = {}
    for text in used or ():
        stem, _dash, tail = (text or u"").rpartition(u"-")
        if tail.isdigit() and stem:
            last[stem] = max(last.get(stem, 0), int(tail))

    def number(stem, n):
        return client_sample_id(stem, last.get(stem, 0) + n)

    rows = []
    for p in points or []:
        for n in range(1, count_of(p.get("count")) + 1):
            rows.append({"point": p["uid"], "title": p["title"], "field_qc": "normal",
                         "client_sample_id": number(p["title"], n), "method": p.get("method") or u"",
                         "container": p.get("container") or u"", "preservation": p.get("preservation") or u"",
                         "container_uid": p.get("container_uid") or u"",
                         "preservation_uid": p.get("preservation_uid") or u"", "duplicate_of": u""})
    by_title = dict((p["title"], p) for p in points or [])
    for q in qc or []:
        kind = q.get("kind")
        if kind not in QC_PREFIX:
            continue
        home = by_title.get(q.get("of")) or (points or [{}])[0]
        if not home or "uid" not in home:
            continue
        for n in range(1, count_of(q.get("count")) + 1):
            rows.append({"point": home["uid"], "title": home["title"], "field_qc": kind,
                         "client_sample_id": number(QC_PREFIX[kind], n),
                         "method": home.get("method") or u"", "container": home.get("container") or u"",
                         "preservation": home.get("preservation") or u"",
                         "container_uid": home.get("container_uid") or u"",
                         "preservation_uid": home.get("preservation_uid") or u"",
                         "duplicate_of": home["title"] if kind == "duplicate" else u""})
    seen = set(used or ())
    for r in rows:
        # a duplicate of a point made twice, or two points with one name, never share an ID
        base, n = r["client_sample_id"], 1
        while r["client_sample_id"] in seen:
            n += 1
            r["client_sample_id"] = u"{0}-{1}".format(base, n)
        seen.add(r["client_sample_id"])
    return rows


def bottles(*words):
    """A container and its preservative as one line."""
    return u", ".join(w for w in words if w)


def template_refs(partitions, sample_type_uid, title_of=lambda x: x):
    """{"container": [(uid, title)], "preservation": [(uid, title)]} a Sample
    Template names for a sample type, each once, in the template's order:
    the references core stores, so a planned sample can carry them."""
    out = {"container": [], "preservation": []}
    for part in partitions or []:
        types = part.get("sampletype") or part.get("sample_type") or []
        types = [types] if not isinstance(types, (list, tuple)) else list(types)
        if types and sample_type_uid not in types:
            continue
        for key in out:
            val = part.get(key) or []
            for uid in ([val] if not isinstance(val, (list, tuple)) else val):
                if uid and uid not in [u for u, _t in out[key]]:
                    out[key].append((uid, title_of(uid) or u""))
    return out


def template_boxes(partitions, sample_type_uid, title_of=lambda x: x):
    """(container words, preservative words) a Sample Template names for a
    sample type: its partitions' containers and preservations, read as
    core stores them (a UID or a list of them), each shown by `title_of`."""
    containers, preservations = [], []
    for part in partitions or []:
        types = part.get("sampletype") or part.get("sample_type") or []
        types = [types] if not isinstance(types, (list, tuple)) else list(types)
        if types and sample_type_uid not in types:
            continue
        for key, into in (("container", containers), ("preservation", preservations)):
            val = part.get(key) or []
            for uid in ([val] if not isinstance(val, (list, tuple)) else val):
                words = title_of(uid)
                if words and words not in into:
                    into.append(words)
    return u", ".join(containers), u", ".join(preservations)


def sample_status(state, coc):
    """The words of one bottle's status."""
    if state == "cancelled":
        return u"Not taken"
    if state == "to_be_sampled":
        return u"Planned"
    if coc:
        return u"On trip {0}".format(coc)
    return u"Sampled"


def kit_state(samples):
    """(words, counts) for a kit: "Planned · 2 of 5 sampled". `samples`:
    [{"state", "coc"}]. A cancelled bottle is not counted as one to sample."""
    live = [s for s in samples or [] if s.get("state") != "cancelled"]
    sampled = len([s for s in live if s.get("state") != "to_be_sampled"])
    counts = {"total": len(live), "sampled": sampled, "waiting": len(live) - sampled,
              "cancelled": len(samples or []) - len(live)}
    if not live:
        return u"No bottles planned", counts
    head = u"Planned" if sampled < len(live) else u"All sampled"
    return u"{0} · {1} of {2} sampled".format(head, sampled, len(live)), counts


def label_rows(samples, client_title, date):
    """The label values of a kit's bottles (document_templates.SAMPLE_LABEL_FIELDS),
    one row each."""
    t = fc.to_text
    out = []
    for s in samples or []:
        out.append({"sample_id": t(s.get("lab_id")), "client_sid": t(s.get("client_sample_id")),
                    "client": t(client_title), "point": t(s.get("point")), "matrix": t(s.get("matrix")),
                    "method": t(s.get("method")), "container": t(s.get("container")), "qc": t(s.get("qc")),
                    "date": t(date)})
    return out
