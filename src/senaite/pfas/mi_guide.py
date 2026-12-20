# -*- coding: utf-8 -*-
"""The manual integration guide: the steps an analyst follows before, while
and after changing a peak's integration, drawn for one method and analyte.

Nothing here holds a limit. Every number is read from the method profile
(its confirmation block, its isomers, its Integration block's smallest manual
change), every reason from the lab's reason list, every improper practice
from manual_integration.IMPROPER. A check the method does not set is skipped
and says so; it is never given a value here.

    steps(profile, analyte, reasons, default_change_pct)
        [{"id", "phase", "kind", "text", "source", "skip", "yes", "no",
          "next", "codes", "options", "result", "down", "lane", "tone",
          "icon", "handoff", "setting", "limit", "check"}] in order

      down     on a decision, the answer ("yes" / "no") that continues down
               the spine; the other answer leaves it. None on any other step
      lane     "spine" (every question, action and the end), "arm" (a
               question off the spine) or "outcome"
      tone     on an outcome, its colour's meaning: "ok", "warn", "fail" or
               "neutral"; else None
      icon     on an outcome, an icons.py name, or None for none
      handoff  "change" on the step that makes the manual change; else None
      setting  the dotted profile path of the limit the step checks, or ""
      limit    that limit as the step shows it ("10:1", "5% (default)"), or
               None when the profile does not hold it or the step is skipped
      check    the check's name, shown in place of a missing limit, or ""

    Each option of the select step carries "setting" and "check" too.

    PHASES      [(id, label)]
    REASON_FOR  {guide code: the reason id it records}, for the lab's
                seeded reasons (manual_integration.SEED_REASONS)
    QDEL_CODES  {guide code: why a Q-DEL is recorded}

Pure: Python 2.7 and 3, standard library only.
"""
from __future__ import absolute_import, unicode_literals

PHASES = [("identify", "Identify before you integrate"),
          ("integrate", "Integrate"),
          ("check", "Check, record, review")]

# an outcome's colour meaning and icon, by its result: a reprocess is drawn
# without one, because "Back to automatic" already owns the revert icon
LOOK = {"keep_auto": ("ok", "pass"), "non_detect": ("warn", "not-detected"),
        "q_delete": ("fail", "fail"), "stop": ("fail", "fail"),
        "reprocess": ("neutral", None), "mi_applied": ("neutral", "edit")}

# the guide's integration problems and the seeded reason each one records
PROBLEMS = [
    ("MI-WP", "wrong-peak", "Wrong peak selected", "Select the correct peak."),
    ("MI-MP", "not-identified", "Peak missed by the software", "Integrate it with the same baseline style as the standards."),
    ("MI-SP", "split-peak", "Software split one peak in two", "Integrate as one peak from start to end."),
    ("MI-CE", "co-elution", "Co-elution or rider peak",
     "Tangent skim a small rider. Drop a line at the valley when the peaks are similar in size."),
    ("MI-IS", "summed-areas", "Linear and branched isomers not in one integration",
     "Integrate branched and linear as one peak, including only branched peaks seen in the standard."),
    ("MI-IF", "baseline-noise", "Interference or noise integrated", "Remove it. Set the baseline under the real peak only."),
    ("MI-NP", "negative-peak", "Negative peak in the baseline", "Draw the baseline across. Exclude the dip."),
    ("MI-TF", "tailing", "Excess tailing or fronting included", "End the peak where the signal returns to baseline."),
    ("MI-BL", "baseline-drift", "Rising or falling baseline", "Draw the baseline from true start to true end, as in the standards."),
]
REASON_FOR = dict((code, rid) for code, rid, _t, _d in PROBLEMS)
# where a problem's own setting lives in the profile, and the check's name
PROBLEM_SETTING = {"MI-IS": ("isomers", "Isomers")}

QDEL_CODES = {
    "QD-RRT": "Relative retention time outside the method's limit",
    "QD-QI": "Qualifier ion absent or below the method's S/N",
    "QD-IR": "Ion ratio outside the method's limit",
}


def _conf(profile):
    iv = (profile or {}).get("instrument_verification") or {}
    return iv.get("confirmation") or {}


def _num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _fmt(v):
    return ("%g" % v) if v is not None else "?"


