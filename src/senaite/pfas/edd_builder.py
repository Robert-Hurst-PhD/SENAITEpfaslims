# -*- coding: utf-8 -*-
"""
The EDD export: a batch's results as a delivery file, in the format of the
client's EDD profile. Python 2.7.

Everything format-specific comes from the profile (edd_store): its
defaults, method codes, value lists, code maps (qualifiers, QC types,
sample types), analyte naming and the client fields. The rows are laid out in the default
format's columns (edd_profiles); a format whose module has its own
`generate` (a column-mapped profile: edd_facts) writes the delivery instead.

QC type, qualifier and sample-type codes: the profile's maps.
Result type codes: TRG (target), TIC (NC-flagged analyte), IS, SUR.
"""
from __future__ import absolute_import, print_function, unicode_literals

import csv
import io
import logging
from datetime import datetime

from senaite.pfas import edd_profiles as _formats
from senaite.pfas.edd_store import (
    client_field,
    get_client_settings,
    get_edd_profile_for_client,
    method_codes,
    profile_analyte_cas,
    profile_tic_keywords,
    profile_qc_type_dict,
    profile_qualifier_dict,
    sdg_prefix,
    section,
)

logger = logging.getLogger("senaite.pfas.edd_builder")

# the certificate's dilution qualifier (coa_format.D_CODE): never issued in an
# EDD, whose dilution factor carries it
DILUTION_CODE = "D"
# the certificate's above-the-range rule (coa_format.E_CODE): issued through
# the state's qualifier map like every internal code
ABOVE_RANGE_CODE = "E"


def certificate_codes(row_c):
    """The internal codes the certificate prints for one result, as the EDD
    issues them: N.D. for a non-detect (the certificate's U), the reporting
    rules' other codes (J) but not their D, and every stamped QC
    qualification, a lab code D included, then each code the batch or report
    carries (a rule's flag placed there: a flat file has only rows, so it
    lands on every row). A row without the split (rule_codes, qc_codes)
    reads its printed qualifiers, U dropped."""
    codes = ["N.D."] if row_c["detected"] is False else []
    if "rule_codes" in row_c or "qc_codes" in row_c:
        rule = [c for c in row_c.get("rule_codes") or [] if c not in ("U", DILUTION_CODE)]
        qc = [c for c in row_c.get("qc_codes") or [] if c and c != "U"]
        out = rule + [c for c in qc if c not in rule]
        out += [c for c in row_c.get("batch_codes") or [] if c and c != "U" and c not in out]
        # a flag's output: a certificate-only code is not issued, an
        # EDD-only one is (rule_flags)
        coa_only = set(row_c.get("coa_only_codes") or [])
        out = [c for c in out if c not in coa_only]
        out += [c for c in row_c.get("edd_codes") or [] if c and c not in out]
        return codes + out
    return codes + [c.strip() for c in (row_c.get("qualifiers") or "").split(",")
                    if c.strip() and c.strip() != "U"]


def lab_clock(value):
    """A recorded instant (a DateTime, or a naive UTC datetime) as a naive
    datetime on the laboratory's clock while its zone converts. Otherwise,
    or when it cannot be read, the value itself, so an unset zone writes
    exactly what it always did. A bare date is never shifted."""
    from senaite.pfas import lab_time
    if value is None or not lab_time.active():
        return value
    wall = lab_time.to_wall(value, "utc")
    return value if wall is None else wall


# The row layout -- columns, required fields, formatting and the per-row
# checks -- is the default format's (edd_profiles; pure, testable without
# Zope).
_FMT = _formats.FORMATS[_formats.DEFAULT_PROFILE_ID]
EDD_COLUMNS = _FMT.EDD_COLUMNS
_LAB_REQUIRED, _QC_REQUIRED = _FMT._LAB_REQUIRED, _FMT._QC_REQUIRED
_SOLID_SAMPLE_TYPES = _FMT._SOLID_SAMPLE_TYPES
_fmt_date, _fmt_time, _get_units = _FMT._fmt_date, _FMT._fmt_time, _FMT._get_units
_row_to_list, _validate_row = _FMT._row_to_list, _FMT._validate_row
WEIGHT_BASES = _FMT.WEIGHT_BASES


def weight_basis_for(weight_basis_map, matrix_title):
    """The format's WEIGHT_BASIS code the lab set for this matrix, or None
    when none is set or the value is not one of the format's codes."""
    code = ((weight_basis_map or {}).get(matrix_title or u"") or u"").strip().upper()
    return code if code in WEIGHT_BASES else None


