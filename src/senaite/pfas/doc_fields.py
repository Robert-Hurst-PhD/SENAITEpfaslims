# -*- coding: utf-8 -*-
"""The designer's field categories, once for every document.

Every designable document (certificate, batch record, preparation record,
QC Review, settings report, labels) lists its fields under the CATEGORIES
titles, in that order; tests/test_doc_fields.py checks each field is in
exactly one.

    grouped(fields, assign)  -> [(category, [(key, title, example)])]
    LAB_FIELDS, people(roles) -> the laboratory identity and signatory fields
                                 (same keys on every document)

Pure: Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

SAMPLE = "Sample information"
ANALYSIS = "Analysis information"
QC = "Quality control"
BATCH = "Batch & worksheet"
TRACE = "Traceability"
DEVIATIONS = "Deviations & corrections"
LAB = "Laboratory information"
PREPARER = "Preparer"
REVIEWER = "Reviewer"
DIRECTOR = "Director"
DOCUMENT = "Document control"

CATEGORIES = (SAMPLE, ANALYSIS, QC, BATCH, TRACE, DEVIATIONS, LAB,
              PREPARER, REVIEWER, DIRECTOR, DOCUMENT)

# the laboratory's identity: Print Settings (the certificate's own keys)
LAB_FIELDS = [
    ("lab_name", "Laboratory", "DEMO Laboratory"),
    ("lab_logo", "Logo", ""),
    ("lab_address", "Address", "1 Example Road, Example Town"),
    ("lab_phone", "Phone", "000-000-0000"),
    ("lab_email", "Email", "lab@example.org"),
    ("lab_accreditation", "Accreditation status", "ISO/IEC 17025:2017"),
]
LAB_IMAGES = ("lab_logo",)

# examples are visibly DEMO: the designer refuses fixed text that copies an
# example value, so an example must not be a word a layout would type
_ROLE = {"preparer": (PREPARER, "Preparer", "AN1", "DEMO chemist", "DEMO B.Sc."),
         "reviewer": (REVIEWER, "Reviewer", "AN2", "DEMO QA officer", "DEMO M.Sc."),
         "director": (DIRECTOR, "Laboratory Director", "AN3", "DEMO director", "DEMO Ph.D.")}


def people(roles=("preparer", "reviewer", "director")):
    """[(category, [fields])] for each signatory: name, title, credentials,
    date (not the director's) and signature -- the keys the certificate uses
    (preparer_name, ..., director_signature)."""
    out = []
    for role in roles:
        cat, title, name, job, cred = _ROLE[role]
        fs = [("%s_name" % role, title, name),
              ("%s_title" % role, "%s title" % title, job),
              ("%s_credentials" % role, "%s credentials" % title, cred)]
        if role != "director":
            fs.append(("%s_date" % role, "%s date" % title, "2026-10-05"))
        fs.append(("%s_signature" % role, "%s signature" % title, ""))
        out.append((cat, fs))
    return out


def people_images(roles=("preparer", "reviewer", "director")):
    return tuple("%s_signature" % r for r in roles)


def grouped(fields, assign):
    """[(category, [(key, title, example)])] in CATEGORIES order, empty
    categories left out. `assign`: {key: category}. A field without a
    category, or with one not in CATEGORIES, raises ValueError: no field may
    drop out of the designer."""
    by = dict((c, []) for c in CATEGORIES)
    for f in fields:
        cat = assign.get(f[0])
        if cat not in by:
            raise ValueError("field %s has no designer category (%r)" % (f[0], cat))
        by[cat].append(f)
    return [(c, by[c]) for c in CATEGORIES if by[c]]


# ── the pdfme fields every document builder places ──────────────────────────

def utext(v):
    """A value as unicode text, "" for None. A byte string (core gives
    titles and names as UTF-8 bytes) is decoded as UTF-8; a byte that is not
    UTF-8 reads as the replacement mark rather than stop what prints it."""
    if v is None:
        return ""
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return "%s" % (v,)


def as_text(v):
    """A value as a document field's text: "" for None, Yes / No for a flag,
    anything else as utext gives it."""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return utext(v)


def text_field(name, x, y, w, h, size=8, align="left", **kw):
    f = {"name": name, "type": "text", "position": {"x": x, "y": y}, "width": w,
         "height": h, "fontSize": size, "alignment": align, "content": ""}
    f.update(kw)
    return f


# a header logo is drawn at two thirds of the place its header gives it
LOGO_SCALE = 2.0 / 3.0


def header_logo_box(x, y, w, h, row_top, row_bottom):
    """(x, y, width, height) of a header logo: the one rule every designed
    header draws its logo by. LOGO_SCALE of its place (x, y, w, h) in both
    directions, so the picture keeps its proportions; about the place's own
    horizontal centre, so it stays where the place puts it; centred on the
    header row (row_top to row_bottom, the lines beside it). mm, to 0.01."""
    width, height = w * LOGO_SCALE, h * LOGO_SCALE
    return (round(x + (w - width) / 2.0, 2), round((row_top + row_bottom - height) / 2.0, 2),
            round(width, 2), round(height, 2))


def image_field(name, x, y, w, h, **kw):
    f = {"name": name, "type": "image", "position": {"x": x, "y": y}, "width": w,
         "height": h, "content": ""}
    f.update(kw)
    return f
