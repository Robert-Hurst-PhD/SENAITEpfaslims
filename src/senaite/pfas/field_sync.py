# -*- coding: utf-8 -*-
"""The trip and the idempotent sync: one item from the phone, answered once.

    handle(item, ctx) -> answer
        pure: every rule of a trip is here; `ctx` is the server around it
        (PloneContext below, a fake in the tests)
    check_request(request) -> (ok, status, message)
        a sync POST must be a POST of application/json carrying the
        X-PFAS-Field header, sent from a page of this site (an Origin of
        this site; no Origin is refused)
    utc_text(iso) -> "YYYY-MM-DD HH:MM:SS UTC"
        a phone's time with its offset as the instant it names

Order of the checks: the trip is found and proved to be this client's,
this sampler's and this phone's BEFORE a stored answer is handed back, so a
replayed item id never tells anyone else a lab ID or a CoC number. Only
then does a known item id return its stored answer, unchanged: a lost
answer and a resend never make a second sample. A trip the lab received
takes nothing more from the phone; after receipt only the lab corrects.

`ctx` provides: user, contact_uid, client_uid, is_field_staff, now() (UTC
ISO "YYYY-MM-DDTHH:MM:SSZ"), load_trip(trip_id), save_trip(record),
issue_coc(project_uid, trip) -> record, cap_reached() -> (reached, cap),
project(uid), point(uid), create_sample(record, row) -> (uid, lab_id),
set_record(sample_uid, record), record_of(sample_uid), lab_name(userid),
codes(list_name) -> set of codes ("" set: not checked), planned(uid),
claim(sample_uid, record, row, sampled_utc, userid, take_sample),
point_titles() -> the client's sample point names, create_point(trip, point)
-> (uid, problems).

A point made on the phone ("New point here", a new_point item) is the
client's own and needs registration. Until its answer reaches the phone, the
phone's later items name it by the new_point's item id; the server reads
that id as the point it made, and the point is sampled on this trip although
the field plan does not list it yet.
Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy
import datetime
import json
import math
import re

import six

from senaite.pfas import field_contract as fc

_UUID = re.compile(r"^[0-9a-fA-F-]{8,64}$")
_FIELD_NUMBER = re.compile(r"^F-\d{2,4}$")
_ISO = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$")

# the refusals, in the words the phone shows ("Needs attention")
NOT_YOURS = u"This trip belongs to another client."
OTHER_SAMPLER = u"This trip was started by another sampler."
OTHER_PHONE = u"This trip was started on another phone."
NO_TRIP = u"This trip has not reached the lab yet: send its start first."
STARTED = u"This trip was started already."
RECEIVED = u"The lab has received this trip: ask the laboratory to correct it."
ENDED = u"This trip has ended: start a new trip."
NOT_FIELD_STAFF = u"Only the client's field staff send from the field."
NO_PROJECT = u"This project is not one of yours."
TOO_MANY_POINTS = u"A trip may add {0} new points at most: ask the laboratory."
NOT_ACTIVE = u"This project is closed: ask the laboratory."
NO_PLAN = u"This project has no field plan yet."
NO_POINT = u"This sample point is not one of yours."
OUT_OF_PLAN = u"{0} is not a point of this project's field plan."
NO_ANALYSIS = u"The field plan names no analysis for {0} at {1}."
NO_LOCATION = u"{0} has no such sample location."
BAD_QC = u"This kind of field QC is not offered."
NO_PARENT = u"Say which sample of this trip the field duplicate goes with."
PARENT_UNKNOWN = u"The sample this duplicates has not reached the lab yet."
FIELD_NUMBER_USED = u"{0} is already used on this trip."
BAD_FIELD_NUMBER = u"A field number reads F-01 upwards."
BAD_CODE = u"{0} is not one of the choices for {1}."
BAD_BOTTLES = u"Bottles is a whole number."
BAD_REASON = u"Choose why no sample was taken."
NOT_MEASURED_PARAMETER = u"{0} is not measured in this field plan."
WRONG_UNIT = u"{0} is measured in {1} in this field plan, not {2}."
BAD_STATE = u"{0}: say whether it was read."
BAD_VALUE = u"{0}: the reading is not a number."
NO_TARGET = u"The item this changes has not reached the lab."
NOT_CHANGEABLE = u"{0} cannot be changed from the phone: ask the laboratory."
NO_TITLE = u"Give the new point a name."
NOT_A_MATRIX = u"The field plan names no analysis for this matrix."
NO_PLACE = u"A new point needs the phone's position."
BAD_SOURCE = u"Say whether the water comes from a well or from surface water."
BAD_AREA = u"This area is not one of this project's field plan."
NEW_POINT_MAX = 50                  # new points one trip may make
BAD_ITEM = u"This item cannot be read: {0}."
WAITING = u"{0} item{1} {2} not reached the lab yet."
# a planned bottle (B7)
BOTTLE_OTHER_CLIENT = u"This bottle is not one of yours."
BOTTLE_OTHER_PROJECT = u"This bottle is planned for another project."
BOTTLE_OTHER_POINT = u"This bottle is planned for {0}."
BOTTLE_TAKEN = u"The lab has this bottle already."
BOTTLE_SAVED = u"This bottle is already saved for another sample."
CAP = (u"You have started %d CoC%s today, the most allowed. "
       u"Submit one you have open, or try again tomorrow.")

# what a change may alter on each kind of item it targets
CHANGEABLE = {
    "sample": ("complete", "location_id", "collection_method", "treatment", "filtered", "bottles",
               "note", "qc_sources", "field_number"),
    "attempt": ("reason", "note"),
    "measurements": ("readings",),
}
# value-word lists of the delivery profile that check a code the phone sends
CODE_LISTS = (("collection_method", "sample_collection_methods", u"the collection method"),
              ("treatment", "treatment_statuses", u"treatment"),
              ("filtered", "parameter_filtered", u"filtered"))


# ── pure helpers ──────────────────────────────────────────────────────────

def _parse_iso(text):
    """(naive UTC datetime, offset minutes or None) of an ISO time, or (None, None)."""
    m = _ISO.match((u"%s" % (text or u"")).strip())
    if not m:
        return None, None
    day, clock, zone = m.groups()
    fmt = "%Y-%m-%d %H:%M:%S" if clock.count(":") == 2 else "%Y-%m-%d %H:%M"
    try:
        wall = datetime.datetime.strptime("{0} {1}".format(day, clock), fmt)
    except ValueError:
        return None, None
    if not zone or zone == "Z":
        return wall, (0 if zone else None)
    sign = -1 if zone[0] == "-" else 1
    digits = zone[1:].replace(":", "")
    offset = sign * (int(digits[:2]) * 60 + int(digits[2:]))
    return wall - datetime.timedelta(minutes=offset), offset


def utc_text(iso):
    """A phone's time with its offset as the UTC instant it names, as
    "YYYY-MM-DD HH:MM:SS UTC" (lab_time.typed reads the marker as an
    instant, never as the laboratory's wall clock); "" when unreadable."""
    utc, _offset = _parse_iso(iso)
    return utc.isoformat(str(" ")) + u" UTC" if utc is not None else u""


def sampled_text(iso):
    """A phone's time with its offset as a CoC row's collection time: the
    UTC instant marked Z, which lab_time.typed reads as that instant (the
    CoC row's text passes through coc_entry.sample_values, which turns a T
    into a space, so the marker is a bare Z). While the laboratory's zone
    is not active the row's text is read as the server's clock, as every
    CoC row is, so it is the UTC clock unmarked. "" when unreadable."""
    from senaite.pfas import lab_time
    utc, _offset = _parse_iso(iso)
    if utc is None:
        return u""
    return utc.isoformat(str(" ")) + (u"Z" if lab_time.active() else u"")


def minutes_between(earlier, later):
    """later - earlier in minutes, each an ISO time; None when either is unreadable."""
    a, _x = _parse_iso(earlier)
    b, _y = _parse_iso(later)
    if a is None or b is None:
        return None
    return (b - a).total_seconds() / 60.0


def clock_off(saved_at, received_at, tolerance_min):
    """Minutes a phone's clock ran ahead of the lab's (its save is later
    than the lab received it), when more than the tolerance; else 0. The
    time is never corrected: it is the collection time holding times run
    from."""
    gap = minutes_between(received_at, saved_at)
    return int(round(gap)) if gap is not None and gap > (tolerance_min or 0) else 0


def sent_off(sent_at, received_at, tolerance_min):
    """Minutes the phone's clock was ahead (positive) or behind (negative)
    the lab's when it sent an item, when more than the tolerance; else 0.
    Never a refusal: it only warns on the receipt panel."""
    gap = minutes_between(received_at, sent_at)
    if gap is None or abs(gap) <= (tolerance_min or 0):
        return 0
    return int(round(gap))


def _answer(item_id, status, message=u"", result=None):
    return {"item_id": item_id, "status": status, "message": message or u"", "result": result or {}}


def _refused(item, message, result=None):
    return _answer(item.get("item_id") or u"", "refused", message, result)


def field_qc_words(kind):
    """The CoC's FieldQCType words of a phone kind, or None when the kind is
    not offered: only kinds whose words are field QC types of the CoC
    (coc_records.FIELD_QC_TYPES, read at call time) are offered."""
    from senaite.pfas import coc_records as cr
    words = dict(fc.FIELD_QC_KINDS).get(kind)
    if words is None:
        return None
    if words == u"":
        return words
    return words if words in cr.FIELD_QC_TYPES else None


def envelope_problems(item):
    """What makes an item unreadable, as words ([] when it reads)."""
    out = []
    if not isinstance(item, dict):
        return [u"not an item"]
    if item.get("version") != fc.CONTRACT_VERSION:
        out.append(u"version")
    if item.get("kind") not in fc.ITEM_KINDS:
        out.append(u"kind")
    for key in ("item_id", "trip_id", "device_id"):
        if not _UUID.match(u"%s" % (item.get(key) or u"")):
            out.append(key)
    if not isinstance(item.get("data"), dict):
        out.append(u"data")
    if _parse_iso(item.get("saved_at"))[0] is None:
        out.append(u"saved_at")
    seq = item.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        out.append(u"seq")
    out.extend(_text_problems(item))
    # a fix and a position are numbers or nothing: the lab's pages print them
    for key, numbers in (("gps", ("lat", "lon", "accuracy_m")), ("position", ("lat", "lon", "offset_m"))):
        value = item.get(key)
        if value is None:
            continue
        if not isinstance(value, dict) or not all(_is_number(value.get(k)) for k in numbers) \
                or fc.position_problem(value.get("lat"), value.get("lon")):
            out.append(key)
    off = item.get("device_offset_min")
    if off is not None and (isinstance(off, bool) or not isinstance(off, int) or not -1440 <= off <= 1440):
        out.append(u"device_offset_min")
    if item.get("kind") == "start_trip" and isinstance(item.get("data"), dict):
        rev = item["data"].get("plan_revision")
        if rev is not None and (isinstance(rev, bool) or not isinstance(rev, int) or rev < 1):
            out.append(u"plan_revision")
    return out


# what each kind of item may carry in its data: anything else is dropped, not stored
DATA_KEYS = {
    "start_trip": ("project", "plan_revision"),
    "sample": ("complete", "point", "location_id", "field_qc", "field_qc_of_item", "qc_sources", "collection_method",
               "treatment", "filtered", "bottles", "planned_uid", "field_number", "note", "area"),
    "attempt": ("point", "reason", "note", "planned_uid"),
    "measurements": ("point", "sample_item_id", "readings"),
    "change": ("target_item_id", "fields"),
    "end_trip": ("item_ids", "still_to_come"),
    "new_point": ("proposed_title", "sample_type", "lat", "lon", "water_source"),
}
ENVELOPE_KEYS = ("version", "item_id", "trip_id", "device_id", "seq", "kind", "saved_at", "sent_at",
                 "device_offset_min", "gps", "position", "data")
READING_KEYS = ("parameter", "value", "unit", "state", "below_range", "lower_range")


def clean_item(item):
    """The item rebuilt from what an item is: the envelope's own members, the
    fix and position from their known numbers, and the data of its kind.
    Whatever else a phone sent is dropped here, before anything is stored."""
    out = dict((k, item[k]) for k in ENVELOPE_KEYS if k in item)
    for key, names in (("gps", ("lat", "lon", "accuracy_m", "at")), ("position", ("lat", "lon", "how", "offset_m"))):
        value = item.get(key)
        if isinstance(value, dict):
            out[key] = dict((k, value[k]) for k in names if k in value and (
                is_text_or_number(value[k])))
    data = item.get("data") if isinstance(item.get("data"), dict) else {}
    keep = DATA_KEYS.get(item.get("kind"), ())
    out["data"] = dict((k, data[k]) for k in keep if k in data)
    if isinstance(out["data"].get("readings"), list):
        out["data"]["readings"] = [dict((k, r[k]) for k in READING_KEYS if k in r) if isinstance(r, dict) else r
                                   for r in out["data"]["readings"]]
    return out


def is_text_or_number(value):
    return value is None or isinstance(value, (six.string_types, int, float)) and not isinstance(value, bool)


def bounded_data(data):
    """A refused item's data as the trip keeps it: whole while it is small,
    else a note of how large it was."""
    size = len(json.dumps(data))
    return data if size <= fc.REFUSED_DATA_MAX else {"_dropped": size}


def _text_problems(item):
    """The phone's free text, as plain text: a note, a field number, ids."""
    data = item.get("data")
    kind = item.get("kind")
    if not isinstance(data, dict):
        return []
    out = []

    def check(name, value, limit=fc.NAME_MAX, multiline=False):
        if value in (None, u""):
            return
        if fc.text_problem(value, limit, multiline, label=name):
            out.append(name)

    if kind in ("sample", "attempt"):
        check(u"note", data.get("note"), fc.NOTE_MAX, True)
    if kind == "sample":
        check(u"field_number", data.get("field_number"))
        check(u"location_id", data.get("location_id"))
        srcs = data.get("qc_sources")
        if srcs is not None and (not isinstance(srcs, list)
                                 or any(fc.text_problem(x, label=u"x") for x in srcs)):
            out.append(u"qc_sources")
    if kind == "change":
        fields = data.get("fields")
        if isinstance(fields, dict):
            check(u"note", fields.get("note"), fc.NOTE_MAX, True)
            check(u"location_id", fields.get("location_id"))
    return out


def _finite(x):
    """Not NaN and not infinite (Python 2 has no math.isfinite)."""
    return not (math.isnan(x) or math.isinf(x))


def _is_number(value):
    """A number or nothing; never NaN or infinity (JSON cannot carry them)."""
    return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool)
                             and _finite(value))


