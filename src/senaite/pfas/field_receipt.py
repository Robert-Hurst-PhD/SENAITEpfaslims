# -*- coding: utf-8 -*-
"""The lab's view of a field CoC: the receipt panel, a return to the
client, and a lab correction after receipt.

    panel(record, samples, points, missing=lambda sample: [], plan_revision=None)
        what the receiving clerk reads: who sent it, when and where, the
        window of entries, each entry with its point, matrix, method,
        location, treatment, QC, collection time, bottles, note, "Created in
        the field", "bottle marked F-07", the readings, the points that need
        registration, what the EDD still lacks, and the items that need
        attention; `missing(sample)` names what the EDD lacks for a sample
    return_to_client(record, reason, by, at) -> [problems]
        only a CoC not received yet; it goes back to open with the lab's
        reason, and the sampler sees it on the phone
    correct(sample, record, fields, reason, by, at) -> [problems]
        after receipt only, by the lab, with a reason, each change logged
        with the earlier value

Pure but for correct's write. Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy
import json

from senaite.pfas import field_contract as fc

RECEIVED, SUBMITTED, OPEN = u"received", u"submitted", u"open"
CORRECTABLE = ("location_id", "collection_method", "treatment", "filtered", "bottles", "note", "qc_sources")

NO_REASON = u"Say why the CoC goes back to the client."
NOT_SENT = u"Only a CoC the sampler has ended and the lab has not received can be returned."
NOT_FIELD = u"Only a field CoC is returned to the client from here."
NO_CORRECTION_REASON = u"Say why the field record is corrected."
NOT_RECEIVED_YET = u"Before receipt the sampler changes the record from the phone, or the lab returns the CoC."
NO_RECORD = u"This sample has no field record."
NOT_CORRECTABLE = u"{0} is not corrected here."
NOT_ENDED = (u"The sampler has not ended this trip: receive it after End trip is recorded, or return it to the "
             u"client.")
EDD_BLOCKED = u"The field data EDD was not made: {0}"


def _clock_words(minutes):
    return u"Phone clock off by %d minute%s" % (minutes, u"" if minutes == 1 else u"s")


def _hm(iso):
    """The phone's own clock time of an ISO time, "HH:MM"."""
    text = (iso or u"")
    return text[11:16] if len(text) >= 16 else text


def readings_line(readings, names):
    """One measurement round in words: "pH 7.21 pH units · Turbidity not measured"."""
    parts = []
    for r in readings or []:
        name = names.get(r.get("parameter"), r.get("parameter"))
        if r.get("state") == "read":
            parts.append(u"%s %s %s" % (name, r.get("value"), r.get("unit")))
        elif r.get("state") == "not_measured":
            parts.append(u"%s not measured" % name)
        else:
            below = r.get("lower_range")
            parts.append(u"%s below %s %s" % (name, below, r.get("unit")) if below
                         else u"%s below range" % name)
    return u" · ".join(parts)


def distance_words(m):
    return u"%d m" % round(m) if m < 1000 else u"%.1f km" % (m / 1000.0)


def shown(iso):
    """A phone's time (an ISO time with its offset) on the laboratory's clock."""
    from senaite.pfas import field_sync, lab_time
    return lab_time.show(field_sync.utc_text(iso)) if iso else u""


