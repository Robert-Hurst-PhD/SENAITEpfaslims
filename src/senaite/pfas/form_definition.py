# -*- coding: utf-8 -*-
"""An extraction form: the definition of a method's stages as the analyst sees them.

A definition is {"schema": 1, "text": "normal", "stages": [stage, ...]}. A stage
holds the same questions and bound items as stage_form (its "fields"), each with
an element id (eid), and the layout of its blocks (size, rows, text, heading,
help and the share of the table each column takes). The method's facts (the
amounts per reagent, the final volume target, the equipment per matrix) stay in
the method profile and are merged onto the plan's stages.

    from_profile_stages(stages) -> definition       the first revision
    plan_stages(definition)     -> [stage]          what the guide and the record read
    merge_facts(stages, profile_stages, renames) -> [stage]
    problems(definition, profile) -> [words]        refusals
    warnings(definition, profile) -> [words]
    cross_checks(draft, in_force, profile) -> (refusals, warnings)
    changes(previous, draft)    -> [words]
    renames(previous, draft), compose_renames(maps), aliases(composed, stage, label)
    fingerprint(definition), stages_fingerprint(profile_stages)
    revision_words(form_id, rev), draft_words(form_id)

Pure; Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy
import hashlib
import re
import uuid

from senaite.pfas import stage_form
from senaite.pfas import logbook_schema as LS

SCHEMA = 1
SHARES = tuple(range(5, 65, 5))
AUTO = u"auto"
TABLE_SIZES = (u"fit", u"full")
ROW_SIZES = (u"normal", u"tall")
COL_MIN_PX = 48
FIRST_REVISION = u"First revision, made from the method's stages."

_FORM_ID = re.compile(r"^[A-Z][A-Z0-9.-]{0,23}$")
FORM_ID_WORDS = (u"A form id starts with a capital letter and holds capitals, digits, dots and "
                 u"hyphens, up to 24 characters.")
# the blocks that can be given a layout, and the ones whose table takes column widths
BLOCKS = tuple(sorted(set(stage_form.BLOCK_OF.values()) | set([u"homogenisation"])))
LOT_BLOCKS = (u"reagents", u"consumables")
# the cells of a lot row, in drawn order: a lot table takes a width for each
LOT_CELL_KEYS = (u"lot", u"left", u"qty", u"total", u"source", u"status")
# cells a lot row no longer draws (their buttons are the row's menu; the expiry and its chip
# sit under the lot number): a width a saved form gives one is still read without a problem
# and counts for nothing
RETIRED_LOT_CELL_KEYS = (u"scan", u"new-lot", u"expiry", u"in-date")
_LOT_BLOCK_WORDS = {u"reagents": u"reagents and standards", u"consumables": u"consumables"}
# the facts the method owns: never part of the form
FACT_KEYS = ("quantities", "final_volume_ml", "equipment_matrices")
# the words of today's cards, which the first revision keeps as headings and hints
CARD_WORDS = {
    u"reagents": (u"Reagents and standards used",
                  u"Pick the lot you used, or scan its label. Only lots that are in date and "
                  u"not quarantined are listed."),
    u"consumables": (u"Consumables used",
                     u"Tubes, vials, syringes and filters are recorded by lot, like reagents."),
    u"equipment": (u"Equipment used", u""),
    u"checks": (u"Checks", u""),
    u"solutions": (u"Solutions made at this stage", u""),
    u"pedigree": (u"Standard / IS Pedigree",
                  u"Record the full chain: CRM, stock, then working standard. This becomes the "
                  u"parentage record in the final PDF."),
}
SAMPLE_CARD_WORDS = {
    u"amount": (u"Sample amounts", u"Grams for a solid, mL for a water."),
    u"final_volume": (u"Final extract volumes", u"Each extract's final volume."),
    u"spe_port": (u"SPE ports", u""),
    u"": (u"Samples", u""),
}
PEDIGREE_WARNING = u"Standard pedigree records nothing at this stage"
MEMBER_WORD = re.compile(r"\bmembers?\b", re.I)

try:                                   # Python 2
    _TEXT = (basestring,)              # noqa: F821
except NameError:                      # Python 3
    _TEXT = (str,)


# ── small helpers ────────────────────────────────────────────────────────────

def _t(value):
    """A value as unicode text, never str() on a byte string."""
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


def _is_text(value):
    return isinstance(value, _TEXT + (bytes,))


def _stages(definition):
    st = (definition or {}).get("stages")
    return [s for s in st if isinstance(s, dict)] if isinstance(st, list) else []


def _fields(stage):
    return [f for f in (stage.get("fields") or []) if isinstance(f, dict)]


def _stage_words(stage, position=None):
    name = _t(stage.get("name"))
    if name:
        return name
    return u"Stage %s" % (position if position is not None else stage.get("order") or u"?")


def _hex(seed):
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8]


def new_eid(taken):
    """A fresh element id, e_<8 hex>, not among `taken`."""
    taken = set(taken or [])
    while True:
        eid = u"e_" + uuid.uuid4().hex[:8]
        if eid not in taken:
            return eid


def new_stage_id(taken):
    """A fresh stage id, s_<8 hex>, not among `taken`."""
    taken = set(taken or [])
    while True:
        sid = u"s_" + uuid.uuid4().hex[:8]
        if sid not in taken:
            return sid


def reading_name(label, taken):
    """The storage name of a Reading made from its label, unique among `taken`."""
    return LS.column_name(_t(label), set(taken or []))


def form_id_problem(form_id, taken_ids):
    """u"" when `form_id` is a valid, unused form id, else the words."""
    form_id = _t(form_id)
    if not _FORM_ID.match(form_id):
        return FORM_ID_WORDS
    if form_id in set(taken_ids or []):
        return u"%s is already a form." % form_id
    return u""


def suggest_form_id(code, taken_ids):
    """u"EF-" + code, made unique among `taken_ids` with -2, -3."""
    taken = set(taken_ids or [])
    base = re.sub(r"[^A-Z0-9.-]", u"-", u"EF-" + _t(code).upper())[:20]
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = u"%s-%d" % (base, n), n + 1
    return candidate


def revision_words(form_id, rev):
    return u"%s rev %s" % (_t(form_id), rev)


def draft_words(form_id):
    return u"%s DRAFT" % _t(form_id)


def fingerprint(definition):
    from senaite.pfas.esig import canonical
    return canonical.sha256_of(definition)


def stages_fingerprint(profile_stages):
    """The hash of the stages' content with the method's facts left out."""
    from senaite.pfas.esig import canonical
    rows = []
    for st in sorted([s for s in profile_stages or [] if isinstance(s, dict)],
                     key=lambda s: (s.get("order") or 0, _t(s.get("id")))):
        rows.append(dict((k, v) for k, v in st.items() if k not in FACT_KEYS))
    return canonical.sha256_of(rows)


# ── conversion ───────────────────────────────────────────────────────────────

def _eids(stage_id, fields):
    """Each element's id, the same every time the same stage is converted, so
    two conversions of one profile name their elements alike."""
    seen, out = {}, []
    for f in fields:
        seed = u"|".join([stage_id, _t(f.get("type")), _t(f.get("binding")), _t(f.get("role")),
                          _t(f.get("name")), _t(f.get("label"))])
        n = seen.get(seed, 0)
        seen[seed] = n + 1
        out.append(u"e_" + _hex(u"%s|%d" % (seed, n)))
    return out


def _column_elements(stage):
    """The stage's per-sample columns (stage_quantities.member_columns) as elements."""
    from senaite.pfas import stage_quantities
    out = []
    for key in stage_quantities.member_columns(stage):
        if key.startswith(stage_quantities.IS_VOLUME):
            role = key[len(stage_quantities.IS_VOLUME):]
            out.append({"type": "member_column", "binding": u"is_volume", "role": role, "label": role})
        else:
            out.append({"type": "member_column", "binding": key,
                        "label": stage_form.MEMBER_LABELS[key]})
    return out


