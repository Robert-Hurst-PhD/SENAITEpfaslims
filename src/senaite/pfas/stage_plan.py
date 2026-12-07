# -*- coding: utf-8 -*-
"""The stage plan an extraction follows.

An extraction session records each completed stage under the stage's
position ("1", "2", ...). The position only means something against the
list of stages it was taken from, so a session keeps its own copy of that
list -- the plan -- taken when the session starts:

    session["plan"] = {"method_id", "revision", "fingerprint", "taken_at",
                       "stages": [the method's extraction stages, as they were]}

A plan taken under an issued extraction form revision also pins it:

    plan["form"] = {"id", "rev", "fingerprint", "plan_fingerprint"}
    plan["locks"], plan["channel_stages"]

"plan_fingerprint" binds the stage copy, the locks and the channel map as
taken. A plan taken with no revision issued has none of these keys.

"revision" is the method revision's label ("4.1", method_revisions.label);
a plan taken before major.sub holds an integer, kept as it is (a batch
record's hash binds it) and read as "N.0".

Everything that reads a session's stages reads them through stages_for():
the session's plan when it has one, else the method's stages now (a session
started before plans existed). A manager may then reorder, rename or
redesign the method's stages without moving any record of an extraction
already started, and every record names the method revision it was made
under.

Pure, standard library only. Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy

PLAN = "plan"


def _ordered(stages):
    return sorted([s for s in stages or [] if isinstance(s, dict)],
                  key=lambda s: s.get("order", 0))


def take(profile, method_id, revision=None, fingerprint=u"", taken_at=u""):
    """A plan from the method's profile as it is now."""
    return {"method_id": method_id or u"", "revision": revision,
            "fingerprint": fingerprint or u"", "taken_at": taken_at or u"",
            "stages": copy.deepcopy(_ordered((profile or {}).get("extraction_stages")))}


def take_form(method_id, revision, fingerprint, taken_at, form_id, form_rev, form_fingerprint,
              stages, locks, channel_stages):
    """A plan pinned to an issued form revision. `stages` are the revision's
    stages already merged with the method's facts; all three are copied."""
    plan = {"method_id": method_id or u"", "revision": revision,
            "fingerprint": fingerprint or u"", "taken_at": taken_at or u"",
            "stages": copy.deepcopy(_ordered(stages)),
            "locks": copy.deepcopy(list(locks or [])),
            "channel_stages": copy.deepcopy(dict(channel_stages or {}))}
    plan["form"] = {"id": form_id, "rev": form_rev, "fingerprint": form_fingerprint,
                    "plan_fingerprint": plan_fingerprint(plan)}
    return plan


def plan_fingerprint(plan):
    """sha256 hex over the stage copy, the locks and the channel map."""
    from senaite.pfas.esig import canonical
    plan = plan or {}
    return canonical.sha256_of({"stages": plan.get("stages"), "locks": plan.get("locks"),
                                "channel_stages": plan.get("channel_stages")})


NO_ISSUED_FORM = u"No issued form"
PIN_MISMATCH = u"The stage copy of this extraction does not match its pin."


def form_of(session):
    """The form pin of a session's plan, or None."""
    form = ((session or {}).get(PLAN) or {}).get("form")
    return form if isinstance(form, dict) else None


def pin_problem(session):
    """u"" when the plan matches its pin or has none; else the words."""
    form = form_of(session)
    if form is None:
        return u""
    if form.get("plan_fingerprint") != plan_fingerprint(session[PLAN]):
        return PIN_MISMATCH
    return u""


def locks_of(session):
    """The locks the plan was taken with, or None for an unpinned plan."""
    if form_of(session) is None:
        return None
    locks = session[PLAN].get("locks")
    return locks if isinstance(locks, list) else None


def channel_stage(session, order):
    """The stage id a channel's stage position maps to in a pinned plan."""
    if form_of(session) is None:
        return None
    return (session[PLAN].get("channel_stages") or {}).get(u"%s" % order)


