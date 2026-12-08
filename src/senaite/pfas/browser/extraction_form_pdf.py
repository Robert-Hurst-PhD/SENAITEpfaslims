# -*- coding: utf-8 -*-
"""The paper of an extraction form: the control block, the changes, the
history, the values the results need, one section per stage, and a footer on
every page. It is a redrawing for paper from the same definition and layout
model as the screen (extraction_stage.stage_view), printed by WeasyPrint.

    paper_html(portal, entry, revision, snapshot, live=None, when=None, who=None) -> unicode
    render_pdf(portal, request, method_id, rev=None, when=None, revision=None)    -> bytes
    method_snapshot(portal, method_id, method_revision)                           -> dict | None
    pdf_response(view, method_id, rev)                                            -> bytes | words

A revision of None is the draft: it prints DRAFT for its number and has no
issue line. An issued revision prints only what exists before its signature:
the issue line names the issuer, the time and the definition's fingerprint,
never the ledger row.

Python 2.7: text is unicode throughout (doc_fields.utext, never str()).
"""
from __future__ import absolute_import, unicode_literals

import base64
import copy
import io
import os

from senaite.pfas import form_definition as fd
from senaite.pfas import print_doc

esc = print_doc.esc

UNCONTROLLED = print_doc.UNCONTROLLED
SIGNED = u"Signed electronically"
NOT_ISSUED_NOTE = u"Changed since method revision %s, not issued"
NO_SNAPSHOT = u"No issued method revision is named, so the method's own facts are not printed."
NEW_STAGE = u"Set the method facts for this stage once the form revision that adds it is issued."
MISMATCH = u"The frozen PDF of %s does not match its signature. Tell the Lab Manager."
GLYPH_INK = u"lock"
BLANK_ROWS = 3
HERE = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(HERE, "static", "labgifs")
QUESTION_WIDTH = {u"sm": u"pd-q-sm", u"md": u"pd-q-md", u"lg": u"pd-q-lg", u"full": u"pd-q-full"}
TEXT_STEP = {u"large": u"pd-t-large", u"larger": u"pd-t-larger"}


def _t(value):
    if value is None:
        return u""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return u"%s" % value


# ── small drawing helpers ────────────────────────────────────────────────────

def _cell(tag, text, cls=u""):
    return u"<%s%s>%s</%s>" % (tag, u' class="%s"' % cls if cls else u"", text, tag)


def _table(head, rows, cls=u"", widths=None):
    """A table with its heading cells (text already escaped, optional
    width class per column) and its rows (lists of cell html)."""
    widths = widths or [u""] * len(head)
    out = [u'<table class="%s">' % (u"pd-fixed %s" % cls).strip()]
    out.append(u"<thead><tr>%s</tr></thead>" % u"".join(_cell(u"th", h, w) for h, w in zip(head, widths)))
    out.append(u"<tbody>%s</tbody></table>" % u"".join(
        u"<tr>%s</tr>" % u"".join(_cell(u"td", c, w) for c, w in zip(r, widths)) for r in rows))
    return u"".join(out)


def _blank(n, cols, widths=None):
    return [[u"&#160;"] * cols for _i in range(n)]


def _share_class(share):
    return u"pd-w%d" % share if isinstance(share, int) and not isinstance(share, bool) and share in fd.SHARES else u""


def _when_words(stamp):
    """A stored time as the laboratory's clock shows it, "2026-12-01 10:02"."""
    from senaite.pfas import lab_time
    return _t(lab_time.show(stamp)) if stamp else u""


def _date_words(stamp):
    """The issue date, "1 Dec 2026", on the laboratory's calendar."""
    from senaite.pfas import lab_time
    text = _t(lab_time.show(stamp, "utc", u"%d %b %Y")) if stamp else u""
    return text[1:] if text.startswith(u"0") else text


# ── the lock glyph ───────────────────────────────────────────────────────────

LOCK_WORDS = {u"results": u"Locked results", u"method": u"Locked method", u"system": u"Locked system"}