def from_profile_stages(stages):
    """The definition a method's stages amount to: each stage's questions with
    element ids, the per-sample columns as elements, today's card words as
    headings and hints, and no method fact."""
    ordered = sorted([s for s in stages or [] if isinstance(s, dict)],
                     key=lambda s: (s.get("order") if isinstance(s.get("order"), int) else 0))
    out = []
    for i, st in enumerate(ordered, 1):
        sid = _t(st.get("id")) or u"stage_%d" % i
        fields = copy.deepcopy(stage_form.stage_fields(st))
        fields = [f for f in fields if isinstance(f, dict)]
        columns = [c for c in _column_elements(st)
                   if stage_form.column_key(c) not in [stage_form.column_key(f) for f in fields]]
        if columns:
            at = 0
            for j, f in enumerate(fields):
                if f.get("type") == "sample_capture":
                    at = j + 1
            fields[at:at] = columns
        for f, eid in zip(fields, _eids(sid, fields)):
            f.setdefault("eid", eid)
        blocks, capture = {}, u""
        for f in fields:
            b = stage_form.BLOCK_OF.get(f.get("type"))
            if f.get("type") == "sample_capture":
                capture = f.get("binding") or u""
            if b and b not in blocks:
                blocks[b] = {}
        for b in blocks:
            heading, hint = SAMPLE_CARD_WORDS[capture] if b == u"samples" else CARD_WORDS[b]
            blocks[b] = dict([(u"heading", heading)] + ([(u"help", hint)] if hint else []))
        stage = {"id": sid, "order": i, "name": _t(st.get("name")),
                 "description": st.get("description") or u"", "media": st.get("media") or u"",
                 "media_alt": st.get("media_alt") or u"", "fields": fields, "blocks": blocks}
        out.append(stage)
    return {"schema": SCHEMA, "text": u"normal", "stages": out}


