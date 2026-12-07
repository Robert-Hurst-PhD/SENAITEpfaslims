# -*- coding: utf-8 -*-
"""Checks on the values recorded per member: pH, chlorine, and the spike volumes.

    ph_verdict(sample_id, value, rng)             -> (level, words)
    reading_verdict(sample_id, value, reading)    -> (level, words)
    chlorine_verdict(sample_id, primary, secondary) -> (level, words, qualify)
    secondary_needed(primary)                     -> bool
    chlorine_rows(members)                        -> the members that are checked
    is_total(values, role), native_total(members) -> the totals a lot row shows

A level is "" or "note" (needs a note) or "refuse". The chlorine check is
binary; a sample whose primary and secondary are both Positive takes the
"matrix not acceptable" qualifier (`qualify`). Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import re

NO_PH_RANGE = u"No pH range in the method profile"
CHLORINE = ((u"negative", u"Negative"), (u"positive", u"Positive"))
POSITIVE, NEGATIVE = u"positive", u"negative"


def _text(value):
    return (u"%s" % value).strip() if value is not None else u""


# a plain decimal number as written: no separator, no exponent, no words
_PLAIN = re.compile(r"^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)$")
MAX_DIGITS = 20


def _plain(value):
    text = _text(value)
    return len(text) <= MAX_DIGITS and bool(_PLAIN.match(text))


def _number(value):
    try:
        f = float(_text(value))
    except ValueError:
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _num(value):
    f = float(value)
    return (u"%d" % f) if f == int(f) else (u"%s" % round(f, 6))


def ph_verdict(sample_id, value, rng):
    """A reading outside the matrix's pH range needs a note. With no range,
    or no reading yet, nothing is judged."""
    if not _text(value):
        return u"", u""
    if not _plain(value):
        return u"refuse", u"%s: %s" % (sample_id, _not_a_number())
    v = _number(value)
    if not rng or v is None or rng[0] is None or rng[1] is None:
        return u"", u""
    low, high = float(rng[0]), float(rng[1])
    if v < low or v > high:
        return u"note", u"For %s, pH %s is outside %s to %s." % (sample_id, _text(value), _num(low), _num(high))
    return u"", u""


def _not_a_number():
    from senaite.pfas.amount_checks import NOT_A_NUMBER
    return NOT_A_NUMBER


def _places(text):
    text = _text(text)
    return len(text.split(u".", 1)[1]) if u"." in text else 0


def reading_verdict(sample_id, value, reading):
    """A Reading typed for a member: (level, words). A value that is not a
    plain number, or has more decimals than the Reading takes, is refused;
    outside its limits needs a note; blank needs a note when required."""
    reading = reading or {}
    label = _text(reading.get("label")) or u"The reading"
    text = _text(value)
    if not text:
        if reading.get("required"):
            return u"note", u"%s: %s needs a value or a note." % (sample_id, label)
        return u"", u""
    if not _plain(text):
        return u"refuse", u"%s: %s" % (sample_id, _not_a_number())
    d = reading.get("decimals")
    if isinstance(d, int) and not isinstance(d, bool) and _places(text) > d:
        return u"refuse", u"%s: %s takes %d decimal%s." % (sample_id, label, d, u"" if d == 1 else u"s")
    v = _number(text)
    low, high = _number(reading.get("min")), _number(reading.get("max"))
    if (low is not None and v < low) or (high is not None and v > high):
        if low is not None and high is not None:
            span = u"%s to %s" % (_num(low), _num(high))
        else:
            span = (u"%s or more" % _num(low)) if low is not None else (u"%s or less" % _num(high))
        return u"note", u"For %s, %s %s is outside %s." % (sample_id, label, text, span)
    return u"", u""


def secondary_needed(primary):
    return _text(primary).lower() == POSITIVE


def chlorine_verdict(sample_id, primary, secondary):
    primary, secondary = _text(primary).lower(), _text(secondary).lower()
    if not primary:
        return u"refuse", u"%s: the primary chlorine check is required." % sample_id, False
    choices = [k for k, _w in CHLORINE]
    if primary not in choices or (secondary and secondary not in choices):
        return u"refuse", u"%s: the chlorine check is Negative or Positive." % sample_id, False
    if secondary_needed(primary):
        if not secondary:
            return u"refuse", u"%s: a Positive primary needs the secondary check." % sample_id, False
        return u"", u"", secondary == POSITIVE
    return u"", u"", False


def chlorine_rows(members):
    """Samples only: a QC member is never checked for chlorine."""
    return [m for m in members or [] if m.get("role") == u"Sample"]


def _sum(values):
    total = 0.0
    for v in values:
        n = _number(v)
        if n is not None:
            total += n
    return total


def is_total(values, role):
    """The sum of the members' internal standard volumes for one role (µL)."""
    column = u"is_volume:%s" % role
    return _sum((v or {}).get(column) for v in (values or {}).values())


def native_total(members):
    """The sum of the spiked members' native spike volumes (µL)."""
    from senaite.pfas.extraction_batch import spike_of
    return _sum(spike_of(m, members)[1] for m in members or [])
