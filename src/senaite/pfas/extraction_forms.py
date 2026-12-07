# -*- coding: utf-8 -*-
"""The extraction forms store: one entry per method, one write-once annotation
per issued revision, and the frozen files of each revision.

The entry is JSON under ENTRY_KEY % method id. Each issued revision is its own
annotation, written once and never again, so a draft save never re-serialises
an issued revision. The index maps each form id to its method id. Reads use
`ann.get` and `json.loads`, so a page view writes nothing.

No function here tracks a change in Config History: the caller tracks first
(`track_entry`), straight after its gate and CSRF check, and then calls the
store.

The pure rules (definition, locks, change words) live in form_definition and
result_inputs; this module is the annotation shell around them.
"""
from __future__ import absolute_import, unicode_literals

import copy
import errno
import io
import json
import os
import re
import time

from senaite.pfas import form_definition as fd

ENTRY_KEY = "senaite.pfas.extraction_forms.f.%s"
REV_KEY = ENTRY_KEY + ".r%d"
INDEX_KEY = "senaite.pfas.extraction_forms.index"
GATE_SINCE_KEY = "senaite.pfas.extraction_forms.gate_since"
BACKFILL_KEY = "senaite.pfas.extraction_forms.backfill_runs"
HISTORY_STORE = "extraction_form"

DEFAULT_TITLE = u"Extraction form"
DRIFT_WORDS = u"The method's stages have changed since this draft was made. Check them against the draft."


class FormUnreadable(Exception):
    """A stored entry or revision that is not JSON."""


class StaleDraft(Exception):
    """A save over a draft someone else changed since it was opened."""


class IssueInProgress(Exception):
    """Another issue holds the revision's claim."""


class FrozenMismatch(Exception):
    """A frozen file that is missing or does not hash to the signed value."""


# ── small helpers ────────────────────────────────────────────────────────────

def stamp(epoch):
    """The stored UTC stamp ("2026-12-01T09:30:00Z") for epoch seconds. Built
    from the fields so no raw time formatting is added."""
    return u"%04d-%02d-%02dT%02d:%02d:%02dZ" % tuple(time.gmtime(epoch)[:6])


def _t(value):
    from senaite.pfas.doc_fields import utext
    return utext(value).strip()


def _ann(portal):
    from zope.annotation.interfaces import IAnnotations
    return IAnnotations(portal)


def _loads(raw, what):
    if raw is None or raw == "" or raw == b"":
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise FormUnreadable(u"The stored %s cannot be read." % what)
    if not isinstance(value, dict):
        raise FormUnreadable(u"The stored %s cannot be read." % what)
    return value


def _dumps(value):
    return json.dumps(value, sort_keys=True)


def _stamp_of(definition, who, when):
    from senaite.pfas.esig import canonical
    return canonical.sha256_of({"fingerprint": fd.fingerprint(definition), "by": _t(who), "at": _t(when)})


# ── reads ────────────────────────────────────────────────────────────────────

def read_entry(portal, method_id):
    """The entry of a method's form, or None. FormUnreadable on JSON it cannot parse."""
    return _loads(_ann(portal).get(ENTRY_KEY % method_id), u"form of %s" % _t(method_id))


def read_revision(portal, method_id, rev):
    return _loads(_ann(portal).get(REV_KEY % (method_id, int(rev))),
                  u"revision %s of the form of %s" % (rev, _t(method_id)))


def _index(portal):
    try:
        idx = _loads(_ann(portal).get(INDEX_KEY), u"forms index")
    except FormUnreadable:
        return {}
    return idx or {}


def entries(portal):
    """Every entry, in method id order."""
    out = []
    for method_id in sorted(set(_index(portal).values())):
        entry = read_entry(portal, method_id)
        if entry is not None:
            out.append(entry)
    return out


def method_for_form(portal, form_id):
    return _index(portal).get(_t(form_id))


def newest(entry):
    revs = [r for r in (entry or {}).get("revs") or [] if isinstance(r, int)]
    return max(revs) if revs else None


def ever_issued(entry):
    return newest(entry) is not None


def in_force(portal, method_id):
    """The newest revision, None while archived or none is issued."""
    entry = read_entry(portal, method_id)
    if entry is None or entry.get("archived") or not ever_issued(entry):
        return None
    return read_revision(portal, method_id, newest(entry))