def _lock_glyph(cls):
    """The lock class's drawing as an image with its data in the page, and its
    class word beside it. The print engine on the server is an old WeasyPrint
    that draws no inline svg (the glyph left a blank gap), so the paper uses a
    PNG, as the logo does; the word makes it read the same without it."""
    from senaite.pfas import result_inputs
    from senaite.pfas.browser.extraction_form_pdf_icons import LOCK_PNG
    if cls not in result_inputs.CLASSES or cls not in LOCK_PNG:
        return u""
    return (u'<span class="pd-lock"><img class="pd-lock-img" src="data:image/png;base64,%s" width="10" '
            u'height="10" alt=""/><span class="pd-lock-word">%s</span></span>') % (
        LOCK_PNG[cls], esc(LOCK_WORDS.get(cls, u"Locked")))


def _lock_map(locks):
    """{column or element key: class} from the revision's locks."""
    out = {}
    for lock in locks or []:
        cls = lock.get("class")
        for key in (lock.get("key"), lock.get("binding")):
            if key and key not in out:
                out[key] = cls
        if lock.get("binding") == u"final_volume":
            out.setdefault(u"final_volume_ml", cls)
    return out


# ── the stage's first image frame ────────────────────────────────────────────

def _media_path(token):
    """The file a stage's image token names, or None. A token is checked
    before any path is made: a shipped animation, or an uploaded image."""
    import re
    token = _t(token).strip()
    if token.startswith(u"lib:"):
        name = token[4:]
        if re.match(r"^[a-z0-9_]{1,32}$", name):
            return os.path.join(LIB_DIR, name + ".gif")
        return None
    if re.match(r"^[0-9a-f]{32}\.(gif|png|jpg|jpeg)$", token):
        base = os.environ.get("PFAS_LOGBOOK_MEDIA_DIR", "/data/logbook_media")
        return os.path.join(base, token)
    return None


def first_frame_png(path):
    """The image's first frame as PNG bytes (Pillow), or None."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.seek(0)
            frame = im.convert("RGBA")
            buf = io.BytesIO()
            frame.save(buf, "PNG")
            return buf.getvalue()
    except Exception:                                       # noqa: BLE001
        return None


def _image_html(stage):
    path = _media_path(stage.get("media"))
    png = first_frame_png(path) if path else None
    if not png:
        return u""
    alt = _t(stage.get("media_alt")) or _t(stage.get("name"))
    return u'<p class="pd-media"><img alt="%s" src="data:image/png;base64,%s"/></p>' % (
        esc(alt), base64.b64encode(png).decode("ascii"))


# ── the method's facts, per stage and matrix ─────────────────────────────────

def _profile_of(value):
    """A profile whether given bare or as a snapshot's {"profile": ...}."""
    if isinstance(value, dict) and isinstance(value.get("profile"), dict):
        return value["profile"]
    return value if isinstance(value, dict) else {}


def _stage_of(profile, stage_id):
    for st in (profile or {}).get("extraction_stages") or []:
        if isinstance(st, dict) and st.get("id") == stage_id:
            return st
    return None


def _matrices_of(*profiles):
    out = []
    for p in profiles:
        for m in (p or {}).get("supported_matrices") or []:
            if m not in out and isinstance(m, type(u"")):
                out.append(m)
    return out


def _num(value):
    text = (u"%.6f" % value).rstrip(u"0").rstrip(u".")
    return text if text not in (u"", u"-0") else u"0"


def _facts(stage, matrix):
    """(quantities, final volume, equipment used, not used) of a stage for a
    matrix, as words."""
    from senaite.pfas import stage_quantities as sq
    quantities = []
    held = (stage or {}).get("quantities")
    for name in sorted(held) if isinstance(held, dict) else []:
        q = sq.quantity(stage, name, matrix)
        if not sq.applies(stage, name, matrix):
            quantities.append(u"%s: not used" % name)
        elif q and q["amount"] is not None:
            quantities.append(u"%s: %s %s" % (name, _num(q["amount"]), q["unit"]))
        else:
            quantities.append(u"%s: not set" % name)
    volume = sq.final_volume_target(stage)
    used = sq.equipment_for(stage, matrix)
    everything = [_t(e).strip() for e in (stage or {}).get("equipment") or [] if _t(e).strip()]
    return (u"; ".join(quantities), _num(volume) if volume is not None else u"",
            u"; ".join(used), u"; ".join(e for e in everything if e not in used))


