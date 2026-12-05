# -*- coding: utf-8 -*-
"""Blank rotation: the method blank takes the manifold's next port.

    next_port(ports, last)              -> the port after `last`, wrapping; the first otherwise
    fill(members, ports, blank, port)   -> {injection: port}: the blank on its port, the rest in order
    prompt(blank_injection, port)       -> the words the port stage shows
    last_blank_port(portal, serial, exclude_uid) -> the port of the last blank on the manifold

`last_blank_port` is None when no earlier worksheet used the manifold, and
u"" when the earlier one recorded its blank on no port. Any method counts:
the manifold is shared. Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import logging

logger = logging.getLogger("senaite.pfas.blank_ports")

NO_EARLIER = u"No earlier blank on this manifold"
LIMIT = 200


def _t(value):
    return (u"%s" % value).strip() if value is not None else u""


def _index(ports, port):
    key = _t(port).upper()
    for i, p in enumerate(ports or []):
        if _t(p).upper() == key and key:
            return i
    return -1


def next_port(ports, last):
    """The port after `last` in the manifold's order, wrapping after the
    last; the first port when there is no earlier port or it is not listed."""
    ports = [_t(p) for p in ports or []]
    if not ports:
        return u""
    i = _index(ports, last)
    return ports[0] if i < 0 else ports[(i + 1) % len(ports)]


def fill(members, ports, blank_injection, blank_port):
    """The blank on its port and the other members on the remaining ports,
    in order. A member left over when the ports run out has no port."""
    ports = [_t(p) for p in ports or []]
    names = [_t(m.get("injection") if isinstance(m, dict) else m) for m in members or []]
    out = {}
    if blank_injection in names and _index(ports, blank_port) >= 0:
        out[blank_injection] = ports[_index(ports, blank_port)]
    elif blank_injection in names and ports:
        out[blank_injection] = ports[0]
    rest = [p for p in ports if p not in out.values()]
    for name in names:
        if name in out or not name:
            continue
        if rest:
            out[name] = rest.pop(0)
    return out


def prompt(blank_injection, port):
    return u"Load %s on port %s" % (blank_injection, port)


def _pick_entry(entries, serial, exclude_uid):
    """The latest finalised entry on the same manifold; entries are
    {"uid", "finalized_at", "manifold", "blank_port"}."""
    serial = _t(serial).upper()
    best = None
    for e in entries or []:
        if not serial or _t(e.get("manifold")).upper() != serial:
            continue
        if e.get("uid") == exclude_uid or not _t(e.get("finalized_at")):
            continue
        if best is None or _t(e.get("finalized_at")) > _t(best.get("finalized_at")):
            best = e
    return best


def _pick_last(entries, serial, exclude_uid):
    best = _pick_entry(entries, serial, exclude_uid)
    if best is None:
        return None
    return _t(best.get("blank_port"))


def _manifold_of(ws, session):
    """The serial the worksheet stored, else the one its port stage recorded."""
    from senaite.pfas import bench_queue, worksheet_manifold
    serial = worksheet_manifold.stored(ws)
    if serial:
        return serial
    stages = (session or {}).get("stages") or {}
    for key in sorted(stages, key=lambda k: (len(_t(k)), _t(k)), reverse=True):
        for label, sn in sorted(((stages[key] or {}).get("equipment_sns") or {}).items()):
            if bench_queue.equipment_family(label) == bench_queue.SPE_MANIFOLD and _t(sn):
                return _t(sn)
    return u""


manifold_of = _manifold_of


def _blank_port(members, ports, blank_role):
    """The port the method's blank was loaded on, u"" when none is recorded."""
    if not blank_role:
        return u""
    for m in members or []:
        if m.get("role") == blank_role:
            return _t((ports or {}).get(m.get("injection") or m.get("id")))
    return u""


def _blank_role(profiles, ws, method_of, load_profile):
    """The method's blank role as the engine resolves it, cached per method.
    A method that cannot be read gives u"" and caches nothing; a profile that
    cannot be read caches u"": either way the worksheet still counts as the
    manifold's last, with no blank port."""
    from senaite.pfas import method_engine
    try:
        method_id = method_of(ws)
    except Exception as exc:                                # noqa: BLE001
        logger.warning("blank port: no method: %s", exc)
        return u""
    if method_id not in profiles:
        try:
            profiles[method_id] = _t(method_engine.blank_role(load_profile(method_id)))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("blank port: no profile for %s: %s", method_id, exc)
            profiles[method_id] = u""
    return profiles[method_id]


def _entry(portal, ws, serial, profiles):
    """The finalised worksheet on `serial` as an entry, else None. The cheap
    checks come first: a worksheet that is not finalised, or is on another
    manifold, loads nothing more. `profiles` caches the method blank role."""
    from senaite.pfas import batch_method, extraction_batch, extraction_store
    from senaite.pfas.browser import extraction_guide
    from senaite.pfas.method_profile_store import get_profile
    session = extraction_guide._load_session(ws)
    if not session.get("finalized"):
        return None
    mine = _manifold_of(ws, session)
    if mine.upper() != _t(serial).upper():
        return None
    role = _blank_role(profiles, ws, batch_method.of, lambda mid: get_profile(portal, mid))
    ports = (extraction_store.load_table(ws) or {}).get("spe_ports") or {}
    from bika.lims import api
    return {"uid": api.get_uid(ws), "finalized_at": session.get("finalized_at") or u"",
            "manifold": mine, "blank_port": _blank_port(extraction_batch.load(ws), ports, role)}


def last_blank_port(portal, manifold_serial, exclude_uid):
    """The blank's port on the last finalised worksheet that used this
    manifold, newest worksheets first, 200 at most."""
    if not _t(manifold_serial):
        return None
    from Products.CMFCore.utils import getToolByName
    cat = getToolByName(portal, "senaite_catalog_worksheet")
    entries, profiles = [], {}
    for brain in cat(portal_type="Worksheet", sort_on="created", sort_order=str("descending"))[:LIMIT]:
        try:
            entry = _entry(portal, brain.getObject(), manifold_serial, profiles)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("blank port: worksheet skipped: %s", exc)
            continue
        if entry is not None:
            entries.append(entry)
    return _pick_last(entries, manifold_serial, exclude_uid)
