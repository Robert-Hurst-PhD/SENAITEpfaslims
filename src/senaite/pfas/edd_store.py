# -*- coding: utf-8 -*-
"""The EDD export's stored settings.

The export is one tool; each delivery format is a PROFILE, and a profile
owns everything about its format:

    columns, aliases          the output columns and their headings
    defaults                  the lab's identity and default field values
    method_codes              per method: test code, prep method, unit codes
    value_lists               the format's valid codes (refreshable)
    qualifier_map, qc_type_map our qualifier / QC type -> the format's code
    analyte_naming            the format's analyte names and code overrides
                              (the CAS itself is the analyte's: its service's
                              PFAS tab, compound_library)
    matrix_map                our sample type -> the format's sample-type code
    source_matrix_map         a matrix whose code its sample point's water
                              source gives it (drinking water)
    value_words               the words for the codes a field sampler picks
    no_sample_reasons, field_parameters, field_units
                              what the field data EDD writes (edd_field)
    client_fields             what a client must give for this format

Storage:
    portal annotation  EDD_PROFILES_KEY  {profile id: json}
    client annotation  CLIENT_KEY        {edd_enabled, edd_profile,
                                          per_report_override_default,
                                          fields: {client field: value},
                                          report_tier, certificate_mono,
                                          interim_certificates}
    sample annotation  SAMPLE_TYPE_KEY   retired: a sample's sample-type code
                                         override (retire_sample_type_overrides)
    batch annotation   EXPORT_KEY        the export generated for a batch, and
                                         "deliveries": each report e-mail that
                                         attached it [{recipients, sent_at,
                                         filename, sha256}], append-only

Format-specific content (the default profile's seed, its forms and its
refresh) is in edd_profiles. Python 2.7.
"""
from __future__ import absolute_import, print_function, unicode_literals

import copy
import json
import logging
import re

from senaite.pfas import edd_profiles

logger = logging.getLogger("senaite.pfas.edd_store")

EDD_PROFILES_KEY = "senaite.pfas.edd_profiles"
CLIENT_KEY = "senaite.pfas.edd_client"
SAMPLE_TYPE_KEY = "senaite.pfas.edd_sample_type"
EXPORT_KEY = "senaite.pfas.edd_export"
DEFAULT_PROFILE_ID = edd_profiles.DEFAULT_PROFILE_ID

DEFAULT_CLIENT = {
    "edd_enabled": False,
    "edd_profile": DEFAULT_PROFILE_ID,
    "per_report_override_default": True,
    "fields": {},
    # the report tier a sample of this client reports at when it has none of
    # its own (report_tiers.tier_id_of)
    "report_tier": "T1",
    # the client's certificates print in black and white: the same layout
    # and words, meaning carried by text, weight and rules, never by colour
    "certificate_mono": False,
    # the client takes an interim certificate, released when the Analyst
    # submits the run (interim_certificates); the final follows verification
    "interim_certificates": False,
}


def sdg_prefix(defaults):
    """The sample delivery group ID is the prefix plus the batch ID. A
    profile saved with the old token pattern ("{prefix}-{batch_id}") keeps
    its output: the text around {prefix} folds into the prefix."""
    defaults = defaults or {}
    prefix = defaults.get("sdg_prefix") or u""
    fmt = defaults.get("sdg_format") or u""
    m = re.match(r"^(.*)\{prefix\}(.*)\{batch_id\}$", fmt)
    if m:
        return m.group(1) + prefix + m.group(2)
    return prefix


# ── Profiles ──────────────────────────────────────────────────────────────────

def _store(portal, key=EDD_PROFILES_KEY, create=True):
    from senaite.pfas.annotation_store import mapping
    return mapping(portal, key, create)


def get_edd_profiles(portal):
    """{profile id: profile}; the default profile is always present (its
    seed when the lab has none saved)."""
    out = {}
    for k, raw in list(_store(portal, create=False).items()):
        try:
            out[k] = json.loads(raw)
        except (ValueError, TypeError):
            continue
    for pid, prof in edd_profiles.seed_profiles().items():
        out.setdefault(pid, prof)
    return out


def saved_edd_profiles(portal):
    """{profile id: profile} the lab has saved, without the seed profiles
    get_edd_profiles adds for those never saved."""
    out = {}
    for k, raw in list(_store(portal, create=False).items()):
        try:
            out[k] = json.loads(raw)
        except (ValueError, TypeError):
            continue
    return out


def get_profile(portal, profile_id):
    profs = get_edd_profiles(portal)
    return profs.get(profile_id) or profs[DEFAULT_PROFILE_ID]


def section(profile, name):
    """A profile's section; one it does not carry comes from its format's
    seed (a profile made before the section existed)."""
    value = (profile or {}).get(name)
    if value is None:
        value = edd_profiles.format_of(profile).seed_profile().get(name)
    return copy.deepcopy(value)


