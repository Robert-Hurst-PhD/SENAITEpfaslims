# -*- coding: utf-8 -*-
"""
Guided Extraction Interface (@@pfas-extraction-guide).

Per-method, per-stage tablet-friendly workflow for PFAS extractions.

Flow:
  1. Open via Batch sub-tab or URL: @@pfas-extraction-guide?batch_uid=XXX
  2. Analyst walks stage-by-stage through the method's extraction_stages.
  3. Each stage: confirm reagent lots (scan/OCR optional), log equipment S/Ns,
     note deviations, optionally prepare a new solution → label generator.
  4. Spike stages: capture standard pedigree (CRM → stock → working).
  5. At completion: download PDF logbook (@@pfas-extraction-pdf).

Session state stored in:
  IAnnotations(batch)["senaite.pfas.extraction_session"] = json_string

Python 2.7 compatible.
"""
from __future__ import absolute_import, print_function, unicode_literals

import json

try:
    from urllib import quote_plus
except ImportError:                                         # Python 3
    from urllib.parse import quote_plus
import logging
from datetime import datetime

from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from senaite.pfas.browser.view_helpers import ViewHelpers
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from zope.annotation.interfaces import IAnnotations

from senaite.pfas.method_profile_store import get_profile
# Imported, never redeclared: senaite.pfas.dilution_ref owns this key and reads
# the same session to resolve per-sample dilution factors.
from senaite.pfas.dilution_ref import EXTRACTION_SESSION_KEY
from senaite.pfas.browser.reagents import _save_reagent, STATUS_OPENED
from senaite.pfas.browser.formutil import flatten_form, json_list
from senaite.pfas.browser.queue_list import QueueList
from senaite.pfas.document_templates import script_json
# a method revision as the sign dialog names it: major.sub
from senaite.pfas.method_revisions import revision_text as _revision_text

logger = logging.getLogger("senaite.pfas.browser.extraction_guide")


# ── Session helpers ───────────────────────────────────────────────────────────

def _load_session(batch):
    ann = IAnnotations(batch)
    raw = ann.get(EXTRACTION_SESSION_KEY)
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return {}


def _session_started(batch):
    """True when the worksheet's session annotation holds anything but nothing
    or an empty object, readable or not."""
    raw = IAnnotations(batch).get(EXTRACTION_SESSION_KEY)
    if raw is None or raw == "" or raw == b"":
        return False
    if isinstance(raw, dict):
        return bool(raw)
    try:
        return json.loads(raw) != {}
    except (ValueError, TypeError):
        return True


def _session_readable(batch):
    """False when the session annotation holds text that is not a JSON object."""
    raw = IAnnotations(batch).get(EXTRACTION_SESSION_KEY)
    if raw is None or raw == "" or raw == b"" or isinstance(raw, dict):
        return True
    try:
        return isinstance(json.loads(raw), dict)
    except (ValueError, TypeError):
        return False


def _save_session(batch, data):
    ann = IAnnotations(batch)
    ann[EXTRACTION_SESSION_KEY] = json.dumps(data)


def batch_method_id(batch, request):
    """The batch's method by the ONE resolver (batch_method.py: the batch's
    analyses and core first, then the session and the extraction record)."""
    try:
        from senaite.pfas import batch_method as bm
        return bm.of(batch) or u""
    except Exception:                                       # noqa: BLE001
        return u""


def _extract_data_from_schema(form, schema_fields):
    """A stage's answers from the POSTed form, by its questions' schema
    (stage_form.generic_fields: no question type holds a table)."""
    data = {}
    for field in schema_fields:
        fname = field.get("name")
        if not fname:
            continue
        ftype = field.get("type", "text")
        if ftype == "section":                  # a heading: holds no value
            continue
        if ftype == "choice" and field.get("display") == "checkboxes":
            from senaite.pfas.logbook_schema import OPTION_PARAM
            data[fname] = [o.get("value") for i, o in enumerate(field.get("options") or [])
                           if isinstance(o, dict) and form.get(OPTION_PARAM % (fname, i))]
            continue
        if ftype == "checkbox":
            data[fname] = form.get(fname) == "yes"
        else:
            data[fname] = form.get(fname, "") or ""
    return data


def _json_or(raw, default):
    try:
        value = json.loads(raw) if raw else default
    except (ValueError, TypeError):
        return default
    return value if isinstance(value, type(default)) else default


def resolve_rows(portal, rows):
    """Each reagent row as the inventory has it now (bench_queue.resolve_rows)."""
    from senaite.pfas.bench_queue import resolve_rows as _resolve
    from senaite.pfas.browser.bench_inventory import item_index
    return _resolve(item_index(portal), rows)


# worksheet uid -> (method id, when resolved, the worksheet's fingerprint).
# Resolving a worksheet's method walks its samples x analyses
# (batch_method.py); the queue did that for every open worksheet on every
# Bench, Run Builder and guide load (226 worksheets: 18 s on a first load,
# again whenever a timed cache ran out). A worksheet's method changes only
# when the worksheet or its extraction record does, so the answer is kept
# while neither has changed; an hour is the limit for a change made
# elsewhere (a client Batch's own method). "No method yet" is looked up
# again on the next load, so a method given meanwhile shows at once.
_METHOD_CACHE = {}
METHOD_CACHE_SECONDS = 3600


def _fingerprint(batch):
    """When the worksheet and its stored records (its annotations) last changed."""
    ann = getattr(batch, "__annotations__", None)
    return (getattr(batch, "_p_mtime", None), getattr(ann, "_p_mtime", None))


def queue_method_id(batch, request):
    import time
    from bika.lims import api
    uid, fp = api.get_uid(batch), _fingerprint(batch)
    hit = _METHOD_CACHE.get(uid)
    if hit is not None and hit[2] == fp and time.time() - hit[1] < METHOD_CACHE_SECONDS:
        return hit[0]
    method_id = batch_method_id(batch, request)
    if method_id:                         # "no method yet" is looked up again
        _METHOD_CACHE[uid] = (method_id, time.time(), fp)
    return method_id


def extraction_queue(portal, request):
    """[{id, uid, title, method_id, method_label, state...}] for every open
    extraction batch -- the WORKSHEET -- oldest first:
    the Bench landing's queue and the guide's picker. Built once per request
    (the Bench page asked for it twice)."""
    other = getattr(request, "other", None)
    if isinstance(other, dict) and "_pfas_extraction_queue" in other:
        return other["_pfas_extraction_queue"]
    rows = _extraction_queue(portal, request)
    if isinstance(other, dict):
        other["_pfas_extraction_queue"] = rows
    return rows


def _extraction_queue(portal, request):
    from senaite.pfas.doc_fields import utext
    from bika.lims import api
    from senaite.pfas import extraction_batch, retired
    from senaite.pfas.bench_queue import extraction_state
    from senaite.pfas.method_profile_store import get_profile
    rows, seen = [], set()
    for brain in api.search({"portal_type": "Worksheet", "review_state": "open"},
                            "senaite_catalog_worksheet"):
        try:
            batch = brain.getObject()
        except Exception:                                   # noqa: BLE001
            continue
        uid = api.get_uid(batch)
        if uid in seen or api.get_review_status(batch) not in ("open",):
            continue
        if retired.is_retired(batch):
            continue
        seen.add(uid)
        session = _load_session(batch)
        method_id = queue_method_id(batch, request)       # core first (batch_method.py)
        profile = get_profile(portal, method_id) if method_id else {}
        from senaite.pfas.stage_plan import stages_for
        orders = [s.get("order") for s in stages_for(session, profile)]
        has_samples = _has_samples(batch)
        state = extraction_state(session, orders, has_samples)
        client = extraction_batch.linked_batch(batch)
        title = batch.getId() + (u" \u00b7 " + utext(client.Title()) if client is not None else u"")
        rows.append(dict(state, id=batch.getId(), uid=uid, title=title,
                         method_id=method_id,
                         method_label=profile.get("display_name") or method_id or u"",
                         analyst=session.get("analyst") or u"",
                         finalized=bool(session.get("finalized")),
                         created=_created_day(batch), url=batch.absolute_url(),
                         can_remove=(not has_samples and _may_remove(batch))))
    from senaite.pfas.bench_queue import QUEUE_ORDER
    rows.sort(key=lambda r: (QUEUE_ORDER.get(r["state"], 4), r["created"], r["id"]))
    return rows


def _entry_for(session, nom):
    """How the amount is entered in this session (extraction_stage.entry_for)."""
    from senaite.pfas import extraction_stage
    return extraction_stage.entry_for(session, nom)


def _has_samples(batch):
    """Whether a worksheet holds any analysis (core's own test for an empty
    worksheet); an object that is not a worksheet is taken to hold some."""
    raw = getattr(batch, "getRawAnalyses", None)
    try:
        return bool(raw()) if callable(raw) else True
    except Exception:                                       # noqa: BLE001
        return True


def _may_remove(batch):
    """Whether core's workflow lets this user remove the worksheet (its
    "remove" transition: an empty worksheet and the permission)."""
    from bika.lims.workflow import isTransitionAllowed
    try:
        return bool(isTransitionAllowed(batch, "remove"))
    except Exception:                                       # noqa: BLE001
        return False


def _created_day(batch):
    """The day a batch was created as the queue shows it, "YYYY-MM-DD": the
    laboratory's day while the zone converts, the stored text's otherwise."""
    from senaite.pfas import lab_time
    created = getattr(batch, "created", lambda: "")()
    return lab_time.show(created, "utc", u"%Y-%m-%d") if created else u""


def _media_present(token, static_dir=None):
    """False for a stage animation taken from the shipped library whose file is not
    there: such a stage draws no animation frame. An uploaded image is served by its
    own view and a stage with none has nothing to draw."""
    import os
    token = (token or u"").strip()
    if not token.startswith(u"lib:"):
        return bool(token)
    name = token[len(u"lib:"):]
    folder = static_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "labgifs")
    return bool(name) and os.path.isfile(os.path.join(folder, name + ".gif"))


def _utcnow():
    return datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def _extraction_date(started_at):
    """The Extraction Log date of a guided extraction: the laboratory's
    calendar day of its UTC start, "YYYY-MM-DD"; "" when there is none."""
    from senaite.pfas import lab_time
    day = lab_time.lab_date(started_at, "utc")
    return day.isoformat() if day else ""


# ── View ──────────────────────────────────────────────────────────────────────