def _single(conf):
    single = conf.get("single_transition_analytes") or []
    if not isinstance(single, (list, tuple)):
        single = [s.strip() for s in ("%s" % single).split(",")]
    return set(s for s in single if s)


def steps(profile, analyte, reasons=None, default_change_pct=None):
    """The guide for `analyte` under the method `profile`, as an ordered list
    of steps. `reasons` is the lab's reason list ([{"id", "text", "active"}]):
    a problem whose reason the lab has switched off or removed is left out.
    `default_change_pct` is what a blank smallest manual change resolves to."""
    conf = _conf(profile)
    intg = (profile or {}).get("integration") or {}
    iso = (profile or {}).get("isomers") or {}
    single = _single(conf)
    rrt, rt_abs = _num(conf.get("rrt_tol_pct")), _num(conf.get("rt_tol_abs_min"))
    sn_q, sn_c = _num(conf.get("sn_quan_min")), _num(conf.get("sn_confirm_min"))
    ratio = _num(conf.get("ion_ratio_tol_pct"))
    change = _num(intg.get("min_manual_change_pct"))
    change_src = "Integration: Smallest manual change"
    change_lim = "{0}%"
    if change is None:
        change, change_src = _num(default_change_pct), change_src + " (default)"
        change_lim = "{0}% (default)"
    name = analyte or "the analyte"
    one_ion = analyte in single
    out = []

    def limit(form, value, skip=""):
        # a limit the profile does not hold, or a skipped check's, is never shown
        return form.format(_fmt(value)) if value is not None and not skip else None

    def add(**kw):
        kind = kw.get("kind", "decision")
        tone, icon = LOOK.get(kw.get("result"), (None, None))
        step = {"id": None, "phase": None, "kind": "decision", "text": "", "source": "", "skip": "",
                "yes": None, "no": None, "next": None, "codes": [], "options": [], "result": None,
                "down": "yes" if kind == "decision" else None,
                "lane": "outcome" if kind == "outcome" else "spine",
                "tone": tone if kind == "outcome" else None, "icon": icon if kind == "outcome" else None,
                "handoff": None, "setting": "", "limit": None, "check": ""}
        step.update(kw)
        out.append(step)

    add(id="rt", phase="identify",
        text=("Is the selected peak within {0} min of the expected retention time?".format(_fmt(rt_abs))
              if rt_abs is not None else "Is the selected peak at the expected retention time?"),
        source="Confirmation: Absolute RT Tolerance" if rt_abs is not None else "",
        setting="confirmation.rt_tol_abs_min", limit=limit("{0} min", rt_abs), check="RT",
        yes="rrt", no="rt-alt")
    add(id="rt-alt", phase="identify", lane="arm",
        text="Is there another peak in the window that matches the standard's retention time and shape?",
        yes="rrt", no="out-nd", codes=["MI-WP"])
    rrt_skip = "" if rrt is not None else "The method sets no RRT limit."
    add(id="rrt", phase="identify",
        text=("Is the relative retention time within {0}% of the standard's?".format(_fmt(rrt))
              if rrt is not None else "Is the relative retention time within the method's limit of the standard's?"),
        source="Confirmation: RRT tolerance", yes="sn-quan", no="out-qd-rrt", skip=rrt_skip,
        setting="confirmation.rrt_tol_pct", limit=limit("{0}%", rrt, rrt_skip), check="RRT")
    add(id="sn-quan", phase="identify",
        text=("Is the quantitation ion peak present with S/N of at least {0}:1?".format(_fmt(sn_q))
              if sn_q is not None else "Is the quantitation ion peak present?"),
        source="Confirmation: S/N Min — Quantitation Ion" if sn_q is not None else "",
        setting="confirmation.sn_quan_min", limit=limit("{0}:1", sn_q), check="Quantitation ion S/N",
        yes="qual", no="out-nd")
    qual_skip = ("{0} is a single-transition analyte of this method.".format(name) if one_ion
                 else "" if sn_c is not None else "The method sets no confirmation-ion limit.")
    add(id="qual", phase="identify",
        text=("Is the qualifier ion present with S/N of at least {0}:1?".format(_fmt(sn_c))
              if sn_c is not None else "Is the qualifier ion present?"),
        source="Confirmation: S/N Min — Confirm Ion" if sn_c is not None else "",
        yes="ratio", no="out-qd-qi", skip=qual_skip,
        setting="confirmation.sn_confirm_min", limit=limit("{0}:1", sn_c, qual_skip),
        check="Confirmation ion S/N")
    ratio_skip = ("{0} is a single-transition analyte of this method.".format(name) if one_ion
                  else "" if ratio is not None else "The method sets no ion-ratio limit.")
    add(id="ratio", phase="identify",
        text=("Is the ion ratio within ±{0}% of the expected ratio?".format(_fmt(ratio))
              if ratio is not None else "Is the ion ratio within the method's limit of the expected ratio?"),
        source="Confirmation: Ion Ratio tolerance", yes="consistent", no="out-qd-ir", skip=ratio_skip,
        setting="confirmation.ion_ratio_tol_pct", limit=limit("±{0}%", ratio, ratio_skip), check="Ion ratio")
    add(id="consistent", phase="integrate",
        text="Is the integration consistent across calibration, QC and samples?",
        yes="auto-ok", no="out-reprocess")
    add(id="auto-ok", phase="integrate", text="Is the automatic integration correct?",
        yes="out-keep", no="problem", down="no")
    on = set(r.get("id") for r in (reasons or []) if r.get("active", True))
    options = [{"code": c, "reason": rid, "text": t, "do": d,
                "setting": PROBLEM_SETTING.get(c, ("", ""))[0], "check": PROBLEM_SETTING.get(c, ("", ""))[1]}
               for c, rid, t, d in PROBLEMS
               if (reasons is None or rid in on) and (c != "MI-IS" or analyte is None or analyte in iso)]
    add(id="problem", phase="integrate", kind="select",
        text="Name the problem (one or more).", options=options, next="change")
    add(id="change", phase="check",
        text=("Does the change move the peak area by at least {0}%?".format(_fmt(change))
              if change is not None else "Does the change move the peak area by at least the smallest manual change?"),
        source=change_src, yes="qc-only", no="out-small",
        setting="integration.min_manual_change_pct", limit=limit(change_lim, change),
        check="Smallest manual change")
    add(id="qc-only", phase="check", text="Is the only reason to make a QC result pass?",
        yes="out-stop", no="record", down="no")
    add(id="record", phase="check", kind="action", next="review",
        text="Record the reason, with before and after chromatograms at the same scale. Initial it.")
    add(id="review", phase="check", kind="action", next="end",
        text="A different person reviews and countersigns at verification.")
    # the guide is used before the change is made, so nothing is applied yet
    add(id="end", phase="check", kind="outcome", result="mi_applied", lane="spine", handoff="change",
        text="Make the manual integration.")
    add(id="out-nd", phase="identify", kind="outcome", result="non_detect",
        text="Report as not detected, or fix the background and re-run.")
    for sid, code in (("out-qd-rrt", "QD-RRT"), ("out-qd-qi", "QD-QI"), ("out-qd-ir", "QD-IR")):
        add(id=sid, phase="identify", kind="outcome", result="q_delete", codes=[code],
            text="Q-DEL: " + QDEL_CODES[code] + ".")
    add(id="out-reprocess", phase="integrate", kind="outcome", result="reprocess",
        text="Change the method's processing for the run (Apply to all), not one injection.")
    add(id="out-keep", phase="integrate", kind="outcome", result="keep_auto",
        text="Keep the automatic integration.")
    add(id="out-small", phase="check", kind="outcome", result="keep_auto",
        text="Keep the automatic integration. The change is under the smallest manual change.")
    add(id="out-stop", phase="check", kind="outcome", result="stop",
        text="Stop. Integrating to pass QC is never a reason.")
    # a check the method does not set is passed over: a step that would lead
    # to it leads on to what its yes leads to (the skipped step keeps its row
    # and says why it is skipped)
    by_id = dict((s["id"], s) for s in out)

    def past_skipped(target):
        seen = set()
        while target in by_id and by_id[target]["skip"] and target not in seen:
            seen.add(target)
            target = by_id[target]["yes"]
        return target

    for step in out:
        for k in ("yes", "no", "next"):
            step[k] = past_skipped(step[k])
    return out
