# -*- coding: utf-8 -*-
"""@@pfas-mi-guide: the manual integration guide for one method and analyte.

The chart comes from senaite.pfas.mi_guide_links.chart, which reads every
limit from the method profile and every reason from the lab's reason list;
this view only chooses the method and analyte, and the page draws the chart
through the one flowchart component (PFAS.components.flow). Read only.

?format=json&method=<id>&analyte=<a> answers the chart of that method
(mi_guide_links.chart) as JSON, for the side panel; a method with no
profile, or one that cannot be read, answers 404 with the reason.
"""
from __future__ import absolute_import, unicode_literals

import json

import six
from bika.lims import api
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

from senaite.pfas.browser.view_helpers import ViewHelpers


class PFASMIGuideView(ViewHelpers, BrowserView):

    template = ViewPageTemplateFile("templates/mi_guide.pt")

    def __call__(self):
        if self.request.form.get("format") == "json":
            return self._json()
        return self.template()

    def _json(self):
        """The chart of the method asked for, never another one: a method is
        answered when the store holds a profile for it (saved, or the shipped
        default before the install step writes the profiles)."""
        from senaite.pfas import method_profile_store as store
        form = self.request.form
        method = six.ensure_text(form.get("method") or u"")
        analyte = six.ensure_text(form.get("analyte") or u"")
        response = self.request.response
        response.setHeader("Content-Type", "application/json; charset=utf-8")
        response.setHeader("Cache-Control", "no-store")
        try:
            if method and store.get_profile(api.get_portal(), method):
                return json.dumps(self._chart(method, analyte))
            error = u"No method profile named {0}.".format(method)
        except store.ProfileUnreadable:
            error = u"The method profile of {0} cannot be read.".format(method)
        response.setStatus(404)
        return json.dumps({"error": error})

    def _chart(self, method_id, asked_analyte):
        """The guide's chart for `method_id` and the analyte asked for
        (mi_guide_links.chart), with the lab's reasons and the smallest
        manual change a blank setting resolves to."""
        from senaite.pfas import method_profile_store as store
        from senaite.pfas import mi_guide_links
        from senaite.pfas import raw_preview
        from senaite.pfas.browser.manual_integration_view import get_settings
        portal = api.get_portal()
        return mi_guide_links.chart(store.get_profile(portal, method_id) or {}, method_id,
                                    self.method_name(method_id), asked_analyte,
                                    get_settings().get("reasons"), raw_preview.DEFAULT_MIN_MANUAL_CHANGE_PCT,
                                    portal.absolute_url())

    def methods(self):
        from senaite.pfas import method_profile_store as store
        return sorted(store.list_method_ids(api.get_portal()))

    def selected_method(self):
        ms = self.methods()
        m = self.request.form.get("method") or u""
        return m if m in ms else (ms[0] if ms else None)

    def _profile(self):
        from senaite.pfas import method_profile_store as store
        m = self.selected_method()
        return store.get_profile(api.get_portal(), m) or {} if m else {}

    def analytes(self):
        return list(self._profile().get("master_analyte_set") or [])

    def selected_analyte(self):
        a = self.request.form.get("analyte") or u""
        return a if a in self.analytes() else None

    def improper(self):
        from senaite.pfas import manual_integration as mi
        return mi.IMPROPER

    def chart_json(self):
        """The chart of the method the picker shows and the analyte asked
        for, as JSON placed inside the page's script element: script_json
        writes every <, > and & escaped, so no value can end the element.
        With no method listed the steps are still drawn: no limit from a
        profile, the smallest manual change shown as its default."""
        from senaite.pfas import document_templates
        asked = six.ensure_text(self.request.form.get("analyte") or u"")
        return six.ensure_text(document_templates.script_json(
            self._chart(self.selected_method() or u"", asked)))
