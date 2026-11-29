# -*- coding: utf-8 -*-
"""The field submission JSON views: the field plan, a sample point, the
field people, the lab's field parameters, and the phone's start, trip pack
and sync (shapes: tests/fixtures/field/).

Common rules. The client a request acts for is the signed-in contact's
(core's contact link), never a posted value; lab staff act through the
project named. A project is read only after its client_uid is checked
against that client (projects live in the lab's folder, which a client does
not view). Every POST is application/json with the X-PFAS-Field header and
an Origin of this site (field_sync.check_request); plone.protect is switched
off only after those checks and the role gate. Every answer, refusals
included, is JSON: a refusal is 403 {"ok": false, "message"}, malformed
JSON 400, a stale plan 409. The phone reads anything that is not JSON as
"sign in to send", so a refusal is never a page.
Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

import json
import logging

from Products.Five.browser import BrowserView

NOT_YOURS = u"This project belongs to another client."
NOT_FIELD_STAFF = u"Only the client's field staff use the field page."
NO_EDIT = u"Only the client's QAPP manager or a lab manager edits the field plan."
LAB_ONLY = u"The field parameters are the laboratory's."
MANAGER_ONLY = u"Only a lab manager changes the field parameters."
NO_ACCESS = u"Sign in as the client's contact or as laboratory staff."
NOT_ACTIVE = u"This project has no field plan to sample yet, or it is closed."
BAD_JSON = u"The request could not be read."
TOO_LARGE = u"This request is too large."
SERVER_ERROR = u"The lab could not do that just now. Nothing was lost; try again."
# raised for Zope to act on: a sign-in, a redirect, a retry after a database conflict
PASS_THROUGH = ("Unauthorized", "Redirect", "ConflictError", "ReadConflictError", "BTreeConflictError",
                "Retry", "NotFound")
OTHER_CONTACT = u"This contact belongs to another client."


logger = logging.getLogger("senaite.pfas.field_api")


def _active(api, obj):
    """Whether the object is active in core (an object core cannot say is)."""
    try:
        return bool(api.is_active(obj))
    except AttributeError:
        return True


class _FieldJSON(BrowserView):
    """What every field JSON view shares: who is asking, the JSON answer,
    the POST checks."""

    # ── answers ───────────────────────────────────────────────────────────

    def __call__(self):
        """Every field view answers JSON, even for an error nobody foresaw: the
        phone reads an HTML answer as a lost sign-in and keeps resending.
        Sign-in, redirects and database conflicts are left to Zope."""
        try:
            return self.respond()
        except Exception as exc:                            # noqa: BLE001
            if type(exc).__name__ in PASS_THROUGH:
                raise
            # nothing of a failed request is kept: Zope commits whatever a
            # view returns, so a half-made sample would be there when the
            # phone's retry makes another
            self.abort()
            logger.error("%s failed: %s", type(self).__name__, exc, exc_info=True)
            return self.answer({"ok": False, "message": SERVER_ERROR}, 500)

    @staticmethod
    def abort():
        import transaction
        transaction.abort()

    def answer(self, body, status=200):
        response = self.request.response
        response.setStatus(status)
        response.setHeader("Content-Type", "application/json; charset=utf-8")
        response.setHeader("Cache-Control", "no-store")
        try:
            return json.dumps(body, allow_nan=False)
        except ValueError:
            from senaite.pfas import field_contract as fc
            return json.dumps(fc.scrub(body), allow_nan=False)

    def refuse(self, message, status=403):
        return self.answer({"ok": False, "message": message}, status)

    # ── who ───────────────────────────────────────────────────────────────

    def who(self):
        """{"portal", "user", "userid", "staff", "manager", "write",
        "contact", "client", "client_uid", "flags"}: the client is the
        signed-in contact's own, read from core's contact link."""
        if getattr(self, "_who", None) is None:
            from bika.lims import api
            from senaite.pfas import field_contract as fc
            from senaite.pfas.browser import perms
            portal = api.get_portal()
            user = api.get_current_user()
            contact = None
            try:
                contact = api.get_user_contact(user, ["Contact"])
            except Exception:                               # noqa: BLE001
                contact = None
            client = api.get_parent(contact) if contact is not None else None
            if client is not None and getattr(client, "portal_type", None) != "Client":
                contact, client = None, None
            # a contact the lab has deactivated, or one of a deactivated client, has no phone:
            # this is read on every request, so it takes effect at once
            if contact is not None and not (_active(api, contact) and _active(api, client)):
                contact, client = None, None
            self._who = {"portal": portal, "user": user, "userid": user.getId() if user else u"",
                         "staff": perms.is_staff(portal), "manager": perms.require_manager(portal),
                         "write": perms.may_write(portal), "contact": contact, "client": client,
                         "client_uid": api.get_uid(client) if client is not None else u"",
                         "flags": fc.read_roles(contact) if contact is not None else fc.roles_from(None)}
        return self._who

    def project(self, uid):
        """(project info, refusal): the project, if this user may read it --
        lab staff read every project, a contact only their own client's."""
        from senaite.pfas import field_plan
        w = self.who()
        info = field_plan.project_info(w["portal"], uid)
        if w["contact"] is not None and not w["staff"]:
            if info is None or info["client_uid"] != w["client_uid"]:
                return None, NOT_YOURS
            return info, None
        if w["staff"]:
            return (info, None) if info is not None else (None, NOT_YOURS)
        return None, NO_ACCESS

    def may_edit(self, info):
        """The client's QAPP manager edits their own client's plan; a lab
        manager edits any, on the client's behalf (logged)."""
        w = self.who()
        if w["staff"]:
            return bool(w["manager"])
        return bool(info and w["client_uid"] == info["client_uid"] and w["flags"]["qapp_manager"])

    def name(self):
        w = self.who()
        if w["contact"] is not None:
            from senaite.pfas import field_contract as fc
            return fc.to_text(w["contact"].getFullname()) or w["userid"]
        from senaite.pfas.browser.perms import user_fullname
        return user_fullname(w["portal"], w["user"])

    def client_obj(self, info):
        from bika.lims import api
        return api.get_object_by_uid(info["client_uid"], None)

    # ── posts ─────────────────────────────────────────────────────────────

    body_max = None          # the view's limit; none: a plan's (field_contract.BODY_MAX_PLAN)

    def posted(self):
        """(body, refusal answer): the checks every field POST passes, then
        the JSON body, read within the view's size limit."""
        from senaite.pfas import field_sync
        ok, status, message = field_sync.check_request(self.request)
        if not ok:
            return None, self.refuse(message, status)
        try:
            body = field_sync.read_body(self.request, self.body_max)
        except field_sync.BodyTooLarge:
            return None, self.refuse(TOO_LARGE, 413)
        except (ValueError, TypeError, UnicodeDecodeError):
            return None, self.refuse(BAD_JSON, 400)
        if not isinstance(body, dict):
            return None, self.refuse(BAD_JSON, 400)
        return body, None

    def open_csrf(self):
        """plone.protect off: only after the checks and the role gate."""
        from senaite.pfas.browser.perms import disable_csrf
        disable_csrf(self.request)

    def now(self):
        from senaite.pfas import config_history
        return config_history.now()[:16]


