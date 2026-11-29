# -*- coding: utf-8 -*-
"""One way a chain of custody makes a lab sample: the CoC sheet's rows and
the field sync's samples both call create_sample, and both find the
analysis profile of a method for a matrix with profile_uid. A planned
sample (made before it is taken, in core's to-be-sampled state) is made by
the same path with a Sample Template that requires sampling.

Python 2.7 and 3; Plone is imported lazily.
"""
from __future__ import absolute_import, unicode_literals

NO_PROFILE = u"{0} is not analysed for this matrix: choose another analysis."
NOT_SAMPLING = u"This sample template does not require sampling, so its samples would not wait for the field."


def profile_uid(portal, method_id, sample_type_uid):
    """The UID of the generated analysis profile for `method_id` on the
    sample type `sample_type_uid`, or None when the method has none for it."""
    from senaite.pfas.analysis_profiles import generated
    return generated(portal, method_id).get(sample_type_uid) or None


def create_sample(portal, request, record, row, contact_uid):
    """Make one lab sample from a CoC `record` and one `row` (a CoC row as
    coc_entry.ROW_KEYS; its client_sid may be empty for a field sample) for
    the contact `contact_uid`; returns the new sample's UID."""
    return _create(portal, request, record, row, contact_uid)


def create_planned(portal, request, client_uid, row, contact_uid, template_uid):
    """A planned sample: made like any CoC sample, under no CoC number, with
    the Sample Template `template_uid`, which must require sampling so core
    creates it in to-be-sampled. Returns the new sample's UID."""
    from bika.lims import api
    template = api.get_object_by_uid(template_uid, None) if template_uid else None
    if template is None or not template.getSamplingRequired():
        raise ValueError(NOT_SAMPLING)
    return _create(portal, request, {"client_uid": client_uid, "number": u""}, row, contact_uid,
                   template_uid=template_uid)


def _create(portal, request, record, row, contact_uid, template_uid=None):
    """The one create_analysisrequest of the add-on's chain of custody."""
    from bika.lims import api
    from bika.lims.utils.analysisrequest import create_analysisrequest
    from senaite.pfas import coc_entry as ce
    from senaite.pfas.analysis_profiles import apply_method
    client = api.get_object_by_uid(record["client_uid"])
    puid = profile_uid(portal, row.get("method"), row.get("sampletype"))
    if not puid:
        raise ValueError(NO_PROFILE.format(row.get("method") or u"The analysis"))
    profile = api.get_object_by_uid(puid)
    values = ce.sample_values(row, record["client_uid"], contact_uid)
    values["Profiles"] = [api.get_uid(profile)]
    if template_uid:
        values["Template"] = template_uid
    sample = create_analysisrequest(client, request, values, profile.getServiceUIDs())
    if record.get("number"):
        sample.getField("CoCNumber").set(sample, record["number"])
    # the analyses carry the profile's method (analysis_profiles): the
    # transition subscriber does not see the profile on a sample made by
    # code, so it is applied here -- without it the sample's method is
    # not identified (no receipt range, no certificate)
    apply_method(sample)
    sample.reindexObject()
    return api.get_uid(sample)
