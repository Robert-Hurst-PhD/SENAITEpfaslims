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


# ── the designed header and footer every printed lab document shares ────────
#
# The certificate's header: the laboratory's logo drawn by the header-logo
# rule in its place at the left, the laboratory's lines beside it (the name,
# the address line, phone and e-mail), the document's own title and numbers
# in the right-hand column, and a brand rule under them, on every page. The
# foot of every page: a thin rule over the document's own lines and its page
# number. mm on an A4 or Letter page.

# one line pitch for the laboratory's lines and the document's, the top of
# the second line, the rule under the header, and where content starts
HEADER_LINE = 4.2
HEADER_META = 16.0
HEADER_RULE = 29.6
CONTENT_TOP = 32.6
# the header block starts at its topmost line; the logo's place spans from
# here to the rule, and the laboratory's lines sit beside it
HEADER_TOP = 4.5
LOGO_WIDTH = 40.0
LAB_LEFT = 10.0 + LOGO_WIDTH + 3.0
LAB_RIGHT = 119.0
# the header row: the laboratory's lines and the document's, from the name's
# top to the last line's foot
HEADER_ROW = (9.0, HEADER_META + 2 * HEADER_LINE)
# the logo's place (x, y, width, height), and the logo drawn in it by the
# header-logo rule
LOGO_PLACE = (10.0, HEADER_TOP, LOGO_WIDTH, HEADER_RULE - HEADER_TOP)
LOGO_BOX = header_logo_box(*(LOGO_PLACE + HEADER_ROW))
# the document's column at the right of the header, and the width of a label in it
HEADER_COLUMN = 76.0
HEADER_LABEL = 25.0
# the fonts the header's name, title and numbers print in
HEAVY = "Nunito ExtraBold"
BOLD = "Nunito Sans Bold"
# the foot of the page: its rule, and the top of its first line, above the page's bottom edge
FOOT_RULE = 17.0
FOOT_TOP = 15.0
# a field on every page (document_templates.EVERY_PAGE)
EVERY_PAGE = "pfasEveryPage"
EVERY = {EVERY_PAGE: True}


def line_field(name, x, y, w, colour, weight=0.2, **kw):
    return dict({"name": name, "type": "line", "position": {"x": x, "y": y}, "width": w,
                 "height": weight, "readOnly": True, "color": colour}, **kw)


def lab_header(smallest=7):
    """The laboratory's half of the header, on every page: the logo drawn by
    the header-logo rule (LOGO_BOX in LOGO_PLACE), and beside it the
    laboratory's name, its address line (lab_identity.print_line), and its
    phone and e-mail. With no logo the lines move left into its place
    (document_templates.BESIDE, PLACE_LEFT). A long name or address prints
    smaller, never over the line under it, and never below `smallest`
    points (a record's floor; the certificate's own is 6)."""
    beside = dict(EVERY, pfasBeside="lab_logo")
    wide, line, meta = LAB_RIGHT - LAB_LEFT, HEADER_LINE, HEADER_META
    return [
        dict(image_field("lab_logo", *LOGO_BOX, **EVERY), pfasPlaceLeft=LOGO_PLACE[0]),
        text_field("lab_name", LAB_LEFT, HEADER_ROW[0], wide, 7, 14,
                   dynamicFontSize={"min": 9, "max": 14, "fit": "horizontal"}, fontName=HEAVY, **beside),
        text_field("lab_address", LAB_LEFT, meta, wide, line, 7.5,
                   dynamicFontSize={"min": smallest, "max": 7.5, "fit": "horizontal"}, **beside),
        text_field("lab_phone", LAB_LEFT, meta + line, 30, line, 7.5, **beside),
        text_field("lab_email", LAB_LEFT + 30, meta + line, wide - 30, line, 7.5, **beside),
    ]


def header_title(text, width, name="title"):
    """The document's title at the top of the header's right-hand column
    (`name`: a record whose data has a "title" of its own keeps its
    "doc_title")."""
    from senaite.pfas.print_style import PALETTE
    return text_field(name, width - 10.0 - HEADER_COLUMN, 9.5, HEADER_COLUMN, 6.5, 14, "right",
                      readOnly=True, content=text, fontName=HEAVY, fontColor=PALETTE["s-primary-dk"],
                      **EVERY)


def header_value(label_name, label, key, y, width):
    """[label, value]: one of the document's numbers in the header's
    right-hand column, its label at the left of the column and its value at
    the right."""
    x = width - 10.0 - HEADER_COLUMN
    return [text_field(label_name, x, y, HEADER_LABEL, HEADER_LINE, 8, readOnly=True, content=label,
                       **EVERY),
            text_field(key, x + HEADER_LABEL, y, HEADER_COLUMN - HEADER_LABEL, HEADER_LINE, 9, "right",
                       fontName=BOLD, **EVERY)]


