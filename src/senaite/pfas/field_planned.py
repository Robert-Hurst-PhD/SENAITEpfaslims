# -*- coding: utf-8 -*-
"""Planned samples: lab samples made before they are taken.

A planned sample is made through the one CoC creation path with a Sample
Template that requires sampling, so core creates it in to-be-sampled; it
carries a field record with `planned` true and its project, and no CoC
number. Whichever field sampler scans its label claims it for their trip:
the claim sets its CoC number to the trip's, writes the record's trip, and
takes core's "sample" transition with DateSampled and Sampler set first.
An attempt naming a planned sample claims it the same way but takes no
transition; at receipt the lab cancels it with the attempt's reason, so
nothing is cancelled from the phone. One nobody visited stays for a later
trip.

Core's "sample" transition needs "Transition: Sample Sample", which a
client contact does not hold. It is opened for exactly one case and no
wider: claim() runs the one doActionFor(sample, "sample") under an
elevation named after the sampler (so core's review history and Sampler
read the sampler), only after claim_problems passed: the user is the
client's field staff, the sample is that client's, of the trip's project,
planned, still to be sampled and unclaimed. No role or permission is
granted to anyone, and nothing else runs elevated.

    planned_info(uid), planned_for(portal, project_uid, client_uid)
    claim_problems(info, client_uid, project_uid, is_field_staff) -> [words]
    claim(portal, sample_uid, trip, record, sampled, userid, client_uid, take_sample)
    plan_samples(portal, request, project, template_uid, contact_uid, rows, by, at)
    cancel_not_taken(portal, rec, by, at) -> [sample ids cancelled]

The record keeps the project as `project_uid` beside the contract's keys
(the contract's record has no project: a planned sample has no trip yet).
Python 2.7 and 3; Plone is imported lazily.
"""
from __future__ import absolute_import, unicode_literals

import json

from senaite.pfas import field_contract as fc

TO_BE_SAMPLED = "to_be_sampled"
NOT_FIELD_STAFF = u"Only the client's field staff take a planned sample."
OTHER_CLIENT = u"This bottle is not one of yours."
OTHER_PROJECT = u"This bottle is planned for another project."
NOT_PLANNED = u"This sample was not planned for the field."
TAKEN = u"The lab has this bottle already."
CLAIMED = u"This bottle is already saved for another sample."
NOT_SAMPLED = u"The bottle could not be marked as sampled."


def claim_problems(info, client_uid, project_uid, is_field_staff):
    """Why this claim may not run, as words ([] when it may). Every check
    is the claim's own, made again here although the sync made them:
    the elevation below runs only when this list is empty."""
    if not is_field_staff:
        return [NOT_FIELD_STAFF]
    if info is None or not info.get("planned"):
        return [NOT_PLANNED]
    out = []
    if not client_uid or info.get("client_uid") != client_uid:
        out.append(OTHER_CLIENT)
    if not project_uid or info.get("project_uid") != project_uid:
        out.append(OTHER_PROJECT)
    if info.get("state") != TO_BE_SAMPLED:
        out.append(TAKEN)
    if info.get("coc"):
        out.append(CLAIMED)
    return out


def kind_of(words):
    """The phone kind of a CoC FieldQCType."""
    return dict((w, k) for k, w in fc.FIELD_QC_KINDS).get(words or u"", "normal")


def pack_row(info):
    """A planned sample as the pack lists it; `codes` are the label's printed
    texts, its sample ID and its client sample ID, exactly as printed (the
    phone compares them ignoring case and spaces)."""
    codes = []
    for text in (info["lab_id"], info.get("client_sample_id")):
        text = (text or u"").strip()
        if text and text.lower() not in [c.lower() for c in codes]:
            codes.append(text)
    return {"uid": info["uid"], "lab_id": info["lab_id"], "client_sample_id": info.get("client_sample_id") or u"",
            "point": info.get("point") or u"", "sample_type": info.get("sample_type") or u"",
            "field_qc": info.get("field_qc") or "normal", "codes": codes}


# ── Plone ─────────────────────────────────────────────────────────────────

