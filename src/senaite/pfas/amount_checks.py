# -*- coding: utf-8 -*-
"""The sample amount: how it is entered, what it keeps, and what it is judged by.

    nominal(profile, matrix)      -> the matrix's nominal amount and accepted range, or None
    entry(nom)                    -> how the amount is entered
    bottle_volume(full, empty)    -> (volume, decimals, figures, error) from two weighings
    cylinder_volume(text)         -> (volume, decimals, figures, error) as the cylinder reads
    mass_portion(text)            -> (portion, decimals, figures, error) of a weighed portion
    figures(text), figures_cap(method_figures, volume_figures)
    judge(sample_id, value, unit, nom)  -> (level, words)
    volume_judge(sample_id, value, target) -> (level, words)
    verdict(...) / volume_verdict(...)  -> the same as a dict with `outcome` and `confirmable`
    criteria(nom, matrix)         -> what a completed stage freezes

A level is "" (accepted), "note" (accepted with a note) or "refuse". A slip,
a value five times the nominal or more, or a fifth of it or less, is refused
until the analyst corrects it or confirms it with a note: its verdict is
`refused` and `confirmable`. The amount is never preset. The range is judged
only when both its ends are set. Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import re
try:
    long_types = (long,)                                    # noqa: F821  Python 2
except NameError:
    long_types = ()
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

SLIP = 5
# the one density that turns a bottle's mass into a volume (g/mL)
DENSITY_G_PER_ML = 1.0
NO_RANGE = u"No accepted range in the method profile"
NO_NOMINAL = u"No nominal amount in the method profile"
PORTION_TAKEN = ((u"after_homogenisation", u"After homogenisation"),
                 (u"before_extraction", u"Before extraction"))
EMPTY_HEAVY = u"The empty bottle must weigh less than the full one."
CYLINDER_DECIMALS = u"A cylinder reads to 0.1 mL."
PORTION_DECIMALS = u"A portion is weighed to 0.01 g."
NOT_A_NUMBER = u"Enter a number."
CONFIRMED = u"Confirmed by %s: %s"


def _text(value):
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


_PLAIN = re.compile(r"^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)$")
MAX_DIGITS = 20


def _decimal(value):
    """A plain decimal number as written (no exponent, no separators, at most
    MAX_DIGITS characters), else None. A number already parsed is taken as it is."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal) + long_types):
        try:
            d = Decimal(repr(value) if isinstance(value, float) else value)
        except (InvalidOperation, ValueError):
            return None
        return d if d.is_finite() else None
    text = _text(value)
    if len(text) > MAX_DIGITS or not _PLAIN.match(text):
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _number(value):
    """A float, or None when the value is blank or not a plain number."""
    d = _decimal(value)
    return float(d) if d is not None else None


def same_value(a, b):
    """Two values are the same when both are plain numbers of the same size
    ("40" and "40.0"), else when their text is."""
    da, db = _decimal(a), _decimal(b)
    if da is not None and db is not None:
        return da == db
    return _text(a) == _text(b)


def _num(value):
    """240.0 reads "240"; 2.5 stays "2.5"."""
    f = float(value)
    return (u"%d" % f) if f == int(f) else (u"%s" % round(f, 6))


def _same_unit(a, b):
    return _text(a).lower() == _text(b).lower()


# ── the profile's nominal ────────────────────────────────────────────────────

def nominal(profile, matrix):
    """The one reader of `nominal_amounts.<matrix>`; None when there is no
    usable nominal for the matrix."""
    table = (profile or {}).get("nominal_amounts") or {}
    raw = table.get(matrix)
    if raw is None:
        for k, v in table.items():
            if _text(k).lower() == _text(matrix).lower():
                raw = v
                break
    if not isinstance(raw, dict):
        return None
    amount = _number(raw.get("amount"))
    if amount is None or amount <= 0 or not _text(raw.get("unit")):
        return None
    return {"amount": amount, "unit": _text(raw.get("unit")),
            "low": _number(raw.get("low")), "high": _number(raw.get("high")),
            "measured_by": _text(raw.get("measured_by"))}


def entry(nom):
    """How the amount is entered: a bottle weighed twice, a cylinder, a typed
    volume or a mass. Never a preset."""
    nom = nom or {}
    if _same_unit(nom.get("unit"), u"g"):
        return u"mass"
    by = _text(nom.get("measured_by"))
    return by if by in (u"weighed_bottle", u"cylinder") else u"typed"


def criteria(nom, matrix):
    """What a completed amount stage freezes; None with no nominal."""
    if not nom:
        return None
    return {"matrix": matrix, "nominal": nom["amount"], "unit": nom["unit"],
            "low": nom.get("low"), "high": nom.get("high"), "measured_by": nom.get("measured_by") or u""}