class PFASExtractionGuideView(QueueList, ViewHelpers, BrowserView):
    """Stage-by-stage guided extraction for PFAS analyses."""

    template = ViewPageTemplateFile("templates/extraction_guide.pt")
    _stage_template = ViewPageTemplateFile("templates/extraction_stage_macros.pt")
    QUEUE_VIEW = u"@@pfas-extraction-guide"

    def __call__(self):
        from senaite.pfas.browser.perms import refuse_reader_post
        flatten_form(self.request)
        refused = refuse_reader_post(self.context, self.request)
        if refused is not None:
            return refused
        action = self.request.form.get("action", "")
        if self.request.method == "POST":
            if action == "start":
                return self._handle_start()
            if action == "complete_stage":
                return self._handle_complete_stage()
            if action == "save_pedigree":
                return self._handle_save_pedigree()
            if action == "prepare_solution":
                return self._handle_prepare_solution()
            if action == "update_reagent_status":
                return self._handle_reagent_status()
            if action == "finalize":
                return self._handle_finalize()
            if action == "receive_lot":
                return self._handle_receive_lot()
            if action == "make_dilution":
                return self._handle_make_dilution()
            if action == "log_dilution":
                return self._handle_log_dilution()
            if action == "reopen_stage":
                return self._handle_reopen_stage()
        return self.template()

    def read_only(self):
        """The guide drawn view-only (the inspector reading it): no Start,
        Complete, Reopen, Finalise or dilution, the stage's fields locked."""
        from senaite.pfas.browser.perms import reads_only
        return reads_only(self.context)

    # ── Context helpers ──────────────────────────────────────────────────────

    def ok_msg(self):
        return self.request.form.get("ok", "").replace("+", " ")

    def error_msg(self):
        return self.request.form.get("error", "").replace("+", " ")

    def _self_url(self):
        return "{0}/@@pfas-extraction-guide".format(self.context.absolute_url())

    # ── Batch resolution ─────────────────────────────────────────────────────

    def _get_batch(self):
        """The extraction batch: the worksheet. An older link
        to a client Batch is followed to its worksheet (extraction_batch.home)."""
        from senaite.pfas import extraction_batch
        uid = self.request.form.get("batch_uid", "")
        if not uid:
            # opened under a worksheet's (or a batch's) own address: that one
            if getattr(self.context, "portal_type", "") in ("Worksheet", "Batch"):
                return extraction_batch.home(self.context)
            return None
        catalog = getToolByName(self.context, "uid_catalog")
        brains = catalog(UID=uid)
        if brains:
            try:
                return extraction_batch.home(brains[0].getObject())
            except Exception:
                pass
        return None

    def batch_uid(self):
        b = self._get_batch()
        return b.UID() if b is not None else self.request.form.get("batch_uid", "")

    def batch_method_id(self):
        """Preselected on the start screen: the batch already has a method."""
        b = self._get_batch()
        return batch_method_id(b, self.request) if b else u""

    def current_user_name(self):
        """The logged-in chemist -- the start screen's default analyst."""
        try:
            user = self.context.portal_membership.getAuthenticatedMember()
            return user.getProperty("fullname") or user.getId()
        except Exception:                                   # noqa: BLE001
            return u""

    def batch_choices(self):
        """No batch chosen: the page of open batches to pick from."""
        return self.queue_rows()

    def has_samples(self):
        """Whether the chosen worksheet holds any sample."""
        b = self._get_batch()
        return b is None or _has_samples(b)

    def batch_title(self):
        from senaite.pfas.doc_fields import utext
        from senaite.pfas import extraction_batch
        b = self._get_batch()
        if b is None:
            return ""
        client = extraction_batch.linked_batch(b) if extraction_batch.is_worksheet(b) else None
        return b.getId() + (u" \u00b7 " + utext(client.Title()) if client is not None else u"")

    def batch_url(self):
        b = self._get_batch()
        return b.absolute_url() if b else self.portal_url()

    # ── Session data ─────────────────────────────────────────────────────────

    def session(self):
        b = self._get_batch()
        if not b:
            return {}
        return _load_session(b)

    def session_json(self):
        return script_json(self.session())

    # ── Method profile + stages ───────────────────────────────────────────────

    def _method_id(self):
        """The batch's method by the ONE resolver (core first); an extraction session started under another method is a
        conflict, shown (method_conflicts), never silently followed."""
        b = self._get_batch()
        mid = batch_method_id(b, self.request) if b is not None else u""
        # no stand-in method: with none resolved the page shows no stages and
        # the start form asks for one
        return mid or self.session().get("method_id") or self.request.form.get("method_id") or u""

    def method_conflicts(self):
        """[(source, method)] that disagree with the batch's method."""
        b = self._get_batch()
        if b is None:
            return []
        from senaite.pfas import batch_method as bm
        return bm.resolve(b)[1]

    def method_profile(self):
        mid = self._method_id()
        return get_profile(self._portal(), mid) if mid else {}

    def extraction_stages(self):
        """The stages this extraction follows: the plan the session took when
        it started (stage_plan), else the method's stages now."""
        from senaite.pfas.stage_plan import stages_for
        return stages_for(self.session(), self.method_profile())

    def plan_notes(self):
        """What changed in the method's stages since this extraction
        started; the extraction keeps its own plan."""
        from senaite.pfas.stage_plan import drift, form_of
        if form_of(self.session()) is not None:
            return []
        try:
            return drift(self.session(), self.method_profile())
        except Exception:                                   # noqa: BLE001
            return []

    def plan_revision(self):
        """The method revision this extraction was started under, as text."""
        from senaite.pfas.stage_plan import revision_of, has_plan
        sess = self.session()
        if not has_plan(sess):
            return u""
        rev, _fp = revision_of(sess)
        if rev is not None:
            return u"r" + _revision_text(rev)
        return u"not issued" if not (sess.get("plan") or {}).get("backfilled") else u"not recorded"

    def _take_plan(self, method_id, matrix=None, profile=None):
        """The plan a new session starts with. A method with an issued form
        pins its revision in force: the form's stages with the method's facts,
        the locks the results need and the stages its solvent channels name.
        Any other method takes its stages now. Both carry the method revision
        in force, by its major.sub label (unissued changes are marked)."""
        from senaite.pfas import extraction_forms as ef
        from senaite.pfas import form_definition as fd
        from senaite.pfas import result_inputs
        from senaite.pfas import stage_plan
        portal = self._portal()
        own = get_profile(portal, method_id) if method_id else {}
        profile = profile if profile is not None else own
        rev, fp = None, u""
        try:
            from senaite.pfas import method_revisions as mr
            from senaite.pfas.qc.rules import method_toggles
            fp = mr.fingerprint(own, method_toggles(own, method_id))
            st = mr.status(mr.records(portal, method_id), mr.fingerprints(own, method_toggles(own, method_id)))
            rev = st.get("label") if not st.get("unissued") else None
        except Exception as exc:                            # noqa: BLE001
            logger.warning("plan revision for %s: %s", method_id, exc)
        revision = ef.in_force(portal, method_id) if method_id else None
        if revision is None:
            return stage_plan.take(own, method_id, rev, fp, _utcnow())
        stages = fd.merge_facts(fd.plan_stages(revision["definition"]),
                                (profile or {}).get("extraction_stages") or [],
                                ef.composed_renames(portal, method_id))
        locks = result_inputs.needed(profile, matrix)
        channels = stage_plan.channel_stages_for(stages, (profile or {}).get("solvent_channels") or [])
        return stage_plan.take_form(method_id, rev, fp, _utcnow(), revision["form"], revision["rev"],
                                    revision["fingerprint"], stages, locks, channels)

    def _start_refusal(self, method_id, matrix, profile):
        """Why a method with an issued form cannot start an extraction, or
        None. A method with no issued revision is never refused here."""
        from senaite.pfas import extraction_forms as ef
        from senaite.pfas import form_definition as fd
        from senaite.pfas import result_inputs
        from senaite.pfas.doc_fields import utext
        portal = self._portal()
        try:
            entry = ef.read_entry(portal, method_id)
            revision = ef.in_force(portal, method_id)
        except ef.FormUnreadable:
            return u"This extraction can't start, because the extraction form of this method can't be read."
        if entry is None or not ef.ever_issued(entry):
            return None
        why = ef.archived_refusal(portal, method_id)
        if why:
            return why
        if revision is None:
            return None
        from senaite.pfas import extraction_form_signing as signing
        if signing.signature_state(portal, entry, revision["rev"]).get("state") != u"valid":
            return u"%s has no valid issue signature. Issue a new revision." % fd.revision_words(
                revision["form"], revision["rev"])
        why = ef.widened_refusal(portal, method_id, profile, u"start")
        if why:
            return why
        for need in result_inputs.prerequisites(profile, matrix):
            return u"This extraction can't start, because %s." % utext(need)
        return None

    def _start_context(self, b, method_id):
        """(matrix, profile) a Start of this method on the worksheet runs to."""
        from senaite.pfas import project_specs
        try:
            matrix = (self._batch_samples(b) or [{}])[0].get("matrix") or u""
        except Exception as exc:                            # noqa: BLE001
            logger.warning("matrix at start: %s", exc)
            matrix = u""
        profile = project_specs.profile_for_batch(self._portal(), b, method_id, matrix or None) or {}
        return matrix, profile

    def method_refusals(self):
        """{method id: words} for each offered method a Start would refuse."""
        b = self._get_batch()
        out = {}
        if b is None:
            return out
        for mid, _label in self.available_methods():
            matrix, profile = self._start_context(b, mid)
            why = self._start_refusal(mid, matrix, profile)
            if why:
                out[mid] = why
        return out

    def session_unreadable(self):
        b = self._get_batch()
        return b is not None and not _session_readable(b)

    def session_words(self):
        return (u"The extraction record of this worksheet cannot be read. "
                u"Tell the Lab Manager.") if self.session_unreadable() else u""

    def current_stage_order(self):
        sess = self.session()
        if sess.get("reopened") is not None:          # a stage being corrected
            return int(sess["reopened"])
        return int(sess.get("current_stage", 1))

    # ── What the page shows: edit / view a completed stage / review ─────────

    def _orders(self):
        return [s.get("order", 0) for s in self.extraction_stages()]

    def view_order(self):
        try:
            return int(self.request.form.get("stage") or "")
        except (TypeError, ValueError):
            return None

    def mode(self):
        from senaite.pfas.extraction_review import mode
        return mode(self.session(), self._orders(), self.view_order())

    def viewed_stage(self):
        """The completed stage shown read-only (?stage=N), as summarised."""
        from senaite.pfas.extraction_review import stage_summary
        n = self.view_order()
        st = ([s for s in self.extraction_stages() if s.get("order") == n] or [{}])[0]
        return stage_summary(n, st.get("name"),
                             (self.session().get("stages") or {}).get(u"%s" % n), st)

    def review_data(self):
        """Every stage as recorded, and above them what was measured: the
        Extracted, pH and chlorine tables and the accepted range used, read
        from the rows and members in force as Data Review reads them."""
        from senaite.pfas import extraction_batch as eb
        from senaite.pfas.extraction_review import review, review_tables
        from senaite.pfas.logbook_schema import active_rows
        out = review(self.session(), self.extraction_stages())
        b = self._get_batch()
        members, log = [], {}
        if b is not None:
            members = eb.members_in_force(b)
            log = self._samples_log(b)
            log["samples"] = eb.samples_in_force(b, active_rows(log.get("samples") or []))
        out.update(review_tables(self.session(), self.extraction_stages(), members, log))
        return out

    def per_sample_text(self, row):
        """What one sample used of a lot row: "5 mL", empty when none was recorded."""
        from senaite.pfas.extraction_review import per_sample_text
        return per_sample_text(row)

    def project_button(self):
        """{"label": the project's code, "url"} of the worksheet's project, None
        when its client Batch names none."""
        from bika.lims import api
        from senaite.pfas import extraction_batch as eb, project_ref
        b = self._get_batch()
        if b is None:
            return None
        return project_ref.button(self.portal_url(), project_ref.get_project(api.get_portal(), eb.linked_batch(b)))

    def stage_url(self, order=None):
        base = u"{0}?batch_uid={1}".format(self._self_url(), self.batch_uid())
        return base + (u"&stage={0}".format(order) if order is not None else u"")

    def current_stage(self):
        order = self.current_stage_order()
        for s in self.extraction_stages():
            if s.get("order") == order:
                return s
        return {}

    def stage_media_url(self, stage):
        """URL of this stage's action GIF/photo, or "" if none.

        Stages are plain dicts loaded from the method profile and existing
        saved profiles predate this key (get_profile back-fills top-level keys
        only), so always read it with a default.
        """
        from senaite.pfas.browser.logbook_media import media_src
        token = (stage or {}).get("media")
        if not _media_present(token):
            return ""
        return media_src(self.portal_url(), token)

    def stage_status(self, stage):
        """Return 'done', 'active', or 'pending'."""
        order = stage.get("order", 0)
        current = self.current_stage_order()
        sess = self.session()
        if sess.get("reopened") is not None and order == current:
            return "active"                   # being corrected
        if str(order) in (sess.get("stages") or {}):
            return "done"
        if order == current:
            return "active"
        return "pending"

    def completed_stages(self):
        return self.session().get("stages", {})

    def is_finalized(self):
        return bool(self.session().get("finalized", False))

    def finalised_gap(self):
        """For an extraction finalised with planned stages missing (finalised
        before Finalise refused that), which: "stages 3 Concentration and 5
        Reconstitution not recorded"; "" when every planned stage is
        recorded."""
        from senaite.pfas import batch_record as br
        from senaite.pfas.extraction_review import review
        rows = review(self.session(), self.extraction_stages())["stages"]
        return br.not_recorded_note(br.missing_stages({"parts": {"stages": rows}}))

    def finalize_esig(self):
        """The sign dialog of Finalise: the worksheet's record, the method
        revision it is kept under and the extraction's hash as it stands."""
        from senaite.pfas import batch_record as br
        from senaite.pfas.browser import extraction_pdf
        from senaite.pfas.browser.perms import signed_in_name
        from senaite.pfas.esig import signing
        from ZODB.POSException import ConflictError
        b = self._get_batch()
        record, prefix = {}, u""
        try:
            record = extraction_pdf.record_for(b, self.request) if b is not None else {}
            prefix = br.extraction_hash(record)[:12] if record else u""
        except ConflictError:
            raise
        except Exception:                                   # noqa: BLE001
            # shown only: Finalise reads the record again and refuses there
            logger.warning("finalise dialog: the record of %s could not be read",
                           getattr(b, "getId", lambda: u"?")(), exc_info=True)
        return {"record": record.get("worksheet") or (b.getId() if b is not None else u""),
                "revision": _revision_text(record.get("revision")), "hash_prefix": prefix,
                "meaning_label": signing.meaning_label("preparer"),
                "signer_name": signed_in_name(self.context), "action": u"finalize",
                "form_id": u"egFinalizeForm"}

    def form_line(self):
        """The Form line of the Finalise dialog: the form the stages were
        taken from, or that none was issued."""
        from senaite.pfas import stage_plan
        return stage_plan.form_words(self.session())

    def total_stages(self):
        return len(self.extraction_stages())

    def progress_pct(self):
        total = self.total_stages()
        if not total:
            return 0
        done = len(self.completed_stages())
        # float: under Python 2 `done / total` is integer division, so the
        # bar read 0 % until the last stage
        return int(round(100.0 * done / total))

    # ── Reagent inventory lookup for stage reagents ───────────────────────────

    def stage_lots_json(self):
        """The current stage's lot picker: every usable lot (reagents and
        prepared standards) and, per reagent role, the suggested lots and the
        one to preselect ("Bench phase 2")."""
        from senaite.pfas import lab_time
        from senaite.pfas.bench_queue import default_pick, suggested, LOT_STATUS_CHOICES
        from senaite.pfas.bench_queue import lot_groups as bench_queue_groups
        from senaite.pfas.browser.bench_inventory import usable_lots, role_picks
        portal = self._portal()
        lots = usable_lots(portal, lab_time.today())
        picks = role_picks(portal, self.session().get("method_id", ""))

        def key(it):
            return u"{0}:{1}".format(it["kind"], it["uid"])
        roles = {}
        stage = self.current_stage()
        spe = self._spe_roles(stage)
        role_order = list(stage.get("reagent_roles", [])) + [r["role"] for r in spe]
        for role in role_order + list(stage.get("consumables") or []):
            rem = picks.get(role)
            pick = default_pick(lots, role, rem)
            roles[role] = {"suggested": [key(i) for i in suggested(lots, role, rem)],
                           "default": key(pick) if pick else u""}
        # a study part made in a reference sample: its lot, offered and
        # preselected at the first stage, so its use reaches the usage ledger
        ref = self._study_reference()
        orders = [st.get("order") for st in self.extraction_stages()]
        if ref and orders and stage.get("order") == min(orders) and ref["role"] not in roles:
            role_order.append(ref["role"])
            have = ref["key"] in [key(i) for i in lots]
            roles[ref["role"]] = {"suggested": [ref["key"]] if have else [], "default": ref["key"] if have else u""}
        slim = [{"key": key(i), "kind": i["kind"], "kind_label": i["kind_label"],
                 "uid": i["uid"], "name": i["name"], "lot": i["lot_number"],
                 "expiry": i["expiry"], "status": i["status"], "barcode": i["barcode"],
                 "cat_number": i["cat_number"], "left": i.get("remaining_text") or u"",
                 "unit": i.get("quantity_unit") or u""}
                for i in sorted(lots, key=lambda i: (i["name"].lower(), i["lot_number"]))]
        from senaite.pfas import extraction_stage, icons
        b = self._get_batch()
        rows = self._form_rows(b) if b is not None else []
        matrix = (rows[0].get("matrix") if rows else u"") or u""
        listed = role_order + list(stage.get("consumables") or [])
        quantities, not_used, per_sample = extraction_stage.lot_quantities(stage, listed, matrix)
        groups = dict((role, bench_queue_groups(lots, role, picks.get(role))) for role in listed)
        return script_json({"lots": slim, "roles": roles,
                           "role_order": role_order,
                           "consumable_order": list(stage.get("consumables") or []),
                           "quantities": quantities, "members": len(rows), "matrix": matrix,
                           "groups": groups, "not_used": not_used, "per_sample": per_sample,
                           "status_choices": [list(c) for c in LOT_STATUS_CHOICES],
                           "status_icons": extraction_stage.lot_status_icons(),
                           "icons": {"not-used": icons.tip("not-used", u"Not used"),
                                     "src-method": icons.tip("src-method", u"From the method"),
                                     "src-changed": icons.tip("src-changed", u"Changed")}})

    def _study_reference(self):
        """The reference-sample lot this worksheet's study part asks for
        (study_runs.extraction_role), or None."""
        from senaite.pfas import study_runs as sru
        b = self._get_batch()
        try:
            return sru.extraction_role(sru.load_run(b)) if b is not None else None
        except Exception as exc:                            # noqa: BLE001
            logger.warning("study reference: %s", exc)
            return None

    # ── Pedigree ──────────────────────────────────────────────────────────────

    def pedigree(self):
        return self.session().get("pedigree", {})

    def pedigree_json(self):
        return script_json(self.pedigree())

    # ── Available methods for start form ─────────────────────────────────────

    def available_methods(self):
        """The lab's LIVE method profiles with extraction stages (the built-in
        defaults missed a method made in the wizard)."""
        from senaite.pfas.method_profile_store import get_profile, list_method_ids
        portal = self._portal()
        out = []
        for mid in sorted(list_method_ids(portal)):
            p = get_profile(portal, mid)
            if p.get("extraction_stages") or self._has_issued_form(portal, mid):
                out.append((mid, p.get("display_name", mid)))
        return out

    def _has_issued_form(self, portal, method_id):
        from senaite.pfas import extraction_forms as ef
        try:
            return ef.ever_issued(ef.read_entry(portal, method_id))
        except ef.FormUnreadable:
            return True

    # ── PDF and label URLs ────────────────────────────────────────────────────

    def pdf_url(self):
        return "{0}/@@pfas-extraction-pdf?batch_uid={1}".format(
            self.portal_url(), self.batch_uid())

    def label_url(self):
        return "{0}/@@pfas-label".format(self.portal_url())

    # ── Action handlers ───────────────────────────────────────────────────────

    def _handle_start(self):
        b = self._get_batch()
        if not b:
            url = "{0}?error=Worksheet+not+found".format(self._self_url())
            return self._redirect(url)
        if _session_started(b):
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(),
                quote_plus(u"An extraction is already started on this worksheet.".encode("utf-8"))))
        from senaite.pfas.bench_queue import start_refusal
        why = start_refusal(_has_samples(b))
        if why:
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(why.encode("utf-8"))))
        method_id = (self.request.form.get("method_id", "").strip()
                     or batch_method_id(b, self.request))
        from senaite.pfas import configured_methods as cm
        try:
            cm.resolve(method_id, cm.ids(self._portal()), u"the extraction")
        except cm.MethodUnresolved as exc:
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(u"{0}".format(exc).encode("utf-8"))))
        matrix, profile = self._start_context(b, method_id)
        why = self._start_refusal(method_id, matrix, profile)
        if why:
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(why.encode("utf-8"))))
        analyst = self.request.form.get("analyst", "").strip() or self.current_user_name()
        data = {
            "method_id":     method_id,
            "started_at":    _utcnow(),
            "analyst":       analyst,
            "current_stage": 1,
            "stages":        {},
            "pedigree":      {},
            "finalized":     False,
            "plan":          self._take_plan(method_id, matrix, profile),
        }
        # how the volume is measured is the worksheet matrix's setting at
        # the start; a setting changed later never moves it
        measured_by = self._start_measured_by(b, method_id)
        if measured_by:
            data["measured_by"] = measured_by
        _save_session(b, data)
        url = "{0}?batch_uid={1}&ok=Extraction+session+started".format(
            self._self_url(), b.UID())
        return self._redirect(url)

    def _start_measured_by(self, b, method_id):
        """The worksheet matrix's "measured by" in the method's profile, else u""."""
        from senaite.pfas import amount_checks
        try:
            matrix = (self._batch_samples(b) or [{}])[0].get("matrix") or u""
            nom = amount_checks.nominal(get_profile(self._portal(), method_id), matrix)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("measured by at start: %s", exc)
            return u""
        return (nom or {}).get("measured_by") or u""

    def _spe_roles(self, stage_def):
        """The method's automated SPE solvent channels used at this stage, as
        picker roles (run_lots.spe_roles)."""
        from senaite.pfas import run_lots as rl
        from senaite.pfas import stage_plan
        from senaite.pfas.method_profile_sections import solvent_channels
        prof = get_profile(self._portal(), self.session().get("method_id", "") or self._method_id() or "")
        channels = solvent_channels(prof or {}, u"spe")
        sess = self.session()
        if stage_plan.form_of(sess) is not None:
            # a pinned plan asks each channel at the stage id it was pinned to
            here = (stage_def or {}).get("id")
            roles = []
            for c in channels:
                if here and stage_plan.channel_stage(sess, c.get("stage")) == here:
                    roles += rl.spe_roles([c], c.get("stage"))
            return roles
        return rl.spe_roles(channels, (stage_def or {}).get("order"))

    def _handle_complete_stage(self):
        b = self._get_batch()
        if not b:
            return self._redirect("{0}?error=Worksheet+not+found".format(self._self_url()))
        sess = _load_session(b)
        f = self.request.form
        stage_order = f.get("stage_order", "").strip()

        try:
            reagents = json_list(f, "reagents_json", "reagent rows")
        except ValueError as exc:
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(u"{0}".format(exc).encode("utf-8"))))

        # The inventory is the record: a row naming a lot takes its name, lot
        # number, expiry and status from the inventory as they are NOW, never
        # from what the browser sent (a typed or stale expiry is not evidence).
        reagents = resolve_rows(self._portal(), reagents)
        from senaite.pfas import extraction_stage as _es
        _rows_all = self._form_rows(b)
        matrix_lots = (_rows_all[0].get("matrix") if _rows_all else u"") or u""

        # DB4: an empty role, or a lot not from the
        # inventory or not usable, may go ahead only with a deviation note.
        # A balance without a passed verification on the day may not go ahead
        # at all: no note unlocks it. Either way nothing is
        # changed -- but nothing the chemist entered is thrown away either:
        # the stage is kept as a draft and the page reopens on it.
        from senaite.pfas import lab_time
        from senaite.pfas.bench_queue import balance_blocks, stage_lot_blocks, stage_warnings
        equipment_sns = _json_or(f.get("equipment_sns_json"), {})
        from senaite.pfas.stage_plan import stages_for
        profile_stages = stages_for(sess, get_profile(self._portal(), sess.get("method_id", "")))
        stage_def = ([s for s in profile_stages
                      if u"%s" % s.get("order") == stage_order] or [{}])[0]
        # what each row used: per member, the unit and the total as text; the method's figure kept
        # only when the analyst changed it
        reagents = _es.quantity_rows(reagents, stage_def, matrix_lots, len(_rows_all))
        # a correction is judged on the day the stage was first done, the day
        # the sample was weighed -- not the day the correction is typed; a
        # lot's expiry is judged on that day too
        from senaite.pfas.extraction_review import done_on, unconfirmed
        # a stage corrected later judges and records each lot's expiry as it
        # was in force on the day the stage was done (lot_extension)
        used_on = done_on((sess.get("stages") or {}).get(str(stage_order)))
        if used_on and used_on != lab_time.today().isoformat():
            from senaite.pfas.browser.prepared_standards import lot_in_force
            for r in reagents:
                if r.get("from_inventory") and r.get("inventory_uid"):
                    r["expiry"] = lot_in_force(self._portal(), r["inventory_uid"], used_on)
        warnings = stage_warnings(reagents, done_on((sess.get("stages") or {}).get(str(stage_order)))
                                  or lab_time.today())
        from senaite.pfas.bench_queue import quantity_warnings
        warnings += quantity_warnings(reagents, stage_def, matrix_lots)
        blocks = balance_blocks(self._balance_checks(
            stage_def, equipment_sns,
            done_on((sess.get("stages") or {}).get(str(stage_order))) or None, matrix=matrix_lots))
        locked = self._locked_manifold(stage_def, matrix_lots)
        if locked:
            # the manifold is the worksheet's: whatever the form posted, the stage records it
            from senaite.pfas.bench_queue import SPE_MANIFOLD, listed_labels
            equipment_sns = dict(equipment_sns)
            for label in listed_labels(stage_def, matrix_lots, SPE_MANIFOLD):
                equipment_sns[label] = locked
        # the stage's own questions (stage_form): a missing or out-of-rule
        # answer stops the stage like an unverified balance
        answers, answer_problems = self._answers_from_form(stage_def)
        # a lot not in the inventory traces to nothing: no note unlocks it
        lot_problems = stage_lot_blocks(reagents)
        from senaite.pfas.bench_queue import named_blocks
        named_problems = named_blocks(self._named_entries(stage_def), equipment_sns)
        plain_problems = self._plain_blocks(stage_def, equipment_sns, matrix_lots,
                                            done_on((sess.get("stages") or {}).get(str(stage_order))) or None)
        blocks = list(blocks) + answer_problems + lot_problems + named_problems + plain_problems
        # the automated SPE system's solvent channels at this stage: one lot
        # each, in date on the extraction date (run_lots.py); no note unlocks it
        from senaite.pfas import run_lots as rl
        from senaite.pfas.browser.bench_inventory import inventory_items
        spe = self._spe_roles(stage_def)
        if spe:
            lots = dict((u"%s:%s" % (i["kind"], i["uid"]), i) for i in inventory_items(self._portal()))
            blocks += rl.problems(rl.chosen_from_rows(reagents, spe),
                                  [(r["slot"], r["label"]) for r in spe], lots,
                                  done_on((sess.get("stages") or {}).get(str(stage_order))) or lab_time.today().isoformat())
        # the checks the stage asks to be ticked (stage editor: confirmations)
        # one field per check (flatten_form keeps only the first of a list)
        checks = [c for c in stage_def.get("confirmations") or [] if (c or u"").strip()]
        confirmed = [c for i, c in enumerate(checks) if f.get("confirmed_%d" % i)]
        warnings += [u"Not confirmed: %s" % c for c in unconfirmed(stage_def, confirmed)]
        # per-sample amount / final volume (the extraction record's samples rows)
        from senaite.pfas import member_record, sample_table
        sample_col = sample_table.capture_column(stage_def)
        sample_edits = _json_or(f.get("samples_json"), []) if sample_col else []
        # the values typed per member (member_record), Readings included
        posted = [e for e in _json_or(f.get("members_json"), []) if isinstance(e, dict)]
        from senaite.pfas import extraction_stage, stage_plan, stage_quantities
        form_drawn = stage_plan.form_of(sess) is not None and extraction_stage.has_layout(stage_def)
        member_refusals, member_notes, results_keys = [], [], set()
        unit_refusals, entered, read_spec = [], [], {}
        slips, confirmed_held, portion_taken = [], None, u""
        previous_stage = (sess.get("stages") or {}).get(str(stage_order)) or {}
        if form_drawn:
            # a form-drawn table posts the capture with the per-sample columns
            capture, posted = extraction_stage.split_capture(
                [dict(e, sample_id=(e.get("sample_id") or u"").strip()) for e in posted])
            # a reading read with an instrument is brought to the unit the method expects
            # before it is judged; another dimension is refused, naming both units
            rows_units = dict((r["sample_id"], r.get("unit") or u"") for r in self._form_rows(b))
            read_spec = extraction_stage.read_spec(stage_def, rows_units)
            if read_spec:
                both, unit_refusals, entered = member_record.converted(capture + posted, read_spec)
                capture, posted = extraction_stage.split_capture(both)
            if sample_col:
                sample_edits = extraction_stage.sample_edits(capture, sample_col)
            results_keys = set(l.get("key") for l in stage_plan.locks_of(sess) or []
                               if l.get("class") == u"results")
        prefills = extraction_stage.is_prefills(stage_def, self._form_rows(b)) if form_drawn else {}
        member_edits = member_record.of_stage(extraction_stage.with_methods(posted, prefills))
        if form_drawn:
            from senaite.pfas.method_profile_sections import bench_checks
            rows_now = self._form_rows(b)
            profile_now = self.method_profile()
            member_refusals, member_notes = extraction_stage.member_verdicts(
                stage_def, member_edits, dict((r["sample_id"], r["role"]) for r in rows_now),
                dict((r["sample_id"], r["matrix"]) for r in rows_now),
                lambda matrix: bench_checks(profile_now, matrix)["ph"])
            member_refusals = unit_refusals + member_refusals
            if sample_col in (sample_table.AMOUNT, sample_table.FINAL_VOLUME):
                # every amount, however entered, and every final volume is judged against what the
                # stage froze; a slip is corrected or confirmed with the one note, and a refused
                # unit is said once
                field = u"amount" if sample_col == sample_table.AMOUNT else u"final_volume"
                matrices = dict((r["sample_id"], r["matrix"]) for r in rows_now)
                if field == u"amount":
                    skipped = set(r["sample_id"] for r in rows_now if r.get("no_portion"))
                    sample_edits = [e for e in sample_edits if e["sample_id"] not in skipped]
                    frozen_amount = (previous_stage.get("criteria") or {}).get("amount")
                    noms = dict((sid, self._frozen_nominal(frozen_amount, profile_now, m, sess))
                                for sid, m in matrices.items())
                    if u"amount" not in read_spec:
                        sample_edits, amount_blocks = self._amount_edits_by_matrix(
                            sample_edits, matrices, noms, stage_def, sess)
                        member_refusals += amount_blocks
                        if self._amount_entry(rows_now) == u"mass" and sample_edits:
                            taken = (f.get("portion_taken") or u"").strip()
                            portion_taken = taken
                            if extraction_stage.portion_block(taken):
                                member_refusals.append(extraction_stage.portion_block(taken))
                held = self._samples_log(b).get("member_values")
                analyst_now = (f.get("stage_analyst") or sess.get("analyst") or u"").strip()
                # a note confirms only the value it was typed against: the slips kept with the draft
                notes_typed = dict((e["sample_id"], f.get("slip_note__%s" % e["sample_id"]) or u"")
                                   for e in sample_edits)
                held, why = extraction_stage.slip_confirmations(
                    sample_edits, notes_typed, self.stage_draft().get("slips"), held, analyst_now, _utcnow(),
                    field=field)
                if any(n.strip() for n in notes_typed.values()):
                    confirmed_held = held
                member_refusals += why
                skip = extraction_stage.unit_refused(unit_refusals, [e["sample_id"] for e in sample_edits])
                if field == u"amount":
                    more, member_notes2, slips = extraction_stage.amount_verdicts(sample_edits, noms, held, skip)
                else:
                    frozen_volume = (previous_stage.get("criteria") or {}).get("final_volume") or {}
                    target = frozen_volume.get("target") if frozen_volume else \
                        stage_quantities.final_volume_target(stage_def)
                    more, member_notes2, slips = extraction_stage.volume_verdicts(
                        [e for e in sample_edits if e["sample_id"] not in skip], target, held)
                member_refusals += more
                member_notes += member_notes2
            warnings += member_notes
            blocks = list(blocks) + member_refusals
        if sample_col == sample_table.SPE_PORT:
            _manifold, ports = self._manifold_ports(sess, equipment_sns, stage_order)
            warnings += sample_table.port_warnings(sample_edits, ports)
        else:
            what = u"sample amount" if sample_col == sample_table.AMOUNT else u"final extract volume"
            needs = u". Finalise needs it." if (
                u"amount" if sample_col == sample_table.AMOUNT else u"final_volume") in results_keys else u""
            warnings += [u"{0}: no {1} recorded{2}".format(sid, what, needs)
                         for sid in sample_table.missing(None, sample_edits, sample_col)]
        # the processing stage confirms each sample's homogenisation (H-P4):
        # a sample with a method requested and nothing recorded needs a note
        homog = []
        from senaite.pfas.sample_table import processing_stage
        ps = processing_stage(profile_stages)
        if ps is not None and u"%s" % ps.get("order") == stage_order:
            homog = self._homogenisation_rows(b)
            warnings += [r["warning"] for r in homog if r["warning"]]
        deviations = f.get("deviations", "").strip()
        analyst = f.get("stage_analyst", sess.get("analyst", "")).strip()
        if blocks or (warnings and not deviations):
            sess.setdefault("drafts", {})[str(stage_order)] = {
                "saved_at": _utcnow(), "analyst": analyst, "reagents": reagents,
                "equipment_sns": equipment_sns,
                "solutions_prepared": _json_or(f.get("solutions_prepared_json"), []),
                "samples": sample_edits, "members": member_edits,
                "deviations": deviations, "confirmed": confirmed,
                "warnings": warnings, "blocks": blocks, "answers": answers, "slips": slips,
                "portion_taken": portion_taken}
            _save_session(b, sess)
            msg = (u"The stage wasn't completed. %s Your entries are kept." % u" ".join(
                       answer_problems + lot_problems + named_problems + plain_problems + member_refusals)
                   if answer_problems or lot_problems or named_problems or plain_problems or member_refusals else
                   u"The stage wasn't completed. A balance that hasn't passed its check that day "
                   u"can't be used. Record its check under Equipment, or choose "
                   u"a balance that passed. Your entries are kept." if blocks else
                   u"The stage isn't completed yet. Write a deviation note that explains what's "
                   u"listed under Needs a note. Your entries are kept.")
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(msg.encode("utf-8"))))
        (sess.get("drafts") or {}).pop(str(stage_order), None)

        try:
            from senaite.pfas.browser.bench_inventory import remember_picks
            remember_picks(self._portal(), sess.get("method_id", ""), reagents)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("remember_picks: %s", exc)
        try:
            from senaite.pfas.browser.bench_inventory import remember_units
            remember_units(self._portal(), sess.get("method_id", ""), equipment_sns)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("remember_units: %s", exc)

        # a lot's status, set on every row (reagent, standard or consumable) through its own record
        from senaite.pfas.browser.bench_inventory import set_lot_status
        for rg in reagents:
            if rg.get("inventory_uid") and rg.get("new_status"):
                why = set_lot_status(self._portal(), rg.get("kind") or u"reagent", rg["inventory_uid"], rg["new_status"])
                if why:
                    warnings.append(u"The lot status of %s wasn't changed. %s" % (rg.get("role") or rg.get("name") or u"a lot", why))

        stage_data = {
            "completed_at":        _utcnow(),
            "analyst":             analyst,
            "reagents":            reagents,
            "equipment_sns":       equipment_sns,
            "deviations":          deviations,
            "confirmed":           confirmed,       # the stage's checks ticked
            "homogenisation":      homog,           # what was confirmed per sample
            "warnings":            warnings,        # what the note had to explain
            "solutions_prepared":  _json_or(f.get("solutions_prepared_json"), []),
            "answers":             answers,         # the stage's own questions
        }
        stages = sess.setdefault("stages", {})
        # a corrected stage keeps every earlier version and its reason
        previous = stages.get(str(stage_order)) or {}
        if member_edits:
            stage_data["members"] = member_edits
        if entered:
            # what was typed where a reading was converted to the method's unit
            stage_data["entered"] = entered
        if portion_taken:
            stage_data["portion_taken"] = portion_taken
        # judged against what the stage froze when first completed; the live
        # plan's Readings only for a stage that froze none
        from senaite.pfas import extraction_stage
        live_criteria = extraction_stage.reading_criteria(stage_def)
        if form_drawn and sample_col == sample_table.AMOUNT:
            from senaite.pfas import amount_checks
            matrix_now = (self._form_rows(b) or [{}])[0].get("matrix") or u""
            amount_live = amount_checks.criteria(amount_checks.nominal(self.method_profile(), matrix_now), matrix_now)
            if amount_live:
                live_criteria[u"amount"] = amount_live
        if form_drawn and sample_col == sample_table.FINAL_VOLUME:
            target_live = stage_quantities.final_volume_target(stage_def)
            if target_live is not None:
                live_criteria[u"final_volume"] = {"target": target_live, "unit": u"mL"}
        frozen = member_record.frozen(previous, live_criteria)
        if frozen:
            stage_data["criteria"] = frozen
        if previous.get("corrections"):
            stage_data["corrections"] = previous["corrections"]
        stages[str(stage_order)] = stage_data
        sess.pop("reopened", None)
        if (sample_col and sample_edits) or member_edits:
            member_values = member_record.merge(
                confirmed_held if confirmed_held is not None else self._samples_log(b).get("member_values"), member_edits)
            self._save_samples(b, sample_edits if sample_col else [], sample_col, member_values)

        # Advance to the first stage not yet completed (after a correction
        # that may be an earlier one, or none: then the review screen shows)
        from senaite.pfas.extraction_review import next_stage
        upcoming = next_stage([s.get("order", 0) for s in profile_stages], sess)
        sess["current_stage"] = upcoming if upcoming is not None else int(stage_order)

        _save_session(b, sess)
        # Phase 3: the inventory learns where each lot went and how much
        # (inventory_ledger; completing the stage again replaces its rows).
        try:
            from senaite.pfas import inventory_ledger
            from senaite.pfas.browser.bench_inventory import item_index
            units = dict((k, v.get("quantity_unit") or u"")
                         for k, v in item_index(self._portal()).items())
            inventory_ledger.record_stage(
                None, b.UID(), b.getId(), stage_order, stage_def.get("name") or u"",
                reagents, analyst, stage_data["completed_at"], stock_units=units)
        except Exception as exc:                            # noqa: BLE001
            logger.error("usage ledger not written for %s stage %s: %s",
                         b.getId(), stage_order, exc)
        url = "{0}?batch_uid={1}&ok=Stage+completed".format(self._self_url(), b.UID())
        return self._redirect(url)

    def _handle_reopen_stage(self):
        """Reopen a completed stage for correction: the
        previous version is kept with the reason; after finalizing, never."""
        from senaite.pfas.extraction_review import reopen
        b = self._get_batch()
        if not b:
            return self._redirect("{0}?error=Worksheet+not+found".format(self._self_url()))
        try:
            order = int(self.request.form.get("stage_order") or "")
        except (TypeError, ValueError):
            order = None
        sess, why = reopen(_load_session(b), order, self.request.form.get("reason"),
                           self.current_user_name(), _utcnow())
        if why:
            return self._redirect("{0}?batch_uid={1}&stage={2}&error={3}".format(
                self._self_url(), b.UID(), order or u"", quote_plus(why.encode("utf-8"))))
        _save_session(b, sess)
        return self._redirect("{0}?batch_uid={1}&ok={2}".format(
            self._self_url(), b.UID(), quote_plus(u"Stage reopened for correction".encode("utf-8"))))

    def _handle_save_pedigree(self):
        b = self._get_batch()
        if not b:
            return self._redirect("{0}?error=Worksheet+not+found".format(self._self_url()))
        sess = _load_session(b)
        pedigree_json = self.request.form.get("pedigree_json", "{}")
        try:
            pedigree = json.loads(pedigree_json)
        except (ValueError, TypeError):
            pedigree = {}
        sess["pedigree"] = pedigree
        _save_session(b, sess)
        url = "{0}?batch_uid={1}&ok=Pedigree+saved".format(self._self_url(), b.UID())
        return self._redirect(url)

    def _balance_checks(self, stage, equipment_sns, day=None, matrix=None):
        """One entry per balance the stage lists: the serial chosen, the
        registered unit it names (None when none has it) and whether that
        unit passed its verification on `day` (default today; Equipment,
        ISO 17025 \u00a76.4)."""
        from senaite.pfas.bench_queue import listed_labels
        labels = [e for e in listed_labels(stage, matrix) if u"balance" in (e or u"").lower()]
        if not labels:
            return []
        from senaite.pfas import facility_qc as fq
        from senaite.pfas import lab_time
        today = lab_time.today().isoformat()
        day = day or today
        out = []
        for label in labels:
            serial = (equipment_sns.get(label) or u"").strip()
            unit, verified, note = None, False, u""
            if serial and fq is not None:
                try:
                    unit = fq.unit_by_serial(serial)
                    if unit:
                        verified, note = fq.balance_verified_on(unit["id"], day)
                        if day != today:
                            note = note.replace(u"today", u"on %s" % day)
                except Exception as exc:                    # noqa: BLE001
                    logger.warning("balance check %r: %s", serial, exc)
            out.append({"label": label, "serial": serial,
                        "unit_name": (unit.get("name") or serial) if unit else None,
                        "verified": verified, "note": note})
        return out

    def _locked_manifold(self, stage, matrix):
        """The serial of the worksheet's SPE manifold when this stage lists a manifold for
        the matrix, else u""."""
        from senaite.pfas import worksheet_manifold
        from senaite.pfas.bench_queue import SPE_MANIFOLD, listed_labels
        b = self._get_batch()
        if b is None or not listed_labels(stage, matrix, SPE_MANIFOLD):
            return u""
        return worksheet_manifold.stored(b)

    def _plain_blocks(self, stage, equipment_sns, matrix, day=None):
        """Why a unit chosen on an unnamed label cannot be used: the one rule a named item
        is judged by (bench_queue.item_state through pool_state), on the day of the stage."""
        from senaite.pfas import stage_form
        from senaite.pfas.bench_queue import plain_blocks
        from senaite.pfas.pool_state import pool_state
        named = set(l for l, e in zip(stage_form.read_labels(stage), self._named_entries(stage)) if e)
        left = set(stage.get("equipment") or []) - set(self._listed(stage, matrix))
        labels = [l for l in stage_form.read_labels(stage) if l not in named and l not in left]
        try:
            from senaite.pfas import facility_qc as fq
            by_serial = dict(((u.get("serial_number") or u"").strip(), u) for u in fq.list_units(False))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("plain equipment: %s", exc)
            return []
        return plain_blocks(labels, equipment_sns, by_serial, lambda u: pool_state(u, day))

    def _listed(self, stage, matrix):
        from senaite.pfas.bench_queue import listed_labels
        return listed_labels(stage, matrix)

    def _frozen_nominal(self, frozen, profile, matrix, sess):
        """The nominal an amount is judged by: what the stage froze when it was
        first completed, else the method's now. The way the amount is measured
        is what the session pinned."""
        from senaite.pfas import amount_checks
        if frozen and frozen.get("matrix") == matrix and frozen.get("nominal") is not None:
            nom = {"amount": frozen["nominal"], "unit": frozen.get("unit") or u"",
                   "low": frozen.get("low"), "high": frozen.get("high")}
        else:
            nom = amount_checks.nominal(profile, matrix)
        return dict(nom, measured_by=(sess or {}).get("measured_by") or u"") if nom else None

    def _amount_edits_by_matrix(self, sample_edits, matrices, noms, stage_def, sess):
        """(edits, blocks): the amounts turned into what is stored, each by its
        matrix's way of entry; a weighed bottle needs a balance among the
        stage's equipment for that matrix."""
        from senaite.pfas import bench_queue, extraction_stage, stage_quantities
        out, blocks, by = [], [], {}
        for e in sample_edits:
            by.setdefault(matrices.get(e["sample_id"]) or u"", []).append(e)
        for matrix, edits in by.items():
            nom = dict(noms.get(edits[0]["sample_id"]) or {}, measured_by=(sess or {}).get("measured_by") or u"")
            balance = any(bench_queue.equipment_family(l) == u"balance"
                          for l in stage_quantities.equipment_for(stage_def, matrix))
            more, why = extraction_stage.amount_edits(edits, nom, balance)
            out += more
            blocks += why
        order = dict((e["sample_id"], i) for i, e in enumerate(sample_edits))
        return sorted(out, key=lambda e: order[e["sample_id"]]), blocks

    def range_notice(self):
        """{"words", "url"} for the one line a stage's amounts show when the
        method sets no range or no nominal for the matrix; None otherwise."""
        from senaite.pfas import amount_checks
        b = self._get_batch()
        if b is None or not self._form_drawn() or not self._amount_entry(self._form_rows(b)):
            return None
        rows = self._form_rows(b)
        matrix = (rows[0].get("matrix") if rows else u"") or u""
        nom = amount_checks.nominal(self.method_profile(), matrix)
        words = (amount_checks.NO_NOMINAL if not nom else
                 amount_checks.NO_RANGE if nom.get("low") is None or nom.get("high") is None else u"")
        if not words:
            return None
        return {"words": words,
                "url": u"%s/@@pfas-method-profile-edit?method_id=%s#pane-matrices" % (
                    self._portal().absolute_url(), self.session().get("method_id", ""))}

    def is_processing_stage(self, stage=None):
        """True on the extraction record's processing stage: the first one
        recording the sample amount."""
        from senaite.pfas.sample_table import processing_stage
        st = processing_stage(self.extraction_stages())
        cur = stage if stage is not None else self.current_stage()
        return bool(st) and st.get("order") == (cur or {}).get("order")

    def _homogenisation_rows(self, b):
        """Each of the batch's samples: its homogenisation request and the
        record in force (homogenisation.stage_rows)."""
        from bika.lims import api
        from senaite.pfas import extraction_batch
        from senaite.pfas import homogenisation as hg
        samples = []
        try:
            uids = [m.get("sample_uid") for m in extraction_batch.load(b)
                    if m.get("role") == u"Sample" and m.get("sample_uid")]
            if uids:
                objs = [api.get_object_by_uid(u, None) for u in uids]
            else:
                from senaite.pfas.core_fields import samples_of
                objs = list(samples_of(b))
            for s in sorted([o for o in objs if o is not None], key=lambda o: o.getId()):
                samples.append((s.getId(), hg.sample_request(s), hg.load_records(s)))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("homogenisation rows: %s", exc)
        return hg.stage_rows(samples, hg.load_methods(self._portal()))

    def homogenisation_rows(self):
        """For the processing stage's card; [] on any other stage."""
        if not self.is_processing_stage():
            return []
        b = self._get_batch()
        return self._homogenisation_rows(b) if b is not None else []

    def stage_confirmed(self):
        """Checks ticked: the draft's, else what the stage recorded."""
        draft = self.stage_draft()
        if draft:
            return draft.get("confirmed") or []
        done = (self.session().get("stages") or {}).get(
            u"%s" % self.current_stage().get("order")) or {}
        return done.get("confirmed") or []

    def equipment_register(self):
        """[{"serial", "name"}]: every unit registered under Equipment, for
        the serial a stage's additional equipment names."""
        try:
            from senaite.pfas import facility_qc as fq
            units = fq.list_units()
        except Exception as exc:                            # noqa: BLE001
            logger.warning("equipment register: %s", exc)
            units = []
        return [{"serial": u.get("serial_number") or u"", "name": u.get("name") or u""}
                for u in units if u.get("serial_number")]

    def stage_equipment_json(self):
        """Per stage equipment label: the registered Facility QC units it can
        be (balances, pipettes) with today's status, so the chemist picks the
        unit instead of typing its serial. Other equipment keeps a serial
        field. The stored shape (label -> serial) is unchanged."""
        from senaite.pfas import lab_time
        from senaite.pfas.bench_queue import stage_equipment
        try:
            from senaite.pfas import facility_qc as fq
            units = fq.list_units()
        except Exception as exc:                            # noqa: BLE001
            logger.warning("stage equipment: %s", exc)
            fq, units = None, []
        today = lab_time.today().isoformat()

        def status(fam, u):
            ok, note = True, u""
            try:
                if fam == u"balance":
                    ok, note = fq.balance_verified_on(u["id"], today)
                elif fam == u"pipette":
                    ok = bool(fq.get_pipette_calibration_in_force(u["id"], today))
                    note = u"calibration in force" if ok else u"calibration NOT in force"
            except Exception as exc:                        # noqa: BLE001
                logger.warning("unit status %s: %s", u.get("id"), exc)
            return ok, note
        from senaite.pfas import stage_form
        from senaite.pfas.bench_queue import preset_equipment
        from senaite.pfas.browser.bench_inventory import unit_picks
        from senaite.pfas import icons, worksheet_manifold
        stage = self.current_stage()
        b = self._get_batch()
        rows = self._form_rows(b) if b is not None else []
        matrix = (rows[0].get("matrix") if rows else u"") or u""
        # only the equipment used for the worksheet's matrix is listed
        left = set(stage.get("equipment") or []) - set(self._listed(stage, matrix))
        labels = [l for l in stage_form.read_labels(stage) if l not in left]
        out = stage_equipment(labels, units, status)
        out = self._with_named(stage, out, units, status)
        try:
            picks = unit_picks(self._portal(), self.session().get("method_id", ""))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("unit picks: %s", exc)
            picks = {}
        manifold = worksheet_manifold.stored(b) if b is not None else u""
        out = preset_equipment(out, picks, manifold)
        for e in out:
            if e.get("locked"):
                e["locked_words"] = u"Chosen with the worksheet"
                e["locked_icon"] = icons.tip(u"set-by-system", u"Chosen with the worksheet")
        return script_json(out)

    def _named_entries(self, stage, status=None, units=None, labels=None):
        """named_stage_equipment for the stage: one entry per equipment label,
        None where the label keeps today's behaviour. A stage with no named
        items has none."""
        from senaite.pfas.bench_queue import named_items, named_stage_equipment
        if not named_items(stage):
            return []
        if units is None:
            try:
                from senaite.pfas import facility_qc as fq
                units = fq.list_units(False)
            except Exception as exc:                        # noqa: BLE001
                logger.warning("named equipment: %s", exc)
                units = []
        live = dict((u["id"], u) for u in units)
        from senaite.pfas import stage_form
        return named_stage_equipment(stage, live, status or self._named_status(),
                                     labels=stage_form.read_labels(stage) if labels is None else labels)

    def _named_status(self):
        """status_of for a named item: the same pool_state the designer's picker
        shows (out of service, out of calibration, a balance's daily check, a
        pipette's calibration)."""
        from senaite.pfas import lab_time
        from senaite.pfas.pool_state import pool_state
        today = lab_time.today().isoformat()
        return lambda fam, u: pool_state(u, today)

    def _with_named(self, stage, plain, units, status):
        """The stage's equipment entries, a label that a named item answers
        listing only the named items."""
        named = self._named_entries(stage, self._named_status(), labels=[e["label"] for e in plain])
        return [n if n else p for n, p in zip(named, plain)] if named else plain

    # ── Per-sample table and dilution log (the extraction record's samples rows) ─

    def _batch_samples(self, b):
        """[{sample_id, matrix}] for the batch's samples: the Client Sample ID
        (the name the instrument run uses), else the sample id."""
        from senaite.pfas import extraction_batch
        members = [m for m in extraction_batch.load(b) if m.get("role") == u"Sample"]
        if members:
            # the extraction batch's samples under their LIMS-issued names
            return sorted(({"sample_id": m.get("injection"), "matrix": m.get("matrix") or u""}
                           for m in members), key=lambda s: s["sample_id"])
        out = []
        try:
            from senaite.pfas.core_fields import samples_of
            for ar in samples_of(b):                       # a worksheet's or a batch's
                st = ar.getSampleType()
                out.append({"sample_id": ar.getClientSampleID() or ar.getId(),
                            "matrix": st.Title() if st else u""})
        except Exception as exc:                            # noqa: BLE001
            logger.warning("batch samples: %s", exc)
        return sorted(out, key=lambda s: s["sample_id"])

    def _card_members(self, b):
        """Every member whose amount or extract volume is recorded: the
        samples and the QC (a QC member's test portion is used like a
        sample's). A batch without members: its samples."""
        from senaite.pfas import extraction_batch
        members = [m for m in extraction_batch.load(b) if m.get("injection")]
        if not members:
            return self._batch_samples(b)
        by_uid = dict((m.get("id"), m) for m in members)
        out = []
        for m in members:
            matrix = m.get("matrix") or (by_uid.get(m.get("parent")) or {}).get("matrix") or u""
            out.append({"sample_id": m["injection"],
                        "matrix": matrix if m.get("role") == u"Sample" else (matrix or m.get("role") or u"")})
        return sorted(out, key=lambda s: s["sample_id"])

    def _samples_log(self, b):
        """The extraction record, its rows keyed by the members' LIMS-issued names."""
        from senaite.pfas import extraction_batch, extraction_store
        data = dict(extraction_store.load_table(b))
        members = extraction_batch.load(b)
        if members and data.get("samples"):
            data["samples"] = extraction_batch.rekey_rows(data["samples"], members)
        return data

    def _save_samples(self, b, edits, column, member_values=None):
        from senaite.pfas import extraction_store, sample_table
        data = self._samples_log(b)
        if column == sample_table.SPE_PORT:
            data["spe_ports"] = sample_table.merge_ports(data.get("spe_ports"), edits)
        elif column and edits:
            data["samples"] = sample_table.merge_samples(data.get("samples"), edits, column)
        if member_values is not None:
            data["member_values"] = member_values
        extraction_store.save_table(b, data)

    def _port_rows(self, b):
        """Every member, samples and QC, with its SPE port ("Every member"); a batch without members lists its samples."""
        from senaite.pfas import extraction_batch
        ports = self._samples_log(b).get("spe_ports") or {}
        members = extraction_batch.load(b)
        rows = ([{"sample_id": m.get("injection"), "matrix_type": m.get("role") or u""}
                 for m in members if m.get("injection")] or
                [{"sample_id": s["sample_id"], "matrix_type": u"Sample"}
                 for s in self._batch_samples(b)])
        for r in rows:
            r["spe_port"] = ports.get(r["sample_id"]) or u""
        return rows

    def _manifold_ports(self, sess, equipment_sns=None, order=None):
        """(manifold, ports) of the SPE manifold the extraction recorded:
        stage `order`'s equipment first (as posted, else its draft or its
        record), then the other stages done, latest first
        (bench_queue.manifold_ports); (u"", []) when none lists ports."""
        from senaite.pfas.bench_queue import manifold_ports
        order = u"%s" % (order if order is not None else self.current_stage().get("order"))
        done = sess.get("stages") or {}
        own = (equipment_sns if equipment_sns is not None else
               ((sess.get("drafts") or {}).get(order) or {}).get("equipment_sns") or
               (done.get(order) or {}).get("equipment_sns"))

        def rank(k):
            k = u"%s" % k
            return int(k) if k.isdigit() else 0
        maps = [own] + [(done.get(k) or {}).get("equipment_sns")
                        for k in sorted((k for k in done if u"%s" % k != order), key=rank, reverse=True)]
        try:
            from senaite.pfas import facility_qc as fq
            units = fq.list_units()
        except Exception as exc:                            # noqa: BLE001
            logger.warning("SPE manifold ports: %s", exc)
            units = []
        return manifold_ports(maps, units)

    def sample_card_json(self):
        """The current stage's per-sample table: which column it records and
        the rows (recorded ones, then the batch's samples not yet listed)."""
        from senaite.pfas import sample_table
        b = self._get_batch()
        col = sample_table.capture_column(self.current_stage())
        if b is None or not col:
            return script_json({"column": u"", "rows": []})
        extra = {}
        if col == sample_table.SPE_PORT:
            rows = self._port_rows(b)
            manifold, ports = self._manifold_ports(self.session())
            extra = {"manifold": manifold, "ports": ports}
        else:
            members = list(self._card_members(b))
            rows = sample_table.rows_for_card(self._samples_log(b).get("samples"), members,
                                              self._nominal_units(members))
        draft = dict((d.get("sample_id"), d) for d in self.stage_draft().get("samples") or [])
        for r in rows:
            if r.get("sample_id") in draft:
                d = draft[r["sample_id"]]
                r[col] = d.get("value") or u""
                if col == sample_table.AMOUNT and d.get("unit"):
                    r["amount_unit"] = d["unit"]
        return script_json(dict(extra, column=col, rows=rows))

    def _nominal_units(self, members):
        """{matrix: the method's nominal unit} for each member's matrix: the
        unit a new sample row starts with."""
        from senaite.pfas import amount_checks, project_specs
        units = {}
        for m in members or []:
            matrix = m.get("matrix") or u""
            if not matrix or matrix in units:
                continue
            try:
                profile = project_specs.profile_for_batch(self._portal(), self._get_batch(),
                                                          self._method_id(), matrix) or {}
                units[matrix] = (amount_checks.nominal(profile, matrix) or {}).get("unit") or u""
            except Exception as exc:                        # noqa: BLE001
                logger.warning("nominal unit of %s: %s", matrix, exc)
        return units

    def dilution_rows(self):
        from senaite.pfas import sample_table
        b = self._get_batch()
        return sample_table.dilutions(self._samples_log(b).get("samples")) if b is not None else []

    def dilution_settings(self):
        """The batch's dilution settings: its method's, with its project's
        overrides."""
        from senaite.pfas import method_profile_sections as mps
        from senaite.pfas import extraction_batch
        # the project link is on the worksheet's client Batch
        b = extraction_batch.linked_batch(self._get_batch())
        try:
            from senaite.pfas.project_specs import profile_for_batch
            return mps.dilution_settings(profile_for_batch(self._portal(), b, self._method_id()))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("dilution settings: %s", exc)
            return mps.dilution_settings({})

    def dilution_routes(self):
        from senaite.pfas.method_profile_sections import DILUTION_ROUTES
        allowed = self.dilution_settings()["routes"]
        return [r for r in DILUTION_ROUTES if r[0] in allowed]

    def route_label(self, route):
        from senaite.pfas.method_profile_sections import DILUTION_ROUTES
        from senaite.pfas.sample_table import route_key
        return dict(DILUTION_ROUTES).get(route_key(route), route or u"")

    def dilution_parents(self):
        from senaite.pfas import sample_table
        b = self._get_batch()
        if b is None:
            return []
        return [r["sample_id"] for r in sample_table.rows_for_card(
            self._samples_log(b).get("samples"), self._batch_samples(b))]

    def _handle_log_dilution(self):
        """Append one dilution to the extraction record: which
        sample, the dilution's injection name, the factor, who and when.
        Never edited afterwards."""
        from senaite.pfas import extraction_store, sample_table
        b = self._get_batch()
        if b is None:
            return self._redirect("{0}?error=Worksheet+not+found".format(self._self_url()))
        f = self.request.form
        data = self._samples_log(b)
        rows, error = sample_table.append_dilution(
            data.get("samples"), f.get("dilution_of"), f.get("dilution_injection"),
            f.get("dilution_factor"), self.current_user_name(), _utcnow(),
            route=f.get("dilution_route"), aliquot=f.get("dilution_aliquot"),
            approval=f.get("dilution_approval"), settings=self.dilution_settings())
        if error:
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(error.encode("utf-8"))))
        data["samples"] = rows
        extraction_store.save_table(b, data)
        return self._redirect("{0}?batch_uid={1}&ok={2}".format(
            self._self_url(), b.UID(), quote_plus(u"Dilution logged".encode("utf-8"))))

    def dilution_requests(self):
        """The dilutions Data Review asked for on this worksheet, open or
        made (dilution_make.listed): the optional Dilutions stage, drawn
        once one is asked for and never part of the stage plan, so
        finalising and progress never wait on it."""
        from senaite.pfas.dilution_make import listed
        return [r for r in listed(self._get_batch()) if r.get("kind") == u"dilution"]

    def make_options(self):
        """The Make dialog's choices (dilution_make.options)."""
        from senaite.pfas.dilution_make import options
        return options(self._portal())

    def _handle_make_dilution(self):
        """The Dilutions stage's Make: a dilution Data Review asked for,
        made with its prep under the method's dilution rules
        (dilution_make.make, as Run Builder's step 4 makes it)."""
        from senaite.pfas import entry_rights
        from senaite.pfas.dilution_make import make
        from senaite.pfas.browser.staff import may_enter
        b = self._get_batch()
        if b is None:
            return self._redirect("{0}?error=Worksheet+not+found".format(self._self_url()))
        back = "{0}?batch_uid={1}".format(self._self_url(), b.UID())
        if not may_enter():
            return self._redirect("{0}&error={1}#dilution-card".format(
                back, quote_plus(entry_rights.REFUSAL.encode("utf-8"))))
        error = make(b, self.request.form, self.current_user_name(), _utcnow(), self.dilution_settings())
        if error:
            return self._redirect("{0}&error={1}#dilution-card".format(back, quote_plus(error.encode("utf-8"))))
        return self._redirect("{0}&ok={1}#dilution-card".format(
            back, quote_plus(u"Dilution made".encode("utf-8"))))

    # ── Batch QC (extraction_batch.py) ───────────────────────

    def members_url(self):
        b = self._get_batch()
        return u"{0}/@@pfas-extraction-batch".format(b.absolute_url()) if b is not None else u""

    def qc_members(self):
        from senaite.pfas import extraction_batch
        b = self._get_batch()
        members = extraction_batch.load(b) if b is not None else []
        by_id = dict((m["id"], m) for m in members)
        return [dict(m, parent_injection=(by_id.get(m.get("parent")) or {}).get("injection") or u"")
                for m in members if m.get("role") != u"Sample"]

    def suppliers_json(self):
        """Core Suppliers and "In-house" for the receive form (core_lists.py)."""
        from senaite.pfas.browser.core_lists import IN_HOUSE, supplier_titles
        return script_json(supplier_titles() + [IN_HOUSE]).replace("<", "\\u003c")

    def categories_json(self):
        """The categories a lot received here may take: [[key, label]]."""
        from bika.lims import api
        from senaite.pfas import vocab_store as vs
        return script_json([list(c) for c in vs.choices(vs.get(api.get_portal()), "reagent_categories")])

    def _handle_receive_lot(self):
        """Receive a lot that is not in the inventory without leaving the
        stage: the same record the Reagent
        Inventory makes, then handed back to the picker. JSON in, JSON out.
        A lot number already on file is never received twice -- the answer
        says why the picker did not offer it."""
        from senaite.pfas import lab_time
        from senaite.pfas.bench_queue import is_usable, lot_on_file
        from senaite.pfas.browser.bench_inventory import inventory_items
        from senaite.pfas.browser.reagents import STATUS_ACTIVE
        f = self.request.form
        self.request.response.setHeader("Content-Type", "application/json")
        name = (f.get("name") or u"").strip()
        lot = (f.get("lot_number") or u"").strip()
        if not name or not lot:
            return json.dumps({"ok": False, "error": u"Name and lot number are required."})
        portal = self._portal()
        existing = lot_on_file(inventory_items(portal), lot)
        if existing is not None:
            usable = is_usable(existing, lab_time.today())
            return json.dumps({"ok": False, "exists": True, "usable": usable, "error": (
                u"Lot {0} is already in the inventory as {1}{2}.".format(
                    lot, existing.get("name"),
                    u"" if usable else u" and cannot be used ({0})".format(
                        existing.get("status") or u"expired")))})
        from senaite.pfas.browser.core_lists import problems
        from senaite.pfas.browser.core_lists import lot_problems
        conditions = (f.get("storage_conditions") or u"").strip()
        bad = (lot_problems({"storage_conditions": conditions})
               + problems({"supplier": (f.get("supplier") or u"").strip()}, kinds=("supplier",)))
        if bad:
            return json.dumps({"ok": False, "error": bad[0]})
        b = self._get_batch()
        data = {
            "uid": None, "name": name, "lot_number": lot,
            "category": (f.get("category") or u"").strip(),
            "supplier": (f.get("supplier") or u"").strip(),
            "cat_number": (f.get("cat_number") or u"").strip(),
            "manufacturer_expiry": (f.get("expiry") or u"").strip(),
            "expiry_date": u"", "opened_date": u"",
            "received_date": lab_time.today().isoformat(),
            "storage_location": u"", "quantity": u"", "unit": u"",
            "storage_conditions": conditions,
            "barcode": (f.get("barcode") or u"").strip(),
            "notes": u"Received at the bench during the extraction of {0}.".format(
                b.getId() if b is not None else u"a batch"),
            "status": STATUS_ACTIVE,
        }
        uid = _save_reagent(portal, data)
        item = [i for i in inventory_items(portal)
                if i["kind"] == u"reagent" and i["uid"] == uid]
        if not item:
            return json.dumps({"ok": False, "error": u"Saved, but the lot could not be read back."})
        i = item[0]
        return json.dumps({"ok": True, "lot": {
            "key": u"reagent:{0}".format(i["uid"]), "kind": i["kind"],
            "kind_label": i["kind_label"], "uid": i["uid"], "name": i["name"],
            "lot": i["lot_number"], "expiry": i["expiry"], "status": i["status"],
            "barcode": i["barcode"], "cat_number": i["cat_number"]}})

    def stage_draft(self):
        """The current stage's kept entries after a completion was refused
        for want of a deviation note, or {}."""
        return (self.session().get("drafts") or {}).get(
            str(self.current_stage_order())) or {}

    def stage_draft_json(self):
        return script_json(self.stage_draft())

    # ── The stage as a form (stage_form.py): its layout and the lab's own
    #    questions, drawn by the shared logbook field macro ──────────────────

    def stage_layout(self, stage):
        from senaite.pfas import stage_form
        return stage_form.layout(stage)

    @property
    def stage_macros(self):
        """The shared stage renderer's macros (extraction_stage_macros.pt)."""
        return self._stage_template.macros

    def _pinned(self):
        from senaite.pfas import stage_plan
        return stage_plan.form_of(self.session()) is not None

    def _form_drawn(self):
        """True when the current stage is drawn from its form: a pinned plan
        whose stage carries layout keys."""
        from senaite.pfas import extraction_stage
        return self._pinned() and extraction_stage.has_layout(self.current_stage())

    def lock_classes(self):
        """{column key: lock class} of the pinned plan's locks, for the lock
        glyph on a column heading; {} for an unpinned plan."""
        from senaite.pfas import stage_plan
        out = {}
        for lock in stage_plan.locks_of(self.session()) or []:
            key, cls = lock.get("key"), lock.get("class")
            if not key or not cls:
                continue
            out[key] = cls
            if key == u"final_volume":
                out[u"final_volume_ml"] = cls
            if key == u"chlorine":
                out[u"chlorine_primary"] = out[u"chlorine_secondary"] = cls
        return out

    def _form_rows(self, b):
        """[{"sample_id", "role", "matrix", "unit"}] for the table of a form-drawn
        stage: every member, the samples and the QC, as the batch lists them;
        a batch without members lists its samples."""
        from senaite.pfas import amount_checks, extraction_batch, extraction_stage, method_profile_sections
        profile = self.method_profile()
        members = [m for m in extraction_batch.load(b) if m.get("injection")]
        by_uid = dict((m.get("id"), m) for m in members)
        rows = []
        if members:
            for m in members:
                matrix = m.get("matrix") or (by_uid.get(m.get("parent")) or {}).get("matrix") or u""
                rows.append({"sample_id": m["injection"], "role": m.get("role") or u"", "matrix": matrix})
        else:
            rows = [{"sample_id": r["sample_id"], "role": u"Sample", "matrix": r.get("matrix") or u""}
                    for r in self._batch_samples(b)]
        spikes = dict((m["injection"], extraction_batch.spike_of(m, members)) for m in members
                      if extraction_batch.records_spike(m) or m.get("role") == extraction_batch.FOLLOWS_LFSM)
        for r in rows:
            lot, volume = spikes.get(r["sample_id"], (u"", u""))
            r["spike_lot"], r["spike_volume"] = lot, volume
            try:
                nom = amount_checks.nominal(profile, r["matrix"]) or {}
            except Exception:                               # noqa: BLE001
                nom = {}
            r["unit"] = nom.get("unit") or u""
            r["nominal"] = nom or None
            r["target"] = amount_checks._num(nom["amount"]) if nom.get("amount") else u""
            r["no_portion"] = (r["role"] not in (u"", u"Sample")
                               and method_profile_sections.no_portion(profile, r["matrix"], r["role"]))
        return extraction_stage.units_for_blank_matrix(rows)

    def _form_text(self):
        """The text size the pinned form set for the whole stage."""
        from senaite.pfas import extraction_forms as ef
        from senaite.pfas import stage_plan
        form = stage_plan.form_of(self.session()) or {}
        try:
            rev = ef.read_revision(self._portal(), self.session().get("method_id", ""), form.get("rev"))
        except (ef.FormUnreadable, TypeError, ValueError):
            rev = None
        return ((rev or {}).get("definition") or {}).get("text") or u"normal"

    def stage_view_data(self):
        """The dict the stage macros draw the current stage from."""
        from senaite.pfas import extraction_stage
        stage = self.current_stage()
        b = self._get_batch()
        if b is None or not self._form_drawn():
            return extraction_stage.stage_view(stage, [], u"", u"bench")
        rows = self._form_rows(b)
        matrix = (rows[0].get("matrix") if rows else u"") or u""
        from senaite.pfas import sample_table, stage_quantities
        col = sample_table.capture_column(stage)
        if col == sample_table.AMOUNT and rows:
            stage = dict(stage, description=extraction_stage.described_with_nominal(
                stage.get("description"), rows[0].get("nominal")))
        target = stage_quantities.final_volume_target(stage) if col == sample_table.FINAL_VOLUME else None
        final = extraction_stage._card_final_volume(rows, {}, target) if col == sample_table.FINAL_VOLUME else None
        return extraction_stage.stage_view(stage, rows, matrix, u"bench", locks=self.lock_classes(),
                                           form_text=self._form_text(), entry=self._amount_entry(rows), notice=self.range_notice(),
                                           portion_taken=(self.stage_draft().get("portion_taken")
                                                          or ((self.session().get("stages") or {}).get(str(stage.get("order"))) or {}).get("portion_taken")
                                                          or u""),
                                           ports=self._port_card(b, rows) if col == sample_table.SPE_PORT else None,
                                           final=final, spike_url=self.members_url())

    def _port_card(self, b, rows):
        """{"prompt", "last_port", "preset", "ports"} of the SPE port card: the blank's
        next port when the method rotates it (blank_ports), the manifold's ports to pick from."""
        cached = getattr(self, "_port_card_cache", None)
        if cached is not None:
            return cached
        from senaite.pfas import blank_ports, extraction_stage, method_engine
        sess = self.session()
        profile = self.method_profile()
        _name, ports = self._manifold_ports(sess)
        rotate = bool((profile.get("extraction_batch") or {}).get("rotate_blank_port"))
        blank, last = u"", None
        if rotate and ports:
            try:
                role = method_engine.blank_role(profile)
                blank = next((r["sample_id"] for r in rows if role and r.get("role") == role), u"")
                serial = blank_ports.manifold_of(b, sess)
                from bika.lims import api
                last = blank_ports.last_blank_port(self._portal(), serial, api.get_uid(b))
            except Exception as exc:                        # noqa: BLE001
                logger.warning("blank port: %s", exc)
        card = dict(extraction_stage._card_ports(rows, ports, rotate, last, blank), ports=list(ports))
        self._port_card_cache = card
        return card

    def _amount_entry(self, rows):
        """How the amount of the current stage is entered (weighed_bottle,
        cylinder, mass or typed), or None for a stage that takes no amount.
        Decided by the worksheet's matrix and what the session pinned."""
        from senaite.pfas import amount_checks, sample_table
        if sample_table.capture_column(self.current_stage()) != sample_table.AMOUNT:
            return None
        matrix = (rows[0].get("matrix") if rows else u"") or u""
        return _entry_for(self.session(), amount_checks.nominal(self.method_profile(), matrix) or {})

    def stage_cells(self):
        """What each cell of the form-drawn table holds: the recorded values,
        else the kept draft, else the method's prefill."""
        from senaite.pfas import extraction_stage, lab_time, sample_table
        b = self._get_batch()
        if b is None or not self._form_drawn():
            return {}
        stage = self.current_stage()
        rows = self._form_rows(b)
        log = self._samples_log(b)
        recorded = {}
        for r in log.get("samples") or []:
            sid = (r.get("sample_id") or u"").strip()
            for key in (u"amount", u"amount_unit", u"final_volume_ml", u"bottle_full_g", u"bottle_empty_g"):
                if sid and r.get(key) not in (None, u""):
                    recorded.setdefault(sid, {})[key] = u"%s" % r[key]
        for sid, port in (log.get("spe_ports") or {}).items():
            recorded.setdefault(sid, {})[u"spe_port"] = port
        for sid, vals in (log.get("member_values") or {}).items():
            for key, value in (vals or {}).items():
                if isinstance(value, (str, type(u""))):
                    recorded.setdefault(sid, {})[key] = value
        draft = self.stage_draft()
        col = sample_table.capture_column(stage)
        for d in draft.get("samples") or []:
            recorded.setdefault(d.get("sample_id"), {})[col] = d.get("value") or u""
            if col == sample_table.AMOUNT and d.get("unit"):
                recorded[d["sample_id"]][u"amount_unit"] = d["unit"]
            for key in extraction_stage.ENTRY_POSTED:
                if d.get(key):
                    recorded[d["sample_id"]][key] = d[key]
        for e in draft.get("members") or []:
            recorded.setdefault(e.get("sample_id"), {})[e.get("column")] = e.get("value") or u""
        profile = self.method_profile()
        from senaite.pfas.method_profile_sections import bench_checks
        from senaite.pfas import stage_quantities
        target = stage_quantities.final_volume_target(stage) if col == sample_table.FINAL_VOLUME else None
        preset = self._port_card(b, rows)["preset"] if col == sample_table.SPE_PORT else {}
        kept = (self.session().get("stages") or {}).get(str(stage.get("order"))) or {}
        done = {u"by": kept.get("analyst") or u"", u"at": lab_time.show(kept.get("completed_at"), "utc")} if kept else None
        out = {}
        for r in rows:
            water = bench_checks(profile, r["matrix"])["water_added_ml"]
            portion = r["role"] in (u"", u"Sample") or bool((recorded.get(r["sample_id"]) or {}).get(u"amount"))
            r = dict(r, portion=portion)
            out.update(extraction_stage.cells(stage, [r], recorded, water, entry=self._amount_entry(rows),
                                              done=done, final_target=target,
                                              port_preset=preset))
        return out

    def form_notice(self):
        """[{"level", "words"}] drawn above a pinned stage: the form the stages
        were taken from, a later revision of it, and a plan that no longer
        matches its pin. An unpinned session gives []."""
        from senaite.pfas import extraction_forms as ef
        from senaite.pfas import stage_plan
        sess = self.session()
        if stage_plan.form_of(sess) is None:
            return []
        out = [{"level": u"info", "words": u"Stages as started: %s." % stage_plan.form_words(sess)}]
        try:
            revision = ef.in_force(self._portal(), sess.get("method_id", ""))
        except ef.FormUnreadable:
            revision = None
        drift = stage_plan.form_drift(sess, revision)
        if drift:
            out.append({"level": u"info", "words": drift})
        pin = stage_plan.pin_problem(sess)
        if pin:
            out.append({"level": u"error", "words": pin})
        return out

    def _questions(self):
        from senaite.pfas import stage_form
        return stage_form.generic_fields(self.current_stage())

    def data(self):
        """The current stage's answers: a refused completion's, else the
        stage's record (a correction), else none."""
        if not hasattr(self, "_answers"):
            draft = self.stage_draft()
            if "answers" in draft:
                self._answers = draft.get("answers") or {}
            else:
                rec = (self.session().get("stages") or {}).get(u"%s" % self.current_stage_order()) or {}
                self._answers = rec.get("answers") or {}
        return self._answers

    def is_shown(self, field):
        from senaite.pfas.logbook_schema import visible_names
        name = (field or {}).get("name")
        return not name or name in visible_names(self._questions(), self.data())

    def show_if_json(self, field):
        cond = (field or {}).get("show_if")
        return json.dumps(cond) if isinstance(cond, dict) and cond.get("field") else None

    def option_param(self, name, index):
        from senaite.pfas.logbook_schema import OPTION_PARAM
        return OPTION_PARAM % (name, index)

    def stored_json(self, name):
        return script_json((self.data() or {}).get(name) or [])

    def _answers_from_form(self, stage_def):
        """(answers, problems) for the stage's own questions: hidden ones
        dropped; required and out-of-rule answers are problems that stop the
        stage being completed (it is kept as a draft)."""
        from senaite.pfas import stage_form
        from senaite.pfas import logbook_schema as LS
        questions = stage_form.generic_fields(stage_def)
        if not questions:
            return {}, []
        answers = _extract_data_from_schema(self.request.form, questions)
        for name in LS.hidden_names(questions, answers):
            answers.pop(name, None)
        problems = []
        missing = LS.missing_required(questions, answers)
        if missing:
            problems.append(u"Required: %s" % u", ".join(missing))
        problems += LS.value_errors(questions, answers)
        return answers, problems

    def _resolve_equipment(self, sns_json):
        """[{unit_id, role}] for each stage equipment serial that is registered.

        `role` is the label the stage used ("Analytical balance", "Pipette 1000 uL"),
        which is what the analyst sees, so the certificate reads the same way the
        bench form did.
        """
        try:
            sns = json.loads(sns_json or "{}") or {}
        except (ValueError, TypeError):
            return []
        from senaite.pfas import facility_qc as fq
        out = []
        for label, serial in sns.items():
            serial = (serial or "").strip()
            if not serial:
                continue
            try:
                unit = fq.unit_by_serial(serial)
            except Exception as exc:                        # noqa: BLE001
                logger.warning("unit_by_serial(%r): %s", serial, exc)
                continue
            if unit:
                out.append({"unit_id": unit["id"], "role": label})
        return out

    def _handle_prepare_solution(self):
        """Record a solution prepared at the bench as a PREPARED STANDARD.

        This used to call `_save_reagent`, filing an in-house preparation as a
        level-1 MANUFACTURER reagent: `supplier="In-house"`, no catalogue number,
        no manufacturer expiry, composition buried in a free-text `notes` string
        -- and no parentage, because `IReagent` has no field that could hold any.
        The three-level ISO 17025 §6.6 chain therefore collapsed
        to two the moment a bench chemist prepared anything, and the object that
        resulted CLAIMED TO BE the manufacturer material. Because it was a
        Reagent, the traceability gate resolved it happily and reported green.

        This path was meant to "record a new
        Prepared Standard lot (parents = the stage's reagents; expiry inherits)
        … completing the 3-level traceability chain the review gate checks". It
        never did. This is that.

        The parents are the STAGE'S REAGENT ROWS, which is what D50 specifies and
        is also the strongest form available: those rows carry `inventory_uid`, a
        real Reagent UID, so the link survives a lot-number correction or a
        rename -- the uid-first resolution added for reads it.

        Refuses when no parent is named. A parentless prepared standard is
        exactly so, the traceability gate now rejects one, and telling the
        analyst at the bench beats telling them at release.
        """
        b = self._get_batch()
        if not b:
            return self._redirect("{0}?error=Worksheet+not+found".format(self._self_url()))
        f = self.request.form
        from senaite.pfas import lab_time
        from senaite.pfas.browser.prepared_standards import (
            _save as _save_prepstd, effective_expiry_info)

        name = f.get("sol_name", "").strip()
        lot = f.get("sol_lot", "").strip()
        if not name or not lot:
            return self._redirect(
                "{0}?batch_uid={1}&error=Solution+name+and+lot+are+required".format(
                    self._self_url(), b.UID()))

        try:
            parents = json_list(f, "parent_reagents_json", "parent reagents")
        except ValueError as exc:
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(u"{0}".format(exc).encode("utf-8"))))
        parents = [p for p in parents
                   if (p.get("lot") or "").strip() or (p.get("uid") or "").strip()]
        if not parents:
            return self._redirect(
                "{0}?batch_uid={1}&error=Record+the+reagent+lots+this+solution"
                "+was+made+from+before+saving+it".format(
                    self._self_url(), b.UID()))

        today = lab_time.today().isoformat()
        # a parent out of date on the day the solution is made is used only
        # with a reason, kept on that parent; its expiry is the inventory's
        # now, never what the browser sent
        from senaite.pfas import lot_expiry
        from senaite.pfas.browser.bench_inventory import item_index
        index = item_index(self._portal())
        by_uid = dict((uid, it) for (_kind, uid), it in index.items())
        parents, expired = lot_expiry.gate(
            parents, [(by_uid.get((p.get("uid") or u"").strip()) or {}).get("expiry") for p in parents],
            today, f.get("sol_expired_reason"))
        if expired:
            return self._redirect("{0}?batch_uid={1}&error={2}".format(
                self._self_url(), b.UID(), quote_plus(u" ".join(expired).encode("utf-8"))))
        analyst = f.get("sol_analyst", "").strip()
        conc = f.get("sol_conc", "").strip()
        rec = {
            "uid":              None,
            "title":            name,
            "lot_number":       lot,
            "standard_type":    u"Solvent / Reagent",
            "logbook_slug":     "",
            "logbook_revision": 1,
            "logbook_title":    u"",
            "prepared_by":      analyst,
            "prepared_date":    today,
            # Blank lets _populate_obj apply the configured default; the
            # parent-tightened value is then resolved on read by
            # effective_expiry_info, so an expiry can never outlive its source.
            "expiry_date":      f.get("sol_expiry", "").strip(),
            "expiry_notes":     u"",
            "storage_location": f.get("sol_storage", "").strip(),
            "volume_prepared":  f.get("sol_volume", "").strip(),
            "notes":            u"Prepared at the bench during extraction batch "
                                u"{0}{1}".format(
                                    b.UID()[:8],
                                    u"; nominal concentration: {0}".format(conc)
                                    if conc else u""),
            "parent_reagents":  parents,
            "analyte_concentrations": [],
        }
        # What it was MADE WITH. The stage already collects equipment serial
        # numbers, so the solution inherits them rather than asking the analyst
        # again -- and the serial is resolved to a REGISTERED unit, because only a
        # registered one has a calibration chain the certificate can follow.
        # A serial that resolves to nothing is dropped here and reported by the
        # certificate as equipment it cannot substantiate, not silently kept.
        if f.get("equipment_posted"):
            rec["equipment"] = self._resolve_equipment(
                f.get("equipment_sns_json", "{}"))
        uid = _save_prepstd(self._portal(), rec)

        # The label shows the expiry actually in force, which may be earlier than
        # the one just stored if a parent lot expires sooner.
        try:
            from senaite.pfas.browser.prepared_standards import _get
            shown_expiry = (effective_expiry_info(
                self._portal(), _get(self._portal(), uid)) or {}).get("date", "")
        except Exception:
            shown_expiry = rec["expiry_date"]

        import urllib
        params = urllib.urlencode({
            "name":     name,
            "lot":      lot,
            "conc":     conc,
            "vol":      f.get("sol_volume", "").strip(),
            "analyst":  analyst,
            "exp":      shown_expiry,
            "date":     today,
            "back":     "{0}?batch_uid={1}".format(self._self_url(), b.UID()),
        })
        url = "{0}/@@pfas-label?{1}".format(self.portal_url(), params)
        return self._redirect(url)

    def _handle_reagent_status(self):
        b = self._get_batch()
        uid = self.request.form.get("reagent_uid", "").strip()
        new_status = self.request.form.get("new_status", "").strip()
        if uid and new_status:
            from senaite.pfas.browser.reagents import _get_reagent
            rec = _get_reagent(self._portal(), uid)
            if rec:
                rec["status"] = new_status
                _save_reagent(self._portal(), rec)
        url = "{0}?batch_uid={1}&ok=Reagent+updated".format(
            self._self_url(), b.UID() if b else "")
        return self._redirect(url)

    def _finalise_inputs(self, b, sess):
        """The keywords finalise_refusal takes besides the stages: for a pinned
        extraction the plan's locks with the rows, members and member values
        in force, the matrix and its reporting unit; none for an unpinned one."""
        from senaite.pfas import extraction_batch as eb
        from senaite.pfas import extraction_store, stage_plan
        from senaite.pfas.logbook_schema import active_rows
        locks = stage_plan.locks_of(sess)
        if locks is None:
            return {}
        matrix, profile = self._start_context(b, sess.get("method_id", ""))
        table = extraction_store.load_table(b) or {}
        rows = eb.samples_in_force(b, eb.rekey_rows(active_rows(table.get("samples") or []), eb.load(b)))
        return {"members": eb.members_in_force(b), "rows": rows,
                "member_values": table.get("member_values"), "matrix": matrix,
                "reported_unit": (profile.get("unit_map") or {}).get(matrix) or u""}

    def _form_renames(self, sess):
        """The renames of the method's issued form: a role a form renamed is
        recorded under its new label (result_inputs.role_names)."""
        from senaite.pfas import extraction_forms as ef
        method_id = (sess or {}).get("method_id") or u""
        try:
            return ef.composed_renames(self._portal(), method_id) if method_id else {}
        except ef.FormUnreadable:
            return {}

    def _handle_finalize(self):
        """Finalise the extraction, signed by the signed-in person as its
        preparer: the signature binds to the extraction as recorded
        (batch_record.extraction_hash), and a refused signature finalises
        nothing."""
        b = self._get_batch()
        if not b:
            return self._redirect("{0}?error=Worksheet+not+found".format(self._self_url()))
        back = "{0}?batch_uid={1}".format(self._self_url(), b.UID())
        if self.request.form.get("sign") != "1":
            # a finalise is recorded only through the sign dialog
            return self._redirect("{0}&error=Sign+the+finalisation+to+record+it.".format(back))
        from AccessControl import getSecurityManager
        from senaite.pfas import batch_record as br
        from senaite.pfas.browser import extraction_pdf
        from senaite.pfas.esig import ledger, signing
        # the finaliser is the authenticated user, never a name typed or posted
        userid = getSecurityManager().getUser().getId()
        from ZODB.POSException import ConflictError
        sess = _load_session(b)
        # finalised means every planned stage recorded: refused, named,
        # before anything is signed
        from senaite.pfas.extraction_review import finalise_refusal
        from senaite.pfas import stage_plan
        why = finalise_refusal(sess, self.extraction_stages(), locks=stage_plan.locks_of(sess),
                               renames=self._form_renames(sess), **self._finalise_inputs(b, sess))
        if why:
            return self._redirect("{0}&error={1}".format(back, quote_plus(why.encode("utf-8"))))
        try:
            # the record as it stands: its extraction hash does not read the
            # finalised flags, so it is the same before and after them
            record = extraction_pdf.record_for(b, self.request)
        except ConflictError:
            raise
        except Exception as exc:                            # noqa: BLE001
            # nothing to sign, so nothing is finalised
            logger.exception("finalise: the record of %s could not be read", b.getId())
            return self._redirect("{0}&error={1}".format(back, quote_plus(
                (u"The batch record could not be read: %s" % signing.reason(exc)).encode("utf-8"))))
        try:
            rows = br.sign_finalised(self._portal(), self.request, record,
                                     note=self.request.form.get("sign_note") or u"")
        except (signing.SignatureRefused, ledger.LedgerError) as exc:
            return self._redirect("{0}&error={1}".format(back, quote_plus(signing.reason(exc).encode("utf-8"))))
        sess["signatures"] = signing.merge_cache(sess.get("signatures"), rows)
        sess["finalized"] = True
        sess["finalized_at"] = _utcnow()
        sess["finalized_by"] = userid
        _save_session(b, sess)
        # a sample re-extracted here: the record it was withheld from names
        # this worksheet; a link not made never undoes the Finalise
        try:
            from senaite.pfas.browser import extraction_corrections
            extraction_corrections.link_reextractions(b, userid, sess["finalized_at"])
        except ConflictError:
            raise
        except Exception as exc:                            # noqa: BLE001
            logger.warning("_handle_finalize: re-extractions of %s not linked: %s", b.getId(), exc)

        # The summary on the extraction record's table
        try:
            from senaite.pfas import extraction_store
            # MERGE onto what is already stored. save_table replaces the
            # table wholesale, so writing this summary flat would erase
            # the samples table (and its dilution rows) that the analyst filled
            # in on the extraction record.
            data = dict(extraction_store.load_table(b))
            data.update({
                "analyst":         sess.get("analyst", ""),
                "extraction_date": _extraction_date(sess.get("started_at")),
                "method":          sess.get("method_id", ""),
                "from_guided":     True,
                "finalized_at":    sess.get("finalized_at", ""),
                "finalized_by":    sess.get("finalized_by", ""),
            })
            # The stages' lots in the shape the extraction table keeps them:
            # the one derivation Data Review's traceability walk reads too
            # (worksheet_lots), so the copy never differs from the record.
            # The guide owns these three tables: each is replaced whole, an
            # empty one included, so a lot a correction removed does not
            # stay behind. `samples`, which the analyst fills in on the
            # extraction record, is untouched.
            from senaite.pfas import worksheet_lots
            data.update(worksheet_lots.extraction_tables(sess))
            extraction_store.save_table(b, data)
        except Exception as exc:
            logger.warning("_handle_finalize: could not write the extraction record's summary: %s", exc)

        url = "{0}?batch_uid={1}&ok=Extraction+record+finalised".format(
            self._self_url(), b.UID())
        return self._redirect(url)