def client_samples(samples, client_uid, client_of):
    """(the client's samples, the ids of those left out): an EDD sent to a
    client holds only that client's samples, so a sample of another client
    in the batch, or one whose client cannot be read, is left out by its
    id. With no client named every sample is kept. `client_of(sample)`
    gives a sample's client uid."""
    if not client_uid:
        return list(samples or []), []
    kept, left = [], []
    for sample in samples or []:
        try:
            uid = client_of(sample)
        except Exception:                                   # noqa: BLE001
            uid = None
        if uid and uid == client_uid:
            kept.append(sample)
        else:
            left.append(sample.getId())
    return kept, left


def batch_clients(samples, client_of, title_of):
    """[(client uid, title)] of the clients whose samples are in a batch,
    each once, in the order the samples come; a sample whose client cannot
    be read is skipped. The batch EDD page offers the choice when there is
    more than one."""
    out, seen = [], set()
    for sample in samples or []:
        try:
            uid, title = client_of(sample), title_of(sample)
        except Exception:                                   # noqa: BLE001
            continue
        if uid and uid not in seen:
            seen.add(uid)
            out.append((uid, title or uid))
    return out


class EDDBuilder(object):
    """
    Reads SENAITE batch/AR data and produces the EDD file of the client's
    profile.

    Usage:
        builder = EDDBuilder(portal)
        csv_str, errors = builder.generate_from_batch(batch_obj)
        filename = builder.filename_for_batch(batch_obj, client_cfg)
    """

    def __init__(self, portal):
        self.portal = portal
        self._use_profile({})

    def _use_profile(self, client_cfg, profile_id=None):
        """Everything the export reads comes from the profile (the one chosen
        for this export, else the client's): its defaults, method codes, code
        maps, analyte naming and valid codes (the CAS is the analyte
        service's own: compound_library)."""
        self._edd_profile_id, self._edd_profile = \
            get_edd_profile_for_client(self.portal, client_cfg, profile_id)
        prof = self._edd_profile
        self._lab_cfg = section(prof, "defaults") or {}
        self._qualifier_dict = profile_qualifier_dict(prof)
        self._qc_type_dict = profile_qc_type_dict(prof)
        self._analyte_cas = profile_analyte_cas(prof)
        from senaite.pfas import compound_library, compound_library_store
        self._roles = dict((kw, c.get("role")) for kw, c in
                           compound_library.compounds(compound_library_store.library()).items())
        self._tic = profile_tic_keywords(prof)
        # the format's valid concentration qualifiers: the profile's own
        # list, else its value list
        fmt = _formats.format_of(prof)
        self._valid_qualifiers = set(prof.get("valid_qualifiers") or
                                     (section(prof, "value_lists") or {}).get(fmt.QUALIFIER_LIST) or [])

    @staticmethod
    def _point_facts(ar):
        """The sample point's facts for the EDD (edd_field.point_facts)."""
        from senaite.pfas import edd_field
        try:
            sp = ar.getSamplePoint()
        except AttributeError:
            sp = None
        return edd_field.point_facts(sp) if sp else None

    def _get_method_cfg(self, method_id):
        """The profile's codes for the method; with none, a BLOCKING error
        naming the method (once per export) and no codes."""
        cfg = method_codes(self._edd_profile, method_id)
        if cfg is not None:
            return cfg
        if getattr(self, "_method_errors", None) is None:
            self._method_errors, self._methods_without_codes = [], set()
        missing = self._methods_without_codes
        if method_id not in missing:
            missing.add(method_id)
            prof = getattr(self, "_edd_profile", None) or {}
            if method_id:
                msg = (u"No {0} method codes for method {1} (test code, prep method, "
                       u"units): add them in EDD settings".format(
                           prof.get("state") or u"EDD", method_id))
            else:
                msg = (u"A sample's method could not be resolved, so it has no {0} "
                       u"test code: set the batch's method".format(
                           prof.get("state") or u"EDD"))
            self._method_errors.append({"row": 0, "field": "TEST", "type": "BLOCKING",
                                        "message": msg})
        return {}

    def _translate_qualifier(self, our_qual):
        if not our_qual:
            return ""
        return self._qualifier_dict.get(our_qual, our_qual)

    def _issue_qualifiers(self, codes, sample_id, keyword):
        """The state's LAB_QUALIFIER for a result's internal codes: each translated through the state profile's qualifier
        map, distinct, joined by the profile's `qualifier_separator` (default
        none: "U" + "J" -> "UJ"). An internal code with no state mapping, or
        a result that is not one of the state's valid codes, is a BLOCKING
        validation error: the EDD never passes an internal code through."""
        prof = getattr(self, "_edd_profile", None) or {}
        out = []
        for code in codes:
            if code not in self._qualifier_dict or not self._qualifier_dict[code]:
                self._qualifier_errors.append({
                    "row": 0, "field": "LAB_QUALIFIER", "type": "BLOCKING",
                    "message": "{0} {1}: internal qualifier {2!r} has no {3} code: map it "
                               "in EDD settings (qualifier map)".format(
                                   sample_id, keyword, code, prof.get("state") or "state")})
                continue
            mapped = self._qualifier_dict[code]
            if mapped not in out:
                out.append(mapped)
        issued = (prof.get("qualifier_separator") or "").join(out)
        valid = self._valid_qualifiers
        if issued and valid and issued not in valid:
            self._qualifier_errors.append({
                "row": 0, "field": "LAB_QUALIFIER", "type": "BLOCKING",
                "message": "{0} {1}: {2!r} (from {3}) is not a valid {4} qualifier: map "
                           "the combination in EDD settings".format(
                               sample_id, keyword, issued, ", ".join(codes),
                               prof.get("state") or "state")})
        return issued

    def _acquired(self, analysis):
        """When the analysis's result was acquired on the instrument (the
        worker's push log), else when it was captured in SENAITE."""
        from bika.lims import api as _a
        uid = _a.get_uid(analysis)
        if not hasattr(self, "_acq_by_uid"):
            # the certificate reads the same log (analysed_at)
            from senaite.pfas import analysed_at
            self._acq_by_uid = analysed_at.acquired_by_uid()
        at = self._acq_by_uid.get(uid)
        if at:
            try:
                return datetime.strptime(at[:19], "%Y-%m-%dT%H:%M:%S")
            except ValueError:
                pass
        try:
            # SENAITE's capture stamp (or a dilution's instant): a true instant
            return lab_clock(analysis.getResultCaptureDate())
        except AttributeError:
            return None

    def _extracted(self, analysis):
        """When the analysis's extraction (its worksheet's guided extraction)
        was finished; None when it was not."""
        try:
            ws = analysis.getWorksheet()
        except AttributeError:
            ws = None
        if ws is None:
            return None
        from senaite.pfas.browser.extraction_guide import _load_session
        from senaite.pfas import lab_time
        at = (_load_session(ws) or {}).get("finalized_at") or u""
        try:
            when = datetime.strptime(at[:19], "%Y-%m-%dT%H:%M:%S") if at else None
        except ValueError:
            return None
        if when is not None and not lab_time.active() and not getattr(self, "_tz_warned", False):
            self._tz_warned = True
            self._qualifier_errors.append({
                "row": 0, "field": "PREP_DATE", "type": "Lab",
                "message": "The laboratory time zone is not set: set it on Time & Language. Prep "
                           "dates are UTC while analysis dates are the instrument's clock."})
        # recorded in UTC; the analysis date is on the laboratory's clock
        return lab_clock(when)

    def _translate_qc_type(self, our_qc):
        if not our_qc:
            return "NA"
        return self._qc_type_dict.get(our_qc, our_qc)

    def _result_type_code(self, keyword, analysis_type="target"):
        if analysis_type in ("IS", "internal_standard"):
            return "IS"
        if analysis_type in ("SUR", "surrogate"):
            return "SUR"
        if keyword in self._tic:
            return "TIC"
        return "TRG"

    def _build_sdg(self, batch_id):
        return sdg_prefix(self._lab_cfg) + batch_id

    def generate_from_batch(self, batch_obj, client_obj=None, per_report_override=True, profile_id=None):
        """
        Generate EDD CSV for a SENAITE batch.

        batch_obj:            SENAITE Batch AT object
        client_obj:           SENAITE Client AT object (for project_site etc.)
        per_report_override:  if False, suppress EDD even for gov clients
        profile_id:           the profile chosen for this export (else the
                              client's)

        Returns: (csv_string, validation_errors, filename). A profile whose
        format writes its own delivery (a column-mapped profile) returns its
        delivery: one file's text, or a zip of its files as bytes.
        """
        client_cfg = get_client_settings(client_obj) if client_obj is not None else {}

        if not per_report_override:
            return ("", [], "")

        # the profile first: everything below reads it
        self._profile_override = profile_id
        self._use_profile(client_cfg, profile_id)
        lab = self._lab_cfg
        project_site = (
            client_field(client_cfg, "project_site") or
            (client_obj.Title() if client_obj else "") or
            ""
        )
        analysis_lab = (
            client_field(client_cfg, "analysis_lab_override") or
            lab.get("analysis_lab_code") or
            ""
        )
        self._unmapped_matrices = set()
        self._unset_weight_basis = set()
        self._rounding_errors = []
        self._qualifier_errors = []
        self._method_errors = []
        self._source_errors = []
        self._withheld = {}
        self._methods_without_codes = set()
        self._tz_warned = False

        # a format that writes its own delivery from the profile's data
        writer = getattr(_formats.format_of(self._edd_profile), "generate", None)
        if writer is not None:
            return writer(self, batch_obj, client_obj, client_cfg)

        batch_id = batch_obj.getId()
        sdg = self._build_sdg(batch_id)
        batch_date = getattr(batch_obj, "created", None)
        if callable(batch_date):
            batch_date = batch_date()

        rows_data = []
        all_errors = []

        # ── Collect field sample rows from the client's ARs in the batch ─────
        ars = self.batch_samples(batch_obj, client_obj)

        self._batch_sources = set(
            p["water_source"] for p in (self._point_facts(ar) for ar in ars)
            if p and p["water_source"])

        # Resolve the BATCH's method profile once: core Method via the
        # bridge, else the batch's extraction/run annotations. Rows speak the
        # batch's method, never client defaults.
        batch_profile_id = self._batch_method_profile(batch_obj)

        for ar in ars:
            ar_rows = self._ar_to_rows(
                ar, project_site, analysis_lab,
                sdg, batch_id, lab, client_cfg,
                batch_profile_id=batch_profile_id,
            )
            rows_data.extend(ar_rows)

        # ── Produce CSV (shaped by the EDD profile) ──────────────────────────
        csv_rows, row_errors = self._csv_rows(rows_data)
        all_errors.extend(row_errors)

        all_errors.extend(getattr(self, "_rounding_errors", []))
        all_errors.extend(getattr(self, "_qualifier_errors", []))
        all_errors.extend(getattr(self, "_method_errors", []))
        all_errors.extend(getattr(self, "_source_errors", []))
        from senaite.pfas import edd_field
        all_errors.extend(edd_field.withheld_errors(getattr(self, "_withheld", None)))
        for matrix in sorted(getattr(self, "_unmapped_matrices", set())):
            all_errors.append({
                "row": 0,
                "field": "SAMPLE_TYPE",
                "message": (
                    "No sample-type code configured for matrix {0!r} — "
                    "set it in the EDD profile's matrix map. Exporting "
                    "without it would state the wrong matrix.".format(matrix)),
                "type": "Lab",
            })

        for matrix in sorted(getattr(self, "_unset_weight_basis", set())):
            all_errors.append({
                "row": 0,
                "field": "WEIGHT_BASIS",
                "message": (
                    "No weight basis set for matrix {0!r}: choose WET, DRY, "
                    "LIP or NA in the EDD profile.".format(matrix)),
                "type": "Lab",
            })

        csv_str = self._csv_text(csv_rows)

        filename = self.filename_for_batch(batch_id, client_cfg)
        return (csv_str, all_errors, filename)


    def _csv_rows(self, rows_data):
        """([header, row, ...] shaped by the profile, [row errors]): each
        row is checked as its kind (lab, qc, field, no_sample)."""
        prof = getattr(self, "_edd_profile", None) or {}
        out_cols = [c for c in (prof.get("columns") or EDD_COLUMNS)
                    if c in EDD_COLUMNS] or list(EDD_COLUMNS)
        aliases = prof.get("aliases") or {}
        idx = dict((c, i) for i, c in enumerate(EDD_COLUMNS))
        header = [aliases.get(c, c) for c in out_cols]
        csv_rows = [header]
        errors = []
        row_number = 0

        for rd in rows_data:
            row_number += 1
            is_qc = rd.get("qc_type", "NA") != "NA"
            full_vals = _row_to_list(rd)          # the format's superset order
            # validation runs on the FULL superset (the format's semantics);
            # output is then subset/reordered/aliased per the profile
            errors.extend(_validate_row(full_vals, row_number, is_qc, rd.get("_kind") or "lab"))
            csv_rows.append([full_vals[idx[c]] for c in out_cols])
        return csv_rows, errors

    @staticmethod
    def _csv_text(csv_rows):
        if str is bytes:
            # Python 2.7 CSV: writer expects byte strings; encode unicode as utf-8
            buf = io.BytesIO()
            writer = csv.writer(buf)
            for r in csv_rows:
                encoded = []
                for v in r:
                    if v is None:
                        encoded.append(b"")
                    else:
                        cell = u"{0}".format(v)
                        encoded.append(cell.encode("utf-8"))
                writer.writerow(encoded)
            return buf.getvalue().decode("utf-8")
        buf = io.StringIO(newline="")
        writer = csv.writer(buf)
        for r in csv_rows:
            writer.writerow([u"" if v is None else u"{0}".format(v) for v in r])
        return buf.getvalue()

    def batch_samples(self, batch_obj, client_obj=None):
        """The batch's samples an export of `client_obj` holds: only that
        client's (client_samples), every one when no client is named. The
        ids left out are kept on the builder (left_out) and counted in the
        log, never named in the file."""
        try:
            ars = batch_obj.getAnalysisRequests()
        except AttributeError:
            ars = []
        if not ars:
            # Batch.getAnalysisRequests() is unreliable across versions —
            # resolve via the sample catalog (ARs carry getBatchUID).
            from Products.CMFCore.utils import getToolByName
            cat = getToolByName(self.portal, "senaite_catalog_sample")
            ars = [b.getObject() for b in cat(
                portal_type="AnalysisRequest",
                getBatchUID=batch_obj.UID())]
        client_uid = client_obj.UID() if client_obj is not None else None
        ars, self.left_out = client_samples(ars, client_uid, lambda ar: ar.getClientUID())
        if self.left_out:
            logger.info("EDD of batch %s: %d sample(s) of other clients left out",
                        batch_obj.getId(), len(self.left_out))
        return ars

    def _batch_method_profile(self, batch_obj):
        """Method PROFILE id for a batch: the ONE resolver (batch_method.py; core first)."""
        from senaite.pfas import batch_method as bm
        return bm.resolve(batch_obj)[0]

    def _ar_to_rows(self, ar, project_site, analysis_lab,
                    sdg, batch_id, lab, client_cfg, batch_profile_id=""):
        """Convert one AnalysisRequest and all its analyses to EDD row dicts."""
        rows = []

        # A dilution is not a sample of its own — it is the same extract
        # re-injected, and its result is folded into the parent. Exporting it
        # would report the same measurement twice to the regulator.
        from zope.annotation.interfaces import IAnnotations
        if (IAnnotations(ar).get("senaite.pfas.qc_type", "") or
                "").strip() == "Dilution":
            return []

        # what the field record gives this sample (one helper, for both
        # export paths); a sample at a point still to be registered is left
        # out, and the export says so
        from senaite.pfas import edd_field
        facts = edd_field.facts_for(ar)
        if facts["point"] is not None and facts["point"]["needs_registration"]:
            if getattr(self, "_withheld", None) is None:
                self._withheld = {}
            self._withheld.setdefault(facts["point"]["name"], []).append(ar.getId())
            return []
        project_site = facts["site"] or project_site

        # Sample-level values
        lab_sample_id = ar.getId()
        client_sample_id = (
            getattr(ar, "getClientSampleID", lambda: "")() or ""
        )
        sample_date = None
        sample_time = None
        try:
            # read as an instant: typed lab time is stored with its zone
            dt = lab_clock(ar.getDateSampled())
            if dt:
                sample_date = dt
                sample_time = dt
        except AttributeError:
            pass

        # QC type: the sample's own QC role, else the CoC's field QC, else a
        # QC marker in its sample type's title
        sample_type_title = ""
        try:
            st = ar.getSampleType()
            if st:
                sample_type_title = (st.Title() or "").upper()
        except AttributeError:
            pass

        # the role recorded on the sample: a method blank on an ordinary
        # matrix is still a blank, never a client result
        our_qc_type = (IAnnotations(ar).get(
            "senaite.pfas.qc_type", "") or "").strip()

        if not our_qc_type:
            # the CoC's field QC (a field reagent blank, a field duplicate)
            from senaite.pfas.coc_records import FIELD_QC_CODES
            fq = ar.getField("FieldQCType").get(ar) if ar.getField("FieldQCType") else u""
            our_qc_type = FIELD_QC_CODES.get(fq or u"", "")
        if not our_qc_type:
            our_qc_type = "NA"
        for marker, code in ([] if our_qc_type != "NA" else [
            ("METHOD BLANK", "MB"), ("LAB BLANK", "LB"),
            ("MATRIX SPIKE DUPLICATE", "LFSMD"), ("MATRIX SPIKE", "LFSM"),
            ("LFSMD", "LFSMD"), ("LFSM", "LFSM"),
            ("LCS DUPLICATE", "LCSD"), ("LCS", "LCS"),
            ("DUPLICATE", "Dup"), ("DUP", "Dup"),
        ]):
            if marker in sample_type_title:
                our_qc_type = code
                break

        code_qc_type = self._translate_qc_type(our_qc_type)
        is_qc_sample = code_qc_type != "NA"

        # Sample type code: the sample's matrix (its core Sample Type, from
        # the CoC) through the profile's matrix map; drinking water takes
        # the code of its point's water source
        st_title = ""
        try:
            st = ar.getSampleType()
            st_title = (st.Title() or "") if st else ""
        except AttributeError:
            st_title = ""
        mm = (getattr(self, "_edd_profile", {}) or {}).get("matrix_map") or {}
        source_map = section(getattr(self, "_edd_profile", {}) or {}, "source_matrix_map") or {}
        point = facts["point"]
        if point is None and is_qc_sample:
            # a lab QC sample has no point: it is of the batch's water, when
            # the batch's samples agree on one source
            sources = getattr(self, "_batch_sources", None) or set()
            if len(sources) == 1:
                point = {"name": u"", "water_source": next(iter(sources))}
        from senaite.pfas import edd_field
        sample_type_code, source_problem = edd_field.sample_type_code(
            st_title, mm, source_map, point)
        if source_problem:
            # a wrong matrix code on a regulatory submission is worse than a
            # late one: the export refuses, naming the sample
            if getattr(self, "_source_errors", None) is None:
                self._source_errors = []
            self._source_errors.append({
                "row": 0, "field": "SAMPLE_TYPE", "type": "BLOCKING",
                "message": u"{0}: {1}".format(lab_sample_id, source_problem)})
        # No silent fallback: a wrong matrix code on a regulatory submission
        # is worse than a late one, so an unmapped matrix is recorded and the
        # export refuses, naming it, exactly as a PLACEHOLDER CAS does.
        if not sample_type_code and not source_problem:
            self._unmapped_matrices.add(st_title or "(no sample type)")

        # A QC sample carries the matrix of the batch it belongs to: QC_TYPE
        # marks a row as QC, the matrix column says what the matrix was.
        edd_sample_type = sample_type_code
        field_qc_words = ar.getField("FieldQCType").get(ar) if ar.getField("FieldQCType") else u""
        cols = edd_field.sample_columns(facts, lab, is_qc_sample, field_qc_words or u"",
                                        lab_sample_id, client_sample_id)

        # Analysis / prep dates are set per analysis below: its injection's
        # acquisition time and its extraction's finish.

        # the BATCH's method profile governs TEST/prep/units (a sample
        # carries no Method of its own)
        method_id = batch_profile_id or ""

        method_cfg = self._get_method_cfg(method_id)
        test_code = method_cfg.get("test_code", "")
        prep_method = method_cfg.get("prep_method", lab.get("default_prep_method", "SW3535"))

        # Units: the profile's UNIT MAP (method × matrix — §3 single source)
        # wins; the profile's method unit codes otherwise.
        units = ""
        st = ar.getSampleType()
        matrix_title = st.Title() if st else ""
        if method_id and matrix_title:
            from senaite.pfas.method_profile_store import get_profile
            umap = (get_profile(self.portal, method_id) or {}).get(
                "unit_map") or {}
            u = umap.get(matrix_title, "")
            if u:
                # the value is in this unit; relabelling it (ng/g as
                # NG/KG) would report it 1000x off
                units = u.upper()
        if not units:
            units = _get_units(method_id, edd_sample_type, method_cfg)

        # the basis the lab reports this matrix on (profile, per matrix);
        # none set, or not one of the format's codes: the export refuses
        weight_basis = weight_basis_for(
            (getattr(self, "_edd_profile", {}) or {}).get("weight_basis_map"),
            matrix_title)
        if weight_basis is None:
            self._unset_weight_basis.add(matrix_title or "(no sample type)")
            weight_basis = ""


        # ── Per-analyte rows ──────────────────────────────────────────────────
        analyses = ar.getAnalyses(full_objects=True)
        # the certificate's own rows: the same ROUNDED result, RL / MDL from
        # the method profile and non-detect decision
        cert, reported = self._certificate_rows(ar)

        for analysis in analyses:
            try:
                keyword = analysis.getKeyword()
                title = analysis.Title()
                result = analysis.getResult()
                interims = analysis.getInterimFields() or []
                # review_state is a CATALOG BRAIN attribute: a full object
                # raises AttributeError. Resolve via the workflow API.
                try:
                    from bika.lims import api as _bapi
                    review_state = _bapi.get_review_status(analysis) or ""
                except Exception:
                    review_state = getattr(analysis, "review_state", "") or ""
            except AttributeError:
                continue
            # A neat reading replaced by its dilution is reported by the
            # retest, with the dilution's factor.
            dilution_factor = 1
            try:
                retested, is_retest = analysis.isRetested(), analysis.isRetest()
            except AttributeError:      # an analysis without core's retest accessors
                retested, is_retest = False, False
            if retested:
                continue
            if is_retest:
                from senaite.pfas.browser.dilution_retests import _load
                rec = _load(analysis.getRetestOf()) or {}
                dilution_factor = rec.get("factor") or 1

            # Only what the certificate reports, as it reports it: the
            # rounded result (a non-detect is decided on it), and the RL / MDL
            # of the method profile, rounded alike and already scaled by the
            # dilution. Never an unrounded or interim-field value.
            from bika.lims import api as _uapi
            if _uapi.get_uid(analysis) not in reported:
                continue
            row_c = cert.get(keyword)
            if row_c is None:
                continue
            conc = row_c["result"] if row_c["detected"] else None
            # above the calibration range (the rule's E): the top of the
            # range the certificate prints the result above, as a number;
            # the E, issued through the state's map, says it is a bound
            if conc and ABOVE_RANGE_CODE in (row_c.get("rule_codes") or []):
                conc = (u"%s" % conc).replace(u">", u"", 1).strip() or None
            rl = row_c["rl"] or None
            mdl_val = row_c["mdl"] or None
            # every internal code the certificate prints for this result
            # (certificate_codes: the dilution rule's D is carried by the
            # dilution factor instead), plus an interim qualifier; each is
            # issued as the STATE's code
            codes = certificate_codes(row_c)
            for interim in interims:
                k = (interim.get("keyword") or "").lower()
                if k in ("qualifier", "lab_qualifier") and interim.get("value"):
                    codes.append(str(interim.get("value")))

            code_qual = self._issue_qualifiers(codes, lab_sample_id, keyword)

            cas_entry = self._analyte_cas.get(keyword, {})
            cas_no = cas_entry.get("cas_no", "")
            parameter_name = cas_entry.get("parameter_name", title)

            # Result type code: the compound's role in the library
            role = self._roles.get(keyword)
            analysis_type = {"injection_is": "IS", "surrogate": "SUR"}.get(role, "target")
            rtc = self._result_type_code(keyword, analysis_type)

            analysis_date = analysis_time = self._acquired(analysis)
            prep_date = prep_time = self._extracted(analysis)

            row = {
                "project_site": project_site,
                "sample_point_name": cols["sample_point_name"],
                "sample_id": cols["sample_id"],
                "lab_sample_id": lab_sample_id,
                "analysis_lab": analysis_lab,
                "sample_date": sample_date,
                "sample_time": sample_time,
                "sample_type": edd_sample_type,
                "qc_type": code_qc_type,
                "result_type_code": rtc,
                "cas_no": cas_no,
                "parameter_name": parameter_name,
                "concentration": conc,
                "lab_qualifier": code_qual,
                "reporting_limit": rl,
                "parameter_units": units,
                "pct_recovery": None,
                "rpd": None,
                "test": test_code,
                "parameter_qualifier": "",
                "parameter_filtered": cols["parameter_filtered"],
                "sample_collection_method": cols["sample_collection_method"],
                "sample_location": cols["sample_location"],
                "treatment_status": cols["treatment_status"],
                "sampled_by": cols["sampled_by"],
                "idl": None,
                "mdl": mdl_val,
                "dilution_factor": dilution_factor,
                "batch_id": batch_id,
                "sdg": sdg,
                "analysis_date": analysis_date,
                "analysis_time": analysis_time,
                "prep_method": prep_method,
                "prep_date": prep_date,
                "prep_time": prep_time,
                "weight_basis": weight_basis,
                "sample_comment": cols["sample_comment"],
            }
            rows.append(row)

        return rows

    def _certificate_rows(self, ar):
        """({keyword: certificate row}, {uid of each reported analysis}) as
        the certificate assembles them (PFASCoASectionsView._sample). A
        sample the certificate cannot assemble yields no rows and a BLOCKING
        validation error: the EDD never falls back to unrounded values."""
        from bika.lims import api
        from senaite.pfas.browser.coa_sections import PFASCoASectionsView
        view = PFASCoASectionsView(self.portal, getattr(self.portal, "REQUEST", None))
        try:
            smp = view._sample(ar)
            reported = set(api.get_uid(a) for a in view._analyses(ar))
        except Exception as exc:                            # noqa: BLE001
            smp, reported = {"error": u"%s" % exc}, set()
        if smp.get("error"):
            self._rounding_errors.append({
                "row": 0, "field": "CONCENTRATION", "type": "BLOCKING",
                "message": "{0}: no rows; the certificate cannot assemble this sample "
                           "({1})".format(api.get_id(ar), smp["error"])})
            return {}, set()
        return dict((r["keyword"], r) for r in smp.get("rows") or []), reported

    def generate_from_trip(self, coc_number, client_obj=None, profile_id=None):
        """The field data EDD of one field CoC: its field measurement,
        water level and no-sample rows, in a file of their own (one trip, one
        project, one site; never in a batch's EDD). Returns (csv_text, errors,
        filename). A trip with only attempts still has its file."""
        from senaite.pfas import edd_field
        client_cfg = get_client_settings(client_obj) if client_obj is not None else {}
        self._profile_override = profile_id
        self._use_profile(client_cfg, profile_id)
        self._source_errors, self._withheld = [], {}

        def refuse(message):
            return (u"", [{"row": 0, "field": "PROJECT/SITE", "type": "BLOCKING", "message": message}], u"")

        if getattr(_formats.format_of(self._edd_profile), "generate", None) is not None:
            return refuse(u"This EDD profile writes its own delivery; the field data EDD is written "
                          u"in the delivery format")
        facts = edd_field.trip_facts(self.portal, coc_number)
        if facts is None:
            return refuse(u"There is no field CoC {0}".format(coc_number))
        if client_obj is not None and facts["client_uid"] != client_obj.UID():
            # an EDD sent to a client holds only that client's data
            return refuse(u"{0} is not a CoC of this client".format(coc_number))
        site = (facts["site"] or client_field(client_cfg, "project_site") or
                (client_obj.Title() if client_obj is not None else u"") or u"")
        rows, problems = edd_field.trip_rows(dict(facts, site=site), self._edd_profile, self._lab_cfg)
        csv_rows, row_errors = self._csv_rows(rows)
        errors = list(problems) + list(row_errors)
        return (self._csv_text(csv_rows), errors, self.filename_for_trip(coc_number, client_cfg))

    def filename_for_trip(self, coc_number, client_cfg=None):
        """{CLIENT_ID}_{CoC number}_{YYYYMMDD}_FIELD_EDD.csv, without the
        client when it has no project site."""
        from senaite.pfas import lab_time
        today = lab_time.today().strftime("%Y%m%d")
        number = (coc_number or u"").replace("/", "-").replace(" ", "_")
        client_id = (client_field(client_cfg, "project_site") or u"").replace(" ", "_")[:20]
        if client_id:
            return u"{0}_{1}_{2}_FIELD_EDD.csv".format(client_id, number, today)
        return u"{0}_{1}_FIELD_EDD.csv".format(number, today)

    def filename_for_batch(self, batch_id, client_cfg=None):
        """
        Filename convention: {CLIENT_ID}_{SDG}_{YYYYMMDD}_EDD.csv
        Falls back to batch_id if client info unavailable.
        """
        from senaite.pfas import lab_time
        today = lab_time.today().isoformat().replace("-", "")
        if client_cfg:
            self._use_profile(client_cfg, getattr(self, "_profile_override", None))
        sdg = self._build_sdg(batch_id).replace("/", "-").replace(" ", "_")
        client_id = ""
        if client_field(client_cfg, "project_site"):
            client_id = client_field(client_cfg, "project_site").replace(" ", "_")[:20]
        if client_id:
            return u"{0}_{1}_{2}_EDD.csv".format(client_id, sdg, today)
        return u"{0}_{1}_EDD.csv".format(sdg, today)

    @staticmethod
    def format_validation_report(errors):
        """Return a human-readable text report of validation errors."""
        if not errors:
            return u"Validation PASSED — no errors found.\n"
        lines = [u"EDD Validation Report", u"=" * 50, u""]
        blocking = [e for e in errors if e.get("type") == "BLOCKING"]
        regular = [e for e in errors if e.get("type") != "BLOCKING"]
        if blocking:
            lines.append(u"BLOCKING ERRORS (file cannot be submitted):")
            for e in blocking:
                lines.append(u"  Row {0:3d}  {1}: {2}".format(
                    e["row"], e["field"], e["message"]))
            lines.append(u"")
        if regular:
            lines.append(u"Other errors ({0} total):".format(len(regular)))
            for e in regular:
                lines.append(u"  Row {0:3d}  {1}: {2}".format(
                    e["row"], e["field"], e["message"]))
        return u"\n".join(lines) + u"\n"
