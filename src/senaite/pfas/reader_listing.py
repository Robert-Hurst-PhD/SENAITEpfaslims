# -*- coding: utf-8 -*-
"""Every senaite.app.listing list, core's and the add-on's, drawn for a
reader (browser.perms.reads_only: the inspector's role, a shared guest
account) without its select column and workflow buttons: no row can be
ticked, so no transition, Copy to new or other action is offered, and a
sample's row opens it read only (@@pfas-sample-read). Reading the rows,
searching, the review-state buttons and Export stay. This is presentation:
the wall refuses a reader's listing write by every method and path, and the
guest accounts' transitions are refused by guest_guard.

    ReaderListingAdapter   senaite.app.listing subscriber on every ListingView

Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals


def lock_for_reader(listing):
    """Turn off what changes something on `listing`: ticking rows, the
    workflow buttons and editable cells."""
    listing.show_select_column = False
    listing.show_select_all_checkbox = False
    listing.show_workflow_action_buttons = False
    listing.allow_edit = False
    return listing


class ReaderListingAdapter(object):
    """senaite.app.listing subscriber: a reader's lists change nothing."""

    # after the other adapters, which may add a column or a button
    priority_order = 99999

    def __init__(self, listing, context):
        self.listing, self.context = listing, context

    def _reader(self):
        if not hasattr(self, "_is_reader"):
            from senaite.pfas.browser.perms import reads_only
            self._is_reader = reads_only(self.context)
        return self._is_reader

    def before_render(self):
        if self._reader():
            lock_for_reader(self.listing)

    def folder_item(self, obj, item, index):
        """A reader's sample row opens the sample read only (sample_read)."""
        if self._reader() and getattr(obj, "portal_type", None) == "AnalysisRequest":
            try:
                url = obj.getURL() if hasattr(obj, "getURL") else obj.absolute_url()
            except Exception:                               # noqa: BLE001
                url = None
            reader_row(item, url)
        return item


# a sample read only (browser/sample_read.py)
READ_VIEW = "pfas-sample-read"


def read_url(sample_url):
    """The read-only page of the sample at `sample_url`."""
    return u"%s/@@%s" % (sample_url, READ_VIEW)


def _like(text, other):
    """`text` as the same kind of string as `other`: a listing's drawn links
    are byte strings (UTF-8) under Python 2, and mixing the two decodes them
    as ASCII."""
    if isinstance(other, bytes) and not isinstance(text, bytes):
        return text.encode("utf-8")
    if not isinstance(other, bytes) and isinstance(text, bytes):
        return text.decode("utf-8")
    return text


def reader_row(item, url=None):
    """Point a sample row's links at its read-only page: its url keys, and
    each link its columns draw to the sample (item["replace"], the Sample
    ID's link among them)."""
    for key in ("getURL", "url"):
        value = item.get(key)
        if value and "@@" + READ_VIEW not in value:
            url = url or value.rstrip("/")
            item[key] = read_url(value.rstrip("/"))
    if not url:
        return item
    url = url.rstrip("/")
    target = read_url(url)
    for key, html in list((item.get("replace") or {}).items()):
        if not isinstance(html, (type(u""), bytes, str)) or _like(target, html) in html:
            continue
        for quote in ('"', "'"):
            # the link as drawn: the address alone, with a slash, or with a
            # query (the form token core adds)
            for tail, kept in ((quote, quote), (u"/" + quote, quote), (u"?", u"?")):
                html = html.replace(_like(u"href=%s%s%s" % (quote, url, tail), html),
                                    _like(u"href=%s%s%s" % (quote, target, kept), html))
        item["replace"][key] = html
    return item
