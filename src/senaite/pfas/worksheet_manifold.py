# -*- coding: utf-8 -*-
"""The SPE manifold a worksheet is built for: one fact on the worksheet.

    stored(ws)        -> the manifold's serial, u"" when none is stored
    store(ws, serial) -> keep it (a blank serial clears it)

Only the worksheet's samples page writes it. A read never writes.
Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

KEY = "senaite.pfas.worksheet_manifold"


def stored(ws):
    from zope.annotation.interfaces import IAnnotations
    return (u"%s" % (IAnnotations(ws).get(KEY) or u"")).strip()


def store(ws, serial):
    from zope.annotation.interfaces import IAnnotations
    serial = (u"%s" % (serial or u"")).strip()
    ann = IAnnotations(ws)
    if serial:
        ann[KEY] = serial
    elif KEY in ann:
        del ann[KEY]
