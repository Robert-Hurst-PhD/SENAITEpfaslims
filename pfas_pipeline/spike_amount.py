"""The amount a spiked QC sample was spiked with, per amount of sample: the
ONE source of the spike every LFSM, LFSMD, LFB and LCS recovery is judged
against and of the Spiked column Data Review shows (provenance kind SPK).

    spike = C_spk x V_spk x f_salt / m_s

C_spk the spiking standard's concentration (the lot's, ng/mL), V_spk the
volume added (uL; an LFSMD its LFSM's), f_salt the method's salt factor
(results are stated as the acid; 1 where the lot states the analyte as the
acid or the method has none), m_s the amount the results are stated per:
the spiked portion's own logged sample amount (g for a solid, mL for a
water) where the method corrects each result by its own portion (Sample
correction "lims" or "instrument"), else the matrix's nominal amount (the
nominal matrix factor), in the method's reporting unit for the matrix, so
a perfect spike reads 100 % on either basis. Where a term is missing the spike cannot be worked out, and the
recovery falls back to the spike recorded on the extraction batch (or the
method's level), said so on its record (Spike QC's row).

    worked(batch, injection, analyte, unit, salts)  -> working (dict) or None
    spike_for(batch, injection, analyte, recorded, recorded_unit, result_unit)
                                                    -> (value, unit, working)
    working_of(batch, injection, analyte)           -> the working used, or None

Python 3 (worker).
"""
from __future__ import annotations

from .addon import load


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def amount(conc, volume_ul, salt, portion, portion_unit, unit):
    """(mass added in ng, as the acid in ng, per amount of sample in `unit`)
    for `volume_ul` uL of a standard at `conc` ng/mL times the salt factor
    `salt`, into `portion` g or mL of sample; None for each value that
    cannot be worked out."""
    per = load("calibration_levels").PPT_PER_UNIT
    mass = conc * volume_ul / 1000.0 if conc is not None and volume_ul is not None else None
    acid = mass * (salt or 1.0) if mass is not None else None
    scale = per.get("ng/%s" % ((portion_unit or "g").strip().lower()))
    to = per.get((unit or "").strip().lower())
    if acid is None or not portion or not scale or not to:
        return mass, acid, None
    return mass, acid, acid / portion * scale / to


def _named(conc, name):
    """The lot's entry under `name` itself, matched without case."""
    if name in conc:
        return conc[name]
    low = (name or "").strip().lower()
    for n, value in conc.items():
        if (n or "").strip().lower() == low:
            return value
    return None


def _parts_value(conc, parts, whole):
    """A summed analyte's lot value from its parts' entries: their sum when
    the lot names every part with a value, on one basis; [None, basis] (a
    spike that cannot be worked out) when it names only some, or one
    without a value; None when it names none. A part is matched by its
    name, or by keyword (lot_key) where its keyword is not the summed
    analyte's."""
    key = _lot_key()
    found = []
    for part in parts:
        hit = _named(conc, part)
        if hit is None and key(part) != whole:
            want = key(part)
            hit = next((v for n, v in conc.items() if key(n) == want), None)
        found.append(hit)
    named = [f for f in found if f is not None]
    if not named:
        return None
    bases = sorted(set((f[1] if len(f) > 1 else "") for f in named))
    basis = bases[0] if len(bases) == 1 else "typed"
    values = [_num(f[0]) for f in named]
    if len(named) < len(parts) or None in values or len(bases) > 1:
        return [None, basis]
    return [sum(values), basis]


def _lot_key():
    """spike_presets.lot_key over the worker's library: the one reading of a
    lot entry's name as a compound."""
    from .analyte_alias import keyword_for, keyword_of
    return load("spike_presets").lot_key(keyword_of, keyword_for)


