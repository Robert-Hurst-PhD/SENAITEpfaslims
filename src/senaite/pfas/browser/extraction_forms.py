# -*- coding: utf-8 -*-
"""Extraction Forms: one controlled form per method.

    @@pfas-extraction-forms      the list: status, revision in force, signature;
                                 its rows open the designer, its right-click
                                 menu holds the actions
    @@pfas-extraction-form       the designer for one form's draft, or one
                                 revision read only (rev=); its POST actions
    @@pfas-extraction-form-pdf   the PDF of a revision, or of the draft

The store is senaite.pfas.extraction_forms and the rules are
senaite.pfas.form_definition; this module draws them and gates the writes.
The row builders at module level are pure, so a test reads what the page
draws. Python 2.7.
"""
from __future__ import absolute_import

import datetime
import json
import logging

from AccessControl import getSecurityManager
from plone.protect import CheckAuthenticator
from Products.CMFPlone.utils import safe_unicode
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from zExceptions import Forbidden

from senaite.pfas import extraction_forms as ef
from senaite.pfas import form_definition as fd
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.perms import TIER_CONFIG, GateMixin, deny_gated_action, is_staff, refuse
from senaite.pfas.browser.perms import reads_only, refuse_reader_post
from senaite.pfas.browser.view_helpers import ViewHelpers

logger = logging.getLogger("senaite.pfas.extraction_forms")

NOT_SIGNED = u"Not signed"
NO_FORM = u"There's no extraction form, so release isn't held for this method"
FIX_FIRST = u"Fix the problems first"
NOTHING_TO_ISSUE = u"No changes to issue"
RESTORE_FIRST = u"Restore the form first"
NO_SUCH_METHOD = u"No such method."
NO_FORM_FOR = u"No extraction form for this method."
NO_SUCH_REVISION = u"No extraction form for this revision."

# the designer's POST actions that write, each gated at the configuration right
ACTION_GATES = {"new": TIER_CONFIG, "save_draft": TIER_CONFIG, "set_form_id": TIER_CONFIG,
                "archive": TIER_CONFIG, "restore": TIER_CONFIG, "start_again": TIER_CONFIG,
                "draft_from": TIER_CONFIG, "issue": TIER_CONFIG}
WIDTH_WORDS = ((u"desktop", u"Desktop"), (u"tablet-l", u"Tablet landscape"), (u"tablet-p", u"Tablet portrait"))
COMPACT_WIDTHS = (u"tablet-l", u"tablet-p")
# the column keys a lock's binding draws
BINDING_COLUMNS = {u"amount": (u"amount", u"amount_unit"), u"final_volume": (u"final_volume_ml",),
                   u"spe_port": (u"spe_port",), u"chlorine": (u"chlorine_primary", u"chlorine_secondary")}
SCALAR_TYPES = (u"text", u"number", u"date", u"time", u"datetime")


# ── pure builders ────────────────────────────────────────────────────────────

def _show(value):
    """A stored time as the page shows it when no lab time zone is at hand."""
    from senaite.pfas import lab_time
    return lab_time.show(value or u"")


def signature_cell(portal, entry, rev):
    """The signature state of one revision, read from the ledger through
    extraction_form_signing."""
    from senaite.pfas.extraction_form_signing import signature_state
    try:
        return signature_state(portal, entry, rev)
    except Exception:                                       # noqa: BLE001
        logger.warning("signature of %s not read", entry.get("id"), exc_info=True)
        return {"state": "none", "words": u"Could not be checked", "signer": u"", "at": u""}


def revision_row(form_id, revision, signature, show=_show):
    """One line of the Revisions window. Issued and By are the ledger row's
    signer and time, never the revision's own unsigned `issued_by`; a
    difference between the two is flagged."""
    signature = signature or {}
    signer = signature.get("signer") or u""
    claimed = revision.get("issued_by") or u""
    return {"rev": revision.get("rev"),
            "words": fd.revision_words(form_id, revision.get("rev")),
            "issued": show(signature.get("at")) if signature.get("at") else u"",
            "by": signer,
            "note": revision.get("note") or u"",
            "changes": list(revision.get("changes") or []),
            "signature": signature.get("words") or NOT_SIGNED,
            "state": signature.get("state") or u"none",
            "warn": bool(signer and claimed and signer != claimed)}