def _where(item):
    """The place of a tap: the position used, with the fix's accuracy; None
    without a fix."""
    pos = item.get("position") if isinstance(item.get("position"), dict) else None
    gps = item.get("gps") if isinstance(item.get("gps"), dict) else None
    src = pos or gps
    if not src or src.get("lat") is None or src.get("lon") is None:
        return None
    return {"lat": src.get("lat"), "lon": src.get("lon"),
            "accuracy_m": (gps or {}).get("accuracy_m")}


_DECIMAL = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


def _number(text):
    """A finite decimal as typed ("7.21", "-0.5", "1e-3"); never "nan", "inf"
    or a value too large to hold."""
    text = u"%s" % text if text is not None else u""
    if not _DECIMAL.match(text.strip()):
        return False
    try:
        return _finite(float(text))
    except (TypeError, ValueError, OverflowError):
        return False


# ── the rules ─────────────────────────────────────────────────────────────

def handle(item, ctx):
    """The answer to one item (answers.json shapes). Saves the trip when the
    item changed it."""
    problems = envelope_problems(item)
    if problems:
        return _refused(item if isinstance(item, dict) else {}, BAD_ITEM.format(u", ".join(problems)))
    item = clean_item(item)
    if not ctx.is_field_staff:
        return _refused(item, NOT_FIELD_STAFF)
    trip = ctx.load_trip(item["trip_id"])
    if trip is None:
        if item["kind"] != "start_trip":
            return _refused(item, NO_TRIP)
        return _start(item, ctx)
    # whose trip: before any stored answer is handed back
    if trip.get("client_uid") != ctx.client_uid:
        return _refused(item, NOT_YOURS)
    meta = trip.get("trip") or {}
    if meta.get("sampler") != ctx.user:
        return _refused(item, OTHER_SAMPLER)
    if meta.get("device_id") != item["device_id"]:
        return _refused(item, OTHER_PHONE)
    known = (trip.get("items") or {}).get(item["item_id"])
    if known is not None:
        return dict(copy.deepcopy(known.get("answer") or {}), item_id=item["item_id"])
    if trip.get("status") == u"received":
        return _refused(item, RECEIVED)
    if item["kind"] == "start_trip":
        return _refused(item, STARTED)
    if trip.get("status") == u"submitted" and item["item_id"] not in still_to_come_ids(trip):
        return _refused(item, ENDED)
    if item["kind"] != "end_trip":
        # a project closed mid-trip takes no more entries; the sampler may still end the trip
        project = ctx.project(trip.get("project_uid")) or {}
        if project.get("status") != u"active":
            return _refused(item, NOT_ACTIVE)
    handler = {"sample": _sample, "attempt": _attempt, "measurements": _measurements,
               "change": _change, "end_trip": _end, "new_point": _new_point}[item["kind"]]
    answer = handler(resolved(item, trip), ctx, trip)
    if item.get("sent_at") and answer["status"] != "waiting":
        from senaite.pfas import field_pack
        off = sent_off(item["sent_at"], ctx.now(), field_pack.CLOCK_TOLERANCE_MIN)
        if off:
            trip.setdefault("clock", {})[item["item_id"]] = off
    if answer["status"] != "waiting":
        for key in ("failing", "still_to_come"):
            _drop_listed(trip, key, item["item_id"])
        if item["item_id"] not in (trip.get("items") or {}):
            if answer["status"] in ("refused", "conflict"):
                # a refusal is final, so what the sampler entered is kept with it: the lab sees
                # the item's time and data on the receipt panel, and nothing is lost on both sides
                _remember(trip, item, answer, saved_at=item["saved_at"], data=bounded_data(copy.deepcopy(item.get("data"))))
            else:
                _remember(trip, item, answer)
        ctx.save_trip(trip)
    return answer


