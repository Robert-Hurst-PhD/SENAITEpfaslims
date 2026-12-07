# -*- coding: utf-8 -*-
from __future__ import print_function
import json
import logging
import os
import re
from datetime import datetime

from AccessControl import getSecurityManager
from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from senaite.pfas.browser.view_helpers import ViewHelpers
from zope.annotation.interfaces import IAnnotations
from senaite.pfas import lab_time
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.perms import ReaderMixin
from senaite.pfas.browser.perms import refuse, user_fullname, user_roles_at
from senaite.pfas.uploads import content_type_for

logger = logging.getLogger("senaite.pfas.sop")

_ANN_REGISTRY  = u"senaite.pfas.sop.registry"
_ANN_REVISIONS = u"senaite.pfas.sop.{sop_id}.revisions"
_ANN_SIGNOFFS  = u"senaite.pfas.sop.{sop_id}.signoffs"
# the one controlled document that is the laboratory's QAM (its id): the
# certificate's internal quality-system statement names it
_ANN_LAB_QAM   = u"senaite.pfas.sop.lab_qam"

SOP_DIR = os.environ.get("PFAS_SOP_DIR", "/data/sops")

RISK_COLOURS = {
    "green":  range(1, 5),    # 1-4
    "yellow": range(5, 10),   # 5-9
    "orange": range(10, 15),  # 10-14
    "red":    range(15, 26),  # 15-25
}

# A document's method is stored as the method id and offered from the
# configured methods (configured_methods.choices). Records made before that
# carry one of these slugs: read-only, each resolves to its method id.
_LEGACY_SLUG_METHOD = {
    "fda":     "FDA_32PFAS",
    "epa5371": "EPA_537_1",
    "epa1633": "EPA_1633A",
}
GENERAL_LAB = "General Lab"


def method_key(slug):
    """The method id a stored slug names ("" for a lab-wide document)."""
    if not slug:
        return ""
    return _LEGACY_SLUG_METHOD.get(slug, slug)


def _method_choices():
    try:
        from bika.lims import api
        from senaite.pfas import configured_methods
        return configured_methods.choices(api.get_portal())
    except Exception as exc:                                # noqa: BLE001
        logger.warning("SOP method choices: %s", exc)
        return []


def method_label(slug, choices=None):
    """The label of a stored slug: the method's profile label, the id itself
    for a method no longer configured, "General Lab" for none."""
    key = method_key(slug)
    if not key:
        return GENERAL_LAB
    labels = dict((c["id"], c["label"]) for c in (
        _method_choices() if choices is None else choices))
    return labels.get(key, key)


# ── Document type taxonomy ──────────────────────────────────────────────────
# The lab's quality system is a hierarchy of controlled document types, not
# just SOPs. Defined ONCE here; every label, id-prefix and option list in this
# module is derived from this list — do not scatter these strings elsewhere.
#
# "code" is the stable value stored in a registry entry's "doc_type" key.
# "prefix" is the id prefix used by _next_sop_id (e.g. "SOP-001", "JA-001").
# "label" is the display label.
#
# QAPP is client-owned rather than lab-owned, but it is the SAME kind of
# controlled document (revision-controlled, sign-off, numbered) — it just
# governs one client's project instead of the whole lab. A Project (see
# senaite.pfas.content.project) points at a QAPP document id; the document
# itself carries no knowledge of which project(s) reference it.
DOC_TYPES = [
    {"code": "QAM",          "prefix": "QAM",  "label": "Quality Assurance Manual"},
    {"code": "SOP",          "prefix": "SOP",  "label": "SOP"},
    {"code": "JOB_AID",      "prefix": "JA",   "label": "Job Aid"},
    {"code": "SUPPLEMENTAL", "prefix": "SUP",  "label": "Supplemental"},
    {"code": "QAPP",         "prefix": "QAPP", "label": "QAPP (client project)"},
]

# Legacy/default: registry entries written before doc_type existed have no
# such key. They are lazily resolved as SOP at read time — see _entry_doc_type.
_DEFAULT_DOC_TYPE = "SOP"

_DOC_TYPE_BY_CODE = dict((dt["code"], dt) for dt in DOC_TYPES)


def _doc_type_info(code):
    return _DOC_TYPE_BY_CODE.get(code, _DOC_TYPE_BY_CODE[_DEFAULT_DOC_TYPE])