def _method_table(stage_id, snapshot, live, method_revision):
    """The "From the method" table of one stage, or the words saying why none."""
    snap = _profile_of(snapshot)
    if not snap:
        return u'<p class="muted">%s</p>' % esc(NO_SNAPSHOT)
    st = _stage_of(snap, stage_id)
    if st is None:
        return u'<p class="muted">%s</p>' % esc(NEW_STAGE)
    live_stage = _stage_of(_profile_of(live), stage_id) if live is not None else None
    rows = []
    for matrix in _matrices_of(snap) or [u""]:
        facts = _facts(st, matrix)
        changed = live is not None and (live_stage is None or _facts(live_stage, matrix) != facts)
        rows.append([esc(matrix)] + [esc(f) for f in facts] +
                    [esc(NOT_ISSUED_NOTE % method_revision) if changed else u""])
    head = [u"Matrix", u"Quantities", u"Final volume (mL)", u"Equipment used", u"Not used", u"Note"]
    return u"<h3>From the method</h3>" + _table(head, rows, u"pd-method")


# ── a stage ──────────────────────────────────────────────────────────────────

def _field_type_words(f):
    from senaite.pfas import logbook_schema as LS
    labels = dict((t["type"], t["label"]) for t in LS.FIELD_TYPES)
    t = f.get("type")
    if t == "member_column":
        from senaite.pfas import stage_form
        return u"%s column" % stage_form.MEMBER_LABELS.get(f.get("binding"), _t(f.get("binding")))
    if t == "sample_capture":
        return u"Per-sample record: %s" % _t(f.get("binding"))
    return _t(labels.get(t) or {"reagent_role": u"Reagent or standard (lot)", "consumable": u"Consumable (lot)",
                                "equipment": u"Equipment", "confirmation": u"Check to tick",
                                "solutions": u"Solutions prepared", "pedigree": u"Standard pedigree"}.get(t, t))


def _element_label(f):
    from senaite.pfas import stage_form
    label = _t(f.get("label")) or _t(f.get("name"))
    if label:
        return label
    return _t(stage_form.CAPTURE_LABELS.get(f.get("binding")) or stage_form.MEMBER_LABELS.get(f.get("binding")))


def _range_words(f):
    lo, hi = f.get("min"), f.get("max")
    if lo in (None, u"") and hi in (None, u""):
        return u""
    return u"%s to %s" % (_t(lo) if lo not in (None, u"") else u"", _t(hi) if hi not in (None, u"") else u"")


def _options_words(f):
    out = []
    for o in f.get("options") or []:
        out.append(_t(o.get("label") or o.get("value")) if isinstance(o, dict) else _t(o))
    return u"; ".join(out)


def _show_if_words(f, by_name):
    cond = f.get("show_if")
    if not isinstance(cond, dict):
        return u""
    ref = by_name.get(_t(cond.get("field")), _t(cond.get("field")))
    op = cond.get("op") or u"eq"
    if op == u"filled":
        return u"%s is answered" % ref
    word = {u"eq": u"is", u"ne": u"is not", u"in": u"is one of"}.get(op, op)
    val = cond.get("value")
    val = u", ".join(_t(v) for v in val) if isinstance(val, (list, tuple)) else _t(val)
    return u"%s %s %s" % (ref, word, val)


def _rules_table(stage, locks):
    from senaite.pfas import result_inputs, stage_form
    fields = [f for f in stage_form.stage_fields(stage) if isinstance(f, dict)]
    by_name = dict((_t(f.get("name")), _element_label(f)) for f in fields if f.get("name"))
    rows = []
    for f in fields:
        cls = locks.get(f.get("eid")) or locks.get(f.get("name")) or locks.get(stage_form.column_key(f)) or u""
        rows.append([esc(_element_label(f)), esc(_field_type_words(f)),
                     esc(u"Required" if f.get("required") else u"Optional"),
                     esc(_range_words(f)), esc(_t(f.get("pattern"))), esc(_options_words(f)),
                     esc(_show_if_words(f, by_name)),
                     esc(result_inputs.CLASS_WORDS.get(cls, u""))])
    if not rows:
        return u""
    head = [u"Element", u"Type", u"Required", u"Range", u"Pattern", u"Options", u"Shown when", u"Lock"]
    return u"<h3>Rules</h3>" + _table(head, rows, u"pd-rules")


