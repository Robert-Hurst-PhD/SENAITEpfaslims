# -*- coding: utf-8 -*-
"""Raise one method's confirmation-ion S/N minimum from the value an earlier
seed shipped to the value its method text sets.

EPA 1633A §15.1.1 sets S/N >= 3:1 for the quantitation and confirmation ions;
an earlier seed shipped 1.0 for the confirmation ion. The method is named on
the command line, never chosen in code. The value is changed only where it
still holds the earlier seed's value (FROM): a value the lab has set is never
overwritten. The change goes through the store's own save, so the change
history records it. Run it twice and the second run reports nothing to do.
Dry run first:

    bin/instance -O senaite run \
        src/senaite/pfas/migrations/confirm_sn_follows_method.py EPA_1633A --dry-run
    bin/instance -O senaite run \
        src/senaite/pfas/migrations/confirm_sn_follows_method.py EPA_1633A

Python 2.7 compatible.
"""
from __future__ import absolute_import, print_function

import sys

FROM = 1.0
TO = 3.0
LABEL = u"Confirmation-ion S/N follows the method text"


def _conf(profile):
    iv = (profile or {}).get(u"instrument_verification")
    if not isinstance(iv, dict):
        return None
    conf = iv.get(u"confirmation")
    return conf if isinstance(conf, dict) else None


def needs_change(profile):
    """True when the confirmation-ion S/N minimum still holds FROM."""
    conf = _conf(profile)
    if conf is None:
        return False
    try:
        return float(conf.get(u"sn_confirm_min")) == FROM
    except (TypeError, ValueError):
        return False


def run(portal, method_id, dry_run=False, store=None):
    """Returns [(method_id, FROM, TO)] when changed (or, dry, to change),
    else []. An unknown method is refused."""
    if store is None:
        from senaite.pfas import method_profile_store as store
    if method_id not in store.list_method_ids(portal):
        raise ValueError("unknown method {0}".format(method_id))
    profile = store.get_profile(portal, method_id) or {}
    if not needs_change(profile):
        return []
    print("  %-11s sn_confirm_min %s -> %s" % (method_id, FROM, TO))
    if not dry_run:
        _conf(profile)[u"sn_confirm_min"] = TO
        store.save_profile(portal, method_id, profile, label=LABEL)
    return [(method_id, FROM, TO)]


def main(app, method_id, dry_run):
    import transaction
    from AccessControl.SecurityManagement import newSecurityManager
    from AccessControl.users import UnrestrictedUser
    portal = [o for o in app.objectValues("Plone Site")][0]
    newSecurityManager(None, UnrestrictedUser("admin", "", ["Manager"], []))
    print("Confirmation-ion S/N for %s%s" % (method_id, " (dry run)" if dry_run else ""))
    changed = run(portal, method_id, dry_run=dry_run)
    if not changed:
        print("Nothing to do.")
        transaction.abort()
    elif dry_run:
        print("Dry run: nothing written.")
        transaction.abort()
    else:
        transaction.commit()
        print("Committed.")


if "app" in globals():
    _args = [a for a in sys.argv[1:] if not a.startswith("-") and not a.endswith(".py")]
    if not _args:
        print("Name the method, e.g. EPA_1633A")
    else:
        main(globals()["app"], _args[0], "--dry-run" in sys.argv)      # noqa: F821  (bin/instance run)