def status(entry, revision):
    """The entry's status as words and an icon. `revision` is the revision in force."""
    if entry.get("archived"):
        return {"key": "archived", "words": u"Archived", "icon": "doc-archived", "warn": False}
    if not ever_issued(entry):
        return {"key": "draft", "words": u"Draft", "icon": "doc-draft", "warn": False}
    if revision is not None and revision.get("fingerprint") != fd.fingerprint(entry.get("draft") or {}):
        return {"key": "unissued", "words": u"Unissued changes", "icon": "doc-issued", "warn": True}
    rev = revision.get("rev") if revision is not None else newest(entry)
    return {"key": "issued", "words": u"Issued, rev %s" % rev, "icon": "doc-issued", "warn": False}


def track_entry(portal, method_id, action, reason=u""):
    """Register the entry, with its revisions, in Config History before a write."""
    from senaite.pfas import config_history

    def getter():
        entry = read_entry(portal, method_id)
        revisions = {}
        for rev in (entry or {}).get("revs") or []:
            revisions[u"%d" % rev] = read_revision(portal, method_id, rev)
        return {"entry": entry, "revisions": revisions}

    config_history.track(portal, HISTORY_STORE, method_id, getter, action=action, reason=reason)


# ── writes ───────────────────────────────────────────────────────────────────

def _write_entry(portal, entry):
    _ann(portal)[ENTRY_KEY % entry["method_id"]] = _dumps(entry)


def _write_index(portal, idx):
    _ann(portal)[INDEX_KEY] = _dumps(idx)


def _need(portal, method_id):
    entry = read_entry(portal, method_id)
    if entry is None:
        raise ValueError(u"There is no form for this method.")
    return entry


def _draft_into(entry, definition, who, when):
    entry["draft"] = copy.deepcopy(definition)
    entry["draft_by"] = _t(who)
    entry["draft_at"] = _t(when)
    entry["draft_fingerprint"] = _stamp_of(definition, who, when)


def new(portal, method_id, profile, who, when):
    """A form made from the method's stages. Refuses an existing entry."""
    from senaite.pfas import injection_names
    if read_entry(portal, method_id) is not None:
        raise ValueError(u"This method already has a form.")
    idx = _index(portal)
    stages = (profile or {}).get("extraction_stages") or []
    entry = {"id": fd.suggest_form_id(injection_names.method_code(profile, method_id), list(idx)),
             "method_id": method_id, "title": DEFAULT_TITLE, "revs": [], "signatures": {},
             "archived": False,
             "draft_source": {"from": u"method_stages", "rev": None,
                              "stages_fingerprint": fd.stages_fingerprint(stages)}}
    _draft_into(entry, fd.from_profile_stages(stages), who, when)
    idx[entry["id"]] = method_id
    _write_entry(portal, entry)
    _write_index(portal, idx)
    return entry


def save_draft(portal, method_id, definition, stamp, who, when, profile=None):
    """The draft saved, with the problems it has (never refused for them).
    StaleDraft when `stamp` is not the entry's draft_fingerprint."""
    from senaite.pfas import lab_time
    entry = _need(portal, method_id)
    if stamp != entry.get("draft_fingerprint"):
        raise StaleDraft(u"%s saved this at %s, after you opened it. Reload the page to see their changes." % (
            _t(entry.get("draft_by")), lab_time.show(entry.get("draft_at"))))
    _draft_into(entry, definition, who, when)
    _write_entry(portal, entry)
    return entry, fd.problems(entry["draft"], profile or {})


def set_form_id(portal, method_id, form_id):
    """u"" once set, else the words. Fixed from the first issue."""
    entry = _need(portal, method_id)
    if ever_issued(entry):
        return u"The form id is fixed once a revision has been issued."
    idx = _index(portal)
    taken = [k for k, v in idx.items() if v != method_id]
    words = fd.form_id_problem(form_id, taken)
    if words:
        return words
    form_id = _t(form_id)
    for k in [k for k, v in idx.items() if v == method_id]:
        del idx[k]
    idx[form_id] = method_id
    entry["id"] = form_id
    _write_entry(portal, entry)
    _write_index(portal, idx)
    return u""


def archive(portal, method_id):
    entry = _need(portal, method_id)
    entry["archived"] = True
    _write_entry(portal, entry)


def restore(portal, method_id):
    entry = _need(portal, method_id)
    entry["archived"] = False
    _write_entry(portal, entry)


