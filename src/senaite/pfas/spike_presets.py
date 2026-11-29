# -*- coding: utf-8 -*-
"""A method's preset spikes and the spike a spiked QC sample was given.

A method may use preset spikes (its Worksheet section's switch,
extraction_batch.preset_spikes): the spike levels of its QC criteria
(profile "spike_levels", one owner of the fact), each a named level of a QC
type (LFSM, LFB, LCS) with its amount in the matrix's reporting unit and,
where it lists them, the analytes it holds ("analytes"; unlisted, every
analyte of the method's panel). Such a method offers them as the choice
when an LFB, LCS, LFSM or LFSMD is spiked; a level whose amount is not set
holds the worksheet until it is. A method that does not takes the amount
spiked as a whole number, applying to the panel's analytes.

The spike a sample was given (its definition) is what its recovery is
judged on: an analyte outside it was not spiked, and is not judged.

Pure, Python 2.7 and 3: the add-on draws and records it, the worker reads
it through addon.load.
"""
from __future__ import absolute_import, unicode_literals

import re

QC_TYPES = (u"LFSM", u"LFB", u"LCS")
# the spiked QC kinds, the one list (an LFSMD is spiked as its LFSM)
SPIKED_KINDS = (u"LFB", u"LCS", u"LFSM", u"LFSMD")
# an LFSMD is spiked as its LFSM
AS_QC = {u"LFSMD": u"LFSM"}
AMOUNT_TEXT = u"The amount spiked is a whole number greater than 0."
NOT_SPIKED = u"Not spiked"
_WHOLE = re.compile(r"^\d+$")


def _value(entry, unit):
    from senaite.pfas.calibration_levels import level_value
    return level_value(entry, unit)


def is_flat(levels):
    """Whether stored spike levels are keyed by QC type (one list for every
    matrix, an older shape) rather than by matrix."""
    return any(k in (levels or {}) for k in QC_TYPES + tuple(AS_QC))


def entries(profile, qc_type, matrix):
    """The method's spike-level entries of `qc_type` (an LFSMD's are its
    LFSM's) for `matrix`: a flat {LFB: [...], LFSM: [...]} applies to every
    matrix, a per-matrix one to its own matrix only, never another's. The
    one reader of spike levels, the worker's (resolve_spike) too."""
    levels = (profile or {}).get("spike_levels") or {}
    qc_type = AS_QC.get(qc_type, qc_type)
    if is_flat(levels):
        found = levels.get(qc_type)
    else:
        found = (levels.get(matrix or u"") or {}).get(qc_type)
    return [e for e in found or [] if isinstance(e, dict) and (e.get("label") or u"").strip()]


PRESET_KEY = "preset_spikes"


def uses_presets(profile):
    """Whether the method's spikes are chosen from its preset levels."""
    return ((profile or {}).get("extraction_batch") or {}).get(PRESET_KEY) is True


def migrate(profile, default):
    """A stored profile made before the switch takes its method's shipped
    setting once; a setting the lab saved is kept."""
    if not isinstance(profile, dict):
        return profile
    eb = profile.get("extraction_batch")
    if isinstance(eb, dict) and PRESET_KEY in eb:
        return profile
    shipped = ((default or {}).get("extraction_batch") or {}).get(PRESET_KEY)
    if shipped is not None:
        profile["extraction_batch"] = dict(eb if isinstance(eb, dict) else {}, **{PRESET_KEY: shipped})
    return profile


def presets(profile, matrix, unit):
    """[(label, amount or None, analytes or None)] of the matrix's preset
    spikes when the method uses presets, each level once in first-seen
    order across the QC types (amount None: not set yet; analytes None:
    every analyte of the panel); [] when it does not."""
    out, seen = [], set()
    if not uses_presets(profile):
        return out
    for qc in QC_TYPES:
        for e in entries(profile, qc, matrix):
            label = e["label"].strip()
            value = _value(e, unit)
            if label in seen:
                continue
            seen.add(label)
            listed = e.get("analytes")
            out.append((label, value, list(listed) if isinstance(listed, (list, tuple)) and listed else None))
    return out


