# -*- coding: utf-8 -*-
"""Issuing an extraction form: one action of the designer, handle_issue.

The order of work: every refusal that needs no PDF comes before anything is
written, and the signature's own checks run first as a pre-check, so only a
ledger failure can refuse after the files are placed.

    1  the gate, then CSRF
    2  Config History tracks the issue, before any write
    3-7 issue_refusal over the draft's problems, the lock problems and the
       cross-check refusals; then the issuer's credential, contact and image
    8  the revision record is prepared (fingerprint, changes, renames, locks)
    9  the claim: a retry reuses the files already placed, at the claim's time
    10 the PDF of the revision being issued is rendered as issued
    11 the PDF is placed and its placed bytes hashed
    12 the whole record is placed beside it
    13 the issuer signs the hash that binds the placed PDF
    14 the revision is written under its own key, with the signature cache
    15 the message

Python 2.7: text is unicode (doc_fields.utext).
"""
from __future__ import absolute_import, unicode_literals

import logging
import time

from senaite.pfas.doc_fields import utext

logger = logging.getLogger("senaite.pfas.browser.extraction_form_issue")

NOT_ALLOWED = u"Forbidden"
NO_FORM = u"No extraction form for this method."
ISSUED = (u"%s issued: new extractions follow it from now on. "
          u"Extractions already started keep the revision they started with.")
NO_PDF = u"The form wasn't issued, because its PDF couldn't be made. %s."


def _gate(view):
    from senaite.pfas.browser.perms import require_manager
    return require_manager(view.context, view.request)


def _csrf(view):
    """True when the request carries a valid token (or the host has no
    plone.protect); a posted form without one is refused."""
    try:
        from plone.protect import CheckAuthenticator
    except ImportError:
        return True
    try:
        CheckAuthenticator(view.request)
    except Exception:                                       # noqa: BLE001
        return False
    return True


def _portal(view):
    from bika.lims import api
    return api.get_portal()


def _now():
    return time.time()


def _locks_for(snapshot, profile):
    """The locks the revision records: the union over the issued method
    revision's snapshot and the live profile."""
    from senaite.pfas import result_inputs
    live = result_inputs.needed(profile)
    snap = (snapshot or {}).get("profile") if isinstance(snapshot, dict) else None
    return result_inputs.union(result_inputs.needed(snap), live) if snap else live


def _method_revision(portal, method_id):
    """(label, fingerprint) of the method revision in force, or (None, None)."""
    from senaite.pfas import method_revisions as mr
    last = mr.last_record(mr.records(portal, method_id))
    if last is None:
        return None, None
    return mr.label(last), last.get("fingerprint")


def _issuer(request):
    """(user id, full name, staff info) of the signer."""
    from senaite.pfas.esig import signing
    userid = signing.current_userid(request)
    info = signing._staff().staff_info(userid) if userid else {"has_contact": False}
    return userid, utext(info.get("fullname")) or userid, info


def _signing_refusal(request, userid, info):
    """The issuer (whoever has the account open: no password), contact and image, checked before any file is
    placed; the words, or None."""
    from senaite.pfas import extraction_form_signing as efs
    from senaite.pfas.esig import signing
    kind, why = signing.credential_for(request, userid, efs.KIND, efs.MEANING)
    msgs = signing.explain(signing.problems(efs.KIND, efs.MEANING, userid, [], info, kind or u""), why)
    return u" ".join(utext(m) for m in msgs) if msgs else None


def handle_issue(view, method_id):
    """Issue the draft of a method's form as its next revision: (ok, message).
    Nothing is written before every refusal that needs no PDF has passed."""
    from senaite.pfas import extraction_forms as ef
    from senaite.pfas import extraction_form_signing as efs
    from senaite.pfas import form_definition as fd
    from senaite.pfas import method_profile_store
    from senaite.pfas.browser import extraction_form_pdf as efp
    from senaite.pfas.esig import ledger, signing
    request = view.request
    form = request.form
    if not _gate(view):
        return False, NOT_ALLOWED
    if not _csrf(view):
        return False, NOT_ALLOWED
    portal = _portal(view)
    note = utext(form.get("note")).strip()
    # the history entry comes before any write, so the issue is recorded
    ef.track_entry(portal, method_id, "issue", note)
    entry = ef.read_entry(portal, method_id)
    if entry is None:
        return False, NO_FORM
    in_force = ef.in_force(portal, method_id)
    profile = method_profile_store.get_profile(portal, method_id)
    draft = entry.get("draft") or {}
    method_revision, method_fingerprint = _method_revision(portal, method_id)
    snapshot = efp.method_snapshot(portal, method_id, method_revision) if method_revision else None
    locks = _locks_for(snapshot, profile)
    previous = (in_force or {}).get("definition")
    renames = fd.compose_renames([ef.composed_renames(portal, method_id),
                                  fd.renames(previous, draft) if previous is not None else {}])
    from senaite.pfas import result_inputs
    cross_refusals, _warnings = fd.cross_checks(draft, previous, profile)
    refusal = ef.issue_refusal(entry, in_force, note, utext(form.get("stamp")),
                               fd.problems(draft, profile), result_inputs.form_problems(draft, locks, renames),
                               cross_refusals)
    if refusal:
        return False, refusal
    userid, who, info = _issuer(request)
    refusal = _signing_refusal(request, userid, info)
    if refusal:
        return False, refusal
    when = ef_time(_now())
    prepared = ef.prepare(entry, in_force, locks, method_revision, method_fingerprint, who, when, note)
    rev, form_id = prepared["rev"], entry["id"]
    try:
        claim = ef.claim(form_id, rev, prepared["fingerprint"], who, note, method_id, _now())
    except ef.IssueInProgress as exc:
        return False, utext(exc.args[0]) if exc.args else u"This is being issued. Try again in a few minutes."
    prepared["issued_at"] = claim["when"]
    try:
        pdf = efp.render_pdf(portal, request, method_id, when=claim["when"], revision=prepared)
    except ImportError:
        return False, NO_PDF % u"WeasyPrint is not installed on this server"
    except Exception as exc:                                # noqa: BLE001
        logger.exception("the PDF of %s could not be made", fd.revision_words(form_id, rev))
        return False, NO_PDF % utext(exc)
    prepared["pdf"] = u"rev-%04d.pdf" % rev
    prepared["pdf_sha256"] = ef.place_pdf(form_id, rev, pdf, claim)
    prepared["signed"] = ef.signed_content(prepared)
    ef.place_json(form_id, rev, prepared)
    try:
        row = efs.sign_issue(portal, request, form_id, rev, ef.record_hash(prepared), note)
    except signing.SignatureRefused as exc:
        return False, u"Not issued: %s" % signing.reason(exc)
    except ledger.LedgerError as exc:
        return False, u"Not issued: %s" % signing.reason(exc)
    prepared["signature"] = {"seq": row["seq"], "hash": row["hash"], "record_hash": ef.record_hash(prepared)}
    ef.write_revision(portal, method_id, prepared, signing.cache([row]))
    return True, ISSUED % fd.revision_words(form_id, rev)


def ef_time(epoch):
    """A stored UTC stamp for the epoch seconds given."""
    from senaite.pfas import extraction_forms as ef
    return ef.stamp(epoch)
