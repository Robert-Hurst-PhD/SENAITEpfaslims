"""Value provenance: every judged value records what it was computed from.

A record names the value, the formula it came from, each
term with its value and its SOURCE (an imported row's cell by file and line,
a profile criterion by key, the extraction record, another recorded value),
the steps of a chain (the final sample value) and the rule with its verdict.
Data Review opens a value's record in a drawer and lights the imported rows
and the terms that made it; the records are the run's own, taken from the
same objects the checks judged, in the same process, before anything is
pushed. Nothing here changes a value.

Keys: "<kind>|<injection>|<analyte>", the same string a qc_results or
injection_results row carries in prov_key. Kinds: IS, RT, ION, CAL, CCV, ICV,
SUR, LFSM, LFSMD, LFSMD_REC, BLANK, LFB, LCS, DUP, RESULT, ID (a reviewer's
identity correction the run was judged with), EA (an extraction correction
the run was judged with) and "row" for an imported row
itself. A QC result's key and record name the analyte by its
keyword, as qc_results stores it (qc_analyte); the kinds a page opens from
an injection row (AS_RECORDED) keep the row's own name.

Python 3 (worker).
"""
from __future__ import annotations

import json
from datetime import datetime

from .models import reported_conc


# the kinds whose record a page opens by an injection row's own analyte name
# (Data Review builds RESULT / RT / ION keys from the row); every other kind
# is a QC result, keyed by the analyte's keyword as qc_results stores it
AS_RECORDED = frozenset(["RESULT", "RT", "ION", "SUR", "RUN", "row"])


def qc_analyte(name):
    """The name a QC result is stored and keyed under: the analyte's keyword
    (analyte_alias.keyword_for); an isomer peak (lr- / br-) keeps its own
    name, as it is reviewed, never reported as its summed analyte."""
    if not name:
        return name
    from .addon import load
    if load("isomers").is_peak_name(name):
        return name
    from .analyte_alias import keyword_for
    return keyword_for(name) or name


def _analyte_of(kind, analyte):
    return analyte if kind in AS_RECORDED else qc_analyte(analyte)


def key(kind, injection, analyte):
    return "%s|%s|%s" % (kind, injection or "", _analyte_of(kind, analyte) or "")


def term(symbol, label, value, unit="", source=None):
    return {"symbol": symbol, "label": label, "value": value, "unit": unit or "",
            "source": source or {}}


# What every symbol a working shows means: the one wording of each term,
# keyed by its meaning, as (symbol, words). A symbol may mean one thing in
# one working and another elsewhere (R is the response ratio of a result and
# the recovery of a QC check), never two things in one working. Every
# symbol a formula or a step names has its row (tests/test_working_terms.py);
# a setting that is off takes no part and has none. "{...}" is filled from
# the run.
TERMS = {
    # a result's working from the raw data
    "peak_area": ("A", "area of the peak"),
    "member_area": ("A_{n}", "area of {name}"),
    "std_area": ("A_IS", "area of {name}, its labelled standard"),
    "std_mean": ("A_IS", "mean of its members' areas, {names}"),
    "linked_is_area": ("A_IS", "area of {name}, the internal standard {std} is linked to"),
    "ratio": ("R", "response ratio: the peak's area over its standard's, A ÷ {std}"),
    "ratio_linked": ("R", "linked response ratio: A × A_IS ÷ A_sur, the surrogate's and the internal "
                          "standard's levels in the slope"),
    "slope": ("m", "slope of this run's curve: {curve}"),
    "intercept": ("b", "intercept of this run's curve"),
    "quad_x2": ("a", "x² term of this run's curve: {curve}"),
    "quad_x": ("m", "x term of this run's curve"),
    "curve_conc": ("C", "concentration read on this run's curve, where it rises, for the ratio R"),
    "fit_area": ("A_fit", "area of the fitted peak reported: {shape}, peak {n} of the fit"),
    "fit_ci": ("CI95", "95 % interval of the fitted area: the middle 95 % of the area over {resamples} refits "
                       "with the fit's residuals resampled"),
    "fit_residual": ("residual", "RMS of what the fit leaves over the fitted span"),
    "fit_noise": ("noise", "the trace's baseline noise, as its signal-to-noise is read; the fit leaves {times} "
                           "times it"),
    # a labelled standard's recovery on the standard it is linked to
    "salt_recovery": ("f_salt", "salt factor of {name}: its stated amounts as acid, found and spiked alike"),
    "found": ("C_found", "amount found on {name}, its internal standard"),
    "spiked": ("C_spiked", "{words}"),
    "sur_recovery": ("Rec", "recovery: the amount found over the amount spiked, × 100"),
    "sur_exported": ("Rec", "recovery reported by the instrument for the labelled standard"),
    # how a native was quantified (a setting that is on)
    "lrr_raw": ("LRR", "linked response ratio on, the method's setting: read on A × A_IS ÷ A_sur, A_IS the "
                       "area of {is_name}, the internal standard {std} is linked to"),
    "lrr_exported": ("LRR", "linked response ratio {mode}, the method's setting; the instrument quantified it "
                            "on {std} and the LIMS recomputes nothing"),
    # a result from its reading to the value reported
    "c0_raw": ("c₀", "concentration this LIMS calculated from the raw data"),
    "c0_imported": ("c₀", "concentration the instrument reported"),
    "isomer": ("c_{n}", "{name} as the instrument reported it"),
    "salt": ("f_salt", "salt factor, for the counter-ion"),
    "matrix_factor": ("f_m", "matrix or per-sample factor: sample amount and final volume"),
    "dilution": ("d", "dilution fold, from the extraction record"),
    "dilution_reading": ("c_dil", "the dilution's reading, before its fold"),
    "blank_subtracted": ("c_blank", "method blank subtracted"),
    "blank_lod": ("c_blank", "the method blank's result, at or above the sample's: the result is < LOD"),
    "rl": ("RL", "reporting limit on the sample basis"),
    "result": ("c", "the result on the sample basis"),
    "rounded": ("round(c)", "the result rounded by the method's rule: {n} significant figures, {rule}"),
    # the value reported with its qualifier, c (<qualifier>)
    "q_BLoQ": ("c (BLoQ)", "below the limit of quantitation, reported as BLoQ: the rounded result is under "
                           "the LOQ it was compared with, {loq}"),
    "q_BLoQ_row": ("c (BLoQ)", "below the limit of quantitation, reported as BLoQ: the result is under the "
                               "instrument row's own limit it was compared with, {loq}, the method having no RL "
                               "for it"),
    "q_BLoQ_instrument": ("c (BLoQ)", "below the limit of quantitation, reported as BLoQ: the instrument wrote "
                                      "BLoQ and gave no number"),
    "q_BLoQ_as_written": ("c (BLoQ)", "below the limit of quantitation, reported as BLoQ as the instrument wrote "
                                      "it: the method has no RL for it to compare with"),
    "q_ALoQ": ("c (ALoQ)", "above the top calibrator, reported as ALoQ: no number within the calibration range"),
    "q_N.D.": ("c (N.D.)", "not detected, reported as N.D.: no number for it"),
    "q_< LOD": ("c (< LOD)", "reported as < LOD: the method blank reads at or above the sample"),
    "q_N.C.": ("c (N.C.)", "not calculated, reported as N.C.: no isotope standard quantifies it"),
    "q_N.Q.": ("c (N.Q.)", "not quantified, reported as N.Q.: its isotope standard's peak was deleted"),
    "q_other": ("c ({q})", "reported as {q}"),
    # the run's checks
    "is_pct": ("R", "this injection's area as a percentage of the calibrators' mean"),
    "is_area": ("A", "area of the labelled standard in this injection"),
    "is_mean": ("Ā", "mean area over the {n} calibrators"),
    "is_window": ("W", "the method's response window"),
    "rt": ("RT", "retention time in this injection"),
    "rt_mean": ("RT̄", "mean retention time over the {n} calibrators"),
    "rt_dev": ("Δ", "deviation"),
    "rt_tol": ("T", "the method's retention-time tolerance"),
    "ion": ("ratio", "qualifier ÷ quantifier response: the export's ion ratio, else the two responses"),
    "ion_expected": ("ratio̅", "expected ratio: the export's, else the mean over {n} calibrators"),
    "ion_pct": ("%", "of the expected ratio"),
    "ion_tol": ("T", "the method's ion-ratio tolerance"),
    "cal_dev": ("D", "deviation of the calibrator from its level"),
    "cal_found": ("C", "calculated concentration of the calibrator"),
    "cal_level": ("E", "expected concentration of the level"),
    "cal_limit": ("L", "the method's {which} deviation limit"),
    "ccv_rec": ("R", "recovery of the check standard"),
    "ccv_found": ("C", "calculated concentration"),
    "ccv_level": ("E", "the level's expected concentration"),
    "ccv_window": ("W", "the method's {kind} window"),
    "dil_choice": ("DR", "a dilution's recovery: its own, {how}"),
    "dil_fold": ("DF", "the dilution's fold, from the extraction record"),
    "sur_window": ("W", "the method's surrogate window{guidance}"),
    "spike_rec": ("R", "recovery of the spike"),
    "fortified": ("F", "fortified {what} result"),
    "unfortified": ("U", "unfortified parent result, 0 when not detected"),
    "lfsm_unfortified": ("U", "the LFSM's unfortified result"),
    "spike": ("S", "spike added, from the extraction record{level}"),
    "lfsm_spike": ("S", "the LFSM's spike"),
    "spike_window": ("W", "the recovery window at this level"),
    "rpd": ("RPD", "relative percent difference of the two results"),
    "lfsm_conc": ("a", "LFSM concentration"),
    "lfsmd_conc": ("b", "LFSMD concentration"),
    "rpd_window": ("W", "the RPD limit at this level"),
    "lcs_rec": ("R", "recovery of the fortified sample"),
    "lcs_found": ("C", "measured concentration"),
    "lcs_spike": ("S", "{what}"),
    "named_window": ("W", "{basis}"),
    "dup_parent": ("c₁", "parent sample result"),
    "dup_dup": ("c₂", "duplicate result"),
    "blank_conc": ("C", "blank result as reported, rounded"),
    "blank_x": ("x", "the method's blank limit, in multiples of the RL"),
    "blank_rl": ("RL", "the reporting limit"),
    # the amount a spiked QC sample was spiked with, per amount of sample
    "spk_result": ("C", "amount spiked per amount of sample, in the reporting unit"),
    "spk_conc": ("C_spk", "concentration of the spiking standard"),
    "spk_volume": ("V_spk", "volume of standard added"),
    "spk_salt": ("f_salt", "salt adjustment factor, stating the amount as the acid"),
    "spk_amount": ("m_s", "sample amount"),
}


