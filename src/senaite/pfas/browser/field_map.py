# -*- coding: utf-8 -*-
"""@@pfas-field-map: a project's points, sample locations and areas on a map.

The page is a shell: static/pfas-field-map.js draws the map and its editors
from the field JSON views (pfas-field-plan-json, pfas-field-point-json),
which decide who may read and write a project's plan and points; this view
reads no project.

The same view answers the regulator's point list (field_layer.py):

    GET  ?layer=search&q=<text>   the layer's points whose name holds the text
    GET  ?layer=status            when it was last fetched; for a lab manager
                                  also the source settings and the last report
    POST {"action": "settings", "settings": {source_url, name_field, id_field}}
    POST {"action": "refresh"}    a lab manager only (field_sync.check_request, then the roles)

Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

import json
import logging
import sys
import threading
import time

from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

logger = logging.getLogger("senaite.pfas.field_map")

BAD_JSON = u"The request could not be read."
BASEMAP_ADMIN = u"The basemaps are set by a site administrator."
MANAGER_ONLY = u"The regulator's point list and the basemaps are set by a lab manager."
SOURCE_ADMIN = u"The address of the regulator's list is set by a site administrator."
EXPIRED = u"This page has expired. Reload it and try again."


_SLOT_STATE = {"slots": None}
THREADS_DEFAULT = 4          # what Zope runs when it cannot be asked


def threads_from_ini(text):
    """The `threads` of the [server:main] section of a WSGI ini (the one the
    instance is started with: waitress or its Zope wrapper), or 0."""
    from six.moves import configparser
    from six import StringIO
    parser = configparser.RawConfigParser()
    try:
        parser.readfp(StringIO(text)) if hasattr(parser, "readfp") else parser.read_file(StringIO(text))
    except Exception:                                        # noqa: BLE001
        return 0
    for section in ("server:main",) + tuple(x for x in parser.sections() if x.startswith("server:")):
        if parser.has_section(section) and parser.has_option(section, "threads"):
            try:
                n = int(parser.get(section, "threads").strip())
            except ValueError:
                continue
            if n >= 1:
                return n
    return 0


def _ini_paths(config=None, argv=None):
    """Where the instance's WSGI ini can be: named on the command line that
    started it, else in its own etc folder."""
    import os
    out = [a for a in (argv if argv is not None else sys.argv) if str(a).endswith(".ini")]
    home = getattr(config, "instancehome", None) or os.environ.get("INSTANCE_HOME")
    if home:
        out.append(os.path.join(home, "etc", "wsgi.ini"))
    return out


def zope_threads():
    """How many threads this Zope serves requests on: its own setting under
    ZServer, else the `threads` of the WSGI ini it was started with, else the
    PFAS_ZOPE_THREADS environment value, else THREADS_DEFAULT."""
    import os
    config = None
    try:
        from App.config import getConfiguration
        config = getConfiguration()
        n = int(getattr(config, "zserver_threads", 0) or 0)
    except Exception:                                        # noqa: BLE001
        n = 0
    if n < 1:
        for path in _ini_paths(config):
            try:
                with open(path) as fh:
                    n = threads_from_ini(fh.read())
            except (IOError, OSError):
                continue
            if n >= 1:
                break
    if n < 1:
        try:
            n = int(os.environ.get("PFAS_ZOPE_THREADS") or 0)
        except ValueError:
            # n is still below 1 here, so the default is used; say why
            logger.warning("PFAS_ZOPE_THREADS is not a whole number; "
                           "using %d threads", THREADS_DEFAULT)
    return n if n >= 1 else THREADS_DEFAULT


def slots_for(threads):
    """Google fetches that may run at once: all the threads but one, so the
    rest of the LIMS is never left without a thread by slow tiles."""
    return max(1, int(threads) - 1)


def tile_slots():
    """The semaphore of fetches under way, sized once from Zope's thread count."""
    if _SLOT_STATE["slots"] is None:
        _SLOT_STATE["slots"] = threading.BoundedSemaphore(slots_for(zope_threads()))
    return _SLOT_STATE["slots"]
_SEEN = {}                                    # user -> times of their recent tile requests
_CLOCK = time.time