FAILING_MAX = 50                    # items the trip keeps a failure note for
TO_COME_MAX = 200                   # items an ended trip may list as still on the phone
SELF_KINDS = ("start_trip", "end_trip")


def still_to_come_ids(trip):
    """Ids of the items an End trip left on the phone: they are taken after
    the trip has ended, until the lab receives it."""
    return set(e.get("item_id") for e in trip.get("still_to_come") or [] if isinstance(e, dict))


def _drop_listed(trip, key, item_id):
    """Take an item out of the trip's `failing` (a dict) or `still_to_come` (a list) note."""
    kept = trip.get(key)
    if isinstance(kept, dict):
        kept.pop(item_id, None)
    elif isinstance(kept, list):
        trip[key] = [e for e in kept if not (isinstance(e, dict) and e.get("item_id") == item_id)]


def note_failure(ctx, item, exc):
    """Keep what the lab needs to see of an item the server fails on: its
    kind, id, the error's class, how many times and when last, on the trip.
    Never the item's data or the error's text. Does nothing for a request
    that is not one of this sampler's own trips."""
    if not isinstance(item, dict) or not ctx.is_field_staff:
        return False
    trip_id, item_id, kind = item.get("trip_id"), item.get("item_id"), item.get("kind")
    for value in (trip_id, item_id):
        if not isinstance(value, six.string_types) or not value or len(value) > 64 or fc.text_problem(value, 64, label=u"x"):
            return False
    if kind not in fc.ITEM_KINDS:
        return False
    trip = ctx.load_trip(trip_id)
    if trip is None or trip.get("client_uid") != ctx.client_uid or (trip.get("trip") or {}).get("sampler") != ctx.user:
        return False
    failing = trip.setdefault("failing", {})
    if item_id not in failing and len(failing) >= FAILING_MAX:
        return False
    seq = item.get("seq")
    before = failing.get(item_id) or {}
    failing[item_id] = {"item_id": item_id, "kind": kind,
                        "seq": seq if isinstance(seq, int) and not isinstance(seq, bool) else None,
                        "error": type(exc).__name__[:60], "count": int(before.get("count") or 0) + 1,
                        "last": ctx.now()}
    ctx.save_trip(trip)
    return True