def defined(meaning, value=None, unit="", source=None, symbol=None, **words):
    """The term of one meaning (TERMS): its symbol (or the one given, as a
    composite's A_1 or a standard's A_sur), its words filled from the run."""
    sym, text = TERMS[meaning]
    return term(symbol or sym.format(**words), text.format(**words), value, unit, source)


def peak_text(peak):
    """A raw row's peak as one line: where it was integrated, over which
    baseline, its area and how it was measured, and the settings."""
    rev = "(settings %s)" % (peak.get("settings_revision") or "not recorded")
    lo, hi = (peak.get("window") or [None, None])[:2]
    if peak.get("area") is None:
        sn = peak.get("sn")
        return "no peak in %.2f–%.2f min%s %s" % (
            lo, hi, " (signal-to-noise %.1f)" % sn if isinstance(sn, (int, float)) else "", rev)
    b0, b1 = peak.get("base_start"), peak.get("base_end")
    base = ("a flat baseline at {0:,.0f}".format(b0) if b0 == b1
            else "a straight baseline from {0:,.0f} to {1:,.0f}".format(b0, b1))
    text = "apex %.2f min; integrated %.2f–%.2f min over %s; area %s by %s %s" % (
        peak["apex"], peak["start"], peak["end"], base, "{0:,.0f}".format(peak["area"]),
        peak.get("area_method") or "", rev)
    # a change applied to every injection names itself: on the quantifier
    # and on each qualifier whose peak it made
    changes = ([processing_text(peak["processing"])] if peak.get("processing") else []) + [
        "qualifier %s %s" % (label, processing_text(p))
        for label, p in sorted((peak.get("qual_processing") or {}).items())]
    return "; ".join([text] + changes)


def processing_text(change):
    """A processing change in words: "processed for all injections:
    perpendicular drop, -0.06 to +0.09 min from the apex (by AN1, <when>)";
    a fit in raw_review.fit_processing_text's words, the list's: "fitted
    for all injections: EMG, 2 peaks, from 4.05 to 4.45 min, placed from
    the expected time 4.20 min (by AN1, <when>)"."""
    from .addon import load
    review = load("raw_review")
    who = ", ".join(x for x in (change.get("by"), change.get("at")) if x)
    if change.get("kind") == "fit":
        text = review.fit_processing_text(change)
    else:
        text = "processed for all injections: %s, %+.2f to %+.2f min from the apex" % (
            review.line_text(change.get("baseline")), change["start_offset"], change["end_offset"])
    return text + (" (by %s)" % who if who else "")


def raw_terms(row):
    """(terms, steps) of a value the LIMS calculated from raw data: the
    peak's area over its labelled standard's, read on this run's curve;
    ([], []) for an imported value."""
    derived = getattr(row, "derived_from", "") or ""
    if not derived.startswith("raw:"):
        return [], []
    record = json.loads(derived[len("raw:"):]) or {}
    quant = record.get("quant") or {}
    curve = quant.get("curve") or {}
    if curve.get("quadratic") and quant.get("ratio") is not None:
        terms, steps = _quadratic_terms(row, quant, curve)
        return terms + fit_terms(record), steps
    if quant.get("ratio") is None or not curve.get("slope"):
        return [], []
    terms = _area_terms(row, quant) + [_ratio_term(quant)] + fit_terms(record)
    terms += [defined("slope", curve.get("slope"), "", {"computed": True}, curve=_curve_words(curve)),
              defined("intercept", curve.get("intercept"), "", {"computed": True})]
    steps = _mean_steps(quant) + [
             _ratio_step(quant),
             {"label": "read on this run's curve", "expression": "(R − b) ÷ m",
              "value": (quant["ratio"] - (curve.get("intercept") or 0.0)) / curve["slope"]}]
    return terms, steps