class PlanJSON(_FieldJSON):
    """GET / POST @@pfas-field-plan-json: a project's field plan."""

    def respond(self):
        if (self.request.get("REQUEST_METHOD") or "GET").upper() == "POST":
            return self._post()
        info, why = self.project(self.request.form.get("project"))
        if why:
            return self.refuse(why)
        return self.answer(self.body(info))

    def body(self, info):
        from senaite.pfas import config_history, field_plan
        w = self.who()
        client = self.client_obj(info)
        choices = field_plan.choices(w["portal"], client)
        points = [field_plan.point_view(p, info["plan"]) for p in choices.pop("points")]
        try:
            entries = config_history.entries(w["portal"], store=field_plan.PLAN_STORE, key=info["uid"], limit=20)
        except Exception:                                   # noqa: BLE001
            entries = []
        project = dict((k, info[k]) for k in ("uid", "title", "code", "client_uid", "status",
                                              "qapp_document_id", "qapp_title", "start_date", "end_date"))
        return {"project": project, "may_edit": self.may_edit(info), "is_lab": bool(w["staff"]),
                "plan": info["plan"], "points": points, "choices": choices,
                "history": field_plan.history_rows(entries)}

    def _post(self):
        from senaite.pfas import field_plan
        body, refused = self.posted()
        if refused:
            return refused
        info, why = self.project(body.get("project"))
        if why:
            return self.refuse(why)
        if not self.may_edit(info):
            return self.refuse(NO_EDIT)
        self.open_csrf()
        plan = body.get("plan") if isinstance(body.get("plan"), dict) else {}
        w = self.who()
        problems = field_plan.plan_problems(plan, field_plan.choices(w["portal"], self.client_obj(info)))
        if problems:
            return self.answer({"ok": False, "problems": problems})
        ok, revision = field_plan.save_plan(info["obj"], plan, body.get("revision"), self.name(), self.now())
        if not ok:
            return self.answer({"ok": False, "conflict": True, "revision": revision,
                                "message": field_plan.STALE}, 409)
        return self.answer({"ok": True, "revision": revision})


class PointJSON(_FieldJSON):
    """POST @@pfas-field-point-json: save one sample point of the plan."""

    def respond(self):
        from senaite.pfas import field_plan
        body, refused = self.posted()
        if refused:
            return refused
        info, why = self.project(body.get("project"))
        if why:
            return self.refuse(why)
        if not self.may_edit(info):
            return self.refuse(NO_EDIT)
        point = body.get("point") if isinstance(body.get("point"), dict) else {}
        client = self.client_obj(info)
        self.open_csrf()
        uid, problems = field_plan.save_point(client, info["obj"], point, self.name(), self.now())
        if problems:
            return self.answer({"ok": False, "problems": problems})
        return self.answer({"ok": True, "point": field_plan.point_view(field_plan.point_info(uid),
                                                                        info["plan"])})


