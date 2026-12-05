# -*- coding: utf-8 -*-
"""@@pfas-row-menu: the one way a template writes a table row's menu
(senaite.pfas.row_menu.actions). It grants nothing: the pages the actions
lead to keep their own permissions. A reader (perms.reads_only) is offered
only the actions that read (row_menu.reader_actions), and nobody is offered
a link to a page they may not open (page_access.may_open_url, asked once
per address).
Python 2.7 compatible.
"""
from __future__ import absolute_import

from Products.Five.browser import BrowserView

from senaite.pfas import row_menu


class PFASRowMenu(BrowserView):
    """row_menu_gate.Gate as a view, for templates."""

    def _gate(self):
        if "_gate_" not in self.__dict__:
            from senaite.pfas.browser.row_menu_gate import Gate
            self.__dict__["_gate_"] = Gate(self.context)
        return self.__dict__["_gate_"]

    def reader(self):
        """A reader (perms.reads_only) is offered the actions that read."""
        return self._gate().reader()

    def opens(self, href):
        """Whether the viewer may open the page `href` points at."""
        return self._gate().opens(href)

    def actions(self, *items):
        return self._gate().actions(*items)

    def action(self, label, kind, target, options=None):
        return row_menu.action(label, kind, target, options)
