# -*- coding: utf-8 -*-
"""@@pfas-guest-home: the guest's Home. Three figures counted across the lab
from the sample catalogue, and two buttons: the sample tracker, and Submit
a new sample (guest_home.submit_url). It reads and writes nothing else.
Python 2.7."""
from __future__ import absolute_import, unicode_literals

import logging

from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

from senaite.pfas import guest_home
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.view_helpers import ViewHelpers

logger = logging.getLogger("senaite.pfas.browser.guest_home")


class PFASGuestHomeView(ViewHelpers, BrowserView):

    template = ViewPageTemplateFile("templates/guest_home.pt")

    def __call__(self):
        flatten_form(self.request)
        return self.template()

    def _state_counts(self):
        """{review_state: count} of every sample (partitions inside their
        sample), whoever may open it: the figures are the lab's."""
        from bika.lims import api
        counts = {}
        try:
            cat = api.get_tool("senaite_catalog_sample")
            for brain in cat.unrestrictedSearchResults(portal_type="AnalysisRequest", isRootAncestor=True):
                state = brain.review_state
                counts[state] = counts.get(state, 0) + 1
        except Exception:                                   # noqa: BLE001
            logger.warning("guest home: samples not counted", exc_info=True)
        return counts

    def figures(self):
        return guest_home.figures(self._state_counts())

    def tracker_url(self):
        return u"%s/@@pfas-track" % self.portal_url()

    def _records_newest_first(self):
        """The CoC records, newest first, each read only when asked for."""
        from senaite.pfas import coc_records
        portal = self._portal()
        for number in reversed(coc_records.numbers(portal)):
            yield coc_records.load(portal, number)

    def submit_url(self):
        try:
            return guest_home.submit_url(self.portal_url(), self._records_newest_first())
        except Exception:                                   # noqa: BLE001
            logger.warning("guest home: CoCs not read", exc_info=True)
            return guest_home.submit_url(self.portal_url(), ())
