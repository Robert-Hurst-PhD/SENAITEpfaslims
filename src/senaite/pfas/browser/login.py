# -*- coding: utf-8 -*-
"""The sign-in page: a lock screen with account tiles.

Overrides core's `login` view (senaite.core.browser.login, itself Plone's
LoginForm) on the PFAS layer: the form, its CSRF token, `came_from`, the
failure message and the redirect after sign-in are Plone's, unchanged; only
the page around them is ours.

At a registered lab terminal (badges.py: its secure cookie; not an IP
address -- Docker Desktop shows every visitor as one address) the page shows a tile for each account that signed in there
within badge_store.TILE_DAYS, newest first. A tile only fills in the user
name: the password is still asked for. Administrators never get a tile, and
anywhere else the page shows the plain form. Python 2.7.
"""
from __future__ import absolute_import, unicode_literals

import datetime
import logging
import time

from bika.lims import api
from Products.CMFPlone.utils import safe_unicode
from Products.statusmessages.interfaces import IStatusMessage
from senaite.core.browser.login.login import LoginForm as CoreLoginForm

from senaite.pfas import avatars
from senaite.pfas import badge_store as bs
from senaite.pfas.browser import badges

logger = logging.getLogger("senaite.pfas.login")


def _iso(seconds_ago=0):
    t = datetime.datetime.utcnow() - datetime.timedelta(seconds=seconds_ago)
    return t.replace(microsecond=0).isoformat()


def landing_wanted(came_from, portal_url):
    """False when `came_from` names no page of its own -- empty, the portal
    root, core's dashboard or a sign-in / sign-out / badge page -- so the
    role's landing should be used instead. Plone fills the form's hidden
    came_from from the Referer when the link carries none, so the badge page
    (whose ?idle=1 signs the person out again at a terminal) and the sign-in
    help would otherwise be where a password sign-in lands."""
    url = (came_from or u"").split("?")[0].split("#")[0].rstrip("/")
    if not url or url == portal_url.rstrip("/"):
        return False
    last = url.rsplit("/", 1)[-1]
    if last.startswith("@@"):
        last = last[2:]
    return last not in ("senaite-dashboard", "login", "login_form", "logged_out", "logout",
                        "require_login", "front-page", "senaite-frontpage", "login-help",
                        "pfas-badge-signin")


# where a sign-in whose password has expired goes first
CHANGE_EXPIRED = "@@forced-password-change"


def password_expired_now():
    """True when the person just signed in has a password past the expiry a
    manager set (esig.signing.password_expired); a store that cannot be
    read leaves the sign-in alone, as signing still refuses an expired
    password."""
    try:
        from senaite.pfas.esig import signing
        return signing.password_expired(signing.current_userid(None))
    except Exception:                                       # noqa: BLE001
        logger.warning("password expiry not checked at sign-in", exc_info=True)
        return False


def tile_accounts(terminal):
    """[{"userid", "name", "avatar"}] for the terminal's sign-in page, or []
    without a registered terminal. Deleted and administrator accounts are
    left out."""
    if not terminal:
        return []
    con = bs.connect()
    try:
        userids = bs.terminal_accounts(con, terminal["id"], _iso(bs.TILE_DAYS * 86400))
    finally:
        con.close()
    portal = api.get_portal()
    purl = portal.absolute_url()
    out = []
    for userid in userids:
        ok, _why = badges.may_have_badge(userid)        # no account / an administrator
        if not ok:
            continue
        user = api.get_user(userid)
        name = safe_unicode(user.getProperty("fullname") or u"") if user is not None else u""
        out.append({"userid": userid, "login": safe_unicode(user.getUserName()) if user else userid,
                    "name": name or userid, "avatar": avatars.url(purl, avatars.get(portal, userid))})
        if len(out) >= bs.TILE_MAX:
            break
    return out


def sign_in_logo(logo_raw, portal_url):
    """The <img src> of the laboratory's logo on the sign-in card: core's
    public site-logo route, which serves the logo the certificate header
    uses; "" when no logo is set, so nothing is drawn."""
    if not logo_raw:
        return u""
    return u"%s/@@site-logo" % (portal_url or u"").rstrip("/")


def sign_in_flash_left(messages):
    """The status messages left queued once the sign-in's own "Welcome" (an
    info message) is dropped. The pages a person lands on do not draw status
    messages, so a queued welcome was drawn by the next page that does, long
    after signing in."""
    return [m for m in messages if getattr(m, "type", None) != u"info"]