def _lot_value(entry, analyte, sums=None):
    """(ng/mL, basis) of `analyte` in the entry's lot: its entry under its
    own name; a summed analyte (`sums`, {keyword: [parts]}) with none, its
    parts' where the lot names any (_parts_value); else its entry under any
    spelling the library knows it by (lot_key), never an isomer peak's;
    else, where the lot names only an isomer peak of it and the method does
    not sum it, a spike that cannot be worked out ([None, basis]): partly
    held, never Not spiked."""
    conc = (entry or {}).get("lot_conc") or {}
    own = _named(conc, analyte)
    if own is not None:
        return own
    key = _lot_key()
    presets = load("spike_presets")
    want = key(analyte)
    parts = (sums or {}).get(want) or (sums or {}).get(analyte)
    if parts:
        summed = _parts_value(conc, parts, want)
        if summed is not None:
            return summed
    for name, value in conc.items():
        if presets.peak_base(name) is None and key(name) == want:
            return value
    peaks = [v for n, v in conc.items() if presets.peak_base(n) is not None
             and (presets.peak_base(n) == analyte or key(presets.peak_base(n)) == want)]
    if peaks:
        return [None, peaks[0][1] if len(peaks[0]) > 1 else ""]
    return None


def lot_unmatched(batch, injection, panel):
    """The spike lot's entries (each analyte it names, a value read or not)
    that are no compound the library knows and no analyte of `panel`,
    sorted (spike_presets.lot_scope's unknown). A known compound outside
    the panel is the method's to ignore: the lot names only the compounds
    the method uses."""
    from .analyte_alias import keyword_for, keyword_of
    entry = ((getattr(batch, "spikes", None) or {}).get(injection)) or {}
    return load("spike_presets").lot_scope(entry.get("lot_conc") or {}, panel, keyword_of, keyword_for)[2]


def unmatched_text(batch, injection, analyte, panel):
    """Why `analyte` cannot be judged by its spike lot, else "": the lot is
    named but cannot be read, or it names no entry for the analyte while it
    names entries that are no compound the library knows (a misspelling may
    be it). The run files it as a gap; a known compound outside the method
    is ignored."""
    entry = ((getattr(batch, "spikes", None) or {}).get(injection)) or {}
    if entry.get("lot_unread"):
        return ("its spike lot %s cannot be read: enter the lot's concentrations in the inventory"
                % (entry.get("spike_lot") or "?"))
    if not entry.get("lot_conc") or _lot_value(entry, analyte, getattr(batch, "spike_sums", None)) is not None:
        return ""
    names = lot_unmatched(batch, injection, panel)
    if not names:
        return ""
    return ("its spike lot names %s, which %s no compound the library knows: give the lot's entry the "
            "analyte's name or an alias" % (", ".join(names), "are" if len(names) > 1 else "is"))


def lot_lacks(batch, injection, analyte, panel):
    """Whether the injection's spike lot is known (the extraction log names
    what it holds), names no entry for `analyte`, and every entry it names
    is a compound the library knows (a panel analyte, or one outside the
    method, which is ignored): then the analyte was not in the standard
    added, so it was not spiked. A lot entry the library does not know (a
    misspelling) never makes another analyte unspiked: the run files a gap
    naming it (lot_unmatched)."""
    entry = ((getattr(batch, "spikes", None) or {}).get(injection)) or {}
    return (bool(entry.get("lot_conc")) and _lot_value(entry, analyte, getattr(batch, "spike_sums", None)) is None
            and not lot_unmatched(batch, injection, panel))