def header_rule(width):
    """The brand rule under the header, the full width between the margins."""
    from senaite.pfas.print_style import PALETTE
    return line_field("header_rule", 10, HEADER_RULE, width - 20.0, PALETTE["s-primary-dk"], 0.8, **EVERY)


def footer_rule(width, height):
    """The thin rule at the foot of every page, over its lines."""
    from senaite.pfas.print_style import PALETTE
    return line_field("footer_rule", 10, height - FOOT_RULE, width - 20.0, PALETTE["s-input-border"], 0.3,
                      **EVERY)


def page_number(x, y, w, align="right"):
    """"Page x of y" on every page."""
    return text_field("pager", x, y, w, 5, 7, align, readOnly=True,
                      content="Page {currentPage} of {totalPages}", **EVERY)


def footer_words(name, text, variables, x, y, w, align="right", h=5):
    """The document's own numbers at its foot on every page: `text` with
    {key} for each data field in `variables` ("{doc_id} Rev. {revision}")."""
    return text_field(name, x, y, w, h, 7, align, type="multiVariableText", text=text,
                      variables=list(variables), content="{}", **EVERY)


# ── a stored design takes the shared header once ──────────────────────────────

def template_size(template):
    """(width, height) of a design's page in mm, or (None, None)."""
    base = template.get("basePdf") if isinstance(template, dict) else None
    if not isinstance(base, dict):
        return None, None
    try:
        return float(base.get("width") or 210.0), float(base.get("height") or 297.0)
    except (TypeError, ValueError):
        return None, None


# how far a stored field may be from its old box and still be in it (mm)
BOX_TOLERANCE = 0.01


def in_box(f, box):
    """Whether a field is in `box` (x, y, width, height), to BOX_TOLERANCE."""
    pos = f.get("position") or {}
    try:
        return all(abs(float(a) - b) < BOX_TOLERANCE for a, b in
                   zip((pos.get("x"), pos.get("y"), f.get("width"), f.get("height")), box))
    except (TypeError, ValueError):
        return False


def redraw_header(template, old, head, foot, shift, renames=None):
    """(template, changed): a stored design drawn before the shared header,
    with it. The fields of its old header (`old`, {name: box}) are taken out
    and the shared `head` and `foot` put in; a field named in `renames` is
    renamed (the old header's own rule under a record's fields); every
    other field, on every page, moves down by `shift` mm (up, when it is
    negative), except the foot's (its top in the page's bottom margin); the
    content's top margin moves with it, never above CONTENT_TOP.

    Only when each old field is there once, on the first page, in its old
    box, and every field that moves stays between CONTENT_TOP and the
    page's bottom margin; a field the design already has by a new field's
    name stays as it is. So it acts once: the new header is in other boxes.
    The input is not changed."""
    import copy
    pages = (template or {}).get("schemas") or []
    width, height = template_size(template)
    if not pages or width is None:
        return template, False
    at = {}
    for p, page in enumerate(pages):
        for f in page or []:
            if f.get("name") in old:
                at.setdefault(f["name"], []).append((p, f))
    if set(at) != set(old) or any(len(v) != 1 or v[0][0] != 0 or not in_box(v[0][1], old[k])
                                  for k, v in at.items()):
        return template, False
    pad = list(template["basePdf"].get("padding") or [0, 10, 18, 10]) + [10, 10, 18, 10]
    try:
        bottom = height - float(pad[2])
        moving = [f for page in pages for f in page or []
                  if f.get("name") not in old and float(f["position"]["y"]) < bottom - BOX_TOLERANCE]
        for f in moving:
            y = float(f["position"]["y"]) + shift
            if y < CONTENT_TOP - BOX_TOLERANCE or y + float(f.get("height") or 0) > bottom + BOX_TOLERANCE:
                return template, False
        top = max(CONTENT_TOP, float(pad[0]) + shift)
    except (KeyError, TypeError, ValueError):
        return template, False
    out = copy.deepcopy(template)
    renames = dict(renames or {})
    moved = set(id(f) for f in moving)
    for page, orig in zip(out["schemas"], pages):
        for f, o in zip(page or [], orig or []):
            if id(o) in moved and shift:
                f["position"] = dict(f["position"], y=round(float(f["position"]["y"]) + shift, 2))
            if f.get("name") in renames:
                f["name"] = renames[f["name"]]
    kept = set(f.get("name") for page in out["schemas"] for f in page or []) - set(old)
    head_names = set(f["name"] for f in head)
    new = [f for f in head + foot if f["name"] not in kept]
    first = [f for f in out["schemas"][0] or [] if f.get("name") not in old]
    out["schemas"][0] = ([f for f in new if f["name"] in head_names] + first +
                         [f for f in new if f["name"] not in head_names])
    out["basePdf"] = dict(out["basePdf"], padding=[round(top, 2)] + list(out["basePdf"].get("padding") or
                                                                       [0, 10, 18, 10])[1:])
    return out, True

