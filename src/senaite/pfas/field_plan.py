# -*- coding: utf-8 -*-
"""A project's field plan, the client's sample points and the lab's field
parameters.

    plan_problems(plan, choices) -> [words]       what blocks a plan save
    point_problems(point, choices) -> [words]     what blocks a point save
    merge_locations(stored, posted) -> (locations, problems)
        a location keeps its id for good; a new one gets the next id; one
        left out of the post is made inactive, never removed, so a field
        record that names it still finds it and no id is reused
    save_plan(project, plan, revision, by, at) -> (ok, new or current revision)
    save_point(client, project, point, by, at) -> (uid, problems)
    choices(portal, client) -> plan_get.json's choices (and the client's points)
    parameters(portal) / save_parameters(portal, params, by, at)
    project_info(portal, uid) / point_info(uid)   what the endpoints and
        the sync read of a project and a point

Each plan measurement may carry a lower range (`lower_range`, a positive
number kept as the text it was typed as): the meter's lower limit, which
a reading below range reports. The contract's plan_from keeps it when
set; lower_ranges reads {parameter: text} from the stored plan.

Pure helpers first; Plone is imported lazily. Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import contextlib
import json
import re

import six

from senaite.pfas import field_contract as fc

PLAN_STORE, POINT_STORE, PARAMS_STORE = u"field_plan", u"field_point", u"field_parameters"
PARAMETER_KINDS = ("reading", "water_level")
FREQUENCY_WORDS = fc.FREQUENCY_WORDS
# the profile's value-word lists the choices draw from
WORD_LISTS = (("collection_methods", "sample_collection_methods"), ("locations", "sample_locations"),
              ("treatments", "treatment_statuses"), ("filtered", "parameter_filtered"))

STALE = u"Someone saved this plan since you opened it."
NO_SOURCE = u"Set the water source of {0} (well or surface)"


# ── pure ──────────────────────────────────────────────────────────────────

def lower_range_text(value):
    """(text, problem): a lower range as stored, u"" when blank."""
    if value is None or (u"%s" % value).strip() == u"":
        return u"", u""
    text = (u"%s" % value).strip()
    try:
        number = float(text)
    except ValueError:
        return u"", u"is not a number"
    if number != number or number <= 0 or number in (float("inf"),):
        return u"", u"must be more than zero"
    return text, u""


def lower_ranges(raw_plan):
    """{parameter: lower range text} of a stored plan's measurements."""
    out = {}
    for m in (raw_plan or {}).get("measurements") or []:
        if isinstance(m, dict) and m.get("parameter"):
            text, problem = lower_range_text(m.get("lower_range"))
            if text and not problem:
                out[m["parameter"]] = text
    return out


def full_plan(raw_plan):
    """The plan as the contract reads it, each measurement with its lower
    range where one is set."""
    plan = fc.plan_from(raw_plan)
    ranges = lower_ranges(raw_plan)
    for m in plan["measurements"]:
        if m["parameter"] in ranges:
            m["lower_range"] = ranges[m["parameter"]]
    return plan


def _codes(choices, key):
    return set(x.get("code") for x in (choices or {}).get(key) or [])


AREA_PREFIX_MAX = 8        # capitals and digits before the dash
AREA_VERTICES_MAX = 2000   # points over every ring of one area
_AREA_PREFIX = re.compile(r"^[A-Z0-9]{1,%d}-$" % AREA_PREFIX_MAX)


