# -*- coding: utf-8 -*-
"""@@pfas-sample-read: a sample, read only, for a reader (perms.reads_only:
a shared guest account, the inspector's role alone).

Core's sample page (base_view) asks for "Manage Analysis Requests", which
the inspector's role does not hold and which also gates its header form,
remarks and attachments: it is not granted. A reader opens this page
instead (zope2.View): the header as text, the analyses and results locked,
and links to the sample's CoC, worksheets, batch and certificates. Core's
base_view, analyses and published_results send a reader here
(PFASSampleBaseView and the two beside it, registered on the PFAS layer),
and a reader's sample lists open it (reader_listing).

A client account (guest_client) reads only its own client's samples, and
their results once a certificate is issued, as on the Client Tracker.

Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

import logging

from bika.lims import api
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.view_helpers import ViewHelpers

logger = logging.getLogger("senaite.pfas.sample_read")

from senaite.pfas.reader_listing import READ_VIEW, read_url  # noqa: F401 (the one address)

# a client reads results once a certificate is issued (client_page)
RESULT_STATES_FOR_CLIENTS = ("published", "invalid", "to_be_verified", "verified")


def _text(value):
    if value is None:
        return u""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return u"%s" % (value,)


class PFASSampleReadView(ViewHelpers, BrowserView):
    template = ViewPageTemplateFile("templates/sample_read.pt")
    read_only = True

    def __call__(self):
        flatten_form(self.request)
        from senaite.pfas.browser.perms import is_staff, refuse
        if not is_staff(api.get_portal()) and not self._own():
            return refuse(self.request, u"This sample belongs to another client.")
        if (self.request.get("REQUEST_METHOD") or "GET").upper() not in ("GET", "HEAD"):
            return refuse(self.request, u"This page is read only.")
        return self.template()

    # ── who ───────────────────────────────────────────────────────────────

    def is_staff(self):
        from senaite.pfas.browser.perms import is_staff
        return is_staff(api.get_portal())

    def _own(self):
        try:
            mine = api.get_current_client()
            theirs = self.context.getClient()
        except Exception:                                   # noqa: BLE001
            return False
        return mine is not None and theirs is not None and api.get_uid(mine) == api.get_uid(theirs)

    # ── the header ────────────────────────────────────────────────────────

    def _field(self, name):
        try:
            return self.context.getField(name).get(self.context)
        except Exception:                                   # noqa: BLE001
            return None

    def _date(self, name):
        value = self._field(name)
        if not value:
            return u""
        try:
            return self.lab_at(value, _text(value)[:16])
        except Exception:                                   # noqa: BLE001
            return _text(value)[:16]

    def state(self):
        state = api.get_review_status(self.context)
        try:
            title = api.get_tool("portal_workflow").getTitleForStateOnType(state, self.context.portal_type)
        except Exception:                                   # noqa: BLE001
            title = None
        return _text(title or state)

    def header(self):
        """[(label, text)]: the sample's header, every value as text."""
        ctx = self.context
        sample_type = self._field("SampleType")
        contact = self._field("Contact")
        client = ctx.getClient() if hasattr(ctx, "getClient") else None
        rows = [(u"Sample ID", ctx.getId()),
                (u"Client sample ID", _text(self._field("ClientSampleID"))),
                (u"Client", api.get_title(client) if client is not None else u""),
                (u"Contact", contact.getFullname() if contact is not None else u""),
                (u"Matrix", api.get_title(sample_type) if sample_type is not None else u""),
                (u"Sampled", self._date("DateSampled")),
                (u"Received", self._date("DateReceived")),
                (u"State", self.state()),
                (u"Client reference", _text(self._field("ClientReference"))),
                (u"Priority", _text(self._field("Priority")))]
        return [(label, value) for label, value in rows if value]

    # ── the links ─────────────────────────────────────────────────────────

    def coc_url(self):
        number = _text(self._field("CoCNumber"))
        if not number:
            return None
        return {"label": number, "url": u"%s/@@pfas-coc?coc=%s" % (self.portal_url(), number)}

    def batch(self):
        batch = self._field("Batch")
        if batch is None:
            return None
        return {"label": api.get_id(batch), "url": api.get_url(batch)}

    def worksheets(self):
        """The worksheets its analyses sit on, each once: staff only (a
        client does not open worksheets)."""
        if not self.is_staff():
            return []
        seen, out = set(), []
        for an in self._analyses():
            try:
                ws = an.getWorksheet()
            except Exception:                                   # noqa: BLE001
                ws = None
            if ws is None or api.get_uid(ws) in seen:
                continue
            seen.add(api.get_uid(ws))
            out.append({"label": api.get_id(ws), "url": api.get_url(ws)})
        return out

    def certificates(self):
        """[{"certificate", "issued_at", "pdf_url"}]: each issue of the
        sample's certificate, newest first, a PDF where the user's own search
        of the report catalogue finds it (client_page.certificate_rows). A
        client opens it through core's download, which its role passes;
        staff, the read-only inspector among them, through
        @@pfas-certificate-pdf (perms.CERTIFICATE_READ_ROLES), as the
        certificate register does: core's download asks Manage Analysis
        Requests, which the inspector's role is not granted."""
        from senaite.pfas.browser.client_page import (REPORT_CATALOG, certificate_rows, core_download,
                                                      report_uids)
        from senaite.pfas.browser.controlled_publications import get_publication_log
        try:
            samples = [(self.context.getId(), _text(self._field("ClientSampleID")),
                        get_publication_log(self.context))]
        except Exception:                                   # noqa: BLE001
            logger.warning("certificates of %s not read", self.context.getId(), exc_info=True)
            return []
        uids = report_uids(samples)
        urls = {}
        if uids:
            urls = dict((api.get_uid(b), b.getURL())
                        for b in api.search({"portal_type": "ARReport", "UID": list(uids)}, REPORT_CATALOG))
        pdf_for = core_download
        if self.is_staff():
            base = api.get_portal().absolute_url()
            pdf_for = lambda uid, url: u"%s/@@pfas-certificate-pdf?report=%s" % (base, uid)  # noqa: E731
        return certificate_rows(samples, urls, pdf_for)

    # ── the analyses ──────────────────────────────────────────────────────

    def _analyses(self):
        if not hasattr(self, "_ans"):
            try:
                self._ans = list(self.context.getAnalyses(full_objects=True))
            except Exception:                                   # noqa: BLE001
                logger.warning("analyses of %s not read", self.context.getId(), exc_info=True)
                self._ans = []
        return self._ans

    def results_shown(self):
        """Staff read every result with its state; a client once the
        certificate is issued."""
        return self.is_staff() or api.get_review_status(self.context) in RESULT_STATES_FOR_CLIENTS

    def analyses(self):
        """[{"title", "result", "unit", "state"}], by title."""
        show = self.results_shown()
        out = []
        for an in self._analyses():
            result = u""
            if show:
                try:
                    result = _text(an.getFormattedResult(html=False))
                except Exception:                                   # noqa: BLE001
                    result = _text(an.getResult())
            state = api.get_review_status(an)
            try:
                state = api.get_tool("portal_workflow").getTitleForStateOnType(state, an.portal_type) or state
            except Exception:                                   # noqa: BLE001
                pass
            out.append({"title": api.get_title(an), "result": result or u"—",
                        "unit": _text(an.getUnit()) if hasattr(an, "getUnit") else u"",
                        "state": _text(state)})
        return sorted(out, key=lambda r: r["title"].lower())