def revision_rows(portal, method_id, show=_show):
    """The Revisions window's lines for one form, newest first."""
    entry = ef.read_entry(portal, method_id)
    out = []
    for rev in sorted((entry or {}).get("revs") or [], reverse=True):
        revision = ef.read_revision(portal, method_id, rev)
        if revision is not None:
            out.append(revision_row(entry["id"], revision, signature_cell(portal, entry, rev), show=show))
    return out


def _issue_off(entry, status, problems):
    if entry.get("archived"):
        return RESTORE_FIRST
    if problems:
        return FIX_FIRST
    if status["key"] == u"issued":
        return NOTHING_TO_ISSUE
    return u""


def list_rows(entries, methods, states, show=_show):
    """The list's rows: one for each entry, then one for each method with no
    form. `methods` is [(method id, name)]; `states` maps a method id to what
    the page reads for it: {"revision": the revision in force, "signature":
    its signature state, "problems": the draft's problems}."""
    names = dict(methods)
    rows, seen = [], set()
    for entry in entries:
        mid = entry["method_id"]
        seen.add(mid)
        st = states.get(mid) or {}
        revision = st.get("revision")
        status = ef.status(entry, revision)
        problems = list(st.get("problems") or [])
        sig = st.get("signature") or {}
        rows.append({
            "placeholder": False, "method_id": mid, "method": names.get(mid) or mid,
            "form_id": entry.get("id") or u"", "title": entry.get("title") or u"",
            "archived": bool(entry.get("archived")), "status": status,
            "in_force": fd.revision_words(entry["id"], revision["rev"]) if revision else u"",
            "in_force_on": show(revision.get("issued_at")) if revision else u"",
            "rev": revision["rev"] if revision else None,
            "signature": sig.get("words") or NOT_SIGNED,
            "signature_state": sig.get("state") or u"none",
            "draft": u"Saved %s by %s" % (show(entry.get("draft_at")), entry.get("draft_by") or u""),
            "note": (revision or {}).get("note") or u"",
            "problems": problems,
            "issue_off": _issue_off(entry, status, problems),
            "has_revisions": bool(entry.get("revs")),
        })
    for mid, name in methods:
        if mid not in seen:
            rows.append({"placeholder": True, "method_id": mid, "method": name or mid, "form_id": u"",
                         "title": u"", "archived": False, "status": None, "in_force": u"",
                         "in_force_on": u"", "rev": None, "signature": u"", "signature_state": u"",
                         "draft": u"", "note": NO_FORM, "problems": [], "issue_off": u"",
                         "has_revisions": False})
    return rows


def filter_rows(rows, which):
    """Active or archived forms; a method with no form is listed as active."""
    archived = which == u"archived"
    return [r for r in rows if bool(r["archived"]) == archived]


# ── pages ────────────────────────────────────────────────────────────────────

class ExtractionFormsView(ViewHelpers, GateMixin, BrowserView):
    """The list. Its actions post to the designer's address."""

    template = ViewPageTemplateFile("templates/extraction_forms.pt")

    def __call__(self):
        flatten_form(self.request)
        refused = refuse_reader_post(self.context, self.request)
        if refused is not None:
            return refused
        return self.template()

    def can_configure(self):
        """A manager who does not hold the inspector's role."""
        return GateMixin.can_configure(self) and not reads_only(self.context)

    def read_only(self):
        """The list drawn view-only (the inspector reading it)."""
        return reads_only(self.context)

    def message(self):
        form = self.request.form
        return form.get("ok") or u"", form.get("error") or u""

    def status_filter(self):
        return u"archived" if self.request.form.get("status") == "archived" else u"active"

    def _methods(self):
        from senaite.pfas import method_profile_store
        portal = self._portal()
        return [(m, self.method_name(m)) for m in sorted(method_profile_store.list_method_ids(portal))]

    def _profile(self, method_id):
        from senaite.pfas import method_profile_store
        try:
            return method_profile_store.get_profile(self._portal(), method_id)
        except Exception:                                   # noqa: BLE001
            logger.warning("profile of %s not read", method_id, exc_info=True)
            return {}

    def _states(self, entries):
        from senaite.pfas import result_inputs
        portal = self._portal()
        out = {}
        for entry in entries:
            mid = entry["method_id"]
            revision = ef.in_force(portal, mid)
            profile = self._profile(mid)
            draft = entry.get("draft") or {}
            problems = fd.problems(draft, profile)
            try:
                problems = problems + result_inputs.form_problems(
                    draft, result_inputs.needed(profile), ef.composed_renames(portal, mid))
            except Exception:                               # noqa: BLE001
                logger.warning("lock problems of %s not read", mid, exc_info=True)
            out[mid] = {"revision": revision, "problems": problems,
                        "signature": signature_cell(portal, entry, revision["rev"]) if revision else None}
        return out

    def load(self):
        """(rows, words): the rows of the chosen filter, or one line of words
        when a stored form cannot be read."""
        try:
            entries = ef.entries(self._portal())
        except ef.FormUnreadable as exc:
            return [], u"%s" % exc
        rows = list_rows(entries, self._methods(), self._states(entries),
                         show=lambda v: self.lab_at(v, _show(v)))
        return filter_rows(rows, self.status_filter()), u""

    def revisions(self, method_id):
        """The Revisions window's lines for one form, newest first."""
        return revision_rows(self._portal(), method_id, lambda v: self.lab_at(v, _show(v)))

    def new_methods(self):
        """The methods that have no form: what New form offers."""
        have = set(e["method_id"] for e in ef.entries(self._portal()))
        return [(m, n) for m, n in self._methods() if m not in have]


