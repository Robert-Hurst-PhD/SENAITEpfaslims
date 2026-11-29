"""The one score of a peak's fit, 0 to 100, by checks on the fit alone.

Each check reads the trace and the fitted edges; none reads a QC outcome.
The weights and limits are peak_limits', shared with the add-on and read
through addon.load; besides it, numpy alone.

`noise` is the standard deviation of the trace's point-to-point baseline
noise, in the trace's own units (raw_adaptive's sigma; raw_integrate's Peak
noise), the figure S/N is read against. The three checks that compare the
trace with it (edges, inner rise, apex) are tolerant of random noise at that
level: a single point's scatter reaches several sigma on a long trace, so
the inner-rise check reads a 3-point mean and the apex a hysteresis of
APEX_NOISE sigma. With no noise (None or not above zero) those three checks
are not applicable and are left out of the score.
"""
from __future__ import annotations

import math

import numpy as np

from pfas_pipeline import addon

L = addon.load("peak_limits")

# the share of the highest signal that makes the top of a peak
_TOP = 0.8
_FITS = ("gaussian", "emg")


def _line(t, start_i, end_i, base_start, base_end):
    """The baseline under start_i..end_i, straight between its two levels."""
    t0, t1 = t[start_i], t[end_i]
    if t1 == t0:
        return np.full(end_i - start_i + 1, float(base_start))
    return base_start + (base_end - base_start) * (t[start_i:end_i + 1] - t0) / (t1 - t0)


def apex_reversals(y, start_i, end_i, base, noise):
    """How many times the top fifth of the peak changes direction.

    The top fifth is the samples from start_i to end_i whose signal above
    the baseline line `base` (one level per sample of the span, or a single
    number) is at least 0.8 of the highest, in order. A move counts only
    once it exceeds `noise` from the last turning value (hysteresis), and
    every change of direction after that is a reversal: a clean peak gives
    1, its apex; more than 1 is jagged. The hysteresis is
    peak_limits.APEX_NOISE times `noise` (the trace's point noise sigma), so
    scatter at the noise level is not a reversal."""
    noise = L.APEX_NOISE * noise
    seg = np.asarray(y[start_i:end_i + 1], dtype=float) - base
    if seg.size == 0:
        return 0
    top = seg[seg >= _TOP * seg.max()]
    if top.size < 2:
        return 0
    direction = 0
    ref = top[0]
    reversals = 0
    for v in top[1:]:
        if direction == 0:
            if v - ref > noise:
                direction, ref = 1, v
            elif ref - v > noise:
                direction, ref = -1, v
        elif direction == 1:
            if v > ref:
                ref = v
            elif ref - v > noise:
                direction, ref = -1, v
                reversals += 1
        else:
            if v < ref:
                ref = v
            elif v - ref > noise:
                direction, ref = 1, v
                reversals += 1
    return reversals


def _inner_rise(seg, noise):
    """The largest fall on the way up or rise on the way down, in times
    `noise`, read on a 3-point mean so that scatter at the noise level stays
    inside the limit. The apex is the top of that same mean: an apex read on
    another smoothing can sit a sample off it, and the natural fall from the
    true top would count as a fall on the way up."""
    if seg.size >= 3:
        seg = np.convolve(np.pad(seg, 1, mode="edge"), np.ones(3) / 3.0, "valid")
    apex = int(np.argmax(seg))
    up = seg[:apex + 1]
    down = seg[apex:]
    worst_fall = float(np.max(np.maximum.accumulate(up) - up)) if up.size else 0.0
    worst_rise = float(np.max(down - np.minimum.accumulate(down))) if down.size else 0.0
    return max(worst_fall, worst_rise) / noise


def _over(value, limit):
    """How many times `limit` a lower-is-better measure is; None without one."""
    if value is None or limit is None or not limit > 0:
        return None
    return value / limit


def _asymmetry(fac):
    """(ok, how far past the range): the factor over the range's top, or its
    bottom over the factor, whichever is past it."""
    lo, hi = L.ASYM_RANGE
    if fac is None:
        return False, None
    if lo <= fac <= hi:
        return True, None
    return False, (max(lo / fac, fac / hi) if fac > 0 else None)


