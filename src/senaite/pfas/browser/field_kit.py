# -*- coding: utf-8 -*-
"""@@pfas-field-kit: the lab plans a client's bottle kit (board 11).

GET ?client=<uid>&project=<uid> draws the kit page: the points of the
project's Field plan with a count, an analysis and the container words of
each, the field QC the plan's frequency suggests, and (after Preview) the
samples that would be made. POST action=create makes them with
field_planned.plan_samples, waiting to be sampled until a field sampler scans
a label; the kit view then shows each bottle's status, and the labels print
from @@pfas-field-kit-labels through the house label path. Lab roles only.

Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

import json
import logging

from bika.lims import api
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

from senaite.pfas import field_contract as fc
from senaite.pfas import field_kit
from senaite.pfas.browser.label_pdf import LabelPrint

logger = logging.getLogger("senaite.pfas.field_kit")

NO_PROJECT = u"Choose a client and one of its projects with a Field plan."
NO_ROWS = u"Plan at least one sample."
NO_TEMPLATE = (u"No sample template requires sampling: set one up in Setup, Sample Templates, with Sampling required "
               u"ticked, so the planned samples wait for the field.")
NOT_MADE = u"The samples were not planned: {0}"
EXPIRED = u"This page has expired. Reload it and try again."


class FieldKitView(BrowserView):
    template = ViewPageTemplateFile("templates/field_kit.pt")

    def __call__(self):
        from senaite.pfas.browser import perms
        portal = api.get_portal()
        if not perms.is_staff(portal):
            return perms.refuse(self.request, u"Planning a bottle kit is for laboratory staff.")
        self.errors, self.done, self._created = [], u"", []
        if self.request.method == "POST" and self.request.form.get("action") == "create":
            if not perms.may_write(portal):
                return perms.refuse(self.request, u"This account is read-only.")
            if self._token_ok():
                self._create()
        return self.template()

    # ── the choices ───────────────────────────────────────────────────────

    def portal_url(self):
        return api.get_portal().absolute_url()

    def asset_version(self):
        from senaite.pfas.browser.asset_version import asset_version
        return asset_version()

    def _form(self, name):
        value = self.request.form.get(name)
        return (value.decode("utf-8", "replace") if isinstance(value, bytes) else value or u"").strip()

    def clients(self):
        return sorted(({"uid": api.get_uid(c), "title": fc.to_text(api.get_title(c))} for c in
                       (api.get_object(b) for b in api.search({"portal_type": "Client", "is_active": True},
                                                              "senaite_catalog_client"))),
                      key=lambda c: c["title"].lower())

    def client_uid(self):
        return self._form("client")

    def projects(self):
        folder = api.get_portal().get("pfas_projects")
        out = []
        for p in (folder.objectValues() if folder is not None else []):
            if getattr(p, "portal_type", None) != "PFASProject" or getattr(p, "client_uid", u"") != self.client_uid():
                continue
            info = self._info(p.UID())
            if info and info["plan"]["revision"] and info["plan"]["points"]:
                out.append({"uid": info["uid"], "title": info["title"]})
        return sorted(out, key=lambda p: p["title"].lower())

    def project_uid(self):
        return self._form("project")

    def _info(self, uid):
        from senaite.pfas import field_plan
        return field_plan.project_info(api.get_portal(), uid)

    def info(self):
        if not hasattr(self, "_proj"):
            info = self._info(self.project_uid()) if self.project_uid() else None
            ok = info is not None and info["client_uid"] == self.client_uid() and info["plan"]["points"]
            self._proj = info if ok else None
        return self._proj

    def templates(self):
        out = []
        for b in api.search({"portal_type": "SampleTemplate", "is_active": True}, "senaite_catalog_setup"):
            t = api.get_object(b)
            if t.getSamplingRequired():
                out.append({"uid": api.get_uid(t), "title": fc.to_text(api.get_title(t))})
        return sorted(out, key=lambda t: t["title"].lower())

    def template_uid(self):
        return self._form("template") or (self.templates() or [{"uid": u""}])[0]["uid"]

    def samplers(self):
        client = api.get_object_by_uid(self.client_uid(), None)
        out = []
        for c in (client.objectValues(str("Contact")) if client is not None else []):
            if fc.read_roles(c)["field_staff"]:
                out.append({"uid": api.get_uid(c), "title": fc.to_text(c.getFullname() or c.getId())})
        return out

    def sampler_uid(self):
        return self._form("sampler") or (self.samplers() or [{"uid": u""}])[0]["uid"]

    def points(self):
        """One row per point of the plan: its matrix, locations, the analyses
        the matrix has, the count asked for and the container words."""
        if hasattr(self, "_points"):
            return self._points
        from senaite.pfas import field_plan
        info, rows = self.info(), []
        if info is None:
            return rows
        client = api.get_object_by_uid(info["client_uid"], None)
        choices = field_plan.choices(api.get_portal(), client)
        methods = choices.get("methods") or []
        template = api.get_object_by_uid(self.template_uid(), None) if self.template_uid() else None
        parts = template.getPartitions() if template is not None and hasattr(template, "getPartitions") else []
        for uid in info["plan"]["points"]:
            p = field_plan.point_info(uid)
            if p is None or p["client_uid"] != info["client_uid"]:
                continue
            planned = next((a["method"] for a in info["plan"]["analyses"] if a["sample_type"] == p["sample_type"]), u"")
            offered = [m for m in methods if p["sample_type"] in (m.get("sample_types") or [])]
            refs = field_kit.template_refs(parts, p["sample_type"], self._title_of)
            box = u", ".join(t for _u, t in refs["container"] if t)
            pres = u", ".join(t for _u, t in refs["preservation"] if t)
            rows.append({
                "uid": uid, "title": p["title"], "matrix": p["sample_type_title"],
                "locations": [l["label"] for l in p["facts"]["locations"] if l["active"]],
                "methods": offered, "method": self._form("method_" + uid) or planned,
                "count": self._form("count_" + uid) if ("count_" + uid) in self.request.form else u"1",
                "container": box, "preservation": pres,
                "container_uid": refs["container"][0][0] if refs["container"] else u"",
                "preservation_uid": refs["preservation"][0][0] if refs["preservation"] else u""})
        self._points = rows
        return rows

    @staticmethod
    def _title_of(uid):
        obj = api.get_object_by_uid(uid, None)
        return fc.to_text(api.get_title(obj)) if obj is not None else u""

    def qc(self):
        """The field QC rows: the plan's suggestion, or the counts the lab changed."""
        if hasattr(self, "_qc"):
            return self._qc
        info = self.info()
        n = sum(field_kit.count_of(p["count"]) for p in self.points())
        rows = []
        for s in field_kit.suggest_qc(info["plan"]["field_qc"] if info else [], n):
            key = "qc_" + s["kind"]
            count = field_kit.count_of(self._form(key)) if key in self.request.form else s["count"]
            rows.append({"kind": s["kind"], "words": s["words"], "count": count, "why": s["why"],
                         "of": self._form("of_" + s["kind"]) or (self.points() or [{"title": u""}])[0]["title"]})
        self._qc = rows
        return rows

    def preview(self):
        return field_kit.kit_rows(self.points(), self.qc(), [r["client_sample_id"] for r in self.kit()])

    def preview_shown(self):
        return bool(self.info()) and self._form("action") in ("preview", "create")

    # ── the kit: what was made and how far it has been sampled ────────────

    def kit(self):
        if hasattr(self, "_kit"):
            return self._kit
        from senaite.pfas import field_planned
        info = self.info()
        rows = field_planned.kit_of(api.get_portal(), info["uid"], info["client_uid"]) if info else []
        self._kit = rows
        return rows

    def kit_state(self):
        return field_kit.kit_state(self.kit())[0]

    def labels_url(self):
        return u"%s/@@pfas-field-kit-labels?client=%s&project=%s" % (
            self.portal_url(), self.client_uid(), self.project_uid())

    def kit_id(self):
        """The one-time id of the kit this form makes: a repeated post of the
        same form returns that kit and makes nothing new."""
        if not hasattr(self, "_kit_id"):
            import re
            import uuid
            posted = self._form("kit")
            self._kit_id = posted if re.match(r"^[0-9a-f]{32}$", posted) else uuid.uuid4().hex
        return self._kit_id

    def token(self):
        from plone.protect.authenticator import createToken
        return createToken()

    def _token_ok(self):
        from plone.protect import CheckAuthenticator
        from zExceptions import Forbidden
        try:
            CheckAuthenticator(self.request)
        except Forbidden:
            self.errors.append(EXPIRED)
            return False
        return True

    # ── make the samples ──────────────────────────────────────────────────

    def _create(self):
        from senaite.pfas import field_planned
        from senaite.pfas.browser import perms
        from senaite.pfas import config_history
        info = self.info()
        if info is None:
            self.errors.append(NO_PROJECT)
            return
        if not self.templates():
            self.errors.append(NO_TEMPLATE)
            return
        rows = self.preview()
        if not rows:
            self.errors.append(NO_ROWS)
            return
        again = [r for r in self.kit() if r["kit_id"] == self.kit_id()]
        if again:
            self.done = u"This kit was already planned: {0} samples.".format(len(again))
            self._renew()
            return
        by, at = perms.signed_in_name(self.context), config_history.now()[:16]
        try:
            made, problems = field_planned.plan_samples(api.get_portal(), self.request, info, self.template_uid(),
                                                        self.sampler_uid(), rows, by, at, kit_id=self.kit_id())
        except ValueError as exc:
            made, problems = [], [u"%s" % exc]
        if problems:
            from transaction import abort
            abort()
            self.errors.extend(NOT_MADE.format(p) if len(problems) == 1 else p for p in problems)
            return
        self.done = u"{0} samples planned.".format(len(made))
        self._renew()

    def _renew(self):
        """The next kit the form makes is a new one, and the kit list is read again."""
        import uuid
        self._kit_id = uuid.uuid4().hex
        self.__dict__.pop("_kit", None)