def plan_stages(definition):
    """The stages the guide and the record read: each form stage, its derived
    keys made by stage_form.apply_fields, its layout kept."""
    out = []
    for st in _stages(definition):
        st = copy.deepcopy(st)
        out.append(stage_form.apply_fields(st, st.get("fields") or []))
    return out


def merge_facts(stages, profile_stages, composed_renames):
    """The stages with the method's facts of the profile stage of the same id.
    A fact keyed by a label that was renamed follows the rename; a fact already
    stored under the new label wins."""
    by_id = dict((_t(p.get("id")), p) for p in profile_stages or [] if isinstance(p, dict))
    renames = composed_renames or {}
    out = []
    for st in stages or []:
        st = copy.deepcopy(st)
        prof = by_id.get(_t(st.get("id")))
        moved = renames.get(_t(st.get("id"))) or {}
        if prof:
            for key in FACT_KEYS:
                if key not in prof:
                    continue
                value = copy.deepcopy(prof[key])
                if isinstance(value, dict):
                    kept = dict((k, v) for k, v in value.items() if k not in moved)
                    for old, new in moved.items():
                        if old in value and new not in value and new not in kept:
                            kept[new] = value[old]
                    value = kept
                st[key] = value
        out.append(st)
    return out


# ── renames ──────────────────────────────────────────────────────────────────

def _bound_items(definition):
    """{eid: (stage id, label)} of the bound items whose label is their key."""
    out = {}
    for st in _stages(definition):
        for f in _fields(st):
            if f.get("type") in stage_form.LISTED and f.get("eid"):
                out[f["eid"]] = (_t(st.get("id")), _t(f.get("label")))
    return out


def renames(previous, draft):
    """{stage id: {old label: new label}} for the bound items renamed, matched
    by element id."""
    before, out = _bound_items(previous), {}
    for eid, (sid, label) in _bound_items(draft).items():
        if eid in before and before[eid][1] and before[eid][1] != label:
            out.setdefault(sid, {})[before[eid][1]] = label
    return out


def compose_renames(maps):
    """One map from the oldest label to the newest, over `maps` (oldest first)."""
    composed = {}
    for m in maps or []:
        for sid, pairs in (m or {}).items():
            cur = composed.setdefault(sid, {})
            for old, new in pairs.items():
                for k, v in list(cur.items()):
                    if v == old:
                        cur[k] = new
                cur[old] = new
            for k in [k for k, v in cur.items() if k == v]:
                del cur[k]
            if not cur:
                del composed[sid]
    return composed


def aliases(composed, stage_id, label):
    """The older labels that now read `label` on the stage."""
    return sorted(old for old, new in ((composed or {}).get(stage_id) or {}).items() if new == label)


# ── problems ─────────────────────────────────────────────────────────────────

_TRAILING_UNIT = re.compile(r"^[^()\[\]]*( \([^()\[\]]+\))?$")


def _words_problem(text):
    """What is wrong with the words the lab enters (a label, heading or help):
    a bracket other than one trailing unit, or the word Member."""
    text = _t(text)
    if not text:
        return u""
    if not _TRAILING_UNIT.match(text):
        return (u"'%s' has a bracket: keep the words plain, and put a unit only at the end, "
                u"like Volume (mL)." % text)
    if MEMBER_WORD.search(text):
        return u"'%s' says Member: the word is Sample ID." % text
    return u""


def _share_ok(value):
    return value == AUTO or (isinstance(value, int) and not isinstance(value, bool) and value in SHARES)