def _to_come(listed, trip):
    """The End trip's list of items left on the phone, rebuilt from what it
    is: id, kind and seq of each, bounded, and none that the lab already has."""
    out = []
    for e in listed if isinstance(listed, list) else []:
        if not isinstance(e, dict) or len(out) >= TO_COME_MAX:
            continue
        item_id, kind, seq = e.get("item_id"), e.get("kind"), e.get("seq")
        if (not isinstance(item_id, six.string_types) or not item_id or len(item_id) > 64
                or fc.text_problem(item_id, 64, label=u"x") or kind not in fc.ITEM_KINDS or kind in SELF_KINDS
                or item_id in (trip.get("items") or {})):
            continue
        out.append({"item_id": item_id, "kind": kind,
                    "seq": seq if isinstance(seq, int) and not isinstance(seq, bool) else None})
    return out


def _remember(trip, item, answer, **extra):
    """Keep the answer under the item's id (the id is the key, so the
    stored answer leaves it out); a resend gets it back unchanged."""
    kept = dict((k, v) for k, v in copy.deepcopy(answer).items() if k != "item_id")
    entry = {"kind": item["kind"], "seq": item["seq"], "answer": kept}
    entry.update(extra)
    trip.setdefault("items", {})[item["item_id"]] = entry


def _start(item, ctx):
    project = ctx.project((item["data"] or {}).get("project"))
    if project is None or project.get("client_uid") != ctx.client_uid:
        return _refused(item, NO_PROJECT)
    if project.get("status") != u"active":
        return _refused(item, NOT_ACTIVE)
    if not (project.get("plan") or {}).get("revision"):
        return _refused(item, NO_PLAN)
    reached, cap = ctx.cap_reached()
    if reached:
        return _refused(item, CAP % (cap, u"" if cap == 1 else u"s"))
    _utc, offset = _parse_iso(item["saved_at"])
    trip = ctx.issue_coc(project["uid"], {
        "trip_id": item["trip_id"], "device_id": item["device_id"], "sampler": ctx.user,
        "started_at": item["saved_at"],
        "started_offset_min": item.get("device_offset_min") if item.get("device_offset_min") is not None
        else offset,
        "ended_at": u"", "ended_offset_min": None,
        "plan_revision": (item["data"] or {}).get("plan_revision")})
    answer = _answer(item["item_id"], "done", result={"coc": trip["number"]})
    _remember(trip, item, answer)
    ctx.save_trip(trip)
    return answer


def _plan(ctx, trip):
    project = ctx.project(trip.get("project_uid")) or {}
    return project, (project.get("plan") or fc.plan_from(None))


def trip_points(trip):
    """{new_point item id: point uid} of the points this trip made."""
    out = {}
    for item_id, entry in (trip.get("items") or {}).items():
        answer = entry.get("answer") or {}
        if entry.get("kind") == "new_point" and answer.get("status") == "done":
            uid = (answer.get("result") or {}).get("point")
            if uid:
                out[item_id] = uid
    return out


def resolved(item, trip):
    """The item with each point it names by a new_point's item id named by
    the point's uid (a copy; the item is left as it came)."""
    made = trip_points(trip)
    data = item.get("data") or {}
    if not made or not (data.get("point") in made or any(s in made for s in data.get("qc_sources") or [])):
        return item
    out = copy.deepcopy(item)
    d = out["data"]
    if d.get("point") in made:
        d["point"] = made[d["point"]]
    if d.get("qc_sources"):
        d["qc_sources"] = [made.get(s, s) for s in d["qc_sources"]]
    return out


def _point_problem(ctx, trip, uid, plan):
    """(point, problem): the point a body names, refused unless it is this
    client's and in the trip's field plan or made on this trip."""
    point = ctx.point(uid) if uid else None
    if point is None or point.get("client_uid") != ctx.client_uid:
        return None, NO_POINT
    if uid not in (plan.get("points") or []) and uid not in trip_points(trip).values():
        return None, OUT_OF_PLAN.format(point.get("title") or uid)
    return point, u""


def area_problem(area_id, plan):
    """Why a sample's area is refused, or u"": none, or an active area of
    the trip's field plan."""
    if area_id in (None, u""):
        return u""
    for f in ((plan.get("areas") or {}).get("features") or []):
        props = (f or {}).get("properties") or {}
        if props.get("id") == area_id and props.get("active") is not False:
            return u""
    return BAD_AREA


def next_free_title(titles, proposed):
    """`proposed`, or when a point already has that name, the next free name
    counting on from its number (OWN-03 taken: OWN-04), so two phones that
    proposed one name offline make two points."""
    taken = set(t.strip().upper() for t in titles or [] if t)
    name = proposed.strip()
    if name.upper() not in taken:
        return name
    m = re.match(r"^(.*?)(\d+)$", name)
    stem, n, width = (m.group(1), int(m.group(2)), len(m.group(2))) if m else (name + u"-", 1, 2)
    while True:
        n += 1
        candidate = u"{0}{1:0{2}d}".format(stem, n, width)
        if candidate.upper() not in taken:
            return candidate


def _done_item(trip, item_id, kind):
    entry = (trip.get("items") or {}).get(item_id) if item_id else None
    if entry is None or entry.get("kind") != kind or (entry.get("answer") or {}).get("status") != "done":
        return None
    return entry


CODE_MAX = 20           # the longest code a profile without a list may be sent


def _codes_problem(ctx, data):
    """Why a code the phone sent is refused, or u"". It is text; a profile's
    word list for that field names the codes it may be, and where the profile
    has no list the code is a short plain code (no leading = + - or @, no
    markup): what reaches the EDD file is never a spreadsheet formula."""
    for key, list_name, words in CODE_LISTS:
        value = data.get(key)
        if value in (None, u""):
            continue
        if not isinstance(value, six.string_types):
            return BAD_CODE.format(u"that", words)
        codes = ctx.codes(list_name)
        if codes:
            if value not in codes:
                return BAD_CODE.format(value, words)
        elif fc.text_problem(value, CODE_MAX, label=words):
            return BAD_CODE.format(value[:CODE_MAX], words)
    return u""