def rate_ok(user, now=None):
    """True when `user` may ask for another tile now: at most
    TILES_PER_MINUTE in the last minute. The list is kept in this process,
    and a user who stops asking is forgotten."""
    from senaite.pfas import field_basemaps
    now = _CLOCK() if now is None else now
    recent = [t for t in _SEEN.get(user, ()) if now - t < 60]
    if len(recent) >= field_basemaps.TILES_PER_MINUTE:
        _SEEN[user] = recent
        return False
    recent.append(now)
    _SEEN[user] = recent
    if len(_SEEN) > 5000:
        for u in [u for u, ts in _SEEN.items() if not ts or now - ts[-1] >= 60]:
            _SEEN.pop(u, None)
    return True


_SESSION = {}      # the Google tile address kept until shortly before it expires
SESSION_MARGIN_S = 300
GOOGLE_TIMEOUT_S = 10


def google_session(key):
    """The Map Tiles API session token for the lab's key, made by the server
    and kept here until shortly before Google ends it; "" when it cannot be
    made. The token never leaves the server."""
    import time
    from six.moves.urllib import request as ur
    from senaite.pfas import field_basemaps
    kept = _SESSION.get(key)
    if kept and kept["until"] > time.time():
        return kept["session"]
    url, body = field_basemaps.google_session_request(key)
    req = ur.Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    try:
        resp = ur.urlopen(req, timeout=GOOGLE_TIMEOUT_S)
        doc = json.loads(resp.read(65536).decode("utf-8"))
    except Exception:                                        # noqa: BLE001
        logger.warning("Google tile session was not made")
        return u""
    session, expiry = field_basemaps.read_session(doc)
    if not session:
        return u""
    ttl = max(60, (expiry - int(time.time())) if expiry > 1000000000 else 3600)
    _SESSION[key] = {"session": session, "until": time.time() + max(60, ttl - SESSION_MARGIN_S)}
    return session


def google_tile(key, z, x, y):
    """(bytes, content type) of one Google tile fetched for the server's own
    user, or (None, ""): only Google's tile host, a fixed path, integers for
    the tile, an image type and a bounded size; a refused or failed answer
    ends the request, and an expired session is made again once."""
    from six.moves.urllib import request as ur
    from senaite.pfas import field_basemaps
    for attempt in (1, 2):
        session = google_session(key)
        if not session:
            return None, u""
        req = ur.Request(field_basemaps.google_tile_url(session, key, z, x, y), headers={"Accept": "image/*"})
        try:
            resp = ur.urlopen(req, timeout=GOOGLE_TIMEOUT_S)
            data = resp.read(field_basemaps.TILE_BYTES_MAX + 1)
            ctype = resp.headers.get("Content-Type") or u""
            status = getattr(resp, "status", None) or resp.getcode()
        except Exception as exc:                             # noqa: BLE001
            if attempt == 1 and getattr(exc, "code", None) in (401, 403):
                # only a refused session (or key) ends the shared session; a refused tile (a 400) does not,
                # or a run of bad tiles would make a new session each time
                _SESSION.pop(key, None)
                continue
            logger.warning("A Google tile was not fetched")
            return None, u""
        if not field_basemaps.tile_answer_ok(status, ctype, len(data)):
            return None, u""
        return data, ctype.split(u";")[0].strip()
    return None, u""