def _layout_problems(where, kind, layout):
    errors = []
    if not isinstance(layout, dict):
        return [u"%s: the layout is not readable." % where]
    for key, scale, words in ((u"size", TABLE_SIZES, u"fit or full"), (u"rows", ROW_SIZES, u"normal or tall"),
                              (u"text", stage_form.TEXT_SIZES, u"normal, large or larger")):
        if layout.get(key) not in (None, u"") and layout.get(key) not in scale:
            errors.append(u"%s: the %s is %s." % (where, {u"size": u"table size", u"rows": u"row size",
                                                        u"text": u"text size"}[key], words))
    for key in (u"heading", u"help"):
        bad = _words_problem(layout.get(key))
        if bad:
            errors.append(u"%s: %s" % (where, bad))
        if key == u"heading" and MEMBER_WORD.search(_t(layout.get(key))) and not bad:
            errors.append(u"%s: the heading says Member: the word is Sample ID." % where)
    columns = layout.get("columns")
    if columns not in (None, {}):
        if not isinstance(columns, dict):
            errors.append(u"%s: the column widths are not readable." % where)
        elif kind in LOT_BLOCKS:
            for key, share in columns.items():
                if key not in LOT_CELL_KEYS and key not in RETIRED_LOT_CELL_KEYS:
                    errors.append(u"For %s, %s is not a lot cell." % (where, _t(key)))
                    break
                if not _share_ok(share):
                    errors.append(u"%s: a column takes 5 to 60 per cent in steps of 5, or Auto." % where)
                    break
        elif kind != u"samples":
            errors.append(u"%s: only the per-sample and lot tables take column widths." % where)
        else:
            for key, share in columns.items():
                if not _share_ok(share):
                    errors.append(u"%s: a column takes 5 to 60 per cent in steps of 5, or Auto." % where)
                    break
    return errors


# the amount's derived columns (bottle masses, target): drawn where the amount is entered by bottle,
# cylinder, mass or typed. They take a share only when the form sets one, so a form saved
# without any keeps the totals it was issued with.
DERIVED_WIDTH_KEYS = stage_form.DERIVED_AMOUNT_KEYS


def _drawn_keys(stage, profile, matrix, set_keys=()):
    """The keys of the per-sample columns drawn for a matrix, with any derived
    amount column the form gave a width."""
    keys = [c["key"] for c in stage_form.sample_columns(stage)]
    return keys + [k for k in DERIVED_WIDTH_KEYS if k in set_keys and k not in keys]


def _matrices(profile):
    names = [m for m in (profile or {}).get("supported_matrices") or [] if _is_text(m)]
    return names or [None]


def share_problems(definition, profile):
    """The column widths of a per-sample table add up to more than the table,
    for any matrix: set shares plus 5 for each Auto column over 100."""
    out, tables = [], [s for s in _stages(definition)
                       if ((s.get("blocks") or {}).get("samples") or {}).get("columns")]
    for matrix in _matrices(profile):
        for st in tables:
            columns = st["blocks"]["samples"]["columns"]
            if not isinstance(columns, dict):
                continue
            drawn = _drawn_keys(stage_form.apply_fields(st, st.get("fields") or []), profile, matrix, columns)
            total = 0
            for key in drawn:
                share = columns.get(key)
                total += share if isinstance(share, int) and not isinstance(share, bool) and share in SHARES else 5
            if total > 100:
                words = u"The column widths of the per-sample table"
                if len(tables) > 1:
                    words += u" at %s" % _stage_words(st)
                words += u" add up to more than the table"
                if matrix:
                    words += u" for %s" % _t(matrix)
                out.append(words + u".")
    out += _lot_share_problems(definition)
    return out


def _lot_share_problems(definition):
    """The widths of a lot table's drawn cells add up to more than the table: the
    set shares plus 5 for each Auto cell over 100."""
    out, stages = [], _stages(definition)
    for kind in LOT_BLOCKS:
        tables = [st for st in stages if isinstance(((st.get("blocks") or {}).get(kind) or {}).get("columns"), dict)
                  and st["blocks"][kind]["columns"]]
        for st in tables:
            columns = st["blocks"][kind]["columns"]
            total = 0
            for key in LOT_CELL_KEYS:
                share = columns.get(key)
                total += share if isinstance(share, int) and not isinstance(share, bool) and share in SHARES else 5
            if total > 100:
                words = u"The column widths of the lot table for %s" % _LOT_BLOCK_WORDS[kind]
                if len(tables) > 1:
                    words += u" at %s" % _stage_words(st)
                out.append(words + u" add up to more than the table.")
    return out