def start_again(portal, method_id, profile, who, when):
    """The draft made again from the method's stages, while none has been issued."""
    entry = _need(portal, method_id)
    if ever_issued(entry):
        raise ValueError(u"A revision has been issued: start a draft from a revision instead.")
    stages = (profile or {}).get("extraction_stages") or []
    entry["draft_source"] = {"from": u"method_stages", "rev": None,
                             "stages_fingerprint": fd.stages_fingerprint(stages)}
    _draft_into(entry, fd.from_profile_stages(stages), who, when)
    _write_entry(portal, entry)
    return entry


def draft_from(portal, method_id, rev, who, when, profile=None):
    """The draft reset to an issued revision's definition."""
    entry = _need(portal, method_id)
    revision = read_revision(portal, method_id, rev) if rev in (entry.get("revs") or []) else None
    if revision is None:
        raise ValueError(u"There is no revision %s of this form." % rev)
    stages = (profile or {}).get("extraction_stages")
    entry["draft_source"] = {"from": u"revision", "rev": revision["rev"],
                             "stages_fingerprint": fd.stages_fingerprint(stages) if stages is not None else None}
    _draft_into(entry, revision["definition"], who, when)
    _write_entry(portal, entry)
    return entry


def drift_words(entry, profile):
    """What changed in the method's stages since the draft was made."""
    was = ((entry or {}).get("draft_source") or {}).get("stages_fingerprint")
    if not was:
        return []
    now = fd.stages_fingerprint((profile or {}).get("extraction_stages") or [])
    return [] if now == was else [DRIFT_WORDS]


def write_revision(portal, method_id, revision, signature_cache):
    """An issued revision written under its own key, once; then the entry's
    list of revisions, its signature cache and the index."""
    entry = _need(portal, method_id)
    key = REV_KEY % (method_id, int(revision["rev"]))
    ann = _ann(portal)
    if ann.get(key) is not None or revision["rev"] in (entry.get("revs") or []):
        raise ValueError(u"%s is already issued." % fd.revision_words(entry["id"], revision["rev"]))
    ann[key] = _dumps(revision)
    entry["revs"] = sorted(list(entry.get("revs") or []) + [revision["rev"]])
    entry.setdefault("signatures", {})[u"%d" % revision["rev"]] = signature_cache
    _write_entry(portal, entry)
    idx = _index(portal)
    idx[entry["id"]] = method_id
    _write_index(portal, idx)


# ── issue pieces ─────────────────────────────────────────────────────────────

def files_dir(form_id):
    """The folder of a form's frozen files."""
    base = os.path.dirname(os.environ.get("PFAS_PROFILES_PATH", "/data/qc/method_profiles.json"))
    safe = u"".join(c for c in _t(form_id) if c.isalnum() or c in u"_-.")
    return os.path.join(base, "extraction_forms", safe)


def gate_since(portal):
    raw = _ann(portal).get(GATE_SINCE_KEY)
    return _t(raw) or None


def set_gate_since(portal, when):
    _ann(portal)[GATE_SINCE_KEY] = _t(when)


def record_id(form_id, rev):
    return u"%s/%d" % (_t(form_id), int(rev))


def split_record_id(rid):
    form_id, _sep, rev = _t(rid).rpartition(u"/")
    return form_id, int(rev)


def issue_refusal(entry, revision_in_force, note, stamp, problems, lock_problems, cross_refusals):
    """The first refusal that needs no PDF, in the order of the issue: archived,
    no note, nothing to issue, a stale stamp, then the problems, the lock
    problems and the cross-check refusals (the lines of the first list that
    has any, one to a line)."""
    from senaite.pfas import lab_time
    if entry.get("archived"):
        return u"Restore it first."
    if not _t(note):
        return u"Say what this revision changes."
    if revision_in_force is not None and \
            fd.fingerprint(entry.get("draft") or {}) == revision_in_force.get("fingerprint"):
        return u"There's nothing to issue, because the draft is the same as %s." % fd.revision_words(entry["id"], revision_in_force["rev"])
    if stamp != entry.get("draft_fingerprint"):
        return u"%s saved this at %s, after you opened it. Reload the page to see their changes." % (
            _t(entry.get("draft_by")), lab_time.show(entry.get("draft_at")))
    for lines in (problems, lock_problems, cross_refusals):
        if lines:
            return u"\n".join(_t(x) for x in lines)
    return None