def lock_map(locks, stage):
    """{column key or element id: lock class} for one stage: the columns and
    elements that record a value the results need (the strongest class wins)."""
    from senaite.pfas import result_inputs
    rank = dict((c, i) for i, c in enumerate(result_inputs.CLASSES))
    out = {}

    def put(key, cls):
        if key and (key not in out or rank[cls] < rank[out[key]]):
            out[key] = cls
    fields = [f for f in (stage or {}).get("fields") or [] if isinstance(f, dict)]
    for lock in locks or []:
        cls, binding, role = lock.get("class"), lock.get("binding"), lock.get("role")
        if cls not in rank or not binding:
            continue
        for key in BINDING_COLUMNS.get(binding, ()):
            put(key, cls)
        if binding == u"is_volume" and role:
            put(u"is_volume:%s" % role, cls)
        for f in fields:
            same = ((f.get("type") == u"sample_capture" and f.get("binding") == binding) or
                    (f.get("type") == u"member_column" and f.get("binding") == binding and
                     (binding != u"is_volume" or f.get("role") == role)) or
                    (binding == u"reagent_role" and f.get("type") == u"reagent_role" and f.get("label") == role))
            if same:
                put(f.get("eid"), cls)
    return out


def palette_reasons(profile, matrices):
    """Why a per-sample column is off in the Add dialog: {"chlorine", "water_added"}
    words (u"" when on) and {"is_volume": {role: words}}."""
    from senaite.pfas.method_profile_sections import bench_checks
    checks = [bench_checks(profile, m) for m in matrices] or [bench_checks(profile, None)]
    out = {u"chlorine": u"", u"water_added": u"", u"is_volume": {}}
    if not any(c["chlorine"] for c in checks):
        out[u"chlorine"] = u"No matrix of this method uses the chlorine check"
    if not any(c["water_added_ml"] for c in checks):
        out[u"water_added"] = u"No matrix of this method sets a volume of water to add"
    for stage in (profile or {}).get("extraction_stages") or []:
        for role, entry in ((stage or {}).get("quantities") or {}).items():
            if isinstance(entry, dict) and entry.get("basis") != u"member":
                out[u"is_volume"][role] = u"%s is added once per worksheet, so it has no per-sample column" % role
    return out


def question_caps():
    """{question type: [the controls its tools panel offers]}: the logbook
    schema's caps for the type, with the text size every question takes and
    the width the five scalar types take."""
    from senaite.pfas import logbook_schema as LS, stage_form
    out = {}
    for t in stage_form.GENERIC_TYPES:
        caps = [c for c in sorted(LS.CAPS_BY_TYPE.get(t, ())) if c not in (u"correctable", u"lot_type", u"columns",
                                                                         u"default_rows", u"description")]
        if t in SCALAR_TYPES and u"width" not in caps:
            caps.append(u"width")
        if t != u"section" and u"width" in caps and t not in SCALAR_TYPES:
            caps.remove(u"width")
        caps.append(u"text")
        out[t] = caps
    return out