def amount_text(value):
    """A spike amount as written: every digit, never an exponent
    (1000000, 12.5)."""
    if value is None:
        return u""
    value = float(value)
    if value == int(value):
        return u"%d" % int(value)
    text = u"%r" % value                     # the shortest digits that read back
    if u"e" in text:
        text = (u"%.12f" % value).rstrip(u"0").rstrip(u".")
    return text


def option_text(label, value, unit):
    """A preset's words in the drop-down: "Low, 50 ng/L"; "High, amount not
    set" where the method has not set it."""
    if value is None:
        return u"%s, amount not set" % label
    return (u"%s, %s %s" % (label, amount_text(value), unit or u"")).strip()


def has_presets(profile, matrix, unit=u""):
    return bool(presets(profile, matrix, unit))


def levels_for(profile, qc_type, matrix, unit):
    """[(label, amount or None)] of the preset spikes of `qc_type` (an
    LFSMD's are its LFSM's) for the matrix, [] when the method does not use
    presets: each QC kind's level has its own amount, never another kind's
    of the same name."""
    if not uses_presets(profile):
        return []
    out, seen = [], set()
    for e in entries(profile, qc_type, matrix):
        label = e["label"].strip()
        if label not in seen:
            seen.add(label)
            out.append((label, _value(e, unit)))
    return out


def amounts(profile, matrix, unit):
    """{(QC kind, label): amount or None} of the method's preset spikes for
    the matrix, None when it does not use presets."""
    if not uses_presets(profile):
        return None
    return dict(((qc, label), value) for qc in QC_TYPES
                for label, value in levels_for(profile, qc, matrix, unit))


def amount_of(amounts_by_kind, qc_type, label):
    """The preset amount of `label` for `qc_type` (an LFSMD as its LFSM)."""
    return (amounts_by_kind or {}).get((AS_QC.get(qc_type, qc_type), (label or u"").strip()))


def amount_problem(text):
    """"" when `text` is blank or a whole number greater than 0, else why
    not (AMOUNT_TEXT): 2.5, -1, 0 or words are refused."""
    text = (u"%s" % (text if text is not None else u"")).strip()
    if not text:
        return u""
    return u"" if _WHOLE.match(text) and int(text) > 0 else AMOUNT_TEXT


def definition(pedigree, profile, qc_type, matrix):
    """(analytes, how) the spike a spiked QC sample was given holds: a
    preset level the analytes it lists, else every panel analyte, (list or
    None, "level"); an amount entered with no preset ("spike" on its
    record) every panel analyte, (None, "amount"); none recorded
    (None, "")."""
    pedigree = pedigree or {}
    level = (pedigree.get("level") or u"").strip().lower()
    if level:
        for e in entries(profile, qc_type, matrix):
            if e["label"].strip().lower() == level:
                listed = e.get("analytes")
                return (list(listed) if isinstance(listed, (list, tuple)) and listed else None), u"level"
    if pedigree.get("spike") not in (None, u"", 0) or pedigree.get("spike_ppt") not in (None, u"", 0):
        return None, u"amount"
    return None, (u"level" if level else u"")


def _recorded_amount(record):
    try:
        v = record.get("spike")
        return float(v) if v not in (None, u"", 0) else None
    except (TypeError, ValueError):
        return None


def group_key(record):
    """What a spiked QC sample's record pools by (the replicate sets and
    the level-wide precision): its spike, the level with the amount
    recorded ("Low · 50 ng/L"), the level alone, or the amount entered
    ("40 ng/g"); '' for none."""
    record = record or {}
    return label(record.get("level"), _recorded_amount(record), record.get("spike_unit"))


def recorded_label(record, profile, qc_type, matrix, unit):
    """The spike a spiked QC sample was given, as its stored results record
    it: one per spike definition, never per sample. The level with the
    amount recorded for it, or else the method's amount for its QC kind
    ("Low · 50 ng/L"); an amount entered alone reads that amount; '' for
    none."""
    record = record or {}
    level = (record.get("level") or u"").strip()
    if not level or _recorded_amount(record) is not None:
        return group_key(record)
    value = None
    for e in entries(profile, qc_type, matrix):
        if e["label"].strip().lower() == level.lower():
            level, value = e["label"].strip(), _value(e, unit)     # named as the method names it
            break
    return label(level, value, unit)