def panel(record, samples, points, missing=lambda sample: [], plan_revision=None, names=None,
          tolerance_min=None, fix_tolerance_m=None):
    """Board 8's facts of a field CoC. `samples`: one dict per lab sample of
    the trip, {"uid", "lab_id", "matrix", "method", "point", "state",
    "field" (its field record, field_contract.record_from)}; `points`:
    {uid: {"title", "facts"}}; `names`: {parameter id: name}."""
    from senaite.pfas import field_pack, field_sync
    record = record or {}
    meta = record.get("trip") or {}
    names = names or {}
    tolerance = field_pack.CLOCK_TOLERANCE_MIN if tolerance_min is None else tolerance_min
    title = lambda uid: (points.get(uid) or {}).get("title") or u"a point not in the plan"  # noqa: E731
    reasons = dict(fc.NO_SAMPLE_REASONS)
    kinds = dict(fc.FIELD_QC_KINDS)
    items = record.get("items") or {}
    entries, clock, missing_all, unregistered = [], [], [], []
    far = []                                        # samples whose fix lies far from their point
    reach = fc.FIX_TOLERANCE_M if fix_tolerance_m is None else fix_tolerance_m
    to_mark = {}                                    # point uid -> title, for the lab's Mark registered
    for s in samples or []:
        rec = s.get("field") or {}
        facts = (points.get(s.get("point")) or {}).get("facts") or fc.point_from(None)
        locations = dict((l["id"], l) for l in facts.get("locations") or [])
        loc = locations.get(rec.get("location_id")) or {}
        item = items.get(rec.get("item_id")) or {}
        lacks = list(missing(s) or [])
        missing_all.extend(x for x in lacks if x not in missing_all)
        if facts.get("needs_registration") and title(s.get("point")) not in unregistered:
            unregistered.append(title(s.get("point")))
        if facts.get("needs_registration"):
            to_mark[s.get("point")] = title(s.get("point"))
        gap = rec.get("fix_distance_m")
        if fc.is_finite(gap) and gap > reach:
            far.append(u"The fix for %s is %s from %s." % (s.get("lab_id"), distance_words(gap), title(s.get("point"))))
        if rec.get("fix_outside_area"):
            far.append(u"The fix for %s is outside %s, the area it was taken for." % (s.get("lab_id"), rec["fix_outside_area"]))
        off = field_sync.clock_off(rec.get("saved_at"), rec.get("received_at"), tolerance)
        if off:
            clock.append(u"%s: %s" % (s.get("lab_id"), _clock_words(off)))
        entries.append({
            "kind": "sample", "uid": s.get("uid"), "lab_id": s.get("lab_id"), "point": title(s.get("point")),
            "matrix": s.get("matrix") or u"", "method": s.get("method") or u"",
            "location": loc.get("label") or u"", "treatment": rec.get("treatment") or u"",
            "qc": kinds.get(rec.get("field_qc") or "normal") or u"", "collected": rec.get("saved_at") or u"", "collected_text": shown(rec.get("saved_at")),
            "bottles": rec.get("bottles"), "note": rec.get("note") or u"",
            "created_in_field": bool(rec.get("created_in_field")), "planned": bool(rec.get("planned")),
            "marked": (u"bottle marked %s" % rec["field_number"]) if rec.get("field_number") else u"",
            "not_saved": item.get("complete") is False,
            "plan_revision": rec.get("plan_revision"), "state": s.get("state") or u"",
            "needs_registration": bool(facts.get("needs_registration")), "missing": lacks})
    lab_ids = dict((s.get("uid"), s.get("lab_id")) for s in samples or [])
    fe = record.get("field_entries") or {}
    for m in fe.get("measurements") or []:
        entries.append({"kind": "measurements", "point": title(m.get("point")), "at": m.get("at") or u"", "at_text": shown(m.get("at")),
                        "sample": lab_ids.get(m.get("sample_uid")) or u"",
                        "readings": readings_line(m.get("readings"), names)})
        if facts_needs(points, m.get("point")):
            to_mark[m.get("point")] = title(m.get("point"))
            if title(m.get("point")) not in unregistered:
                unregistered.append(title(m.get("point")))
    for a in fe.get("attempts") or []:
        planned = a.get("planned_sample_uid")
        entries.append({"kind": "attempt", "point": title(a.get("point")), "at": a.get("at") or u"", "at_text": shown(a.get("at")),
                        "reason": reasons.get(a.get("reason"), a.get("reason") or u""), "note": a.get("note") or u"",
                        "planned": lab_ids.get(planned) or u"", "cancel": bool(planned)})
        if facts_needs(points, a.get("point")) and title(a.get("point")) not in unregistered:
            unregistered.append(title(a.get("point")))
        if facts_needs(points, a.get("point")):
            to_mark[a.get("point")] = title(a.get("point"))
    off = field_sync.clock_off(meta.get("started_at"), _iso(record.get("created_at")), tolerance)
    if off:
        clock.insert(0, u"Trip start: %s" % _clock_words(off))
    sent = [v for v in (record.get("clock") or {}).values() if isinstance(v, int) and v]
    if sent:
        worst = max(sent, key=abs)
        clock.append(u"Phone clock {0} by {1} minute{2} when it sent".format(
            u"fast" if worst > 0 else u"slow", abs(worst), u"" if abs(worst) == 1 else u"s"))
    times = sorted(t for t in [e.get("collected") or e.get("at") for e in entries] if t)
    transfer = next((t for t in reversed(record.get("transfers") or []) if t.get("relinquished_by")), {})
    where = transfer.get("relinquished_where")
    attention = [{"kind": v.get("kind"), "seq": v.get("seq"), "message": (v.get("answer") or {}).get("message"),
                  "at": shown(v.get("saved_at")),
                  "point": title((v.get("data") or {}).get("point")) if (v.get("data") or {}).get("point") else u"",
                  "data": v.get("data")}
                 for _k, v in sorted(items.items(), key=lambda kv: kv[1].get("seq") or 0)
                 if (v.get("answer") or {}).get("status") in ("refused", "conflict")]
    failing = [{"kind": v.get("kind"), "seq": v.get("seq"), "error": v.get("error") or u"", "count": v.get("count") or 0,
                "last": shown(v.get("last"))}
               for _k, v in sorted((record.get("failing") or {}).items(), key=lambda kv: (kv[1].get("seq") or 0, kv[0]))
               if isinstance(v, dict) and _k not in items]
    to_come = [{"kind": e.get("kind"), "seq": e.get("seq")} for e in record.get("still_to_come") or []
               if isinstance(e, dict) and e.get("item_id") not in items]
    return {"field": True, "failing": failing, "still_to_come": to_come, "sampler": record.get("sampler") or meta.get("sampler") or u"",
            "started": meta.get("started_at") or u"", "ended": meta.get("ended_at") or u"",
            "relinquished_by": transfer.get("relinquished_by") or u"",
            "relinquished_at": transfer.get("relinquished_at") or u"",
            "relinquished_text": shown(transfer.get("relinquished_at")),
            "where": (u"%.5f, %.5f" % (where["lat"], where["lon"])) if where else u"",
            "accuracy_m": (where or {}).get("accuracy_m"),
            "window": (u"%s to %s" % (_hm(times[0]), _hm(times[-1]))) if times else u"",
            "plan_revision": meta.get("plan_revision"),
            "plan_changed": plan_revision is not None and meta.get("plan_revision") is not None
            and plan_revision != meta.get("plan_revision"),
            "returned": list(record.get("returned") or []), "clock": clock, "entries": entries,
            "needs_registration": unregistered, "missing": missing_all, "attention": attention, "far": far,
            "to_mark": [{"uid": u, "title": t} for u, t in sorted(to_mark.items(), key=lambda x: x[1])],
            "field_edd": _edd_summary(record.get("field_edd")),
            "counts": {"samples": len(samples or []), "measurements": len(fe.get("measurements") or []),
                       "attempts": len(fe.get("attempts") or [])}}


