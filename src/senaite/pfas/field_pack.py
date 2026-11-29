# -*- coding: utf-8 -*-
"""What the phone fetches: the start screen and the trip pack.

    start(portal, contact) -> start.json
        the contact's client's projects that have a saved field plan and
        are active, the sampler's open trips, the laboratory's clock
    build_pack(portal, project, contact) -> pack.json
        everything a trip needs with no signal: only the project's own
        points (never another project's, never the regulator's layer), its
        analyses with core's bottles, measurements, field QC with the
        counts the phone counts on from, the words of every choice, and the
        project's planned samples not yet claimed; no location code
    qc_counts(samples, field_qc, today, trip_samples)
        per field QC kind: samples since the last of it, how many today and
        on this trip, every day a day on the laboratory's clock

A GET writes nothing: the last project is read from the sampler's trips,
never stored by a read. Pure helpers first; Plone is imported lazily.
Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import datetime

from senaite.pfas import field_contract as fc

# how far a phone's clock may differ from the laboratory's before the
# receipt flags it; the lab's own setting has no page yet
CLOCK_TOLERANCE_MIN = 5


# ── pure ──────────────────────────────────────────────────────────────────

def lab_day(saved_at):
    """The laboratory's date of a phone time with its offset ("YYYY-MM-DD"),
    or u"" when it cannot be read."""
    from senaite.pfas import field_sync, lab_time
    text = field_sync.utc_text(saved_at)
    day = lab_time.lab_date(text[:19]) if text else None
    return day.isoformat() if day is not None else u""


def qc_counts(samples, field_qc, today, trip_samples):
    """[{"kind", "since_last", "today", "trip"}] for each field QC row.
    `samples`: the project's field samples in the order taken, each
    {"field_qc": kind, "day": lab day}; `trip_samples` those of the open
    trip. since_last counts the ordinary samples after the last of the
    kind (all of them when there is none yet)."""
    out = []
    for row in field_qc or []:
        kind = row.get("kind")
        since = 0
        for s in samples or []:
            if s.get("field_qc") == kind:
                since = 0
            elif (s.get("field_qc") or "normal") == "normal":
                since += 1
        out.append({"kind": kind, "since_last": since,
                    "today": len([s for s in samples or [] if s.get("field_qc") == kind
                                  and s.get("day") == today]),
                    "trip": len([s for s in trip_samples or [] if s.get("field_qc") == kind])})
    return out


def summary(points, method_titles, measurement_names):
    """"4 sample points · PFAS, EPA 537.1 · pH, temperature and conductance at each point"."""
    parts = [u"%d sample point%s" % (points, u"" if points == 1 else u"s")]
    if method_titles:
        parts.append(u", ".join(method_titles))
    # in a sentence: "Temperature" reads "temperature", "pH" stays "pH"
    names = [n[:1].lower() + n[1:] if i and n[1:2].islower() else n
             for i, n in enumerate(measurement_names or [])]
    if names:
        said = names[0] if len(names) == 1 else u"%s and %s" % (u", ".join(names[:-1]), names[-1])
        parts.append(u"%s at each point" % said)
    return u" · ".join(parts)


def pack_point(info):
    """A point as the pack carries it: sample locations by id and label
    only (the phone sends a location id, never a code)."""
    facts = info.get("facts") or fc.point_from(None)
    return {"uid": info["uid"], "title": info["title"], "lat": info.get("lat"), "lon": info.get("lon"),
            "sample_type": {"uid": info.get("sample_type") or u"", "title": info.get("sample_type_title") or u""},
            "water_source": facts["water_source"], "needs_registration": facts["needs_registration"],
            "collection_method": facts["collection_method"], "treatment": facts["treatment"],
            "locations": [{"id": l["id"], "label": l["label"], "treatment": l["treatment"]}
                          for l in facts["locations"] if l.get("active")]}


def open_trips(records, client_uid, userid):
    """start.json's open_trips: the sampler's own field CoCs still open,
    each with the lab's last return reason, if it was returned."""
    out = []
    for r in records or []:
        meta = r.get("trip") or {}
        if r.get("origin") != fc.ORIGIN_FIELD or r.get("client_uid") != client_uid \
                or meta.get("sampler") != userid or r.get("status") != u"open":
            continue
        returned = r.get("returned") or []
        out.append({"trip_id": meta.get("trip_id") or u"", "coc": r.get("number"),
                    "project_uid": r.get("project_uid") or u"", "status": r.get("status"),
                    "returned_reason": returned[-1].get("reason") if returned else None})
    return out