def _show_if_problems(stage, others, label_of):
    """A 'Show if' that names a question the stage does not ask earlier."""
    out, earlier = [], []
    for f in _fields(stage):
        if f.get("type") not in stage_form.GENERIC_TYPES:
            continue
        cond = f.get("show_if")
        if isinstance(cond, dict) and _t(cond.get("field")) and _t(cond.get("field")) not in earlier:
            ref = _t(cond.get("field"))
            out.append(u"%s is shown only when %s is answered, but %s is not asked earlier on this "
                       u"stage." % (_t(f.get("label")) or _t(f.get("name")), label_of(ref), label_of(ref)))
        earlier.append(_t(f.get("name")))
    return out


def _read_with_problems(where, stage, f):
    """A reading's "read with" names one of the stage's equipment types, and only
    an element that measures an amount can have one."""
    link = _t(f.get("read_with"))
    if not link:
        return []
    name = _label(f)
    if not stage_form.readable(f):
        return [u"For %s, %s can't be read with equipment, because it records no amount." % (where, name)]
    labels = stage_form.read_labels(stage)
    fam = stage_form.link_family(stage, link)
    # a link is the stage's own label, or a type of the same family as one of them (a stored
    # title and the method's label for it read differently)
    if link not in [_t(e) for e in labels] and not (
            fam and fam in [stage_form.link_family(stage, e) for e in labels]):
        return [u"For %s, %s is read with %s, which isn't on this stage's equipment." % (where, name, link)]
    return []


def _equipment_item_problems(where, stage):
    """The named equipment of a stage: a list of items, each by UID, once."""
    items = stage.get("equipment_items")
    if items in (None, []):
        return []
    if not isinstance(items, list):
        return [u"%s: the named equipment is not readable." % where]
    out, seen = [], set()
    for it in items:
        uid = _t(it.get("uid")) if isinstance(it, dict) else u""
        if not uid:
            out.append(u"%s: a named piece of equipment has no reference to the pool." % where)
        elif uid in seen:
            out.append(u"For %s, %s is named twice." % (where, _t(it.get("name")) or uid))
        seen.add(uid)
    return out


def problems(definition, profile):
    """Sentences for what stops a form being issued; [] when it can be."""
    if not isinstance(definition, dict) or not isinstance(definition.get("stages"), list):
        return [u"The form holds no stages."]
    out = []
    if definition.get("text") not in (None, u"") and definition.get("text") not in stage_form.TEXT_SIZES:
        out.append(u"The form's text size is normal, large or larger.")
    labels = {}
    for st in _stages(definition):
        for f in _fields(st):
            if f.get("type") in stage_form.GENERIC_TYPES and _t(f.get("name")):
                labels.setdefault(_t(f["name"]), _t(f.get("label")) or _t(f["name"]))

    def label_of(name):
        return labels.get(name) or _t(name).replace(u"_", u" ").capitalize()

    ids, eids, bound = set(), set(), {}
    stages = _stages(definition)
    for i, st in enumerate(stages, 1):
        where = _stage_words(st, i)
        sid = _t(st.get("id"))
        if not sid or sid in ids:
            out.append(u"Two stages share one id." if sid else u"A stage has no id.")
        ids.add(sid)
        if st.get("order") != i:
            out.append(u"%s: the stages are not numbered in order." % where)
        fields = st.get("fields")
        if not isinstance(fields, list):
            out.append(u"%s: the questions are not readable." % where)
            continue
        show_if = _show_if_problems(st, stages, label_of)
        errors = stage_form.validate(fields)
        if show_if:
            errors = [e for e in errors if u"show only if must name an earlier field" not in e]
        out += [u"%s: %s" % (where, e) if e.startswith(u"Question") else e for e in errors]
        out += [u"%s: %s" % (where, e) for e in show_if]
        for f in _fields(st):
            eid = _t(f.get("eid"))
            if eid and eid in eids:
                out.append(u"%s: two elements share one handle." % where)
            eids.add(eid)
            bad = [_words_problem(f.get("help"))]
            if not (f.get("type") == "member_column" and f.get("binding") == u"reading"):
                bad.append(_words_problem(f.get("label")))
            out += [u"%s: %s" % (where, b) for b in bad if b]
            out += _read_with_problems(where, st, f)
            if f.get("type") == "member_column" and f.get("binding") == u"is_volume":
                roles = [_t(x.get("label")) for x in _fields(st) if x.get("type") == "reagent_role"]
                if _t(f.get("role")) and _t(f.get("role")) not in roles:
                    out.append(u"For %s, %s isn't a reagent on this stage, so it has no volume column." %
                               (where, _t(f.get("role"))))
            if f.get("type") == "sample_capture" and f.get("binding"):
                key = u"capture:" + f["binding"]
                words = stage_form.CAPTURE_LABELS.get(f["binding"], key)
            else:
                key, words = stage_form.column_key(f), stage_form.column_heading(f)
            if key:
                if key in bound:
                    out.append(u"%s is already recorded at stage %s." % (words, bound[key]))
                else:
                    bound[key] = st.get("order")
        out += _equipment_item_problems(where, st)
        blocks = st.get("blocks") or {}
        if not isinstance(blocks, dict):
            out.append(u"%s: the layout is not readable." % where)
            continue
        for kind, layout in blocks.items():
            if kind not in BLOCKS:
                out.append(u"For %s, %s is not a block." % (where, _t(kind)))
                continue
            out += _layout_problems(where, kind, layout)
    out += share_problems(definition, profile)
    seen, unique = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


