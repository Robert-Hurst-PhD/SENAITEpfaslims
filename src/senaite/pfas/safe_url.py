# -*- coding: utf-8 -*-
"""Where a page may send a person back to: a page of this site only, never
an address a form or a referrer names elsewhere (an open redirect).

Pure, Python 2.7 and 3."""
from __future__ import absolute_import, unicode_literals

try:
    _TEXT = unicode                                     # noqa: F821  (Python 2)
except NameError:                                       # pragma: no cover
    _TEXT = str


def _u(value):
    if value is None:
        return u""
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return value if isinstance(value, _TEXT) else u"%s" % (value,)


def safe_return(url, portal_url):
    """`url` when it is a page of this site, else the site's own address."""
    url, portal_url = _u(url).strip(), _u(portal_url).rstrip("/")
    if url == portal_url or url.startswith(portal_url + "/"):
        return url
    return portal_url