def save_edd_profile(portal, profile_id, data):
    # the change history; track() decides if its failure blocks the save
    from senaite.pfas import config_history
    config_history.track(portal, 'edd_profile', profile_id,
                         lambda: get_edd_profiles(portal).get(profile_id),
                         label=u"EDD profile %s" % profile_id)
    _store(portal)[profile_id] = json.dumps(data)


def save_profile_section(portal, profile_id, name, value):
    prof = get_profile(portal, profile_id)
    prof[name] = value
    save_edd_profile(portal, profile_id, prof)


def clone_edd_profile(portal, source_id, new_id, new_name):
    src = get_profile(portal, source_id)
    new = copy.deepcopy(src)
    new["name"] = new_name or new_id
    new["base"] = source_id
    new["format"] = edd_profiles.format_of(src).PROFILE_ID
    save_edd_profile(portal, new_id, new)
    return new


def _new_id(portal, name):
    import re
    base = re.sub(r"[^a-z0-9_]+", "_", (name or u"").lower()).strip("_") or "profile"
    taken = set(get_edd_profiles(portal))
    pid, n = base, 2
    while pid in taken:
        pid, n = "%s_%d" % (base, n), n + 1
    return pid


def new_edd_profile(portal, name, format_id):
    """A new profile of a format that has a seed of its own (a column-mapped
    profile starts from its skeleton). Its id, or None for an unknown
    format."""
    fmt = edd_profiles.FORMATS.get(format_id)
    if fmt is None:
        return None
    prof = fmt.seed_profile()
    prof["name"] = name or prof.get("name") or format_id
    prof["format"] = prof["base"] = fmt.PROFILE_ID
    pid = _new_id(portal, prof["name"])
    save_edd_profile(portal, pid, prof)
    return pid


def clients_using(portal, profile_id):
    """The titles of the clients whose EDD settings name the profile."""
    from senaite.pfas.doc_fields import utext
    from bika.lims import api
    out = []
    for brain in api.search({"portal_type": [str("Client")]}):
        client = brain.getObject()
        if get_client_settings(client).get("edd_profile") == profile_id:
            out.append(utext(client.Title()))
    return sorted(out)


def delete_edd_profile(portal, profile_id):
    """Delete a stored profile: u"" when deleted, else why it was refused
    (the default profile; a profile a client uses). The deletion is
    recorded in the configuration history."""
    if profile_id == DEFAULT_PROFILE_ID:
        return u"The default profile cannot be deleted."
    if profile_id not in _store(portal):
        return u"There is no stored profile %s." % profile_id
    users = clients_using(portal, profile_id)
    if users:
        return u"Clients use this profile: %s. Choose another profile for them first." % u", ".join(users)
    from senaite.pfas import config_history
    config_history.track(portal, 'edd_profile', profile_id,
                         lambda: get_edd_profiles(portal).get(profile_id),
                         label=u"EDD profile %s" % profile_id)
    del _store(portal)[profile_id]
    return u""


def get_edd_profile_for_client(portal, client_cfg, profile_id=None):
    """(profile id, profile) an export uses: the one chosen for this export
    when it exists, else the client's (the default profile when it names
    none or one that no longer exists)."""
    profs = get_edd_profiles(portal)
    if profile_id and profile_id in profs:
        return profile_id, profs[profile_id]
    pid = (client_cfg or {}).get("edd_profile") or DEFAULT_PROFILE_ID
    if pid not in profs:
        pid = DEFAULT_PROFILE_ID
    return pid, profs[pid]


def profile_qualifier_dict(profile):
    """{our qualifier: the format's code}."""
    return dict((r["our_qualifier"], r.get("code", "")) for r in section(profile, "qualifier_map") or [])


def profile_qc_type_dict(profile):
    """{our QC type: the format's code}."""
    return dict((r["our_qc_type"], r.get("code", "")) for r in section(profile, "qc_type_map") or [])


def profile_tic_keywords(profile):
    """The analytes this profile reports as tentatively identified (TIC):
    only those the lab ticks (EDD config > Analytes), never a hard-coded
    list."""
    return frozenset(kw for kw, nm in (section(profile, "analyte_naming") or {}).items()
                     if (nm or {}).get("tic"))


def _get_cas_by_keyword(dashed=True, library=None):
    """{native keyword: CAS} from the compound library the services hold
    (or the given export)."""
    from senaite.pfas import compound_library, compound_library_store
    if library is None:
        library = compound_library_store.library()
    return compound_library.cas_by_keyword(library, dashed=dashed)


