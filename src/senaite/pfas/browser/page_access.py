# -*- coding: utf-8 -*-
"""Whether the signed-in user may open a page of the site, asked before a
link to it is drawn (the Help page's links, its tab strip). Python 2.7.

The answer is the one the page itself gives, never a list kept here:
    1. the wall (perms.page_refusal: clients, the manager's pages, the pages
       an inspector-only account is refused);
    2. Zope's own permission on the page or the object, as traversal checks
       it (a view registered with a narrower permission, a folder a client
       cannot open);
    3. the view's own gate, when it has one: a view whose page refuses some
       signed-in users on GET says so in may_open(), which its __call__ asks
       too.
A page that does not exist where the path points cannot be opened either.
A path that writes (perms.writing_step: an edit form, a workflow action)
is closed to a reader, as the wall refuses it; anyone else opens an edit
form only where they may change the object (Modify portal content), and a
create page (createObject?type_name=, ++add++<type>) only where the type
may be added to its folder (the type's own add permission).
"""
from __future__ import absolute_import, unicode_literals


def split(path):
    """(the path's steps without its query or fragment, the view name it
    ends in or None)."""
    steps = [s for s in (path or u"").split("#", 1)[0].split("?", 1)[0].split("/") if s]
    last = steps[-1] if steps else u""
    return steps, (last[2:] if last.startswith("@@") else None)


# core's edit forms: drawn only for someone who may change the object
EDIT_PAGES = frozenset(("base_edit", "edit"))
CREATE_PAGE = "createObject"
ADD_VIEW = "++add++"


def _created_type(step, query):
    """The type a create page makes (createObject?type_name=X, ++add++X),
    "" for a create page that names none, None for any other step."""
    if step.startswith(ADD_VIEW):
        return step[len(ADD_VIEW):]
    if step == CREATE_PAGE:
        from six.moves.urllib.parse import parse_qs
        return (parse_qs(query or "").get("type_name") or [""])[0]
    return None


def _may_create(portal, steps, type_name):
    """True when the current user may add `type_name` in the folder the
    create page sits in: the type's construction check (its add permission
    there), or Add portal content when no type is named."""
    folder = portal.restrictedTraverse(str("/".join(steps[:-1]))) if len(steps) > 1 else portal
    if not type_name:
        from AccessControl import getSecurityManager
        return bool(getSecurityManager().checkPermission("Add portal content", folder))
    fti = portal.portal_types.getTypeInfo(str(type_name))
    return bool(fti is not None and fti.isConstructionAllowed(folder))


def site_path(portal_url, url):
    """`url` as a path from the site root (for may_open), or None when it
    does not point into the site: another host, a bare fragment, or a
    relative address. The same scheme and host and a path under the site's
    own path are the site."""
    from six.moves.urllib.parse import urlsplit
    if not url:
        return None
    u, base = urlsplit(url), urlsplit(portal_url or u"")
    if (u.scheme or u.netloc) and (u.scheme, u.netloc) != (base.scheme, base.netloc):
        return None
    if not u.path.startswith("/"):
        return None
    prefix = base.path.rstrip("/")
    if u.path != prefix and not u.path.startswith(prefix + "/"):
        return None
    rest = u.path[len(prefix):].lstrip("/")
    return rest + (u"?" + u.query if u.query else u"")


def may_open_url(portal, url):
    """may_open for an address as a page draws it: True for one outside the
    site (site_path is None), else the site's own answer."""
    try:
        path = site_path(portal.absolute_url(), url)
    except Exception:                                       # noqa: BLE001
        return False
    return True if path is None else may_open(portal, path)


try:
    from ZODB.POSException import ConflictError
except ImportError:                                         # the host's tests
    class ConflictError(Exception):
        """Stands in for ZODB's, which the publisher retries."""


def may_open(portal, path):
    """True when the current user may open `path` (relative to the site
    root) by GET. Anything that cannot be resolved is closed, and never
    raises, but for a ZODB conflict: that is re-raised, so the publisher
    retries the request rather than drawing a link closed."""
    try:
        return _may_open(portal, path)
    except ConflictError:
        raise
    except Exception:                                       # noqa: BLE001
        return False


def _may_open(portal, path):
    from senaite.pfas.browser import perms
    steps, name = split(path)
    if portal is None:
        return False
    if not steps:
        return True
    if name is not None and perms.page_refusal(name, portal, "GET"):
        return False
    if perms.writing_step(steps) is not None and perms.reads_only(portal):
        return False
    created = _created_type(steps[-1], (path or u"").split("#", 1)[0].partition("?")[2])
    if created is not None:
        return _may_create(portal, steps, created)
    if name is None and steps[-1] in EDIT_PAGES:
        # an edit form asks to change its object
        from AccessControl import getSecurityManager
        obj = portal.restrictedTraverse(str("/".join(steps[:-1]))) if len(steps) > 1 else portal
        return bool(getSecurityManager().checkPermission("Modify portal content", obj))
    # a native str: Zope reads a unicode path as a sequence of steps
    target = portal.restrictedTraverse(str("/".join(steps)))
    if name is None:
        # an object: the page it shows by default asks View on it
        from AccessControl import getSecurityManager
        return bool(getSecurityManager().checkPermission("View", target))
    gate = getattr(target, "may_open", None)
    if gate is None:
        return True
    return bool(gate())