def _edd_summary(stored):
    """{"filename", "generated", "blocking"} of the stored field data EDD, or None."""
    if not isinstance(stored, dict) or not stored.get("filename"):
        return None
    return {"filename": stored["filename"], "generated": stored.get("generated") or u"",
            "blocking": int(stored.get("blocking_count") or 0)}


def facts_needs(points, uid):
    return bool(((points.get(uid) or {}).get("facts") or {}).get("needs_registration"))


def _iso(at):
    """A record's stored UTC time ("YYYY-MM-DDTHH:MM:SS") as ISO UTC."""
    text = (at or u"").replace(u" ", u"T")
    return text + u"Z" if text and not text.endswith(u"Z") else text


def receive_problem(record):
    """Why the lab may not receive this CoC yet, or u"". A field trip is
    received only once the sampler's End trip is recorded (status submitted):
    receiving an open or returned trip would lose the sampler's relinquish."""
    if (record or {}).get("origin") != fc.ORIGIN_FIELD:
        return u""
    return u"" if record.get("status") == SUBMITTED else NOT_ENDED


NOT_RECEIVED_FOR_EDD = u"Make the field data EDD once the CoC is received: until then the trip may still change."


def edd_problem(record):
    """Why the field data EDD cannot be made yet, or u"": it is made from a
    received CoC only."""
    return u"" if (record or {}).get("status") == RECEIVED else NOT_RECEIVED_FOR_EDD


