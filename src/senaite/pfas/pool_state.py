# -*- coding: utf-8 -*-
"""The state of one pool item for the day: read by the designer's picker and by
the guide's equipment list alike. Pure apart from the due-status lookup, which
needs the site and reads as "not overdue" where there is none. Python 2.7."""
from __future__ import absolute_import

import logging

logger = logging.getLogger("senaite.pfas.equipment")


def pool_state(unit, today=None):
    """(usable, words) of a pool item (bench_queue.item_state)."""
    from senaite.pfas import lab_time
    from senaite.pfas import facility_qc as fq
    from senaite.pfas.bench_queue import item_state
    overdue = False
    try:
        from senaite.pfas.browser.equipment import due_status
        overdue = due_status(unit)["status"] == "overdue"
    except Exception as exc:                                # noqa: BLE001
        logger.warning("equipment: due status of %s: %s", unit.get("id"), exc)
    return item_state(unit, today or lab_time.today().isoformat(), overdue, fq)