# ── core's sample pages send a reader here ───────────────────────────────

class ReaderSampleRedirect(object):
    """Mixin for core's sample views, registered on the PFAS layer with
    zope2.View so a reader reaches them: a reader is sent to the read-only
    page; anyone else needs core's own permission (core_permission), as
    core registered the view, and gets core's page."""

    core_permission = None

    def __call__(self):
        if getattr(self, "traverse_subpath", None):
            return self._core_call()
        from senaite.pfas.browser.perms import reads_only
        if reads_only(api.get_portal()):
            self.request.response.redirect(read_url(self.context.absolute_url()))
            return u""
        return self._core_call()

    def _core_call(self):
        from AccessControl import Unauthorized, getSecurityManager
        if not getSecurityManager().checkPermission(self.core_permission, self.context):
            raise Unauthorized("You may not open this sample page.")
        return super(ReaderSampleRedirect, self).__call__()


def _core_views():
    """Core's three sample views and their permissions, imported late."""
    from bika.lims.browser.analysisrequest import (AnalysisRequestAnalysesView, AnalysisRequestPublishedResults,
                                                   AnalysisRequestViewView)
    from senaite.core.permissions import AddAnalysis, ManageAnalysisRequests
    return AnalysisRequestViewView, AnalysisRequestAnalysesView, AnalysisRequestPublishedResults, \
        AddAnalysis, ManageAnalysisRequests


try:
    (_CoreView, _CoreAnalyses, _CorePublished, _ADD_ANALYSIS, _MANAGE_SAMPLES) = _core_views()
except ImportError:                                         # tests without SENAITE
    _CoreView = _CoreAnalyses = _CorePublished = BrowserView
    _ADD_ANALYSIS = _MANAGE_SAMPLES = "View"


class PFASSampleBaseView(ReaderSampleRedirect, _CoreView):
    """base_view (the sample's default view)."""
    core_permission = _MANAGE_SAMPLES


class PFASSampleAnalysesView(ReaderSampleRedirect, _CoreAnalyses):
    """analyses (Manage Analyses)."""
    core_permission = _ADD_ANALYSIS


class PFASSamplePublishedResultsView(ReaderSampleRedirect, _CorePublished):
    """published_results."""
    core_permission = _MANAGE_SAMPLES
