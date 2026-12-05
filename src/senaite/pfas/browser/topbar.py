# -*- coding: utf-8 -*-
"""The one top toolbar on every page.

PFAS pages draw it from pfas_macros.pt; core SENAITE pages draw it because
PFASToolbarManager replaces senaite.core's toolbar viewlet manager on the PFAS
layer (overrides.zcml) -- the same upgrade-safe override PFASSidebarManager
uses. Both fill ONE macro, templates/pfas_topbar.pt, so the bar cannot differ
between a core page and a PFAS page.

Upgrade note: PFASToolbarManager subclasses
senaite.core.browser.viewlets.toolbar.ToolbarViewletManager and keeps its
base_render() (core's content views, e.g. "Audit Log"). If core renames that,
the context zone on core pages goes empty; nothing else depends on it.
"""
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.core.browser.viewlets.toolbar import ToolbarViewletManager


class PFASTopbarView(BrowserView):
    """Holds the macro: context/@@pfas-topbar/macros/topbar."""

    index = ViewPageTemplateFile("templates/pfas_topbar.pt")

    @property
    def macros(self):
        return self.index.macros

    def __call__(self):
        return u""


class PFASToolbarManager(ToolbarViewletManager):
    custom_template = ViewPageTemplateFile("templates/core_topbar.pt")

    def context_views(self):
        """Core's content tabs (View, Manage portlets, Add): left out on a
        page that declares `hide_plone_toolbar`, as on every PFAS page."""
        if getattr(self.__parent__, "hide_plone_toolbar", False):
            return u""
        from senaite.pfas.browser.perms import is_staff, reads_only
        reader, staff = reads_only(self.context), is_staff(self.context)
        if staff and not reader:
            return self.base_render()
        html = self.base_render()
        if reader:
            html = reader_views(html)
        if not staff:
            # a client is offered no tab to a lab page it would be refused
            html = client_views(html)
        return html

    def page_title(self):
        """The object's title on its default view (a batch is "B-001", not
        its "Samples" listing); on any other view the view's own title (Audit
        Log, Edit) when it has one, else the object's."""
        state = self.context_state
        try:
            default_view = state.is_view_template()
        except Exception:
            default_view = False
        if default_view:
            return state.object_title() or u"LIMS"
        title = getattr(self.__parent__, "title", None)
        if callable(title):
            try:
                title = title()
            except Exception:
                title = None
        if not isinstance(title, basestring) or not title.strip():  # noqa: F821 (py2)
            title = self.context_state.object_title()
        return title or u"LIMS"


# a reader's tabs: what changes is left out -- Edit, the workflow (Cancel,
# Close...), the Actions and Add menus, and any link to a page that writes
READER_DROPPED_IDS = ("contentview-edit", "plone-contentmenu-workflow", "plone-contentmenu-actions",
                      "plone-contentmenu-factories", "plone-contentmenu-display")
READER_DROPPED_HREFS = ("content_status_modify", "base_edit", "createObject", "workflow_action",
                        "portal_factory", "++add++", "/edit?")


def _writes(li):
    href = u" ".join(a.get("href") or u"" for a in li.iter("a"))
    return ((li.get("id") or u"") in READER_DROPPED_IDS or any(h in href for h in READER_DROPPED_HREFS)
            or any((a.get("href") or u"").rstrip("/").endswith("/edit") for a in li.iter("a")))


def _staff_page(li):
    """True when the tab opens an add-on page a client is refused (one not
    in perms.CLIENT_VIEWS)."""
    import re
    from senaite.pfas.browser.perms import CLIENT_VIEWS
    for a in li.iter("a"):
        for name in re.findall(r"@@(pfas-[\w-]+)", a.get("href") or u""):
            if name not in CLIENT_VIEWS:
                return True
    return False


def _drop_tabs(html, drop):
    """Core's object tabs `html`, each <li> for which drop(li) is true
    removed."""
    if not html or not html.strip():
        return html
    try:
        from lxml import html as lhtml
        frags = lhtml.fragments_fromstring(html)
    except Exception:                                       # noqa: BLE001
        return u""
    out = []
    for frag in frags:
        if isinstance(frag, (type(u""), str)):
            out.append(frag)
            continue
        for li in list(frag.iter("li")):
            if drop(li):
                if li is frag:
                    frag = None
                    break
                if li.getparent() is not None:
                    li.getparent().remove(li)
        if frag is not None:
            out.append(lhtml.tostring(frag, encoding="unicode"))
    return u"".join(out)


def reader_views(html):
    """Core's object tabs `html` for a reader: each <li> whose id is in
    READER_DROPPED_IDS, or whose link names a page that writes, removed."""
    return _drop_tabs(html, _writes)


def client_views(html):
    """Core's object tabs `html` for a client: each tab to a lab page it
    would be refused (the batch's Extraction Guide) removed."""
    return _drop_tabs(html, _staff_page)