def _doc_type_label(code):
    return _doc_type_info(code)["label"]


def _doc_type_prefix(code):
    return _doc_type_info(code)["prefix"]


def _entry_doc_type(entry):
    """Lazy migration: a registry entry with no doc_type key resolves as SOP
    at read time. Existing SOP-nnn records are never rewritten to add one."""
    return entry.get("doc_type") or _DEFAULT_DOC_TYPE


# ── Annotation helpers ────────────────────────────────────────────────────────

def _get_registry(portal):
    ann = IAnnotations(portal)
    raw = ann.get(_ANN_REGISTRY)
    return json.loads(raw) if raw else []


def _save_registry(portal, data):
    ann = IAnnotations(portal)
    ann[_ANN_REGISTRY] = json.dumps(data)


def lab_qam_id(portal):
    return IAnnotations(portal).get(_ANN_LAB_QAM) or u""


def set_lab_qam(portal, sop_id):
    """Mark one document as the laboratory's QAM ("" clears the mark)."""
    try:
        from senaite.pfas import config_history
        config_history.track(portal, "lab_qam", "default", lambda: {"qam": lab_qam_id(portal)},
                             label=u"Laboratory QAM")
    except Exception:                                       # noqa: BLE001
        logger.warning("lab QAM change not tracked", exc_info=True)
    IAnnotations(portal)[_ANN_LAB_QAM] = sop_id or u""


def lab_qam(portal):
    """The laboratory's QAM as {"id", "title", "rev"} (rev None without an
    active revision), or None when no document in force is marked."""
    sop_id = lab_qam_id(portal)
    entry = next((e for e in _get_registry(portal) if e.get("sop_id") == sop_id), None) if sop_id else None
    if entry is None or entry.get("status") == "archived":
        return None
    rev = next((r.get("rev_num") for r in _get_revisions(portal, sop_id) if r.get("status") == "active"), None)
    return {"id": sop_id, "title": entry.get("title") or sop_id, "rev": rev}


def _rev_key(sop_id):
    return _ANN_REVISIONS.format(sop_id=sop_id)


def _sig_key(sop_id):
    return _ANN_SIGNOFFS.format(sop_id=sop_id)


def _get_revisions(portal, sop_id):
    ann = IAnnotations(portal)
    raw = ann.get(_rev_key(sop_id))
    return json.loads(raw) if raw else []


def _save_revisions(portal, sop_id, data):
    ann = IAnnotations(portal)
    ann[_rev_key(sop_id)] = json.dumps(data)


def _get_signoffs(portal, sop_id):
    ann = IAnnotations(portal)
    raw = ann.get(_sig_key(sop_id))
    return json.loads(raw) if raw else {}


def _save_signoffs(portal, sop_id, data):
    ann = IAnnotations(portal)
    ann[_sig_key(sop_id)] = json.dumps(data)


def _next_sop_id(registry, doc_type=_DEFAULT_DOC_TYPE):
    """Next id for doc_type, numbered PER TYPE off that type's prefix (e.g.
    the first job aid is JA-001 even though SOP-007 already exists).

    Matches existing ids by PREFIX, not by stored doc_type — so legacy
    entries with no doc_type key (all of them resolve to SOP, but their
    sop_id already starts with "SOP-") are counted correctly without needing
    a doc_type key at all. Existing SOP numbering is therefore unaffected."""
    prefix = _doc_type_prefix(doc_type)
    nums = []
    for entry in registry:
        parts = (entry.get("sop_id") or "").split("-")
        if len(parts) == 2 and parts[0] == prefix:
            try:
                nums.append(int(parts[1]))
            except ValueError:
                pass
    return "{0}-{1:03d}".format(prefix, max(nums) + 1 if nums else 1)


# ── View class ────────────────────────────────────────────────────────────────