def fit_terms(record):
    """The terms of a peak separated by a fit of overlapping peaks (its
    record's "fit"): the fitted area reported; its 95 % interval, the
    middle 95 % of the area over the fit refitted with its own residuals
    resampled; the RMS of what the fit leaves over the fitted span and the
    trace's baseline noise it is judged against (the method's largest fit
    residual is a multiple of it); [] for any other peak."""
    fit = (record or {}).get("fit")
    if not isinstance(fit, dict):
        return []
    from .addon import load
    review = load("raw_review")
    comps = fit.get("components") or []
    pick = fit.get("pick")
    comp = comps[pick] if isinstance(pick, int) and 0 <= pick < len(comps) else {}
    shape = review.fit_words(fit.get("shape"), len(comps))
    src = {"record": "fit"}
    return [defined("fit_area", comp.get("area"), "counts", src, shape=shape,
                    n=(pick if isinstance(pick, int) else 0) + 1),
            defined("fit_ci", fit.get("ci"), "counts", src, resamples=fit.get("resamples") or "its"),
            defined("fit_residual", fit.get("residual_rms"), "counts", src),
            defined("fit_noise", fit.get("noise"), "counts", src,
                    times=("%.2f" % fit["noise_multiple"] if isinstance(fit.get("noise_multiple"), float)
                           else "an unknown number of"))]


def _members(quant):
    return [m for m in quant.get("members") or [] if isinstance(m, dict)]


def _area_terms(row, quant):
    """The peak's area and its standard's: a composite names each member's
    area in this injection, then their mean (the members are stored with the
    record, so it names them after the composite is edited or removed).
    Under the linked response ratio the standard is the surrogate (A_sur)
    and the internal standard it is linked to gives A_IS."""
    members = _members(quant)
    linked = quant.get("linked") or {}
    std = "A_sur" if linked else "A_IS"
    terms = [defined("peak_area", getattr(row, "response", None), "counts", src_row(row, "response"))]
    if members:
        terms += [defined("member_area", m.get("area"), "counts", {"computed": True}, symbol="A_%d" % (i + 1),
                          name=m.get("kw") or "") for i, m in enumerate(members)]
        terms.append(defined("std_mean", quant.get("is_area"), "counts", {"computed": True}, symbol=std,
                             names=_mean_of(m.get("kw") for m in members)))
    else:
        terms.append(defined("std_area", quant.get("is_area"), "counts", {"computed": True}, symbol=std,
                             name=quant.get("is") or ""))
    if linked:
        terms.append(defined("linked_is_area", linked.get("is_area"), "counts", {"computed": True},
                             name=linked.get("is") or "", std=quant.get("is") or ""))
    return terms


def _ratio_term(quant):
    """R, the response ratio every reading on the curve starts from."""
    if quant.get("linked"):
        return defined("ratio_linked", quant.get("ratio"), "", {"computed": True})
    return defined("ratio", quant.get("ratio"), "", {"computed": True}, std="A_IS")


def _curve_words(curve):
    return "%s, %s, origin %s, r² %s" % (curve.get("kind"), curve.get("weighting"), curve.get("origin"),
                                         curve.get("r2"))


def _ratio_step(quant):
    """R = A / A_IS, or, linked, R = A x A_IS / A_sur: C_sur and C_IS are one
    level in every injection, so they fold into the curve's slope."""
    if quant.get("linked"):
        return {"label": "linked response ratio: the surrogate's and the internal standard's levels are one "
                         "level in every injection, so their ratio is in the slope",
                "expression": "R = A × A_IS ÷ A_sur", "value": quant.get("ratio")}
    return {"label": "response ratio", "expression": "R = A ÷ A_IS", "value": quant.get("ratio")}


def _mean_steps(quant):
    """A composite's mean of its members' areas, as the first step."""
    members = _members(quant)
    if not members:
        return []
    return [{"label": "mean of the members' areas",
             "expression": "%s = (%s) ÷ %d" % ("A_sur" if quant.get("linked") else "A_IS",
                                                " + ".join("A_%d" % (i + 1) for i in range(len(members))),
                                                  len(members)),
             "value": quant.get("is_area")}]


def _quant_of(row):
    derived = getattr(row, "derived_from", "") or "" if row is not None else ""
    if not derived.startswith("raw:"):
        return {}
    return (json.loads(derived[len("raw:"):]) or {}).get("quant") or {}


def _sur_name(kw):
    """A labelled standard's name as its rows (and its SUR record) carry it."""
    try:
        from .analyte_alias import labelled_display_name
        return labelled_display_name(kw) or kw
    except Exception:                                       # noqa: BLE001
        return kw


SPIKED_FROM = {"spiked_conc": "the amount the run record states was added",
               "expected_conc": "the check standard's stated concentration",
               "calibrators": "the calibrators' level of it, the level every sample is spiked to"}
def recovery_terms(row):
    """(terms, steps) of a raw labelled standard's recovery on the standard
    it is linked to: the found amount's own readout (raw_terms), then
    R = C_found / C_spiked x 100; ([], []) when the row has none."""
    quant = _quant_of(row)
    rec = quant.get("recovery") or {}
    if rec.get("pct") is None:
        return [], []
    terms, steps = raw_terms(row)
    if quant.get("salt"):
        # both amounts are the acid form: the stated ones times the factor
        terms = terms + [defined("salt_recovery", quant.get("salt"), "", {"computed": True},
                                 name=getattr(row, "compound_name", "") or "")]
    terms = terms + [
        defined("found", rec.get("found"), getattr(row, "conc_units", "") or "", {"computed": True},
                name=rec.get("is") or ""),
        defined("spiked", rec.get("spiked"), getattr(row, "conc_units", "") or "", {"run_record": "injections[%s].%s" % (
                getattr(row, "injection_name", "") or "", rec.get("from") or "")},
                words=SPIKED_FROM.get(rec.get("from"), "amount added")),
        defined("sur_recovery", rec.get("pct"), "%", {"computed": True})]
    steps = steps + [{"label": "recovery on %s" % (rec.get("is") or "its internal standard"),
                      "expression": "Rec = C_found ÷ C_spiked × 100", "value": rec.get("pct")}]
    return terms, steps


def linked_terms(row):
    """(terms, steps) naming how a native was quantified on a surrogate
    with the method's linked response ratio on: an export's number is the
    instrument's and the LIMS recomputes nothing; a raw result whose linked
    ratio could not be formed is held, saying why. A setting that is off,
    and a standard it does not apply to (an injection standard), take no
    part in the working and name no term."""
    of = getattr(row, "quantified_on", None) or {}
    mode = getattr(row, "linked_ratio", "") or ""
    if of.get("role") == "injection_is" or not mode:
        return [], []
    held = getattr(row, "ratio_held", "") or ""
    steps = [{"label": "held: " + held, "expression": "no number", "value": None}] if held else []
    if mode != "on":
        return [], steps
    if not (getattr(row, "derived_from", "") or "").startswith("raw:"):
        t = defined("lrr_exported", mode, "", {"profile_key": "linked_response_ratio"}, mode=mode,
                    std=of.get("standard") or "its surrogate")
    else:
        linked = _quant_of(row).get("linked") or {}
        t = defined("lrr_raw", mode, "", {"profile_key": "linked_response_ratio"},
                    is_name=linked.get("is") or "its internal standard", std=of.get("standard") or "its surrogate")
    return [t], steps