def _sample(item, ctx, trip):
    data = item["data"]
    _project, plan = _plan(ctx, trip)
    point, why = _point_problem(ctx, trip, data.get("point"), plan)
    if why:
        return _refused(item, why)
    facts = point.get("facts") or fc.point_from(None)
    loc = data.get("location_id")
    if loc and loc not in [l["id"] for l in facts.get("locations") or [] if l.get("active")]:
        return _refused(item, NO_LOCATION.format(point.get("title")))
    kind = data.get("field_qc") or "normal"
    words = field_qc_words(kind)
    if words is None:
        return _refused(item, BAD_QC)
    parent_lab_id = u""
    if kind == "duplicate":
        if not data.get("field_qc_of_item"):
            return _refused(item, NO_PARENT)
        parent = _done_item(trip, data.get("field_qc_of_item"), "sample")
        if parent is None:
            return _refused(item, PARENT_UNKNOWN)
        parent_lab_id = parent["answer"]["result"].get("lab_id") or u""
    for src in data.get("qc_sources") or []:
        _p, why = _point_problem(ctx, trip, src, plan)
        if why:
            return _refused(item, why)
    why = _codes_problem(ctx, data) or area_problem(data.get("area"), plan)
    if why:
        return _refused(item, why)
    bottles = data.get("bottles")
    if bottles is not None and (isinstance(bottles, bool) or not isinstance(bottles, int) or bottles < 0):
        return _refused(item, BAD_BOTTLES)
    number = data.get("field_number")
    if number is not None:
        if not _FIELD_NUMBER.match(u"%s" % number):
            return _refused(item, BAD_FIELD_NUMBER)
        for other_id, other in (trip.get("items") or {}).items():
            if other.get("kind") == "sample" and \
                    ((other.get("answer") or {}).get("result") or {}).get("field_number") == number:
                return _answer(item["item_id"], "conflict", FIELD_NUMBER_USED.format(number),
                               {"with_item": other_id})
    method = None
    for a in plan.get("analyses") or []:
        if a.get("sample_type") == point.get("sample_type"):
            method = a.get("method")
            break
    if not method:
        return _refused(item, NO_ANALYSIS.format(point.get("sample_type_title") or u"this matrix",
                                                 point.get("title")))
    record = _record(item, ctx, trip, data, words != u"", point)
    sampled = sampled_text(item["saved_at"])
    row = {"client_sid": u"", "sampletype": point.get("sample_type"), "subtype": u"",
           "sampling_point": point["uid"], "sampled": sampled, "container": u"", "preservation": u"",
           "method": method, "homogenisation": u"", "composite": False, "units": u"",
           "description": u"", "field_qc": words, "field_qc_of": parent_lab_id,
           "compliance": False, "sample_uid": u""}
    if data.get("planned_uid"):
        answer = _claim(item, ctx, trip, data, record, row, sampled, take_sample=True)
        if answer is not None:
            return answer
        uid, lab_id = data["planned_uid"], ctx.planned(data["planned_uid"]).get("lab_id")
    else:
        uid, lab_id = ctx.create_sample(trip, row)
        ctx.set_record(uid, record)
    if uid not in trip.setdefault("samples", []):
        trip["samples"].append(uid)
    answer = _answer(item["item_id"], "done", result={"coc": trip["number"], "sample_uid": uid,
                                                       "lab_id": lab_id, "field_number": number})
    _remember(trip, item, answer, complete=data.get("complete") is not False)
    return answer


def merged_record(stored, record):
    """The record to write: what the item changed laid over what is stored,
    so a key beside the contract's (a planned sample's project, the field
    data EDD it is named in) is never lost by a later change."""
    out = dict(stored) if isinstance(stored, dict) else {}
    out.update(record)
    return out


def snapshot_of(point, location_id):
    """The point's facts as they stand when a sample is taken: its name, its
    water source and the sample location's code. The EDD reads these, so a
    later edit of the point never changes a sample already taken."""
    if not point:
        return None
    facts = point.get("facts") or {}
    loc = next((l for l in facts.get("locations") or [] if l.get("id") == location_id), {})
    return {"name": point.get("title") or u"", "water_source": facts.get("water_source") or u"",
            "sample_type": point.get("sample_type") or u"", "location_code": loc.get("code") or u"",
            "location_label": loc.get("label") or u""}


def snapshot_at_location(snapshot, point, location_id):
    """The snapshot with the sample location it now names: its code and
    label as the point holds them. Other facts stay as they were taken. The
    snapshot is returned as it was when there is none or the point is not
    known."""
    if not isinstance(snapshot, dict) or not point:
        return snapshot
    facts = point.get("facts") or {}
    loc = next((l for l in facts.get("locations") or [] if l.get("id") == location_id), {})
    return dict(snapshot, location_code=loc.get("code") or u"", location_label=loc.get("label") or u"")


def fix_distance(item, point):
    """Metres from the phone's fix to the point it names, or None when there
    is no fix or the point has no position. Kept on the record so the lab can
    see a sample taken far from where it says; never a reason to refuse one."""
    gps = item.get("gps") if isinstance(item.get("gps"), dict) else None
    if not gps or not point or not (fc.is_finite(gps.get("lat")) and fc.is_finite(gps.get("lon"))):
        return None
    lat, lon = point.get("lat"), point.get("lon")
    if not (fc.is_finite(lat) and fc.is_finite(lon)):
        return None
    return round(fc.distance_m(gps["lat"], gps["lon"], lat, lon), 1)


AREA_SLACK_M = 25                   # a fix this near an area's edge, beyond its accuracy, is still in it


def fix_outside_area(item, area_id, plan):
    """The name of the area a sample was taken for when the phone's fix lies
    outside it (beyond the fix's own accuracy and AREA_SLACK_M of its edge),
    else None. Kept on the record so the lab sees it; never a reason to
    refuse."""
    gps = item.get("gps") if isinstance(item.get("gps"), dict) else None
    if not area_id or not gps or not (fc.is_finite(gps.get("lat")) and fc.is_finite(gps.get("lon"))):
        return None
    for f in ((plan or {}).get("areas") or {}).get("features") or []:
        props = f.get("properties") or {}
        if props.get("id") != area_id:
            continue
        geom = f.get("geometry") or {}
        if fc.in_area(gps["lat"], gps["lon"], geom):
            return None
        slack = (gps.get("accuracy_m") if fc.is_finite(gps.get("accuracy_m")) else 0) + AREA_SLACK_M
        if fc.edge_distance_m(gps["lat"], gps["lon"], geom) <= slack:
            return None
        return props.get("name") or area_id
    return None