def last_project(records, client_uid, userid, listed):
    """The project of the sampler's latest trip, when it is still listed."""
    mine = [r for r in records or [] if r.get("origin") == fc.ORIGIN_FIELD
            and r.get("client_uid") == client_uid and (r.get("trip") or {}).get("sampler") == userid]
    for r in sorted(mine, key=lambda r: r.get("number") or u"", reverse=True):
        if r.get("project_uid") in listed:
            return r["project_uid"]
    return None


# ── Plone ─────────────────────────────────────────────────────────────────

def _clock():
    from senaite.pfas import lab_time
    return {"server_time": datetime.datetime.utcnow().replace(microsecond=0).isoformat() + u"Z",
            "lab_zone": lab_time.zone() or u"UTC", "today": lab_time.today().isoformat()}


def _bottles(portal, profile_uid):
    """Core's bottles for an analysis profile: one per container and
    preservation its services name. Core holds no bottle count."""
    from bika.lims import api
    profile = api.get_object_by_uid(profile_uid, None) if profile_uid else None
    if profile is None:
        return []
    seen = []
    for uid in profile.getServiceUIDs() or []:
        service = api.get_object_by_uid(uid, None)
        if service is None:
            continue
        pair = []
        for name in ("Container", "Preservation"):
            field = service.getField(name) if hasattr(service, "getField") else None
            value = field.get(service) if field is not None else None
            if isinstance(value, (list, tuple)):
                value = value[0] if value else None
            pair.append(api.get_title(value) if value is not None and not isinstance(value, basestring_)
                        else u"")
        if any(pair) and pair not in seen:
            seen.append(pair)
    return [{"container": c, "preservation": p, "count": 1} for c, p in seen]


try:
    basestring_ = basestring                                 # noqa: F821
except NameError:                                            # Python 3
    basestring_ = str


def _project_samples(portal, project_uid, client_uid):
    """The project's field samples, in the order taken, as qc_counts reads
    them, and those of each trip: read from the client's field CoCs."""
    from bika.lims import api
    from senaite.pfas import coc_records as cr
    out, by_trip = [], {}
    for rec in cr.for_client(portal, client_uid):
        if rec.get("origin") != fc.ORIGIN_FIELD or rec.get("project_uid") != project_uid:
            continue
        for uid in rec.get("samples") or []:
            sample = api.get_object_by_uid(uid, None)
            record = fc.read_record(sample) if sample is not None else None
            if record is None:
                continue
            row = {"field_qc": record["field_qc"], "day": lab_day(record["saved_at"]),
                   "at": record["saved_at"]}
            out.append(row)
            by_trip.setdefault((rec.get("trip") or {}).get("trip_id"), []).append(row)
    from senaite.pfas.field_sync import _parse_iso
    out.sort(key=lambda r: _parse_iso(r["at"])[0] or datetime.datetime.min)
    return out, by_trip


def start(portal, contact):
    """start.json for a field staff contact."""
    from bika.lims import api
    from senaite.pfas import coc_records as cr, field_plan
    from senaite.pfas.project_ref import all_projects
    client = api.get_parent(contact)
    client_uid = api.get_uid(client)
    userid = fc.to_text(contact.getUsername())
    projects = []
    for obj in all_projects(portal):
        if getattr(obj, "client_uid", None) != client_uid:
            continue
        info = field_plan.project_info(portal, obj.UID())
        plan = info["plan"]
        if info["status"] != u"active" or not plan["revision"]:
            continue
        titles = []
        for a in plan["analyses"]:
            from senaite.pfas.method_profile_store import get_profile
            title = get_profile(portal, a["method"]).get("display_name") or a["method"]
            if title not in titles:
                titles.append(title)
        names = dict((p["id"], p["name"]) for p in field_plan.parameters(portal))
        projects.append({"uid": info["uid"], "title": info["title"], "plan_revision": plan["revision"],
                         "summary": summary(len(plan["points"]), titles,
                                            [names.get(m["parameter"], m["parameter"])
                                             for m in plan["measurements"]])})
    records = cr.for_client(portal, client_uid)
    out = {"version": fc.CONTRACT_VERSION,
           "sampler": {"userid": userid, "name": fc.to_text(contact.getFullname()) or userid,
                       "client": fc.to_text(api.get_title(client))},
           "projects": projects,
           "last_project": last_project(records, client_uid, userid, set(p["uid"] for p in projects)),
           "open_trips": open_trips(records, client_uid, userid)}
    out.update(_clock())
    return out