def store_field_edd(record, csv_text, filename, errors, at):
    """[problems]; the trip's field data EDD kept on its CoC record. A file
    with a blocking error is not kept: the problems name why."""
    blocking = [e for e in errors or [] if e.get("type") == "BLOCKING"]
    if blocking:
        return [EDD_BLOCKED.format(e.get("message")) for e in blocking]
    record["field_edd"] = {"csv": csv_text, "filename": filename, "generated": at,
                           "error_count": len(errors or []), "blocking_count": 0}
    record.setdefault("log", []).append({"at": at, "by": u"", "what": u"field data EDD made", "before": None,
                                         "after": filename, "reason": u""})
    return []


def return_to_client(record, reason, by, at):
    """[problems]; the CoC goes back to open, the return kept and logged."""
    reason = (reason or u"").strip()
    if (record or {}).get("origin") != fc.ORIGIN_FIELD:
        return [NOT_FIELD]
    if record.get("status") != SUBMITTED:
        return [NOT_SENT]
    if not reason:
        return [NO_REASON]
    record["status"] = OPEN
    record.setdefault("returned", []).append({"by": by, "at": at, "reason": reason})
    record.setdefault("log", []).append({"at": at, "by": by, "what": u"returned to the client",
                                         "before": SUBMITTED, "after": OPEN, "reason": reason})
    return []


def corrected(field_record, coc_record, fields, reason, by, at):
    """(record, problems): the field record with the lab's correction, each
    change logged with the earlier value and the reason."""
    if field_record is None:
        return None, [NO_RECORD]
    if (coc_record or {}).get("status") != RECEIVED:
        return None, [NOT_RECEIVED_YET]
    if not (reason or u"").strip():
        return None, [NO_CORRECTION_REASON]
    bad = [k for k in sorted(fields or {}) if k not in CORRECTABLE]
    if bad:
        return None, [NOT_CORRECTABLE.format(k) for k in bad]
    out = copy.deepcopy(field_record)
    for key in sorted(fields or {}):
        if out.get(key) != fields[key]:
            out.setdefault("log", []).append({"at": at, "by": by, "what": key, "before": out.get(key),
                                              "after": fields[key], "reason": reason.strip()})
            out[key] = copy.deepcopy(fields[key])
    return out, []


def correction_problems(fields, codes, location_ids):
    """[problems] with the values of a lab correction: a code is one the
    profile offers, a location one of the point's, bottles a count, a note
    plain text. `codes` is {field: [allowed codes]}."""
    out = []
    for key, value in sorted((fields or {}).items()):
        if key in ("collection_method", "treatment", "filtered"):
            if value and codes.get(key) and value not in codes[key]:
                out.append(u"{0} is not one the lab offers".format(value))
        elif key == "location_id":
            if value and value not in location_ids:
                out.append(u"That is not a sample location of this point")
        elif key == "bottles":
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                out.append(u"Bottles is a whole number")
        elif key == "note":
            why = fc.text_problem(value, limit=fc.NOTE_MAX, multiline=True, label=u"The note")
            if why:
                out.append(why)
    return out