def _quadratic_terms(row, quant, curve):
    """A value read on a quadratic curve: the curve's three terms, and its
    reading on the rising branch, or that the ratio has none there."""
    from .addon import load
    reading = (quant.get("below_reading") if quant.get("below")
               else load("quant_fit").concentration(curve, quant["ratio"]))
    terms = _area_terms(row, quant) + [
             _ratio_term(quant),
             defined("quad_x2", curve.get("quadratic"), "", {"computed": True}, curve=_curve_words(curve)),
             defined("quad_x", curve.get("slope"), "", {"computed": True}),
             defined("intercept", curve.get("intercept"), "", {"computed": True}),
             defined("curve_conc", reading, "", {"computed": True})]
    steps = _mean_steps(quant) + [_ratio_step(quant)]
    if quant.get("below"):
        # a sample below the lowest calibrator: its reading on the rising
        # branch, a number only at or above the MDL (pipeline.raw_below_mdl)
        mdl = (" (the MDL %g on the sample basis)" % quant["mdl"]) if quant.get("mdl") is not None else ""
        steps.append({"label": "%s; %s%s" % (quant["below"], quant.get("below_mdl") or "no number", mdl),
                      "expression": "a·C² + m·C + b = R", "value": quant.get("below_reading")})
        return terms, steps
    steps.append({"label": ("read on this run's curve, where it rises" if not quant.get("no_reading")
                            else "no reading: " + quant["no_reading"]),
                  "expression": "a·C² + m·C + b = R", "value": reading})
    return terms, steps


def _mean_of(names):
    """"Mean of A and B", as the composite is named (composite_standards)."""
    from .addon import load
    return load("composite_standards").name_of(list(names))


def src_row(row, column):
    """A cell of an imported row: the file and line it was read from; a row
    integrated from raw data names its peak instead of a line."""
    if row is None:
        return {}
    derived = getattr(row, "derived_from", "") or ""
    out = {"file": getattr(row, "source_file", "") or "", "line": getattr(row, "source_row", None),
           "injection": getattr(row, "injection_name", "") or "",
           "compound": getattr(row, "compound_name", "") or "", "column": column,
           "derived_from": derived}
    if derived.startswith("raw:"):
        out["peak"] = peak_text(json.loads(derived[len("raw:"):]))
    return out


def src_profile(method_id, path, label=""):
    return {"profile": method_id or "", "key": path, "label": label}


def src_record(kind, injection, analyte):
    """A term that is itself a recorded value (the LFSMD RPD uses the LFSM recovery)."""
    return {"record": key(kind, injection, analyte)}


def src_extraction(path):
    return {"extraction": path}


def _spike_source(batch, injection, analyte):
    """Where a recovery's spike came from: its spiked-amount record (SPK)
    when spike_amount supplied it, else the extraction record's row."""
    from .spike_amount import working_of
    if working_of(batch, injection, analyte):
        return src_record("SPK", injection, analyte)
    return src_extraction("spikes[%s]" % injection)


def record(batch, kind, injection, analyte, value, formula, terms, unit="", verdict="",
           steps=None, rule=None, value_text=""):
    """Append one record to batch.provenance (replacing one of the same key)."""
    recs = getattr(batch, "provenance", None)
    if recs is None:
        recs = batch.provenance = []
    k = key(kind, injection, analyte)
    rec = {"key": k, "kind": kind, "injection": injection or "",
           "analyte": _analyte_of(kind, analyte) or "",
           "value": value, "value_text": value_text or "", "unit": unit or "", "verdict": verdict or "",
           "formula": formula, "terms": list(terms or []), "steps": list(steps or []),
           "rule": dict(rule or {})}
    for i, old in enumerate(recs):
        if old["key"] == k:
            recs[i] = rec
            return rec
    recs.append(rec)
    return rec


def _window(w):
    w = w or {}
    return {k: w.get(k) for k in ("lo", "hi", "basis") if w.get(k) is not None}


def _range_text(w):
    """A check's window as its W term reads: "65–135" (both ends), "≤ 30"
    (a limit alone), "" for none set."""
    lo, hi = (w or {}).get("lo"), (w or {}).get("hi")
    if lo is not None and hi is not None:
        return "%g–%g" % (lo, hi)
    if hi is not None:
        return "≤ %g" % hi
    return "≥ %g" % lo if lo is not None else ""


def _verdict(flag):
    return "outside" if flag else "within"


def _rows_by(batch):
    by = {}
    for r in getattr(batch, "injections", None) or []:
        by[(r.injection_name, r.compound_name)] = r
    return by


def _calibrators(rows, compound):
    return [r for r in rows if r.compound_name == compound and r.included_in_cal]


# ── the run's checks ─────────────────────────────────────────────────────────