class FieldKitLabelsView(LabelPrint, BrowserView):
    """@@pfas-field-kit-labels?client=&project=[&uids=a,b]: a label for each
    bottle of a project's kit still planned (or the ones named), by the
    sample-label design the lab issued."""

    label_kind = "sample_label"

    def __call__(self):
        from senaite.pfas.browser import perms
        portal = api.get_portal()
        if not perms.is_staff(portal):
            return perms.refuse(self.request, u"Printing labels is for laboratory staff.")
        from senaite.pfas import field_planned, field_plan, lab_time
        info = field_plan.project_info(portal, (self.request.form.get("project") or u"").strip())
        if info is None or info["client_uid"] != (self.request.form.get("client") or u"").strip():
            return self.labels_response([], "labels.pdf")
        names = (self.request.form.get("uids") or u"")
        wanted = set(x for x in names.split(u",") if x)
        kit = [r for r in field_planned.kit_of(portal, info["uid"], info["client_uid"])
               if r["state"] != "cancelled" and (not wanted or r["uid"] in wanted)]
        client = api.get_object_by_uid(info["client_uid"], None)
        rows = field_kit.label_rows(kit, fc.to_text(api.get_title(client)) if client is not None else u"",
                                    lab_time.today().isoformat())
        return self.labels_response(rows, "kit-labels.pdf")

    def label_subject(self):
        return self.request.form.get("project") or u""

    def label_back(self):
        return (u"Bottle kit", u"%s/@@pfas-field-kit?client=%s&project=%s" % (
            api.get_portal().absolute_url(), self.request.form.get("client") or u"",
            self.request.form.get("project") or u""))
