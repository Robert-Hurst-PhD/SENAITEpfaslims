# -*- coding: utf-8 -*-
"""Bring an installed profile of the default format's matrix codes to codes the lookup knows.

An older seed wrote four sample-type codes the format's lookup lacks: SO,
SE, LL and DW. The seed now writes SL (soil), SD (sediment), L (leachate)
and SU (sludge, for a biosolid), and drinking water takes its sample
point's water source instead of a code of its own (the profile's
source_matrix_map). This rewrites a saved profile's matrix_map entry ONLY
while it still holds the old seeded value; a lab's own edit is never
touched, and a drinking-water entry is dropped only where it is still DW
(a profile with no source_matrix_map is given the seed's).
Each change goes through the store's own save, so the change history
records it.

A dry run is the default. Nothing is written unless `apply` is true (the
install step passes it; by hand, `--apply`). Run it twice and the second
run reports nothing to do. By hand:

    bin/instance -O senaite run \
        src/senaite/pfas/migrations/edd_matrix_codes.py            # dry run
    bin/instance -O senaite run \
        src/senaite/pfas/migrations/edd_matrix_codes.py --apply

Python 2.7 compatible.
"""
from __future__ import absolute_import, print_function, unicode_literals

import sys


def upgraded(profile):
    """(the profile with its matrix codes brought up, [what changed]).
    Only a profile of the default format, and only an entry still holding the
    old seeded value. A profile with no source_matrix_map gets the seed's,
    unless the lab maps drinking water to a code of its own: then it gets an
    empty one, so the lab's code stays in force."""
    import copy
    from senaite.pfas import edd_profiles
    seed_format = edd_profiles.FORMATS[edd_profiles.DEFAULT_PROFILE_ID]
    if edd_profiles.format_of(profile) is not seed_format or not isinstance(profile, dict):
        return profile, []
    out, lines = dict(profile), []
    matrix_map = dict(out.get("matrix_map") or {})
    for matrix, (old, new) in sorted(seed_format.OLD_MATRIX_CODES.items()):
        if matrix_map.get(matrix) != old:
            continue
        lines.append((matrix, old, new))
        if new is None:
            del matrix_map[matrix]
        else:
            matrix_map[matrix] = new
    if "source_matrix_map" not in out:
        own = matrix_map.get("Drinking Water")
        out["source_matrix_map"] = {} if own else copy.deepcopy(seed_format.SOURCE_MATRIX_MAP)
        lines.append(("Drinking Water", "", "by its point's water source" if not own
                      else "kept as the lab's own code " + own))
    if lines:
        out["matrix_map"] = matrix_map
    return out, lines


def run(portal, apply=False, store=None):
    """The ids of the profiles changed. With `apply` false (the default)
    the same ids are returned and nothing is written."""
    if store is None:
        from senaite.pfas import edd_store as store
    changed = []
    for pid, profile in sorted(store.saved_edd_profiles(portal).items()):
        new, lines = upgraded(profile)
        if not lines:
            continue
        for matrix, old, to in lines:
            print(("  %-12s %-18s %s -> %s" % (pid, matrix, old, to or "(dropped)")).encode("ascii", "replace").decode("ascii"))
        if apply:
            store.save_edd_profile(portal, pid, new)
        changed.append(pid)
    return changed


def main(app, apply):
    import transaction
    from AccessControl.SecurityManagement import newSecurityManager
    from AccessControl.users import UnrestrictedUser
    portal = [o for o in app.objectValues(["Plone Site"])][0]
    newSecurityManager(None, UnrestrictedUser("admin", "", ["Manager"], []))
    print("Matrix codes%s" % ("" if apply else " (dry run)"))
    changed = run(portal, apply=apply)
    if not changed:
        print("Nothing to do.")
        transaction.abort()
    elif not apply:
        print("Dry run: nothing written (%d profile(s) to change). Add --apply." % len(changed))
        transaction.abort()
    else:
        transaction.commit()
        print("Committed: %s" % ", ".join(changed))


if "app" in globals():
    main(globals()["app"], "--apply" in sys.argv)      # noqa: F821  (bin/instance run)