def record_run(batch, rows, profile, matrix):
    """Records for every judged QC value of the run, from the result objects
    auto_evaluate collected. Called once at the end of auto_evaluate."""
    by = _rows_by(batch)
    method = getattr(batch, "method_id", "") or ""
    m = matrix or ""

    for res in getattr(batch, "is_results", None) or []:
        row = by.get((res.injection_name, res.is_compound))
        cals = _calibrators(rows, res.is_compound)
        pct = res.pct_from_cal * 100.0 if res.pct_from_cal is not None else None
        terms = [defined("is_pct", pct, "%", {"computed": True}),
                 defined("is_area", res.response, "counts",
                         src_row(row, "is_response" if row is not None and row.is_response is not None else "response")),
                 defined("is_mean", res.average_response, "counts", {"rows": [src_row(c, "response") for c in cals]},
                         n=len(cals))]
        if res.configured:
            terms.append(defined("is_window", "%s–%s %%" % (res.window_min, res.window_max), "",
                                 src_profile(method, "is_response", res.std_role or "")))
        record(batch, "IS", res.concat_id or res.injection_name, res.is_compound, pct, "R = A ÷ Ā × 100", terms, "%",
               _verdict(res.flag) if res.configured else "no criterion",
               rule={"text": res.flag.issue if res.flag else "", "judged": res.judged_pct,
                     "window": [res.window_min, res.window_max] if res.configured else None})

    for res in getattr(batch, "rt_results", None) or []:
        row = by.get((res.injection_name, res.analyte))
        cals = _calibrators(rows, res.analyte)
        dev = res.pct_deviation * 100.0 if res.pct_deviation is not None else None
        record(batch, "RT", res.concat_id or res.injection_name, res.analyte, res.observed_rt,
               "Δ = (RT ÷ RT̄ − 1) × 100", [
                   defined("rt", res.observed_rt, "min", src_row(row, "rt")),
                   defined("rt_mean", res.average_rt, "min", {"rows": [src_row(c, "rt") for c in cals]}, n=len(cals)),
                   defined("rt_dev", dev, "%", {"computed": True}),
                   defined("rt_tol", "", "", src_profile(method, "rt_tolerance"))],
               "min", _verdict(res.flag), rule={"text": res.flag.issue if res.flag else ""})

    for res in getattr(batch, "qual_quan_results", None) or []:
        row = by.get((res.injection_name, res.analyte))
        cals = _calibrators(rows, res.analyte)
        pct = res.pct_of_cal * 100.0 if res.pct_of_cal is not None else None
        record(batch, "ION", res.concat_id or res.injection_name, res.analyte, res.response_ratio,
               "ratio ÷ ratio̅ × 100", [
                   defined("ion", res.response_ratio, "", src_row(row, "ion_ratios")),
                   defined("ion_expected", res.avg_response_ratio, "", {"rows": [src_row(c, "ion_ratios") for c in cals],
                                                                        "column": "expected_ion_ratios"}, n=len(cals)),
                   defined("ion_pct", pct, "%", {"computed": True}),
                   defined("ion_tol", "", "%", src_profile(method, "ion_ratio_tol_pct"))],
               # each qualifier's observed and expected ratio and its source,
               # kept in the rule so the stored record carries them (the
               # Raw Data card reads them back)
               "", _verdict(res.flag), rule={"text": res.flag.issue if res.flag else "",
                                             "ions": list(getattr(res, "ions", None) or [])})

    for res in getattr(batch, "cal_results", None) or []:
        row = by.get((res.injection_name, res.analyte))
        exp = getattr(row, "expected_conc", None) if row is not None else None
        pct = res.pct_deviation * 100.0 if res.pct_deviation is not None else None
        record(batch, "CAL", res.concat_id or res.injection_name, res.analyte, pct, "D = (C − E) ÷ E × 100", [
                   defined("cal_dev", pct, "%", {"computed": True}),
                   defined("cal_found", res.calculated_conc, "", src_row(row, "calc_conc")),
                   defined("cal_level", exp, "", src_row(row, "expected_conc")),
                   defined("cal_limit", res.limit, "%", src_profile(method, "calibration.point_deviation"),
                           which="lowest-level" if res.lowest else "point")],
               "%", _verdict(res.flag), rule={"text": res.flag.issue if res.flag else ""})

    for d in getattr(batch, "ccv_results", None) or []:
        inj = d.get("injection_name") or (d.get("concat_id") or "").split("|")[0]
        kind = "ICV" if (d.get("qc_type") or "").upper() in ("ICV", "QCS") else "CCV"
        row = by.get((inj, d.get("analyte")))
        record(batch, kind, d.get("concat_id") or inj, d.get("analyte"), d.get("recovery"), "R = C ÷ E × 100", [
                   defined("ccv_rec", d.get("recovery"), "%", {"computed": True}),
                   defined("ccv_found", d.get("calculated"), "", src_row(row, "calc_conc")),
                   defined("ccv_level", d.get("expected"), "", src_row(row, "expected_conc")),
                   defined("ccv_window", "", "%", src_profile(method, "ccv.recovery" if kind == "CCV" else "icv.deviation"),
                           kind=kind)],
               "%", "within" if d.get("passed") else "outside", rule={"text": d.get("issue") or ""})

    for e in getattr(batch, "surrogate_results", None) or []:
        inj, comp = e.get("injection_name"), e.get("compound")
        row = by.get((inj, comp))
        # a raw run's recovery is this LIMS's own: its amounts and readout
        terms, steps = recovery_terms(row)
        formula = "Rec = C_found ÷ C_spiked × 100, judged rounded" if terms else "Rec (as exported), judged rounded"
        if not terms:
            terms = [defined("sur_exported", e.get("measured", e.get("value")), "%", src_row(row, "pct_recovery_is"))]
        if e.get("dilution"):
            # a diluted field sample's recovery, taken as the method chose
            terms.append(defined("dil_choice", e.get("dilution"), "", {"profile_key": "dilution_recovery"},
                                 how="corrected for its fold" if e.get("fold") else "as measured"))
            if e.get("fold"):
                terms.append(defined("dil_fold", e.get("fold"), "", src_extraction("dilutions[%s]" % inj)))
                steps = list(steps) + [{"label": "corrected for the dilution's fold", "expression": "Rec × DF",
                                        "value": e.get("value")}]
        if e.get("window_min") is not None:
            terms.append(defined("sur_window", "%s–%s %%" % (e.get("window_min"), e.get("window_max")), "",
                                 src_profile(method, "qc_acceptance.SUR", e.get("std_role") or ""),
                                 guidance=", as guidance" if e.get("guidance") else ""))
        record(batch, "SUR", inj, comp, e.get("value"), formula, terms, "%",
               e.get("status") or "", steps=steps,
               rule={"judged": e.get("judged"), "guidance": bool(e.get("guidance"))})

    spikes = getattr(batch, "spikes", None) or {}
    for res in getattr(batch, "lfsm_results", None) or []:
        frow = by.get((res.lfsm_injection, res.analyte))
        urow = by.get((res.parent_injection, res.analyte))
        ped = spikes.get(res.lfsm_injection) or {}
        record(batch, "LFSM", res.lfsm_injection, res.analyte, res.recovery_pct,
               "R = (F − U) ÷ S × 100", [
                   defined("spike_rec", res.recovery_pct, "%", {"computed": True}),
                   defined("fortified", res.fortified_conc, "", src_row(frow, "calc_conc"), what="sample"),
                   defined("unfortified", res.unfortified_conc, "", src_row(urow, "calc_conc")),
                   defined("spike", res.spike_value_ppt, "", _spike_source(batch, res.lfsm_injection, res.analyte),
                           level=", level %s" % ped.get("level") if ped.get("level") else ""),
                   defined("spike_window", _range_text(res.window), "%", src_profile(method, "qc_acceptance.LFSM.tiers"))],
               "%", _verdict(res.flag), rule=dict(_window(res.window), text=res.flag.issue if res.flag else ""))

    for res in getattr(batch, "lfsmd_results", None) or []:
        drow = by.get((res.lfsmd_injection, res.analyte))
        # an RPD not judged has no value to trace
        if getattr(res, "rpd_judged", True):
            record(batch, "LFSMD", res.lfsmd_injection, res.analyte, res.rpd_pct,
                   "RPD = |a − b| ÷ ((a + b) ÷ 2) × 100, of the two concentrations", [
                       defined("rpd", res.rpd_pct, "%", {"computed": True}),
                       defined("lfsm_conc", res.conc_lfsm, "", src_record("LFSM", res.lfsm_injection, res.analyte)),
                       defined("lfsmd_conc", res.conc_lfsmd, "", src_row(drow, "calc_conc")),
                       defined("rpd_window", _range_text(res.window), "%", src_profile(method, "qc_acceptance.LFSMD.tiers"))],
                   "%", _verdict(res.flag), rule=dict(_window(res.window), text=res.flag.issue if res.flag else ""))
        if getattr(res, "recovery_judged", False):
            record(batch, "LFSMD_REC", res.lfsmd_injection, res.analyte, res.recovery_lfsmd,
                   "R = (F − U) ÷ S × 100 (the duplicate, at the LFSM's spike)", [
                       defined("spike_rec", res.recovery_lfsmd, "%", {"computed": True}),
                       defined("fortified", None, "", src_row(drow, "calc_conc"), what="duplicate"),
                       defined("lfsm_unfortified", None, "", src_record("LFSM", res.lfsm_injection, res.analyte)),
                       defined("lfsm_spike", None, "", src_record("LFSM", res.lfsm_injection, res.analyte))],
                   "%", _verdict(res.recovery_flag),
                   rule=dict(_window(res.recovery_window), text=res.recovery_flag.issue if res.recovery_flag else ""))

    for d in getattr(batch, "lcs_results", None) or []:
        inj, an = d.get("injection_name"), d.get("analyte")
        row = by.get((inj, an))
        record(batch, d.get("qc_type") or "LFB", inj, an, d.get("recovery"), "R = C ÷ S × 100", [
                   defined("lcs_rec", d.get("recovery"), "%", {"computed": True}),
                   defined("lcs_found", reported_conc(row) if row is not None else None, "", src_row(row, "calc_conc")),
                   defined("lcs_spike", d.get("spike"), d.get("spike_unit") or "", _spike_source(batch, inj, an),
                           what="the lot's reference value" if d.get("qc_type") == "MxB"
                           else "spike added, from the extraction record, else the method's level"),
                   defined("named_window", "%s–%s" % (d.get("lo"), d.get("hi")), "%",
                           src_profile(method, "qc_acceptance.%s.tiers" % (d.get("qc_type") or "LFB")),
                           basis=d.get("basis") or "the recovery window")],
               "%", "within" if d.get("passed") else "outside", rule={"text": d.get("issue") or ""})

    for d in getattr(batch, "dup_results", None) or []:
        inj, an = d.get("injection_name"), d.get("analyte")
        r1, r2 = by.get((d.get("parent"), an)), by.get((inj, an))
        record(batch, "DUP", inj, an, d.get("rpd"), "RPD = |c₁ − c₂| ÷ ((c₁ + c₂) ÷ 2) × 100", [
                   defined("rpd", d.get("rpd"), "%", {"computed": True}),
                   defined("dup_parent", reported_conc(r1) if r1 is not None else None, "", src_row(r1, "calc_conc")),
                   defined("dup_dup", reported_conc(r2) if r2 is not None else None, "", src_row(r2, "calc_conc")),
                   defined("named_window", "%s–%s" % (d.get("lo"), d.get("hi")), "%", src_profile(method, "qc_acceptance.Dup"),
                           basis=d.get("basis") or "the RPD limit")],
               "%", "within" if d.get("passed") else "outside", rule={"text": d.get("issue") or ""})

    failed = set((f.injection_name, f.analyte) for f in (getattr(batch, "qc_flags", None) or [])
                 if getattr(f, "check_kind", "") == "blank")
    for (inj, an), lim in (getattr(batch, "blank_limits", None) or {}).items():
        row = by.get((inj, an))
        record(batch, "BLANK", inj, an, lim.get("value"), "C ≤ x × RL", [
                   defined("blank_conc", lim.get("value"), lim.get("unit") or "", src_row(row, "calc_conc")),
                   defined("blank_x", lim.get("x_rl"), "", src_profile(method, "qc_acceptance.blank_limits")),
                   defined("blank_rl", (lim.get("limit") / lim.get("x_rl"))
                           if lim.get("limit") is not None and lim.get("x_rl") else None, lim.get("unit") or "",
                           src_profile(method, "reporting_limits"))],
               lim.get("unit") or "", "outside" if (inj, an) in failed else "within",
               rule=dict({"limit": lim.get("limit"), "fails_at_limit": bool(lim.get("at_limit")),
                          "covers": list(lim.get("covers") or [])},
                         # the % of sample rule, where the method sets one
                         **({"pct_of_sample": lim.get("pct_of_sample"),
                             "sample_basis": lim.get("sample_basis"),
                             "pct_limit": lim.get("pct_limit"),
                             "affects": list(lim.get("affects") or [])}
                            if lim.get("pct_of_sample") is not None else {})))
    # the spiked amounts; the run queue records them again on their own,
    # so a failure above never drops them (record_spiked replaces by key)
    record_spiked(batch, m)
    return getattr(batch, "provenance", None) or []