def _question(f, size_cls):
    t = f.get("type")
    label = esc(_t(f.get("label")) or _t(f.get("name")))
    width = QUESTION_WIDTH.get(f.get("width"), u"pd-q-md")
    if t == "section":
        desc = _t(f.get("description"))
        return u'<div class="pd-section %s"><h3>%s</h3>%s</div>' % (size_cls, label,
                                                                     u"<p>%s</p>" % esc(desc) if desc else u"")
    help_ = _t(f.get("help"))
    hint = u'<p class="muted">%s</p>' % esc(help_) if help_ else u""     # the question's instructions, as the guide prints them
    if t == "checkbox":
        return u'<div class="pd-q %s"><span class="pd-tick">&#9744;</span> %s%s</div>' % (size_cls, label, hint)
    if t == "choice":
        opts = u"".join(u'<span class="pd-opt"><span class="pd-tick">&#9744;</span> %s</span>' % esc(
            _t(o.get("label") or o.get("value")) if isinstance(o, dict) else _t(o)) for o in f.get("options") or [])
        return u'<div class="pd-q %s"><div class="pd-q-label">%s</div>%s%s</div>' % (size_cls, label, hint, opts)
    if t == "table":
        cols = [esc(_t(c.get("label") or c.get("name"))) for c in f.get("columns") or [] if isinstance(c, dict)]
        return u'<div class="pd-q %s"><div class="pd-q-label">%s</div>%s%s</div>' % (
            size_cls, label, hint, _table(cols, _blank(BLANK_ROWS, len(cols))) if cols else u"")
    unit = u""
    box = u'<div class="pd-box-line %s">&#160;</div>' % (u"pd-box-tall" if t == "textarea" else width)
    return u'<div class="pd-q %s"><div class="pd-q-label">%s%s</div>%s%s</div>' % (size_cls, label, unit, hint, box)


def _block_head(it, default):
    heading = it.get("heading") or default[0]
    hint = it.get("help") if it.get("help") is not None else default[1]
    return u'<h3>%s</h3>%s' % (esc(heading), u'<p class="muted">%s</p>' % esc(hint) if hint else u"")


def _samples_table(columns):
    head, widths = [], []
    for c in columns:
        glyph = _lock_glyph(c.get("lock"))
        head.append(u"%s%s" % (esc(c["label"]), u" " + glyph if glyph else u""))
        widths.append(_share_class(c.get("share")))
    return _table(head, _blank(BLANK_ROWS, len(columns)), u"pd-samples", widths)


def _block(it, view, stage):
    from senaite.pfas import form_definition as FD
    from senaite.pfas import stage_form
    name = it["block"]
    size = TEXT_STEP.get((it.get("layout") or {}).get("text"), u"")
    items = it.get("items") or []
    words = FD.SAMPLE_CARD_WORDS.get(u"") if name == u"samples" else FD.CARD_WORDS.get(name, (u"", u""))
    if name == u"samples":
        words = it.get("words") or words
    head = _block_head(it, words)
    if name == u"samples":
        return u'<div class="pd-block %s">%s%s</div>' % (size, head, _samples_table(view["columns"]))
    if name in (u"reagents", u"consumables"):
        rows = [[esc(_element_label(f)), u"&#160;", u"&#160;"] for f in items] or _blank(1, 3)
        return u'<div class="pd-block %s">%s%s</div>' % (size, head, _table([u"Item", u"Lot", u"Qty"], rows, u"pd-lots"))
    if name == u"equipment":
        rows = [[esc(_element_label(f)), u"&#160;"] for f in items] or _blank(1, 2)
        named = u""
        from senaite.pfas.bench_queue import named_items
        listed = named_items(stage)
        if listed:
            # the items the form names for this stage, as they were when it was made
            named = _table([u"Named equipment", u"Serial number"],
                           [[esc(i.get("name") or u""), esc(i.get("serial") or u"")] for i in listed])
        return u'<div class="pd-block %s">%s%s%s</div>' % (
            size, head, _table([u"Equipment", u"Identifier"], rows), named)
    if name == u"checks":
        ticks = u"".join(u'<p class="pd-q"><span class="pd-tick">&#9744;</span> %s</p>' % esc(_element_label(f))
                         for f in items)
        return u'<div class="pd-block %s">%s%s</div>' % (size, head, ticks)
    if name == u"solutions":
        return u'<div class="pd-block %s">%s%s</div>' % (
            size, head, _table([u"Solution", u"Lot", u"Volume"], _blank(1, 3)))
    if name == u"pedigree":
        return u'<div class="pd-block %s">%s%s</div>' % (
            size, head, _table([u"Standard", u"Lot", u"Parent"], _blank(3, 3)))
    return u'<div class="pd-block %s"><h3>Homogenisation</h3>%s</div>' % (
        size, _table([u"Method", u"Done by"], _blank(1, 2)))


