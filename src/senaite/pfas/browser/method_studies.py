# -*- coding: utf-8 -*-
"""Method studies (@@pfas-method-studies). Python 2.7.

The list of studies and one study at a time (?id=MS-0001): its replicates,
drawn from the QC database (study_data), the calculation per analyte
(method_studies), documented exclusions, and QA approval. Approval freezes
the results, writes the study's MDL / RL to the method profile (recorded in
configuration history with the study as its source) and freezes the packet
PDF under /data/qc/studies/.

Staff create studies and exclude results with a reason; approval and
assigning a study's parts to analysts (study_runs: one worksheet per part)
are manager tier (perms.TIER_CONFIG). A reference sample's receipt is
recorded on Reagent Inventory's Reference samples, beside its CoA.
"""
from __future__ import absolute_import, unicode_literals

import logging
import os
import sqlite3
from datetime import datetime, timedelta

from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.pfas import lab_time
from senaite.pfas import print_doc
from senaite.pfas import study_data as sd
from senaite.pfas import study_records as sr
from senaite.pfas import study_runs as sru
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.perms import ReaderMixin
from senaite.pfas.browser.perms import TIER_CONFIG, GateMixin, deny_gated_action, is_staff, refuse
from senaite.pfas.paths import is_plain_name
from senaite.pfas.browser.view_helpers import MethodNames, send_pdf

logger = logging.getLogger("senaite.pfas.browser.method_studies")

GATES = {"approve": TIER_CONFIG, "assign": TIER_CONFIG, "charts": TIER_CONFIG,
         "delete_draft": TIER_CONFIG, "design_entry": TIER_CONFIG}
QC_DB = os.environ.get("PFAS_QC_DB", "/data/qc/pfas_qc_results.db")
PDF_DIR = os.path.join(os.path.dirname(QC_DB), "studies")


def _now():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")


def _user():
    from plone import api as papi
    try:
        u = papi.user.get_current()
        return u.getProperty("fullname") or u.getId()
    except Exception:                                       # noqa: BLE001
        return u""


def _run_label(batch, when, values):
    """A run offered for the IDC's peak asymmetry: "WS-346 · 2026-11-10 ·
    PFBA 1.12, PFPeA 1.05"."""
    shown = u", ".join(u"%s %s" % (v.get("analyte") or u"", u"%.2f" % v["factor"]
                                   if v.get("factor") is not None else u"not measured")
                       for v in values or [])
    return u" · ".join(x for x in (batch, when, shown) if x)