def worked(batch, injection, analyte, unit=None, salts=None):
    """The spike of `injection` for `analyte` worked out from the
    extraction log, with every term: {"value" (None when a term is
    missing), "unit", "mass", "acid", "conc", "basis", "salt", "volume",
    "portion", "portion_unit", "portion_basis" ("actual", the portion's own
    logged amount, or "nominal", the matrix's nominal amount), "lot",
    "whose"}; None when the injection's lot does not list the analyte."""
    from .method_profiles import get_nominal_amount, get_reporting_unit, get_salt_factors, get_sample_correction
    entry = ((getattr(batch, "spikes", None) or {}).get(injection)) or {}
    if entry.get("qc_type") not in load("spike_presets").SPIKED_KINDS:
        return None
    lot = _lot_value(entry, analyte, getattr(batch, "spike_sums", None))
    if lot is None:
        return None
    method = getattr(batch, "method_id", "") or ""
    if unit is None:
        unit = get_reporting_unit(method, getattr(batch, "matrix", "") or "") if method else ""
    if salts is None:
        salts = get_salt_factors(method) if method else {}
    conc, basis = _num(lot[0]), lot[1] if len(lot) > 1 else ""
    salt = 1.0 if basis == "acid" else (salts.get(analyte) or 1.0)
    volume = _num(entry.get("spike_volume_ul"))
    # the amount the results are per: the portion's own where each result is
    # corrected by it, else the matrix's nominal amount (the nominal factor)
    mode = get_sample_correction(method) if method else ""
    portion = ((getattr(batch, "sample_amounts", None) or {}).get(injection)) or {}
    # under "lims" a result is put on its own portion only where the portion's
    # factor can be formed (sample_correction.factor_for), else on the
    # nominal: the spike follows the result's basis
    own = mode == "instrument" or (mode == "lims" and load("sample_correction").factor_for(portion, unit) is not None)
    if own:
        m_s, m_unit, basis_of_m = _num(portion.get("amount")), portion.get("amount_unit") or "g", "actual"
    else:
        nominal, nominal_unit = get_nominal_amount(method, getattr(batch, "matrix", "") or "") if method else (None, "")
        m_s, m_unit, basis_of_m = nominal, nominal_unit or "g", "nominal"
    mass, acid, value = amount(conc, volume, salt, m_s, m_unit, unit)
    return {"value": value, "unit": unit, "mass": mass, "acid": acid, "conc": conc, "basis": basis,
            "salt": salt, "has_salt": bool(salts.get(analyte)), "volume": volume, "portion": m_s,
            "portion_unit": m_unit, "portion_basis": basis_of_m, "lot": entry.get("spike_lot") or "",
            "whose": entry.get("spike_of") or injection}


def missing_term(w):
    """Why a working gives no spike, in words: the lot does not list the
    analyte (w None), else the first term the log does not hold."""
    if w is None:
        return "the spike lot does not list it"
    for key, words in (("conc", "the spike lot's concentration"), ("volume", "the volume added"),
                       ("portion", "the nominal amount (Sample correction)" if w.get("portion_basis") == "nominal"
                        else "the spiked portion's logged amount")):
        if w.get(key) in (None, 0, 0.0):
            return "%s is not recorded" % words
    return "its unit does not fit the results'"


def spike_for(batch, injection, analyte, recorded, recorded_unit, result_unit=""):
    """(spike, its unit, working) a recovery of `injection` for `analyte` is
    judged against: the spike worked out from the extraction log where every
    term is recorded and its unit is the results' scale, else `recorded` (the
    spike recorded on the extraction batch, or the method's level), said so
    in the working ("from": "record"). Kept on the batch (batch.spike_used)
    for the record Spike QC shows."""
    from .run_queue import _units_compatible
    w = worked(batch, injection, analyte)
    if w is not None and w["value"] and _units_compatible(w["unit"], result_unit):
        used = dict(w, **{"from": "log"})
    else:
        used = dict(w or {}, value=recorded, unit=recorded_unit or "", **{"from": "record"})
        if w is not None:
            used["worked"] = w["value"]
    store = getattr(batch, "spike_used", None)
    if store is None:
        store = batch.spike_used = {}
    store[(injection, analyte)] = used
    return used["value"], used["unit"], used


def working_of(batch, injection, analyte):
    return ((getattr(batch, "spike_used", None) or {}).get((injection, analyte)))