def _stage_html(stage, number, total, locks, snapshot, live, method_revision, form_text):
    from senaite.pfas import extraction_stage
    view = extraction_stage.stage_view(stage, [], u"", u"design", locks=locks, form_text=form_text)
    parts = [u'<div class="pd-stage"><h2>Stage %d of %d: %s</h2>' % (number, total, esc(stage.get("name")))]
    if stage.get("description"):
        parts.append(u"<p>%s</p>" % esc(stage["description"]))
    parts.append(_image_html(stage))
    for it in view["layout"]:
        if it.get("block"):
            parts.append(_block(it, view, stage))
        else:
            f = it["field"]
            parts.append(_question(f, TEXT_STEP.get(f.get("text"), u"")))
    parts.append(_rules_table(stage, locks))
    parts.append(_method_table(stage.get("id"), snapshot, live, method_revision))
    parts.append(u"</div>")
    return u"".join(parts)


# ── the parts around the stages ──────────────────────────────────────────────

def _locks_section(locks):
    from senaite.pfas import result_inputs
    if not locks:
        return u""
    rows = []
    for lock in locks:
        cls = lock.get("class")
        where = {u"stage": u"A stage", u"outside": u"Its own page", u"system": u"The system"}.get(
            lock.get("where"), _t(lock.get("where")))
        rows.append([u"%s %s" % (_lock_glyph(cls), esc(lock.get("label"))),
                     esc(result_inputs.CLASS_WORDS.get(cls, u"")), esc(where),
                     esc(u"; ".join(lock.get("matrices") or []) or u"Every matrix"), esc(lock.get("why"))])
    head = [u"Value", u"Class", u"Recorded", u"Matrices", u"Why"]
    return u"<h2>Values the results need</h2>" + _table(head, rows, u"pd-locks")


def _history(portal, entry, revision):
    """Revision, Date, By, Summary: By and Date from each revision's ledger
    row (the entry's signature cache); the revision being issued from its own
    record, which has no row yet."""
    from senaite.pfas import extraction_forms as ef
    rows = []
    for n in sorted(entry.get("revs") or []):
        rec = ef.read_revision(portal, entry["method_id"], n)
        if rec is None:
            continue
        cached = [c for c in (entry.get("signatures") or {}).get(u"%d" % n) or []
                  if isinstance(c, dict) and c.get("meaning") == u"issued"]
        row = cached[-1] if cached else {}
        by = row.get("fullname") or row.get("signer") or rec.get("issued_by")
        at = row.get("signed_at") or rec.get("issued_at")
        rows.append((n, rec, by, at))
    if revision is not None and revision.get("rev") not in (entry.get("revs") or []):
        rows.append((revision["rev"], revision, revision.get("issued_by"), revision.get("issued_at")))
    out = [[esc(fd.revision_words(entry["id"], n)), esc(_when_words(at)), esc(by),
            esc(u"; ".join(rec.get("changes") or []) or rec.get("note"))] for n, rec, by, at in rows]
    if not out:
        return u""
    return u"<h2>Revision history</h2>" + _table([u"Revision", u"Date", u"By", u"Summary of changes"], out, u"pd-history")


def _method_title(portal, entry, snapshot):
    prof = _profile_of(snapshot)
    try:
        from senaite.pfas import configured_methods
        title = configured_methods.label(portal, entry["method_id"])
    except Exception:                                       # noqa: BLE001
        title = u""
    return _t(title or prof.get("method_name") or entry["method_id"])