def channel_stages_for(stages, channels):
    """{u"<order>": stage_id} for the stage positions the channels name."""
    by_order = dict((s.get("order"), s.get("id")) for s in _ordered(stages) if s.get("id"))
    out = {}
    for c in channels or []:
        order = (c or {}).get("stage")
        if order in by_order:
            out[u"%s" % order] = by_order[order]
    return out


def has_plan(session):
    plan = (session or {}).get(PLAN)
    return isinstance(plan, dict) and isinstance(plan.get("stages"), list)


def stages_for(session, profile):
    """The stages this session's records refer to, in order."""
    if has_plan(session):
        return _ordered(session[PLAN]["stages"])
    return _ordered((profile or {}).get("extraction_stages"))


def revision_of(session):
    """(revision number or None, fingerprint) the session was started under."""
    plan = (session or {}).get(PLAN) or {}
    return plan.get("revision"), plan.get("fingerprint") or u""


# what a record says of its method revision when it pins no number
NOT_ISSUED = u"Not issued"
NOT_RECORDED = u"Not recorded"


def revision_words(session):
    """The method revision a record names, in words: the number it was
    started under, major.sub (an integer stored before major.sub reads
    "N.0", method_revisions.revision_text); "Not issued" when the method's settings had no issued
    revision in force at the start (none issued yet, or changed since the
    last one); "Not recorded" for a session that kept no plan when it
    started. Never a number the record does not hold."""
    plan = (session or {}).get(PLAN) or {}
    if plan.get("revision") is not None:
        from senaite.pfas.method_revisions import revision_text
        return revision_text(plan["revision"])
    if has_plan(session) and not plan.get("backfilled"):
        return NOT_ISSUED
    return NOT_RECORDED


def form_words(session):
    """The form a record names: "EF-DEMO rev 3" for a pinned plan, "No issued
    form" for a plan taken with none, "Not recorded" otherwise."""
    form = form_of(session)
    if form is not None:
        from senaite.pfas import form_definition
        return form_definition.revision_words(form.get("id"), form.get("rev"))
    plan = (session or {}).get(PLAN) or {}
    if has_plan(session) and not plan.get("backfilled"):
        return NO_ISSUED_FORM
    return NOT_RECORDED


def form_drift(session, revision_in_force):
    """The notice that a later revision was issued since the start, or u""."""
    form = form_of(session)
    if form is None or not isinstance(revision_in_force, dict):
        return u""
    rev = revision_in_force.get("rev")
    if rev is None or rev == form.get("rev") or not isinstance(rev, int) or not isinstance(form.get("rev"), int) or rev < form["rev"]:
        return u""
    from senaite.pfas import form_definition
    return u"%s was issued after this extraction started. The extraction keeps rev %s." % (
        form_definition.revision_words(form.get("id"), rev), form.get("rev"))


def ensure(session, profile, method_id, revision=None, fingerprint=u"", taken_at=u""):
    """Give a session without a plan one from the profile now; True when one
    was added. A session that has a plan keeps it."""
    if session is None or has_plan(session):
        return False
    session[PLAN] = take(profile, method_id, revision, fingerprint, taken_at)
    session[PLAN]["backfilled"] = True
    return True


def drift(session, profile):
    """What changed in the method's stages since the session's plan was
    taken, as short sentences (empty when nothing did, or no plan)."""
    if not has_plan(session):
        return []
    then = dict((s.get("id") or u"%s" % s.get("order"), s) for s in stages_for(session, None))
    now = dict((s.get("id") or u"%s" % s.get("order"), s)
               for s in _ordered((profile or {}).get("extraction_stages")))
    out = []
    for key, s in sorted(then.items(), key=lambda kv: kv[1].get("order", 0)):
        n = now.get(key)
        if n is None:
            out.append(u"Stage %s (%s) is no longer in the method." % (s.get("order"), s.get("name") or key))
        elif n.get("order") != s.get("order"):
            out.append(u"%s moved from stage %s to %s." % (s.get("name") or key, s.get("order"), n.get("order")))
    for key, n in sorted(now.items(), key=lambda kv: kv[1].get("order", 0)):
        if key not in then:
            out.append(u"%s was added as stage %s." % (n.get("name") or key, n.get("order")))
    return out
