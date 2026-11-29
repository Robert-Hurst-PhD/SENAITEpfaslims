# -*- coding: utf-8 -*-
"""The limits a peak's fit score and its verdict colours share.

One definition for both sides: the worker reads this module through
addon.load("peak_limits") to score a fit, and the add-on imports it to draw
the verdicts. Pure, Python 2.7 and 3, standard library only.
"""
import math

# the points each check of a fit's score is worth; the residual counts for
# the two fitted shapes only, so the other six total 100
WEIGHTS = {
    "edges": 25,
    "inner_rise": 20,
    "asymmetry": 15,
    "sn": 15,
    "slope": 10,
    "apex": 15,
    "residual": 20,
}

# the asymmetry factor is in range between these two
ASYM_RANGE = (0.8, 1.8)
# an edge is back to the baseline within this many times the noise, or
# within the method's share of the peak's height (its "edge_height_pct",
# EDGE_HEIGHT_PCT % where it sets none), whichever is larger
EDGE_NOISE = 3.0
EDGE_HEIGHT_PCT = 2.0
# a curve fit's residual passes within the method's fit limit (times the
# noise) or the method's share of the peak's height ("fit_height_pct",
# FIT_HEIGHT_PCT % where it sets none), whichever is larger
FIT_HEIGHT_PCT = 1.0
# a peak is saturated (clipped) when its raw signal holds its highest value,
# within one count, over consecutive samples spanning at least the
# method's "saturation_min_s" (SATURATION_MIN_S seconds where it sets none)
SATURATION_MIN_S = 2.0
# and only when that flat top stands at least this many times the baseline
# noise above the baseline ("saturation_min_sn"): a flat top at blank level
# is digitisation, never saturation
SATURATION_MIN_SN = 100.0
# a rise (or a fall on the way up) inside the peak counts above this many
# times the noise
RISE_NOISE = 3.0
# the apex counts a change of direction only once the signal has moved
# this many times the noise from its last turning value
APEX_NOISE = 4.0
# the baseline slope is small when its end levels differ by no more than this
# share of the peak's height
SLOPE_SHARE = 0.10
# a clean apex changes direction once, at its top: more reversals are jagged
APEX_REVERSALS = 1
# a failed check's points fall from full at its limit to none at this many
# times its limit (graded)
GRADE_SPAN = 10.0

CHECK_LABELS = {
    "edges": "Edges back to the baseline",
    "inner_rise": "No rise or shoulder inside",
    "asymmetry": "Asymmetry in range",
    "sn": "S/N above the method's floor",
    "slope": "Baseline slope",
    "apex": "Apex roughness",
    "residual": "Fit residual",
}



def graded(mx, ok, ratio):
    """The points a check worth `mx` earns. A pass earns all of them. A
    failure earns mx * (1 - ln(ratio) / ln(GRADE_SPAN)), rounded down and
    at most mx - 1, none at or past GRADE_SPAN: `ratio` is how many times
    its limit the measure lies past it (1 at the limit). A failure with no
    measure (None, not above 0, not a number) earns none."""
    if ok:
        return mx
    try:
        ratio = float(ratio)
    except (TypeError, ValueError):
        return 0
    if not ratio > 0 or ratio != ratio:
        return 0
    share = 1.0 - math.log(max(ratio, 1.0)) / math.log(GRADE_SPAN)
    return max(min(int(math.floor(mx * share)), mx - 1), 0)


def fit_limit_for(limit, height, noise, pct=None):
    """The residual a curve fit may leave, in times the noise: the method's
    fit `limit`, or `pct` (FIT_HEIGHT_PCT where None) % of the fitted
    peak's `height` over the `noise`, whichever is larger. None without a
    limit (no fit is allowed)."""
    if limit is None:
        return None
    pct = FIT_HEIGHT_PCT if pct is None else float(pct)
    share = 0.0
    if height is not None and noise is not None and noise > 0 and height > 0:
        share = pct / 100.0 * float(height) / float(noise)
    return max(float(limit), share)


def capped(score, checks, accept):
    """`score` held under `accept`, the score to accept a fit, when any of
    `checks` failed: a fit failing a check never reads as accepted. With no
    score to accept (None), or every check met, the score as it is."""
    if accept is None or all(c.get("ok") for c in checks):
        return score
    return min(score, int(accept) - 1)


# the fitting methods a peak can be scored under
METHODS = ("valley", "drop", "flat", "skim", "gaussian", "emg")

# the least window, in points, a smoothing may use
_MIN_POINTS = 5

# smoothing off: the half-width 0, a window of one point, which every
# engine's smoothing reads as the signal itself (no filter runs under five
# points)
OFF_HALF_WIDTH = 0
OFF_POINTS = 2 * OFF_HALF_WIDTH + 1
# whether the worker integrates a compound with smoothing off: it does (a
# window of one point is no smoothing under either engine), so Off is
# applied like any step; were it False, Off would be previewed on the card
# and refused when applied, so no change is kept that the run would refuse
OFF_APPLIES = True
OFF_TEXT = (u"Off is a preview only: the integration engine cannot yet integrate a compound "
            u"with no smoothing.")


def smoothing_steps(m):
    """Off, Low, Mid and High smoothing for a current half-width m: Off is
    no smoothing (OFF_HALF_WIDTH), Low is m - 1 and High 2 * m. Low is None
    when its window (2 * low + 1 points) would be under five; with no
    current smoothing (None or under 2) no change is offered."""
    if m is None or m < 2:
        return {"off": None, "low": None, "mid": None, "high": None}
    low = m - 1
    if 2 * low + 1 < _MIN_POINTS:
        low = None
    return {"off": OFF_HALF_WIDTH, "low": low, "mid": m, "high": 2 * m}


# ── a peak record's saturation, the one reader of its shapes ──────────────
# A record written before the saturation check measured its flat top holds
# a bare True (a saturated trace, its run not measured); now a dict with
# "seconds" (a flat top) and/or "overflow" (past the detector's maximum).
SATURATED_PLAIN = u"saturated"


def saturation_of(record):
    """{"seconds": float or None, "overflow": bool} of a peak record that is
    saturated, either shape it was stored in; None for one that is not."""
    sat = (record or {}).get("saturated")
    if sat is True:
        return {"seconds": None, "overflow": False}
    if not isinstance(sat, dict):
        return None
    seconds, overflow = sat.get("seconds"), bool(sat.get("overflow"))
    if seconds is None and not overflow:
        return None
    return {"seconds": seconds, "overflow": overflow}


def saturation_words(sat):
    """What a saturation reads: "detector overflow", "flat top over 2.5 s",
    or plain "saturated" for a record that did not measure it; None for
    none."""
    if not sat:
        return None
    if sat.get("overflow"):
        return u"detector overflow"
    if sat.get("seconds") is not None:
        return u"flat top over %.1f s" % sat["seconds"]
    return SATURATED_PLAIN