def _raw(sample):
    from senaite.pfas import annotation_store
    raw = annotation_store.read_json(sample, fc.RECORD_KEY, None)
    return raw if isinstance(raw, dict) else None


def _info(sample):
    from bika.lims import api
    raw = _raw(sample)
    if raw is None or not raw.get("planned"):
        return None
    point = sample.getSamplePoint()
    st = sample.getSampleType()
    return {"uid": api.get_uid(sample), "lab_id": sample.getId(),
            "client_sample_id": sample.getClientSampleID() or u"",
            "client_uid": sample.getClientUID(), "project_uid": raw.get("project_uid") or u"",
            "point": api.get_uid(point) if point is not None else u"",
            "sample_type": api.get_uid(st) if st is not None else u"",
            "field_qc": kind_of(sample.getField("FieldQCType").get(sample)),
            "state": api.get_review_status(sample),
            "coc": sample.getField("CoCNumber").get(sample) or u"", "planned": True}


def planned_info(uid):
    """{"uid", "lab_id", "client_uid", "project_uid", "point", "state",
    "coc", ...} of a planned sample, or None (no such sample, or not
    planned)."""
    from bika.lims import api
    sample = api.get_object_by_uid(uid, None) if uid else None
    if sample is None or getattr(sample, "portal_type", None) != "AnalysisRequest":
        return None
    return _info(sample)


def planned_for(portal, project_uid, client_uid):
    """The project's planned samples not yet claimed (pack.json planned)."""
    from bika.lims import api
    out = []
    for brain in api.search({"portal_type": "AnalysisRequest", "getClientUID": client_uid,
                             "review_state": TO_BE_SAMPLED}, "senaite_catalog_sample"):
        info = _info(api.get_object(brain))
        if info is not None and info["client_uid"] == client_uid and info["project_uid"] == project_uid \
                and not info["coc"]:
            out.append(pack_row(info))
    return sorted(out, key=lambda r: r["lab_id"])


def _take_sample(portal, sample, userid):
    """Core's "sample" transition, and only it, under the sampler's own
    name; every check is made by the caller."""
    from bika.lims import api
    from bika.lims.workflow import doActionFor
    from senaite.pfas.field_plan import elevated
    with elevated(portal, userid):
        doActionFor(sample, "sample")
    if api.get_review_status(sample) == TO_BE_SAMPLED:
        raise ValueError(NOT_SAMPLED)


def claim(portal, sample_uid, trip, record, sampled, userid, client_uid, take_sample, row=None):
    """Claim the planned sample for `trip` (a field CoC record). `record`:
    the field record the sync made; `sampled`: the collection time as
    field_sync.utc_text gives it. Raises ValueError when a check fails."""
    from bika.lims import api
    from DateTime import DateTime
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import lab_time
    sample = api.get_object_by_uid(sample_uid, None)
    info = _info(sample) if sample is not None else None
    meta = (trip or {}).get("trip") or {}
    contact = _contact_of(userid, (trip or {}).get("client_uid"))
    staff = bool(contact is not None and meta.get("sampler") == userid
                 and fc.read_roles(contact).get("field_staff"))
    problems = claim_problems(info, client_uid if client_uid == trip.get("client_uid") else None,
                              trip.get("project_uid"), staff)
    if problems:
        raise ValueError(u" ".join(problems))
    raw = _raw(sample) or {}
    # what the lab planned (the project, the kit's analysis and bottles, its
    # log) stays on the record: the sampler's facts lay over it
    kept = dict(raw)
    kept.update(record or {})
    # a bottle the sampler takes as another kind than it was planned (a
    # duplicate, a blank) is that kind: the record, core's field QC type and
    # the sample a duplicate copies all follow the phone
    qc_kind = (record or {}).get("field_qc") or info["field_qc"] if row else info["field_qc"]
    kept.update(planned=True, created_in_field=False, field_qc=qc_kind,
                project_uid=raw.get("project_uid"), log=list(raw.get("log") or []) + list((record or {}).get("log") or []))
    sample.getField("CoCNumber").set(sample, trip["number"])
    if row:
        sample.getField("FieldQCType").set(sample, row.get("field_qc") or u"")
        sample.getField("FieldQCOf").set(sample, row.get("field_qc_of") or u"")
    IAnnotations(sample)[fc.RECORD_KEY] = json.dumps(kept)
    if take_sample:
        sample.setDateSampled(lab_time.typed(sampled) or DateTime(sampled))
        sample.setSampler(userid)
        _take_sample(portal, sample, userid)
    sample.reindexObject()


