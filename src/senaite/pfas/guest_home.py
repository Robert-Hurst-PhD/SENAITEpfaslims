# -*- coding: utf-8 -*-
"""The guest's Home (@@pfas-guest-home): three figures counted across the
lab, and where Submit a new sample goes.

    figures(state_counts)          [{"label", "n"}] from {review_state: count}
    newest_lab_coc(records)        the newest of the lab's own CoCs not yet
                                   received (records newest first), or None
    submit_url(base, records)      that CoC's page, else the CoC list

Pure: Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

# A sample counts in at most one figure, by its workflow state. Outstanding is
# every state between receipt and publication; a sample not yet received
# counts only once it is due; a cancelled, invalid, rejected or dispatched
# sample (dispatch leaves from any of them, published included), and a state
# not listed here, counts nowhere.
OUTSTANDING = ("sample_received", "to_be_verified", "verified")
AWAITING = ("sample_due",)
REPORTED = ("published",)
FIGURES = (
    (u"Samples outstanding", OUTSTANDING),
    (u"Awaiting receipt", AWAITING),
    (u"Reported", REPORTED),
)

# coc_records' states and origins: a CoC the guest is shown is the lab's own
# (not a field trip's), still open or submitted, never received
OPEN, SUBMITTED, FIELD = u"open", u"submitted", u"field"
SHOWN_STATES = (OPEN, SUBMITTED)


def figures(state_counts):
    """[{"label", "n"}] in FIGURES order, from {review_state: count}."""
    counts = state_counts or {}
    return [{"label": label, "n": sum(int(counts.get(s) or 0) for s in states)}
            for label, states in FIGURES]


def newest_lab_coc(records_newest_first):
    """The number of the first CoC, newest first, that is the lab's own
    (any origin but a field trip's) and open or submitted, not yet
    received; None when there is none. Reads no further than that one, so
    the records may be loaded lazily."""
    for r in records_newest_first or ():
        if (r and r.get("number") and (r.get("origin") or u"") != FIELD
                and (r.get("status") or OPEN) in SHOWN_STATES):
            return r["number"]
    return None


def submit_url(base, records_newest_first):
    """Where Submit a new sample goes: the newest of the lab's own CoCs not
    yet received, else the CoC list."""
    base = (base or u"").rstrip("/")
    number = newest_lab_coc(records_newest_first)
    if number:
        return u"%s/@@pfas-coc?coc=%s" % (base, number)
    return u"%s/@@pfas-coc" % base