def footer_words(entry, revision, issued_by=None, issued_on=None, printed_at=None, printed_by=None):
    """The foot of every page. "Page x of y" is where the page counters go."""
    if revision is None:
        words = [u"%s · Page x of y" % fd.draft_words(entry["id"])]
        if printed_at:
            words.append(u"Printed %s%s" % (_t(printed_at), u" by %s" % _t(printed_by) if printed_by else u""))
        words.append(u"not for use")
        return u" · ".join(words)
    words = [u"%s · Page x of y" % fd.revision_words(entry["id"], revision["rev"])]
    if issued_on:
        words.append(u"Issued %s%s" % (_t(issued_on), u" by %s" % _t(issued_by) if issued_by else u""))
    words.append(UNCONTROLLED)
    return u" · ".join(words)


def _page_css(footer, draft):
    """The @page rules: the whole footer at the left, and DRAFT on every
    page of a draft. The page counters sit where the words say Page x of y."""
    before, _sep, after = footer.partition(u"Page x of y")
    content = u'"%s" counter(page) " of " counter(pages) "%s"' % (
        print_doc.css_string(before + u"Page "), print_doc.css_string(after))
    rules = [u"@bottom-left { content: %s; width: 100%%; white-space: normal; }" % content,
             u"@bottom-center { content: none; }", u"@bottom-right { content: none; }"]
    if draft:
        rules.append(u'@top-right { content: "DRAFT"; font-weight: 700; }')
    return u"@page { %s }" % u" ".join(rules)


def _draft_locks(live):
    """A draft has no stored locks (they are frozen at issue), so its paper reads the
    ones the live method profile needs now; none when the profile cannot be read."""
    from senaite.pfas import result_inputs
    if not live:
        return []
    try:
        return list(result_inputs.needed(live))
    except Exception:                                       # noqa: BLE001
        return []


def paper_html(portal, entry, revision, snapshot, live=None, when=None, who=None):
    """The whole document as HTML. `revision` None is the draft; `snapshot`
    is method_snapshot(...) for the revision's method revision; `live` the
    live profile, to mark facts changed since; `when` and `who` fill the
    draft footer's Printed line."""
    draft = revision is None
    definition = copy.deepcopy(entry.get("draft") if draft else revision.get("definition")) or {}
    locks = _draft_locks(live) if draft else list(revision.get("locks") or [])
    method_revision = u"" if draft else _t(revision.get("method_revision"))
    stages = fd.plan_stages(definition)
    lockmap = _lock_map(locks)
    form_text = definition.get("text") or u"normal"
    issued_on = u"" if draft else _date_words(revision.get("issued_at"))
    footer = footer_words(entry, revision, issued_by=None if draft else revision.get("issued_by"),
                          issued_on=issued_on, printed_at=when, printed_by=who)
    cells = [(u"Form", fd.draft_words(entry["id"]) if draft else fd.revision_words(entry["id"], revision["rev"])),
             (u"Revision", u"DRAFT" if draft else u"%d" % revision["rev"]),
             (u"Issued", u"" if draft else _when_words(revision.get("issued_at"))),
             (u"Issued by", u"" if draft else _t(revision.get("issued_by"))),
             (u"Method", u" ".join(x for x in (_method_title(portal, entry, snapshot),
                                               u"revision %s" % method_revision if method_revision else u"") if x))]
    try:
        ps = print_doc.print_settings(portal)
    except Exception:                                       # noqa: BLE001
        ps = {}
    # WeasyPrint draws it from a string, without the site: the logo is its picture
    logo = u""
    if ps.get("logo_url"):
        from senaite.pfas.browser.coa_document import _logo_uri
        logo = _logo_uri(ps)
    body = [print_doc.head_html(ps, _t(entry.get("title")) or u"Extraction form", cells, logo=logo)]
    if not draft:
        body.append(u'<p class="pd-issue">Issued by %s · %s · %s · %s</p>' % (
            esc(revision.get("issued_by")), esc(_when_words(revision.get("issued_at"))),
            esc(_t(revision.get("fingerprint"))[:12]), esc(SIGNED)))
        body.append(u"<h2>Change summary</h2>")
        if revision.get("note"):
            body.append(u"<p>%s</p>" % esc(revision["note"]))
        body.append(u"<ul>%s</ul>" % u"".join(u"<li>%s</li>" % esc(c) for c in revision.get("changes") or []))
    body.append(_history(portal, entry, revision))
    body.append(_locks_section(locks))
    for i, stage in enumerate(stages, 1):
        body.append(_stage_html(stage, i, len(stages), lockmap, snapshot, live, method_revision, form_text))
    css = u"\n".join([print_doc.font_face_css(), print_doc.CSS, _page_css(footer, draft)])
    return (u'<!DOCTYPE html><html><head><meta charset="utf-8"/><title>%s</title><style>%s</style></head>'
            u'<body class="pd"><div class="pd-form %s">%s</div></body></html>' % (
                esc(cells[0][1]), css, TEXT_STEP.get(form_text, u""), u"\n".join(b for b in body if b)))


