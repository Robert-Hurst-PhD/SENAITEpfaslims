# -*- coding: utf-8 -*-
"""What the field record gives the EDD: the facts of one lab sample, the
field entries of one trip, and what the EDD still lacks for a sample.

    facts_for(ar)                       -> tests/fixtures/field/sample_facts.json
    trip_facts(portal, coc_number)      -> tests/fixtures/field/trip_facts.json
    missing(facts, matrix_title, profile) -> [words]

The signatures are the field submission contract. Python 2.7 and 3; Plone
is imported lazily.
"""
from __future__ import absolute_import, unicode_literals

import six


def point_facts(sample_point):
    """The EDD's facts of a sample point (PointFacts): its name, whether it
    still needs registering, its water source and how many collection
    locations it has. None for no point. A point with no field annotation
    reads as the client's own, registered, with no water source."""
    if sample_point is None:
        return None
    from senaite.pfas import field_contract
    try:
        point = field_contract.read_point(sample_point)
    except (AttributeError, TypeError):             # a point that cannot carry annotations
        point = field_contract.point_from(None)
    title = sample_point.Title()
    if isinstance(title, bytes):
        title = title.decode("utf-8", "replace")
    return {"name": title or u"", "needs_registration": point["needs_registration"],
            "water_source": point["water_source"],
            "location_count": len([x for x in point["locations"] if x["active"]])}


def words(profile, list_name):
    """[{"code", "words"}] of one value list in the profile (sample
    collection methods, sample locations, treatment statuses, parameter
    filtered, sample type qualifiers), in the list's order. A code with no
    words reads as the code itself, which only a half-built profile shows.
    A profile that lacks the list or the words reads the format's seed."""
    from senaite.pfas import edd_store
    from senaite.pfas import edd_profiles
    seed_format = edd_profiles.FORMATS[edd_profiles.DEFAULT_PROFILE_ID]
    lists = edd_store.section(profile, "value_lists") or {}
    codes = lists.get(list_name)
    if codes is None:
        codes = seed_format.VALUE_LISTS.get(list_name) or []
    wording = (edd_store.section(profile, "value_words") or {}).get(list_name) or {}
    seed = seed_format.VALUE_WORDS.get(list_name) or {}
    return [{"code": code, "words": wording.get(code) or seed.get(code) or code} for code in codes]


def sample_type_code(matrix_title, matrix_map, source_map, point):
    """(the format's sample-type code, a problem in words or u""). A matrix
    in `source_map` (drinking water) takes the code of its point's water
    source, well or surface; with no point, or a point with no source, there
    is no code and the problem says what to set. Any other matrix is
    `matrix_map`'s (u"" when unmapped: the builder reports that itself)."""
    sources = (source_map or {}).get(matrix_title or u"")
    if sources:
        source = (point or {}).get("water_source") or u""
        code = sources.get(source) if source else None
        if code:
            return code, u""
        if point is None:
            return u"", (u"Set the sample point and its water source (well or surface) "
                         u"in the Field plan")
        return u"", u"Set the water source of {0} (well or surface) in the Field plan".format(
            point["name"])
    return (matrix_map or {}).get(matrix_title or u"", u""), u""


def _site_of(ar):
    """The site of the field plan of the project the sample's CoC belongs
    to, or None."""
    try:
        from bika.lims import api
        from senaite.pfas import coc_records, field_contract
        number = ar.getField("CoCNumber").get(ar) if ar.getField("CoCNumber") else u""
        coc = coc_records.load(api.get_portal(), number) if number else None
        project = api.get_object_by_uid((coc or {}).get("project_uid") or u"", None)
        return (field_contract.read_plan(project)["site"] or None) if project is not None else None
    except (AttributeError, ImportError, KeyError, TypeError, ValueError):
        return None


def _full_name(user_id):
    """The full name of a user, the user id when it has none."""
    try:
        from bika.lims import api
        contact = api.get_user_contact(api.get_user(user_id))
        name = contact.getFullname() if contact is not None else u""
        if not name:
            name = api.get_user_properties(user_id).get("fullname") or u""
        return name or user_id
    except (AttributeError, ImportError, KeyError, TypeError, ValueError):
        return user_id


def _point_names(uids):
    """The titles of the sample points with these UIDs."""
    try:
        from bika.lims import api
    except ImportError:
        return []
    out = []
    for uid in uids or []:
        obj = api.get_object_by_uid(uid, None)
        if obj is not None:
            out.append(point_facts(obj)["name"])
    return out


