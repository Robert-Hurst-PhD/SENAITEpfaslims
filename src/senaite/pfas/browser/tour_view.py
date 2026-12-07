# -*- coding: utf-8 -*-
"""@@pfas-tour: the client tour, eleven steps of the client's journey
(client_tour.py). One step is shown at a time (?step=<key>) with the list
of all eleven: its picture with numbered boxes over it, one sentence per
box, Back and Next (and the Left and Right keys), and "Open the real page"
only where the viewer may open it (page_access.may_open). A step whose
picture is missing or stale still draws its words and says its picture
isn't available yet. The tour is for the lab's staff and the read-only
inspector, never a client. Read-only: a view writes nothing.

Python 2.7 compatible.
"""
from __future__ import absolute_import, print_function, unicode_literals

from AccessControl import getSecurityManager
from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

from senaite.pfas import client_tour
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.view_helpers import ViewHelpers

class PFASTourView(ViewHelpers, BrowserView):

    template = ViewPageTemplateFile("templates/pfas_tour.pt")

    def __call__(self):
        flatten_form(self.request)
        if not self.may_open():
            from zExceptions import Unauthorized
            raise Unauthorized("The tour is for laboratory staff.")
        return self.template()

    def may_open(self):
        """The roles the tour is shown to (client_tour.visible_to). Help
        draws its link only when this holds."""
        return client_tour.visible_to(self._roles())

    def _portal(self):
        return getToolByName(self.context, "portal_url").getPortalObject()

    def _roles(self):
        portal = self._portal()
        try:
            return list(getSecurityManager().getUser().getRolesInContext(portal))
        except Exception:                                   # noqa: BLE001
            return []

    def steps(self):
        if not hasattr(self, "_steps"):
            self._steps = client_tour.load_steps()
        return self._steps

    def position(self):
        keys = [s["key"] for s in self.steps()]
        want = (self.request.form.get("step") or u"").strip()
        return keys.index(want) if want in keys else 0

    def _step_url(self, key):
        return u"%s/@@pfas-tour?step=%s" % (self.portal_url(), key)

    def rail(self):
        """The steps for the list, with the link, number and state."""
        here = self.position()
        return [{"n": i + 1, "key": s["key"], "title": s["title"], "url": self._step_url(s["key"]),
                 "state": "now" if i == here else ("done" if i < here else "next")}
                for i, s in enumerate(self.steps())]

    def _may_open(self, path):
        from senaite.pfas.browser.page_access import may_open
        return may_open(self._portal(), path)

    def current(self):
        """The step shown: its words, its boxes' sentences, its picture
        (None when missing or stale) and the real page's address (None
        when the viewer may not open it)."""
        if hasattr(self, "_current"):
            return self._current
        step = self.steps()[self.position()]
        self._current = client_tour.shown(step, self.position(), len(self.steps()),
                                          client_tour.capture(step["key"]), self.portal_url(), self._may_open)
        return self._current

    def neighbours(self):
        here, keys = self.position(), [s["key"] for s in self.steps()]
        return {"prev": self._step_url(keys[here - 1]) if here else None,
                "next": self._step_url(keys[here + 1]) if here + 1 < len(keys) else None}
