# -*- coding: utf-8 -*-
"""Field sample submission: the one contract its parts share.

Every storage key, view name, item kind, field QC kind, reason and seed
parameter of field submission is defined here, once. The server, the EDD,
the desktop Field plan and the phone page read these names; none of them
defines its own. The stored and sent shapes are pinned as fixtures under
tests/fixtures/field/ and checked with shape_problems.

    roles_from(raw), point_from(raw), plan_from(raw), record_from(raw)
        pure normalisers: an absent value reads as its default, every key
        present (record_from gives None when there is no record)
    read_roles(contact), read_point(sample_point), read_plan(project),
    read_record(sample), trip_number(portal, trip_id)
        the same over the objects' annotations, read without writing
    shape_problems(expected, actual, path)
        what differs between two JSON shapes, by key and kind, never value

Every annotation is JSON text written with json.dumps and read through
annotation_store.read_json. Pure: Plone is imported only by the readers,
lazily. Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy
import re

import six

CONTACT_KEY = "senaite.pfas.contact.field_roles"     # on a core Contact
POINT_KEY = "senaite.pfas.samplepoint.field"         # on a core SamplePoint
PLAN_KEY = "senaite.pfas.project.field_plan"         # on a PFASProject
RECORD_KEY = "senaite.pfas.field.record"             # on an AnalysisRequest
TRIPS_KEY = "senaite.pfas.field.trips"               # on the portal: {trip_id: coc_number}
PARAMS_KEY = "senaite.pfas.field.parameters"         # on the portal: the lab's field parameters
BASEMAPS_KEY = "senaite.pfas.field.basemaps"         # on the portal: the map's basemaps (field_basemaps)

ORIGIN_FIELD = u"field"                              # coc_records origin
SYNC_HEADER = "X-PFAS-Field"                         # value "1"; required on every POST below
CONTRACT_VERSION = 1                                 # "version" in the pack and in every item

ITEM_KINDS = ("start_trip", "sample", "attempt", "measurements", "change", "end_trip", "new_point")
ANSWER_STATUSES = ("done", "refused", "conflict", "waiting")
# phone kind -> the CoC's FieldQCType words ("" = an ordinary sample)
FIELD_QC_KINDS = (("normal", u""), ("duplicate", u"Field duplicate"),
                  ("field_blank", u"Field reagent blank"), ("trip_blank", u"Trip blank"),
                  ("equipment_blank", u"Equipment blank"), ("source_water_blank", u"Source water blank"))
POINT_QC_KINDS = ("field_blank", "trip_blank", "source_water_blank")   # saved under point QC
# how often a plan asks for a field QC sample: the words, and for "one per N
# samples" the N (custom takes its own). One table: the plan page, the kit's
# suggestions and the phone's prompts all read it.
FREQUENCY_WORDS = (("none", u"Not required"), ("per_day", u"One per sampling day"),
                   ("per_10", u"One per 10 samples"), ("per_20", u"One per 20 samples"),
                   ("per_trip", u"One per trip"), ("custom", u"One per chosen number of samples"))
FREQUENCIES = tuple(k for k, _w in FREQUENCY_WORDS)
FREQUENCY_STEPS = {"per_10": 10, "per_20": 20}
WATER_SOURCES = ("well", "surface")
POSITION_HOW = ("gps", "point", "pin")
READING_STATES = ("read", "not_measured", "below_range")
# where a sample point comes from: the regulator's layer, or the client's own
POINT_ORIGINS = ("regulator", "own")
# board 5, in its order; the format code of each is the profile's no_sample_reasons
NO_SAMPLE_REASONS = (("dry", u"Dry"), ("frozen", u"Frozen"), ("inaccessible", u"Inaccessible"),
                     ("discontinued", u"Discontinued"), ("insufficient", u"Not enough sample"),
                     ("broken_glass", u"Broken glassware"), ("free_product", u"Free product"),
                     ("instrument", u"Instrument fault"), ("other", u"Other"))
# the lab's field parameters before a manager edits them (PARAMS_KEY absent)
SEED_PARAMETERS = [
    {"id": "ph", "name": u"pH", "units": [u"pH units"], "kind": "reading", "active": True},
    {"id": "temperature", "name": u"Temperature", "units": [u"°C", u"°F"], "kind": "reading", "active": True},
    {"id": "conductance", "name": u"Specific conductance", "units": [u"µS/cm", u"mS/cm"], "kind": "reading", "active": True},
    {"id": "turbidity", "name": u"Turbidity", "units": [u"NTU", u"FNU"], "kind": "reading", "active": True},
    {"id": "dissolved_oxygen", "name": u"Dissolved oxygen", "units": [u"mg/L", u"% saturation"], "kind": "reading", "active": True},
    {"id": "water_level", "name": u"Water level", "units": [u"ft below measuring point"], "kind": "water_level", "active": True},
]
# the delivery profile's field sections, read through edd_store.section; a
# missing section reads as empty
PROFILE_SECTIONS = ("value_words", "source_matrix_map", "no_sample_reasons",
                    "field_parameters", "field_units")

# The new views: name -> the module and class that serve it, its Zope
# permission, the client wall's lists it is in (browser/perms.py) and the
# methods it answers. A signed-in sampler is a client, so the two public
# files the phone fetches are in CLIENT_VIEWS as well as ANON_VIEWS.
_CV, _CW, _AV = "CLIENT_VIEWS", "CLIENT_WRITE_VIEWS", "ANON_VIEWS"
VIEW_NAMES = {
    "pfas-client-project": {"module": "client_project", "cls": "ClientProjectView",
                            "permission": "zope2.View", "walls": (_CV,), "methods": ("GET",)},
    "pfas-field-plan-json": {"module": "field_api", "cls": "PlanJSON",
                             "permission": "zope2.View", "walls": (_CV, _CW), "methods": ("GET", "POST")},
    "pfas-field-point-json": {"module": "field_api", "cls": "PointJSON",
                              "permission": "zope2.View", "walls": (_CV, _CW), "methods": ("POST",)},
    "pfas-field-people-json": {"module": "field_api", "cls": "PeopleJSON",
                               "permission": "zope2.View", "walls": (_CV, _CW), "methods": ("GET", "POST")},
    "pfas-field-params-json": {"module": "field_api", "cls": "ParamsJSON",
                               "permission": "zope2.View", "walls": (), "methods": ("GET", "POST")},
    "pfas-sampling": {"module": "field_sampling", "cls": "SamplingPage",
                      "permission": "zope2.View", "walls": (_CV,), "methods": ("GET",)},
    "pfas-sampling-sw": {"module": "field_sampling", "cls": "ServiceWorker",
                         "permission": "zope2.Public", "walls": (_CV, _AV), "methods": ("GET",)},
    "pfas-sampling-manifest": {"module": "field_sampling", "cls": "Manifest",
                               "permission": "zope2.Public", "walls": (_CV, _AV), "methods": ("GET",)},
    "pfas-sampling-start": {"module": "field_api", "cls": "SamplingStart",
                            "permission": "zope2.View", "walls": (_CV,), "methods": ("GET",)},
    "pfas-sampling-pack": {"module": "field_api", "cls": "SamplingPack",
                           "permission": "zope2.View", "walls": (_CV,), "methods": ("GET",)},
    "pfas-sampling-sync": {"module": "field_api", "cls": "SamplingSync",
                           "permission": "zope2.View", "walls": (_CV, _CW), "methods": ("POST",)},
    # the lab's bottle-kit planning page and its labels (lab roles only)
    "pfas-field-kit": {"module": "field_kit", "cls": "FieldKitView",
                       "permission": "zope2.View", "walls": (), "methods": ("GET", "POST")},
    "pfas-field-kit-labels": {"module": "field_kit", "cls": "FieldKitLabelsView",
                              "permission": "zope2.View", "walls": (), "methods": ("GET",)},
    "pfas-field-map": {"module": "field_map", "cls": "FieldMapView",
                       "permission": "zope2.View", "walls": (_CV, _CW), "methods": ("GET", "POST")},
    # existing; WP-B extends it with the field CoC's receipt panel
    "pfas-coc-receive": {"module": "coc_receive", "cls": "PFASCoCReceiveView",
                         "permission": "zope2.View", "walls": (), "methods": ("GET", "POST")},
}
# the names this feature adds (pfas-coc-receive was there before it)
NEW_VIEW_NAMES = tuple(sorted(n for n in VIEW_NAMES if n != "pfas-coc-receive"))

# Keys a fixture shows but an actual object may leave out: a plan
# measurement's lower range, a reading's below-range flag and range, a
# sample item's "complete", the phone's time as it sends an item (sent_at),
# the project of a planned sample's record, a sample item's area (the map's
# area holding the position), the point's origin and feature id on a posted
# point, and the point's facts as they were when a sample was taken.
OPTIONAL = frozenset(("lower_range", "below_range", "project_uid", "complete", "sent_at", "origin",
                      "feature_id", "point_snapshot", "area", "fix_distance_m", "fix_outside_area"))

# Keys whose value may be null where the fixture shows an example value
# (shape_problems accepts null for them anywhere): a fix or position not
# taken, a location, parent, planned sample or field number not given, a
# reading not measured, a point or record a sample does not have.
NULLABLE = frozenset((
    "gps", "position", "area", "location_id", "field_qc_of_item", "planned_uid",
    "field_number", "sample_item_id", "value", "sample_uid", "planned_sample_uid",
    "last_project", "returned_reason", "n", "number_block", "basemap",
    "uid", "id", "lat", "lon", "point", "record", "site", "lab_sample_id", "plan_revision", "fix_distance_m", "fix_outside_area",
))


# ── client-written text ─────────────────────────────────────────────────

NAME_MAX = 100       # a point, a location, an area, the site
NOTE_MAX = 500       # a sampler's or a client's note
_MARKUP = re.compile(r"[<>]")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_FORMULA = re.compile(r"^[=+@\-]")


def text_problem(value, limit=NAME_MAX, multiline=False, label=u"This text"):
    """Why client-written text is refused, or u"". It is plain text that
    core's listings and the EDD file show as it is: no markup characters, no
    control characters (a note may break lines), a length cap, and, for a
    name, no first character a spreadsheet reads as a formula."""
    if not isinstance(value, six.string_types):
        return u"{0} must be text".format(label)
    probe = value.replace(u"\n", u"").replace(u"\r", u"") if multiline else value
    if _MARKUP.search(value):
        return u"{0} may not hold < or >".format(label)
    if _CONTROL.search(probe):
        return u"{0} may not hold control characters".format(label)
    if len(value) > limit:
        return u"{0} is longer than {1} characters".format(label, limit)
    if not multiline and _FORMULA.match(value.strip()):
        return u"{0} may not start with = + - or @".format(label)
    return u""


# ── limits and number checks shared by every field endpoint ───────────────

BODY_MAX_SYNC = 256 * 1024        # one sync item
BODY_MAX_PLAN = 2 * 1024 * 1024   # a plan, a point, the people, a map setting
AREAS_MAX = 200                   # areas in one plan
PLAN_VERTICES_MAX = 20000         # positions over every area of a plan
PLAN_POINTS_MAX = 500             # points one plan lists
FIX_TOLERANCE_M = 500             # a fix farther than this from its point is flagged to the lab
REFUSED_DATA_MAX = 16 * 1024      # a refused item's data kept on the trip
AREA_PROPERTIES = ("id", "name", "sample_type", "collection_method", "id_prefix", "point", "active")


def is_finite(value):
    """A real number that is neither NaN nor infinite (a bool is not one)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return value == value and value not in (float("inf"), float("-inf"))