def facts_for(ar):
    """{"point": PointFacts or None, "record": RecordFacts or None,
    "site": text or None} for the lab sample `ar`. The one place either
    export path reads the field record."""
    from senaite.pfas import field_contract
    try:
        sp = ar.getSamplePoint()
    except AttributeError:
        sp = None
    point = point_facts(sp) if sp else None
    try:
        raw = field_contract.read_record(ar)
    except (AttributeError, TypeError):
        raw = None
    if raw is None:
        return {"point": point, "record": None, "site": None}
    code = u""
    if sp and raw["location_id"]:
        for loc in field_contract.read_point(sp)["locations"]:
            if loc["id"] == raw["location_id"]:
                code = loc["code"]
    snap = raw.get("point_snapshot")
    if isinstance(snap, dict) and point is not None:
        # the point as it was when the sample was taken: a later edit of the
        # point never changes a sample already taken
        # a source the point had not been given when the sample was taken is the point's now
        point = dict(point, name=snap.get("name") or point["name"],
                     water_source=snap.get("water_source") or point["water_source"])
        code = snap.get("location_code") or code
    record = {"location_code": code, "collection_method": raw["collection_method"],
              "treatment": raw["treatment"], "filtered": raw["filtered"],
              "sampled_by": _full_name(raw["sampled_by"]) if raw["sampled_by"] else u"",
              "field_qc": raw["field_qc"],
              "qc_source_points": _point_names(raw["qc_sources"])}
    return {"point": point, "record": record, "site": _site_of(ar)}


# the CoC's field QC words that are blanks: they are of no point, so they
# export as QC (a field duplicate keeps its real point)
DUPLICATE = u"Field duplicate"
EQUIPMENT_BLANK = u"Equipment blank"


def sample_columns(facts, lab_defaults, is_qc, field_qc_words, lab_sample_id, client_sample_id=u""):
    """{row key: value} for the columns the field record fills: the
    sample_point_name, sample_id, sample_collection_method, sample_location,
    treatment_status, parameter_filtered, sampled_by and sample_comment of
    one lab sample. Without a field record they are what the lab's defaults
    always gave. A QC sample is of no point (QC, method NA, location NA,
    filtered NA) except a field duplicate, which keeps its real point,
    method and location. The sampler's note is never exported."""
    lab = lab_defaults or {}
    point, record = (facts or {}).get("point"), (facts or {}).get("record")
    duplicate = field_qc_words == DUPLICATE
    own = not is_qc or duplicate
    method = (record or {}).get("collection_method") or lab.get("default_sample_collection_method", "LFS")
    if own:
        name = (point or {}).get("name") or (u"QC" if duplicate else lab_sample_id)
        cols = {"sample_point_name": name, "sample_collection_method": method,
                "sample_location": (record or {}).get("location_code") or u"NA",
                "parameter_filtered": (record or {}).get("filtered") or lab.get("default_parameter_filtered", "U")}
    else:
        cols = {"sample_point_name": u"QC", "sample_collection_method": u"NA", "sample_location": u"NA",
                "parameter_filtered": u"NA"}
    cols["treatment_status"] = (record or {}).get("treatment") or lab.get("default_treatment_status", "N")
    cols["sampled_by"] = (record or {}).get("sampled_by") or lab.get("sampled_by", "")
    cols["sample_id"] = client_sample_id or (lab_sample_id if record else u"")
    sources = (record or {}).get("qc_source_points") or []
    equipment = field_qc_words == EQUIPMENT_BLANK or (record or {}).get("field_qc") == "equipment_blank"
    cols["sample_comment"] = (u"Source points: " + u", ".join(sources)) if equipment and sources else u""
    return cols


def withheld_errors(withheld, noun=u"sample"):
    """Blocking errors for the points still to be registered, from {point
    name: [the samples or rows held back]}: a file that would leave a
    sample out is never delivered. The error names the point and its
    samples, and what clears it."""
    out = []
    for name, ids in sorted((withheld or {}).items()):
        n = len(ids)
        named = [i for i in ids if isinstance(i, six.string_types)]
        listing = u" ({0})".format(u", ".join(sorted(named))) if named and len(named) == n else u""
        out.append({"row": 0, "field": "SAMPLE_POINT_NAME", "type": "BLOCKING",
                    "message": u"{0} is not yet registered with the regulator; its {1}{2} cannot be exported "
                               u"until a lab manager marks the point registered".format(
                                   name, u"1 {0}".format(noun) if n == 1 else u"{0} {1}s".format(n, noun), listing)})
    return out


