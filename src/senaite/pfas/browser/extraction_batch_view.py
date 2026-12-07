# -*- coding: utf-8 -*-
"""@@pfas-extraction-batch on a Worksheet: the extraction batch's steps 1-3.


  1 Samples   the worksheet's samples (added on @@pfas-worksheet-samples)
  2 QC        populated from the method profile's QC composition, with the
              project plan's changes (profile_for_batch); more can be added
  3 Parents   each QC that is made from a sample gets it; spikes get a level
              (and the amount added, in the matrix's unit, when it is not the
              method's level); an LFSMD takes its LFSM's; a spike created
              with its spike keys records the lot it was made with, chosen
              from the inventory, and the volume added

Members are saved on the worksheet (extraction_batch.py). Python 2.7.
"""
from __future__ import absolute_import, unicode_literals

import json
import logging
from datetime import datetime

from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from senaite.pfas.browser.view_helpers import ViewHelpers
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

from senaite.pfas import extraction_batch as eb
from senaite.pfas import lab_time
from senaite.pfas import print_doc
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.label_pdf import LabelPrint

logger = logging.getLogger("senaite.pfas.extraction_batch_view")

EDIT_ROLES = ("LabClerk", "Analyst", "LabManager", "Manager")


class PFASExtractionBatchView(ViewHelpers, BrowserView):

    template = ViewPageTemplateFile("templates/extraction_batch.pt")

    def __call__(self):
        from senaite.pfas.browser.perms import refuse_reader_post
        flatten_form(self.request)
        refused = refuse_reader_post(self.context, self.request)
        if refused is not None:
            return refused
        if self.request.method == "POST":
            return self._post()
        return self.template()

    def read_only(self):
        """The page drawn view-only (the inspector reading it)."""
        from senaite.pfas.browser.perms import reads_only
        return reads_only(self.context)

    # ── what the page shows ──────────────────────────────────────────────────

    def ws(self):
        return self.context

    def can_edit(self):
        from senaite.pfas.browser.perms import has_role_at_portal
        return has_role_at_portal(self.context, EDIT_ROLES) and not self.read_only()

    def finalised(self):
        """Whether the extraction is finalised (the session's flag, which a
        send back clears): its members are then read only (finalised_refusal)."""
        if not hasattr(self, "_finalised"):
            from senaite.pfas.browser.extraction_guide import _load_session
            self._finalised = bool((_load_session(self.context) or {}).get("finalized"))
        return self._finalised

    def may_change_members(self):
        return self.can_edit() and not self.finalised()

    def method_id(self):
        """The worksheet's method, by the rule every page shares; read once
        a request (the template asks often, and the rule wakes samples)."""
        if not hasattr(self, "_method_id"):
            from senaite.pfas import batch_method
            self._method_id = batch_method.for_worksheet(self.context)
        return self._method_id

    def profile(self):
        """The method profile with the client Batch's project plan applied."""
        if not hasattr(self, "_profile"):
            from bika.lims import api
            from senaite.pfas.method_profile_store import get_profile
            from senaite.pfas.project_specs import profile_for_batch
            mid = self.method_id()
            portal = api.get_portal()
            prof = {}
            if mid:
                try:
                    prof = profile_for_batch(portal, eb.linked_batch(self.context), mid,
                                             self.matrix()) or {}
                except Exception:                           # noqa: BLE001
                    logger.warning("project plan not applied", exc_info=True)
                prof = prof or get_profile(portal, mid) or {}
            self._profile = prof
        return self._profile

    def samples(self):
        if not hasattr(self, "_samples"):
            self._samples = eb.worksheet_samples(self.context)
        return self._samples

    def matrix(self):
        # the matrix chosen with the worksheet's method; a worksheet from
        # before one was stored: the one most of its samples are
        from senaite.pfas.worksheet_samples import stored_matrix
        stored = stored_matrix(self.context)
        if stored:
            return stored
        mats = [s["matrix"] for s in self.samples() if s.get("matrix")]
        if mats:
            return max(set(mats), key=mats.count)
        # a study worksheet holds no sample: its matrix is the study's
        from senaite.pfas import study_runs
        return (study_runs.load_run(self.context) or {}).get("matrix") or u""

    def unit(self):
        from senaite.pfas.calibration_levels import matrix_unit
        return matrix_unit(self.profile(), self.matrix())

    def members(self):
        """The members as saved, with the worksheet's current samples."""
        if not hasattr(self, "_members"):
            self._members = eb.follow_lfsm(eb.sync_samples(eb.load(self.context), self.samples()))
        return self._members

    def sample_members(self):
        return [m for m in self.members() if m.get("role") == u"Sample"]

    def reextraction_of(self, member):
        """The worksheet a sample was withheld from for re-extraction, shown
        beside it ("Re-extraction of WS-358"), or "" (the portal's registry,
        written when the re-extraction was saved)."""
        if not hasattr(self, "_reextractions"):
            from senaite.pfas import annotation_store
            from senaite.pfas.browser.extraction_corrections import REGISTRY_KEY
            try:
                from bika.lims import api
                portal = api.get_portal()
                self._reextractions = annotation_store.read_json(portal, REGISTRY_KEY, {}) or {}
            except Exception:                               # noqa: BLE001
                self._reextractions = {}
        from senaite.pfas.browser.extraction_corrections import reextraction_of
        ws = reextraction_of(self._reextractions, (member or {}).get("sample_uid") or u"")
        return ws if ws and ws != self.context.getId() else u""

    def qc_members(self):
        return [m for m in self.members() if m.get("role") != u"Sample"]

    def lfsm_members(self):
        return [m for m in self.members() if m.get("role") == u"LFSM"]

    def plan(self):
        # a study batch holds its part's replicates (made when the part was
        # assigned) and owes no routine QC
        from senaite.pfas import study_runs
        if study_runs.load_run(self.context) is not None:
            return {}
        n = len(self.sample_members())
        return eb.plan_qc(self.profile(), {}, n)

    def method_plan(self):
        """The QC the method asks for alone, the project's changes not
        applied: what a count is compared with to say its source."""
        from senaite.pfas import study_runs
        if study_runs.load_run(self.context) is not None:
            return {}
        from bika.lims import api
        from senaite.pfas.method_profile_store import get_profile
        mid = self.method_id()
        profile = (get_profile(api.get_portal(), mid) or {}) if mid else {}
        return eb.plan_qc(profile, {}, len(self.sample_members()))

    def sources(self):
        """{QC type: "method"|"project"}: who set each count of the plan."""
        return eb.qc_sources(self.method_plan(), self.plan())

    def qc_rows(self):
        """[{role, title, count, source}] for the QC table of step 2, in the
        order the QC types are always listed."""
        plan, sources = self.plan(), self.sources()
        return [{"role": r, "title": self.role_title(r), "count": plan[r], "source": sources.get(r, u"method")}
                for r in eb.QC_ROLES if plan.get(r)]

    def project_button(self):
        """{"label": the project's code, "url"} of the worksheet's project,
        None when its client Batch names none."""
        from bika.lims import api
        from senaite.pfas import project_ref
        batch = eb.linked_batch(self.context)
        return project_ref.button(self.portal_url(), project_ref.get_project(api.get_portal(), batch))

    def plan_text(self):
        plan = self.plan()
        return u", ".join(u"%s %d" % (r, plan[r]) for r in eb.QC_ROLES if plan.get(r)) or u"none"

    def shortfall(self):
        held = {}
        for m in self.qc_members():
            held[m["role"]] = held.get(m["role"], 0) + 1
        return dict((r, n - held.get(r, 0)) for r, n in self.plan().items() if n > held.get(r, 0))

    def levels(self):
        """[(label, value or None)] of the method's preset spikes for the
        batch's matrix, in its unit (spike_presets); [] for a method that
        takes the amount spiked as a whole number instead."""
        from senaite.pfas import spike_presets
        return [(label, value) for label, value, _a in spike_presets.presets(self.profile(), self.matrix(), self.unit())]

    def preset_option(self, level):
        """A preset's words in the drop-down: "Low, 50 ng/L", or "High,
        amount not set"."""
        from senaite.pfas import spike_presets
        return spike_presets.option_text(level[0], level[1], self.unit())

    def has_presets(self):
        """Whether the method's spikes are chosen from its preset levels."""
        from senaite.pfas import spike_presets
        return spike_presets.uses_presets(self.profile())

    def levels_for(self, m):
        """[(label, amount or None)] of the preset spikes of the member's QC
        kind (an LFSMD's are its LFSM's), in the batch's unit."""
        from senaite.pfas import spike_presets
        return spike_presets.levels_for(self.profile(), m.get("role"), self.matrix(), self.unit())

    def preset_amounts(self):
        """{(QC kind, level): amount or None} for a method with presets,
        else None: each kind's level has its own amount."""
        from senaite.pfas import spike_presets
        return spike_presets.amounts(self.profile(), self.matrix(), self.unit())

    def size_limit(self):
        """The method's worksheet size with its box's state (limit_states)."""
        from senaite.pfas import limit_states
        profile = self.profile()
        return dict(profile.get("extraction_batch") or {},
                    state=limit_states.box_state(profile, "worksheet_size"))

    def spike_prefill(self):
        """The native spike's volume in uL for the batch's matrix, from the
        method's stages in force; None when the method names none."""
        if not hasattr(self, "_spike_prefill"):
            self._spike_prefill = None
            try:
                portal = getToolByName(self.context, "portal_url").getPortalObject()
                from senaite.pfas import extraction_forms, stage_quantities
                mid = self.method_id()
                stages = extraction_forms.stages_in_force(portal, mid, self.profile()) if mid else []
                self._spike_prefill = stage_quantities.native_spike_volume(stages, self.matrix())
            except Exception:                               # noqa: BLE001
                logger.warning("native spike volume not read", exc_info=True)
        return self._spike_prefill

    def spike_volume_text(self, m):
        """A spike's Volume (uL) as the box starts: its own, else the
        method's native spike volume while the batch can still be edited."""
        own = (m.get("spike_volume_ul") or u"").strip()
        prefill = self.spike_prefill()
        if own or prefill is None or not self.may_change_members():
            return own
        return u"%g" % prefill

    def spike_changes(self):
        """{injection: the method's volume} the analyst changed, as the
        extraction record holds them."""
        if not hasattr(self, "_spike_changes"):
            from senaite.pfas import extraction_store
            held = extraction_store.load_table(self.context).get(eb.SPIKE_PREFILL_KEY)
            self._spike_changes = held if isinstance(held, dict) else {}
        return self._spike_changes

    def spike_source(self, m):
        """"changed" for a volume the analyst changed from the method's,
        "method" for one that is the method's, u"" otherwise."""
        if not eb.records_spike(m):
            return u""
        if m.get("injection") in self.spike_changes():
            return u"changed"
        prefill, own = self.spike_prefill(), (m.get("spike_volume_ul") or u"").strip()
        try:
            return u"method" if own and prefill is not None and float(own) == prefill else u""
        except ValueError:
            return u""

    def _save_spikes_prefill(self, members, spikes):
        """Keep, in the extraction record, which saved spike volumes differ
        from the method's native spike volume (eb.SPIKE_PREFILL_KEY): a
        changed volume is noted, one back at the method's is cleared. Nothing
        is asked of the analyst."""
        prefill = self.spike_prefill()
        if prefill is None:
            return
        from senaite.pfas import extraction_store
        names = dict((m["id"], m.get("injection")) for m in members)
        posted = dict((names[k], v[1]) for k, v in spikes.items() if k in names)
        changes = eb.spike_prefill_changes(posted, prefill)
        log = dict(extraction_store.load_table(self.context))
        before = log.get(eb.SPIKE_PREFILL_KEY) if isinstance(log.get(eb.SPIKE_PREFILL_KEY), dict) else {}
        kept = dict((k, v) for k, v in before.items() if k not in posted)
        kept.update(changes)
        if kept != before:
            log[eb.SPIKE_PREFILL_KEY] = kept
            extraction_store.save_table(self.context, log)
            self._spike_changes = kept

    def ports(self):
        """The ports of the SPE manifold the worksheet was built for
        (worksheet_manifold), [] for none or one no longer registered."""
        if not hasattr(self, "_ports"):
            self._ports = []
            try:
                from senaite.pfas import facility_qc as fq
                from senaite.pfas import worksheet_manifold
                from senaite.pfas import worksheet_samples as wsm
                serial = worksheet_manifold.stored(self.context)
                self._ports = wsm.manifold_ports(fq.list_units() if serial else [], serial)
            except Exception:                               # noqa: BLE001
                logger.warning("SPE manifold ports not read", exc_info=True)
        return self._ports

    def size_text(self):
        """"9 of 20 samples" when the method sets a maximum, "9 of 8
        members" when the manifold's ports are the tighter limit, else ''."""
        limit, ports = self.size_limit(), self.ports()
        members = self.members()
        cap = eb.capacity(limit, ports, len([m for m in members if m.get("role") == u"Sample"]),
                          len([m for m in members if m.get("role") != u"Sample"]))
        if not cap:
            return u""
        words = u"%d of %d %s" % (cap["counted"], cap["top"],
                                  u"samples" if cap["by"] == u"method" and not limit.get("count_qc") else u"members")
        advisory = eb.size_advisory(members, limit, ports)
        return words + (u" \u00b7 " + advisory if advisory else u"")

    def problems(self):
        return eb.problems(self.members(), self.size_limit(), self.preset_amounts(), self.ports())

    def blank_matrix_lots(self):
        """The reference-material lots usable today: what a matrix blank is
        made from (matrix_blank.py; their assigned levels sit on the lot)."""
        if not hasattr(self, "_bm_lots"):
            from senaite.pfas import lab_time
            from senaite.pfas.browser.bench_inventory import REAGENT, usable_lots
            from senaite.pfas.content.reagent import CATEGORY_REFERENCE
            portal = getToolByName(self.context, "portal_url").getPortalObject()
            try:
                lots = usable_lots(portal, lab_time.today().isoformat())
            except Exception:                                # noqa: BLE001
                lots = []
            self._bm_lots = [l for l in lots if l.get("kind") == REAGENT
                             and l.get("category") == CATEGORY_REFERENCE]
        return self._bm_lots

    def lot_options(self, m):
        """The usable lots, and the member's own lot even once it no longer is
        (a save must not drop it)."""
        lots = list(self.blank_matrix_lots())
        uid = m.get("lot") or u""
        if uid and uid not in [l.get("uid") for l in lots]:
            from senaite.pfas.browser.bench_inventory import REAGENT, item_index
            portal = getToolByName(self.context, "portal_url").getPortalObject()
            held = item_index(portal).get((REAGENT, uid))
            lots.append(held or {"uid": uid, "name": uid, "lot_number": u""})
        return lots

    def lot_number_of(self, m):
        """A blank-matrix member's chosen lot number, u"" for none: drawn in full under its list."""
        uid = m.get("lot") or u""
        hit = [l for l in self.lot_options(m) if l.get("uid") == uid] if uid else []
        return (hit[0].get("lot_number") or u"") if hit else u""

    def member_name(self, mid):
        """A member's injection name by its id, an em dash for none."""
        hit = [m for m in self.members() if m.get("id") == mid] if mid else []
        return (hit[0].get("injection") or mid) if hit else u"\u2014"

    def lot_name(self, m):
        """A blank-matrix member's lot as its drop-down names it."""
        uid = m.get("lot") or u""
        hit = [l for l in self.lot_options(m) if l.get("uid") == uid] if uid else []
        return (u"%s %s" % (hit[0].get("name") or u"", hit[0].get("lot_number") or u"")).strip() if hit \
            else (uid or u"\u2014")

    def spike_lots(self):
        """The lots usable today a spike can be made with: prepared
        standards and reference-material reagents, by lot number."""
        if not hasattr(self, "_spike_lots"):
            from senaite.pfas import lab_time
            from senaite.pfas.browser.bench_inventory import PREPARED, REAGENT, usable_lots
            from senaite.pfas.content.reagent import CATEGORY_REFERENCE
            portal = getToolByName(self.context, "portal_url").getPortalObject()
            try:
                lots = usable_lots(portal, lab_time.today().isoformat())
            except Exception:                                # noqa: BLE001
                lots = []
            self._spike_lots = [l for l in lots if l.get("lot_number") and (
                l.get("kind") == PREPARED
                or (l.get("kind") == REAGENT and l.get("category") == CATEGORY_REFERENCE))]
        return self._spike_lots

    def _lot_scope(self, number):
        """The lot's entries sorted for this method (spike_presets.lot_scope),
        None when its concentrations cannot be read."""
        if not hasattr(self, "_lot_values"):
            from senaite.pfas.browser.batch_api import spike_lot_values
            from senaite.pfas import compound_library, compound_library_store
            portal = getToolByName(self.context, "portal_url").getPortalObject()
            self._lot_values = spike_lot_values(portal)
            try:
                library = compound_library_store.library()
                n2k = compound_library.name_to_keyword(library)
                self._keyword_of = lambda name: compound_library.keyword_of(library, name, n2k)
                self._keyword_for = lambda name: n2k.get(name, name)
            except Exception:                                # noqa: BLE001
                self._keyword_of, self._keyword_for = (lambda name: None), None
            try:
                # the run's panel: the method x matrix's analytes and their isomer peaks
                from senaite.pfas import isomers
                from senaite.pfas.method_profile_store import get_included_analytes
                self._panel = (isomers.with_peaks(get_included_analytes(portal, self.method_id(), self.matrix()),
                                                  self.profile()) if self.method_id() else [])
            except Exception:                                # noqa: BLE001
                self._panel = []
        from senaite.pfas import spike_presets
        conc = self._lot_values(number)
        # the run's own scope (spike_presets.lot_scope through lot_key)
        return None if conc is None else spike_presets.lot_scope(conc, self._panel, self._keyword_of,
                                                                   getattr(self, "_keyword_for", None))

    def spike_lot_options(self, m):
        """[(lot number, label)]: the usable spike lots, each saying how many
        of the method's compounds it holds and how many outside entries are
        ignored (spike lots name only the method's compounds), and the
        member's own lot even once it no longer is (a save must not drop
        it)."""
        from senaite.pfas import spike_presets
        # the lot number leads: a list capped to its cell cuts the name, never the number
        out = [(l["lot_number"], spike_presets.lot_option_text(
                    (u"%s %s" % (l["lot_number"], l.get("name") or u"")).strip(), self._lot_scope(l["lot_number"])))
               for l in self.spike_lots()]
        own = (m.get("spike_lot") or u"").strip()
        if own and own not in [k for k, _l in out]:
            out.append((own, own))
        return out

    def records_spike(self, m):
        return eb.records_spike(m)

    def follows_lfsm(self, m):
        """An LFSMD's spike cells (eb.lfsmd_spike_cells); None for any other
        member."""
        return eb.lfsmd_spike_cells(m, self.members())

    def needs_parent(self, m):
        return m.get("role") in eb.NEEDS_PARENT and m.get("role") != u"LFSMD"

    def spiked(self, m):
        return m.get("role") in eb.SPIKED

    def role_title(self, role):
        return eb.ROLE_TITLES.get(role, role)

    def add_roles(self):
        """The QC roles the method switches on (what may be added by hand)."""
        qca = self.profile().get("qc_acceptance") or {}
        return [r for r in eb.QC_ROLES if (qca.get(r) or {}).get("enabled")]

    def add_samples_url(self):
        return u"%s/@@pfas-worksheet-samples" % self.context.absolute_url()

    def guide_url(self):
        return u"%s/@@pfas-extraction-guide?batch_uid=%s" % (self.portal_url(), self.context.UID())

    # ── 4. labels ───────────────────────────────────────────────────────

    def label_containers(self):
        return [c for c in self.profile().get("extraction_labels") or [] if isinstance(c, dict)]

    def label_meta(self):
        client = eb.linked_batch(self.context)
        return {"worksheet": self.context.getId(),
                "batch": client.getId() if client is not None else u"",
                "method": self.profile().get("display_name") or self.method_id(),
                "matrix": self.matrix(),
                "date": lab_time.today().isoformat(), "analyst": self._user()}

    def label_rows(self):
        return eb.label_rows(self.members(), self.label_containers(), self.label_meta())

    def labels_state(self):
        """{"issued", "current", "last"}: issued at least once, and whether
        the members still print what the last issue printed."""
        issues = eb.label_issues(self.context)
        last = issues[-1] if issues else None
        current = bool(last) and last.get("signature") == [list(r) for r in eb.labels_signature(self.members())]
        at = (last or {}).get("at") or u""
        return {"issued": bool(last), "current": current, "last": last, "count": len(issues),
                "at": print_doc.lab_or(at, at[:16].replace("T", " "))}

    # ── 5. requests from review ─────────────────────────────────────────

    def requests(self):
        return eb.load_requests(self.context)


    def print_url(self):
        return u"%s/@@pfas-extraction-labels" % self.context.absolute_url()

    def message(self):
        return self.request.form.get("ok") or u"", self.request.form.get("error") or u""

    # ── saving ───────────────────────────────────────────────────────────────

    def _back(self, ok=u"", error=u""):
        try:
            from urllib import quote_plus
        except ImportError:                                 # pragma: no cover
            from urllib.parse import quote_plus
        q = (u"ok=" + quote_plus(ok.encode("utf-8"))) if ok else (u"error=" + quote_plus(error.encode("utf-8")))
        self.request.response.redirect(u"%s/@@pfas-extraction-batch?%s" % (self.context.absolute_url(), q))
        return u""

    def _post(self):
        from senaite.pfas.browser.perms import refuse
        if not self.can_edit():
            return refuse(self.request, "Forbidden: bench, analyst or manager role required")
        try:
            from plone.protect import CheckAuthenticator
            CheckAuthenticator(self.request)
        except ImportError:
            pass
        f = self.request.form
        action = f.get("action") or u""
        if f.get("remove"):                    # a row's Remove button
            action, f["member"] = "remove", f.get("remove")
        members = self.members()
        refused = eb.finalised_refusal(action, members, f, self.finalised())
        if refused:
            return self._back(error=refused)
        who = self._user()
        at = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        if action == "populate":
            members = eb.populate(members, self.plan(), self.context.getId(), who, at)
            sources = self.sources()
            ok = (u"QC populated from the project" if u"project" in sources.values()
                  else u"QC populated from the method profile")
        elif action == "add":
            role = f.get("role") or u""
            if role not in self.add_roles():
                return self._back(error=u"Choose a QC type the method switches on.")
            plan = dict((r, len([m for m in members if m.get("role") == r])) for r in eb.QC_ROLES)
            plan[role] = plan.get(role, 0) + 1
            members = eb.populate(members, plan, self.context.getId(), who, at)
            ok = u"%s added" % role
        elif action == "remove":
            mid = f.get("member") or u""
            gone = [m for m in members if m["id"] == mid and m.get("role") != u"Sample"]
            if not gone:
                return self._back(error=u"Only a QC member can be removed.")
            members = [m for m in members if m["id"] != mid]
            for m in members:
                if m.get("parent") == mid or m.get("lfsm_of") == mid:
                    m["parent" if m.get("parent") == mid else "lfsm_of"] = u""
            ok = u"%s removed" % gone[0].get("injection")
        elif action == "made":
            requests, req, error = eb.mark_made(eb.load_requests(self.context), f.get("request") or u"", who, at)
            if error:
                return self._back(error=error)
            if req["kind"] == u"dilution":
                # written to the dilution log the pipeline reads (the extraction record)
                from senaite.pfas import extraction_store, sample_table
                log = dict(extraction_store.load_table(self.context))
                rows, derr = sample_table.append_dilution(
                    log.get("samples"), req["injection"], req["new_injection"], req["fold"], who, at)
                if derr:
                    return self._back(error=derr)
                log["samples"] = rows
                extraction_store.save_table(self.context, log)
            eb.save_requests(self.context, requests)
            return self._back(ok=u"%s made as %s" % (req["injection"], req["new_injection"]))
        elif action == "issue_labels":
            held = eb.problems(members, self.size_limit(), self.preset_amounts(), self.ports())
            if held:
                return self._back(error=u"Not issued: %s" % held[0])
            state = self.labels_state()
            if self.finalised() and not state["issued"]:
                # a first issue names the members (and numbers the batch):
                # never once the extraction is finalised
                return self._back(error=eb.FINALISED_REFUSED)
            reason = (f.get("reason") or u"").strip()
            if state["issued"] and state["current"]:
                return self._back(error=u"The labels already issued are current. Print them again instead.")
            if state["issued"] and not reason:
                return self._back(error=u"Say why the labels are issued again.")
            # the injection names (injection_names.py): a batch issued for the
            # first time takes its number for the day and every member its
            # name by the scheme; a batch issued before the scheme keeps its
            # names, a scheme batch names only members added since
            code = eb.batch_code_of(self.context)
            if not code and not state["issued"]:
                from bika.lims import api
                code = eb.issue_batch_code(api.get_portal(), self.context, at[:10])
            if code:
                from senaite.pfas import injection_names as nm
                prof = self.profile() or {}
                named = eb.name_members(members, nm.method_code(prof, self.method_id()),
                                        lambda mx: nm.matrix_code(prof, mx), code)
                if self.finalised() and eb.renamed(members, named):
                    return self._back(error=eb.FINALISED_REFUSED)
                members = named
                if not self.finalised():
                    eb.save(self.context, eb.follow_lfsm(members))
                    self._members = members
            eb.record_label_issue(self.context, {
                "at": at, "by": who, "labels": len(self.label_rows()), "reason": reason,
                "signature": [list(r) for r in eb.labels_signature(members)]})
            self.request.response.redirect(self.print_url())
            return u""
        elif action == "save":
            # once finalised a save writes the subtraction blank alone: every
            # member fact stays as the finaliser signed it (finalised_refusal)
            locked = self.finalised()
            saved_spikes = None
            if not locked:
                unit = self.unit()
                presets = self.preset_amounts()
                from senaite.pfas import spike_presets
                for m in members:
                    if m.get("role") == u"Sample":
                        continue
                    key = m["id"]
                    for field in ("parent", "lfsm_of", "level", "lot"):
                        if (u"%s.%s" % (key, field)) in f:
                            m[field] = (f.get(u"%s.%s" % (key, field)) or u"").strip()
                    if presets is not None:
                        # a preset spike: its level is the spike, the amount the preset's
                        if m.get("role") in eb.SPIKED and m.get("role") != u"LFSMD":
                            value = spike_presets.amount_of(presets, m.get("role"), m.get("level"))
                            m["amount"], m["unit"] = ((spike_presets.amount_text(value), unit)
                                                      if value is not None else (u"", u""))
                    elif (u"%s.amount" % key) in f:
                        # no presets: the amount spiked, a whole number in the matrix's unit
                        amount = (f.get(u"%s.amount" % key) or u"").strip()
                        why = spike_presets.amount_problem(amount)
                        if why:
                            return self._back(error=u"%s: %s" % (m.get("injection") or key, why))
                        # the level a member holds is kept: the amount is the spike
                        m["amount"], m["unit"] = amount, (unit if amount else u"")
                # each spike's lot and volume, on the members that record them
                spikes = {}
                for m in members:
                    key = m["id"]
                    if eb.records_spike(m) and (u"%s.spike_lot" % key) in f:
                        volume = f.get(u"%s.spike_volume_ul" % key) or u""
                        why = eb.spike_volume_problem(volume)
                        if why:
                            return self._back(error=u"%s: %s" % (m.get("injection") or key, why))
                        spikes[key] = (f.get(u"%s.spike_lot" % key) or u"", volume)
                members = eb.set_spikes(members, spikes)
                saved_spikes = spikes
            # the method blank the run compares with / subtracts
            if f.get("subtract_mb"):
                before = (eb.subtraction_blank(members) or {}).get("id")
                if f.get("subtract_mb") != before and self._run_delivered():
                    # once a run is in, a change is a review act: Data Review
                    # records it with a reason and holds release until the run
                    # is reprocessed
                    return self._back(error=u"A run is already in. Change the subtraction blank "
                                            u"at Data Review, and give a reason.")
                why = eb.mark_subtraction_blank(members, f.get("subtract_mb"))
                if why:
                    return self._back(error=why)
            ok = u"Saved"
        else:
            return self._back(error=u"Unknown action.")
        if self.finalised():
            eb.save(self.context, members)
            return self._back(ok=ok)
        members = eb.follow_lfsm(members)
        eb.save(self.context, members)
        if action == "save" and saved_spikes is not None:
            self._save_spikes_prefill(members, saved_spikes)
        self._record_spike_uses(members, who, at)
        return self._back(ok=ok)

    def _spike_lot_resolver(self):
        """A spike lot number to the inventory lot it names, (kind, uid), or
        None: the spike lots offered first, then any lot of that number."""
        from bika.lims import api
        from senaite.pfas.browser.bench_inventory import inventory_items
        offered = [(l["kind"], l["uid"], l.get("lot_number")) for l in self.spike_lots()]
        try:
            every = [(i["kind"], i["uid"], i.get("lot_number")) for i in inventory_items(api.get_portal())]
        except Exception:                                    # noqa: BLE001
            every = []
        by_lot = {}
        for kind, uid, number in every[::-1] + offered[::-1]:
            if number:
                by_lot[number] = (kind, uid)
        return by_lot.get

    def _record_spike_uses(self, members, who, at):
        """Each spike is a use of its lot in the usage ledger: saving the
        batch replaces its spike rows and no other stage's."""
        from senaite.pfas import inventory_ledger, worksheet_lots
        try:
            rows = worksheet_lots.spike_ledger_rows(members, self._spike_lot_resolver())
            inventory_ledger.record_stage(None, self.context.UID(), self.context.getId(),
                                          worksheet_lots.SPIKE_STAGE, worksheet_lots.SPIKE_STAGE_NAME,
                                          rows, who, at)
        except Exception as exc:                            # noqa: BLE001
            logger.error("usage ledger: the spikes of %s not written: %s", self.context.getId(), exc)

    def _run_delivered(self):
        from zope.annotation.interfaces import IAnnotations
        from senaite.pfas.browser.run_builder import RUN_FILES_KEY
        try:
            return bool(json.loads(IAnnotations(self.context).get(RUN_FILES_KEY) or u"[]"))
        except (TypeError, ValueError):
            return True

    def _user(self):
        try:
            user = self.context.portal_membership.getAuthenticatedMember()
            return user.getProperty("fullname") or user.getId()
        except Exception:                                   # noqa: BLE001
            return u""


class PFASExtractionLabelsView(LabelPrint, PFASExtractionBatchView):
    """@@pfas-extraction-labels: the labels last issued, printed from the
    issued Extraction labels design (Document Templates), one PDF page per
    label (label_pdf.LabelPrint)."""

    label_kind = "extraction_label"

    def __call__(self):
        from senaite.pfas.browser.perms import refuse_reader_post
        flatten_form(self.request)
        refused = refuse_reader_post(self.context, self.request)
        if refused is not None:
            return refused
        if not self.labels_state()["issued"]:
            self.request.response.redirect(u"%s/@@pfas-extraction-batch?error=%s" % (
                self.context.absolute_url(), u"Issue+the+labels+first."))
            return u""
        return self.labels_response(self.label_rows(), "%s-labels.pdf" % self.context.getId())

    def label_subject(self):
        return self.context.getId()

    def label_back(self):
        return (u"Extraction worksheet", u"%s/@@pfas-extraction-batch" % self.context.absolute_url())