def position_problem(lat, lon, label=u"The position"):
    """Why a latitude and longitude are refused, or u"": each is a finite
    number, latitude within 90 and longitude within 180 degrees. Neither is
    given as nothing (both may be None)."""
    if lat is None and lon is None:
        return u""
    if not (is_finite(lat) and is_finite(lon)):
        return u"{0} is not a pair of numbers".format(label)
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return u"{0} is outside latitude +-90 and longitude +-180".format(label)
    return u""


def no_constant(name):
    """json's parse_constant for a field request: NaN and the infinities are
    not JSON, and none may enter any field view."""
    raise ValueError(u"%s is not a number" % name)


def loads(raw):
    """The JSON of a field request body; ValueError for anything else,
    NaN and the infinities included."""
    import json
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    return json.loads(raw or u"", parse_constant=no_constant)


def scrub(value):
    """The value with every non-finite number replaced by None, so what is
    answered is JSON a browser reads whatever was stored."""
    if isinstance(value, float):
        return value if is_finite(value) else None
    if isinstance(value, dict):
        return dict((k, scrub(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    return value


def _rings(geometry):
    coords = geometry.get("coordinates") or []
    polygons = [coords] if geometry.get("type") == "Polygon" else coords
    return polygons


def _in_ring(lat, lon, ring):
    inside, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi, xj, yj = ring[i][0], ring[i][1], ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def in_area(lat, lon, geometry):
    """Whether a position lies inside a Polygon or MultiPolygon (its holes
    left out); GeoJSON order, [lon, lat]."""
    for poly in _rings(geometry):
        if poly and _in_ring(lat, lon, poly[0]) and not any(_in_ring(lat, lon, hole) for hole in poly[1:]):
            return True
    return False


def edge_distance_m(lat, lon, geometry):
    """Metres from a position to the nearest edge of an area (a local flat
    projection: near enough for a fix a few hundred metres from it)."""
    import math
    kx = 111320.0 * math.cos(math.radians(lat))
    best = float("inf")
    for poly in _rings(geometry):
        for ring in poly:
            for a, b in zip(ring, ring[1:]):
                ax, ay, bx, by = (a[0] - lon) * kx, (a[1] - lat) * 110540.0, (b[0] - lon) * kx, (b[1] - lat) * 110540.0
                dx, dy = bx - ax, by - ay
                t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
                best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def distance_m(lat1, lon1, lat2, lon2):
    """Metres between two positions (a sphere is near enough for a flag)."""
    import math
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(a)))


# ── pure normalisers ──────────────────────────────────────────────────────

def to_text(value):
    """Text from what an Archetypes getter gave: under Python 2 a Title or a
    full name is UTF-8 bytes, which would not join with a unicode string."""
    if value is None:
        return u""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value if isinstance(value, six.text_type) else six.text_type(value)


def _text(value):
    if value is None:
        return u""
    return value if isinstance(value, six.text_type) else six.text_type(value)


def _dict(raw):
    return raw if isinstance(raw, dict) else {}


def _list(value):
    return copy.deepcopy(value) if isinstance(value, list) else []


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _choice(value, allowed, default):
    return value if value in allowed else default


def roles_from(raw):
    """The contact's field flags: both false and an empty log when absent."""
    raw = _dict(raw)
    return {"field_staff": raw.get("field_staff") is True,
            "qapp_manager": raw.get("qapp_manager") is True,
            "log": _list(raw.get("log"))}


def _location(raw):
    raw = _dict(raw)
    return {"id": _text(raw.get("id")), "label": _text(raw.get("label")),
            "code": _text(raw.get("code")), "treatment": _text(raw.get("treatment")),
            "active": raw.get("active") is not False}


def _added(raw):
    """Who made a point at the phone and when, or None for a point made at
    the desk."""
    raw = _dict(raw)
    return {"by": _text(raw.get("by")), "at": _text(raw.get("at"))} if raw.get("by") else None


def point_from(raw):
    """A sample point's field facts. Absent, a point is the client's own and
    is not marked as needing registration: only a point the field plan made
    carries that mark."""
    raw = _dict(raw)
    return {"origin": _choice(raw.get("origin"), POINT_ORIGINS, "own"),
            "feature_id": _text(raw.get("feature_id")),
            "needs_registration": raw.get("needs_registration") is True,
            "water_source": _choice(raw.get("water_source"), WATER_SOURCES, u""),
            "locations": [_location(x) for x in (raw.get("locations") or []) if isinstance(x, dict)],
            "collection_method": _text(raw.get("collection_method")),
            "treatment": _text(raw.get("treatment")),
            "added_in_field": _added(raw.get("added_in_field"))}


def _empty_areas():
    return {"type": "FeatureCollection", "features": []}


def _measurement(raw):
    """A plan measurement; its lower range is kept only when set."""
    out = {"parameter": _text(raw.get("parameter")), "unit": _text(raw.get("unit"))}
    if raw.get("lower_range") not in (None, u""):
        out["lower_range"] = _text(raw.get("lower_range"))
    return out


def _polygon_ok(coords, depth):
    """A GeoJSON coordinate array of the given depth (3 for a Polygon's
    rings, 4 for a MultiPolygon's) of finite [lon, lat] pairs."""
    if depth == 1:
        return isinstance(coords, list) and len(coords) >= 2 and is_finite(coords[0]) and is_finite(coords[1])
    return isinstance(coords, list) and bool(coords) and all(_polygon_ok(c, depth - 1) for c in coords)


def _pair_rounded(coords, depth):
    if depth == 1:
        return [coords[0], coords[1]]
    return [_pair_rounded(c, depth - 1) for c in coords]


def clean_areas(raw):
    """The plan's areas rebuilt from what an area is: a FeatureCollection of
    Polygon and MultiPolygon features with the known properties only. Any
    other member, and a feature that is not a finite polygon, is dropped, so
    a stored plan never carries what the editor did not make; at most
    AREAS_MAX features."""
    out = {"type": "FeatureCollection", "features": []}
    if not isinstance(raw, dict) or raw.get("type") != "FeatureCollection":
        return out
    for f in (raw.get("features") if isinstance(raw.get("features"), list) else [])[:AREAS_MAX]:
        geom = f.get("geometry") if isinstance(f, dict) else None
        props = f.get("properties") if isinstance(f, dict) else None
        if not isinstance(geom, dict) or not isinstance(props, dict):
            continue
        depth = {"Polygon": 3, "MultiPolygon": 4}.get(geom.get("type"))
        if depth is None or not _polygon_ok(geom.get("coordinates"), depth):
            continue
        clean = {}
        for key in AREA_PROPERTIES:
            value = props.get(key)
            if key == "active":
                clean[key] = value is not False
            elif key == "point":
                clean[key] = value if isinstance(value, six.string_types) else None
            else:
                clean[key] = value if isinstance(value, six.string_types) else u""
        out["features"].append({"type": "Feature", "properties": clean,
                                "geometry": {"type": geom["type"], "coordinates": _pair_rounded(geom["coordinates"], depth)}})
    return out


def plan_from(raw):
    """A project's field plan with every key present; revision 0 when the
    plan was never saved."""
    raw = _dict(raw)
    defaults = _dict(raw.get("defaults"))
    areas = clean_areas(raw.get("areas"))
    field_qc = []
    for x in raw.get("field_qc") or []:
        if isinstance(x, dict):
            field_qc.append({"kind": _text(x.get("kind")),
                             "frequency": _choice(x.get("frequency"), FREQUENCIES, "none"),
                             "n": _num(x.get("n"))})
    return {"version": CONTRACT_VERSION,
            "revision": _num(raw.get("revision")) or 0,
            "updated_by": _text(raw.get("updated_by")),
            "updated_at": _text(raw.get("updated_at")),
            "site": _text(raw.get("site")),
            "points": [_text(x) for x in (raw.get("points") or []) if x],
            "defaults": {"collection_method": _text(defaults.get("collection_method")),
                         "filtered": _text(defaults.get("filtered"))},
            "analyses": [{"sample_type": _text(x.get("sample_type")), "method": _text(x.get("method"))}
                         for x in (raw.get("analyses") or []) if isinstance(x, dict)],
            "measurements": [_measurement(x) for x in (raw.get("measurements") or []) if isinstance(x, dict)],
            "field_qc": field_qc,
            "areas": areas}


# the record's keys and what each reads as when the stored record lacks it
_RECORD_DEFAULTS = (
    ("version", CONTRACT_VERSION), ("trip_id", u""), ("item_id", u""), ("device_id", u""),
    ("plan_revision", None), ("project_uid", u""), ("saved_at", u""), ("device_offset_min", None), ("received_at", u""),
    ("gps", None), ("position", None), ("area", None), ("location_id", None),
    ("collection_method", u""), ("treatment", u""), ("filtered", u""),
    ("field_qc", "normal"), ("qc_sources", []), ("sampled_by", u""), ("planned", False),
    ("created_in_field", False), ("field_number", None), ("bottles", None), ("note", u""),
    ("log", []), ("point_snapshot", None), ("fix_distance_m", None), ("fix_outside_area", None),
)


def record_from(raw):
    """A lab sample's field record with every key present, or None when the
    sample has none (it was not made or claimed in the field)."""
    if not isinstance(raw, dict) or not raw:
        return None
    out = {}
    for key, default in _RECORD_DEFAULTS:
        value = raw.get(key, default)
        out[key] = copy.deepcopy(value if value is not None or default is None else default)
    if out["field_qc"] not in dict(FIELD_QC_KINDS):
        out["field_qc"] = "normal"
    return out


# ── readers: the same over the objects, writing nothing ─────────────────

def _read(obj, key):
    from senaite.pfas import annotation_store
    return annotation_store.read_json(obj, key, None)


def read_roles(contact):
    return roles_from(_read(contact, CONTACT_KEY))


def read_point(sample_point):
    return point_from(_read(sample_point, POINT_KEY))


def read_plan(project):
    return plan_from(_read(project, PLAN_KEY))


def read_record(sample):
    return record_from(_read(sample, RECORD_KEY))


def trip_number(portal, trip_id):
    """The CoC number of a trip, or None when the trip is not known."""
    if not trip_id:
        return None
    index = _read(portal, TRIPS_KEY)
    return (index or {}).get(trip_id) if isinstance(index, dict) else None


# ── shapes ───────────────────────────────────────────────────────────────

_WILDCARD = re.compile(r"^<[^>]+>$")


def _kind(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "number"
    if isinstance(value, six.string_types):
        return "text"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, (list, tuple)):
        return "list"
    return type(value).__name__


def _where(path):
    return path or u"(top)"


def shape_problems(expected, actual, path=u""):
    """What differs between the shape of `expected` (a fixture) and `actual`:
    missing and unexpected keys, and values of another kind (dict, list,
    text, number, bool), recursively. A list's items are each compared with
    the fixture's first item; an empty fixture list takes any items. A
    fixture null takes any value; an actual null is accepted for a key in
    NULLABLE. A fixture dict whose one key is a placeholder such as
    "<item uuid>" is a map: every actual key's value is compared with it.
    Values are never compared."""
    problems = []
    if expected is None:
        return problems
    if actual is None:
        key = path.rsplit(u".", 1)[-1] if path else u""
        if key not in NULLABLE:
            problems.append(u"{0}: null, expected {1}".format(_where(path), _kind(expected)))
        return problems
    want, got = _kind(expected), _kind(actual)
    if want != got:
        problems.append(u"{0}: {1}, expected {2}".format(_where(path), got, want))
        return problems
    if want == "dict":
        keys = list(expected)
        if len(keys) == 1 and _WILDCARD.match(keys[0]):
            for k in sorted(actual):
                problems.extend(shape_problems(expected[keys[0]], actual[k],
                                               u"{0}.{1}".format(path, k) if path else k))
            return problems
        for k in sorted(expected):
            sub = u"{0}.{1}".format(path, k) if path else k
            if k not in actual:
                if k in OPTIONAL:
                    continue
                problems.append(u"{0}: missing {1}".format(_where(path), k))
            else:
                problems.extend(shape_problems(expected[k], actual[k], sub))
        for k in sorted(set(actual) - set(expected)):
            problems.append(u"{0}: unexpected {1}".format(_where(path), k))
    elif want == "list" and expected:
        for i, item in enumerate(actual):
            problems.extend(shape_problems(expected[0], item, u"{0}[{1}]".format(path, i)))
    return problems