def missing(facts, matrix_title, profile):
    """What the EDD still lacks for one sample, in words such as
    "WELL-02: the sample location"."""
    from senaite.pfas import edd_store
    point, record = (facts or {}).get("point"), (facts or {}).get("record")
    if point is None:
        return [u"the sample point"]
    out = []
    name = point["name"]
    sources = (edd_store.section(profile, "source_matrix_map") or {}).get(matrix_title or u"")
    if sources and not point["water_source"]:
        out.append(u"{0}: the water source".format(name))
    if point["location_count"] > 1 and not (record or {}).get("location_code"):
        out.append(u"{0}: the sample location".format(name))
    if point["needs_registration"]:
        out.append(u"{0}: its registration with the regulator".format(name))
    return out


# ── the field data EDD of a trip ────────────────────────────────────────────

class _Lookups(object):
    """What trip_facts reads from the platform: points, samples, people and
    the field plan's ranges. A stand-in with the same methods serves a test."""

    def __init__(self, portal):
        from bika.lims import api
        self.api, self.portal = api, portal

    def _obj(self, uid):
        return self.api.get_object_by_uid(uid, None) if uid else None

    def point(self, uid):
        obj = self._obj(uid)
        return (point_facts(obj), self._first_matrix(obj)) if obj is not None else (None, u"")

    @staticmethod
    def _first_matrix(sample_point):
        try:
            types = sample_point.getSampleTypes()
        except AttributeError:
            return u""
        title = types[0].Title() if types else u""
        return title.decode("utf-8", "replace") if isinstance(title, bytes) else title

    def sample(self, uid):
        """{"lab_id", "sample_type", "collection_method", "treatment"} of a
        lab sample, or None."""
        from senaite.pfas import field_contract
        ar = self._obj(uid)
        if ar is None:
            return None
        st = ar.getSampleType()
        title = st.Title() if st else u""
        record = field_contract.read_record(ar) or {}
        return {"lab_id": ar.getId(), "sample_type": title.decode("utf-8", "replace") if isinstance(
            title, bytes) else title, "collection_method": record.get("collection_method") or u"",
            "treatment": record.get("treatment") or u""}

    def project(self, uid):
        """(the plan's site, {(parameter, unit): lower range}) of a project."""
        from senaite.pfas import field_contract
        obj = self._obj(uid)
        if obj is None:
            return None, {}
        plan = field_contract.read_plan(obj)
        site = plan["site"] or None
        ranges = {}
        for m in plan["measurements"]:
            if m.get("lower_range"):
                ranges[(m["parameter"], m["unit"])] = m["lower_range"]
        return site, ranges

    def collection_default(self, project_uid, point_uid):
        """The collection method a field row takes when its sample has none
        of its own: the point's, else the Field plan's default."""
        from senaite.pfas import field_contract
        point, plan = self._obj(point_uid), self._obj(project_uid)
        own = field_contract.read_point(point)["collection_method"] if point is not None else u""
        default = field_contract.read_plan(plan)["defaults"]["collection_method"] if plan is not None else u""
        return own or default

    def full_name(self, user_id):
        return _full_name(user_id) if user_id else u""


def trip_facts_from(coc, look):
    """The facts of one field CoC record (coc_records, origin field) read
    through `look` (_Lookups); None when there is no record."""
    if not coc:
        return None
    site, ranges = look.project(coc.get("project_uid"))
    trip = coc.get("trip") or {}
    entries = coc.get("field_entries") or {}
    measurements, attempts = [], []
    fallback = getattr(look, "collection_default", None)
    default_method = (lambda uid: fallback(coc.get("project_uid"), uid) if fallback else u"")  # noqa: E731
    for m in entries.get("measurements") or []:
        point, matrix = look.point(m.get("point"))
        sample = look.sample(m.get("sample_uid")) or {}
        readings = []
        for r in m.get("readings") or []:
            r = dict(r)
            if r.get("lower_range") in (None, u"") and (r.get("parameter"), r.get("unit")) in ranges:
                r["lower_range"] = ranges[(r.get("parameter"), r.get("unit"))]
            readings.append(r)
        measurements.append({
            "point": point, "sample_type": sample.get("sample_type") or matrix, "at": m.get("at") or u"",
            "collection_method": sample.get("collection_method") or default_method(m.get("point")),
            "treatment": sample.get("treatment") or u"",
            "lab_sample_id": sample.get("lab_id") or u"", "readings": readings})
    for a in entries.get("attempts") or []:
        point, matrix = look.point(a.get("point"))
        planned = look.sample(a.get("planned_sample_uid")) or {}
        attempts.append({"point": point, "sample_type": planned.get("sample_type") or matrix,
                         "at": a.get("at") or u"", "reason": a.get("reason") or u"", "note": a.get("note") or u""})
    return {"coc": coc.get("number") or u"", "site": site, "client_uid": coc.get("client_uid") or u"",
            "sampled_by": look.full_name(trip.get("sampler")), "measurements": measurements,
            "attempts": attempts}