# ── measuring, and the figures it keeps ──────────────────────────────────────

def figures(text):
    """The significant figures of a value as written: "236.4" has 4, "236" 3."""
    digits = _text(text).lstrip(u"+-").replace(u".", u"")
    digits = digits.lstrip(u"0")
    return len(digits) if digits else 1


def figures_cap(method_figures, volume_figures):
    """No result carries more figures than its volume or the method supports."""
    held = [f for f in (method_figures, volume_figures) if f is not None]
    return min(held) if held else None


def _fixed(d, places):
    return u"%s" % d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def bottle_volume(full_g, empty_g):
    """(full - empty) / density, to 0.1 mL; its figures are the rounded
    volume's. One mass missing means no volume and no error."""
    if not _text(full_g) or not _text(empty_g):
        return u"", None, None, u""
    full, empty = _decimal(full_g), _decimal(empty_g)
    if full is None or empty is None:
        return u"", None, None, NOT_A_NUMBER
    if empty >= full:
        return u"", None, None, EMPTY_HEAVY
    text = _fixed((full - empty) / Decimal(repr(DENSITY_G_PER_ML)), 1)
    return text, 1, figures(text), u""


def cylinder_volume(text):
    """The volume as the cylinder's graduation was typed: its figures are kept.
    More than one decimal place is refused."""
    value = _text(text)
    if not value:
        return u"", None, None, u""
    d = _decimal(value)
    if d is None or d <= 0:
        return u"", None, None, NOT_A_NUMBER
    places = max(0, -d.as_tuple().exponent)
    if places > 1 and d != d.quantize(Decimal("0.1")):
        return u"", None, None, CYLINDER_DECIMALS
    places = min(places, 1)
    out = _fixed(d, places)
    return out, places, figures(out), u""


def mass_portion(text):
    """A food portion, weighed to 0.01 g and written with two decimals."""
    value = _text(text)
    if not value:
        return u"", None, None, u""
    d = _decimal(value)
    if d is None or d <= 0:
        return u"", None, None, NOT_A_NUMBER
    if max(0, -d.as_tuple().exponent) > 2 and d != d.quantize(Decimal("0.01")):
        return u"", None, None, PORTION_DECIMALS
    out = _fixed(d, 2)
    return out, 2, figures(out), u""


# ── judging ──────────────────────────────────────────────────────────────────

def _slip(sample_id, text, v, nom_amount, unit, what):
    if v >= SLIP * nom_amount or v <= nom_amount / SLIP:
        return u"The amount for %s, %s %s, is %s %% of the %s %s %s. Correct it." % (
            sample_id, text, unit, _num(round(v / nom_amount * 100, 1)), _num(nom_amount), unit, what)
    return u""


def _refuse_value(sample_id, value, what):
    """A refusal no confirmation clears: a value that is not a plain number,
    or is 0 or less. None when the value is fine or not yet entered."""
    if not _text(value):
        return None
    d = _decimal(value)
    if d is None:
        return u"Enter a number for %s." % sample_id
    if d <= 0:
        return u"The %s for %s must be more than 0." % (what, sample_id)
    return None


def refused_outright(value):
    """True for a value no confirmation can clear: not a plain number, or 0
    or less. A blank is not yet entered."""
    return bool(_refuse_value(u"", value, u"amount"))


def _judge(sample_id, value, unit, nom):
    """(level, words, confirmable)."""
    bad = _refuse_value(sample_id, value, u"amount")
    if bad:
        return u"refuse", bad, False
    v = _number(value)
    if not nom or v is None:
        return u"", u"", False
    text = _text(value)
    if not _text(unit):
        return u"note", u"No unit is recorded for %s. The method's unit is %s." % (sample_id, nom["unit"]), False
    if not _same_unit(unit, nom["unit"]):
        return u"note", u"%s is recorded in %s, but the method's unit is %s." % (sample_id, unit, nom["unit"]), False
    words = _slip(sample_id, text, v, nom["amount"], nom["unit"], u"nominal")
    if words:
        return u"refuse", words, True
    low, high = nom.get("low"), nom.get("high")
    if low is not None and high is not None:
        if v < low:
            return u"note", u"For %s, %s %s is under the accepted %s %s." % (sample_id, text, unit, _num(low), unit), False
        if v > high:
            return u"note", u"For %s, %s %s is over the accepted %s %s." % (sample_id, text, unit, _num(high), unit), False
    return u"", u"", False


def judge(sample_id, value, unit, nom):
    """The verdict on a sample amount: ("", "") accepted, ("note", words) needs
    a note, ("refuse", words) a slip to correct or confirm. A value that is not
    a plain number, or is 0 or less, is refused and only corrected."""
    return _judge(sample_id, value, unit, nom)[:2]