def correct(sample, record, fields, reason, by, at):
    """[problems]; the corrected field record written on the sample."""
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import annotation_store
    raw = annotation_store.read_json(sample, fc.RECORD_KEY, None)
    new, problems = corrected(fc.record_from(raw), record, fields, reason, by, at)
    if problems:
        return problems
    # keys beside the contract's (a planned sample's project) are kept
    keep = dict((k, v) for k, v in (raw or {}).items() if k not in new)
    keep.update(new)
    if "location_id" in (fields or {}):
        # the EDD reads the location as the sample was taken: a corrected location is the one it names
        from senaite.pfas import field_sync
        point = sample.getSamplePoint() if hasattr(sample, "getSamplePoint") else None
        facts = {"facts": fc.read_point(point)} if point is not None else None
        keep["point_snapshot"] = field_sync.snapshot_at_location(keep.get("point_snapshot"), facts, keep.get("location_id"))
    IAnnotations(sample)[fc.RECORD_KEY] = json.dumps(keep)
    sample.reindexObject()
    return []


# ── the panel over the portal (Plone) ─────────────────────────────────────

def _could_not_check(error):
    """missing(sample) when the EDD check cannot run: it never says nothing
    is missing, it says why it did not look."""
    line = u"the EDD check could not run: {0}".format(error)
    return lambda sample: [line]


def _edd_missing(portal, record):
    """missing(sample) as the EDD of the CoC's client names it
    (edd_field.missing), read from the sample's field facts. Fails closed."""
    from bika.lims import api
    from senaite.pfas import edd_field, edd_store
    try:
        uid = (record or {}).get("client_uid")
        client = api.get_object_by_uid(uid, None) if uid else None
        _pid, profile = edd_store.get_edd_profile_for_client(
            portal, edd_store.get_client_settings(client) if client is not None else {})
    except Exception as exc:                                   # noqa: BLE001
        return _could_not_check(u"%s" % (exc,))

    def missing(sample):
        try:
            return edd_field.missing(edd_field.facts_for(sample["obj"]), sample.get("matrix"), profile)
        except Exception as exc:                               # noqa: BLE001
            return _could_not_check(u"%s" % (exc,))(sample)
    return missing


def panel_for(portal, record, missing=None):
    """panel() of a field CoC as the CoC and receipt pages draw it, its
    samples, points and parameter names read from the portal. `missing`
    names what the EDD still lacks for one sample row; by default the
    EDD profile of the CoC's client says."""
    from bika.lims import api
    from senaite.pfas import field_plan
    from senaite.pfas.analysis_profiles import method_for_profile
    from senaite.pfas.method_profile_store import get_profile
    samples, points = [], {}
    for uid in (record or {}).get("samples") or []:
        sample = api.get_object_by_uid(uid, None)
        if sample is None:
            continue
        point = sample.getSamplePoint()
        point_uid = api.get_uid(point) if point is not None else u""
        mids = [m for m in (method_for_profile(portal, api.get_uid(p)) for p in sample.getProfiles() or []) if m]
        samples.append({"uid": uid, "lab_id": sample.getId(), "matrix": sample.getSampleTypeTitle() or u"",
                        "method": (get_profile(portal, mids[0]).get("display_name") or mids[0]) if mids else u"",
                        "point": point_uid, "state": api.get_review_status(sample),
                        "field": fc.read_record(sample), "obj": sample})
    fe = (record or {}).get("field_entries") or {}
    wanted = set(s["point"] for s in samples) | set(e.get("point") for k in ("measurements", "attempts")
                                                    for e in fe.get(k) or [])
    for uid in wanted:
        info = field_plan.point_info(uid) if uid else None
        if info is not None and info["client_uid"] == (record or {}).get("client_uid"):
            points[uid] = {"title": info["title"], "facts": info["facts"]}
    project = field_plan.project_info(portal, (record or {}).get("project_uid"))
    names = dict((p["id"], p["name"]) for p in field_plan.parameters(portal))
    return panel(record, samples, points, missing=missing or _edd_missing(portal, record),
                 plan_revision=project["plan"]["revision"] if project else None, names=names)