def trip_facts(portal, coc_number):
    """The field measurements and no-sample attempts of the field CoC
    `coc_number`, each with its point's facts; None when there is no such
    field CoC."""
    from senaite.pfas import coc_records, field_contract
    coc = coc_records.load(portal, coc_number)
    if not coc or coc.get("origin") != field_contract.ORIGIN_FIELD:
        return None
    return trip_facts_from(coc, _Lookups(portal))


def convert(value, unit, field_units):
    """(the value as text in the format's unit, that unit's code, a problem
    in words or u""). A unit converts as (value + offset) * scale; one with
    no code is refused, never passed through."""
    from decimal import Decimal, InvalidOperation
    entry = (field_units or {}).get(unit)
    if not entry or not entry.get("code"):
        return u"", u"", (u"The unit {0} has no code or conversion: add it to the EDD "
                          u"profile's field units".format(unit))
    try:
        number = Decimal(u"%s" % value)
        if not number.is_finite():
            raise ValueError(value)
    except (InvalidOperation, ValueError, TypeError):
        return u"", entry["code"], u"{0} is not a number".format(value)
    if entry.get("offset") or entry.get("scale", 1) != 1:
        try:
            number = (number + Decimal(u"%s" % entry.get("offset", 0))) * Decimal(u"%s" % entry.get("scale", 1))
            number = number.quantize(Decimal(u"0.0001"))
        except InvalidOperation:
            return u"", entry["code"], u"{0} is too large to convert".format(value)
    text = u"{0:f}".format(number)
    if u"." in text:
        text = text.rstrip(u"0").rstrip(u".")
    return text or u"0", entry["code"], u""


def _when(at):
    """The sampler's ISO time (a time and its offset) as a naive datetime on
    the laboratory's clock, as a sample's own rows are timed: its instant
    converted while the laboratory's zone is set, else the instant's UTC
    clock, which is what a sample without a zone shows. None when it cannot
    be read."""
    from senaite.pfas import field_sync, lab_time
    utc, _offset = field_sync._parse_iso(at)
    if utc is None:
        return None
    if lab_time.active():
        wall = lab_time.to_wall(field_sync.utc_text(at))
        return wall if wall is not None else utc
    return utc


_BLANK = ("pct_recovery", "rpd", "parameter_qualifier", "idl", "mdl", "batch_id", "sdg", "prep_method",
          "prep_method2", "weight_basis", "lab_comment", "validation_qualifier", "validation_level",
          "validation_comment", "validation_comment_type", "validation_sql", "sample_depth",
          "sample_depth_unit", "sample_depth_interval_top", "sample_depth_interval_bottom",
          "sample_depth_interval_unit", "radiological_counting_error", "sample_type_qualifier",
          "sample_comment", "lab_sample_id", "dilution_factor", "parameter_filtered", "sample_location",
          "treatment_status", "sampled_by", "sample_id", "concentration", "lab_qualifier",
          "reporting_limit", "parameter_units", "test", "result_type_code", "cas_no", "parameter_name",
          "sample_collection_method")


def _blank_row(kind):
    """A field row with every column the format would default left blank."""
    row = dict((k, u"") for k in _BLANK)
    row.update({"_kind": kind, "qc_type": u"NA", "sample_location": u"NA"})
    return row


