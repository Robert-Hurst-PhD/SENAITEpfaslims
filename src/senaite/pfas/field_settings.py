# -*- coding: utf-8 -*-
"""The lab's field parameters on the Lab Settings reference.

One declaration: the list of measurements a client's Field plan may ask the
phone for, edited on @@pfas-client-project?tab=parameters by a lab manager and
stored by pfas-field-params-json. declare() is called from
settings_adapters.declare_all. Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

KEY = u"field.parameters"


def _describe(portal, setting):
    from senaite.pfas import field_contract as fc
    try:
        from senaite.pfas.annotation_store import read_json
        raw = read_json(portal, fc.PARAMS_KEY, None)
    except Exception:                                       # noqa: BLE001
        raw = None
    seed = [p["name"] for p in fc.SEED_PARAMETERS if p.get("active")]
    if raw and raw.get("parameters"):
        return {"value": [p["name"] for p in raw["parameters"] if p.get("active", True)],
                "seed": seed, "source": "override", "customised": True}
    return {"value": seed, "seed": seed, "source": "seed", "customised": False}


def declare():
    """Register the setting; a second call is a no-op."""
    from senaite.pfas import settings_registry as reg
    if reg.get_setting(KEY) is not None:
        return reg.get_setting(KEY)
    return reg.register(key=KEY, label=u"Field parameters", group=reg.GROUP_VOCABULARY,
                        kind=reg.KIND_LIST, tier=reg.TIER_LAB, describe_hook=_describe,
                        owner_view="pfas-client-project", anchor="parameters",
                        help=u"The measurements a client's Field plan may ask the phone for, and the units each may use.")