class FieldMapView(BrowserView):
    """GET @@pfas-field-map?project=<uid>; the layer's search, status and,
    for a lab manager, its settings and refresh."""

    template = ViewPageTemplateFile("templates/field_map.pt")

    def __call__(self):
        method = (self.request.get("REQUEST_METHOD") or "GET").upper()
        if method == "POST":
            return self._post()
        layer = self.request.form.get("layer")
        if layer == "search":
            from senaite.pfas import field_layer
            q = self.request.form.get("q") or u""
            if isinstance(q, bytes):
                q = q.decode("utf-8", "replace")
            return self._answer({"ok": True, "results": field_layer.search(q)})
        if layer == "status":
            return self._answer(self._status())
        if layer == "basemaps":
            return self._answer(self._basemaps())
        if layer == "tile":
            return self._tile()
        return self.template()

    # ── the page ──────────────────────────────────────────────────────────

    def _portal(self):
        from Products.CMFCore.utils import getToolByName
        return getToolByName(self.context, "portal_url").getPortalObject()

    def portal_url(self):
        return self._portal().absolute_url()

    def project(self):
        return (self.request.form.get("project") or u"").strip()

    def field_plan_url(self):
        return u"{0}/@@pfas-client-project?project={1}&tab=field".format(self.portal_url(), self.project())

    def asset_version(self):
        from senaite.pfas.browser.asset_version import asset_version
        return asset_version()

    # ── the layer ─────────────────────────────────────────────────────────

    def _answer(self, body, status=200):
        response = self.request.response
        response.setStatus(status)
        response.setHeader("Content-Type", "application/json; charset=utf-8")
        response.setHeader("Cache-Control", "no-store")
        return json.dumps(body)

    def _manager(self):
        from senaite.pfas.browser import perms
        return perms.require_manager(self._portal())

    def _site_admin(self):
        """The address the server fetches the regulator's list from lets its
        holder make the server send requests: a site administrator sets it,
        a lab manager only fetches the list that is set."""
        from senaite.pfas.browser import perms
        return perms.require_site_admin(self._portal())

    def _status(self):
        from senaite.pfas import field_layer
        st = field_layer.status()
        out = {"ok": True, "may_manage": bool(self._manager()), "may_set_source": bool(self._site_admin()),
               "fetched_at": st["fetched_at"], "count": st["count"]}
        if out["may_manage"]:
            out.update(fetched_by=st["fetched_by"], report=st["report"],
                       skipped=st["skipped"], repeated=st["repeated"])
            if out["may_set_source"]:
                out["settings"] = st["settings"]
        return out

    # ── the basemaps ──────────────────────────────────────────────────────

    def _basemap_settings(self):
        from senaite.pfas import annotation_store, field_basemaps
        from senaite.pfas import field_contract as fc
        return field_basemaps.settings_from(annotation_store.read_json(self._portal(), fc.BASEMAPS_KEY, None))

    def _basemaps(self):
        """What a map page draws from: the entries, the default, and for a
        site administrator the settings to edit. The Google key is never in
        it."""
        from senaite.pfas import field_basemaps
        s = self._basemap_settings()
        out = {"ok": True, "options": field_basemaps.choices(s), "default": field_basemaps.default_id(s)}
        if self._site_admin():
            out["admin"] = field_basemaps.admin_view(s)
        return out

    def _user_id(self):
        from bika.lims import api
        try:
            return api.get_current_user().getId() or u""
        except Exception:                                    # noqa: BLE001
            return u""

    def _viewer_role(self):
        """"staff" (a laboratory role), "qapp" (a client's QAPP manager),
        "field" (a client's field staff) or None: nobody else, an anonymous
        visitor included, is given Google's tiles."""
        from bika.lims import api
        from senaite.pfas import field_contract as fc
        from senaite.pfas.browser import perms
        if perms.is_staff(self._portal()):
            return "staff"
        try:
            contact = api.get_user_contact(api.get_current_user(), ["Contact"])
        except Exception:                                    # noqa: BLE001
            contact = None
        if contact is None:
            return None
        roles = fc.read_roles(contact)
        return "qapp" if roles["qapp_manager"] else ("field" if roles["field_staff"] else None)

    def _tile(self):
        """One Google tile, fetched by the server with the lab's key: the
        browser sees only this address. Staff and QAPP managers may ask for
        it, field staff only while the lab allows an online basemap on the
        phone. Tiles are never cached for long, or offline."""
        from senaite.pfas import field_basemaps
        s = self._basemap_settings()
        role = self._viewer_role()
        if role is None or (role == "field" and not s["phone_online"]):
            return self._tile_refusal(403)
        if field_basemaps.GOOGLE not in [e["id"] for e in field_basemaps.all_entries(s)]:
            return self._tile_refusal(404)
        form = self.request.form
        google = [e for e in field_basemaps.all_entries(s) if e["id"] == field_basemaps.GOOGLE][0]
        grid = field_basemaps.tile_params(form.get("z"), form.get("x"), form.get("y"), google["max_zoom"])
        if grid is None:
            return self._tile_refusal(400)
        if not rate_ok(self._user_id()):
            return self._tile_refusal(429)
        slots = tile_slots()
        if not slots.acquire(False):
            return self._tile_refusal(429)
        try:
            data, ctype = google_tile(s["google_key"], *grid)
        finally:
            slots.release()
        if data is None:
            return self._tile_refusal(502)
        r = self.request.response
        r.setStatus(200)
        r.setHeader("Content-Type", ctype)
        r.setHeader("Cache-Control", "private, max-age=300")
        r.setHeader("X-Content-Type-Options", "nosniff")
        return data

    def _tile_refusal(self, status):
        r = self.request.response
        r.setStatus(status)
        r.setHeader("Content-Type", "text/plain; charset=utf-8")
        r.setHeader("Cache-Control", "no-store")
        return u"No tile."

    def _save_basemaps(self, posted):
        """(answer, status): the site administrator's change of basemaps."""
        from zope.annotation.interfaces import IAnnotations
        from senaite.pfas import annotation_store, config_history, field_basemaps
        from senaite.pfas import field_contract as fc
        portal = self._portal()
        old = annotation_store.read_json(portal, fc.BASEMAPS_KEY, None)
        new, problems = field_basemaps.save_problems(posted, old)
        if problems:
            return {"ok": False, "problems": problems}, 200
        # the history shows the stored settings before and after, with no key in it
        config_history.track(None, "field_basemaps", "portal",
                             lambda: field_basemaps.history_view(annotation_store.read_json(portal, fc.BASEMAPS_KEY, None)),
                             label=u"Field map basemaps")
        IAnnotations(portal)[fc.BASEMAPS_KEY] = json.dumps(new)
        _SESSION.clear()
        return dict(self._basemaps(), ok=True), 200

    def token(self):
        """The page's CSRF token, which its script sends with a POST."""
        from plone.protect.authenticator import createToken
        return createToken()

    def _token_ok(self):
        from plone.protect import CheckAuthenticator
        from zExceptions import Forbidden
        try:
            CheckAuthenticator(self.request)
        except Forbidden:
            return False
        return True

    def _post(self):
        from senaite.pfas import config_history, field_layer
        from senaite.pfas import field_contract as fc
        from senaite.pfas.browser import perms
        portal = self._portal()
        from senaite.pfas import field_sync
        # the one gate every field POST passes (method, JSON, header, Origin, same site), then the roles
        ok, status, message = field_sync.check_request(self.request)
        if not ok:
            return self._answer({"ok": False, "message": message}, status)
        if not perms.require_manager(portal):
            return self._answer({"ok": False, "message": MANAGER_ONLY}, 403)
        if not perms.may_write(portal):
            return self._answer({"ok": False, "message": u"This account is read-only."}, 403)
        try:
            body = field_sync.read_body(self.request, fc.BODY_MAX_PLAN)
        except field_sync.BodyTooLarge:
            return self._answer({"ok": False, "message": u"This request is too large."}, 413)
        except (ValueError, TypeError, UnicodeDecodeError, AttributeError):
            body = None
        if not isinstance(body, dict):
            return self._answer({"ok": False, "message": BAD_JSON}, 400)
        # the page's own token, as the house forms carry it
        if not self._token_ok():
            return self._answer({"ok": False, "message": EXPIRED}, 403)
        by, at = perms.signed_in_name(self.context), config_history.now()[:16]
        action = body.get("action")
        if action == "basemaps":
            if not self._site_admin():
                return self._answer({"ok": False, "message": BASEMAP_ADMIN}, 403)
            answer, status = self._save_basemaps(body.get("basemaps"))
            return self._answer(answer, status)
        if action == "settings" and not self._site_admin():
            return self._answer({"ok": False, "message": SOURCE_ADMIN}, 403)
        if action == "settings":
            con = field_layer.connect()
            try:
                problems = field_layer.save_settings(con, body.get("settings"), by, at)
            finally:
                con.close()
            if problems:
                return self._answer({"ok": False, "problems": problems})
            return self._answer(dict(self._status(), ok=True))
        if action == "refresh":
            report, problem = field_layer.refresh(portal, by, at)
            if problem:
                return self._answer({"ok": False, "message": problem})
            return self._answer(dict(self._status(), ok=True))
        return self._answer({"ok": False, "message": BAD_JSON}, 400)