def trip_rows(trip, profile, lab_defaults):
    """([EDD row dicts], [validation problems]) of one trip: a field
    measurement row for each reading, a water level row for a water level,
    and a no-sample row for each attempt. A row at a point still to be
    registered is left out and listed; a unit, parameter, reason or matrix
    the profile cannot code refuses the row, naming it."""
    from senaite.pfas import edd_store
    lab = lab_defaults or {}
    matrix_map = (profile or {}).get("matrix_map") or {}
    source_map = edd_store.section(profile, "source_matrix_map") or {}
    parameters = edd_store.section(profile, "field_parameters") or {}
    units = edd_store.section(profile, "field_units") or {}
    reasons = edd_store.section(profile, "no_sample_reasons") or {}
    rows, problems, withheld = [], [], {}

    def refuse(field, message):
        problems.append({"row": 0, "field": field, "type": "BLOCKING", "message": message})

    def common(entry, kind):
        point = entry["point"]
        code, problem = sample_type_code(entry["sample_type"], matrix_map, source_map, point)
        if not code and not problem:
            problem = u"No sample-type code configured for matrix {0}".format(entry["sample_type"] or u"(none)")
        when = _when(entry["at"])
        if problem or when is None:
            refuse("SAMPLE_TYPE" if problem else "SAMPLE_DATE",
                   u"{0}: {1}".format(point["name"], problem or u"the time is missing"))
            return None
        row = _blank_row(kind)
        row.update({"project_site": trip.get("site") or u"", "sample_point_name": point["name"],
                    "sample_type": code, "sample_date": when})
        return row

    for entry in trip.get("measurements") or []:
        point = entry["point"]
        if point is None:
            continue
        if point["needs_registration"]:
            withheld.setdefault(point["name"], []).extend(entry["readings"])
            continue
        base = common(entry, "field")
        if base is None:
            continue
        for reading in entry["readings"]:
            spec = parameters.get(reading.get("parameter"))
            where = u"{0} {1}".format(point["name"], reading.get("parameter"))
            if not spec:
                refuse("CAS_NO", u"{0}: no code for this field parameter".format(where))
                continue
            row = dict(base)
            method = entry["collection_method"] or lab.get("default_sample_collection_method", "LFS")
            if spec.get("collection_method"):
                method = u"SG" if point["water_source"] == "surface" else spec["collection_method"]
            row.update({"analysis_lab": u"FT", "sample_time": base["sample_date"],
                        "sample_id": entry["lab_sample_id"], "result_type_code": spec["result_type"],
                        "cas_no": spec["cas_no"], "parameter_name": spec["parameter_name"],
                        "test": spec["test"], "sample_collection_method": method,
                        "treatment_status": entry["treatment"] or lab.get("default_treatment_status", "N"),
                        "sampled_by": trip.get("sampled_by") or lab.get("sampled_by", "")})
            below = reading.get("below_range") or reading.get("state") == "below_range"
            if reading.get("state") == "not_measured":
                _text, code, problem = convert(0, reading.get("unit"), units)
                row.update({"lab_qualifier": u"NAN", "lab_comment": u"NOT MEASURED", "parameter_units": code})
            elif below:
                lower = reading.get("lower_range")
                if lower in (None, u""):
                    refuse("REPORTING_LIMIT", u"{0}: the lower range is not set in the Field plan".format(where))
                    continue
                text, code, problem = convert(lower, reading.get("unit"), units)
                row.update({"lab_qualifier": u"U", "reporting_limit": text, "parameter_units": code})
            else:
                text, code, problem = convert(reading.get("value"), reading.get("unit"), units)
                row.update({"concentration": text, "parameter_units": code})
            if problem:
                refuse("PARAMETER_UNITS", u"{0}: {1}".format(where, problem))
                continue
            rows.append(row)

    for entry in trip.get("attempts") or []:
        point = entry["point"]
        if point is None:
            continue
        if point["needs_registration"]:
            withheld.setdefault(point["name"], []).append(entry)
            continue
        row = common(entry, "no_sample")
        if row is None:
            continue
        code = reasons.get(entry.get("reason"))
        if not code:
            refuse("SAMPLE_TYPE_QUALIFIER", u"{0}: no code for the reason {1}".format(
                point["name"], entry.get("reason") or u"(none)"))
            continue
        row.update({"analysis_lab": u"NA", "sample_collection_method": u"NS", "sample_type_qualifier": code,
                    "sample_location": u"", "sample_time": None})
        rows.append(row)
    problems.extend(withheld_errors(withheld, u"field row"))
    return rows, problems