def _volume_judge(sample_id, value, target):
    bad = _refuse_value(sample_id, value, u"volume")
    if bad:
        return u"refuse", bad, False
    v = _number(value)
    t = _number(target)
    if v is None or t is None or t <= 0:
        return u"", u"", False
    words = _slip(sample_id, _text(value), v, t, u"mL", u"target")
    return (u"refuse", words, True) if words else (u"", u"", False)


def volume_judge(sample_id, value, target):
    """The final volume (mL) against the stage's target: a slip is refused;
    any other change needs nothing."""
    return _volume_judge(sample_id, value, target)[:2]


def _verdict(judged, value, confirmation):
    level, words, confirmable = judged
    outcome = {u"": u"accepted", u"note": u"note", u"refuse": u"refused"}[level]
    if confirmable and confirmation and _text(confirmation.get("note")) and _text(confirmation.get("by")) \
            and same_value(confirmation.get("value"), value):
        return {"level": u"", "outcome": u"confirmed", "confirmable": False,
                "words": CONFIRMED % (_text(confirmation.get("by")), _text(confirmation.get("note")))}
    return {"level": level, "words": words, "outcome": outcome, "confirmable": confirmable}


def verdict(sample_id, value, unit, nom, confirmation=None):
    """The verdict as a dict. `confirmation` is the member's kept confirmation
    (member_record.confirmation): it clears a slip for the same number only.
    A value that is not a number, or is 0 or less, is refused outright."""
    return _verdict(_judge(sample_id, value, unit, nom), value, confirmation)


def volume_verdict(sample_id, value, target, confirmation=None):
    return _verdict(_volume_judge(sample_id, value, target), value, confirmation)


# What the Check cell of an amount says, by state: icon name and words.
CHECK_STATES = ((u"ok", u"pass", u"In range"), (u"under", u"warn", u"Under range"),
                (u"over", u"warn", u"Over range"), (u"slip", u"fail", u"Slip"),
                (u"none", u"unjudged", u"No range"))


def check_state(value, nom):
    """The state of a typed or worked amount against the method's range, for
    the Check cell: "" (nothing to judge), "ok", "under", "over", "slip" or
    "none" (the method sets no range). A slip is five times off the nominal."""
    v = _number(value)
    if v is None or v <= 0:
        return u""
    if not nom or not nom.get("amount"):
        return u"none"
    amount = nom["amount"]
    if v >= SLIP * amount or v <= amount / SLIP:
        return u"slip"
    low, high = nom.get("low"), nom.get("high")
    if low is None or high is None:
        return u"none"
    return u"under" if v < low else u"over" if v > high else u"ok"


# ── units: what a reading was recorded in against what the method expects ──────

# SI prefixes of a mass (to g) and a volume (to mL); the lab's own unit list
# (the measurement units vocabulary) decides which units an instrument offers
_TO_G = {u"g": Decimal(1), u"mg": Decimal("0.001"), u"kg": Decimal(1000), u"ug": Decimal("0.000001")}
_TO_ML = {u"ml": Decimal(1), u"l": Decimal(1000), u"ul": Decimal("0.001")}


def dimension(unit):
    """(u"mass" | u"volume", the unit's size in g or mL), or None for a unit
    of any other kind."""
    key = _text(unit).lower().replace(u"µ", u"u").replace(u"μ", u"u")
    if key in _TO_G:
        return u"mass", _TO_G[key]
    if key in _TO_ML:
        return u"volume", _TO_ML[key]
    return None


def _plain_text(d):
    text = format(d.normalize(), u"f")
    return text if text not in (u"-0",) else u"0"


def convert(value, unit, expected, weighed=False):
    """(value written in the expected unit, u"") or (u"", the refusal). A unit of
    the expected one's dimension converts (mg to g, uL to mL); where a volume is
    expected and the reading was weighed, grams convert at the one density of the
    module (1.00 g/mL); a unit of another dimension is refused, naming both.
    No unit picked, or none expected, leaves the value as typed."""
    unit, expected = _text(unit), _text(expected)
    if not unit or not expected or _same_unit(unit, expected):
        return _text(value), u""
    d = _decimal(value)
    if d is None:
        return u"", NOT_A_NUMBER
    have, want = dimension(unit), dimension(expected)
    refusal = u"was recorded in %s, but %s is expected."  % (unit, expected)
    if have is None or want is None:
        return u"", refusal
    if have[0] == want[0]:
        return _plain_text(d * have[1] / want[1]), u""
    if weighed and have[0] == u"mass" and want[0] == u"volume":
        grams = d * have[1]
        return _plain_text(grams / Decimal(repr(DENSITY_G_PER_ML)) / want[1]), u""
    return u"", refusal