SPIKED_FORMULA = "C = C_spk × V_spk → × f_salt → ÷ m_s"
RECORDED_FORMULA = "C = S"


def record_spiked(batch, matrix):
    """A record per spiked QC sample (LFSM, LFSMD, LFB, LCS) and analyte: the
    spike its recovery was judged against (spike_amount: worked out from
    the extraction log, else the recorded spike, said so), and for an
    analyte of its lot no recovery judged, the spike as the log gives it.
    A term the log does not hold is shown without a value."""
    from .analyte_alias import keyword_for
    from .spike_amount import worked, working_of
    method = getattr(batch, "method_id", "") or ""
    spikes = getattr(batch, "spikes", None) or {}
    used = getattr(batch, "spike_used", None) or {}
    names = {}
    for (inj, analyte) in used:
        names.setdefault(inj, []).append(analyte)
    for inj, entry in spikes.items():
        have = set(keyword_for(a) or a for a in names.get(inj, []))
        for a in sorted((entry or {}).get("lot_conc") or {}):
            if (keyword_for(a) or a) not in have:
                names.setdefault(inj, []).append(a)
    for inj in sorted(names):
        for analyte in sorted(names[inj]):
            w = working_of(batch, inj, analyte) or worked(batch, inj, analyte)
            if w is None:
                continue
            if w.get("from") == "lfsm":
                _record_recorded_spike(batch, inj, analyte, w, LFSM_NOTE % w.get("lfsm", ""))
                continue
            if w.get("from") == "record":
                _record_recorded_spike(batch, inj, analyte, w)
                continue
            _record_worked_spike(batch, method, inj, analyte, w)
    # an analyte outside the spike a sample was given: not spiked, not judged
    for inj, analyte in sorted(getattr(batch, "not_spiked", None) or ()):
        record(batch, "SPK", inj, analyte, None, "—", [], "", "",
               rule={"from": "not_spiked", "text": NOT_SPIKED_NOTE})


def _record_worked_spike(batch, method, inj, analyte, w):
    lot, unit = w.get("lot") or "", w.get("unit") or ""
    if w.get("basis") == "acid":
        salt_src = src_extraction("lot %s states %s as the acid" % (lot, analyte))
    elif w.get("has_salt"):
        salt_src = src_profile(method, "salt_adjustment_factors.%s" % analyte)
    else:
        salt_src = src_profile(method, "salt_adjustment_factors", "none for %s, factor 1" % analyte)
    value = w.get("value")
    terms = [defined("spk_result", value, unit, {"computed": True}),
             defined("spk_conc", w.get("conc"), "ng/mL", src_extraction("spike lot %s" % lot)),
             defined("spk_volume", w.get("volume"), "µL", src_extraction("members[%s].spike_volume_ul" % w.get("whose"))),
             defined("spk_salt", w.get("salt"), "", salt_src),
             defined("spk_amount", w.get("portion"), w.get("portion_unit") or "g",
                     src_profile(method, "nominal_amounts", "the matrix's nominal amount: results use the nominal factor")
                     if w.get("portion_basis") == "nominal" else src_extraction("samples[%s].amount" % inj))]
    steps = [{"label": "mass added", "expression": "C_spk × V_spk", "value": w.get("mass")},
             {"label": "as the acid", "expression": "× f_salt", "value": w.get("acid")},
             {"label": "per sample", "expression": "÷ m_s", "value": value}]
    said = ("Stored with the run as read: spiked %s %s from lot %s." % ("%.4g" % value, unit, lot)
            if value is not None else "Not worked out: the extraction log does not hold every term.")
    record(batch, "SPK", inj, analyte, value, SPIKED_FORMULA, terms, unit, "", steps=steps,
           rule={"text": said, "from": "log", "lot": lot, "volume_ul": w.get("volume"),
                 "amount": w.get("portion"), "amount_unit": w.get("portion_unit"), "conc": w.get("conc"),
                 "salt": w.get("salt")})


RECORDED_NOTE = ("The extraction log does not hold every term: the recovery is judged against the "
                 "spike recorded on the extraction batch.")


NOT_SPIKED_NOTE = ("Not spiked: the spike this sample was given does not hold this analyte, so its recovery "
                   "is not judged.")