def profile_analyte_cas(profile, library=None):
    """{keyword: {cas_no, parameter_name, override_note}}: the profile's
    analyte naming over the master CAS (the compound library's; `library`
    an export to read instead of the services). A profile that names
    analytes covers exactly those (an unnamed one exports with no code,
    which the row check blocks); one with no naming at all covers every
    analyte the library knows, each with the format's "verify the name"
    note."""
    master = _get_cas_by_keyword(dashed=False, library=library)
    out = {}
    if not (profile or {}).get("analyte_naming"):
        note = getattr(edd_profiles.format_of(profile), "UNNAMED_NOTE", u"")
        out = dict((kw, {"cas_no": cas or "", "parameter_name": "", "override_note": note})
                   for kw, cas in master.items())
    for kw, nm in (section(profile, "analyte_naming") or {}).items():
        out[kw] = {"cas_no": nm.get("code_override") or master.get(kw, ""),
                   "parameter_name": nm.get("parameter_name", ""),
                   "override_note": nm.get("note", "")}
    return out


def exported_methods(profile):
    """The methods this profile exports: those it gives a code."""
    return sorted(mid for mid, c in (section(profile, "method_codes") or {}).items()
                  if any(v for k, v in (c or {}).items() if k != "method_id"))


def listed_analytes(profile, panels, library=None):
    """{keyword: {cas_no, parameter_name, override_note}} the Analytes tab
    lists: what the profile covers (profile_analyte_cas) and every analyte of
    the methods it exports (`panels` {method_id: [keyword]}), so a name a
    method's analyte lacks can be entered there. The export still covers
    what profile_analyte_cas covers, and refuses an analyte with no name."""
    out = profile_analyte_cas(profile, library=library)
    master = None
    for mid in exported_methods(profile):
        for kw in panels.get(mid) or []:
            if kw in out:
                continue
            if master is None:
                master = _get_cas_by_keyword(dashed=False, library=library)
            out[kw] = {"cas_no": master.get(kw, ""), "parameter_name": "", "override_note": ""}
    return out


def method_codes(profile, method_id):
    """The profile's codes for a method, or None when it has none for it
    (the export then refuses the method; another method's codes would
    report the results under the wrong test)."""
    codes = section(profile, "method_codes") or {}
    return codes.get(method_id) or None


def refresh_value_lists(portal, profile_id, upload_bytes):
    """Re-read the format's value lists from the state's file into one
    profile. {"updated", "errors"}."""
    prof = get_profile(portal, profile_id)
    fmt = edd_profiles.format_of(prof)
    lists, result = fmt.refresh_from_upload(section(prof, "value_lists") or {}, upload_bytes)
    if result.get("updated"):
        prof["value_lists"] = lists
        learned = result.get("words") or {}
        if learned:
            # the workbook's wording fills only the codes that have none
            prof["value_words"] = merge_words(section(prof, "value_words"), learned)
        save_edd_profile(portal, profile_id, prof)
    return result


def merge_words(have, learned):
    """`have` ({list: {code: words}}) with the `learned` words added for each
    code that has none; a code's words already there are the lab's and stay."""
    out = copy.deepcopy(have or {})
    for list_name, by_code in (learned or {}).items():
        mine = out.setdefault(list_name, {})
        for code, words in by_code.items():
            if not mine.get(code) and words:
                mine[code] = words
    return out


# ── Clients ───────────────────────────────────────────────────────────────────

def get_client_settings(client_obj):
    """A client's reporting settings ({edd_enabled, edd_profile,
    per_report_override_default, fields, report_tier, certificate_mono,
    interim_certificates})."""
    from zope.annotation.interfaces import IAnnotations
    raw = IAnnotations(client_obj).get(CLIENT_KEY)
    try:
        if raw:
            cfg = dict(copy.deepcopy(DEFAULT_CLIENT), **json.loads(raw))
            cfg["fields"] = dict(cfg.get("fields") or {})
            return cfg
    except (ValueError, TypeError):
        pass
    return copy.deepcopy(DEFAULT_CLIENT)


def save_client_settings(client_obj, data):
    from senaite.pfas.doc_fields import utext
    # the change history; track() decides if its failure blocks the save
    from senaite.pfas import config_history
    config_history.track(None, 'client_edd', client_obj.getId(),
                         lambda: get_client_settings(client_obj),
                         label=u"Client EDD settings: %s" % utext(client_obj.Title()))
    from zope.annotation.interfaces import IAnnotations
    IAnnotations(client_obj)[CLIENT_KEY] = json.dumps(data)


def client_field(cfg, key, default=u""):
    return ((cfg or {}).get("fields") or {}).get(key) or default


def is_edd_enabled(client_obj):
    return bool(get_client_settings(client_obj).get("edd_enabled"))


def certificate_mono(client_obj):
    """True when the client's certificates print in black and white."""
    if client_obj is None:
        return False
    return bool(get_client_settings(client_obj).get("certificate_mono"))


