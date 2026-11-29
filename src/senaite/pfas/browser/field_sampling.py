# -*- coding: utf-8 -*-
"""@@pfas-sampling: the phone page a field sampler records the chain of
custody on, its service worker and its web app manifest.

The page holds no data of its own: who is signed in, the projects, the trip
pack and the queue come from the JSON views (field_api) and the phone's
IndexedDB, so the same shell can be kept by the service worker and opened
with no signal, for whoever is signed in on the phone.

The service worker and the manifest are public and hold no data, like the
tracker; both are served as files of the add-on. The worker is scoped to
the path prefix @@pfas-sampling, which the desktop field pages
(@@pfas-field-map, @@pfas-client-project) do not share.
Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

import io
import json
import os

from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
SW_FILE = "pfas-sampling-sw.js"
PAGE = "@@pfas-sampling"


def _portal_url():
    from bika.lims import api            # imported here: tests load views without Zope
    return api.get_portal().absolute_url()


def manifest(portal_url):
    """The web app manifest: the page's name, where it opens and its icon.
    No colours: a manifest's colours are not tokens, and the browser's
    defaults serve."""
    page = "{0}/{1}".format(portal_url, PAGE)
    return {
        "name": "Field sampling",
        "short_name": "Sampling",
        "start_url": page,
        "scope": page,
        "display": "standalone",
        "icons": [{"src": "{0}/++resource++senaite.pfas/favicon-180.png".format(portal_url),
                   "sizes": "180x180", "type": "image/png"}],
    }


class SamplingPage(BrowserView):
    """GET @@pfas-sampling: the phone page. Opened on any other object it
    sends the browser to the portal's, the one path the service worker's
    scope covers."""

    template = ViewPageTemplateFile("templates/sampling.pt")

    def portal_url(self):
        return _portal_url()

    def page_url(self):
        return "{0}/{1}".format(self.portal_url(), PAGE)

    def asset_version(self):
        from senaite.pfas.browser.asset_version import asset_version
        return asset_version()

    def __call__(self):
        here = getattr(self.context, "absolute_url", lambda: "")()
        if here and here.rstrip("/") != self.portal_url().rstrip("/"):
            self.request.response.redirect(self.page_url())
            return u""
        self.request.response.setHeader("Cache-Control", "no-cache")
        return self.template()


class ServiceWorker(BrowserView):
    """GET @@pfas-sampling-sw: the service worker, scoped to the phone page."""

    def __call__(self):
        with io.open(os.path.join(STATIC, SW_FILE), encoding="utf-8") as fh:
            body = fh.read()
        response = self.request.response
        response.setHeader("Content-Type", "application/javascript; charset=utf-8")
        response.setHeader("Cache-Control", "no-cache")
        return body


class Manifest(BrowserView):
    """GET @@pfas-sampling-manifest: the web app manifest."""

    def __call__(self):
        response = self.request.response
        response.setHeader("Content-Type", "application/manifest+json; charset=utf-8")
        response.setHeader("Cache-Control", "no-cache")
        return json.dumps(manifest(_portal_url()), sort_keys=True)