def prepare(entry, revision_in_force, locks, method_revision, method_fingerprint, who, when, note):
    """The revision record of an issue, without its PDF and signature."""
    draft = copy.deepcopy(entry["draft"])
    previous = (revision_in_force or {}).get("definition")
    rev = max([newest(entry) or 0, (revision_in_force or {}).get("rev") or 0]) + 1
    return {"rev": rev, "form": entry["id"], "method_id": entry["method_id"],
            "issued_at": _t(when), "issued_by": _t(who), "note": _t(note),
            "changes": fd.changes(previous, draft),
            "renames": fd.renames(previous, draft) if previous is not None else {},
            "fingerprint": fd.fingerprint(draft), "definition": draft,
            "locks": copy.deepcopy(locks or []),
            "method_revision": method_revision, "method_fingerprint": method_fingerprint}


def signed_content(revision):
    """What the issuer signs: the revision's bound parts, and nothing unsigned."""
    return {"kind": u"extraction_form", "form": revision["form"], "rev": revision["rev"],
            "fingerprint": revision["fingerprint"], "locks": copy.deepcopy(revision.get("locks") or []),
            "note": revision.get("note") or u"", "method_id": revision["method_id"],
            "method_revision": revision.get("method_revision"),
            "method_fingerprint": revision.get("method_fingerprint"),
            "pdf_sha256": revision.get("pdf_sha256")}


def record_hash(revision):
    from senaite.pfas.esig import canonical
    return canonical.sha256_of(signed_content(revision))


def _path(form_id, rev, suffix):
    return os.path.join(files_dir(form_id), u"rev-%04d%s" % (int(rev), suffix))


def _set_aside(path, now):
    n = 0
    while True:
        name = u"%s.set-aside-%d%s" % (path, int(now), u"" if n == 0 else u"-%d" % n)
        if not os.path.exists(name):
            os.rename(path, name)
            return
        n += 1


def _read_claim(path):
    try:
        with io.open(path, "r", encoding="utf-8") as fh:
            held = json.loads(fh.read())
    except (IOError, OSError, ValueError):
        return None
    return held if isinstance(held, dict) else None


def _claim_token(form_id, rev, fingerprint, who, note, method_id):
    from senaite.pfas.esig import canonical
    return canonical.sha256_of([_t(method_id), _t(form_id), int(rev), _t(fingerprint), _t(who), _t(note)])


def _in_progress(form_id, rev):
    return IssueInProgress(u"%s is being issued. Try again in a few minutes." % fd.revision_words(form_id, rev))


def claim(form_id, rev, fingerprint, who, note, method_id, now):
    """Who writes a revision's files, settled by a claim file created only if
    absent: {"claim", "when", "at"}. The same issue's fresh claim is returned
    again (a retry after a conflict, a second click) at the claim's time;
    another issue's fresh claim raises IssueInProgress. A stale claim, or files
    no claim names, are set aside beside them. `now` is epoch seconds."""
    import fcntl
    from senaite.pfas import method_revisions
    folder = files_dir(form_id)
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except OSError as exc:
            if exc.errno != errno.EEXIST:
                raise
    token = _claim_token(form_id, rev, fingerprint, who, note, method_id)
    claim_path = _path(form_id, rev, u".pdf.claim")
    when = stamp(now)
    lock = io.open(os.path.join(folder, u".issue.lock"), "a")
    try:
        for _try in range(method_revisions.ISSUE_LOCK_TRIES):
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (IOError, OSError):
                time.sleep(0.1)
        else:
            raise _in_progress(form_id, rev)
        held = _read_claim(claim_path)
        if held is not None:
            at = held.get("at")
            if isinstance(at, (int, float)) and now - at < method_revisions.ISSUE_SETTLE_SECONDS:
                if held.get("claim") == token:
                    return {"claim": held["claim"], "when": held.get("when") or when, "at": at}
                raise _in_progress(form_id, rev)
            _set_aside(claim_path, now)
        for leftover in (_path(form_id, rev, u".pdf"), _path(form_id, rev, u".json")):
            if os.path.exists(leftover):
                _set_aside(leftover, now)
        mine = {"claim": token, "when": when, "at": now}
        if not method_revisions._place(claim_path, _dumps(mine).encode("utf-8")):
            raise _in_progress(form_id, rev)
        return mine
    finally:
        lock.close()