def score(t, y, cand, noise, min_sn, accept=None, edge_pct=None):
    """The fit score of one candidate: {"method", "score", "checks"}, each
    check {"key", "label", "points", "max", "ok", "value", "limit"}.

    cand: method, start, end, apex_i (trace indices), base_start, base_end
    (baseline levels at the edges), height, asymmetry, sn, residual_noise
    (the fit's residual over the baseline noise, None for the other
    methods) and residual_limit (the method's fit limit). `noise` is the
    point-noise sigma (see the module docstring); without one the edges,
    inner-rise and apex checks do not apply. `min_sn` is the S/N floor the
    check reads; None means the method sets none, so the check passes; a
    candidate with no S/N of its own fails it. `edge_pct` is the method's
    share of the height an edge may stand off the baseline (None:
    peak_limits.EDGE_HEIGHT_PCT).

    A check met earns its full points; a failed one its graded points
    (peak_limits.graded) by how many times its limit the measure lies past
    it: edges (the larger edge's height over the noise, against the larger
    of EDGE_NOISE and the edge share of the height over the noise), inner rise (_inner_rise, against RISE_NOISE), slope (the
    step between the baseline ends over the height, against SLOPE_SHARE),
    residual (against the fit limit) and apex (the reversals, against
    APEX_REVERSALS) by measure over limit; asymmetry by the factor over
    the range's top or the bottom over the factor; S/N by the floor over
    the S/N. The total is 100 * points / maximum rounded down, over the
    checks that apply, held under `accept` (the score to accept a fit)
    when any check failed (peak_limits.capped)."""
    has_noise = noise is not None and noise > 0
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    s, e = int(cand["start"]), int(cand["end"])
    base = _line(t, s, e, cand["base_start"], cand["base_end"])
    seg = y[s:e + 1] - base
    height = float(cand["height"])

    results = {}
    if has_noise:
        edge = max(abs(float(seg[0])), abs(float(seg[-1]))) / noise
        # within the larger of EDGE_NOISE times the noise and the share of
        # the height, both in times the noise
        pct = L.EDGE_HEIGHT_PCT if edge_pct is None else float(edge_pct)
        edge_tol = max(L.EDGE_NOISE, pct / 100.0 * max(height, 0.0) / noise)
        results["edges"] = (edge <= edge_tol, edge, edge_tol, _over(edge, edge_tol))
        rise = _inner_rise(seg, noise)
        results["inner_rise"] = (rise <= L.RISE_NOISE, rise, L.RISE_NOISE, _over(rise, L.RISE_NOISE))
        rev = apex_reversals(y, s, e, base, noise)
        results["apex"] = (rev <= L.APEX_REVERSALS, rev, L.APEX_REVERSALS, _over(rev, L.APEX_REVERSALS))
    fac = cand.get("asymmetry")
    ok, past = _asymmetry(fac)
    results["asymmetry"] = (ok, fac, list(L.ASYM_RANGE), past)
    sn = cand.get("sn")
    if min_sn is None:
        results["sn"] = (sn is not None, sn, None, None)
    else:
        results["sn"] = (sn is not None and sn >= min_sn, sn, min_sn,
                         (min_sn / sn) if sn is not None and sn > 0 else None)
    step = abs(float(cand["base_end"]) - float(cand["base_start"]))
    share = step / height if height > 0 else None
    results["slope"] = (share is not None and share <= L.SLOPE_SHARE, share, L.SLOPE_SHARE,
                        _over(share, L.SLOPE_SHARE))
    order = ["edges", "inner_rise", "asymmetry", "sn", "slope", "apex"]
    if not has_noise:
        order = [k for k in order if k not in ("edges", "inner_rise", "apex")]
    if cand["method"] in _FITS:
        rn, limit = cand.get("residual_noise"), cand.get("residual_limit")
        results["residual"] = (rn is not None and limit is not None and rn <= limit, rn, limit,
                               _over(rn, limit))
        order.append("residual")

    checks = []
    for key in order:
        mx = L.WEIGHTS[key]
        ok, value, limit, ratio = results[key]
        ok = bool(ok)
        checks.append({"key": key, "label": L.CHECK_LABELS[key],
                       "points": L.graded(mx, ok, ratio), "max": mx, "ok": ok,
                       "value": None if value is None else float(value), "limit": limit})
    total = sum(c["max"] for c in checks)
    got = sum(c["points"] for c in checks)
    return {"method": cand["method"],
            "score": L.capped(int(math.floor(100.0 * got / total)), checks, accept),
            "checks": checks}
