# -*- coding: utf-8 -*-
"""The shared guest accounts (browser.perms.GUEST_ACCOUNTS) change nothing,
whatever path asks: two layers below the wall (perms.keep_clients_out),
each enough on its own.

    GuestGuardAdapter       SENAITE's workflow guard (bika.lims IGuardAdapter):
                            no transition is allowed to a guest account, so
                            none is offered or listed
    refuse_guest_transition IBeforeTransitionEvent: a transition a guest
                            account reaches by any route, a guard expression
                            that skips SENAITE's guard included, is refused
                            before it runs
    guard_guest_commit      a before-commit hook the wall sets on every
                            request of a guest account: a commit carrying an
                            object change is refused, but on signing in and
                            out, which may write only SIGNIN_WRITES (Plone's
                            login times on the member's properties)

Every other user is untouched: each check asks is_guest_account first.

Python 2.7 compatible.
"""
from __future__ import absolute_import, unicode_literals

import logging

logger = logging.getLogger("senaite.pfas.guest_guard")

REFUSED = "A shared guest account changes nothing."

# What Plone's own sign-in writes for a guest account, by the persistent
# class of each object the commit carries:
#   * PlonePAS keeps the member's login_time and last_login_time in the
#     mutable_properties plugin's OOBTree (its tree and buckets);
#   * plone.protect's onUserLogsIn rotates the site's and the Zope root's
#     keyrings (plone.keyring.keyring.Keyring, a PersistentList: its keys
#     and last_rotation) once they are a day old (_system weekly); the
#     key managers holding them are not changed.
# Nothing else is allowed, on sign-in or off.
SIGNIN_WRITES = frozenset(("BTrees.OOBTree.OOBTree", "BTrees.OOBTree.OOBucket",
                           "plone.keyring.keyring.Keyring"))


def _guest():
    from senaite.pfas.browser.perms import is_guest_account
    return is_guest_account()


class GuestGuardAdapter(object):
    """bika.lims IGuardAdapter, named, for every object: False (refused) for
    a guest account, True (no say) for anyone else."""

    def __init__(self, context):
        self.context = context

    def guard(self, action):
        return not _guest()


def refuse_guest_transition(obj, event):
    """IBeforeTransitionEvent: a guest account's transition is refused
    before the state changes. Not one with no transition (a workflow's
    initial state, set when an object is made)."""
    if getattr(event, "transition", None) is None or not _guest():
        return
    from Products.CMFCore.WorkflowCore import WorkflowException
    logger.warning("refused the transition %s of %s for a guest account",
                   getattr(event.transition, "id", "?"), getattr(obj, "getId", lambda: "?")())
    raise WorkflowException(REFUSED)


def _class_name(obj):
    cls = type(obj)
    return "%s.%s" % (cls.__module__, cls.__name__)


def changed_objects(txn):
    """The persistent objects `txn` would store: changed and newly added,
    from each ZODB connection joined to it."""
    out = []
    for res in getattr(txn, "_resources", None) or []:
        out.extend(getattr(res, "_registered_objects", None) or [])
        added = getattr(res, "_added", None)
        if added:
            out.extend(added.values())
    return out


def refused_changes(objs, signin):
    """The class names among `objs` a guest account may not store: every
    one, but SIGNIN_WRITES on signing in and out."""
    names = [_class_name(o) for o in objs]
    return [n for n in names if not (signin and n in SIGNIN_WRITES)]


def guard_guest_commit(signin=False, txn=None):
    """The before-commit hook: refuse a commit that stores a guest
    account's change (refused_changes)."""
    if txn is None:
        import transaction
        txn = transaction.get()
    objs = changed_objects(txn)
    bad = refused_changes(objs, signin)
    if objs and not bad:
        logger.info("a guest account's sign-in stored %s", ", ".join(sorted(set(_class_name(o) for o in objs))))
    if bad:
        logger.warning("refused a guest account's commit of %s", ", ".join(sorted(set(bad))))
        from zExceptions import Forbidden
        raise Forbidden(REFUSED)


class _Rearm(object):
    """A transaction synchronizer kept for one guest request: a request that
    commits partway through (core's e-mail view does) has the guard set
    again on each transaction it begins after, while the guest is still the
    signed-in user."""

    def __init__(self, signin):
        self.signin = signin

    def newTransaction(self, txn):
        if _guest():
            _arm(txn, self.signin)

    def beforeCompletion(self, txn):
        pass

    def afterCompletion(self, txn):
        pass


def _arm(txn, signin):
    if not hasattr(txn, "addBeforeCommitHook") or getattr(txn, "_pfas_guest_guard", False):
        return
    txn.addBeforeCommitHook(guard_guest_commit, (signin, txn))
    try:
        txn._pfas_guest_guard = True
    except Exception:                                       # noqa: BLE001
        pass


def watch_commit(request, signin=False):
    """Set guard_guest_commit on the current transaction, once, and on each
    transaction the request begins after it (_Rearm)."""
    try:
        import transaction
    except ImportError:                                     # tests without ZODB
        return
    txn = transaction.get()
    if not hasattr(txn, "addBeforeCommitHook"):             # not ZODB's (a test's stand-in)
        return
    _arm(txn, signin)
    # the synchronizer lives as long as the request holds it (the manager
    # keeps its synchronizers weakly)
    other = getattr(request, "other", None)
    if isinstance(other, dict) and "_pfas_guest_rearm" not in other:
        rearm = _Rearm(signin)
        other["_pfas_guest_rearm"] = rearm
        try:
            transaction.manager.registerSynch(rearm)
        except Exception:                                   # noqa: BLE001
            logger.warning("the guest commit guard is not set again after a commit", exc_info=True)