def resolve(portal, known, form=u"", method_id=u"", rev=u""):
    """The form an address names: {"method_id", "entry", "rev", "revision"}, or
    {"error": words} for a method, form or revision that does not exist. It
    reads and never writes."""
    try:
        if form:
            mid = ef.method_for_form(portal, form)
            if not mid or ef.read_entry(portal, mid) is None:
                return {"error": NO_FORM_FOR}
        else:
            mid = method_id
            if not mid or (mid not in known and ef.read_entry(portal, mid) is None):
                return {"error": NO_SUCH_METHOD}
        entry = ef.read_entry(portal, mid)
        number = revision = None
        if rev not in (u"", None):
            try:
                number = int(rev)
            except (TypeError, ValueError):
                return {"error": NO_SUCH_REVISION}
            if entry is None or number not in (entry.get("revs") or []):
                return {"error": NO_SUCH_REVISION}
            revision = ef.read_revision(portal, mid, number)
            if revision is None:
                return {"error": NO_SUCH_REVISION}
    except ef.FormUnreadable as exc:
        return {"error": u"%s" % exc}
    return {"method_id": mid, "entry": entry, "rev": number, "revision": revision}


def _text(form, key, default=u""):
    """A form value as text: Python 2 forms deliver UTF-8 bytes."""
    value = form.get(key)
    return safe_unicode(value) if value is not None else default


def _who():
    return getSecurityManager().getUser().getId()


def _now():
    return datetime.datetime.utcnow().replace(microsecond=0).isoformat()


def _track(portal, method_id, action, reason=u""):
    """Register the form in Config History, before the write that follows."""
    ef.track_entry(portal, method_id, action, reason)


class _Address(ViewHelpers):
    """What both addresses read: the form, method or revision a query names."""

    def _known(self):
        from senaite.pfas import method_profile_store
        return method_profile_store.list_method_ids(self._portal())

    def _profile(self, method_id):
        from senaite.pfas import method_profile_store
        try:
            return method_profile_store.get_profile(self._portal(), method_id) or {}
        except Exception:                                   # noqa: BLE001
            logger.warning("profile of %s not read", method_id, exc_info=True)
            return {}

    def address(self):
        if "_address" not in self.__dict__:
            form = self.request.form
            self._address = resolve(self._portal(), self._known(), _text(form, "form").strip(),
                                    _text(form, "method_id").strip(), _text(form, "rev").strip())
        return self._address