def _is_coord(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value \
        and abs(value) != float("inf")


def _ring_problem(ring):
    """Why one linear ring is refused, or u""."""
    if not isinstance(ring, list) or len(ring) < 4:
        return u"has a ring with fewer than four positions"
    for pos in ring:
        if not isinstance(pos, list) or len(pos) < 2 or not (_is_coord(pos[0]) and _is_coord(pos[1])):
            return u"has a position that is not a pair of numbers"
        if not -180 <= pos[0] <= 180 or not -90 <= pos[1] <= 90:
            return u"has a position outside the longitude and latitude range"
    if ring[0][:2] != ring[-1][:2]:
        return u"has a ring that is not closed"
    return u""


def geometry_problem(geometry):
    """Why a geometry is not an area (a Polygon or MultiPolygon of closed
    rings, in range, not too large), or u""."""
    if not isinstance(geometry, dict) or geometry.get("type") not in ("Polygon", "MultiPolygon"):
        return u"is not a polygon"
    coords = geometry.get("coordinates")
    polygons = [coords] if geometry["type"] == "Polygon" else coords
    if not isinstance(polygons, list) or not polygons:
        return u"has no shape"
    count = 0
    for poly in polygons:
        if not isinstance(poly, list) or not poly:
            return u"has no shape"
        for ring in poly:
            why = _ring_problem(ring)
            if why:
                return why
            count += len(ring)
    if count > AREA_VERTICES_MAX:
        return u"has more than {0} positions".format(AREA_VERTICES_MAX)
    return u""


def area_problems(areas, choices=None, plan_points=None):
    """What is wrong with the plan's areas, in the page's words: a name, a
    sample type and a collection method the client's choices offer, the ID
    prefix (capitals and digits, at most AREA_PREFIX_MAX, then a dash; one
    prefix numbers one active area), the point in this plan, then the shapes
    and ids. The server owns these rules: the map page mirrors them
    (pfas-field-map.js areaProblems) and tests/fixtures/field/area_rules.json
    pins that the two give the same words. Without `choices` or
    `plan_points` the checks that need them are left to the caller."""
    out = []
    if areas is None:
        return out
    if not isinstance(areas, dict) or areas.get("type") != "FeatureCollection" \
            or not isinstance(areas.get("features"), list):
        return [u"Under Areas, the areas are not a collection of features"]
    if len(areas["features"]) > fc.AREAS_MAX:
        return [u"Under Areas, a plan holds at most {0} areas".format(fc.AREAS_MAX)]
    ids, prefixes, total = set(), {}, 0
    for f in areas["features"]:
        props = (f or {}).get("properties") if isinstance(f, dict) else None
        if not isinstance(props, dict):
            out.append(u"Under Areas, an area has no properties")
            continue
        raw_name = props.get("name")
        named = isinstance(raw_name, six.string_types) and raw_name.strip()
        name = raw_name.strip() if named else u"an area"
        if not named:
            out.append(u"Under Areas, give every area a name")
        else:
            why = fc.text_problem(raw_name, label=u"An area name")
            if why:
                out.append(u"Under Areas, {0}".format(why[:1].lower() + why[1:]))
        if choices is not None:
            types = [t.get("uid") for t in choices.get("sample_types") or []]
            if props.get("sample_type") and props["sample_type"] not in types:
                out.append(u"Under Areas, {0} has a sample type this client's EDD cannot report".format(name))
            if props.get("collection_method") and props["collection_method"] not in _codes(choices, "collection_methods"):
                out.append(u"Under Areas, {0} has a collection method that is not offered".format(name))
        prefix = props.get("id_prefix") or u""
        if prefix:
            if not _AREA_PREFIX.match(prefix):
                out.append(u"Under Areas, the ID prefix of {0} must be letters and digits, at most {1}, and a dash".format(
                    name, AREA_PREFIX_MAX))
            elif props.get("active") is not False:
                if prefix in prefixes:
                    out.append(u"Under Areas, {0} and {1} both number from {2}".format(name, prefixes[prefix], prefix))
                else:
                    prefixes[prefix] = name
        if plan_points is not None and props.get("point") and props["point"] not in plan_points:
            out.append(u"Under Areas, the sample point of {0} is not in this plan".format(name))
        aid = props.get("id")
        if not aid or aid in ids:
            out.append(u"Under Areas, {0} has no id of its own".format(name))
        ids.add(aid)
        why = geometry_problem(f.get("geometry"))
        if why:
            out.append(u"Under Areas, {0} {1}".format(name, why))
        else:
            total += _vertices(f["geometry"])
    if total > fc.PLAN_VERTICES_MAX:
        out.append(u"Under Areas, a plan holds at most {0} positions in all".format(fc.PLAN_VERTICES_MAX))
    return out


def _vertices(geometry):
    coords = geometry.get("coordinates") or []
    polygons = [coords] if geometry.get("type") == "Polygon" else coords
    return sum(len(ring) for poly in polygons for ring in poly)


def plan_problems(plan, choices):
    """What must be fixed before a plan is saved, in the page's words."""
    out = []
    plan = plan or {}
    choices = choices or {}
    points = set(p.get("uid") for p in choices.get("points") or [])
    if plan.get("site") not in (None, u""):
        why = fc.text_problem(plan.get("site"), label=u"The site")
        if why:
            out.append(why)
    if isinstance(plan.get("points"), list) and len(plan["points"]) > fc.PLAN_POINTS_MAX:
        out.append(u"Sample points: a plan lists at most {0} points".format(fc.PLAN_POINTS_MAX))
    for uid in plan.get("points") or []:
        if not isinstance(uid, six.string_types) or uid not in points:
            out.append(u"Sample points: one is not a point of this client")
            break
    defaults = plan.get("defaults") or {}
    for key, list_key, words in (("collection_method", "collection_methods", u"collection method"),
                                 ("filtered", "filtered", u"filtered")):
        codes = _codes(choices, list_key)
        if defaults.get(key) and codes and defaults[key] not in codes:
            out.append(u"Under Defaults, {0} is not a {1}".format(defaults[key], words))
    types = dict((t.get("uid"), t.get("title")) for t in choices.get("sample_types") or [])
    methods = dict((m.get("id"), m) for m in choices.get("methods") or [])
    seen = set()
    for a in plan.get("analyses") or []:
        st = a.get("sample_type")
        name = types.get(st) or st
        if st not in types:
            out.append(u"Under Analyses, {0} is not a matrix this client's EDD can report".format(st))
            continue
        if st in seen:
            out.append(u"Under Analyses, {0} is listed twice".format(name))
        seen.add(st)
        method = methods.get(a.get("method"))
        if method is None or st not in (method.get("sample_types") or []):
            out.append(u"Under Analyses, {0} does not analyse {1}".format(a.get("method"), name))
    params = dict((p.get("id"), p) for p in choices.get("parameters") or [])
    seen = set()
    for m in plan.get("measurements") or []:
        pid = m.get("parameter")
        param = params.get(pid)
        if param is None:
            out.append(u"Under Field measurements, {0} is not one of the lab's field parameters".format(pid))
            continue
        if pid in seen:
            out.append(u"Under Field measurements, {0} is listed twice".format(param.get("name")))
        seen.add(pid)
        if m.get("unit") not in (param.get("units") or []):
            out.append(u"Under Field measurements, {0} is measured in {1}".format(
                param.get("name"), u" or ".join(param.get("units") or [])))
        _text, problem = lower_range_text(m.get("lower_range"))
        if problem:
            out.append(u"Field measurements: the lower range of {0} {1}".format(param.get("name"), problem))
    out.extend(area_problems(plan.get("areas"), choices, plan.get("points") if isinstance(plan.get("points"), list) else []))
    kinds = dict((k.get("kind"), k.get("words")) for k in choices.get("field_qc_kinds") or [])
    seen = set()
    for q in plan.get("field_qc") or []:
        kind = q.get("kind")
        if kind not in kinds:
            out.append(u"Under Field QC, {0} is not offered".format(kind))
            continue
        if kind in seen:
            out.append(u"Under Field QC, {0} is listed twice".format(kinds[kind]))
        seen.add(kind)
        if q.get("frequency") not in fc.FREQUENCIES:
            out.append(u"Field QC: choose how often {0} is taken".format(kinds[kind]))
        elif q.get("frequency") == "custom":
            n = q.get("n")
            if isinstance(n, bool) or not isinstance(n, int) or n < 1:
                out.append(u"Field QC: say after how many samples {0} is taken".format(kinds[kind]))
    return out


def point_problems(point, choices):
    """What must be fixed before a sample point is saved."""
    out = []
    point = point or {}
    raw_title = point.get("title")
    title = raw_title.strip() if isinstance(raw_title, six.string_types) else u""
    if not title:
        out.append(u"Give the sample point a name")
    else:
        why = fc.text_problem(title, label=u"The sample point name")
        if why:
            out.append(why)
    types = dict((t.get("uid"), t) for t in (choices or {}).get("sample_types") or [])
    st = types.get(point.get("sample_type"))
    if st is None:
        out.append(u"Choose the matrix of {0}".format(title or u"the point"))
    elif st.get("needs_source") and point.get("water_source") not in fc.WATER_SOURCES:
        out.append(NO_SOURCE.format(title or u"the point"))
    if point.get("water_source") not in (None, u"") + fc.WATER_SOURCES:
        out.append(NO_SOURCE.format(title or u"the point"))
    for key, list_key, words in (("collection_method", "collection_methods", u"collection method"),
                                 ("treatment", "treatments", u"treatment")):
        codes = _codes(choices, list_key)
        if point.get(key) and codes and point[key] not in codes:
            out.append(u"For {0}, {1} is not a {2}".format(title, point[key], words))
    loc_codes, treat_codes = _codes(choices, "locations"), _codes(choices, "treatments")
    for loc in point.get("locations") or []:
        raw_label = loc.get("label")
        label = raw_label.strip() if isinstance(raw_label, six.string_types) else u""
        if not label:
            out.append(u"{0}: give each sample location a name".format(title))
        else:
            why = fc.text_problem(label, label=u"{0}: a sample location name".format(title))
            if why:
                out.append(why)
        if loc.get("code") and loc_codes and loc["code"] not in loc_codes:
            out.append(u"For {0}, {1} is not a sample location".format(title, loc["code"]))
        if loc.get("treatment") and treat_codes and loc["treatment"] not in treat_codes:
            out.append(u"For {0}, {1} is not a treatment".format(title, loc["treatment"]))
    why = fc.position_problem(point.get("lat"), point.get("lon"), u"{0}: the position".format(title))
    if why:
        out.append(why)
    elif (point.get("lat") is None) != (point.get("lon") is None):
        out.append(u"{0}: give both latitude and longitude".format(title))
    return out


def merge_locations(stored, posted):
    """(locations, problems). Ids are issued as l1, l2, ... and never
    reused; a stored location left out of the post is made inactive."""
    stored = [dict(l) for l in stored or []]
    by_id = dict((l["id"], l) for l in stored)
    numbers = [int(i[1:]) for i in by_id if i.startswith("l") and i[1:].isdigit()]
    nxt = max(numbers) + 1 if numbers else 1
    out, seen, problems = [], set(), []
    for loc in posted or []:
        label = loc.get("label")
        clean = {"label": label.strip() if isinstance(label, six.string_types) else u"", "code": loc.get("code") or u"",
                 "treatment": loc.get("treatment") or u"", "active": loc.get("active") is not False}
        lid = loc.get("id")
        if lid:
            if lid not in by_id or lid in seen:
                problems.append(u"A sample location was changed elsewhere: reload the plan")
                continue
            clean["id"] = lid
        else:
            clean["id"], nxt = u"l%d" % nxt, nxt + 1
        seen.add(clean["id"])
        out.append(clean)
    for loc in stored:
        if loc["id"] not in seen:
            out.append(dict(loc, active=False))
    return out, problems


def stamped(plan, revision, by, at):
    """The plan to store: the contract's shape, each measurement's lower
    range kept, the revision counted up and who and when."""
    out = fc.plan_from(plan)
    for m, raw in zip(out["measurements"],
                      [x for x in (plan or {}).get("measurements") or [] if isinstance(x, dict)]):
        text, _problem = lower_range_text(raw.get("lower_range"))
        if text:
            m["lower_range"] = text
    out.update(revision=revision, updated_by=by, updated_at=at)
    return out


def parameter_problems(params, current):
    """What blocks saving the lab's field parameters; a parameter is made
    inactive, never removed (a plan or a reading may name it)."""
    out = []
    if not isinstance(params, list):
        return [u"The parameters cannot be read"]
    ids = []
    for p in params:
        if not isinstance(p, dict):
            return [u"The parameters cannot be read"]
        name = (p.get("name") or u"").strip() or p.get("id") or u"A parameter"
        pid = p.get("id") or u""
        if not pid or not all(c.isalnum() or c == "_" for c in pid):
            out.append(u"{0}: give it a short id of letters, digits and _".format(name))
        if pid in ids:
            out.append(u"{0}: the id is used twice".format(name))
        ids.append(pid)
        if not (p.get("name") or u"").strip():
            out.append(u"{0}: give it a name".format(pid))
        units = p.get("units")
        if not isinstance(units, list) or not [u for u in units if (u"%s" % u).strip()]:
            out.append(u"{0}: give at least one unit".format(name))
        if p.get("kind") not in PARAMETER_KINDS:
            out.append(u"{0}: choose reading or water level".format(name))
        if not isinstance(p.get("active"), bool):
            out.append(u"{0}: say whether it is offered".format(name))
    for p in current or []:
        if p.get("id") not in ids:
            out.append(u"{0}: make it inactive instead of removing it".format(p.get("name")))
    return out


def frequencies():
    return [{"id": k, "words": w, "needs_n": k == "custom"} for k, w in FREQUENCY_WORDS]


def field_qc_kinds():
    """The field QC kinds a plan and the phone offer: only kinds whose CoC
    words are field QC types of the CoC (read at call time)."""
    from senaite.pfas import coc_records as cr
    return [{"kind": k, "words": w} for k, w in fc.FIELD_QC_KINDS if w and w in cr.FIELD_QC_TYPES]


def words_list(value_words, list_name, order=None):
    """[{"code", "words"}] of one profile list in the profile's order (its
    value list); with none, by code: a dict has no order of its own under
    Python 2.7, and a phone's choices must not shuffle between loads."""
    words = (value_words or {}).get(list_name) or {}
    if not isinstance(words, dict):
        return []
    codes = [c for c in (order or []) if c in words] + sorted(c for c in words if c not in (order or []))
    return [{"code": k, "words": words[k]} for k in codes]


def history_rows(entries):
    """A plan's Configuration History entries as plan_get.json's history."""
    from senaite.pfas import config_history
    out = []
    for e in entries or []:
        what = sorted(set((c.get("path") or [u""])[0] for c in e.get("changes") or []))
        out.append({"at": config_history.shown_at(e.get("at") or u"")[:16], "by": e.get("who") or u"",
                    "what": u", ".join(w for w in what if w not in ("revision", "updated_by", "updated_at"))})
    return out


def _coord(value, limit=180):
    """A stored coordinate as a number, or None when none is stored or the
    stored text is not a real position (NaN, infinity, out of range): such a
    point is shown without one, and flagged (position_bad)."""
    try:
        number = float(value) if value not in (None, u"", "") else None
    except (TypeError, ValueError):
        return None
    return number if number is not None and fc.is_finite(number) and abs(number) <= limit else None


# ── Plone ─────────────────────────────────────────────────────────────────

@contextlib.contextmanager
def elevated(portal, userid):
    """Run the body unrestricted under `userid`, then put the caller's
    security manager back, error or not. Only for writes whose every rule
    the caller has checked first."""
    from AccessControl.SecurityManagement import getSecurityManager, newSecurityManager, setSecurityManager
    from AccessControl.User import UnrestrictedUser

    class NamedUser(UnrestrictedUser):
        """An unrestricted user that answers its name as its id: core's
        review history records the actor by getId, which a special user
        answers None to."""

        def getId(self):
            return self.getUserName()

    saved = getSecurityManager()
    newSecurityManager(None, NamedUser(userid, "", ["Manager"], []).__of__(portal.acl_users))
    try:
        yield
    finally:
        setSecurityManager(saved)


def _client_of(obj):
    """The core Client an object is inside, or None."""
    from Acquisition import aq_inner, aq_parent
    node = aq_inner(obj)
    while node is not None:
        if getattr(node, "portal_type", None) == "Client":
            return node
        node = aq_parent(node)
    return None


def _project(portal, uid):
    from bika.lims import api
    if not uid:
        return None
    obj = api.get_object_by_uid(uid, None)
    if obj is None:
        folder = portal.get("pfas_projects") if portal is not None else None
        obj = folder.get(uid) if folder is not None else None
    return obj if getattr(obj, "portal_type", None) == "PFASProject" else None


def project_info(portal, uid):
    """{"uid", "title", "code", "client_uid", "status", "qapp_document_id",
    "qapp_title", "start_date", "end_date", "plan", "lower_ranges", "obj"}
    of a project, or None."""
    from senaite.pfas import annotation_store
    obj = _project(portal, uid)
    if obj is None:
        return None
    raw = annotation_store.read_json(obj, fc.PLAN_KEY, None)
    doc = getattr(obj, "qapp_document_id", None) or u""
    title = u""
    if doc:
        try:
            from senaite.pfas.browser.projects import _list_qapp_docs
            title = next((d["title"] for d in _list_qapp_docs(portal) if d["sop_id"] == doc), u"")
        except Exception:                                   # noqa: BLE001
            title = u""
    return {"uid": obj.UID(), "title": obj.title or u"", "code": getattr(obj, "project_code", u"") or u"",
            "client_uid": getattr(obj, "client_uid", u"") or u"",
            "status": getattr(obj, "status", None) or u"active", "qapp_document_id": doc,
            "qapp_title": title,
            "start_date": obj.start_date.isoformat() if getattr(obj, "start_date", None) else u"",
            "end_date": obj.end_date.isoformat() if getattr(obj, "end_date", None) else u"",
            "plan": full_plan(raw), "lower_ranges": lower_ranges(raw), "obj": obj}


def _bad_position(location):
    """True when a position is stored that cannot be used."""
    lat, lon = location.get("latitude"), location.get("longitude")
    given = [v for v in (lat, lon) if v not in (None, u"", "")]
    return bool(given) and (_coord(lat, 90) is None or _coord(lon) is None)


def point_info(uid):
    """{"uid", "title", "client_uid", "lat", "lon", "sample_type",
    "sample_type_title", "facts", "obj"} of a sample point, or None."""
    from bika.lims import api
    obj = api.get_object_by_uid(uid, None) if uid else None
    if obj is None or getattr(obj, "portal_type", None) != "SamplePoint":
        return None
    client = _client_of(obj)
    location = obj.getLocation() or {}
    types = obj.getSampleTypes() or []
    st = types[0] if types else None
    return {"uid": api.get_uid(obj), "title": api.get_title(obj),
            "client_uid": api.get_uid(client) if client is not None else u"",
            "lat": _coord(location.get("latitude"), 90), "lon": _coord(location.get("longitude")),
            "position_bad": _bad_position(location),
            "sample_type": api.get_uid(st) if st is not None else u"",
            "sample_type_title": api.get_title(st) if st is not None else u"",
            "facts": fc.read_point(obj), "obj": obj}


def client_points(client):
    """The client's own sample points, from the client's folder: never a
    catalog search, so another client's point is never among them."""
    from bika.lims import api
    # every child read and filtered by type: objectValues filters by
    # meta_type, which a Dexterity sample point does not answer to
    return [point_info(api.get_uid(p)) for p in client.objectValues()
            if getattr(p, "portal_type", None) == "SamplePoint"]


def point_view(info, plan):
    """One point as plan_get.json lists it."""
    return {"uid": info["uid"], "title": info["title"], "in_plan": info["uid"] in (plan.get("points") or []),
            "lat": info["lat"], "lon": info["lon"], "sample_type": info["sample_type"],
            "facts": info["facts"], "position_bad": bool(info.get("position_bad"))}


def edd_profile(portal, client):
    from senaite.pfas import edd_store
    _pid, profile = edd_store.get_edd_profile_for_client(portal, edd_store.get_client_settings(client))
    return profile


def value_words(portal, client):
    """{list name: {code: words}} of the client's EDD profile."""
    from senaite.pfas import edd_store
    return edd_store.section(edd_profile(portal, client), "value_words") or {}


def value_lists(portal, client):
    """{list name: [codes in order]} of the client's EDD profile."""
    from senaite.pfas import edd_store
    return edd_store.section(edd_profile(portal, client), "value_lists") or {}


def sample_type_choices(portal, profile):
    """[{"uid", "title", "needs_source"}]: the active sample types an EDD
    profile offers (its matrix maps), each saying whether a point of it
    must name its water source."""
    from bika.lims import api
    from senaite.pfas import edd_store
    matrix = edd_store.section(profile, "matrix_map") or {}
    source = edd_store.section(profile, "source_matrix_map") or {}
    types = []
    for b in api.search({"portal_type": "SampleType", "is_active": True, "sort_on": "sortable_title"},
                        "senaite_catalog_setup"):
        title = api.get_title(b)
        if title in matrix or title in source:
            types.append({"uid": api.get_uid(b), "title": title, "needs_source": title in source})
    return types


def choices(portal, client):
    """plan_get.json's choices, plus "points" (the client's own points)."""
    from senaite.pfas import edd_store
    from senaite.pfas.analysis_profiles import generated
    from senaite.pfas.method_profile_store import get_profile, list_method_ids
    profile = edd_profile(portal, client)
    types = sample_type_choices(portal, profile)
    offered = set(t["uid"] for t in types)
    methods = []
    for mid in list_method_ids(portal):
        sts = sorted(st for st in generated(portal, mid) if st in offered)
        if sts:
            methods.append({"id": mid, "title": get_profile(portal, mid).get("display_name") or mid,
                            "sample_types": sts})
    words = edd_store.section(profile, "value_words") or {}
    out = {"sample_types": types, "methods": methods,
           "parameters": [dict((k, p[k]) for k in ("id", "name", "units", "kind"))
                          for p in parameters(portal) if p.get("active")],
           "field_qc_kinds": field_qc_kinds(), "frequencies": frequencies(),
           "points": [p for p in client_points(client) if p is not None]}
    for key, list_name in WORD_LISTS:
        out[key] = words_list(words, list_name, (edd_store.section(profile, "value_lists") or {}).get(list_name))
    return out


def save_plan(project, plan, revision, by, at):
    """(ok, revision): saved under the next revision when `revision` is the
    one stored, else (False, the stored revision) and nothing is written."""
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import annotation_store, config_history
    raw = annotation_store.read_json(project, fc.PLAN_KEY, None)
    current = fc.plan_from(raw)["revision"]
    if revision != current:
        return False, current
    config_history.track(None, PLAN_STORE, project.UID(),
                         lambda: annotation_store.read_json(project, fc.PLAN_KEY, None),
                         label=u"Field plan: %s" % (project.title or project.getId()))
    IAnnotations(project)[fc.PLAN_KEY] = json.dumps(stamped(plan, current + 1, by, at))
    return True, current + 1


LOCKED = (u"{0} is registered with the regulator, so its name, matrix, position and water source cannot be "
          u"changed here. Add a new point of your own instead.")


def listed_point(point, is_new):
    """The regulator's list entry a NEW point is saved as, or None. The
    server decides, never the poster: the name must be one the layer lists
    exactly, the point must lie within field_layer.MATCH_M of the listed
    position (a name alone proves nothing), and a posted feature id, when
    given, must be that entry's. An existing point never becomes the
    regulator's by a save."""
    from senaite.pfas import field_layer
    if not is_new or not isinstance(point.get("title"), six.string_types):
        return None
    lat, lon = point.get("lat"), point.get("lon")
    if lat is None or lon is None:
        return None
    hit = field_layer.listed(point["title"].strip())
    if hit is None:
        return None
    if point.get("feature_id") and point["feature_id"] != hit["feature_id"]:
        return None
    if field_layer._distance_m(lat, lon, hit["lat"], hit["lon"]) > field_layer.MATCH_M:
        return None
    return hit


def locked_problems(info, facts, point):
    """The reasons a client may not make this edit of a registered point
    (one the regulator knows, or the lab has marked registered): its name,
    matrix, position and, once set, its water source are the regulator's
    facts. [] for a point still needing registration."""
    if info is None or facts.get("needs_registration"):
        return []
    title = info["title"]
    changed = (point.get("title") or u"").strip() != (title or u"").strip() \
        or point.get("sample_type") != info["sample_type"] \
        or (facts.get("water_source") and point.get("water_source") != facts["water_source"])
    for key in ("lat", "lon"):
        stored, posted = info.get(key), point.get(key)
        if stored is not None and (not fc.is_finite(posted) or abs(posted - stored) > 1e-9):
            changed = True
    return [LOCKED.format(title)] if changed else []


def save_point(client, project, point, by, at, added_in_field=False):
    """(uid, problems): the point saved in the client's own folder. A new
    one is the client's own and needs registration, unless the regulator's
    list names it at that place (listed_point); its location ids are issued
    here. A registered point's name, matrix, position and water source are
    refused a change (locked_problems)."""
    from bika.lims import api
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import config_history
    portal = api.get_portal()
    problems = point_problems(point, choices(portal, client))
    obj = info = None
    if point.get("uid"):
        info = point_info(point["uid"])
        if info is None or info["client_uid"] != api.get_uid(client):
            return None, [u"This sample point is not one of this client's"]
        obj = info["obj"]
    facts = fc.read_point(obj) if obj is not None else fc.point_from({"origin": "own",
                                                                       "needs_registration": True})
    if not problems:
        problems.extend(locked_problems(info, facts, point))
    locations, more = merge_locations(facts["locations"], point.get("locations"))
    problems.extend(more)
    if problems:
        return None, problems
    if added_in_field and obj is None:
        facts["added_in_field"] = {"by": by, "at": (at or u"")[:10]}
    # a point made at the phone is the client's own until the lab marks it
    # registered or a refresh of the regulator's list matches it by name and place
    listed = listed_point(point, obj is None and not added_in_field)
    if listed is not None:
        facts.update(origin=u"regulator", feature_id=listed["feature_id"], needs_registration=False)
    # every rule is checked above: the point is written as the client's own
    with elevated(portal, api.get_current_user().getId()):
        if obj is None:
            obj = api.create(client, "SamplePoint", title=point["title"].strip())
        else:
            obj.setTitle(point["title"].strip())
        obj.setSampleTypes([point["sample_type"]])
        if point.get("lat") is not None and point.get("lon") is not None:
            obj.setLocation({"latitude": point["lat"], "longitude": point["lon"]})
        facts.update(water_source=point.get("water_source") or u"",
                     collection_method=point.get("collection_method") or u"",
                     treatment=point.get("treatment") or u"", locations=locations)
        config_history.track(None, POINT_STORE, obj.UID(), lambda: fc.read_point(obj),
                             label=u"Sample point: %s" % point["title"].strip())
        IAnnotations(obj)[fc.POINT_KEY] = json.dumps(facts)
        obj.reindexObject()
    return api.get_uid(obj), []


def add_point_to_plan(project, point_uid, by, at):
    """(ok): the point offered on this project's later trips. The plan is
    saved as the next revision under the sampler's name, so the QAPP manager
    sees the change in the plan's history and may take the point out again."""
    from senaite.pfas import annotation_store
    raw = fc.plan_from(annotation_store.read_json(project, fc.PLAN_KEY, None))
    if point_uid in raw["points"]:
        return True
    plan = dict(raw, points=raw["points"] + [point_uid])
    ok, _revision = save_plan(project, plan, raw["revision"], by, at)
    return ok


def mark_registered(point_uid, by, at):
    """(problems): the lab's statement that the regulator knows this point.
    It clears needs_registration, records who and when in the point's
    history, and changes nothing else."""
    from bika.lims import api
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import config_history
    info = point_info(point_uid)
    if info is None:
        return [u"This sample point was not found"]
    obj = info["obj"]
    facts = fc.read_point(obj)
    if not facts["needs_registration"]:
        return []
    # the caller is a lab manager, who may write the point as themselves
    config_history.track(None, POINT_STORE, obj.UID(), lambda: fc.read_point(obj),
                         label=u"Sample point marked registered: %s" % info["title"])
    facts["needs_registration"] = False
    IAnnotations(obj)[fc.POINT_KEY] = json.dumps(facts)
    obj.reindexObject()
    return []


def parameters(portal):
    """The lab's field parameters: the seed until a manager saves them."""
    from senaite.pfas import annotation_store
    import copy
    stored = annotation_store.read_json(portal, fc.PARAMS_KEY, None)
    if isinstance(stored, dict) and isinstance(stored.get("parameters"), list):
        return stored["parameters"]
    return copy.deepcopy(fc.SEED_PARAMETERS)


def save_parameters(portal, params, by, at):
    """[problems]; saved and tracked when there are none."""
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import config_history
    problems = parameter_problems(params, parameters(portal))
    if problems:
        return problems
    clean = [{"id": p["id"], "name": p["name"].strip(),
              "units": [(u"%s" % u).strip() for u in p["units"] if (u"%s" % u).strip()],
              "kind": p["kind"], "active": p["active"]} for p in params]
    config_history.track(portal, PARAMS_STORE, u"lab", lambda: parameters(portal),
                         label=u"Field parameters")
    IAnnotations(portal)[fc.PARAMS_KEY] = json.dumps({"parameters": clean})
    return []