# ── warnings and cross-checks ────────────────────────────────────────────────

def _worksheet_roles(stage, profile):
    """The reagent roles of a stage whose method quantity is added once per worksheet."""
    prof = [p for p in (profile or {}).get("extraction_stages") or []
            if isinstance(p, dict) and _t(p.get("id")) == _t(stage.get("id"))]
    quantities = (prof[0].get("quantities") if prof else None) or {}
    return [role for role, q in quantities.items() if isinstance(q, dict) and q.get("basis") == "worksheet"]


def _per_worksheet_columns(definition, profile):
    out = []
    for st in _stages(definition):
        per = _worksheet_roles(st, profile)
        for f in _fields(st):
            if f.get("type") == "member_column" and f.get("binding") == u"is_volume" and _t(f.get("role")) in per:
                out.append(u"%s is added once per worksheet, so it has no per-sample column." % _t(f.get("role")))
    return out


def warnings(definition, profile):
    """Sentences for what an issue may do that the lab should know."""
    out = []
    for i, st in enumerate(_stages(definition), 1):
        real = [f for f in _fields(st) if f.get("type") != "section"]
        if not real:
            out.append(u"%s records nothing." % _stage_words(st, i))
        if any(f.get("type") == "pedigree" for f in real):
            out.append(PEDIGREE_WARNING)
    return out + _per_worksheet_columns(definition, profile)


def _roles(definition):
    """{eid: label} of the reagent roles of a form."""
    return dict((f.get("eid") or u"label:" + _t(f.get("label")), _t(f.get("label")))
                for st in _stages(definition) for f in _fields(st) if f.get("type") == "reagent_role")


def _equipment_family(label):
    from senaite.pfas.bench_queue import equipment_family
    return equipment_family(label)


def _lists_manifold(stages):
    from senaite.pfas.bench_queue import SPE_MANIFOLD
    return any(_equipment_family(_t(e)) == SPE_MANIFOLD for st in stages for e in st.get("equipment") or [])


def _pool_units():
    """{UID: units it measures in} of the equipment pool, or None when it cannot be read."""
    try:
        from senaite.pfas import facility_qc as fq
        return dict((u["id"], list(u.get("measures_in") or [])) for u in fq.list_units(False))
    except Exception:                                       # noqa: BLE001
        return None


def _unit_refusals(stages, pool):
    """A reading read with an equipment type whose named items include one with no
    units cannot be recorded: the item and the stage are named."""
    from senaite.pfas import bench_queue as bq
    out, seen = [], set()
    for st in stages:
        links = set(_t(f.get("read_with")) for f in _fields(st) if _t(f.get("read_with")))
        if not links:
            continue
        if pool is None:
            pool = _pool_units()
            if pool is None:
                return out
        for label in sorted(links):
            for item in bq.named_items(st):
                uid = _t(item.get("uid"))
                if (bq._matches(label, item) or (stage_form.link_family(st, label)
                                                 and stage_form.link_family(st, label) == bq.unit_family(_t(item.get("unit_type"))))
                        ) and uid in pool and not pool[uid] and (uid, st.get("order")) not in seen:
                    seen.add((uid, st.get("order")))
                    out.append(u"%s (%s) has no units, so a reading on %s cannot be recorded with it: set what it "
                               u"measures in under Equipment." % (_t(item.get("name")) or uid, _t(item.get("serial")),
                                                                  _stage_words(st)))
    return out