class ExtractionFormView(_Address, GateMixin, BrowserView):
    """The designer: one form's draft, or one revision read only. Every write
    is a POST action, gated, checked for CSRF and tracked before the store is
    called; the stage canvas is redrawn by `render_stage`, which writes nothing."""

    template = ViewPageTemplateFile("templates/extraction_form.pt")
    _stage_template = ViewPageTemplateFile("templates/extraction_stage_macros.pt")
    _fragment = ViewPageTemplateFile("templates/extraction_form_stage.pt")

    # ── what the shared stage macros ask of the view ─────────────────────────
    # (the designer draws no bench data: every stage is drawn in design mode)

    @property
    def stage_macros(self):
        return self._stage_template.macros

    def stage_confirmed(self):
        return []

    def total_stages(self):
        return len(((self.state().get("definition") or {}).get("stages")) or [])

    def is_processing_stage(self, stage):
        return False

    def homogenisation_rows(self):
        return []

    def sample_card_json(self):
        return json.dumps({"column": u"", "rows": []})

    # ── the request ──────────────────────────────────────────────────────────

    def __call__(self):
        flatten_form(self.request)
        # every post but the stage redraw changes the form: never the
        # inspector's
        if _text(self.request.form, "action") != "render_stage":
            refused = refuse_reader_post(self.context, self.request)
            if refused is not None:
                return refused
        if self.request.method == "POST":
            return self._post()
        return self.template()

    def can_configure(self):
        """A manager who does not hold the inspector's role."""
        return GateMixin.can_configure(self) and not reads_only(self.context)

    def reader(self):
        """A reader (perms.reads_only) is shown the form as a preview: the
        stage's controls and the tools' fields are drawn disabled, on the
        first paint and on every redraw, so nothing looks pressable or
        typeable. Everyone else sees the designer as before."""
        return reads_only(self.context)

    def _post(self):
        req = self.request
        form = req.form
        action = _text(form, "action")
        if action == "render_stage":
            return self._redraw(form)
        denied = deny_gated_action(self.context, req, action, ACTION_GATES)
        if denied is not None:
            return denied
        handler = getattr(self, "_act_%s" % action, None) if action in ACTION_GATES else None
        if handler is None:
            req.response.setStatus(400)
            return u"Unknown action."
        try:
            CheckAuthenticator(req)
        except Forbidden:
            return refuse(req, "Forbidden")
        return handler(_text(form, "method_id").strip() or ef.method_for_form(self._portal(), _text(form, "form").strip()) or u"", form)

    def _json(self, ok, status=200, **extra):
        resp = self.request.response
        resp.setHeader("Content-Type", "application/json")
        resp.setStatus(status)
        body = {"ok": bool(ok)}
        body.update(extra)
        return json.dumps(body)

    def _done(self, method_id, ok, text, to_list=False):
        """Back to the designer (or the list) with a line of words."""
        from six.moves.urllib.parse import urlencode, quote
        base = self.portal_url() + (u"/@@pfas-extraction-forms" if to_list else u"/@@pfas-extraction-form")
        query = {u"ok" if ok else u"error": text.encode("utf-8")}
        if not to_list:
            query[u"method_id"] = method_id.encode("utf-8")
        self.request.response.redirect(u"%s?%s" % (base, urlencode(query)))
        return u""

    def _need_form(self, method_id):
        """The words when the method has no form; u"" when it has one."""
        return u"" if ef.read_entry(self._portal(), method_id) is not None else NO_FORM_FOR

    # ── the actions ──────────────────────────────────────────────────────────

    def _act_new(self, method_id, form):
        portal = self._portal()
        if not method_id or method_id not in self._known():
            return self._done(method_id, False, NO_SUCH_METHOD, to_list=True)
        profile = self._profile(method_id)
        _track(portal, method_id, u"new")
        try:
            entry = ef.new(portal, method_id, profile, _who(), _now())
        except ValueError as exc:
            return self._done(method_id, False, u"%s" % exc, to_list=True)
        return self._done(method_id, True, u"%s made from the method's stages." % entry["id"])

    def _act_save_draft(self, method_id, form):
        portal = self._portal()
        words = self._need_form(method_id)
        if words:
            return self._json(False, 404, message=words)
        try:
            definition = json.loads(_text(form, "definition_json"))
            if not isinstance(definition, dict):
                raise ValueError("not a form")
        except ValueError:
            return self._json(False, 400, message=u"Cannot read the form to save.")
        profile = self._profile(method_id)
        _track(portal, method_id, u"save_draft")
        try:
            entry, problems = ef.save_draft(portal, method_id, definition, _text(form, "stamp"), _who(), _now(),
                                            profile=profile)
        except ef.StaleDraft as exc:
            return self._json(False, 409, stale=True, message=u"%s" % exc)
        # the same refusals the page and the Issue dialog show, the values the results need included
        problems = problems + self._lock_problems(method_id, entry["draft"], profile)
        return self._json(True, stamp=entry["draft_fingerprint"], problems=problems,
                          warnings=fd.warnings(entry["draft"], profile), message=u"Draft saved.")

    def _lock_problems(self, method_id, draft, profile):
        from senaite.pfas import result_inputs
        try:
            return result_inputs.form_problems(draft, result_inputs.needed(profile),
                                               ef.composed_renames(self._portal(), method_id))
        except Exception:                                   # noqa: BLE001
            logger.warning("lock problems of %s not read", method_id, exc_info=True)
            return []

    def _act_set_form_id(self, method_id, form):
        portal = self._portal()
        words = self._need_form(method_id)
        if words:
            return self._done(method_id, False, words, to_list=True)
        _track(portal, method_id, u"set_form_id")
        words = ef.set_form_id(portal, method_id, _text(form, "form_id").strip())
        return self._done(method_id, not words, words or u"Form id set.")

    def _act_archive(self, method_id, form):
        return self._archive(method_id, True)

    def _act_restore(self, method_id, form):
        return self._archive(method_id, False)

    def _archive(self, method_id, archived):
        portal = self._portal()
        words = self._need_form(method_id)
        if words:
            return self._done(method_id, False, words, to_list=True)
        if archived:
            _track(portal, method_id, u"archive")
            ef.archive(portal, method_id)
        else:
            _track(portal, method_id, u"restore")
            ef.restore(portal, method_id)
        return self._done(method_id, True, u"Form archived." if archived else u"Form restored.", to_list=True)

    def _act_start_again(self, method_id, form):
        portal = self._portal()
        words = self._need_form(method_id)
        if words:
            return self._done(method_id, False, words, to_list=True)
        profile = self._profile(method_id)
        _track(portal, method_id, u"start_again")
        try:
            ef.start_again(portal, method_id, profile, _who(), _now())
        except ValueError as exc:
            return self._done(method_id, False, u"%s" % exc)
        return self._done(method_id, True, u"The draft is made again from the method's stages.")

    def _act_draft_from(self, method_id, form):
        portal = self._portal()
        words = self._need_form(method_id)
        if words:
            return self._done(method_id, False, words, to_list=True)
        try:
            rev = int(_text(form, "rev"))
        except ValueError:
            return self._done(method_id, False, NO_SUCH_REVISION)
        profile = self._profile(method_id)
        _track(portal, method_id, u"draft_from")
        try:
            ef.draft_from(portal, method_id, rev, _who(), _now(), profile=profile)
        except ValueError as exc:
            return self._done(method_id, False, u"%s" % exc)
        return self._done(method_id, True, u"The draft is made from revision %d." % rev)

    def _act_issue(self, method_id, form):
        from senaite.pfas.browser.extraction_form_issue import handle_issue
        ok, message = handle_issue(self, method_id)
        return self._done(method_id, ok, message)

    # ── the canvas redraw ────────────────────────────────────────────────────

    def _qc_roles(self, method_id, matrix):
        from senaite.pfas import extraction_batch, project_specs
        profile = project_specs.profile_for_batch(self._portal(), None, method_id, matrix)
        planned = extraction_batch.plan_qc(profile, {}, 3)
        return [r for r in extraction_batch.QC_ROLES if planned.get(r, 0) > 0]

    def _redraw(self, form):
        """A redraw writes nothing: the staff view right is enough, and the
        request is still checked for CSRF."""
        if not is_staff(self.context):
            return refuse(self.request)
        try:
            CheckAuthenticator(self.request)
        except Forbidden:
            return refuse(self.request, "Forbidden")
        return self._render_stage(form)

    def _render_stage(self, form):
        """The stage fragment for a definition that is not saved: nothing is written."""
        from senaite.pfas import extraction_stage, result_inputs
        req = self.request
        try:
            definition = json.loads(_text(form, "definition_json"))
            stages = fd.plan_stages(definition)
        except (ValueError, TypeError, AttributeError):
            req.response.setStatus(400)
            return u"Cannot read the form to draw."
        method_id = _text(form, "method_id").strip()
        stage_id = _text(form, "stage_id")
        stage = next((st for st in stages if st.get("id") == stage_id), None)
        if stage is None:
            req.response.setStatus(404)
            return u"No such stage."
        matrix = _text(form, "matrix")
        width = _text(form, "width")
        width = width if width in extraction_stage.WIDTHS else None
        profile = self._profile(method_id)
        rows = extraction_stage.example_rows(self._qc_roles(method_id, matrix))
        locks = lock_map(result_inputs.needed(profile, matrix or None), stage)
        data = extraction_stage.stage_view(stage, rows, matrix, u"design", locks,
                                           definition.get("text") or u"normal", width)
        req.response.setHeader("Content-Type", "text/html; charset=utf-8")
        return self._fragment(view_data=data, compact=width in COMPACT_WIDTHS, locked=self.reader())

    # ── what the page draws ──────────────────────────────────────────────────

    def message(self):
        form = self.request.form
        return _text(form, "ok"), _text(form, "error")

    def list_url(self):
        return u"%s/@@pfas-extraction-forms" % self.portal_url()

    def read_only(self):
        """A revision, an archived form, or a person without the right draws
        the page view only (main[data-readonly])."""
        st = self.state()
        if st.get("error"):
            return False
        return bool(st["readonly"])

    def state(self):
        if "_state" not in self.__dict__:
            self._state = self._build_state()
        return self._state

    def _build_state(self):
        addr = self.address()
        if addr.get("error"):
            return {"error": addr["error"], "readonly": False}
        method_id, entry = addr["method_id"], addr["entry"]
        st = {"error": u"", "method_id": method_id, "method": self.method_name(method_id), "entry": entry,
              "no_form": entry is None, "can": self.can_configure(), "rev": addr["rev"]}
        if entry is None:
            st["readonly"] = not st["can"]
            return st
        portal = self._portal()
        profile = self._profile(method_id)
        revision = addr["revision"]
        in_force = ef.in_force(portal, method_id)
        definition = revision["definition"] if revision else (entry.get("draft") or {})
        matrices = [m for m in profile.get("supported_matrices") or [] if m]
        matrix = _text(self.request.form, "matrix")
        matrix = matrix if matrix in matrices else (matrices[0] if matrices else u"")
        stages = [s for s in definition.get("stages") or [] if isinstance(s, dict)]
        wanted = _text(self.request.form, "stage")
        selected = wanted if wanted in [s.get("id") for s in stages] else (stages[0].get("id") if stages else u"")
        st.update({
            "profile": profile, "form_id": entry["id"], "title": entry.get("title") or u"",
            "revision": revision, "in_force": in_force, "definition": definition,
            "readonly": bool(revision) or bool(entry.get("archived")) or not st["can"],
            "archived": bool(entry.get("archived")), "stamp": entry.get("draft_fingerprint") or u"",
            "matrices": matrices, "matrix": matrix, "stage": selected,
            "stages": [{"id": s.get("id"), "name": s.get("name") or u"", "order": s.get("order"),
                        "selected": s.get("id") == selected} for s in stages],
            "newest": ef.newest(entry), "ever_issued": ef.ever_issued(entry),
            "state_words": self._state_words(entry, revision),
        })
        if revision is None:
            from senaite.pfas import result_inputs
            locks = result_inputs.needed(profile, matrix or None)
            renames = ef.composed_renames(portal, method_id)
            st["locks"] = locks
            st["lock_rows"] = self.lock_rows(locks, definition)
            st["untagged"] = result_inputs.untagged_words(profile)
            st["waiting"] = result_inputs.waiting(profile, matrix or None)
            refusals = fd.problems(definition, profile) + result_inputs.form_problems(definition, locks, renames)
            st["problems"] = refusals
            st["warnings"] = fd.warnings(definition, profile)
            st["drift"] = ef.drift_words(entry, profile)
            st["can_start_again"] = not st["ever_issued"]
            st["changes"] = fd.changes(in_force["definition"] if in_force else None, definition)
        return st

    @staticmethod
    def _state_words(entry, revision):
        if revision is not None:
            return u"%s, read only" % fd.revision_words(entry["id"], revision["rev"])
        newest = ef.newest(entry)
        return u"Draft of rev %d" % (newest + 1) if newest else u"Draft, with no revision issued yet"

    @staticmethod
    def lock_rows(locks, definition):
        """The tools panel's "Values the results need": each lock with where
        it sits (the stage and element that record it, if any)."""
        from senaite.pfas import result_inputs
        out = []
        for lock in locks:
            where = {u"stage": u"", u"eid": u""}
            for stage in definition.get("stages") or []:
                hit = [k for k, cls in lock_map([lock], stage).items() if k.startswith(u"e_")]
                if hit:
                    where = {u"stage": stage.get("id") or u"", u"eid": hit[0]}
                    break
            out.append({"key": lock["key"], "label": lock["label"], "class": lock["class"],
                        "class_words": result_inputs.CLASS_WORDS[lock["class"]],
                        "icon": result_inputs.CLASS_ICON[lock["class"]], "why": lock.get("why") or u"",
                        "stage": where["stage"], "eid": where["eid"]})
        return out

    def stage_fragment(self):
        """The selected stage drawn for the first paint, as render_stage draws it."""
        from senaite.pfas import extraction_stage, result_inputs
        st = self.state()
        if st.get("error") or st.get("no_form") or not st.get("stage"):
            return u""
        stages = fd.plan_stages(st["definition"])
        stage = next((s for s in stages if s.get("id") == st["stage"]), None)
        if stage is None:
            return u""
        rows = extraction_stage.example_rows(self._qc_roles(st["method_id"], st["matrix"]))
        locks = lock_map(result_inputs.needed(st["profile"], st["matrix"] or None), stage)
        data = extraction_stage.stage_view(stage, rows, st["matrix"], u"design", locks,
                                           st["definition"].get("text") or u"normal", u"desktop")
        return self._fragment(view_data=data, compact=False, locked=self.reader())

    def revisions(self):
        return revision_rows(self._portal(), self.state()["method_id"], lambda v: self.lab_at(v, _show(v)))

    def definition_json(self):
        return json.dumps(self.state()["definition"], sort_keys=True)

    def issue_title(self):
        st = self.state()
        return u"Issue %s" % fd.revision_words(st["form_id"], (st["newest"] or 0) + 1)

    def locked_json(self):
        """{element id: lock class} of every element a value the results or the method need is recorded in."""
        st = self.state()
        out = {}
        for stage in (st.get("definition") or {}).get("stages") or []:
            eids = set(f.get("eid") for f in stage.get("fields") or [])
            for key, cls in lock_map(st.get("locks") or [], stage).items():
                if key in eids and cls in (u"results", u"method"):
                    out[key] = cls
        return json.dumps(out, sort_keys=True)

    def palette_json(self):
        st = self.state()
        return json.dumps(palette_reasons(st.get("profile"), st.get("matrices") or []), sort_keys=True)

    def equipment_pool_json(self):
        """The equipment pool for the designer's Add equipment dialog, grouped
        by type: every item, active or not, with the state that decides whether
        it can be picked."""
        from senaite.pfas.bench_queue import pool_rows
        try:
            from senaite.pfas import facility_qc as fq
            from senaite.pfas.browser.equipment import pool_state
            return json.dumps(pool_rows(fq.list_units(False), pool_state), sort_keys=True)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("equipment pool: %s", exc)
            return u"[]"

    def read_kinds_json(self):
        """{equipment label: "mass" | "volume"} for each label the form's stages
        list: what the designer's Read with offers as a default."""
        from senaite.pfas import stage_form
        out = {}
        for stage in (self.state().get("definition") or {}).get("stages") or []:
            for label in stage_form.read_labels(stage) + [
                    (i.get("type") or u"") for i in stage.get("equipment_items") or [] if isinstance(i, dict)]:
                kind = stage_form.instrument_kind(label)
                if kind:
                    out[label] = kind
        return json.dumps(out, sort_keys=True)

    def caps_json(self):
        return json.dumps(question_caps(), sort_keys=True)

    def widths(self):
        return WIDTH_WORDS

    def revision_changes(self):
        return self.state().get("changes") or []

    def issue_warnings(self):
        """The Issue dialog's warnings, in the order of the design: the cross
        checks' warnings, the store's, and for the first revision the word of
        caution."""
        st = self.state()
        if st.get("error") or st.get("no_form") or st.get("revision"):
            return []
        portal = self._portal()
        out = []
        try:
            _refusals, warns = fd.cross_checks(st["definition"], st["in_force"], st["profile"])
            out.extend(warns)
        except Exception:                                   # noqa: BLE001
            logger.warning("cross checks not read", exc_info=True)
        out.extend(ef.issue_warnings(portal, st["method_id"], st["definition"], st["profile"]))
        if not st["ever_issued"]:
            out.append(u"Made from the method's stages as they are. Make the stage changes you want before you issue it")
        return out

    def issue_esig(self):
        """The sign dialog's content for the issue: the form and its PDF as issued."""
        from senaite.pfas.browser.perms import signed_in_name
        st = self.state()
        try:
            from senaite.pfas.esig import signing
            meaning = signing.meaning_label("issued")
        except Exception:                                   # noqa: BLE001
            meaning = u"Issued by"
        nxt = (st.get("newest") or 0) + 1
        return {"record": st.get("form_id") or u"", "revision": u"%d" % nxt, "hash_prefix": u"",
                "content_text": u"The form and its PDF as issued", "meaning_label": meaning,
                "signer_name": signed_in_name(self.context), "action": u"issue", "form_id": u"ef-issue-form",
                "button_label": u"Sign and issue", "no_note": True}


class ExtractionFormPdfView(_Address, BrowserView):
    """The PDF of a revision (rev=), or of the draft marked DRAFT."""

    def __call__(self):
        refused = refuse_reader_post(self.context, self.request)
        if refused is not None:
            return refused
        addr = self.address()
        resp = self.request.response
        if addr.get("error") or addr.get("entry") is None:
            resp.setStatus(404)
            resp.setHeader("Content-Type", "text/plain; charset=utf-8")
            return addr.get("error") or NO_FORM_FOR
        from senaite.pfas.browser.extraction_form_pdf import pdf_response
        return pdf_response(self, addr["method_id"], addr["rev"])