# ── Seed on install ───────────────────────────────────────────────────────────

# ── a batch's EDD as the Delivered EDDs list shows it ──────────────────────

# made: stored at publication and clean or with warnings; refused: stored
# with a blocking error and no file; none: not made yet; off: its client
# takes no EDD
EDD_MADE, EDD_REFUSED, EDD_NONE, EDD_OFF = u"made", u"refused", u"none", u"off"
EDD_SHOW = ((u"", u"Made"), (u"none", u"Not made"), (u"all", u"All"))


# ── Deliveries: each report e-mail that attached a batch's EDD ───────────────

DELIVERIES = "deliveries"


DOWNLOAD = u"download"


def delivery_entry(recipients, sent_at, filename, data, kind=None, by=None, interim=False):
    """One delivery: the addresses reached (a "Name <address>" read as
    its address), when (UTC ISO), the file's name and the SHA-256 of the
    exact bytes attached. A download is a delivery too: `kind` DOWNLOAD,
    `by` the user who took the file, no recipients. An EDD that went with
    an interim certificate is marked `interim`."""
    import hashlib
    from email.utils import parseaddr
    addrs = sorted(set((parseaddr(r)[1] or r).strip() for r in recipients or [] if (r or u"").strip()))
    if not isinstance(data, bytes):
        data = (data or u"").encode("utf-8")
    entry = {"recipients": addrs, "sent_at": sent_at, "filename": filename or u"",
             "sha256": hashlib.sha256(data).hexdigest()}
    if kind:
        entry["kind"] = kind
    if by:
        entry["by"] = by
    if interim:
        entry["interim"] = True
    return entry


def delivered_to(entry):
    """Whom a delivery reached, as a list says it: the addresses e-mailed,
    or "Downloaded by <user>"."""
    if (entry or {}).get("kind") == DOWNLOAD:
        return u"Downloaded by %s" % ((entry or {}).get("by") or u"—")
    return u", ".join((entry or {}).get("recipients") or []) or u"—"


def with_delivery(stored, entry):
    """The batch's EDD record with `entry` appended to its deliveries: a
    copy; the list only grows. A batch with no record gets one holding
    only its deliveries."""
    out = dict(stored or {})
    out[DELIVERIES] = list(out.get(DELIVERIES) or []) + [entry]
    return out


def carry_deliveries(old, new):
    """`new` (an EDD record about to replace `old`) with old's deliveries:
    storing the EDD again never loses what was sent."""
    kept = (old or {}).get(DELIVERIES)
    if kept:
        new = dict(new)
        new[DELIVERIES] = list(kept)
    return new


def last_delivery(stored):
    """The latest delivery on a batch's EDD record, or None."""
    sent = (stored or {}).get(DELIVERIES) or []
    return sent[-1] if sent else None


def edd_state(stored, enabled):
    """(key, text) of a batch's EDD: what the list says of it, its next
    step in the words. `stored` is the batch's EDD record (or None)."""
    if stored and not (set(stored) - set([DELIVERIES])):
        # never stored at publication, but sent with a report or downloaded
        if all(d.get("kind") == DOWNLOAD for d in stored.get(DELIVERIES) or []):
            return EDD_MADE, u"Downloaded"
        return EDD_MADE, u"Sent with the report"
    if stored:
        blocking = int(stored.get("blocking_count") or 0)
        if blocking:
            return EDD_REFUSED, u"Refused: %d blocking. Fix them, then build it again." % blocking
        warnings = int(stored.get("error_count") or 0)
        return EDD_MADE, (u"Made at publication, %d warnings" % warnings if warnings
                          else u"Made at publication")
    if not enabled:
        return EDD_OFF, u"Off for this client. Turn it on in Client reporting."
    return EDD_NONE, u"Not made yet. It's made when a sample of the batch is published."


def edd_filter(rows, show=u"", q=u""):
    """The batches a list shows: `show` "" those with an EDD made, "none"
    those without one (not made, refused or off), "all" every one; `q` a
    word in the batch or the client."""
    q = (q or u"").strip().lower()
    out = []
    for r in rows or []:
        made = r.get("edd_key") == EDD_MADE
        if (show == u"" and not made) or (show == u"none" and made):
            continue
        if q and q not in (u"%s %s" % (r.get("batch_id") or u"", r.get("client_title") or u"")).lower():
            continue
        out.append(r)
    return out


def seed_defaults(portal):
    """The default profile saved when the lab has none. Idempotent: never
    overwrites a saved profile."""
    store = _store(portal)
    for pid, prof in edd_profiles.seed_profiles().items():
        if pid not in store:
            store[pid] = json.dumps(prof)
            logger.info("EDD export: seeded profile %s", pid)