def _holds(form_id, rev, claim_):
    held = _read_claim(_path(form_id, rev, u".pdf.claim"))
    if held is None or held.get("claim") != (claim_ or {}).get("claim"):
        raise _in_progress(form_id, rev)


def place_pdf(form_id, rev, pdf_bytes, claim):
    """The PDF placed under the claim, never over a file there, read back and
    hashed: the hash of the placed bytes (a retry signs the file already
    placed)."""
    from senaite.pfas import method_revisions
    from senaite.pfas.esig import canonical
    _holds(form_id, rev, claim)
    path = _path(form_id, rev, u".pdf")
    method_revisions._place(path, pdf_bytes)
    with io.open(path, "rb") as fh:
        return canonical.sha256_bytes(fh.read())


def place_json(form_id, rev, revision):
    """The whole revision record beside its PDF, never over a file there."""
    from senaite.pfas import method_revisions
    blob = json.dumps(revision, sort_keys=True, indent=2).encode("utf-8")
    method_revisions._place(_path(form_id, rev, u".json"), blob)


def frozen_pdf(form_id, rev, sha256):
    """The frozen PDF's bytes; FrozenMismatch when missing or not the signed file."""
    from senaite.pfas.esig import canonical
    try:
        with io.open(_path(form_id, rev, u".pdf"), "rb") as fh:
            blob = fh.read()
    except (IOError, OSError):
        raise FrozenMismatch(u"The frozen PDF of %s is missing." % fd.revision_words(form_id, rev))
    if canonical.sha256_bytes(blob) != sha256:
        raise FrozenMismatch(u"The frozen PDF of %s is not the file that was signed." % fd.revision_words(form_id, rev))
    return blob


# ── stages in force and the widened-lock refusals ────────────────────────────

def _ordered(stages):
    rows = [s for s in stages or [] if isinstance(s, dict)]
    return sorted(rows, key=lambda s: s["order"] if isinstance(s.get("order"), int) else 0)


def _revisions(portal, method_id, entry):
    return [r for r in (read_revision(portal, method_id, n) for n in sorted((entry or {}).get("revs") or []))
            if r is not None]


def composed_renames(portal, method_id):
    """{stage id: {oldest label: newest label}} over the issued revisions."""
    entry = read_entry(portal, method_id)
    return fd.compose_renames([r.get("renames") or {} for r in _revisions(portal, method_id, entry)])


def stages_in_force(portal, method_id, profile):
    """The method's stages: the profile's own until a revision has been issued,
    then the newest revision's stages (archived too) with the profile's method
    facts, carried through the renames."""
    entry = read_entry(portal, method_id)
    profile_stages = (profile or {}).get("extraction_stages") or []
    if not ever_issued(entry):
        return copy.deepcopy(_ordered(profile_stages))
    revision = read_revision(portal, method_id, newest(entry))
    if revision is None:
        return copy.deepcopy(_ordered(profile_stages))
    return fd.merge_facts(fd.plan_stages(revision["definition"]), profile_stages,
                          composed_renames(portal, method_id))


def first_issued_at(portal, method_id):
    revision = read_revision(portal, method_id, 1)
    return (revision or {}).get("issued_at") or None


def archived_refusal(portal, method_id):
    entry = read_entry(portal, method_id)
    if entry is not None and entry.get("archived") and ever_issued(entry):
        return u"%s is archived: restore it to start an extraction of this method." % entry["id"]
    return None


def _gaps(portal, method_id, profile):
    """(the revision in force, the labels of its results-class gaps)."""
    from senaite.pfas import result_inputs
    revision = in_force(portal, method_id)
    if revision is None:
        return None, []
    gaps = result_inputs.results_gaps(revision["definition"], result_inputs.needed(profile),
                                      composed_renames(portal, method_id))
    return revision, gaps


def widened_refusal(portal, method_id, profile, words=u"start"):
    """Why Start (words="start") or a method revision (words="method") is
    refused: the results need a value the revision in force does not record."""
    revision, gaps = _gaps(portal, method_id, profile)
    if revision is None or not gaps:
        return None
    what = u", ".join(gaps)
    form = fd.revision_words(revision["form"], revision["rev"])
    if words == u"method":
        return (u"The form wasn't issued. The results would need %s, which %s doesn't record. "
                u"Add it to the form's draft and issue the form first." % (what, form))
    return (u"This extraction can't start, because the method now needs %s, which %s doesn't record. "
            u"Issue a form revision that records it." % (what, form))