class PFASMethodStudiesView(ReaderMixin, BrowserView, GateMixin, MethodNames):

    template = ViewPageTemplateFile("templates/method_studies.pt")
    print_template = ViewPageTemplateFile("templates/method_study_pdf.pt")

    def may_open(self):
        """Lab staff only. Help draws its link only when this holds."""
        return is_staff(self.portal())

    def __call__(self):
        # a reader (perms.reads_only) posts nothing here, before any handler
        refused = self.refused_reader()
        if refused is not None:
            return refused
        flatten_form(self.request)
        if not self.may_open():
            return refuse(self.request)
        f = self.request.form
        self.message, self.error = u"", u""
        if f.get("pdf") and self.record() is not None:
            return self._serve_pdf()
        if f.get("certificate") and self.record() is not None:
            return self._serve_certificate()
        if f.get("asymmetry_pdf") and self.record() is not None:
            return self._serve_asymmetry()
        if f.get("evidence_file") and self.record() is not None:
            return self._serve_evidence()
        if self.request.method == "POST":
            action = f.get("action") or u""
            denied = deny_gated_action(self.context, self.request, action, GATES)
            if denied is not None:
                return denied
            try:
                from plone.protect import CheckAuthenticator
                CheckAuthenticator(self.request)
            except ImportError:
                pass
            if action == "create":
                return self._create()
            if action == "exclude":
                self._exclude()
            elif action == "save_pt":
                self._save_pt()
            elif action == "approve":
                self._approve()
            elif action == "assign":
                self._assign()
            elif action == "charts":
                self._charts()
            elif action == "idc_save":
                self._save_idc()
            elif action == "design_entry":
                self._design_entry()
            elif action == "delete_draft":
                return self._delete_draft()
        return self.template()

    # ── identity ───────────────────────────────────────────────────────────
    def portal(self):
        return getToolByName(self.context, "portal_url").getPortalObject()

    def portal_url(self):
        return self.portal().absolute_url()

    def records(self):
        if not hasattr(self, "_records"):
            self._records = sr.load(self.portal())
        return self._records

    SHOW = ((u"open", u"Open"), (u"finished", u"Finished"), (u"all", u"All"))

    def show(self):
        """The list's filter: open (drafts), finished (approved or replaced)
        or all; open when none is asked for."""
        asked = (self.request.form.get("show") or u"").strip()
        return asked if asked in dict(self.SHOW) else u"open"

    def shows(self):
        base = u"%s/@@pfas-method-studies" % self.portal_url()
        return [{"label": label, "on": key == self.show(),
                 "url": u"%s?show=%s" % (base, key)} for key, label in self.SHOW]

    def listed(self):
        return sr.filtered(list(reversed(self.records())), self.show())

    def counts_text(self):
        return u"%d open, %d finished" % sr.counts(self.records())

    def status_label(self, status):
        return {sr.DRAFT: u"Open", sr.APPROVED: u"Approved", sr.SUPERSEDED: u"Replaced"}.get(status, status)

    def show_form(self):
        """The new-study form: asked for, or kept after a refused create."""
        f = self.request.form
        if self.read_only():
            return False
        return bool(f.get("new")) or f.get("action") == u"create"

    def can_start_new(self):
        return self.record() is None and not self.show_form() and not self.read_only()

    def mdl_due(self):
        """Annual MDL verification: when each method x matrix is due."""
        return sr.mdl_due(self.records(), lab_time.today().isoformat())

    def print_css(self):
        rec = self.record() or {}
        return print_doc.document_css(u"Method study %s" % rec.get("id", u""), None,
                                      print_doc.current_user_label(self.context), size="letter")

    def when(self, value):
        """A study's stamp, stored on the server's clock as "... UTC", on the
        laboratory's clock; as stored while no zone converts."""
        return print_doc.lab_or(value, value or u"")

    def screen_when(self, value):
        """The same stamp for a screen, which names no zone."""
        import re
        return re.sub(r"\s*UTC$", u"", self.when(value) or u"")

    def print_head(self):
        rec = self.record() or {}
        approved = u" ".join(x for x in (rec.get("approved_by"), self.when(rec.get("approved_at"))) if x)
        cells = [(u"Study", rec.get("id", u"")), (u"Kind", self.kind_label(rec.get("kind"))),
                 (u"Method", u"%s / %s" % (self.method_name(rec.get("method")), rec.get("matrix", u""))),
                 (u"Status", rec.get("status", u"")), (u"Approved", approved)]
        from senaite.pfas.browser.coa_document import _logo_uri
        ps = print_doc.print_settings(self.context)
        # WeasyPrint draws it from a string, without the site: the logo is its picture
        return print_doc.head_html(ps, u"Method study %s" % rec.get("id", u""), cells, logo=_logo_uri(ps))

    def record(self):
        return sr.find(self.records(), (self.request.form.get("id") or u"").strip())

    def kinds(self):
        """The study kinds, and every template designed in the Study Designer."""
        from senaite.pfas import study_templates as st
        from senaite.pfas import method_engine
        run = set(k for m in self.methods() for k in method_engine.study_kinds(self.profile(m)))
        return ([(k, l) for k, l in sd.KINDS if k in run]
                + [(u"tpl:%s" % t["id"], t["name"]) for t in st.load(self.portal())])

    def kind_label(self, kind, rec=None):
        if kind == "designed":
            return ((rec or self.record() or {}).get("design") or {}).get("name") or u"Designed study"
        return sd.KIND_LABELS.get(kind, kind)

    def methods(self):
        from senaite.pfas.method_profile_store import list_method_ids
        return list_method_ids(self.portal())

    def method_choices(self):
        """[{"id", "label"}] of the configured methods."""
        from senaite.pfas import configured_methods
        return configured_methods.choices(self.portal())

    def profile(self, method_id=None):
        from senaite.pfas.method_profile_store import raw_profile
        rec = self.record()
        return raw_profile(self.portal(), method_id or (rec or {}).get("method")) or {}

    def matrices(self):
        out = []
        for m in self.methods():
            for x in self.profile(m).get("supported_matrices") or []:
                if x not in out:
                    out.append(x)
        return out

    def spike_roles(self):
        """The spiked QC types any of the methods runs: the MDL's
        spiked-replicate choices (checked against the chosen method on
        create)."""
        out = set()
        for m in self.methods():
            out.update(sd.spike_role_choices(self.profile(m)))
        return [c for c in sd.SPIKED_ROLES if c in out]

    def preparations(self):
        """The study design's preparations: the blanks and the spike levels."""
        return list(sd.PREPARATIONS)

    def spike_role(self, rec):
        return sd.spike_role(rec)

    def blank_role(self, rec):
        return sd.blank_role(self.profile(rec.get("method"))) or u""

    def default_since(self):
        return (lab_time.today() - timedelta(days=365 * sd.MDL_MONTHS // 12)).isoformat()

    # ── the data ───────────────────────────────────────────────────────────
    def _levels(self, batch_ids):
        """{(worksheet, injection): spike level label} from the extraction
        batches' members."""
        from senaite.pfas import extraction_batch as eb
        from bika.lims import api
        out = {}
        cat = api.get_tool("senaite_catalog_worksheet")
        for bid in batch_ids:
            for b in cat(portal_type="Worksheet", id=bid):
                for m in eb.load(b.getObject()):
                    if m.get("injection"):
                        out[(bid, m["injection"])] = m.get("level") or u""
        return out

    left_out = ()
    REVIEWED_STATES = ("verified", "published")

    def _reviewed(self, batch_ids):
        """The worksheets among `batch_ids` that passed technical review: core
        verified or published, or -- a study worksheet, which has no analyses
        -- approved on its Data Review checklist."""
        from bika.lims import api
        if not batch_ids:
            return set()
        cat = api.get_tool("senaite_catalog_worksheet")
        out = set()
        for b in cat(portal_type="Worksheet", id=sorted(batch_ids)):
            if b.review_state in self.REVIEWED_STATES:
                out.add(b.getId)
                continue
            ws = b.getObject()
            if sru.load_run(ws) is not None and sru.checklist_review_state(
                    b.review_state, bool(ws.getAnalyses()), sru.checklist_of(ws)) == u"verified":
                out.add(b.getId)
        return out

    def data(self):
        """(spikes, blanks) for the open study."""
        if hasattr(self, "_data"):
            return self._data
        rec = self.record()
        spikes, blanks = [], []
        if rec is not None and os.path.exists(QC_DB):
            conn = sqlite3.connect(QC_DB)          # read only: nothing is written here
            try:
                if rec["kind"] == "mdl":
                    spikes = sd.injections(conn, rec["method"], [sd.spike_role(rec) or u"-"], since=rec.get("since") or None,
                                           until=rec.get("until") or None, matrix=rec["matrix"], profile=self.profile())
                    blanks = sd.injections(conn, rec["method"], [self.blank_role(rec) or u"-"],
                                           since=rec.get("since") or None, until=rec.get("until") or None,
                                           matrix=rec["matrix"], profile=self.profile())
                else:
                    spikes = sd.injections(conn, rec["method"], [sd.spike_role(rec) or u"-"],
                                           batches=sru.study_worksheets(rec) or [u"-"], profile=self.profile())
            finally:
                conn.close()
            # runs that passed technical review only: an
            # open run is listed as left out, never pooled
            reviewed = self._reviewed(set(r["batch"] for r in spikes + blanks))
            self.left_out = sorted(set(r["batch"] for r in spikes + blanks) - reviewed)
            spikes = [r for r in spikes if r["batch"] in reviewed]
            blanks = [r for r in blanks if r["batch"] in reviewed]
            levels = self._levels(sorted(set(r["batch"] for r in spikes)))
            spikes = [dict(r, level=levels.get((r["batch"], r["injection"])) or u"") for r in spikes]
            if rec.get("levels"):
                spikes = [r for r in spikes if r["level"] in rec["levels"]]
        self._data = (spikes, blanks)
        return self._data

    def fortified(self, level):
        """The fortified concentration of one level: typed on the study (one
        level), else the method's spike level for the study's spiked role,
        in the matrix's unit."""
        rec = self.record() or {}
        if rec.get("fortified") not in (None, u"") and len(rec.get("levels") or []) <= 1:
            return float(rec["fortified"])
        from senaite.pfas.calibration_levels import level_value, matrix_unit
        prof = self.profile()
        unit = matrix_unit(prof, rec.get("matrix"))
        levels = ((prof.get("spike_levels") or {}).get(rec.get("matrix")) or {}).get(sd.spike_role(rec)) or []
        for e in levels:
            if e.get("label") == level:
                return level_value(e, unit)
        return None

    def fortified_by_level(self):
        spikes, _blanks = self.data()
        return dict((lv, self.fortified(lv)) for lv in set(r.get("level") or u"" for r in spikes))

    def method_level_labels(self, method, matrix):
        """The spike level labels one method defines for one matrix, any role."""
        per = ((self.profile(method).get("spike_levels") or {}).get(matrix)) or {}
        out = []
        for e in [e for role_levels in per.values() for e in role_levels or []]:
            if e.get("label") and e["label"] not in out:
                out.append(e["label"])
        return out

    def level_labels(self):
        """Every spike level label the methods define, any role (the form's
        choices)."""
        out = []
        for m in self.methods():
            for per in (self.profile(m).get("spike_levels") or {}).values():
                for e in [e for role_levels in (per or {}).values() for e in role_levels or []]:
                    if e.get("label") and e["label"] not in out:
                        out.append(e["label"])
        return out

    def reference_lots(self):
        """Usable reference-material lots (the inventory's own category)."""
        return self.lot_options(sru.REFERENCE_LOT)

    def pt_analytes(self):
        rec = self.record() or {}
        prof = self.profile()
        return list(prof.get("display_analyte_set") or prof.get("master_analyte_set") or [])

    def pt_verdicts(self):
        return sd.PT_VERDICTS

    def pt_problems(self):
        rec = self.record() or {}
        return sd.pt_problems(rec.get("pt"), self._certificate_present(rec))

    def existing(self):
        rec = self.record() or {}
        rls = (self.profile().get("reporting_limits") or {}).get(rec.get("matrix")) or {}
        return dict((kw, v.get("mdl")) for kw, v in rls.items() if isinstance(v, dict) and v.get("mdl"))

    def results(self):
        """{level: {keyword: result}}; a PT study's {"": its per-analyte rows}."""
        rec = self.record()
        if rec is None:
            return {}
        if rec.get("kind") in ("idc", "designed"):
            return {}              # read element by element (idc_elements, design_results)
        if rec.get("status") != sr.DRAFT:
            return rec.get("results") or {}
        if rec["kind"] == "pt":
            rows = (rec.get("pt") or {}).get("results") or {}
            return {u"": dict((kw, dict(r, verdict=r.get("verdict") or u"not evaluated"))
                              for kw, r in rows.items())}
        spikes, blanks = self.data()
        return sd.calculate_levels(rec["kind"], spikes, blanks, self.fortified_by_level(),
                                   rec.get("exclusions"), self.existing(), self._precision_limit(rec))

    # ── initial demonstration of capability (idc.py) ─────────────────────
    def _qc_rows(self, qc_type, batches):
        """[{"passed"}] the runs stored for `qc_type` on `batches`."""
        if not batches or not os.path.exists(QC_DB):
            return []
        conn = sqlite3.connect(QC_DB)          # read only
        try:
            q = ("SELECT passed FROM qc_results WHERE result_status='active' AND qc_type=? "
                 "AND batch_id IN (%s)" % ",".join("?" * len(batches)))
            return [{"passed": p} for (p,) in conn.execute(q, [qc_type] + list(batches))]
        finally:
            conn.close()

    def _part_worksheets(self, element):
        rec = self.record() or {}
        reviewed = self._reviewed(set(w for p in rec.get("parts") or [] if p.get("element") == element
                                      for w in p.get("worksheets") or []))
        return sorted(reviewed)

    def _part_results(self, element, kind):
        rec = self.record() or {}
        ws = self._part_worksheets(element)
        if not ws or not os.path.exists(QC_DB):
            return {}
        conn = sqlite3.connect(QC_DB)
        try:
            spikes = sd.injections(conn, rec["method"], ["LFB"], batches=ws, profile=self.profile(rec.get("method")))
        finally:
            conn.close()
        levels = self._levels(ws)
        spikes = [dict(r, level=levels.get((r["batch"], r["injection"])) or u"") for r in spikes]
        fort = dict((lv, self.fortified(lv)) for lv in set(r["level"] for r in spikes))
        out = {}
        for lv, res in sd.calculate_levels(kind, spikes, None, fort, rec.get("exclusions"),
                                           precision_limit=self._precision_limit(rec)).items():
            out.update(dict((u"%s %s" % (kw, lv) if lv else kw, r) for kw, r in res.items()))
        return out

    def idc_elements(self):
        """{element: result} for an IDC (frozen at approval)."""
        from senaite.pfas import idc
        rec = self.record() or {}
        if rec.get("kind") != "idc":
            return {}
        if rec.get("status") != sr.DRAFT:
            return (rec.get("results") or {}).get("idc") or {}
        keys = [k for k, _l in idc.spec_elements(self.idc_spec())]
        if not keys:
            return {}
        every = sorted(set(w for p in rec.get("parts") or [] for w in p.get("worksheets") or []))
        judged = {
            "isomers": idc.isomers(self.profile()),
            "lsb": idc.judged_rows(self._qc_rows(self.blank_role(rec) or u"-",
                                                 self._part_worksheets("lsb"))),
            "pa": idc.per_analyte(self._part_results("pa", "pa")),
            "qcs": idc.judged_rows(self._qc_rows("ICV", sorted(self._reviewed(set(every))))),
            "asymmetry": idc.asymmetry((rec.get("idc") or {}).get("asymmetry"),
                                       self._asymmetry_present(rec),
                                       idc.spec_asymmetry(self.idc_spec()),
                                       measured=(rec.get("idc") or {}).get("asymmetry_run")),
            "mrl": idc.per_analyte(self._part_results("mrl", "mrl")),
        }
        # the spec's elements only; one this module cannot judge stays open
        return dict((k, judged.get(k) or idc.not_evaluated(k)) for k in keys)

    # ── a designed study (study_templates) ───────────────────────────────
    def _design_injections(self, element_key_prefix, role):
        """[{"source", "level", "values", "batch", "date", "injection"}] of
        the parts whose cell key starts with `element_key_prefix`, from
        their reviewed worksheets."""
        rec = self.record() or {}
        out = []
        if not os.path.exists(QC_DB):
            return out
        for p in rec.get("parts") or []:
            if not (p.get("element") or u"").startswith(element_key_prefix):
                continue
            ws = sorted(self._reviewed(set(p.get("worksheets") or [])))
            if not ws:
                continue
            conn = sqlite3.connect(QC_DB)
            try:
                rows = sd.injections(conn, rec["method"], [p.get("role") or role], batches=ws,
                                      profile=self.profile(rec.get("method")))
            finally:
                conn.close()
            for r in rows:
                out.append(dict(r, source=p.get("std_source") or u"", level=p.get("level") or u""))
        return out

    def _delete_draft(self):
        """A draft study is removed (an approved one never is); its parts'
        worksheets stay, as any worksheet does."""
        rec = self.record()
        if rec is None or rec.get("status") != sr.DRAFT:
            self.error = u"Only a draft study is deleted."
            return self.template()
        sr.save(self.portal(), [r for r in self.records() if r.get("id") != rec["id"]])
        # its uploaded evidence goes with it (a draft's files are its own)
        import shutil
        d = os.path.join(PDF_DIR, rec["id"])
        if rec["id"] and os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
        self.request.response.redirect("%s/@@pfas-method-studies" % self.portal_url())
        return u""

    def _design_dir(self, rec, eid):
        return os.path.join(PDF_DIR, rec["id"], eid)

    def design_files(self, eid):
        rec = self.record() or {}
        d = self._design_dir(rec, eid) if rec else u""
        return sorted(os.listdir(d)) if d and os.path.isdir(d) else []

    def design_results(self):
        """[(element, result)] in the template's order (frozen at approval)."""
        from senaite.pfas import study_templates as st
        rec = self.record() or {}
        design = rec.get("design") or {}
        if rec.get("status") != sr.DRAFT:
            frozen = (rec.get("results") or {}).get("design") or {}
            return [(el, frozen.get(el["id"]) or {}) for el in design.get("elements") or []]
        entries = rec.get("entries") or {}
        out = []
        for el in design.get("elements") or []:
            eid = el["id"]
            if el["type"] == "replicates":
                res = st.evaluate_replicates(el, self._design_injections(eid + u"|", el.get("role")),
                                             self._design_limits(rec, st.limits_qc(el)))
            elif el["type"] == "mdl":
                spikes = self._design_injections(eid + u"|spiked", el.get("spike_role"))
                blanks = self._design_injections(eid + u"|blanks", el.get("blank_role"))
                # each spike's level, from its extraction batch: one level is pooled
                levels = self._levels(sorted(set(r["batch"] for r in spikes))) if spikes else {}
                res = st.evaluate_mdl(sd.calculate("mdl", spikes, blanks, exclusions=rec.get("exclusions"),
                                                   existing=self.existing())
                                      if spikes else {},
                                      levels=[levels.get((r["batch"], r["injection"])) or u"" for r in spikes])
            elif el["type"] == "qualitative":
                res = st.evaluate_qualitative(el, entries.get(eid), self.design_files(eid))
            else:
                res = st.evaluate_typed(el, entries.get(eid), bool(self.design_files(eid)))
            out.append((el, res))
        return out

    def limits_qc(self, el):
        from senaite.pfas import study_templates as st
        return st.limits_qc(el)

    def _precision_limit(self, rec):
        """limits(keyword, fortified) of a precision and accuracy study (or
        an IDC's element): the method profile's LFB tier at that level, its
        RSD limit the precision's (EPA 537.1 §9.2.3), never a typed copy."""
        return self._design_limits(rec, sd.LFB)

    def _design_limits(self, rec, qc_type):
        """limits(keyword, level) for a designed element: the method profile's
        tier for that QC type, analyte, matrix and level (qc_tiers) -- a study
        is judged by the method's limits, never by limits of its own."""
        from senaite.pfas import calibration_levels as cl
        from senaite.pfas import method_profile_sections as mps
        from senaite.pfas import qc_tiers
        profile = self.profile(rec.get("method")) or {}
        matrix = rec.get("matrix") or (rec.get("design") or {}).get("matrix") or u""
        keys, no_std = mps.key_analytes(profile), mps.no_std_set(profile)

        def limits(kw, level):
            return qc_tiers.study_limits(profile, qc_type, kw, matrix, level,
                                         cl.reporting_limit(profile, matrix, kw),
                                         kw in keys, kw in no_std)
        return limits

    def design_overall(self):
        from senaite.pfas import study_templates as st
        return st.combine([r.get("verdict") for _el, r in self.design_results()])

    def _design_entry(self):
        """Upload evidence, type values, or (a manager) judge a qualitative
        element: one element at a time (`eid`)."""
        f = self.request.form
        rec = self.record()
        if rec is None or rec.get("status") != sr.DRAFT or not rec.get("design"):
            self.error = u"Only a draft designed study is edited here."
            return
        eid = f.get("eid") or u""
        el = dict((e["id"], e) for e in rec["design"].get("elements") or []).get(eid)
        if el is None:
            self.error = u"No such element."
            return
        entry = dict((rec.get("entries") or {}).get(eid) or {})
        upload = f.get("evidence")
        if upload is not None and getattr(upload, "filename", u""):
            name = os.path.basename(upload.filename).replace(u" ", u"_")
            ext = name.rsplit(u".", 1)[-1].lower() if u"." in name else u""
            allowed = [a.strip().lower().lstrip(u".") for a in (el.get("accept") or u"pdf, png, jpg").split(u",")]
            if ext not in allowed:
                self.error = u"%s: only %s files." % (name, u", ".join(allowed))
                return
            d = self._design_dir(rec, eid)
            if not os.path.isdir(d):
                os.makedirs(d)
            with open(os.path.join(d, name), "wb") as fh:
                fh.write(upload.read())
        if el["type"] == "typed":
            entry["values"] = [(f.get(u"value.%d" % i) or u"").strip() for i in range(int(el.get("count") or 1))]
        if el["type"] == "qualitative" and f.get("verdict") in (u"pass", u"fail"):
            if not self.can_configure():
                self.error = u"A manager judges the evidence."
                return
            entry.update(verdict=f.get("verdict"), note=(f.get("note") or u"").strip(),
                         by=_user(), at=_now())
        rec.setdefault("entries", {})[eid] = entry
        sr.save(self.portal(), self.records())
        self.message = u"Saved."

    def _serve_evidence(self):
        rec = self.record()
        eid, name = self.request.form.get("eid") or u"", os.path.basename(self.request.form.get("file") or u"")
        # the entry id names a folder under the study: a known entry only
        if not is_plain_name(eid) or eid not in (rec.get("entries") or {}):
            self.request.response.setStatus(404)
            return u"No such file."
        path = os.path.join(self._design_dir(rec, eid), name)
        if not name or not os.path.exists(path):
            self.request.response.setStatus(404)
            return u"No such file."
        with open(path, "rb") as fh:
            body = fh.read()
        ctype = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg",
                 "jpeg": "image/jpeg"}.get(name.rsplit(".", 1)[-1].lower(), "application/octet-stream")
        self.request.response.setHeader("Content-Type", ctype)
        return body

    def idc_spec(self, method_id=None):
        """The IDC spec of the method's profile (method_engine.idc_spec)."""
        from senaite.pfas import method_engine
        return method_engine.idc_spec(self.profile(method_id))

    def _idc_keys(self):
        """[(key, label)] of the record's IDC: the elements an approved record
        froze, else its method's spec."""
        from senaite.pfas import idc
        rec = self.record() or {}
        spec = idc.spec_elements(self.idc_spec())
        if rec.get("status") != sr.DRAFT:
            frozen = (rec.get("results") or {}).get("idc") or {}
            labels = dict(spec)
            return [(k, labels.get(k, k)) for k in frozen]
        return spec

    def idc_rows(self):
        el = self.idc_elements()
        return [(k, label, el.get(k) or {}) for k, label in self._idc_keys()]

    def idc_overall(self):
        from senaite.pfas import idc
        return idc.overall(self.idc_elements(), [k for k, _l in self._idc_keys()])

    def idc_due(self):
        """Analysts with no approved IDC for each method whose profile
        defines one."""
        from senaite.pfas import idc
        return [(m, idc.due(self.analysts(), self.records(), m)) for m in self.methods()
                if self.idc_spec(m)]

    def _asymmetry_path(self, rec):
        return os.path.join(PDF_DIR, rec["id"], u"asymmetry.pdf")

    def _asymmetry_present(self, rec):
        return bool((rec.get("idc") or {}).get("pdf")) and os.path.exists(self._asymmetry_path(rec))

    def asymmetry_runs(self):
        """[{"batch", "injection", "values", "label"}] of the runs of the
        IDC's method whose mid-level calibrator was measured, newest first:
        reviewed worksheets only, as every IDC element's. "values" are its
        first two eluting method analytes with their factors
        (asymmetry_track)."""
        if hasattr(self, "_asym_runs"):
            return self._asym_runs
        from senaite.pfas import asymmetry_track as at
        rec = self.record() or {}
        self._asym_runs = []
        if rec.get("kind") != "idc" or not os.path.exists(QC_DB):
            return self._asym_runs
        conn = sqlite3.connect(QC_DB)          # read only
        try:
            rows = at.load_rows(conn, method=rec.get("method"))
        finally:
            conn.close()
        by = {}
        for r in rows:
            by.setdefault(r["batch_id"], []).append(r)
        reviewed = self._reviewed(set(by))
        for batch in sorted(reviewed, key=lambda b: (by[b][0].get("run_date") or u"", b), reverse=True):
            run = at.run_factors(by[batch])
            if run is None:
                continue
            values = [{"analyte": e["analyte"], "factor": e["factor"]} for e in at.first_eluting(run)]
            self._asym_runs.append({"batch": batch, "injection": run["injection"], "values": values,
                                    "label": _run_label(batch, by[batch][0].get("run_date"), values)})
        # the run already recorded stays a choice, as recorded, so saving
        # the draft again never clears it
        kept = (rec.get("idc") or {}).get("asymmetry_run") or {}
        if kept.get("batch") and kept["batch"] not in [r["batch"] for r in self._asym_runs]:
            self._asym_runs.append({"batch": kept["batch"], "injection": kept.get("injection") or u"",
                                    "values": list(kept.get("values") or []),
                                    "label": _run_label(kept["batch"], u"as recorded", kept.get("values"))})
        return self._asym_runs

    def _save_idc(self):
        """The peak asymmetry: a measured run's first two eluting peaks, or
        the typed factors with the PDF of their calculation."""
        f = self.request.form
        rec = self.record()
        if rec is None or rec.get("kind") != "idc" or rec.get("status") != sr.DRAFT:
            self.error = u"Only a draft IDC is edited here."
            return
        data = dict(rec.get("idc") or {})
        picked = (f.get("asym_run") or u"").strip()
        if picked:
            run = dict((r["batch"], r) for r in self.asymmetry_runs()).get(picked)
            if run is None:
                self.error = u"Run %s has no measured mid-level calibrator to use." % picked
                return
            data["asymmetry_run"] = {"batch": run["batch"], "injection": run["injection"],
                                     "values": run["values"], "by": _user(), "at": _now()}
        else:
            data.pop("asymmetry_run", None)
        data["asymmetry"] = [(f.get(u"asym.%d" % i) or u"").strip() for i in (1, 2)]
        upload = f.get("asymmetry_file")
        if upload is not None and getattr(upload, "filename", u""):
            body = upload.read()
            if not body.startswith(b"%PDF"):
                self.error = u"The calculation must be a PDF."
                return
            path = self._asymmetry_path(rec)
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            with open(path, "wb") as fh:
                fh.write(body)
            data["pdf"] = {"name": upload.filename, "by": _user(), "at": _now()}
        rec["idc"] = data
        sr.save(self.portal(), self.records())
        self.message = u"Saved."

    def _serve_asymmetry(self):
        rec = self.record()
        path = self._asymmetry_path(rec)
        if not os.path.exists(path):
            self.request.response.setStatus(404)
            return u"No calculation."
        with open(path, "rb") as fh:
            body = fh.read()
        self.request.response.setHeader("Content-Type", "application/pdf")
        return body

    def level_rows(self):
        """[(level, [(keyword, result)])] for the results macro."""
        return [(lv, sorted(res.items())) for lv, res in sorted(self.results().items())]

    def _calculated(self):
        """What the draft's results would write before approval settles it:
        the MDLs as calculated, an MRL's RL."""
        rec = self.record() or {}
        if rec.get("kind") == "designed":
            from senaite.pfas import study_templates as st
            return st.applied_mdl(self.design_results())
        return sd.applied_by_level(rec.get("kind"), self.results(), self.fortified_by_level())

    def _settled(self, keep=()):
        rec = self.record() or {}
        if not keep:
            if getattr(self, "_settled_cache", None) is None:
                self._settled_cache = sd.settle(self._calculated(), self.profile(rec.get("method")),
                                                rec.get("matrix"), keepable=self.keepable())
            return self._settled_cache
        return sd.settle(self._calculated(), self.profile(rec.get("method")), rec.get("matrix"),
                         keep=keep, keepable=self.keepable())

    def applied(self):
        """What approval writes (frozen on an approved study): each MDL
        rounded to the method's report format, an RL raised to an MDL above
        it (sd.settle)."""
        rec = self.record() or {}
        if rec.get("status") != sr.DRAFT:
            return rec.get("applied") or {}
        return self._settled()["applied"]

    def raised(self):
        """{keyword: [RL before, RL]} approval raises to the MDL."""
        rec = self.record() or {}
        if rec.get("status") != sr.DRAFT:
            return rec.get("raised_rl") or {}
        return self._settled()["raised"]

    def keepable(self):
        """The analytes whose MDL in force may stay, offered Keep existing on
        approval (App. B Rev. 2 §4(f), sd.keepable): an annual MDL study's
        one level, a designed study's MDL element."""
        rec = self.record() or {}
        if rec.get("status") != sr.DRAFT:
            return []
        if rec.get("kind") == "designed":
            mdl = [r for el, r in self.design_results() if (el or {}).get("type") == "mdl"]
            return sd.keepable((mdl[0] or {}).get("results")) if len(mdl) == 1 else []
        if rec.get("kind") != "mdl":
            return []
        results = self.results()
        return sd.keepable(list(results.values())[0]) if len(results) == 1 else []

    # ── the one-study page: facts, and an MDL's results run by run ────────
    def levels_text(self, rec):
        return u", ".join(u"%s (%s)" % (l, self.fmt(self.fortified(l))) for l in rec.get("levels") or []) or u"\u2014"

    def materials_text(self, rec):
        return u", ".join(u"%s %s" % (m.get("name"), m.get("lot_number"))
                          for m in rec.get("reference_materials") or []) or u"None"

    def spiked_text(self, rec):
        """"LFB, 7 replicates": the spiked samples the study pooled."""
        spikes, _blanks = self.data()
        counts = [(lv, len([r for r in spikes if (r.get("level") or u"") == lv]))
                  for lv in sorted(set(r.get("level") or u"" for r in spikes))]
        return sd.sample_text(self.spike_role(rec), counts, u"replicate")

    def blanks_text(self, rec):
        """"LRB, 7 blanks": the method blanks the study pooled."""
        _spikes, blanks = self.data()
        return sd.sample_text(self.blank_role(rec), [(u"", len(blanks))] if blanks else [], u"blank")

    def run_names(self):
        """The runs that went into the study, from its data and its worksheets."""
        spikes, blanks = self.data()
        names = set(r["batch"] for r in spikes + blanks if r.get("batch")) | set(self.all_worksheets())
        return sorted(names)

    def is_mdl(self):
        return (self.record() or {}).get("kind") == "mdl"

    def mdl_levels(self):
        """[{"level", "title", ...sd.mdl_level_view}] one per spiking level of
        an annual MDL study."""
        rec = self.record() or {}
        spikes, blanks = self.data()
        applied, existing = self.applied(), self.existing()
        out = []
        for lv, res in sorted(self.results().items()):
            rows = [r for r in spikes if (r.get("level") or u"") == lv]
            view = sd.mdl_level_view(rows, blanks, res, rec.get("exclusions"), applied, existing, self.fmt)
            view["level"] = lv
            view["title"] = u"%s (%s)" % (lv, self.fmt(self.fortified(lv))) if lv else u""
            out.append(view)
        return out

    def study_warnings(self):
        """What the approver must see before the tables: each calculation
        note, a raised reporting limit, and a study whose runs have changed
        since it was approved."""
        rec = self.record() or {}
        if rec.get("kind") != "mdl":
            return []
        results = self.results()
        out = sd.note_lines(results)
        for kw, (before, after) in sorted(self.raised().items()):
            if rec.get("status") == sr.DRAFT:
                out.append(u"%s: the MDL is above the RL, so the RL goes from %s to %s."
                           % (kw, self.fmt(before), self.fmt(after)))
            else:
                out.append(u"%s: the MDL is above the RL, so the RL was raised from %s to %s."
                           % (kw, self.fmt(before), self.fmt(after)))
        if rec.get("status") != sr.DRAFT and rec.get("kind") == "mdl":
            spikes, _blanks = self.data()
            for lv, res in results.items():
                rows = [r for r in spikes if (r.get("level") or u"") == lv]
                for kw, r in res.items():
                    now = [r2["values"].get(kw) for r2 in sd._kept(rows, rec.get("exclusions"), kw)]
                    if len([v for v in now if v is not None and v > 0]) != (r.get("n_spikes") or 0):
                        out.append(u"The runs now in the period differ from the ones this study was "
                                   u"approved on. The figures are the approved ones.")
                        return out
        return out

    def replicate_rows(self):
        spikes, blanks = self.data()
        return [dict(r, role=u"spike") for r in spikes] + [dict(r, role=u"blank") for r in blanks]

    @staticmethod
    def study_note(text):
        """One note in plain words (method_studies.plain_note)."""
        from senaite.pfas import method_studies as ms
        return ms.plain_note(text)

    @staticmethod
    def study_notes(res):
        """A result's Notes cell: its reason, its MDLb rule, its notes and
        whether the MDL in force may stay, each in plain words."""
        from senaite.pfas import method_studies as ms
        said = [x for x in (res.get("reason"), res.get("mdl_b_rule")) if x] + list(res.get("notes") or [])
        if res.get("may_keep_existing"):
            said.append(u"may keep the MDL in force")
        return u"; ".join(ms.plain_note(x) for x in said)

    def fmt(self, v):
        if v is None or v == u"":
            return u"—"
        if isinstance(v, float):
            return u"%.4g" % v
        return u"%s" % v

    # ── parts, assigned to analysts ───────────────────────────────────────
    def elements(self):
        rec = self.record() or {}
        return sru.elements_for(rec.get("kind"), rec)

    def by_day(self):
        """A planned study is given out one day at a time: its days
        set the levels and replicates."""
        rec = self.record() or {}
        return bool(sru.day_elements(rec)) and not sru._cells(rec)

    def element_label(self, element):
        for e in self.elements():
            if e[0] == element:
                return e[1]
        return (sru.ELEMENT.get(element) or (None, element))[1]

    def sources(self):
        return sru.SOURCES

    def source_label(self, kind):
        return sru.SOURCE_LABELS.get(kind, kind)

    def source_text(self, source):
        return sru.source_text(source)

    def analysts(self):
        """[(user id, full name)] -- the people core offers as a worksheet's
        Analyst."""
        if not hasattr(self, "_analysts"):
            from bika.lims.utils import getUsers
            try:
                users = getUsers(self.context, ["Manager", "LabManager", "Analyst"], allow_empty=False)
                self._analysts = [(k, users.getValue(k)) for k in users.keys()]
            except Exception:                                # noqa: BLE001
                logger.exception("analysts")
                self._analysts = []
        return self._analysts

    def _usable(self):
        if not hasattr(self, "_usable_lots"):
            from senaite.pfas.browser.bench_inventory import usable_lots
            try:
                self._usable_lots = usable_lots(self.portal(), lab_time.today().isoformat())
            except Exception:                                # noqa: BLE001
                logger.exception("usable lots")
                self._usable_lots = []
        return self._usable_lots

    def lot_options(self, kind):
        """The usable lots a source of `kind` may name."""
        from senaite.pfas.content.reagent import CATEGORY_PURCHASED_WATER, CATEGORY_REFERENCE
        return sru.lot_choices(self._usable(), kind, CATEGORY_REFERENCE,
                               CATEGORY_PURCHASED_WATER)

    def all_worksheets(self):
        return sru.study_worksheets(self.record() or {})

    def parts(self):
        return (self.record() or {}).get("parts") or []

    def can_assign(self):
        rec = self.record() or {}
        return bool(self.can_configure() and rec.get("status") == sr.DRAFT and self.elements())

    def worksheet_url(self, ws_id):
        from bika.lims import api
        for b in api.get_tool("senaite_catalog_worksheet")(portal_type="Worksheet", id=ws_id):
            return b.getURL()
        return u""

    def _assign(self):
        """One part of the study, given to one analyst, as one worksheet."""
        f = self.request.form
        rec = self.record()
        if rec is None:
            self.error = u"No such study."
            return
        analyst = (f.get("analyst") or u"").strip()
        names = dict(self.analysts())
        if analyst and analyst not in names:
            self.error = u"%s is not one of the lab's analysts." % analyst
            return
        kind = f.get("source_kind") or u""
        source = {"kind": kind}
        if kind and kind != sru.WATER_SYSTEM:
            uid = (f.get("source_lot.%s" % kind) or u"").strip()
            lot = dict((l["uid"], l) for l in self.lot_options(kind)).get(uid)
            if uid and lot is None:
                self.error = u"That lot cannot be used today (expired, quarantined or not this kind)."
                return
            if lot is not None:
                source.update(uid=uid, name=lot.get("name") or u"", lot_number=lot.get("lot_number") or u"")
        part, self.error = sru.new_part(rec, f.get("element") or u"", analyst, names.get(analyst),
                                        f.get("level"), f.get("replicates"), source, _user(), _now(),
                                        blank=self.blank_role(rec))
        if self.error:
            return
        ws = self._make_worksheet(rec, part)
        part["worksheets"].append(ws.getId())
        rec.setdefault("parts", []).append(part)
        sru.add_reference(rec, source)
        sr.save(self.portal(), self.records())
        self.message = u"%s assigned to %s as %s." % (part["id"], part["analyst_name"], ws.getId())

    def _make_worksheet(self, rec, part):
        """The part's worksheet: its Analyst, its method, the study run record
        and the extraction batch holding the part's replicates."""
        from bika.lims import api
        from senaite.pfas import extraction_batch as eb
        from senaite.pfas.method_bridge import get_core_method
        ws = api.create(self.portal().worksheets, "Worksheet")
        ws.setAnalyst(part["analyst"])
        method = get_core_method(self.portal(), rec["method"])
        if method is not None:
            ws.setMethod(method)
        sru.save_run(ws, sru.run_record(rec, part))
        members = eb.populate([], sru.plan(part, self.blank_role(rec)), ws.getId(), _user(), _now())
        eb.save(ws, sru.set_levels(members, part))
        ws.reindexObject()
        return ws

    # ── actions ────────────────────────────────────────────────────────────
    def _create(self):
        f = self.request.form
        kind, method, matrix = f.get("kind") or u"", f.get("method") or u"", f.get("matrix") or u""
        design = None
        if kind.startswith(u"tpl:"):
            from senaite.pfas import study_templates as st
            design = st.find(st.load(self.portal()), kind[4:])
            if design is None:
                self.error = u"That template no longer exists."
                return self.template()
            probs = st.problems(design, sorted(self.profile(method).get("qc_acceptance") or {}))
            if probs:
                self.error = u"The template is not finished: %s" % probs[0]
                return self.template()
            if design.get("method") != method or (design.get("matrix") and design["matrix"] != matrix):
                self.error = u"The template is for %s%s." % (self.method_name(design.get("method")),
                                                            u" / %s" % design["matrix"] if design.get("matrix") else u"")
                return self.template()
            kind = u"designed"
        if kind not in sd.KIND_LABELS and kind != u"designed" or not method or not matrix:
            self.error = u"Choose the kind, method and matrix."
            return self.template()
        if kind != u"designed" and not sd.kind_allowed(kind, self.profile(method)):
            from senaite.pfas import method_engine
            self.error = u"%s is not a study kind of %s (its method profile runs: %s)." % (
                sd.KIND_LABELS[kind], method, u", ".join(
                    sd.KIND_LABELS.get(k, k) for k in method_engine.study_kinds(self.profile(method))))
            return self.template()
        spike = u""
        if kind == "mdl":
            if not sd.blank_role(self.profile(method)):
                self.error = (u"%s's method profile names no method blank (MB or LRB among "
                              u"its QC types), so an MDL has no blanks to read." % method)
                return self.template()
            spike = f.get("spike_role") or u""
            if spike not in (self.profile(method).get("qc_acceptance") or {}):
                self.error = (u"Choose the spiked replicates' role from %s's QC types (%s)."
                              % (method, u", ".join(sorted(self.profile(method).get("qc_acceptance") or {}))))
                return self.template()
        if matrix not in (self.profile(method).get("supported_matrices") or []):
            self.error = u"%s is not a matrix of %s." % (matrix, method)    # rule 2
            return self.template()
        analyst = u""
        if kind == "idc":
            analyst =(f.get("idc_analyst") or u"").strip()
            if not self.idc_spec(method):
                self.error = (u"%s's method profile defines no IDC (its elements and "
                              u"limits), so none can be started." % method)
                return self.template()
            if analyst not in dict(self.analysts()):
                self.error = u"Choose the analyst whose capability this demonstrates."
                return self.template()
        recs = self.records()
        # the study design: the preparations chosen (blanks and the
        # method's spike levels for this matrix), replicates per level, days
        preps = [p.strip() for p in (f.get("preparations") or u"").split(u",") if p.strip()]
        known = dict(sd.PREPARATIONS)
        if any(p not in known for p in preps):
            self.error = u"Choose the preparations from the list."
            return self.template()
        levels = [p for p in preps if p not in sd.BLANK_PREPARATIONS]
        for level in levels:
            if level not in self.method_level_labels(method, matrix):
                self.error = u"%s has no %s spike level for %s." % (method, level, matrix)
                return self.template()
        try:
            replicates, days = int(f.get("replicates") or 0), int(f.get("days") or 0)
        except ValueError:
            replicates, days = 0, 0
        plan = {"preparations": preps, "replicates": replicates, "days": days} if preps else None
        # one reference sample, or none
        lots = dict((l.get("uid"), l) for l in self.reference_lots())
        uid = (f.get("reference_sample") or u"").strip()
        rms = ([{"uid": uid, "name": lots[uid].get("name") or u"", "lot_number": lots[uid].get("lot_number") or u""}]
               if uid in lots else [])
        # the MDL's period: the last 12 months unless a range is given
        custom = f.get("period") == u"custom"
        since = (f.get("since") or u"").strip() if custom else (lab_time.today() - timedelta(days=365)).isoformat()
        until = (f.get("until") or u"").strip() if custom else u""
        rec = sr.new(recs, kind, method, matrix, _user(), _now(), levels=levels, reference_materials=rms,
                     since=since, until=until, title=(f.get("title") or u"").strip(),
                     fortified=None, analyst=analyst,
                     spike_role=spike)
        rec["plan"] = plan
        if design is not None:
            rec["design"] = design                  # a copy: the template may change later
            rec["title"] = design["name"]
        recs.append(rec)
        sr.save(self.portal(), recs)
        self.request.response.redirect("%s/@@pfas-method-studies?id=%s" % (self.portal_url(), rec["id"]))
        return u""

    def _charts(self):
        """Whether the study's runs join the control charts and blank
        history (off until a manager says so)."""
        rec = self.record()
        if rec is None:
            self.error = u"No such study."
            return
        rec["in_charts"] = self.request.form.get("in_charts") == u"1"
        sr.save(self.portal(), self.records())
        self.message = (u"Its runs are in the control charts and blank history."
                        if rec["in_charts"] else
                        u"Its runs are kept out of the control charts and blank history.")

    def _exclude(self):
        f = self.request.form
        rec = self.record()
        if rec is None:
            self.error = u"No such study."
            return
        self.error = sr.exclude(rec, f.get("injection") or u"", f.get("analyte") or u"*",
                                f.get("reason") or u"", _user(), _now())
        if not self.error:
            sr.save(self.portal(), self.records())
            self.message = u"Excluded."

    def _save_pt(self):
        """The PT round, its analytes and the provider's certificate."""
        f = self.request.form
        rec = self.record()
        if rec is None or rec.get("kind") != "pt" or rec.get("status") != sr.DRAFT:
            self.error = u"Only a draft proficiency test is edited here."
            return
        pt = dict(rec.get("pt") or {})
        for k in ("provider", "scheme", "round", "sample", "received"):
            pt[k] = (f.get(u"pt_%s" % k) or u"").strip()
        entries = dict((kw, {"reported": f.get(u"rep.%s" % kw), "assigned": f.get(u"asg.%s" % kw),
                             "verdict": f.get(u"ver.%s" % kw)}) for kw in self.pt_analytes())
        pt["results"] = sd.pt_results(entries)
        upload = self.request.form.get("certificate_file")
        if upload is not None and getattr(upload, "filename", u""):
            data = upload.read()
            if not data.startswith(b"%PDF"):
                self.error = u"The certificate must be a PDF."
                return
            path = self._certificate_path(rec)
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            with open(path, "wb") as fh:
                fh.write(data)
            pt["certificate"] = {"file": os.path.basename(path), "name": upload.filename,
                                 "by": _user(), "at": _now()}
        rec["pt"] = pt
        sr.save(self.portal(), self.records())
        self.message = u"Saved."

    def _certificate_path(self, rec):
        return os.path.join(PDF_DIR, rec["id"], u"certificate.pdf")

    def _certificate_present(self, rec):
        return bool((rec.get("pt") or {}).get("certificate")) and os.path.exists(self._certificate_path(rec))

    def _serve_certificate(self):
        rec = self.record()
        path = self._certificate_path(rec)
        if not os.path.exists(path):
            self.request.response.setStatus(404)
            return u"No certificate."
        with open(path, "rb") as fh:
            body = fh.read()
        return send_pdf(self.request.response, body, "%s-certificate.pdf" % rec["id"])

    def _approve(self):
        rec = self.record()
        if rec is None:
            self.error = u"No such study."
            return
        if rec.get("kind") == "pt":
            problems = self.pt_problems()
            if problems:
                self.error = problems[0]
                return
        results, applied = self.results(), self.applied()
        if rec.get("kind") == "idc":
            from senaite.pfas import idc
            elements = self.idc_elements()
            if idc.overall(elements, [k for k, _l in self._idc_keys()]) != idc.PASS:
                self.error = u"Every element of the IDC must pass before it is approved."
                return
            results, applied = {"idc": elements}, {}
        if rec.get("kind") == "designed":
            from senaite.pfas import study_templates as st
            res = self.design_results()
            if st.combine([r.get("verdict") for _el, r in res]) != st.PASS:
                self.error = u"Every element of the study must pass before it is approved."
                return
            # its MDL element's MDLs go to the method profile, as an annual MDL study's do
            results = {"design": dict((el["id"], r) for el, r in res)}
        settled = {"applied": applied, "kept": [], "raised": {}, "error": u""}
        if rec.get("kind") in ("mdl", "designed"):
            # one switch per analyte the page offers, numbered (a keyword may
            # hold a colon, which a posted name cannot), the keyword its value
            keep = [v for k, v in self.request.form.items() if k.startswith("keep_existing.") and v]
            settled = self._settled(keep)
            if settled["error"]:
                self.error = settled["error"]
                return
            applied = settled["applied"]
        recs = self.records()
        self.error = sr.approve(recs, rec, results, applied, _user(), _now(),
                                self.request.form.get("statement") or u"",
                                file_name=u"%s.pdf" % rec["id"])
        if self.error:
            return
        rec["kept_existing"], rec["raised_rl"] = settled["kept"], settled["raised"]
        if applied:
            from senaite.pfas.config_history import set_actor, set_note
            from senaite.pfas.method_profile_store import save_profile
            set_actor(_user())
            note = u"method study %s" % rec["id"]
            if settled["raised"]:
                note += u": RL raised to the MDL for %s" % u", ".join(sorted(settled["raised"]))
            label = None
            if sr.is_demo(rec):
                # test data: named DEMO in the change history, and what each
                # value replaces kept on the record for the DEMO tool's removal
                note, label = u"DEMO (test data): %s" % note, sr.demo_label(rec)
                rec[sr.DEMO_BEFORE] = sr.values_before(self.profile(rec["method"]), rec["matrix"], applied)
            set_note(note)
            save_profile(self.portal(), rec["method"],
                         sr.apply_to_profile(self.profile(rec["method"]), rec["matrix"], applied), label=label)
        sr.save(self.portal(), recs)
        self._freeze_pdf(rec)
        self.message = u"Approved."

    # ── the packet ─────────────────────────────────────────────────────────
    def _pdf_path(self, rec):
        return os.path.join(PDF_DIR, rec.get("file") or u"%s.pdf" % rec["id"])

    def _freeze_pdf(self, rec):
        try:
            from weasyprint import HTML
            if not os.path.isdir(PDF_DIR):
                os.makedirs(PDF_DIR)
            HTML(string=self.print_template()).write_pdf(self._pdf_path(rec))
        except Exception as exc:                            # noqa: BLE001
            logger.exception("study packet %s not frozen", rec.get("id"))
            self.error = u"Approved, but the packet PDF was not written: %s" % exc

    def _serve_pdf(self):
        rec = self.record()
        path = self._pdf_path(rec)
        if rec.get("status") == sr.DRAFT or not os.path.exists(path):
            from weasyprint import HTML
            body = HTML(string=self.print_template()).write_pdf()
        else:
            with open(path, "rb") as fh:
                body = fh.read()
        return send_pdf(self.request.response, body, "%s.pdf" % rec["id"])


class PFASMethodStudyMacrosView(BrowserView):
    """The results macro, shared by the page and its packet PDF."""

    _template = ViewPageTemplateFile("templates/method_study_macros.pt")

    @property
    def macros(self):
        return self._template.macros
