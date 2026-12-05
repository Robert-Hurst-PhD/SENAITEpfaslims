# -*- coding: utf-8 -*-
"""Give every existing balance g and every pipette uL as the units it measures in.

An item the lab has already given units is never touched; an item of another
kind is left empty. Run it twice and the second run reports nothing to do.
The add-on's install step runs it (setuphandlers.post_install).

Python 2.7 compatible.
"""
from __future__ import absolute_import

import json
import logging

logger = logging.getLogger("senaite.pfas.migrations")


def apply(items, write):
    """items = {uid: {"unit_type", "measures_in"}}; write(uid, units) stores one.
    Returns the uids written."""
    from senaite.pfas import equipment_types as et
    changed = []
    for uid in sorted(items):
        it = items[uid]
        if et.measures_in(it.get("measures_in")):
            continue
        units = et.default_measures_in(it.get("unit_type"))
        if not units:
            continue
        write(uid, units)
        changed.append(uid)
    return changed


def run(portal):
    """The uids changed."""
    from bika.lims import api
    from senaite.pfas.browser import equipment as eq
    insts = dict((api.get_uid(i), i) for i in eq._instruments(active_only=False))
    items = {}
    for uid, inst in insts.items():
        u = eq.unit_for(inst)
        items[uid] = {"unit_type": u["unit_type"], "measures_in": u["measures_in"]}

    def write(uid, units):
        inst = insts[uid]
        data = dict(eq._ann_json(inst, eq.ITEM_KEY) or {})
        data["measures_in_json"] = json.dumps(units)
        eq._set_ann_json(inst, eq.ITEM_KEY, data)
    return apply(items, write)