def _basemap(portal):
    """The pack's basemap: none unless the lab allowed an online basemap on
    the phone (field_basemaps.pack_basemap)."""
    from senaite.pfas import annotation_store, field_basemaps
    return field_basemaps.pack_basemap(annotation_store.read_json(portal, fc.BASEMAPS_KEY, None))


def build_pack(portal, project, contact):
    """pack.json for `project` (field_plan.project_info), already proved
    to be the contact's client's."""
    from bika.lims import api
    from senaite.pfas import coc_create, coc_records as cr, field_plan, field_planned
    from senaite.pfas.method_profile_store import get_profile
    client = api.get_parent(contact)
    client_uid = api.get_uid(client)
    userid = fc.to_text(contact.getUsername())
    plan = project["plan"]
    points = []
    for uid in plan["points"]:
        info = field_plan.point_info(uid)
        if info is not None and info["client_uid"] == client_uid:
            points.append(pack_point(info))
    analyses = []
    for a in plan["analyses"]:
        analyses.append({"sample_type": a["sample_type"], "method": a["method"],
                         "title": get_profile(portal, a["method"]).get("display_name") or a["method"],
                         "bottles": _bottles(portal, coc_create.profile_uid(portal, a["method"],
                                                                            a["sample_type"]))})
    params = dict((p["id"], p) for p in field_plan.parameters(portal))
    measurements = []
    for m in plan["measurements"]:
        p = params.get(m["parameter"]) or {}
        row = {"parameter": m["parameter"], "name": p.get("name") or m["parameter"], "unit": m["unit"],
               "kind": p.get("kind") or u"reading"}
        if m.get("lower_range"):
            row["lower_range"] = m["lower_range"]
        measurements.append(row)
    kinds = field_plan.field_qc_kinds()
    offered = dict((k["kind"], k["words"]) for k in kinds)
    rows = [q for q in plan["field_qc"] if q["kind"] in offered and q["frequency"] != "none"]
    samples, by_trip = _project_samples(portal, project["uid"], client_uid)
    clock = _clock()
    trip_rows = []
    for t in open_trips(cr.for_client(portal, client_uid), client_uid, userid):
        if t["project_uid"] == project["uid"]:
            trip_rows = by_trip.get(t["trip_id"]) or []
    counts = dict((c["kind"], c) for c in qc_counts(samples, rows, clock["today"], trip_rows))
    field_qc = [dict(q, words=offered[q["kind"]], since_last=counts[q["kind"]]["since_last"],
                     today=counts[q["kind"]]["today"], trip=counts[q["kind"]]["trip"]) for q in rows]
    words = field_plan.value_words(portal, client)
    lists = field_plan.value_lists(portal, client)
    out = {"version": fc.CONTRACT_VERSION,
           "project": {"uid": project["uid"], "title": project["title"],
                       "site": plan["site"] or u"", "status": project["status"]},
           "plan_revision": plan["revision"],
           "sampler": {"userid": userid, "name": fc.to_text(contact.getFullname()) or userid},
           "clock_tolerance_min": CLOCK_TOLERANCE_MIN,
           "defaults": plan["defaults"], "points": points, "analyses": analyses,
           "measurements": measurements, "field_qc": field_qc,
           "planned": field_planned.planned_for(portal, project["uid"], client_uid),
           "words": {"collection_methods": field_plan.words_list(words, "sample_collection_methods", lists.get("sample_collection_methods")),
                     "treatments": field_plan.words_list(words, "treatment_statuses", lists.get("treatment_statuses")),
                     "filtered": field_plan.words_list(words, "parameter_filtered", lists.get("parameter_filtered")),
                     "field_qc_kinds": kinds,
                     "reasons": [{"id": k, "words": w} for k, w in fc.NO_SAMPLE_REASONS]},
           "areas": plan["areas"], "number_block": None, "basemap": _basemap(portal)}
    out.update(clock)
    return out