def _contact_of(userid, client_uid):
    """The contact of `userid` among the client's own contacts, or None."""
    from bika.lims import api
    client = api.get_object_by_uid(client_uid, None) if client_uid else None
    for contact in (client.objectValues(str("Contact")) if client is not None else []):
        if contact.getUsername() == userid:
            return contact
    return None


NO_CONTAINER = u"The container {0} is not one this laboratory has set up."
NO_PRESERVATION = u"The preservative {0} is not one this laboratory has set up."
NOT_FIELD_CONTACT = u"The kit goes to a contact of this client who is field staff."


def contact_problems(contact_uid, client_uid):
    """[problems]: the kit's contact must be one of the client's own contacts
    flagged field staff."""
    from bika.lims import api
    contact = api.get_object_by_uid(contact_uid, None) if contact_uid else None
    if contact is None or api.get_uid(api.get_parent(contact)) != client_uid \
            or not fc.read_roles(contact)["field_staff"]:
        return [NOT_FIELD_CONTACT]
    return []


def reference_problems(row):
    """[problems]: a container or preservative a row names must exist; core's
    reference fields drop what they cannot resolve, silently."""
    from bika.lims import api
    out = []
    for key, words, text in (("container_uid", NO_CONTAINER, "container"), ("preservation_uid", NO_PRESERVATION, "preservation")):
        uid = row.get(key)
        if uid and api.get_object_by_uid(uid, None) is None:
            out.append(words.format(row.get(text) or uid))
    return out


def plan_samples(portal, request, project, template_uid, contact_uid, rows, by, at, kit_id=u""):
    """Make the planned samples of `project` (field_plan.project_info):
    one per row {"point", "field_qc" (a phone kind), "client_sample_id"},
    with the plan's analysis for the point's matrix. Returns
    ([uids], [problems]); nothing is made when there is a problem."""
    from senaite.pfas import coc_create, field_plan, field_sync
    plan = project["plan"]
    made, problems, jobs = [], [], []
    for row in rows or []:
        info = field_plan.point_info(row.get("point"))
        if info is None or info["client_uid"] != project["client_uid"] or info["uid"] not in plan["points"]:
            problems.append(u"A planned sample names a point outside this project's field plan.")
            continue
        method = next((a["method"] for a in plan["analyses"] if a["sample_type"] == info["sample_type"]), None)
        if not method:
            problems.append(field_sync.NO_ANALYSIS.format(info["sample_type_title"], info["title"]))
            continue
        asked = row.get("method")
        if asked and asked != method:
            # the lab may plan another analysis of the matrix, one the matrix has a profile for
            if not coc_create.profile_uid(portal, asked, info["sample_type"]):
                problems.append(coc_create.NO_PROFILE.format(asked))
                continue
            method = asked
        words = field_sync.field_qc_words(row.get("field_qc") or "normal")
        if words is None:
            problems.append(field_sync.BAD_QC)
            continue
        jobs.append((info, method, words, row))
    if problems:
        return [], problems
    from zope.annotation.interfaces import IAnnotations
    from bika.lims import api
    problems = contact_problems(contact_uid, project["client_uid"])
    for _info, _m, _w, row in jobs:
        problems.extend(reference_problems(row))
    if problems:
        unique = []
        for why in problems:
            if why not in unique:
                unique.append(why)
        return [], unique
    for info, method, words, row in jobs:
        line = {"client_sid": row.get("client_sample_id") or u"", "sampletype": info["sample_type"],
                "subtype": u"", "sampling_point": info["uid"], "sampled": u"",
                "container": row.get("container_uid") or u"", "preservation": row.get("preservation_uid") or u"",
                "method": method, "homogenisation": u"", "composite": False,
                "units": u"", "description": u"", "field_qc": words, "field_qc_of": u"",
                "compliance": False, "sample_uid": u""}
        uid = coc_create.create_planned(portal, request, project["client_uid"], line, contact_uid,
                                        template_uid)
        record = fc.record_from({"planned": True, "field_qc": row.get("field_qc") or "normal",
                                 "log": [{"at": at, "by": by, "what": "planned", "before": None,
                                          "after": project["uid"], "reason": u""}]})
        if row.get("duplicate_of"):
            record["log"][0]["reason"] = u"duplicate of %s" % row["duplicate_of"]
        record["project_uid"] = project["uid"]
        record["kit"] = {"method": method, "container": row.get("container") or u"",
                         "preservation": row.get("preservation") or u"",
                         "client_sample_id": row.get("client_sample_id") or u"", "kit_id": kit_id or u""}
        IAnnotations(api.get_object_by_uid(uid))[fc.RECORD_KEY] = json.dumps(record)
        made.append(uid)
    return made, []