LFSM_NOTE = "Its own portion is not logged: the recovery is judged against the spike of its LFSM, %s."


def _record_recorded_spike(batch, inj, analyte, w, note=None):
    """The recorded spike a recovery fell back to, said so (`note`, else
    RECORDED_NOTE)."""
    ped = (getattr(batch, "spikes", None) or {}).get(inj) or {}
    value, unit = w.get("value"), w.get("unit") or ""
    record(batch, "SPK", inj, analyte, value, RECORDED_FORMULA, [
               defined("spk_result", value, unit, {"computed": True}),
               defined("spike", value, unit, src_extraction("spikes[%s]" % inj),
                       level=", level %s" % ped.get("level") if ped.get("level") else "")],
           unit, "", rule={"text": note or RECORDED_NOTE, "from": w.get("from") or "record", "lot": w.get("lot") or ""})


# ── the final sample values ──────────────────────────────────────────────────

def _instrument_chain(src):
    """(terms, steps, value) of one row's concentration as the instrument
    gives it: the LIMS's own working from the raw data when it calculated it
    (raw_terms), then c₀, the value; the start of every RESULT record."""
    raw = getattr(src, "raw_calculated_conc", None) if src is not None else None
    conc = reported_conc(src) if src is not None else None
    if raw is None and conc is not None:
        raw = conc
    raw_t, raw_s = raw_terms(src) if src is not None else ([], [])
    terms = list(raw_t) + [defined("c0_raw" if raw_t else "c0_imported", raw,
                                   getattr(src, "conc_units", "") if src is not None else "", src_row(src, "calc_conc"))]
    steps = list(raw_s) + [{"label": "as calculated" if raw_t else "as imported", "expression": "c₀", "value": raw}]
    return terms, steps, raw


def _factor_chain(src, method, analyte, sample_injection, value):
    """(terms, steps, value) of the factors a row's reading is taken through
    to the sample basis: the salt (counter-ion) factor, then the matrix /
    per-sample factor; the last step's value is the row's reported
    concentration (reported_conc), the number its row shows. A factor not
    applied (no salt factor, standards stated as the acid) takes no part
    and names no term."""
    terms, steps = [], []
    if src is None:
        return terms, steps, value
    if getattr(src, "salt_factor", None):
        terms.append(defined("salt", src.salt_factor, "", src_profile(method, "salt_factors.%s" % analyte)))
        value = value * src.salt_factor if value is not None else None
        steps.append({"label": "salt correction", "expression": "× f_salt", "value": value})
    if getattr(src, "matrix_factor", None):
        terms.append(defined("matrix_factor", src.matrix_factor, "", src_extraction("samples[%s]" % sample_injection)))
        value = value * src.matrix_factor if value is not None else None
        steps.append({"label": "to the sample basis", "expression": "× f_m", "value": reported_conc(src)})
    return terms, steps, value


def record_part(batch, injection, row, method="", analyte="", sample_injection=""):
    """The RESULT record of one isomer peak of a summed analyte (lr-PFOS):
    its own working as a plain analyte's (_instrument_chain, then the
    factors to the sample basis, _factor_chain, and the method's linked
    response ratio when it has one), ending on the number its row shows
    (reported_conc); keyed by the peak's own name. The summed analyte's
    record adds the peaks."""
    terms, steps, value = _instrument_chain(row)
    f_t, f_s, value = _factor_chain(row, method, analyte or row.compound_name.split("-", 1)[-1],
                                    sample_injection or injection, value)
    lrr_t, lrr_s = linked_terms(row)
    terms, steps = terms + f_t, steps + f_s + lrr_s
    shown = reported_conc(row)
    value = shown if shown is not None else value
    return record(batch, "RESULT", injection, row.compound_name, value,
                  " → ".join(st["expression"] for st in steps), terms,
                  getattr(row, "conc_units", "") or "", "detected" if value is not None else "",
                  steps=steps, rule={"part_of": row.compound_name.split("-", 1)[-1]})


def record_summary(batch, profile=None):
    """One RESULT record per summary row: the chain from the imported
    concentration to the reported value and its qualifier."""
    by = _rows_by(batch)
    method = getattr(batch, "method_id", "") or ""
    matrix = getattr(batch, "matrix", "") or ""
    dilutions = getattr(batch, "dilutions", None) or {}
    for s in getattr(batch, "summary", None) or []:
        row = by.get((s.source_injection or s.sample_injection, s.analyte))
        neat = by.get((s.sample_injection, s.analyte))
        steps, terms = [], []
        src = row if row is not None else neat
        # a summed analyte (lr- + br- isomers): its components' rows are the
        # imported values; the sum is the first step
        parts = [] if src is not None else [
            r for (inj, name), r in by.items()
            if inj == (s.source_injection or s.sample_injection)
            and name.lower().endswith("-" + s.analyte.lower()) and name.split("-")[0].lower() in ("lr", "br", "l", "b")]
        if parts:
            src = parts[0]
            total = 0.0
            for i, pr in enumerate(sorted(parts, key=lambda r: r.compound_name)):
                v = reported_conc(pr)
                total += v or 0.0
                terms.append(defined("isomer", v, getattr(pr, "conc_units", "") or "", src_row(pr, "calc_conc"),
                                     symbol="c%s" % chr(0x2081 + i), name=pr.compound_name))
                # each peak's own working, opened from its row
                record_part(batch, getattr(pr, "injection_name", None) or s.source_injection or s.sample_injection, pr,
                            method, s.analyte, s.sample_injection)
            steps.append({"label": "isomers summed under %s" % s.analyte,
                          "expression": " + ".join("c%s" % chr(0x2081 + i) for i in range(len(parts))), "value": total})
        raw = getattr(src, "raw_calculated_conc", None) if src is not None else None
        conc = reported_conc(src) if src is not None else None
        if raw is None and conc is not None:
            raw = conc
        if not parts:
            chain_t, chain_s, raw = _instrument_chain(src)
            terms.extend(chain_t)
            steps.extend(chain_s)
            f_t, f_s, value = _factor_chain(src, method, s.analyte, s.sample_injection, raw)
            terms.extend(f_t)
            steps.extend(f_s)
        # a sum adds the numbers its peaks' rows show, each already on the
        # sample basis through its own factors (its own working,
        # record_part): no factor is applied to the sum again
        if src is not None:
            # how it was quantified: the method's linked response ratio
            lrr_t, lrr_s = linked_terms(src)
            terms.extend(lrr_t)
            steps.extend(lrr_s)
        unit = getattr(src, "conc_units", "") if src is not None else ""
        if s.neat_result is not None or s.dilution_factor:
            terms.append(defined("dilution_reading", reported_conc(src) if src is not None else None, unit,
                                 src_row(src, "calc_conc")))
            terms.append(defined("dilution", s.dilution_factor, "",
                                 src_extraction("dilutions[%s]" % (s.source_injection or ""))))
            steps.append({"label": "neat reading above the top calibrator: the dilution %s is reported"
                                   % (s.source_injection or ""), "expression": "c_dil × d",
                          "value": s.result_ppt if s.blank_subtracted is None else None})
        if s.blank_subtracted is not None:
            terms.append(defined("blank_subtracted", s.blank_subtracted, unit,
                                 src_record("BLANK", getattr(batch, "subtraction_blank", "") or "", s.analyte)))
        elif s.qualifier == "< LOD":
            blank_value, blank_src = _blank_of(batch, s.analyte)
            terms.append(defined("blank_lod", blank_value, unit, blank_src))
        if s.qualifier == "< LOD":
            steps.append({"label": "the method blank reads at or above the sample: < LOD",
                          "expression": "c_blank ≥ c", "value": None})
        if s.blank_subtracted is not None:
            steps.append({"label": "blank subtraction", "expression": "c − c_blank", "value": s.result_ppt})
        rl = getattr(src, "reporting_limit", None) if src is not None else None
        if rl is not None:
            terms.append(defined("rl", rl, "", src_row(src, "reporting_limit")))
        terms.append(defined("result", s.result_ppt, unit, {"computed": True}))
        judged = None
        if profile is not None and s.result_ppt is not None:
            # no volume figures passed: judged at the method figures (blanks have no sample volume and are judged there)
            judged = profile.judged_conc(s.result_ppt, matrix)
        if judged is not None:
            rule, n = profile.rounding(matrix)
            from .addon import load
            terms.append(defined("rounded", judged, unit, src_profile(method, "report_format.coa_sig_figs"),
                                 n=n, rule=load("rounding").RULE_WORDS.get(rule, rule)))
            steps.append({"label": "rounded by the method's rule", "expression": "round(c)", "value": judged})
        if s.qualifier:
            terms.append(_qualifier_term(batch, profile, s, src, unit))
        text = s.display() if hasattr(s, "display") else ""
        steps.append({"label": "reported", "expression": "c" + (" (%s)" % s.qualifier if s.qualifier else ""),
                      "value": s.result_ppt})
        record(batch, "RESULT", s.sample_injection, s.analyte, s.result_ppt,
               " → ".join(st["expression"] for st in steps), terms,
               getattr(src, "conc_units", "") if src is not None else "",
               s.qualifier or ("detected" if s.result_ppt is not None else ""),
               steps=steps, rule={"qualifier": s.qualifier, "flags": list(s.flags or []),
                                  "dilution_in_software": bool(dilutions) and s.dilution_factor is None},
               value_text=text)
    return getattr(batch, "provenance", None) or []