def _record(item, ctx, trip, data, is_qc, point=None):
    """The sample's field record (record.json), made from the item."""
    meta = trip.get("trip") or {}
    _utc, offset = _parse_iso(item["saved_at"])
    return {"version": fc.CONTRACT_VERSION, "trip_id": item["trip_id"], "item_id": item["item_id"],
            "device_id": item["device_id"], "plan_revision": meta.get("plan_revision"),
            "saved_at": item["saved_at"],
            "device_offset_min": item.get("device_offset_min") if item.get("device_offset_min") is not None
            else offset,
            "received_at": ctx.now(), "gps": item.get("gps"), "position": item.get("position"),
            "area": data.get("area") or None, "location_id": data.get("location_id"),
            "collection_method": data.get("collection_method") or u"",
            "treatment": data.get("treatment") or u"", "filtered": data.get("filtered") or u"",
            "field_qc": data.get("field_qc") or "normal", "qc_sources": list(data.get("qc_sources") or []),
            "sampled_by": ctx.user, "planned": bool(data.get("planned_uid")),
            "created_in_field": not data.get("planned_uid"), "field_number": data.get("field_number"),
            "bottles": data.get("bottles"), "note": data.get("note") or u"", "log": [],
            "point_snapshot": snapshot_of(point, data.get("location_id")),
            "fix_distance_m": fix_distance(item, point),
            "fix_outside_area": fix_outside_area(item, data.get("area"), _plan(ctx, trip)[1])}


def claim_problem(planned, client_uid, project_uid, point_uid, point_title_of):
    """(status, message) why a planned bottle cannot be claimed by this
    trip, or None. `planned` as ctx.planned gives it: {"uid", "client_uid",
    "project_uid", "point", "state", "coc", "lab_id"}."""
    if planned is None or planned.get("client_uid") != client_uid:
        return "refused", BOTTLE_OTHER_CLIENT
    if planned.get("project_uid") != project_uid:
        return "refused", BOTTLE_OTHER_PROJECT
    if point_uid and planned.get("point") != point_uid:
        return "refused", BOTTLE_OTHER_POINT.format(point_title_of(planned.get("point")))
    if planned.get("state") != "to_be_sampled":
        return "refused", BOTTLE_TAKEN
    if planned.get("coc"):
        return "conflict", BOTTLE_SAVED
    return None


def _claim(item, ctx, trip, data, record, row, sampled, take_sample):
    """Claim a planned bottle for this trip, or the answer refusing it."""
    planned = ctx.planned(data.get("planned_uid"))
    titles = lambda uid: (ctx.point(uid) or {}).get("title") or u"another point"  # noqa: E731
    problem = claim_problem(planned, ctx.client_uid, trip.get("project_uid"), data.get("point"), titles)
    if problem is not None:
        status, message = problem
        result = {}
        if status == "conflict":
            first = [k for k, v in (trip.get("items") or {}).items()
                     if ((v.get("answer") or {}).get("result") or {}).get("sample_uid") == planned["uid"]]
            result = {"with_item": first[0] if first else u""}
        return _answer(item["item_id"], status, message, result)
    ctx.claim(planned["uid"], trip, record, row, sampled, ctx.user, take_sample)
    return None


def _attempt(item, ctx, trip):
    data = item["data"]
    _project, plan = _plan(ctx, trip)
    point, why = _point_problem(ctx, trip, data.get("point"), plan)
    if why:
        return _refused(item, why)
    if data.get("reason") not in dict(fc.NO_SAMPLE_REASONS):
        return _refused(item, BAD_REASON)
    planned_uid = data.get("planned_uid") or None
    if planned_uid:
        record = _record(item, ctx, trip, dict(data, planned_uid=planned_uid), False, point)
        answer = _claim(item, ctx, trip, dict(data, planned_uid=planned_uid), record, None, u"",
                        take_sample=False)
        if answer is not None:
            return answer
        if planned_uid not in trip.setdefault("samples", []):
            trip["samples"].append(planned_uid)
    trip.setdefault("field_entries", {}).setdefault("attempts", []).append({
        "item_id": item["item_id"], "point": data["point"], "at": item["saved_at"],
        "position": item.get("position"), "reason": data["reason"], "note": data.get("note") or u"",
        "planned_sample_uid": planned_uid})
    return _answer(item["item_id"], "done")


def readings_problem(readings, plan):
    """Why these readings are refused, or u"": each parameter is one the
    plan measures, in the plan's unit, in a state the contract names
    (field_contract.READING_STATES, read at call time), and a read value is
    a number."""
    units = dict((m.get("parameter"), m.get("unit")) for m in plan.get("measurements") or [])
    if not isinstance(readings, list):
        return BAD_ITEM.format(u"readings")
    for r in readings:
        if not isinstance(r, dict):
            return BAD_ITEM.format(u"readings")
        p = r.get("parameter")
        if p not in units:
            return NOT_MEASURED_PARAMETER.format(p)
        if r.get("unit") != units[p]:
            return WRONG_UNIT.format(p, units[p], r.get("unit"))
        if r.get("state") not in fc.READING_STATES:
            return BAD_STATE.format(p)
        if r.get("state") == "read" and not _number(r.get("value")):
            return BAD_VALUE.format(p)
    return u""


def _clean_readings(readings, plan, lower_ranges):
    out = []
    for r in readings:
        clean = {"parameter": r["parameter"], "value": (u"%s" % r["value"]) if r["state"] == "read" else None,
                 "unit": r["unit"], "state": r["state"]}
        if r["state"] not in ("read", "not_measured") and lower_ranges.get(r["parameter"]):
            # below the meter's range: the plan's lower range is what the EDD reports
            clean["lower_range"] = lower_ranges[r["parameter"]]
        out.append(clean)
    return out


def _measurements(item, ctx, trip):
    data = item["data"]
    project, plan = _plan(ctx, trip)
    _point, why = _point_problem(ctx, trip, data.get("point"), plan)
    if why:
        return _refused(item, why)
    sample_uid = None
    if data.get("sample_item_id"):
        parent = _done_item(trip, data["sample_item_id"], "sample")
        if parent is None:
            return _refused(item, PARENT_UNKNOWN)
        sample_uid = parent["answer"]["result"].get("sample_uid")
    why = readings_problem(data.get("readings"), plan)
    if why:
        return _refused(item, why)
    trip.setdefault("field_entries", {}).setdefault("measurements", []).append({
        "item_id": item["item_id"], "point": data["point"], "at": item["saved_at"],
        "position": item.get("position"), "sample_uid": sample_uid,
        "readings": _clean_readings(data["readings"], plan, project.get("lower_ranges") or {})})
    return _answer(item["item_id"], "done")


