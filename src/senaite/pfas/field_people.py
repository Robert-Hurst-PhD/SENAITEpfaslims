# -*- coding: utf-8 -*-
"""A client contact's field flags: field staff and QAPP manager.

They are flags on a core Contact (field_contract.CONTACT_KEY), not SENAITE
roles: a field sampler stays a Client and never gains core's Sampler role,
which is a staff role and would pass the client wall.

Who marks them: the laboratory names a client's QAPP managers; a QAPP
manager marks and unmarks field staff among their own client's contacts and
cannot mark a QAPP manager; lab staff clear either flag from anyone and may
mark field staff too. A field staff contact lands on the phone page.

    may_change(actor_is_lab, actor_flags, same_client, flag, value) -> (ok, why)
    set_flag(contact, flag, value, by, at)     writes the flag and its log
    landing(flags) -> "@@pfas-sampling" or None
    contact_row(contact) / people(contacts, actor_is_lab, actor_flags)

Pure but for set_flag and contact_row, which import Plone lazily.
Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import json

from senaite.pfas import field_contract as fc

FLAGS = ("field_staff", "qapp_manager")
SAMPLING = "@@pfas-sampling"
HISTORY_STORE = u"field_roles"

OTHER_CLIENT = u"This contact belongs to another client."
LAB_NAMES_MANAGERS = u"Only the laboratory names a QAPP manager."
MANAGER_MARKS_STAFF = u"Only a QAPP manager marks field staff."
UNKNOWN_FLAG = u"There is no such field role."


def may_change(actor_is_lab, actor_flags, same_client, flag, value):
    """(ok, why) for one flag change. `actor_is_lab`: the actor is lab staff
    who may change records; `actor_flags`: the actor's own flags (roles_from)
    when the actor is a client contact; `same_client`: the contact changed
    belongs to the actor's client (always true for the lab)."""
    if flag not in FLAGS or not isinstance(value, bool):
        return False, UNKNOWN_FLAG
    if actor_is_lab:
        return True, u""
    if not same_client:
        return False, OTHER_CLIENT
    if flag == "qapp_manager":
        return False, LAB_NAMES_MANAGERS
    if not (actor_flags or {}).get("qapp_manager"):
        return False, MANAGER_MARKS_STAFF
    return True, u""


def changed(raw, flag, value, by, at):
    """The stored roles after setting `flag` to `value`, with a log entry
    when it changed; (roles, changed)."""
    roles = fc.roles_from(raw)
    before = roles[flag]
    if before == value:
        return roles, False
    roles[flag] = value
    roles["log"].append({"at": at, "by": by, "what": flag, "before": before, "after": value})
    return roles, True


def set_flag(contact, flag, value, by, at):
    """Write the flag on the contact, logged on the contact and in
    Configuration History. Returns the contact's roles."""
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import config_history
    roles, did = changed(fc.read_roles(contact), flag, value, by, at)
    if did:
        config_history.track(None, HISTORY_STORE, contact.UID(),
                             lambda: fc.read_roles(contact),
                             label=u"Field roles: %s" % (contact.getFullname() or contact.getId()))
        IAnnotations(contact)[fc.CONTACT_KEY] = json.dumps(roles)
    return roles


def landing(flags):
    """Where a client contact lands: the phone page for field staff, else
    None (the tracker, as every client)."""
    return SAMPLING if (flags or {}).get("field_staff") else None


def contact_row(contact):
    """One contact as the people endpoint lists it."""
    roles = fc.read_roles(contact)
    return {"uid": contact.UID(), "name": contact.getFullname() or contact.getId(),
            "email": contact.getEmailAddress() or u"",
            "field_staff": roles["field_staff"], "qapp_manager": roles["qapp_manager"]}


def people(rows, actor_is_lab, actor_flags):
    """people_get.json from the client's contact rows."""
    return {"may_mark_staff": bool(actor_is_lab or (actor_flags or {}).get("qapp_manager")),
            "may_mark_manager": bool(actor_is_lab),
            "contacts": sorted(rows, key=lambda r: (r.get("name") or u"").lower())}
