# -*- coding: utf-8 -*-
"""The e-signature of an extraction form revision: one ledger record per
revision (record id "<form id>/<rev>"), signed once with the meaning
"issued". One record per revision keeps each revision's row valid for its own
content: a later revision's row never supersedes it, and the store, not the
ledger, says which revision is in force.

signature_state recomputes the signed hash from the stored definition and the
PDF bytes on disk, never from the stored fingerprint and pdf_sha256 fields, so
an altered definition or a replaced file reads "Signed content changed"."""
from __future__ import absolute_import, unicode_literals

import io

KIND = "extraction_form"
MEANING = "issued"

NONE_WORDS = u"Not signed"
VALID_WORDS = u"Signed"
CHANGED_WORDS = u"Signed content changed"
WITHDRAWN_WORDS = u"A signature on this record was withdrawn"


def sign_issue(portal, request, form_id, rev, record_hash, note):
    """The issuer's signature on one revision; the ledger row. Raises
    SignatureRefused or ledger.LedgerError. Nothing is superseded."""
    from senaite.pfas import extraction_forms as ef
    from senaite.pfas.esig import signing
    return signing.sign(portal, request, KIND, ef.record_id(form_id, rev), int(rev), record_hash, MEANING,
                        note=note, auto_supersede=False)


def _pdf_sha256(form_id, rev):
    """The sha256 of the PDF now on disk, or None when there is none."""
    from senaite.pfas import extraction_forms as ef
    from senaite.pfas.esig import canonical
    try:
        with io.open(ef._path(form_id, rev, u".pdf"), "rb") as fh:
            return canonical.sha256_bytes(fh.read())
    except (IOError, OSError):
        return None


def current_hash(revision):
    """The record hash of a stored revision as its parts are now: the
    definition re-hashed and the placed PDF re-read."""
    from senaite.pfas import extraction_forms as ef
    from senaite.pfas import form_definition as fd
    live = dict(revision)
    live["fingerprint"] = fd.fingerprint(revision.get("definition") or {})
    live["pdf_sha256"] = _pdf_sha256(revision.get("form"), revision.get("rev"))
    return ef.record_hash(live)


def _words(state):
    return {"valid": VALID_WORDS, "withdrawn": WITHDRAWN_WORDS, "changed": CHANGED_WORDS,
            "none": NONE_WORDS}[state]


def signature_state(portal, entry, rev, path=None):
    """{"state": "valid"|"withdrawn"|"changed"|"none", "words", "signer", "at",
    "seq"} for one issued revision, read from the ledger against the hash
    recomputed now. `path` names another ledger file (tests)."""
    from senaite.pfas import extraction_forms as ef
    from senaite.pfas.esig import signing
    revision = ef.read_revision(portal, entry["method_id"], rev)
    out = {"state": "none", "words": NONE_WORDS, "signer": u"", "at": u"", "seq": None}
    if revision is None:
        return out
    st = signing.status(KIND, ef.record_id(entry["id"], rev), current_hash(revision), path=path)
    valid = st["valid"].get(MEANING)
    if st["changed"]:
        state = "changed"
    elif any(signing._entry(r).get("meaning") == MEANING and
             (valid is None or valid["seq"] < r["seq"]) for r in st["withdrawn"]):
        state = "withdrawn"
    elif valid is not None:
        state = "valid"
    else:
        return out
    row = valid
    if row is None:
        live = [r for r in st["live"] if signing._entry(r).get("meaning") == MEANING] or st["rows"]
        row = live[-1] if live else None
    out["state"], out["words"] = state, _words(state)
    if row is not None:
        e = signing._entry(row)
        out["signer"] = (e.get("signer") or {}).get("fullname") or signing.signer_of(row)
        out["at"] = e.get("signed_at") or u""
        out["seq"] = row["seq"]
    return out