def widened_warnings(portal, method_id, profile):
    """The method-class values the revision in force does not record."""
    from senaite.pfas import result_inputs
    revision = in_force(portal, method_id)
    if revision is None:
        return []
    locks, renames = result_inputs.needed(profile), composed_renames(portal, method_id)
    results = set(result_inputs.form_problems(
        revision["definition"], [l for l in locks if l["class"] == u"results"], renames))
    return [w for w in result_inputs.form_problems(revision["definition"], locks, renames) if w not in results]


_PREREQUISITE = re.compile(r"^the method sets no (.+?) for ")


def _article(noun):
    return u"an" if noun[:1].lower() in u"aeiou" else u"a"


def _listed_labels(definition):
    """{stage id: set of the labels of its bound items}."""
    from senaite.pfas import stage_form
    out = {}
    for st in (definition or {}).get("stages") or []:
        if isinstance(st, dict):
            out[_t(st.get("id"))] = set(_t(f.get("label")) for f in st.get("fields") or []
                                        if isinstance(f, dict) and f.get("type") in stage_form.LISTED)
    return out


_FACT_NOUNS = ((u"quantities", u"quantities"), (u"equipment_matrices", u"equipment matrices"))


def issue_warnings(portal, method_id, draft, profile):
    """The Issue dialog's warnings that need the store, in order: a missing
    method prerequisite per matrix, a profile fact that follows a rename, a
    fact the draft orphans, a stage new in the draft."""
    from senaite.pfas import result_inputs
    profile = profile or {}
    entry = read_entry(portal, method_id)
    profile_stages = [s for s in profile.get("extraction_stages") or [] if isinstance(s, dict)]
    latest = read_revision(portal, method_id, newest(entry)) if ever_issued(entry) else None
    previous = latest["definition"] if latest is not None else fd.from_profile_stages(profile_stages)
    composed = composed_renames(portal, method_id)
    total = fd.compose_renames([composed, fd.renames(previous, draft)])
    before, after = _listed_labels(previous), _listed_labels(draft)
    out = []
    for matrix in profile.get("supported_matrices") or []:
        for need in result_inputs.prerequisites(profile, matrix):
            m = _PREREQUISITE.match(need)
            if m:
                out.append(u"Once this is issued, %s extractions can't start until the method sets %s %s for it."
                           % (_t(matrix), _article(m.group(1)), m.group(1)))
            else:
                out.append(u"Once this is issued, %s extractions can't start, because %s." % (_t(matrix), need))
    rename_lines, orphan_lines = [], []
    for st in sorted(profile_stages, key=lambda s: s["order"] if isinstance(s.get("order"), int) else 0):
        sid = _t(st.get("id"))
        number = st.get("order") if isinstance(st.get("order"), int) else u"?"
        moved, held = total.get(sid) or {}, after.get(sid) or set()
        for key, noun in _FACT_NOUNS:
            facts = st.get(key)
            if not isinstance(facts, dict):
                continue
            for label in sorted(facts):
                label = _t(label)
                if label in moved and moved[label] in held and moved[label] not in facts:
                    rename_lines.append(
                        u"The method profile keeps %s for '%s' at stage %s, which this revision calls '%s'. "
                        u"They follow the rename. Use Follow a rename in the method profile to store them "
                        u"under the new name." % (noun, label, number, moved[label]))
                elif label not in held and moved.get(label) not in held and (
                        label in (before.get(sid) or set()) or
                        (composed.get(sid) or {}).get(label) in (before.get(sid) or set())):
                    orphan_lines.append(
                        u"The method profile keeps %s for '%s' at stage %s, which this revision removes. "
                        u"They stay in the profile as an orphan." % (noun, label, number))
    out += rename_lines + orphan_lines
    known = set(_t(s.get("id")) for s in (previous or {}).get("stages") or [] if isinstance(s, dict))
    for st in (draft or {}).get("stages") or []:
        if isinstance(st, dict) and _t(st.get("id")) not in known:
            name = _t(st.get("name"))
            head = u"Stage %s, %s" % (st.get("order"), name) if name else u"Stage %s" % st.get("order")
            out.append(u"Once the form revision that adds %s is issued, set its method facts." % head)
    return out