def _blank_of(batch, analyte):
    """(value, source) of the method blank a result was compared with: the
    blank's own record."""
    for (inj, an), lim in sorted((getattr(batch, "blank_limits", None) or {}).items()):
        if an == analyte:
            return lim.get("value"), src_record("BLANK", inj, an)
    return None, {}


def _qualifier_term(batch, profile, s, src, unit):
    """The term of the value reported with its qualifier, c (<qualifier>):
    the value reported and what the qualifier says; for BLoQ, the limit of
    quantitation the result was compared with, as the qualifier was decided
    (pipeline.quantitation_limit: the method's RL times a dilution's fold;
    the instrument row's own limit only for a neat reading the method has
    no RL for, and never against a BLoQ the instrument wrote itself)."""
    q = s.qualifier
    if q == "BLoQ":
        if s.result_ppt is None:
            return defined("q_BLoQ_instrument", None, unit, src_row(src, "calc_conc"))
        from .pipeline import quantitation_limit
        diluted = bool(s.source_injection and s.source_injection != s.sample_injection)
        own = getattr(src, "conc_qualifier", "") == "BLoQ" if src is not None else False
        loq, where = quantitation_limit(profile, s.analyte, getattr(batch, "matrix", "") or "",
                                        getattr(batch, "acid_basis", None),
                                        s.dilution_factor if diluted else None,
                                        None if diluted or own or src is None else getattr(src, "reporting_limit", None))
        if where == "method":
            return defined("q_BLoQ", s.result_ppt, unit, src_profile(
                getattr(batch, "method_id", "") or "", "reporting_limits",
                "times the dilution's fold %g" % s.dilution_factor if diluted and s.dilution_factor else ""),
                loq=("%g %s" % (loq, unit)).strip())
        if where == "row":
            return defined("q_BLoQ_row", s.result_ppt, unit, src_row(src, "reporting_limit"),
                           loq=("%g %s" % (loq, unit)).strip())
        return defined("q_BLoQ_as_written", s.result_ppt, unit, src_row(src, "calc_conc"))
    if "q_" + q in TERMS:
        return defined("q_" + q, s.result_ppt, unit, {"computed": True})
    return defined("q_other", s.result_ppt, unit, {"computed": True}, q=q)


def record_file(batch, file_name, import_profile):
    """The run file and the import layout it was read with (kind RUN): what
    the drawer needs to find a term's column in the export."""
    p = import_profile or {}
    return record(batch, "RUN", file_name or "", "", None, "", [], rule={
        "layout": p.get("name") or "", "map": dict(p.get("map") or {}),
        "reader": dict(p.get("reader") or {})})


def identity_step(c):
    """The step a corrected injection's every record carries: what it was
    judged as, what the reviewer corrected it to, who, when and why."""
    return {"label": "identity corrected at review from %s to %s by %s at %s: %s" % (
                c.get("from") or "?", c.get("to") or c.get("role") or "?", c.get("by") or "?",
                c.get("at") or "?", c.get("reason") or ""),
            "expression": "role", "value": None}


def record_identity(batch, applied):
    """For each injection a reviewer corrected the identity of ({injection:
    the correction as the run applied it}): one record of kind ID (key
    "ID|<injection>|", the correction's id as its text, the correction as
    its rule; what Data Review reads to know the run was judged with it),
    and its step first on every other record of that injection."""
    for inj, c in sorted((applied or {}).items()):
        step = identity_step(c)
        for rec in getattr(batch, "provenance", None) or []:
            name = rec.get("injection") or ""
            if rec.get("kind") != "ID" and (name == inj or name.startswith(inj + "|")):
                rec["steps"] = [step] + [s for s in rec.get("steps") or [] if s != step]
        record(batch, "ID", inj, "", None, "role", [], verdict="corrected",
               steps=[step], value_text=c.get("id") or "",
               rule=dict((k, c.get(k) or "") for k in ("id", "from", "to", "role", "level", "by",
                                                        "at", "reason")))
    return getattr(batch, "provenance", None) or []


def record_amendments(batch, ids):
    """For each extraction correction the run was judged with (its id,
    "EA-n", extraction_amendments): one record of kind EA (key
    "EA|<id>|"), what Data Review reads to know the stored run applied it
    and release need not wait for it."""
    for i in sorted(set(ids or ())):
        record(batch, "EA", i, "", None, "extraction record", [], verdict="applied", value_text=i)
    return getattr(batch, "provenance", None) or []


# ── persistence ──────────────────────────────────────────────────────────────

def rows_for_persist(batch):
    now = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    out = []
    for r in getattr(batch, "provenance", None) or []:
        v = r.get("value")
        try:
            v = float(v) if v is not None else None
        except (TypeError, ValueError):
            v = None
        out.append((getattr(batch, "batch_id", "") or "", r["key"], r["kind"], r["analyte"], r["injection"],
                    v, str(r.get("value_text") or ""), r.get("unit") or "", r.get("verdict") or "",
                    r.get("formula") or "", json.dumps(r.get("terms") or [], default=str),
                    json.dumps(r.get("steps") or [], default=str), json.dumps(r.get("rule") or {}, default=str),
                    now))
    return out


PERSIST_COLUMNS = ("batch_id,key,kind,analyte,injection,value,value_text,unit,verdict,formula,"
                   "terms_json,steps_json,rule_json,created_at")