def _change(item, ctx, trip):
    data = item["data"]
    target_id = data.get("target_item_id")
    target = (trip.get("items") or {}).get(target_id) if target_id else None
    if target is None or (target.get("answer") or {}).get("status") != "done" \
            or target.get("kind") not in CHANGEABLE:
        return _refused(item, NO_TARGET)
    fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
    for key in sorted(fields):
        if key not in CHANGEABLE[target["kind"]]:
            return _refused(item, NOT_CHANGEABLE.format(key))
    at, by = ctx.now(), ctx.user
    if target["kind"] == "sample":
        return _change_sample(item, ctx, trip, target, fields, at, by)
    _project, plan = _plan(ctx, trip)
    kind = "attempts" if target["kind"] == "attempt" else "measurements"
    entry = [e for e in (trip.get("field_entries") or {}).get(kind) or [] if e.get("item_id") == target_id]
    if not entry:
        return _refused(item, NO_TARGET)
    entry = entry[0]
    if "reason" in fields and fields["reason"] not in dict(fc.NO_SAMPLE_REASONS):
        return _refused(item, BAD_REASON)
    if "readings" in fields:
        why = readings_problem(fields["readings"], plan)
        if why:
            return _refused(item, why)
        project = ctx.project(trip.get("project_uid")) or {}
        fields = dict(fields, readings=_clean_readings(fields["readings"], plan,
                                                        project.get("lower_ranges") or {}))
    from senaite.pfas import coc_records as cr
    before = dict((k, entry.get(k)) for k in fields)
    cr.log_changes(trip, dict((u"%s %s" % (target_id, k), v) for k, v in before.items()),
                   dict((u"%s %s" % (target_id, k), v) for k, v in fields.items()), by, at)
    entry.update(copy.deepcopy(fields))
    return _answer(item["item_id"], "done")


def _change_sample(item, ctx, trip, target, fields, at, by):
    uid = target["answer"]["result"].get("sample_uid")
    record = ctx.record_of(uid)
    if record is None:
        return _refused(item, NO_TARGET)
    if "location_id" in fields and fields["location_id"]:
        point = ctx.point(ctx.sample_point_of(uid)) if hasattr(ctx, "sample_point_of") else None
        locs = [l["id"] for l in ((point or {}).get("facts") or {}).get("locations") or [] if l.get("active")]
        if point is not None and fields["location_id"] not in locs:
            return _refused(item, NO_LOCATION.format(point.get("title")))
    why = _codes_problem(ctx, fields)
    if why:
        return _refused(item, why)
    if "qc_sources" in fields:
        # the same check as a new sample's: the client's own points of the plan
        _project, plan = _plan(ctx, trip)
        if not isinstance(fields["qc_sources"], list):
            return _refused(item, BAD_ITEM.format(u"qc_sources"))
        for src in fields["qc_sources"]:
            _p, why = _point_problem(ctx, trip, src, plan)
            if why:
                return _refused(item, why)
    if "bottles" in fields:
        b = fields["bottles"]
        if b is not None and (isinstance(b, bool) or not isinstance(b, int) or b < 0):
            return _refused(item, BAD_BOTTLES)
    if fields.get("field_number") not in (None, u""):
        # the number a timed-out online create fell back to: the same rules as a new sample's
        number = fields["field_number"]
        if not _FIELD_NUMBER.match(u"%s" % number):
            return _refused(item, BAD_FIELD_NUMBER)
        for other_id, other in (trip.get("items") or {}).items():
            if other_id != item["data"].get("target_item_id") and other.get("kind") == "sample" and \
                    ((other.get("answer") or {}).get("result") or {}).get("field_number") == number:
                return _answer(item["item_id"], "conflict", FIELD_NUMBER_USED.format(number), {"with_item": other_id})
        target["answer"].setdefault("result", {})["field_number"] = number
    elif "field_number" in fields:
        fields = dict((k, v) for k, v in fields.items() if k != "field_number")
    if fields.get("complete") is True and not target.get("complete", True):
        target["complete"] = True
        record.setdefault("log", []).append({"at": at, "by": by, "what": "complete", "before": False,
                                             "after": True, "reason": u""})
    for key in sorted(k for k in fields if k != "complete"):
        before, after = record.get(key), fields[key]
        if before != after:
            # a change before receipt keeps the earlier value in the record's log
            record.setdefault("log", []).append({"at": at, "by": by, "what": key, "before": before,
                                                 "after": after, "reason": u""})
            record[key] = copy.deepcopy(after)
    if "location_id" in fields:
        point = ctx.point(ctx.sample_point_of(uid)) if hasattr(ctx, "sample_point_of") else None
        record["point_snapshot"] = snapshot_at_location(record.get("point_snapshot"), point, record.get("location_id"))
    ctx.set_record(uid, record)
    return _answer(item["item_id"], "done")


def _end(item, ctx, trip):
    listed = [i for i in item["data"].get("item_ids") or [] if i != item["item_id"]]
    missing = [i for i in listed if i not in (trip.get("items") or {})]
    if missing:
        n = len(missing)
        return _answer(item["item_id"], "waiting",
                       WAITING.format(n, u"" if n == 1 else u"s", u"has" if n == 1 else u"have"),
                       {"missing": n})
    left = _to_come(item["data"].get("still_to_come"), trip)
    if left:
        trip["still_to_come"] = left
    _utc, offset = _parse_iso(item["saved_at"])
    meta = trip.setdefault("trip", {})
    meta["ended_at"] = item["saved_at"]
    meta["ended_offset_min"] = item.get("device_offset_min") if item.get("device_offset_min") is not None \
        else offset
    by = ctx.lab_name(ctx.user)
    # the signed-in tap is the sampler's relinquish: who, when (the phone's
    # time of the tap) and where (the position at the tap, or none)
    trip.setdefault("transfers", []).append({
        "relinquished_by": by, "relinquished_at": item["saved_at"], "relinquished_where": _where(item),
        "received_by": u"", "received_at": u""})
    trip["status"] = u"submitted"
    trip.setdefault("log", []).append({"at": ctx.now(), "by": by, "what": u"submitted", "before": None,
                                       "after": u"%d sample%s" % (len(trip.get("samples") or []), u"" if len(trip.get("samples") or []) == 1 else u"s"),
                                       "reason": u""})
    return _answer(item["item_id"], "done", result={"coc": trip["number"], "coc_status": "submitted"})


