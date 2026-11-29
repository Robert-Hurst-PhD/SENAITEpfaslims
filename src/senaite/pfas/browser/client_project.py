# -*- coding: utf-8 -*-
"""@@pfas-client-project: a client's project, its QAPP and its Field plan.

The page is a shell: static/pfas-field-plan.js draws the three tabs from the
field JSON views, which decide who may read and write what. The same view,
with tab=parameters and no project, is the lab manager's editor of the field
parameters (the measurements a plan may ask the phone for).
Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

TABS = ((u"overview", u"Overview"), (u"qapp", u"QAPP"), (u"field", u"Field plan"))
TAB_IDS = tuple(t[0] for t in TABS)
PARAMETERS = u"parameters"


def pick_tab(raw):
    """The tab asked for, Overview when it is none of the three."""
    raw = (raw or u"").strip().lower()
    return raw if raw in TAB_IDS or raw == PARAMETERS else TAB_IDS[0]


def may_edit_parameters(portal):
    """Only a lab manager changes the lab's field parameters."""
    from senaite.pfas.browser import perms
    return perms.require_manager(portal)


class ClientProjectView(BrowserView):
    """GET @@pfas-client-project?project=<uid>&tab=overview|qapp|field, and
    ?tab=parameters for the lab's field parameters (managers only)."""

    template = ViewPageTemplateFile("templates/client_project.pt")

    def __call__(self):
        if self.tab() == PARAMETERS and not may_edit_parameters(self._portal()):
            from zExceptions import Forbidden
            raise Forbidden("The field parameters are for lab managers.")
        return self.template()

    def _portal(self):
        from Products.CMFCore.utils import getToolByName
        return getToolByName(self.context, "portal_url").getPortalObject()

    def portal_url(self):
        return self._portal().absolute_url()

    def tab(self):
        return pick_tab(self.request.form.get("tab"))

    def mode(self):
        return u"parameters" if self.tab() == PARAMETERS else u"project"

    def project(self):
        return (self.request.form.get("project") or u"").strip()

    def title(self):
        return u"Field parameters" if self.mode() == u"parameters" else u"Client project"

    def crumb(self):
        return u"Lab Settings" if self.mode() == u"parameters" else u"Client portal · Projects"

    def asset_version(self):
        from senaite.pfas.browser.asset_version import asset_version
        return asset_version()