def _drop_welcome(request):
    """Remove the sign-in's welcome from the queue this request wrote."""
    from Products.statusmessages import STATUSMESSAGEKEY
    from Products.statusmessages.adapter import _decodeCookieValue
    from zope.annotation.interfaces import IAnnotations
    ann = IAnnotations(request)
    queued = ann.get(STATUSMESSAGEKEY)
    if queued is None:
        return
    keep = sign_in_flash_left(_decodeCookieValue(queued))
    ann[STATUSMESSAGEKEY] = None
    # a response header must be a byte string under Python 2: the web server
    # refuses a unicode one and the sign-in answers with an error
    request.response.expireCookie(str(STATUSMESSAGEKEY), path=str("/"))
    status = IStatusMessage(request)
    for m in keep:
        status.add(m.message, type=m.type)


class PFASLoginForm(CoreLoginForm):

    def update(self):
        super(PFASLoginForm, self).update()
        # names of the terminal's accounts are on this page: never cached by
        # a proxy (Cloudflare, nginx) or the browser
        resp = self.request.response
        resp.setHeader(str("Cache-Control"), str("private, no-store"))
        resp.setHeader(str("Vary"), str("Cookie"))

    def _post_login(self):
        """A successful PASSWORD sign-in (Plone calls this once, and never on
        a failure; a badge sign-in does not come here): at a registered
        terminal, logged like a badge sign-in, which also gives the account
        its tile there, and the terminal's idle clock starts. A password
        never seen set starts its expiry clock now."""
        result = super(PFASLoginForm, self)._post_login()
        try:
            from senaite.pfas.esig import credentials, signing
            userid = signing.current_userid(self.request)
            if userid:
                credentials.password_seen(userid, signing.stamp())
        except Exception:                                   # noqa: BLE001
            logger.warning("password first use not recorded", exc_info=True)
        try:
            term = self.terminal()
            if term:
                user = api.get_current_user()
                userid = safe_unicode(user.getId() if user is not None else u"")
                if userid:
                    con = bs.connect()
                    try:
                        bs.log_signin(con, userid, term["id"], True, bs.PASSWORD_SIGNIN, _iso())
                        bs.touch(con, term["id"], userid, time.time())
                    finally:
                        con.close()
        except Exception:                                   # noqa: BLE001
            logger.warning("terminal password sign-in not logged", exc_info=True)
        return result

    def redirect_after_login(self, came_from=None, is_initial_login=False):
        """Each role lands on its workspace unless the
        sign-in was asked for by a page: Plone sent everyone to the portal
        root or core's empty dashboard."""
        if not landing_wanted(came_from, api.get_portal().absolute_url()):
            came_from = api.get_portal().absolute_url() + "/@@pfas-home"
        if password_expired_now():
            # Plone's own form; it leaves for the site once the password is changed
            came_from = api.get_portal().absolute_url() + "/" + CHANGE_EXPIRED
        result = super(PFASLoginForm, self).redirect_after_login(came_from, is_initial_login)
        try:
            _drop_welcome(self.request)
        except Exception:                                   # noqa: BLE001
            logger.warning("the welcome message could not be dropped", exc_info=True)
        return result

    def terminal(self):
        if not hasattr(self, "_terminal"):
            self._terminal = badges.terminal_from_request(self.request)
        return self._terminal

    def lab_now(self):
        """The laboratory's clock the sign-in clock runs on from,
        "YYYY-MM-DDTHH:MM:SS"; None while the zone does not convert (the
        clock is then the device's own)."""
        from senaite.pfas import lab_time
        if not lab_time.active():
            return None
        return lab_time.now().replace(microsecond=0).isoformat()

    def tiles(self):
        if not hasattr(self, "_tiles"):
            self._tiles = tile_accounts(self.terminal())
        return self._tiles

    def messages(self):
        return IStatusMessage(self.request).show()

    def portal_url(self):
        return api.get_portal().absolute_url()

    def logo_url(self):
        """The laboratory's logo under its name, or "" (none set, or the
        setting unreadable: the card is drawn without it)."""
        try:
            from senaite.pfas import lab_identity
            return sign_in_logo(lab_identity._logo_raw(), self.portal_url())
        except Exception:                                   # noqa: BLE001
            logger.warning("sign-in: the site logo could not be read", exc_info=True)
            return u""

    def field_widgets(self):
        return [w for w in self.widgets.values() if w.mode != "hidden"]

    def hidden_widgets(self):
        return [w for w in self.widgets.values() if w.mode == "hidden"]