# ── the pages' own entry points ──────────────────────────────────────────────

def method_snapshot(portal, method_id, method_revision):
    """The frozen profile of the method revision named by its major.sub label,
    or None when no such revision (or its snapshot) is kept."""
    from senaite.pfas import method_revisions
    for rec in method_revisions.records(portal, method_id):
        if method_revisions.label(rec) == _t(method_revision):
            return method_revisions.read_snapshot(method_id, rec)
    return None


def _live_profile(portal, method_id):
    from senaite.pfas import method_profile_store
    return method_profile_store.get_profile(portal, method_id)


def _user_label(portal, request):
    try:
        return print_doc.current_user_label(portal)
    except Exception:                                       # noqa: BLE001
        return u""


def render_pdf(portal, request, method_id, rev=None, when=None, revision=None):
    """The PDF bytes. With `revision` (a dict not yet stored: the issue path,
    before write_revision) it renders that revision as issued, its issue line
    naming its issuer and `when`. With `rev` it renders the stored revision.
    With neither it renders the draft marked DRAFT. ValueError names what is
    missing; ImportError means WeasyPrint is not installed."""
    from senaite.pfas import extraction_forms as ef
    entry = ef.read_entry(portal, method_id)
    if entry is None:
        raise ValueError(u"No extraction form for this method.")
    if revision is not None:
        revision = dict(revision)
        if when:
            revision["issued_at"] = when
    elif rev is not None:
        revision = ef.read_revision(portal, method_id, int(rev))
        if revision is None:
            raise ValueError(u"No such revision of %s." % entry["id"])
    snapshot = method_snapshot(portal, method_id, revision.get("method_revision")) if revision else None
    live = _live_profile(portal, method_id)
    printed = print_doc.now_label() if revision is None else None
    html = paper_html(portal, entry, revision, snapshot, live=live,
                      when=printed, who=_user_label(portal, request) if revision is None else None)
    from weasyprint import HTML
    return HTML(string=html).write_pdf()


def pdf_response(view, method_id, rev):
    """The frozen PDF of `rev` when its hash matches the signed one; the draft
    rendered on demand with no `rev`. Words, never a traceback, for anything
    else."""
    from senaite.pfas import extraction_forms as ef
    from senaite.pfas.browser.view_helpers import send_pdf
    portal, response = view._portal(), view.request.response
    entry = ef.read_entry(portal, method_id)
    if entry is None:
        response.setStatus(404)
        return u"No extraction form for this method."
    name = u"%s%s.pdf" % (entry["id"], u"-rev%s" % rev if rev else u"-draft")
    if rev:
        try:
            revision = ef.read_revision(portal, method_id, int(rev))
        except (TypeError, ValueError):
            revision = None
        if revision is None:
            response.setStatus(404)
            return u"No issued revision %s of %s." % (_t(rev), entry["id"])
        try:
            pdf = ef.frozen_pdf(entry["id"], revision["rev"], revision.get("pdf_sha256"))
        except ef.FrozenMismatch:
            response.setStatus(409)
            return MISMATCH % fd.revision_words(entry["id"], revision["rev"])
        return send_pdf(response, pdf, name)
    try:
        pdf = render_pdf(portal, view.request, method_id)
    except ImportError:
        response.setStatus(501)
        return u"PDF rendering (WeasyPrint) is not installed on this server."
    return send_pdf(response, pdf, name)