def kit_of(portal, project_uid, client_uid):
    """Every planned bottle of the project, whatever its state, as the kit
    view and the labels read them: [{"uid", "lab_id", "client_sample_id",
    "point", "matrix", "method", "container", "qc", "state", "coc", "status"}]
    by lab ID."""
    from bika.lims import api
    from senaite.pfas import field_kit
    out = []
    for brain in api.search({"portal_type": "AnalysisRequest", "getClientUID": client_uid},
                            "senaite_catalog_sample"):
        sample = api.get_object(brain)
        info = _info(sample)
        if info is None or info["client_uid"] != client_uid or info["project_uid"] != project_uid:
            continue
        point = sample.getSamplePoint()
        st = sample.getSampleType()
        kind = dict(fc.FIELD_QC_KINDS).get(info["field_qc"]) or u""
        kit = (_raw(sample) or {}).get("kit") or {}
        out.append({"uid": info["uid"], "lab_id": info["lab_id"], "client_sample_id": info["client_sample_id"],
                    "point": fc.to_text(api.get_title(point)) if point is not None else u"",
                    "matrix": fc.to_text(api.get_title(st)) if st is not None else u"",
                    "method": kit.get("method") or u"",
                    "container": field_kit.bottles(kit.get("container"), kit.get("preservation")),
                    "kit_id": kit.get("kit_id") or u"", "qc": kind, "state": info["state"], "coc": info["coc"],
                    "status": field_kit.sample_status(info["state"], info["coc"])})
    return sorted(out, key=lambda r: r["lab_id"])


def not_taken(rec):
    """{sample uid: reason words} of the planned samples a trip's attempts
    claimed: each is cancelled at receipt with its attempt's reason."""
    words = dict(fc.NO_SAMPLE_REASONS)
    out = {}
    for a in ((rec or {}).get("field_entries") or {}).get("attempts") or []:
        if a.get("planned_sample_uid"):
            why = words.get(a.get("reason"), a.get("reason") or u"")
            out[a["planned_sample_uid"]] = u"%s%s" % (why, (u": " + a["note"]) if a.get("note") else u"")
    return out


def cancel_not_taken(portal, rec, by, at):
    """Cancel, with core's cancel transition under the receiving clerk's
    own rights, every planned sample of the trip still to be sampled that
    an attempt named; the reason goes on the sample's field record.
    Returns the sample ids cancelled."""
    from bika.lims import api
    from bika.lims.workflow import doActionFor
    from zope.annotation.interfaces import IAnnotations
    done = []
    for uid, reason in sorted(not_taken(rec).items()):
        sample = api.get_object_by_uid(uid, None)
        if sample is None or api.get_review_status(sample) != TO_BE_SAMPLED:
            continue
        doActionFor(sample, "cancel")
        if api.get_review_status(sample) != "cancelled":
            continue
        raw = _raw(sample) or {}
        raw.setdefault("log", []).append({"at": at, "by": by, "what": "cancelled", "before": None,
                                          "after": u"not taken", "reason": reason})
        IAnnotations(sample)[fc.RECORD_KEY] = json.dumps(raw)
        sample.reindexObject()
        done.append(sample.getId())
    return done
