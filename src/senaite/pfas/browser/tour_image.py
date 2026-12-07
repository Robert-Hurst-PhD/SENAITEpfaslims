# -*- coding: utf-8 -*-
"""@@pfas-tour-image?step=<key>: a step's picture for the client tour.

Only a key the tour's step file names is read, and only as
<capture folder>/<key>.png (client_tour.image_path): no other value of the
request reaches the disk. Anything else, or a picture not taken yet, is a
404. The same people as the tour may fetch it (client_tour.visible_to), so
a client cannot fetch a picture of a staff page by its address.

Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

from AccessControl import getSecurityManager
from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView

from senaite.pfas import client_tour


class PFASTourImageView(BrowserView):

    def may_open(self):
        portal = getToolByName(self.context, "portal_url").getPortalObject()
        try:
            roles = list(getSecurityManager().getUser().getRolesInContext(portal))
        except Exception:                                   # noqa: BLE001
            roles = []
        return client_tour.visible_to(roles)

    def __call__(self):
        if not self.may_open():
            from zExceptions import Unauthorized
            raise Unauthorized("The tour is for laboratory staff.")
        return client_tour.image_answer(self.request.response, self.request.form.get("step"))
