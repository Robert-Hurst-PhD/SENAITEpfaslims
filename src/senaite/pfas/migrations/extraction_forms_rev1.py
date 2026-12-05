# -*- coding: utf-8 -*-
"""The switch-over to extraction forms.

Three steps, in this order, and a second run writes nothing:

1. Every extraction that began before stage plans (a worksheet, or an older
   client Batch, carrying the extraction session) is given the plan it ran
   under, read from the method's stages as they are now. A signed session
   is given one only when its signatures still read valid against the
   record as it is now: a signature that reads changed means the stages
   moved since signing, so the session is left as it is and logged. An
   unsigned session is given its plan and reported.
2. Each method with stages and no form gets a form, its draft made from the
   stages. Nothing is issued, and no profile, revision or session is
   written.
3. The date the extraction hold began is set, once.

The report of step 1 is written beside the forms' files. No method's
profile is written.

Dry run: `run(portal, dry=True)` counts and writes nothing; the instance
script tools/stage_plans_backfill.py calls it with --dry.

Python 2.7 compatible.
"""
from __future__ import absolute_import, print_function, unicode_literals

import json
import logging
import os

logger = logging.getLogger("senaite.pfas.migrations.extraction_forms_rev1")

WHO = u"Switch-over"
DRAFT_ACTION = u"Created from the method's stages"
BATCH_UNREADABLE = u"The record of this batch cannot be assembled."
SIGNATURE_CHANGED = u"Signed on stages that have changed since: the plan is not guessed."
NOT_SIGNED_VALID = u"Signed, but no signature reads valid against the record as it is now."
NO_METHOD = u"No method is named by this extraction."
NO_PROFILE = u"The method has no stages to copy."


def _t(value):
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


# ── seams: everything that touches Zope, so the rules run without it ─────────

def _ann(obj):
    from zope.annotation.interfaces import IAnnotations
    return IAnnotations(obj)


def _session_key():
    from senaite.pfas.dilution_ref import EXTRACTION_SESSION_KEY
    return EXTRACTION_SESSION_KEY


def _objects(portal):
    """[(kind, obj)]: every worksheet, then every client Batch, that carries
    an extraction session."""
    from bika.lims import api
    key = _session_key()
    out = []
    for kind, catalog in ((u"Worksheet", "senaite_catalog_worksheet"), (u"Batch", "senaite_catalog")):
        for brain in api.search({"portal_type": str(kind)}, catalog):
            obj = brain.getObject()
            if _ann(obj).get(key):
                out.append((kind, obj))
    return out


def _view(portal):
    from bika.lims import api
    from senaite.pfas.browser.batch_records import PFASBatchRecordsView
    return PFASBatchRecordsView(portal, api.get_request() if hasattr(api, "get_request") else None)


def _record_of(portal, kind, obj):
    """The record as it is now; raises when it cannot be assembled."""
    return _view(portal).record_for(obj)


def _signature_status(obj, record):
    from senaite.pfas import batch_record
    return batch_record.signatures_of(obj, record)


def _method_id_of(obj, session):
    from senaite.pfas.browser.batch_records import record_method_id
    return record_method_id(obj, session)


def _profile_of(portal, method_id):
    from senaite.pfas.method_profile_store import get_profile
    return get_profile(portal, method_id) or {}


def _method_ids(portal):
    from senaite.pfas.method_profile_store import list_method_ids
    return list_method_ids(portal)


def _path_of(obj):
    try:
        return u"/".join(obj.getPhysicalPath())
    except Exception:                                       # noqa: BLE001
        return _t(getattr(obj, "getId", lambda: u"")())


def _load_session(obj):
    raw = _ann(obj).get(_session_key())
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _save_session(obj, session):
    _ann(obj)[_session_key()] = json.dumps(session)


# ── the report and the run marker ────────────────────────────────────────────

def _report_dir():
    base = os.path.dirname(os.environ.get("PFAS_PROFILES_PATH", "/data/qc/method_profiles.json"))
    return os.path.join(base, "extraction_forms")


def _write_report(when, data):
    """The report, kept beside the forms' files; None when it cannot be written."""
    safe = u"".join(c if c.isalnum() else u"-" for c in _t(when))
    path = os.path.join(_report_dir(), "backfill-%s.json" % safe)
    try:
        if not os.path.isdir(_report_dir()):
            os.makedirs(_report_dir())
        with open(path, "w") as fh:
            fh.write(json.dumps(data, sort_keys=True, indent=1))
        return path
    except (OSError, IOError) as exc:
        logger.warning("Backfill report not written: %s", exc)
        return None