def _number_in(value, low, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high


def _new_point(item, ctx, trip):
    """A point made at the phone's position: the client's own, needing
    registration, named with the next free name when the proposed one is
    taken; its matrix one the field plan analyses."""
    data = item["data"]
    _project, plan = _plan(ctx, trip)
    made = [i for i in (trip.get("items") or {}).values() if i.get("kind") == "new_point"]
    if len(made) >= NEW_POINT_MAX:
        return _refused(item, TOO_MANY_POINTS.format(NEW_POINT_MAX))
    title = (u"%s" % (data.get("proposed_title") or u"")).strip()
    if not title or fc.text_problem(title):
        return _refused(item, NO_TITLE)
    if data.get("sample_type") not in [a.get("sample_type") for a in plan.get("analyses") or []]:
        return _refused(item, NOT_A_MATRIX)
    if not (_number_in(data.get("lat"), -90, 90) and _number_in(data.get("lon"), -180, 180)):
        return _refused(item, NO_PLACE)
    source = data.get("water_source") or u""
    if source and source not in fc.WATER_SOURCES:
        return _refused(item, BAD_SOURCE)
    title = next_free_title(ctx.point_titles(), title)
    uid, problems = ctx.create_point(trip, {
        "uid": None, "title": title, "sample_type": data["sample_type"], "lat": data["lat"], "lon": data["lon"],
        "water_source": source, "collection_method": u"", "treatment": u"", "locations": []})
    if problems or not uid:
        return _refused(item, (problems or [NO_TITLE])[0])
    return _answer(item["item_id"], "done", result={"point": uid, "title": title})


# ── the request ───────────────────────────────────────────────────────────

def _header(request, name):
    getter = getattr(request, "getHeader", None)
    return (getter(name) if getter else None) or u""


def check_request(request):
    """(ok, status, message) for a field POST: a POST of application/json,
    the X-PFAS-Field header "1", and an Origin of this site. A POST with no
    Origin is refused: the page and its service worker always send one, so
    only a script elsewhere sends none."""
    from senaite.pfas.browser import perms
    if (request.get("REQUEST_METHOD") or u"").upper() != "POST":
        return False, 405, u"Send this with POST."
    ctype = (request.get("CONTENT_TYPE") or _header(request, "Content-Type") or u"").lower()
    if ctype.split(";")[0].strip() != "application/json":
        return False, 403, u"Send this as JSON."
    if _header(request, fc.SYNC_HEADER) != "1":
        return False, 403, u"This request did not come from the field page."
    if not _header(request, "Origin"):
        return False, 403, u"This request did not say where it came from."
    if perms.cross_site_post(request):
        return False, 403, u"This request was sent from another site."
    return True, 200, u""


class BodyTooLarge(ValueError):
    """A request body over the limit of its view."""


def read_body(request, limit=None):
    """The posted JSON, or raises ValueError (BodyTooLarge when it is over
    `limit` bytes). NaN and the infinities are not JSON here."""
    limit = limit or fc.BODY_MAX_PLAN
    try:
        declared = int(request.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        declared = 0
    if declared > limit:
        raise BodyTooLarge(u"too large")
    raw = request.get("BODY")
    if raw is None and hasattr(request, "get_body"):
        raw = request.get_body()
    if raw is not None and len(raw) > limit:
        raise BodyTooLarge(u"too large")
    return fc.loads(raw)


# ── the server around the rules (Plone) ──────────────────────────────────

class PloneContext(object):
    """ctx for handle() over the portal, for the signed-in contact `contact`."""

    def __init__(self, portal, request, contact, client, user):
        self.portal, self.request, self.contact, self.client = portal, request, contact, client
        self.user = user
        from bika.lims import api
        self.api = api
        self.contact_uid = api.get_uid(contact)
        self.client_uid = api.get_uid(client)
        self.is_field_staff = fc.read_roles(contact)["field_staff"]
        self._codes = None

    def now(self):
        return datetime.datetime.utcnow().replace(microsecond=0).isoformat() + u"Z"

    def load_trip(self, trip_id):
        from senaite.pfas import coc_records as cr
        number = fc.trip_number(self.portal, trip_id)
        return cr.load(self.portal, number) if number else None

    def save_trip(self, record):
        from senaite.pfas import coc_records as cr
        cr.save(self.portal, record)

    def issue_coc(self, project_uid, meta):
        from zope.annotation.interfaces import IAnnotations
        from senaite.pfas import coc_records as cr
        project = self.api.get_object_by_uid(project_uid)
        rec = cr.issue(self.portal, self.client_uid, self.api.get_title(self.client), cr.FIELD,
                       self.lab_name(self.user), self.now()[:19])
        rec.update({"project_uid": project_uid, "project": self.api.get_title(project),
                    "project_number": getattr(project, "project_code", u"") or u"",
                    "sampler": self.lab_name(self.user), "trip": meta, "returned": [], "items": {},
                    "field_entries": {"measurements": [], "attempts": []}})
        ann = IAnnotations(self.portal)
        index = fc._read(self.portal, fc.TRIPS_KEY) or {}
        index[meta["trip_id"]] = rec["number"]
        ann[fc.TRIPS_KEY] = json.dumps(index)
        return rec

    def cap_reached(self):
        from senaite.pfas import coc_limits
        return coc_limits.cap_for(self.portal, self.client_uid, self.now()[:19])

    def project(self, uid):
        from senaite.pfas import field_plan
        return field_plan.project_info(self.portal, uid)

    def point(self, uid):
        from senaite.pfas import field_plan
        return field_plan.point_info(uid)

    def sample_point_of(self, sample_uid):
        sample = self.api.get_object_by_uid(sample_uid, None)
        point = sample.getSamplePoint() if sample is not None else None
        return self.api.get_uid(point) if point is not None else None

    def create_sample(self, record, row):
        from senaite.pfas import coc_create
        uid = coc_create.create_sample(self.portal, self.request, record, row, self.contact_uid)
        return uid, self.api.get_object_by_uid(uid).getId()

    def set_record(self, sample_uid, record):
        from zope.annotation.interfaces import IAnnotations
        from senaite.pfas import annotation_store
        sample = self.api.get_object_by_uid(sample_uid)
        stored = annotation_store.read_json(sample, fc.RECORD_KEY, None)
        IAnnotations(sample)[fc.RECORD_KEY] = json.dumps(merged_record(stored, record))

    def record_of(self, sample_uid):
        sample = self.api.get_object_by_uid(sample_uid, None)
        return fc.read_record(sample) if sample is not None else None

    def lab_name(self, userid):
        if userid == self.user:
            return self.contact.getFullname() or userid
        return userid

    def codes(self, list_name):
        if self._codes is None:
            from senaite.pfas import field_plan
            self._codes = field_plan.value_words(self.portal, self.client)
        return set(self._codes.get(list_name) or {})

    def planned(self, uid):
        from senaite.pfas import field_planned
        return field_planned.planned_info(uid)

    def point_titles(self):
        from senaite.pfas import field_plan
        return [p["title"] for p in field_plan.client_points(self.client) if p is not None]

    def create_point(self, trip, point):
        from senaite.pfas import field_plan
        project = self.api.get_object_by_uid(trip.get("project_uid"), None)
        by, at = self.lab_name(self.user), self.now()[:16]
        uid, problems = field_plan.save_point(self.client, project, point, by, at, added_in_field=True)
        if uid and not problems:
            # offered on this project's later trips, marked for the QAPP manager to keep or remove
            field_plan.add_point_to_plan(project, uid, by, at)
        return uid, problems

    def claim(self, sample_uid, trip, record, row, sampled, userid, take_sample):
        from senaite.pfas import field_planned
        field_planned.claim(self.portal, sample_uid, trip, record, sampled, userid,
                            self.client_uid, take_sample, row)