def label(level, amount, unit):
    """The spike a result was judged against, as the control chart filters
    by it: "Low · 50 ng/L" for a preset, "1000 ng/kg" for an amount entered,
    the level alone where its amount is not known; '' for none."""
    level = (level or u"").strip()
    try:
        amount = float(amount) if amount not in (None, u"") else None
    except (TypeError, ValueError):
        amount = None
    worth = (u"%s %s" % (amount_text(amount), unit or u"")).strip() if amount is not None else u""
    if level and worth:
        return u"%s \u00b7 %s" % (level, worth)
    return level or worth


def lot_key(keyword_of, keyword_for=None):
    """The one reading of a spike lot's entry name as a compound: its
    keyword by any spelling the library knows (`keyword_of`: a keyword, a
    display name, an alias, a published-method name), else by the name map
    (`keyword_for`), else the name itself. Every lot path reads names
    through it: the scope, the spike's value, the extraction batch's count."""
    kf = keyword_for or (lambda n: n)

    def key(name):
        return keyword_of(name) or kf(name) or name
    return key


def peak_base(name):
    """The analyte an isomer peak's name ("br-PFOS", "lr-PFOS") is a part
    of, as named ("PFOS"); None for a name that is no peak."""
    from senaite.pfas.isomers import is_peak_name
    return name[3:] if is_peak_name(name) else None


def lot_scope(names, panel, keyword_of, keyword_for=None):
    """(inside, outside, unknown): a spike lot's entry names sorted by what
    they are to a method. Inside: an analyte of its panel (`panel`, the
    method x matrix's analytes and their isomer peaks, isomers.with_peaks),
    or an isomer peak of one, read through lot_key. Outside: a compound the
    library knows (`keyword_of(name)` gives its keyword) that the panel does
    not hold: the lot names only the compounds the method uses, so it is
    ignored for the method's spikes. Unknown: a name the library does not
    know (a misspelling): it may be a panel analyte, so it holds the
    release as a gap, never ignored."""
    key = lot_key(keyword_of, keyword_for)
    panel_kw = set()
    for a in panel or ():
        panel_kw.update((a, key(a)))
    inside, outside, unknown = [], [], []
    for n in sorted(names or ()):
        base = peak_base(n)
        if n in panel_kw or key(n) in panel_kw or (base and (base in panel_kw or key(base) in panel_kw)):
            inside.append(n)
        elif keyword_of(n):
            outside.append(n)
        else:
            unknown.append(n)
    return inside, outside, unknown


def lot_option_text(label, scope):
    """A spike lot as the extraction batch offers it to a method: its name,
    then how many of the method's compounds it holds and how many outside
    entries are ignored ("DEMO mix DEMO-SPK-1 · 24 of the method's
    compounds, 3 outside ignored"); a name the library does not know is
    counted apart, and a lot whose concentrations cannot be read says so.
    `scope` is lot_scope's (inside, outside, unknown), or None."""
    if scope is None:
        return u"%s \u00b7 concentrations not entered" % label
    inside, outside, unknown = scope
    bits = [u"%d of the method's compounds" % len(inside)]
    if outside:
        bits.append(u"%d outside ignored" % len(outside))
    if unknown:
        bits.append(u"%d not a known compound" % len(unknown))
    return u"%s \u00b7 %s" % (label, u", ".join(bits))


def lfsm_of(spikes, lfsms, lfsmd):
    """(the LFSM an LFSMD duplicates or None, the LFSMs it could be): the
    one its record names (lfsm_of), else the one LFSM of its own parent;
    never one of two or more sharing it, and never a pair by an empty
    parent. The one rule of the Spike QC tab and the worker's RPD."""
    e = (spikes or {}).get(lfsmd) or {}
    named = e.get("lfsm") or u""
    if named in (lfsms or ()):
        return named, [named]
    parent = e.get("parent")
    same = [n for n in lfsms or () if parent and ((spikes or {}).get(n) or {}).get("parent") == parent]
    return (same[0] if len(same) == 1 else None), same


def holds(analytes, analyte, keyword_of=None):
    """Whether a definition's `analytes` (None: every panel analyte) holds
    `analyte`, compared by keyword where `keyword_of` gives one."""
    if analytes is None:
        return True
    key = keyword_of or (lambda n: n)
    want = key(analyte) or analyte
    return any((key(a) or a) == want for a in analytes)