def cross_checks(draft, in_force, profile, pool=None):
    """(refusals, warnings) of a draft against the method's profile and the
    revision in force (None: the first revision's conversion of the profile).
    `pool` is {item UID: the units it measures in}; read from the equipment
    pool when not given."""
    from senaite.pfas import stage_quantities
    from senaite.pfas import labelled_standards
    profile = profile or {}
    if in_force is None:
        in_force = from_profile_stages(profile.get("extraction_stages") or [])
    stages, before = plan_stages(draft), plan_stages(in_force)
    refuse, warn = [], []
    amounts = (profile.get("nominal_amounts") or {})
    for matrix in sorted(amounts):
        row = amounts[matrix]
        if not (isinstance(row, dict) and row.get("measured_by") == u"weighed_bottle"):
            continue
        weighed = any(st.get("captures_samples") == u"amount" and
                      any(_equipment_family(_t(e)) == u"balance" for e in stage_quantities.equipment_for(st, matrix))
                      for st in stages)
        if not weighed:
            refuse.append(u"%s is weighed in the bottle, but the stage that records the amount lists no balance."
                          % _t(matrix))
    if (profile.get("extraction_batch") or {}).get("rotate_blank_port") and \
            not any(st.get("captures_samples") == u"spe_port" for st in stages):
        refuse.append(u"The method rotates the blank's port, so the form must record SPE port.")
    if labelled_standards.grid(profile) and not _roles(draft):
        refuse.append(u"The method configures isotope standards, but no stage of the form records a reagent.")
    if _lists_manifold(before) and not _lists_manifold(stages):
        warn.append(u"Worksheets will no longer be capped by the manifold's ports.")
    now_eids, now_labels = _roles(draft), set(_roles(draft).values())
    for key, label in sorted(_roles(in_force).items(), key=lambda kv: kv[1]):
        if key in now_eids or (key.startswith(u"label:") and label in now_labels):
            continue
        if label in now_labels and not key.startswith(u"label:") and not any(
                k for k in now_eids if k == key):
            pass
        warn.append(u"%s is no longer on any stage: its lot will not be recorded." % label)
    at_order = lambda defn: dict((st.get("order"), _t(st.get("id"))) for st in plan_stages(defn))
    old_at, new_at = at_order(in_force), at_order(draft)
    for row in profile.get("solvent_channels") or []:
        if isinstance(row, dict) and row.get("used_on") == u"spe" and isinstance(row.get("stage"), int):
            if old_at.get(row["stage"]) != new_at.get(row["stage"]):
                warn.append(u"SPE channel %s names stage %d, which is now a different stage."
                            % (_t(row.get("channel")), row["stage"]))
    refuse += _unit_refusals(stages, pool)
    from senaite.pfas.bench_queue import unpicked_labels
    for st in stages:
        for label in unpicked_labels(st):
            warn.append(u"No %s picked for stage %s" % (_t(label), st.get("order")))
    warn += _per_worksheet_columns(draft, profile)
    return refuse, warn


# ── change words ─────────────────────────────────────────────────────────────

def _index(definition):
    """{eid: (stage, element)} and {stage id: stage}."""
    by_eid, by_stage = {}, {}
    for st in _stages(definition):
        by_stage[_t(st.get("id"))] = st
        for f in _fields(st):
            if f.get("eid"):
                by_eid[f["eid"]] = (st, f)
    return by_eid, by_stage


def _label(f):
    return _t(f.get("label")) or _t(f.get("name")) or stage_form.column_heading(f) or u"an element"


def _moved(old, new):
    """The ids whose place changed between two orders of the same ids."""
    a = [x for x in old if x in new]
    b = [x for x in new if x in old]
    if a == b:
        return []
    single = [e for e in b if [x for x in a if x != e] == [x for x in b if x != e]]
    return single[:1] or [e for e, o in zip(b, a) if e != o]


def _share_words(value):
    return u"Auto" if value in (None, AUTO) else u"%d %%" % value


def _block_changes(old_st, new_st):
    out, order = [], new_st.get("order")
    old_b, new_b = old_st.get("blocks") or {}, new_st.get("blocks") or {}
    headings = dict((c["key"], c["heading"]) for c in stage_form.sample_columns(
        stage_form.apply_fields(new_st, new_st.get("fields") or [])))
    for kind in sorted(set(old_b) | set(new_b)):
        a, b = old_b.get(kind) or {}, new_b.get(kind) or {}
        name = stage_form.BLOCK_WORDS.get(kind, kind)
        name = name[:1].upper() + name[1:]
        for key in (u"heading", u"help"):
            if (a.get(key) or u"") != (b.get(key) or u""):
                out.append(u"%s at stage %s: the %s changed." % (name, order, key))
        for key, words in ((u"size", u"table size"), (u"rows", u"row size"), (u"text", u"text size")):
            if a.get(key) != b.get(key):
                out.append(u"%s at stage %s: %s %s to %s." % (name, order, words, a.get(key) or u"default",
                                                              b.get(key) or u"default"))
        ca, cb = a.get("columns") or {}, b.get("columns") or {}
        for key in sorted(set(ca) | set(cb)):
            if ca.get(key) != cb.get(key):
                out.append(u"%s at stage %s: %s width %s to %s." % (
                    name, order, headings.get(key) or key, _share_words(ca.get(key)), _share_words(cb.get(key))))
    return out