def _runs(portal):
    from senaite.pfas import extraction_forms as ef
    raw = _ann(portal).get(ef.BACKFILL_KEY)
    try:
        value = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _mark_run(portal, when, result):
    from senaite.pfas import extraction_forms as ef
    runs = _runs(portal)
    runs.append({"at": _t(when), "backfilled": len(result["backfilled"]),
                 "left": len(result["left"]), "drafts": len(result["drafts"])})
    _ann(portal)[ef.BACKFILL_KEY] = json.dumps(runs)


# ── step 1 ───────────────────────────────────────────────────────────────────

def _verdict(obj, record):
    """(signed, reason): reason is u"" when the session may be backfilled."""
    st = _signature_status(obj, record)
    if not st.get("live"):
        return False, u""
    if st.get("changed"):
        return True, SIGNATURE_CHANGED
    if not st.get("valid"):
        return True, NOT_SIGNED_VALID
    return True, u""


def backfill(portal, when, dry=False):
    """{"backfilled": [{"path", "method_id", "signed"}], "left": [{"path", "why"}],
    "skipped": int}. Nothing is written when dry."""
    from senaite.pfas import stage_plan
    out = {"backfilled": [], "left": [], "skipped": 0}
    batches_ok = None                                       # None: not checked yet
    for kind, obj in _objects(portal):
        session = _load_session(obj)
        path = _path_of(obj)
        if not session or stage_plan.has_plan(session):
            out["skipped"] += 1
            continue
        try:
            record = _record_of(portal, kind, obj)
        except Exception as exc:                            # noqa: BLE001
            if kind == u"Batch":
                if batches_ok is None:
                    logger.warning("Batch records cannot be assembled, batches skipped: %s", exc)
                batches_ok = False
                out["left"].append({"path": path, "why": BATCH_UNREADABLE})
            else:
                out["left"].append({"path": path, "why": u"The record cannot be assembled: %s" % _t(exc)})
            continue
        if kind == u"Batch" and batches_ok is None:
            batches_ok = True
        try:
            signed, why = _verdict(obj, record)
        except Exception as exc:                            # noqa: BLE001
            out["left"].append({"path": path, "why": u"Its signatures cannot be read: %s" % _t(exc)})
            continue
        if why:
            out["left"].append({"path": path, "why": why})
            continue
        method_id = _t(_method_id_of(obj, session))
        if not method_id:
            out["left"].append({"path": path, "why": NO_METHOD})
            continue
        if not dry:
            stage_plan.ensure(session, _profile_of(portal, method_id), method_id, None, u"", when)
            _save_session(obj, session)
        out["backfilled"].append({"path": path, "method_id": method_id, "signed": bool(signed)})
    return out


# ── step 2 ───────────────────────────────────────────────────────────────────

def make_drafts(portal, when, dry=False):
    """The methods given a draft form: each with extraction stages and no
    entry. An entry that exists is never touched."""
    from senaite.pfas import extraction_forms as ef
    made = []
    for method_id in sorted(_method_ids(portal)):
        profile = _profile_of(portal, method_id)
        if not (profile.get("extraction_stages") or []):
            continue
        if ef.read_entry(portal, method_id) is not None:
            continue
        if not dry:
            ef.track_entry(portal, method_id, DRAFT_ACTION)
            ef.new(portal, method_id, profile, WHO, when)
        made.append(method_id)
    return made


# ── the whole ────────────────────────────────────────────────────────────────

def run(portal, when=None, dry=False):
    """{"backfilled", "left", "drafts", "gate_since"}. A second run writes
    nothing."""
    from senaite.pfas import config_history
    from senaite.pfas import extraction_forms as ef
    when = _t(when) or config_history.now()
    first = not _runs(portal)
    result = backfill(portal, when, dry=dry)
    drafts = make_drafts(portal, when, dry=dry)
    since = ef.gate_since(portal)
    if since is None and not dry:
        ef.set_gate_since(portal, when)
        since = when
    out = {"backfilled": result["backfilled"], "left": result["left"],
           "drafts": drafts, "gate_since": since or u"", "skipped": result["skipped"]}
    if not dry and (first or result["backfilled"] or drafts):
        _write_report(when, out)
        _mark_run(portal, when, out)
    return out