class PFASSOPView(ReaderMixin, ViewHelpers, BrowserView):

    def __call__(self):
        # a reader (perms.reads_only) posts nothing here, before any handler
        refused = self.refused_reader()
        if refused is not None:
            return refused
        flatten_form(self.request)
        action = self.request.form.get("action", "")
        if self.request.method == "POST":
            if action == "upload_sop":
                return self._handle_upload()
            if action == "activate_revision":
                return self._handle_activate()
            if action == "sign_sop":
                return self._handle_sign()
            if action == "delete_sop":
                return self._handle_delete()
            if action == "restore_sop":
                return self._handle_restore()
            if action == "lab_qam":
                return self._handle_lab_qam()
        if action == "download_sop":
            return self._handle_download()
        return self.index()

    # ── Data access ──────────────────────────────────────────────────────────

    def _portal_url(self):
        return getToolByName(self.context, "portal_url")()

    def _current_user(self):
        user = getSecurityManager().getUser()
        return user

    def _current_user_id(self):
        return self._current_user().getId() or ""



    def can_manage(self):
        if self.read_only():
            return False
        roles = user_roles_at(self._portal(), self._current_user())
        return "LabManager" in roles or "Manager" in roles

    def portal_url(self):
        return self._portal_url()

    def print_control(self):
        """The register prints as a record of what was in force: each SOP's
        number and active revision are in its row, so the block names the
        register itself."""
        active = [s for s in self.list_sops() if s.get("active_rev")]
        return {"doc_id": u"Controlled documents register",
                "title": u"Controlled documents register",
                "cells": [(u"Documents in force", u"%d" % len(active))]}

    def list_sops(self):
        """Return all SOPs with their current revision info and sign-off counts."""
        portal = self._portal()
        registry = _get_registry(portal)
        result = []
        uid = self._current_user_id()
        choices = _method_choices()
        for entry in registry:
            if entry.get("status") == "archived":
                continue                      # archived SOPs live under Archived
            sop_id = entry["sop_id"]
            revs = _get_revisions(portal, sop_id)
            active_rev = None
            draft_revs = []
            for r in revs:
                if r.get("status") == "active":
                    active_rev = r
                elif r.get("status") == "draft":
                    draft_revs.append(r)
            sigs = _get_signoffs(portal, sop_id)
            # compute sign-off status for current rev
            if active_rev:
                rev_num = active_rev["rev_num"]
                signers = [v for v in sigs.values()
                           if v.get("rev_num") == rev_num]
                user_signed = uid in sigs and sigs[uid].get("rev_num") == rev_num
            else:
                signers = []
                user_signed = False
            result.append({
                "sop_id":        sop_id,
                "title":         entry.get("title", ""),
                "doc_type":      _entry_doc_type(entry),
                "doc_type_label": _doc_type_label(_entry_doc_type(entry)),
                "method_slug":  method_key(entry.get("method_slug")),
                "method_label": method_label(entry.get("method_slug"), choices),
                "category":     entry.get("category", ""),
                "description":  entry.get("description", ""),
                "status":       entry.get("status", "active"),
                "active_rev":   active_rev,
                "draft_revs":   draft_revs,
                "all_revs":     revs,
                "signer_count": len(signers),
                "user_signed":  user_signed,
            })
        return result


    def unsigned_sops(self):
        """Return SOPs with an active revision the current user hasn't signed."""
        uid = self._current_user_id()
        if not uid:
            return []
        result = []
        for sop in self.list_sops():
            if sop["active_rev"] and not sop["user_signed"]:
                result.append(sop)
        return result

    def archived_sops(self):
        """Deleted SOPs — hidden from the main list, retained for audit and to
        keep SOP-NNN numbering iterating (their numbers are never reused)."""
        portal = self._portal()
        result = []
        choices = _method_choices()
        for entry in _get_registry(portal):
            if entry.get("status") != "archived":
                continue
            result.append({
                "sop_id":       entry["sop_id"],
                "title":        entry.get("title", ""),
                "doc_type_label": _doc_type_label(_entry_doc_type(entry)),
                "method_label": method_label(entry.get("method_slug"), choices),
                "category":     entry.get("category", ""),
                "archived_by":  entry.get("archived_by", ""),
                "archived_at":  self.lab_at(entry.get("archived_at"), (entry.get("archived_at", "") or "")[:10],
                                            u"%Y-%m-%d"),
            })
        return result

    def method_options(self):
        """Method choices for the SOP form: the configured methods."""
        opts = [{"slug": "", "label": GENERAL_LAB}]
        for m in _method_choices():
            opts.append({"slug": m["id"], "label": m["label"]})
        return opts

    def filter_tabs(self):
        """Tabs for filtering the SOP list: one per configured method."""
        tabs = [{"key": "", "label": "All"}]
        for m in _method_choices():
            tabs.append({"key": m["id"], "label": m["label"]})
        tabs.append({"key": "general", "label": GENERAL_LAB})
        return tabs

    def active_tab(self):
        tab = self.request.form.get("method", "")
        return tab if tab == "general" else method_key(tab)

    def doc_type_options(self):
        """Document-type choices for the create/upload form — derived from
        the single module-level taxonomy (DOC_TYPES). is_default flags the
        type pre-selected in the form, so the template need not hardcode
        which code that is."""
        return [{"code":       dt["code"],
                 "label":      dt["label"],
                 "is_default": dt["code"] == _DEFAULT_DOC_TYPE}
                for dt in DOC_TYPES]

    def type_filter_tabs(self):
        """Tabs for filtering the document list by type, alongside the
        existing method tabs — derived from the taxonomy."""
        tabs = [{"key": "", "label": "All Types"}]
        for dt in DOC_TYPES:
            tabs.append({"key": dt["code"], "label": dt["label"]})
        return tabs

    def active_type_tab(self):
        return self.request.form.get("doc_type", "")

    # ── POST handlers ─────────────────────────────────────────────────────────

    def _handle_upload(self):
        if not self.can_manage():
            return self._redirect("?msg=permission_denied&msg_type=error")
        form = self.request.form
        sop_id   = (form.get("sop_id") or "").strip()
        title    = (form.get("title") or "").strip()
        doc_type = (form.get("doc_type") or "").strip()
        method   = (form.get("method_slug") or "").strip()
        category = (form.get("category") or "").strip()
        desc     = (form.get("description") or "").strip()
        notes    = (form.get("release_notes") or "").strip()
        upload   = form.get("sop_file")

        if not upload or not getattr(upload, "filename", None):
            return self._redirect("?msg=no_file&msg_type=error")

        # Controlled documents are PDF-only (fixed/immutable). This module
        # holds the whole controlled-document hierarchy (QAM/SOP/Job Aid/
        # Supplemental) — other documentation (logbooks) has its own home.
        if os.path.splitext(getattr(upload, "filename", "") or "")[1].lower() != ".pdf":
            return self._redirect("?msg=not_pdf&msg_type=error")

        if doc_type not in _DOC_TYPE_BY_CODE:
            doc_type = _DEFAULT_DOC_TYPE

        portal = self._portal()
        registry = _get_registry(portal)

        if not sop_id:
            # new document
            if not title:
                return self._redirect("?msg=no_title&msg_type=error")
            sop_id = _next_sop_id(registry, doc_type)
            registry.append({
                "sop_id":      sop_id,
                "title":       title,
                "doc_type":    doc_type,
                "method_slug": method or None,
                "category":    category,
                "description": desc,
                "current_rev": 0,
                "status":      "active",
            })
            _save_registry(portal, registry)
        else:
            # a revision of a document in the register only: the id names a
            # directory under SOP_DIR, and "../.." wrote outside it
            if not any(e.get("sop_id") == sop_id for e in registry) \
                    or os.path.basename(sop_id) != sop_id or sop_id in (".", ".."):
                return self._redirect("?msg=not_found&msg_type=error")
            # updating existing SOP metadata optionally
            for entry in registry:
                if entry["sop_id"] == sop_id:
                    if title:
                        entry["title"] = title
                    if category:
                        entry["category"] = category
                    if desc:
                        entry["description"] = desc
                    break
            _save_registry(portal, registry)

        # determine new rev_num
        revs = _get_revisions(portal, sop_id)
        rev_num = len(revs) + 1

        # write file
        file_data = upload.read()
        raw_name  = os.path.basename(getattr(upload, "filename", "") or "sop.pdf")
        ext       = os.path.splitext(raw_name)[1].lower() or ".pdf"
        ct = content_type_for(raw_name)
        if ct is None:
            return self._redirect("?msg=not_pdf&msg_type=error")
        safe_name = re.sub(r"[^\w\.\-]", "_", raw_name) or "sop{0}".format(ext)
        sop_dir   = os.path.join(SOP_DIR, sop_id)
        if not os.path.isdir(sop_dir):
            os.makedirs(sop_dir)
        dest_name = "rev_{0}{1}".format(rev_num, ext)
        dest_path = os.path.join(sop_dir, dest_name)
        tmp_path  = dest_path + ".tmp"
        with open(tmp_path, "wb") as fh:
            fh.write(file_data)
        os.rename(tmp_path, dest_path)

        revs.append({
            "rev_num":       rev_num,
            "filename":      safe_name,
            "filepath":      dest_path,
            "content_type":  ct,
            "uploaded_by":   self._current_user_id(),
            "uploaded_at":   lab_time.today().isoformat(),
            "status":        "draft",
            "activated_by":  None,
            "activated_at":  None,
            "release_notes": notes,
        })
        _save_revisions(portal, sop_id, revs)
        return self._redirect("?msg=uploaded&msg_type=success&sop_id={0}".format(sop_id))

    def _handle_delete(self):
        """Soft-delete: move the SOP to Archived. The registry entry is kept
        (status='archived') so SOP-NNN numbering keeps iterating and the record
        survives for audit; revisions/sign-offs/files are left intact."""
        if not self.can_manage():
            return self._redirect("?msg=permission_denied&msg_type=error")
        sop_id = (self.request.form.get("sop_id") or "").strip()
        if not sop_id:
            return self._redirect("?msg=bad_request&msg_type=error")
        portal = self._portal()
        registry = _get_registry(portal)
        found = False
        for entry in registry:
            if entry["sop_id"] == sop_id:
                entry["status"] = "archived"
                entry["archived_by"] = self._current_user_id()
                entry["archived_at"] = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
                found = True
                break
        if not found:
            return self._redirect("?msg=not_found&msg_type=error")
        _save_registry(portal, registry)
        return self._redirect("?msg=archived&msg_type=success")

    def _handle_restore(self):
        """Bring an archived SOP back into the active list."""
        if not self.can_manage():
            return self._redirect("?msg=permission_denied&msg_type=error")
        sop_id = (self.request.form.get("sop_id") or "").strip()
        if not sop_id:
            return self._redirect("?msg=bad_request&msg_type=error")
        portal = self._portal()
        registry = _get_registry(portal)
        found = False
        for entry in registry:
            if entry["sop_id"] == sop_id and entry.get("status") == "archived":
                entry["status"] = "active"
                entry.pop("archived_by", None)
                entry.pop("archived_at", None)
                found = True
                break
        if not found:
            return self._redirect("?msg=not_found&msg_type=error")
        _save_registry(portal, registry)
        return self._redirect("?msg=restored&msg_type=success")

    def lab_qam_id(self):
        return lab_qam_id(self._portal())

    def _handle_lab_qam(self):
        """The "Laboratory QAM" switch: on marks this document (and unmarks
        any other), off clears the mark."""
        if not self.can_manage():
            return self._redirect("?msg=permission_denied&msg_type=error")
        sop_id = (self.request.form.get("sop_id") or "").strip()
        portal = self._portal()
        entry = next((e for e in _get_registry(portal) if e["sop_id"] == sop_id), None)
        if entry is None or _entry_doc_type(entry) == "QAPP":
            return self._redirect("?msg=not_found&msg_type=error")
        if self.request.form.get("on") == "1":
            set_lab_qam(portal, sop_id)
            return self._redirect("?msg=qam_marked&msg_type=success")
        if lab_qam_id(portal) == sop_id:
            set_lab_qam(portal, u"")
        return self._redirect("?msg=qam_cleared&msg_type=success")

    def _handle_activate(self):
        if not self.can_manage():
            return self._redirect("?msg=permission_denied&msg_type=error")
        form = self.request.form
        sop_id  = (form.get("sop_id") or "").strip()
        rev_num = int(form.get("rev_num", 0))
        if not sop_id or not rev_num:
            return self._redirect("?msg=bad_request&msg_type=error")

        portal = self._portal()
        revs = _get_revisions(portal, sop_id)
        now  = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        uid  = self._current_user_id()

        found = False
        for r in revs:
            if r.get("status") == "active":
                r["status"] = "superseded"
            if r["rev_num"] == rev_num:
                r["status"]       = "active"
                r["activated_by"] = uid
                r["activated_at"] = now
                found = True
        if not found:
            return self._redirect("?msg=rev_not_found&msg_type=error")

        _save_revisions(portal, sop_id, revs)

        # update registry current_rev
        registry = _get_registry(portal)
        for entry in registry:
            if entry["sop_id"] == sop_id:
                entry["current_rev"] = rev_num
                break
        _save_registry(portal, registry)
        # the sign-offs stay on record: only those on the active revision
        # count as signed, so everyone signs the new revision again

        return self._redirect("?msg=activated&msg_type=success&sop_id={0}".format(sop_id))

    def _handle_sign(self):
        form     = self.request.form
        sop_id   = (form.get("sop_id") or "").strip()
        if not sop_id:
            return self._redirect("?msg=bad_request&msg_type=error")

        portal = self._portal()
        revs   = _get_revisions(portal, sop_id)
        active = next((r for r in revs if r.get("status") == "active"), None)
        if not active:
            return self._redirect("?msg=no_active_rev&msg_type=error&sop_id={0}".format(sop_id))

        uid  = self._current_user_id()
        sigs = _get_signoffs(portal, sop_id)
        from senaite.pfas.records import with_earlier
        sigs[uid] = with_earlier(sigs.get(uid), {        # an earlier revision's sign-off is kept
            "rev_num":   active["rev_num"],
            "signed_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "full_name": user_fullname(self._portal(), self._current_user()),
        })
        _save_signoffs(portal, sop_id, sigs)
        return self._redirect("?msg=signed&msg_type=success&sop_id={0}".format(sop_id))

    def _handle_download(self):
        form    = self.request.form
        sop_id  = (form.get("sop_id") or "").strip()
        rev_num = int(form.get("rev_num", 0))
        inline  = form.get("view", "0") == "1"

        if not sop_id:
            self.request.response.setStatus(400)
            return "Missing sop_id"

        portal = self._portal()
        revs   = _get_revisions(portal, sop_id)
        if rev_num:
            rev = next((r for r in revs if r["rev_num"] == rev_num), None)
        else:
            rev = next((r for r in revs if r.get("status") == "active"), None)

        if not rev or not rev.get("filepath"):
            self.request.response.setStatus(404)
            return "Revision not found"

        filepath = os.path.realpath(rev["filepath"])
        safe_root = os.path.join(os.path.realpath(SOP_DIR), "")
        if not filepath.startswith(safe_root):
            return refuse(self.request, "Forbidden")

        if not os.path.isfile(filepath):
            self.request.response.setStatus(404)
            return "File not on disk"

        fname = os.path.basename(rev.get("filename") or "sop.pdf")
        # the type the stored file's name says, never the one the browser sent
        ct = content_type_for(filepath) or content_type_for(fname)
        disposition = "inline" if (inline and ct) else "attachment"
        ct = ct or "application/octet-stream"

        with open(filepath, "rb") as fh:
            data = fh.read()

        response = self.request.response
        response.setHeader("Content-Type", ct)
        response.setHeader("X-Content-Type-Options", "nosniff")
        response.setHeader(
            "Content-Disposition",
            '{0}; filename="{1}"'.format(disposition, fname.replace('"', ""))
        )
        response.setHeader("Content-Length", str(len(data)))
        return data

    def _redirect(self, qs=""):
        base = "{0}/@@pfas-sop".format(self._portal_url())
        self.request.response.redirect("{0}{1}".format(base, qs))
        return ""

    def msg(self):
        return self.request.form.get("msg", "")

    def msg_type(self):
        return self.request.form.get("msg_type", "info")

    def selected_sop_id(self):
        return self.request.form.get("sop_id", "")

    MSG_TEXTS = {
        "uploaded":         "Document revision uploaded successfully (draft — activate when ready).",
        "activated":        "Revision activated. All users must re-sign.",
        "signed":           "Sign-off recorded.",
        "permission_denied":"You do not have permission to perform this action.",
        "no_file":          "No file was attached.",
        "no_title":         "A title is required for new documents.",
        "bad_request":      "Invalid request.",
        "rev_not_found":    "Revision not found.",
        "no_active_rev":    "No active revision to sign.",
        "not_pdf":          "Documents must be uploaded as PDF files.",
        "not_found":        "Document not found.",
        "archived":         "The document was deleted and moved to Archived.",
        "restored":         "Document restored to the active list.",
        "qam_marked":       "Marked as the laboratory's QAM, which certificates name.",
        "qam_cleared":      "No document is marked as the laboratory's QAM.",
    }

    def msg_text(self):
        return self.MSG_TEXTS.get(self.msg(), self.msg())
