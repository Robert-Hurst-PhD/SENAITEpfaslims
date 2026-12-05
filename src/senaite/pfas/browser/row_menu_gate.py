# -*- coding: utf-8 -*-
"""The row-menu gate, with no Zope import of its own: who the menu is
written for (a reader, perms.reads_only, is offered only what reads) and
whether each href's page opens for them (page_access.may_open_url, asked
once per address). @@pfas-row-menu (browser/row_menu) is this gate as a
view for templates; a page that writes its menus in Python asks for_view.
Python 2.7 compatible.
"""
from __future__ import absolute_import

from senaite.pfas import row_menu


def _portal():
    from bika.lims import api
    return api.get_portal()


class Gate(object):

    def __init__(self, context):
        self.context = context
        self._opens = {}

    def reader(self):
        """A reader (perms.reads_only) is offered the actions that read."""
        if not hasattr(self, "_reader"):
            from senaite.pfas.browser.perms import reads_only
            self._reader = reads_only(self.context)
        return self._reader

    def opens(self, href):
        """Whether the viewer may open the page `href` points at."""
        if href not in self._opens:
            from senaite.pfas.browser.page_access import may_open_url
            self._opens[href] = may_open_url(_portal(), href)
        return self._opens[href]

    def actions(self, *items):
        if self.reader():
            return row_menu.reader_actions(*items, opens=self.opens)
        return row_menu.actions(*items, opens=self.opens)


def for_view(view):
    """The gate for a page that writes its menus in Python: the same reader
    filter and href gate as @@pfas-row-menu, one per page."""
    gate = getattr(view, "_pfas_row_menu", None)
    if gate is None:
        gate = view._pfas_row_menu = Gate(getattr(view, "context", None))
    return gate