class PeopleJSON(_FieldJSON):
    """GET / POST @@pfas-field-people-json: a client's field staff flags."""

    def respond(self):
        from senaite.pfas import field_people
        post = (self.request.get("REQUEST_METHOD") or "GET").upper() == "POST"
        body = self.request.form
        if post:
            body, refused = self.posted()
            if refused:
                return refused
        info, why = self.project(body.get("project"))
        if why:
            return self.refuse(why)
        w = self.who()
        client = self.client_obj(info)
        if not post:
            rows = [field_people.contact_row(c) for c in client.objectValues(str("Contact"))]
            return self.answer(field_people.people(rows, w["staff"] and w["manager"], w["flags"]))
        return self._post(body, info, client)

    def _post(self, body, info, client):
        from bika.lims import api
        from senaite.pfas import field_people
        w = self.who()
        flags = [f for f in field_people.FLAGS if f in body]
        contact = api.get_object_by_uid(body.get("contact"), None) if body.get("contact") else None
        if contact is None or getattr(contact, "portal_type", None) != "Contact" \
                or api.get_uid(api.get_parent(contact)) != info["client_uid"]:
            return self.refuse(OTHER_CONTACT)
        if len(flags) != 1:
            return self.refuse(field_people.UNKNOWN_FLAG)
        flag = flags[0]
        lab = bool(w["staff"] and w["manager"])
        same = lab or api.get_uid(api.get_parent(contact)) == w["client_uid"]
        ok, why = field_people.may_change(lab, w["flags"], same, flag, body.get(flag))
        if not ok:
            return self.refuse(why)
        self.open_csrf()
        field_people.set_flag(contact, flag, body[flag], self.name(), self.now())
        return self.answer({"ok": True, "contact": field_people.contact_row(contact)})


class ParamsJSON(_FieldJSON):
    """GET / POST @@pfas-field-params-json: the lab's field parameters (Lab Manager)."""

    def respond(self):
        from senaite.pfas import field_plan
        w = self.who()
        if not w["staff"]:
            return self.refuse(LAB_ONLY)
        if (self.request.get("REQUEST_METHOD") or "GET").upper() != "POST":
            return self.answer({"parameters": field_plan.parameters(w["portal"])})
        body, refused = self.posted()
        if refused:
            return refused
        if not w["manager"]:
            return self.refuse(MANAGER_ONLY)
        self.open_csrf()
        problems = field_plan.save_parameters(w["portal"], body.get("parameters"), self.name(), self.now())
        if problems:
            return self.answer({"ok": False, "problems": problems})
        return self.answer({"ok": True})


class _Sampler(_FieldJSON):
    """The phone's views: only a client's field staff contact."""

    def sampler_refusal(self):
        w = self.who()
        if w["contact"] is None or w["staff"] or not w["flags"]["field_staff"]:
            return NOT_FIELD_STAFF
        return None


class SamplingStart(_Sampler):
    """GET @@pfas-sampling-start: what the phone's start screen lists."""

    def respond(self):
        from senaite.pfas import field_pack
        why = self.sampler_refusal()
        if why:
            return self.refuse(why)
        return self.answer(field_pack.start(self.who()["portal"], self.who()["contact"]))


class SamplingPack(_Sampler):
    """GET @@pfas-sampling-pack: everything a trip needs offline."""

    def respond(self):
        from senaite.pfas import field_pack
        why = self.sampler_refusal()
        if why:
            return self.refuse(why)
        info, why = self.project(self.request.form.get("project"))
        if why:
            return self.refuse(why)
        if info["status"] != u"active" or not info["plan"]["revision"]:
            return self.refuse(NOT_ACTIVE)
        return self.answer(field_pack.build_pack(self.who()["portal"], info, self.who()["contact"]))


class SamplingSync(_Sampler):
    """POST @@pfas-sampling-sync: one item from the phone, answered once."""

    @property
    def body_max(self):
        from senaite.pfas import field_contract as fc
        return fc.BODY_MAX_SYNC

    def respond(self):
        from senaite.pfas import field_sync
        body, refused = self.posted()
        if refused:
            return refused
        why = self.sampler_refusal()
        if why:
            return self.refuse(why)
        self.open_csrf()
        w = self.who()
        ctx = field_sync.PloneContext(w["portal"], self.request, w["contact"], w["client"],
                                      w["contact"].getUsername() or w["userid"])
        try:
            answer = field_sync.handle(body, ctx)
        except ValueError as exc:
            # a check made again at the write refused it: nothing of the
            # item is kept, and the phone is told why
            self.abort()
            answer = field_sync._refused(body, u"%s" % exc)
        except Exception as exc:                            # noqa: BLE001
            if type(exc).__name__ in PASS_THROUGH:
                raise
            # the item is failed on: nothing of it is kept but a note on the trip, so the lab
            # sees "n items failing to send" and the sampler can end the trip without it
            self.abort()
            try:
                field_sync.note_failure(ctx, body, exc)
            except Exception:                               # noqa: BLE001
                self.abort()
                logger.error("the failing item was not noted", exc_info=True)
            logger.error("%s failed: %s", type(self).__name__, exc, exc_info=True)
            return self.answer({"ok": False, "message": SERVER_ERROR}, 500)
        return self.answer(answer)