def _equipment_changes(old_st, new_st):
    """The named equipment added to or removed from a stage."""
    def by_uid(st):
        return dict((_t(i.get("uid")), i) for i in st.get("equipment_items") or [] if isinstance(i, dict))
    a, b = by_uid(old_st), by_uid(new_st)
    where = _stage_words(new_st)
    word = lambda i: _t(i.get("name")) + (u" (%s)" % _t(i.get("serial")) if _t(i.get("serial")) else u"")
    return ([u"%s: %s named as equipment." % (where, word(b[k])) for k in sorted(b, key=lambda k: word(b[k])) if k not in a] +
            [u"%s: %s no longer named as equipment." % (where, word(a[k])) for k in sorted(a, key=lambda k: word(a[k])) if k not in b])


_READING_KEYS = ("unit", "decimals", "min", "max")


def changes(previous, draft):
    """One line for each change a draft makes, matched by stage id and element id."""
    if previous is None:
        return [FIRST_REVISION]
    out = []
    if (previous.get("text") or u"normal") != (draft.get("text") or u"normal"):
        out.append(u"Form text size %s to %s." % (previous.get("text") or u"normal", draft.get("text") or u"normal"))
    old_e, old_s = _index(previous)
    new_e, new_s = _index(draft)
    for sid, st in new_s.items():
        if sid not in old_s:
            out.append(u"Stage added: %s." % _stage_words(st))
    for sid, st in old_s.items():
        if sid not in new_s:
            out.append(u"Stage removed: %s." % _stage_words(st))
    for sid in _moved([_t(s.get("id")) for s in _stages(previous)], [_t(s.get("id")) for s in _stages(draft)]):
        out.append(u"Stage %s moved from position %s to %s." % (
            _stage_words(new_s[sid]), old_s[sid].get("order"), new_s[sid].get("order")))
    for sid, st in new_s.items():
        old = old_s.get(sid)
        if old is None:
            continue
        if _t(old.get("name")) != _t(st.get("name")):
            out.append(u"Stage renamed: %s to %s." % (_stage_words(old), _stage_words(st)))
        if (old.get("description") or u"") != (st.get("description") or u""):
            out.append(u"%s: the instruction text changed." % _stage_words(st))
        if (old.get("media") or u"") != (st.get("media") or u"") or \
                (old.get("media_alt") or u"") != (st.get("media_alt") or u""):
            out.append(u"%s: the action image changed." % _stage_words(st))
        out += _block_changes(old, st)
        out += _equipment_changes(old, st)
        common_old = [f["eid"] for f in _fields(old) if f.get("eid") in new_e and new_e[f["eid"]][0] is st]
        common_new = [f["eid"] for f in _fields(st) if f.get("eid") in old_e and old_e[f["eid"]][0] is old]
        for eid in _moved(common_old, common_new):
            out.append(u"%s: %s moved." % (_stage_words(st), _label(new_e[eid][1])))
    for eid, (st, f) in new_e.items():
        if eid not in old_e:
            out.append(u"%s: %s added." % (_stage_words(st), _label(f)))
            continue
        old_st, old_f = old_e[eid]
        where = _stage_words(st)
        if _t(old_st.get("id")) != _t(st.get("id")):
            out.append(u"%s moved from %s to %s." % (_label(f), _stage_words(old_st), where))
        if _label(old_f) != _label(f):
            out.append(u"%s: %s renamed to %s." % (where, _label(old_f), _label(f)))
        keys = set(old_f) | set(f)
        if f.get("binding") == u"reading" and any(old_f.get(k) != f.get(k) for k in _READING_KEYS):
            out.append(u"%s: the unit or range of %s changed." % (where, _label(f)))
        rest = [k for k in keys if k not in ("label", "eid") and k not in _READING_KEYS and old_f.get(k) != f.get(k)]
        if f.get("binding") == u"reading" and not rest:
            continue
        if rest:
            out.append(u"%s: the settings of %s changed." % (where, _label(f)))
    for eid, (st, f) in old_e.items():
        if eid not in new_e:
            out.append(u"%s: %s removed." % (_stage_words(st), _label(f)))
    return out
