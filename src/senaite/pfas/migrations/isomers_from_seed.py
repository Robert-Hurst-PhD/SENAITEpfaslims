# -*- coding: utf-8 -*-
"""Add to one method's Isomers tab the entries its seed now ships and the
saved profile lacks.

EPA 1633A §7.3.3 names eleven analytes reported as linear + branched; an
earlier seed listed six. The method is named on the command line, never
chosen in code. An analyte only gains an entry where the saved profile has
none and the analyte is on the method's panel; an entry the lab has set or
edited is never overwritten. The change goes through the store's own save, so
the change history records it. Run it twice and the second run reports
nothing to do. Dry run first:

    bin/instance -O senaite run \
        src/senaite/pfas/migrations/isomers_from_seed.py EPA_1633A --dry-run
    bin/instance -O senaite run \
        src/senaite/pfas/migrations/isomers_from_seed.py EPA_1633A

Python 2.7 compatible.
"""
from __future__ import absolute_import, print_function

import copy
import sys

LABEL = u"Isomer entries from the method seed"


def missing_entries(saved, seed):
    """{analyte: entry} in the seed's isomers that the saved profile lacks,
    for analytes on the saved profile's panel."""
    have = (saved or {}).get(u"isomers") or {}
    want = (seed or {}).get(u"isomers") or {}
    panel = set((saved or {}).get(u"master_analyte_set") or [])
    return dict((kw, copy.deepcopy(e)) for kw, e in want.items() if kw not in have and kw in panel)


def run(portal, method_id, dry_run=False, store=None):
    """Returns [(method_id, [analytes added])] when changed (or, dry, to
    change), else []. An unknown method, or one with no seed, is refused."""
    if store is None:
        from senaite.pfas import method_profile_store as store
    if method_id not in store.list_method_ids(portal) or method_id not in store.DEFAULT_PROFILES:
        raise ValueError("unknown method {0}".format(method_id))
    profile = store.get_profile(portal, method_id) or {}
    add = missing_entries(profile, store.DEFAULT_PROFILES[method_id])
    if not add:
        return []
    names = sorted(add)
    print("  %-11s add %s" % (method_id, ", ".join(names)))
    if not dry_run:
        iso = dict(profile.get(u"isomers") or {})
        iso.update(add)
        profile[u"isomers"] = iso
        store.save_profile(portal, method_id, profile, label=LABEL)
    return [(method_id, names)]


def main(app, method_id, dry_run):
    import transaction
    from AccessControl.SecurityManagement import newSecurityManager
    from AccessControl.users import UnrestrictedUser
    portal = [o for o in app.objectValues("Plone Site")][0]
    newSecurityManager(None, UnrestrictedUser("admin", "", ["Manager"], []))
    print("Isomer entries for %s%s" % (method_id, " (dry run)" if dry_run else ""))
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
