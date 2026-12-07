# -*- coding: utf-8 -*-
"""The central Help dictionary (@@pfas-help).

One entry per CONCEPT, fixed in the system:

    id, term, group, text     what it is, in a few sentences
    where   [(button label, portal-relative path)]   where it is set
    who     a permission tier of browser/perms ("config", "site_admin"),
            "bench" (bench and review roles), or "system" (derived; nobody
            edits it directly)
    effects [(what it changes, file, marker)]  what it affects downstream.
            Every claim names the code that delivers it; tests/test_help_
            dictionary.py checks the marker is in that file, so a claim
            cannot outlive the code (as the settings report's claims are
            pinned).
    lists   names of generated lists (help_lists in the view): read from
            the system's own registries, never typed here.

Pages carry one line of purpose; a section's header ends in one "?" button
that opens its entry in the panel beside the page (pfas_macros "help",
help_button). Regulatory sources are named as the methods name them, never
by internal tracking numbers.

Pure: Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

from senaite.pfas.html_text import escape as _escape

# The Help page's tabs, in the order the lab works, each with the one line it
# shows.
GROUPS = (
    "Method setup",
    "QC criteria",
    "Bench and extraction",
    "Equipment",
    "Instrument runs",
    "Review and release",
    "Reporting",
    "EDD",
    "Signatures and access",
    "Pages and grids",
)
GROUP_INTROS = {
    "Method setup": "What a method is: its analytes per matrix, standards, factors and limits.",
    "QC criteria": "What each QC must meet, and how a failure is qualified or blocks release.",
    "Bench and extraction": "The extraction worksheet and its records.",
    "Equipment": "What each piece of equipment owes, and how its checks and readings are recorded.",
    "Instrument runs": "Calibration, the injection list, the import and corrections to a run.",
    "Review and release": "The technical review before a result is released.",
    "Reporting": "How a result is stated on the certificate and which documents are issued.",
    "EDD": "The electronic data deliverable a state receives.",
    "Signatures and access": "Who may sign, approve and sign in where.",
    "Pages and grids": "How a page shows what it holds: wide grids, folded groups and this panel.",
}

# The overview tab: the lab's order of work, each step naming the entries
# behind it (ids below).
WORKFLOW = [
    ("Set up the method", "Analytes per matrix, standards, factors and QC.",
     ("method-profile", "analyte-matrix", "qc-types")),
    ("Register and receive samples", "Holding times start when the sample is collected. A project can override the method's holding times.",
     ("holding-time", "project-specs")),
    ("Build the extraction worksheet", "Samples, the QC the method asks for, each QC's parent and level, then labels.",
     ("extraction-batch", "spike-levels")),
    ("Extract", "The guided extraction records every lot, amount and deviation.",
     ("guided-extraction", "batch-records", "traceability")),
    ("Run the instrument", "A new curve or not, the injection list, the import.",
     ("calibration-decision", "sequence-export", "import-profiles")),
    ("Review", "QC, manual integrations, dilutions and re-injections, then the five checks.",
     ("data-review", "manual-integration", "dilution")),
    ("Report", "Rounding, the reporting template and what holds a certificate.",
     ("rounding", "reporting-template", "publishing-holds")),
    ("Deliver", "The state's electronic data deliverable.",
     ("edd-profiles", "edd-column-mapped", "edd-qualifiers")),
]

# Which tab each entry is on.
_TAB = {
    "Method setup": ("method-profile", "analyte-matrix", "labelled-standards", "isomers", "integration", "salt-factor",
                     "matrix-factor", "calibration-levels", "holding-time", "project-specs", "project-qapp",
                     "config-history"),
    "QC criteria": ("qc-types", "spike-levels", "recovery-tiers", "recovery-grid", "window-drawer",
                    "eis-limits", "rule-switches", "specifications", "qualified-release", "judged-value",
                    "method-studies", "chart-overlay"),
    "Bench and extraction": ("extraction-batch", "guided-extraction", "traceability", "dilution",
                             "homogenisation", "coc", "expiry-defaults", "certificate-values", "recipes",
              "batch-records", "extraction-corrections", "extraction-forms"),
    "Equipment": ("equipment-types", "balance-before-weighing", "temperature-study", "pipette-quarter",
                  "sensor-key"),
    "Instrument runs": ("calibration-decision", "calibration-curve", "curve-origin", "ccv-bracketing", "sequence-export",
                        "import-profiles", "manual-integration", "adaptive-integration", "identity-confirmation",
                        "reprocess"),
    "Review and release": ("data-review", "warnings-strip", "qc-standards-table", "publishing-holds", "above-range",
                           "no-number", "value-sources",
                           "method-identified", "raw-review", "processing-changes", "peak-fitting", "peak-asymmetry"),
    "Reporting": ("rounding", "rl", "non-detect", "qualifier-j", "qualifier-d", "reporting-format", "action-level",
                  "sample-subtypes", "reporting-template", "document-designs", "settings-report",
                  "report-tiers"),
    "EDD": ("edd-values", "edd-qualifiers", "edd-profiles", "edd-column-mapped", "client-reporting"),
    "Signatures and access": ("sign-rights", "lab-director", "laboratory-page", "people-roles",
                              "time-language", "system-page", "badges", "backups",
                              "signatures", "signature-ledger", "read-only-accounts"),
    "Pages and grids": ("navigation", "column-chips", "folded-groups", "help-panel", "system-tour", "extraction-form"),
}
TAB_OF = dict((eid, tab) for tab, ids in _TAB.items() for eid in ids)

# The Help button that ends each section's header on the method profile's
# tabs, section id -> entry id. A tab's grid that is no section carries its
# button at the right end of the grid's tools row, keyed by the grid's id.
# A section with no entry of its own opens its tab's overview entry.
SECTION_HELP = {
    # Analytes
    "analytes": "analyte-matrix", "notes": "analyte-matrix", "dilrec": "dilution",
    # Isotope standards
    "standards": "labelled-standards", "sur": "eis-limits",
    "surscope": "qualified-release", "flags_std": "qualified-release", "lrr": "labelled-standards",
    # QC criteria
    "rules": "qc-types", "windows": "recovery-grid",
    # Matrices
    "matrices": "holding-time", "scorr": "matrix-factor",
    # Run & reporting
    "run_template": "ccv-bracketing", "qc_comp": "qc-types", "xbatch": "extraction-batch",
    "run_rules": "calibration-decision", "solv": "traceability",
    "stages": "guided-extraction", "lbl": "extraction-batch", "dil": "dilution",
    "solv_spe": "guided-extraction", "intg": "integration", "rf": "reporting-format", "al": "action-level",
    # Engine
    "names": "method-profile", "engine_mcodes": "method-profile", "qcnames": "qc-types",
    "engine_rec": "rounding", "engine_studies": "method-studies",
}

# The entries a section's Help entry leads on to: the panel ends the entry
# with a Related line, one button per entry, each opening in the same
# panel. Keyed by the entry a section, a grid or a Run Builder step opens.
RELATED = {
    # the Analytes grid: what its reported cells, isomer and salt columns mean
    "analyte-matrix": ("rl", "isomers", "salt-factor"),
    # the Run Builder's first step: the dilutions it plans, the import that follows
    "guided-extraction": ("dilution", "import-profiles"),
    # the QC criteria tab: the rules table, and the tiers behind the recovery grid
    "qc-types": ("rule-switches",),
    "recovery-grid": ("recovery-tiers", "window-drawer"),
    # the Certificate format section: the two qualifiers its settings decide
    "reporting-format": ("qualifier-j", "qualifier-d"),
}

P = "src/senaite/pfas/"
W = "pfas_pipeline/"

ENTRIES = [
    # ── Method studies ────────────────────────────
    {"id": "method-studies", "term": "Method studies (MDL, MRL, precision and accuracy, DL)",
     "text": "A study is calculated from results the runs have already stored, for one method and matrix. "
             "Its design names the preparations, which are the blanks and the method's spike levels for "
             "the matrix at their concentrations. It also names the replicates per level and the days. "
             "Each day is one part, given to an analyst as its own worksheet. Annual MDL follows 40 CFR "
             "136 Appendix B Revision 2. It's the greater of MDLs, from spiked samples at one level with "
             "no blank subtracted, and MDLb, from method blanks, over the last 24 months. MRL confirmation"
             " uses seven LFBs at the proposed MRL, with an upper prediction limit \u2264 150 % and a "
             "lower one \u2265 50 %, as EPA 537.1 9.2.6 sets out. Precision and accuracy use four to seven"
             " mid-level LFBs. The RSD must be \u2264 the LFB RSD limit, and the mean recovery must be "
             "within the LFB recovery window, as 9.2.3 and 9.2.4 set out. Detection limit uses seven or "
             "more LFBs over three days, as 9.2.8 sets out. A result is only excluded with a reason. QA "
             "approval freezes the study and writes its MDLs to the method's Reporting Limits, or a "
             "confirmed MRL as the RL. It also freezes the packet PDF.",
     "where": [("Method Studies", "@@pfas-method-studies")],
     "who": "config",
     "effects": [
         ("MDL per Appendix B Revision 2", P + "method_studies.py", "def mdl_rev2"),
         ("MRL prediction interval", P + "method_studies.py", "HR_PIR_7 = 3.963"),
         ("An exclusion needs a reason", P + "study_records.py", "Say why the result is excluded."),
         ("Approval writes Reporting Limits", P + "browser/method_studies.py", "sr.apply_to_profile("),
     ]},
    # ── Results and reporting ─────────────────────────────────────────────
    {"id": "rounding", "term": "Rounding rule and significant figures",
     "text": "This is how every reported number is rounded. It's set per method and matrix on the method's"
             " Reporting tab. EPA and FDA round half up, and ISO rounds half to even. Results, reporting "
             "limits (RL) and MDLs share the significant figures, and RPDs and responses are whole "
             "percents. A recovery is judged and shown at the decimal places set on the method's Engine "
             "tab. That's a whole percent unless the method sets more. A run judged at other places is "
             "reprocessed before its certificate is issued.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Certificate results, RL and MDL", P + "coa_format.py", "_rounding.round_sig"),
         ("EDD values (the certificate's own rows)", P + "edd_builder.py", "self._certificate_rows(ar)"),
         ("The QC checks of the pipeline judge the rounded value", W + "qc_engine.py", "profile.judged_pct("),
         ("Each run records the rule it was judged with", W + "injection_store.py", "judged_rule"),
         ("A recovery shows the method's decimal places", P + "rounding.py", "def recovery_text("),
     ]},
    {"id": "judged-value", "term": "Judged on the rounded value",
     "text": "Every result and QC check compares the value as the report states it. A concentration is "
             "compared at the reported significant figures, a recovery at the method's decimal places for "
             "recoveries, and an RPD or response as a whole percent. The criteria, which are the RL, MDL, windows"
             " and MCLs, are used as they're configured. The instrument criteria, which are retention time, ion "
             "ratio, S/N and r\u00b2, aren't rounded.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles")],
     "who": "system",
     "effects": [
         ("Detected versus the RL (U qualifier)", P + "coa_format.py", "judged < rl"),
         ("Recovery windows", W + "qc_engine.py", "judged = profile.judged_recovery(recovery_pct, matrix)"),
         ("RPD limits", W + "qc_engine.py", "judged = profile.judged_pct(rpd_pct, matrix)"),
         ("Method blank, MDL and duplicate detection", W + "run_queue.py", "profile.judged_conc("),
         ("A run judged under another rule is held", P + "coa_qc_standards.py", "\"rule_changed\""),
     ]},
    {"id": "rl", "term": "Reporting limit (RL)",
     "text": "The reporting limit is the lowest concentration reported as a number. Below it, a result is "
             "a non-detect. It's the RL typed on the method's Analytes tab, or else the method's lowest "
             "calibration level in the reporting unit. A typed RL or MDL is saved rounded to its matrix's "
             "significant figures by its rounding rule, the way the certificate prints it. The tab names "
             "any stored value that its next Save will round. A diluted result's RL is multiplied by the "
             "dilution.",
     "where": [("Analytes tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Derived from the lowest calibrator when none is typed", P + "calibration_levels.py", "def derived_rl"),
         ("Saved rounded as it prints", P + "method_profile_sections.py", "def _store_reported"),
         ("Scaled by the dilution", P + "report_limits.py", "def scaled_rl"),
         ("Printed on the certificate and the EDD", P + "coa_format.py", "\"rl\": format_rl(rl, n, rule)"),
     ]},
    {"id": "non-detect", "term": "Non-detect (U)",
     "text": "A result below the RL. The certificate prints it as \"< RL\", \"ND\" or as "
             "stored (Reporting tab) with the qualifier U; the EDD leaves the "
             "concentration blank and issues the state's code for it.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Certificate wording", P + "coa_format.py", "def format_result"),
         ("EDD concentration and qualifier", P + "edd_builder.py", "codes = [\"N.D.\"]"),
     ]},
    {"id": "reporting-format", "term": "Certificate format (Reporting tab)",
     "text": "These are the certificate settings per method and matrix: which columns show, how "
             "non-detects print, the significant figures, the rounding rule and the notes. The All "
             "matrices row shows the method's default. A matrix row's blank cell, shown as a muted \u00b7,"
             " inherits from it. Certificates use these settings as they were when the reporting template "
             "was issued.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles"), ("Reporting Template", "@@pfas-report-template")],
     "who": "config",
     "lists": ["report_format_settings"],
     "effects": [
         ("Read from the issued reporting-template revision", P + "browser/coa_sections.py", "snap, _rev = self.template_revision()"),
         ("Handed to the pipeline from the issued revision", P + "method_profile_store.py", "report_format_rev"),
     ]},
    {"id": "action-level", "term": "MCL / action level (regulatory limit)",
     "text": "A limit from a regulatory programme, such as the US EPA PFAS MCLs. It's kept on Regulatory "
             "Limits with its citation. A limit only reaches a certificate once the laboratory marks it "
             "Confirmed. When a limit covers several analytes, it's compared with the sum of their "
             "reported values.",
     "where": [("Regulatory Limits", "@@pfas-regulatory-limits"), ("Run & reporting tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Only confirmed limits apply", P + "regulatory_limits.py", "if l.get(\"verified\")"),
         ("Compared with the certificate's rounded values", P + "browser/coa_sections.py", "by_kw = dict((r[\"keyword\"], r) for r in rows)"),
     ]},
    {"id": "qc-standards-table", "term": "Surrogate and internal-standard table",
     "text": "The certificate's quality control sub-table for the sample's neat "
             "injection: a surrogate's % recovery or an internal standard's response "
             "as % of the calibration average, the window, and the status the "
             "pipeline decided. \"No criterion set\" is never a pass.",
     "where": [("Reporting tab (note)", "@@pfas-method-profiles")],
     "who": "system",
     "lists": ["qc_statuses"],
     "effects": [
         ("Rows from the stored verdicts, neat injection only", P + "coa_qc_standards.py", "def select(rows, names)"),
         ("Required on a designed certificate", P + "coa_document.py", "\"qc_standards\": _qcs.REQUIRED"),
     ]},
    # ── Quality control ───────────────────────────────────────────────────
    {"id": "method-profile", "term": "Method profile",
     "text": "The method profile holds everything a method is judged by, in one place: its analytes and "
             "matrices, recovery tiers, isotope standards, calibration and CCV criteria, reporting limits "
             "and certificate format. The pipeline and the certificate read it, and nothing keeps a second"
             " copy. Each tab's groups are sections that open and close, and each has a one-line summary "
             "of what it holds. A tab opens with its sections closed, and this browser remembers which "
             "ones you opened. A section's ? opens its Help entry in a panel beside the page, and the "
             "panel stays open while you edit. The bar at the foot says what's unsaved on the tab, counted"
             " by kind: cells, tiers, rows, rules and settings. It has Discard and Save, and the tab's "
             "name carries a dot until it's saved. Issue revision, in a method's row menu on Method "
             "Profiles, freezes the method's settings as a numbered revision with its PDF. Every revision "
             "is numbered major.sub, and issuing chooses the level by comparing the settings with the last"
             " issued revision. A change is major, for example 4.1 to 5.0, when it touches the analytes "
             "and panels, the QC types and criteria, or the calculation and reporting. The analytes and "
             "panels are the analyte set, the Method x Matrix inclusion, surrogate and isotope standard "
             "links, and transitions. The QC types and criteria are which types run, how often, every "
             "acceptance limit or window, and the studies required. The calculation and reporting are the "
             "calibration model, factors, units, MDL and RL, regulatory comparisons and qualifier rules. "
             "Anything else is sub, for example 4.0 to 4.1, and that includes the integration settings: "
             "engine, area, baseline, smoothing, windows, S/N, the fit limit and a compound's processing "
             "from runs. A setting that isn't classified is major. The issue dialog says which level it "
             "will be and why. A revision issued before numbering reads N.0 and keeps its PDF. Where its "
             "settings can't be rebuilt from the change history, the next issue is major. The number reads"
             " major.sub wherever a revision is printed.",
     "where": [("Method Profiles", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Exported to the pipeline on every save", P + "method_profile_store.py", "def export_profiles_to_file"),
         ("The sections you opened, kept per method and tab", P + "browser/static/method_profile_edit.js", "pfas.mp.sec."),
         ("The foot bar names what is unsaved", P + "browser/templates/method_profile_edit.pt", "'Unsaved changes in '"),
         ("A section's Help opens beside the page", P + "browser/static/pfas-components.js", "function openHelp(btn)"),
         ("What makes a revision major", P + "revision_level.py", "MAJOR = dict("),
         ("What makes a revision sub", P + "revision_level.py", "SUB = {"),
         ("A revision reads major.sub", P + "method_revisions.py", "def label(rec):"),
     ]},
    {"id": "recovery-tiers", "term": "Recovery tiers",
     "text": "These are the recovery windows per QC type, by analyte group and by matrix. The analyte "
             "groups are regulated analytes, analytes with their own isotope standard, and analytes "
             "without one. A tier applies in all matrices, or in the matrices listed for it. Each listed "
             "tier has its own list, a search box named after the tier. A tier whose list is empty applies"
             " nowhere until matrices are added. The first tier that matches an analyte and matrix sets "
             "its window. A low-level tier only applies to spikes at or below a set multiple of the RL.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Judged by the pipeline per analyte and matrix", W + "qc_engine.py", "def recovery_check_profiled"),
         ("The matrices a tier applies in", P + "qc_tiers.py", "def tier_matrices(profile_data, tier)"),
         ("An empty list is shown as applying nowhere", P + "browser/static/pfas-components.js", "applies nowhere until you add some."),
         ("Low-level tier needs the spike level and the RL", W + "method_profiles.py", "LOW_LEVEL_KEY = \"low_level_x_rl\""),
     ]},
    {"id": "recovery-grid", "term": "Recovery window grid",
     "text": "The Table view shows the window each analyte is judged by in each matrix, for one QC type "
             "(Show) and one spike level at a time. Matrices whose windows agree for every analyte share a"
             " column headed by their names. Each analyte group opens folded to one row with its count and"
             " windows. Open it to see each analyte, and the page remembers it. An analyte that a matrix "
             "doesn't report reads not reported. A window in full weight with a teal edge is set on this "
             "cell, because it comes from a tier that lists this matrix. A muted window comes from a wider"
             " tier or the method's default. A dash means there's no window, and the analyte is flagged NO"
             " WINDOW. The legend under the pickers repeats this. Nothing is stored per cell, and every "
             "window belongs to a tier. Low-level recoveries covers the recovery checks. While it's Off, "
             "Low level is locked for LFB and LFSM, but LFSMD RPD and SD RPD still show and judge their "
             "low-level tiers. The same settings are drawn as tiers in the Rules list. Each QC type of "
             "Analyte recoveries opens into its tiers, each beside its card. A tier shows the analytes it "
             "covers in each matrix, as the engine chooses them, and the low-level window that may replace"
             " it. It also shows the tiers of other QC types stored under the same name and what they "
             "store alike, the cells set on their own under the tier they fall back to, and the spike "
             "levels of its matrices. An LFSM or SD tier's box shows the grid's values too. It shows the "
             "matrices it applies in, and a tile per analyte with its window, per matrix where it differs,"
             " marked the way the grid marks it. The tile opens the cell's window. LFB tiers keep their "
             "list. Click a tile to open the window that edits it, and right-click it for its actions.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Matrices that agree share a column", P + "profile_grids.py", "def _matrix_columns(mps, profile, grids, qc_type)"),
         ("The legend line", P + "profile_grids.py", "WINDOWS_LEGEND = ("),
         ("A folded group says what its analytes hold", P + "profile_grids.py",
          "def group_summary(members, columns, group=None)"),
     ]},
    {"id": "window-drawer", "term": "Window cell drawer",
     "text": "The drawer opens on the recovery grid's cell you click. It shows the analyte, its matrices "
             "and the QC type, with Prev and Next, and the window on a 0 to 200 % bar. Set by names this "
             "cell's tier, a wider tier or the method's default. Below that is the tier's own editor, with"
             " its name, which analytes, its matrices and the window. New tier for selected cells adds a "
             "tier for this matrix ahead of the one that sets the cell. Every reset is named for what it "
             "leaves. Reset to tier X appears when another tier takes over, and Reset cell to method "
             "default only when the default does. You can undo a reset until you Save.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("A new tier ahead of the one that sets the cell", P + "browser/static/method_profile_edit.js", "action(\"New tier for selected cells\""),
         ("The reset named for the method default", P + "browser/static/method_profile_edit.js", "action(\"Reset cell to method default\""),
     ]},
    {"id": "rule-switches", "term": "QC rule states",
     "text": "Each check the pipeline runs for a method has a state, with one row per rule on the QC "
             "criteria tab. Enforced means a failure holds release. Evaluate means it's judged and flagged"
             " at Data Review but never holds release. Off means it isn't judged, but its limits are kept."
             " The QC types' rows, the blank rows and Low-level recoveries have the same three states. The"
             " QC types' rows are LCS, LFB and LFSM recovery, and LFSMD and duplicate RPD. The blank rows "
             "are the method blank, LRB, matrix blank, CCB, FRB and trip blank. An Off row doesn't need a "
             "limit. An Enforced or Evaluate row without one is reported as unconfigured, and its "
             "Effective limits read no limit set, in coral when it's Enforced. A state drawn outlined is "
             "the method's default, and its Scope ends in a muted \u00b7 default. A filled one is set on "
             "this method. A project's QAPP switch can turn a type Off for its batches, and On runs it "
             "Enforced whatever the method holds. An Evaluate failure is shown at Data Review, but it "
             "doesn't hold release.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "lists": ["rule_switches"],
     "effects": [
         ("Read by the pipeline before each check", W + "run_queue.py", "_rule_enabled(toggles,"),
         ("One reader for every row's state", P + "qc/rules.py", "def rule_state("),
         ("A project's On is Enforced", P + "method_profile_sections.py",
          "u\"enforced\" if state == u\"on\" else u\"off\""),
     ]},
    {"id": "qualified-release", "term": "QC qualification codes",
     "text": "When a QC criterion fails on client material, the reviewer may release the result qualified."
             " It carries a code, and the certificate states what the code means. A failure on laboratory "
             "control material, which is a blank, calibration or CCV, blocks the result instead.",
     "where": [("Data Review", "@@pfas-data-review")],
     "who": "bench",
     "lists": ["qualification_codes"],
     "effects": [
         ("Codes and default dispositions", P + "qc_qualification.py", "FAILURE_TYPES = ["),
         ("Issued in the EDD as the state's codes", P + "edd_builder.py", "def _issue_qualifiers"),
     ]},
    {"id": "manual-integration", "term": "Manual integration",
     "text": "A manual integration sets a peak's baseline by hand when the software integrated it wrongly."
             " Each one is identified from the instrument export or from the report. In the export, it's "
             "the column mapped to Manual Changes, read with the import profile's markers. Each one is "
             "justified with a reason, signed by the analyst and then by a different reviewer, and its "
             "before and after pages are stamped. That's the vendor flow, and it hasn't changed. An edit "
             "made on the Integration Review tab is signed differently. Its reason and a comment are given"
             " when it's made. The analyst gives their initials once, in the Manual changes panel at the "
             "end of review, and then a different person countersigns at verify. The panel names the line "
             "each edit used, which is valley to valley, perpendicular drop, flat baseline or tangent "
             "skim, and any levels set by hand. Once the worksheet is submitted, the lines above the "
             "Manual changes and Processing changes lists, and on the Manual integration page, judge the "
             "release. They read Ready to verify, or Not ready to verify with the first thing the reviewer"
             " must still do. The countersignature is given by approving the release. Every page of the "
             "report that carries the lab's heading must be listed, or dismissed with a reason and "
             "countersigned. Those pages are found by scanning the report on upload. A manual integration "
             "is never used to make QC pass, as a state accreditation programme's manual-integration "
             "guidance sets out.",
     "where": [("Import Studio", "@@pfas-import-studio"), ("Data Review", "@@pfas-data-review"),
               ("Reasons", "@@pfas-mi-reasons")],
     "who": "bench",
     "effects": [
         ("Integration Review edits are initialled once at the end of review", P + "manual_integration.py", "the analyst's initials"),
         ("Once submitted, the lines judge the release", P + "manual_integration.py", "def readiness_phase("),
         ("Blocks the Instrument Report gate until complete", P + "browser/data_review.py", "if not self.mi_gate()[0]:"),
         ("The reviewer can't be the analyst, and an edit clears the signatures", P + "manual_integration.py", "can't be the analyst"),
         ("The stamp never covers the report", "tools/pdfme/server.mjs", "page.translateContent(0, strip);"),
         ("Every heading page listed or dismissed", P + "manual_integration.py", "carries the heading but is not listed"),
         ("Every uploaded report is scanned for heading pages", P + "browser/data_review.py", "_miv.scan_quietly(filepath)"),
         ("A report not yet scanned is refused", P + "browser/manual_integration_view.py", "ok, need = False, [NOT_SCANNED] + need"),
         ("Dismissals and 'none' are countersigned", P + "manual_integration.py", "can't be the person who made it"),
         ("A second upload never moves the pages to another file", P + "browser/manual_integration_view.py", "if pinned in names:"),
         ("Decided once, with the import profile's markers", W + "importer.py", "_mi.is_manual(r.get(\"manual_changes\"), _mi_markers)"),
         ("Stored per result", W + "injection_store.py", "manual_raw,manual_integration"),
     ]},
    {"id": "processing-changes", "term": "Apply to all and processing changes",
     "text": "Apply to all N injections, beside Apply to this injection on the peak card, makes "
             "the change the compound's processing for this run: calibrators, QC and samples "
             "alike, the curve fitted again. It asks no comment and marks no chromatogram: the "
             "peak stays an automatic one, teal. What carries to the other injections is the "
             "baseline and the edges as distances from each injection's own apex, never the same "
             "clock times; levels set by hand stay with the injection they were set on, so a "
             "change with them offers Apply to this injection only. Before applying, the card "
             "says which injections cannot take the change and why, for example one with no peak "
             "or too few points, and those stay automatic. A peak already changed by hand keeps "
             "its manual change, and the card says how many. Another apex and a delete are never "
             "applied to all, and Apply to all is for a single peak. On an isotope standard it "
             "asks the same confirmation as a delete, naming the natives it quantifies. Every "
             "such change is listed under Processing changes on the Overview tab, with who, when, "
             "before and after; the analyst may undo it while the worksheet is open. A fit "
             "applied to all injections is a major change: the person who releases the "
             "worksheet countersigns it and may not be the one who made it. Moving edges or "
             "changing the baseline is not countersigned. Submit and release wait while a change "
             "in the run's processing file has no record, or a record's change is missing from "
             "it. A manager may propose a listed change for the method, from its row menu: the "
             "proposal waits on the method's Integration section, under Proposed from a run, and "
             "the profile is unchanged until a different manager or QA officer countersigns it, "
             "which saves it as the compound's own processing and issues a sub revision naming "
             "the run. The maker may withdraw it and the countersigner refuse it, each with a "
             "reason. A countersign is refused while the method has other changes not yet issued.",
     "where": [("Data Review", "@@pfas-data-review"), ("Method Profiles", "@@pfas-method-profiles")],
     "who": "bench",
     "effects": [
         ('Listed under Processing changes', P + 'browser/data_review.py', 'Processing changes on the Overview tab.'),
         ('Levels set by hand stay with one injection', P + 'browser/static/raw_data.js', 'Levels set by hand apply to this injection only.'),
         ('An injection that cannot take the change is skipped and named', P + 'raw_review.py', 'SKIP_NO_APEX = '),
         ('A major change is countersigned at release', P + 'manual_integration.py', 'def countersign_processing('),
         ('Proposed for the method', P + 'browser/data_review.py', 'Propose for the method'),
         ('Refused while other changes wait to be issued', P + 'method_proposals.py', 'The method has changes not yet issued: issue them first.'),
     ]},
    {"id": "peak-fitting", "term": "Fitting overlapping peaks",
     "text": "Fit overlapping peaks, in the peak card's menu, separates a peak from a matrix "
             "interference that overlaps it. The analyst clicks each apex, two or three, between "
             "the edges, chooses the symmetric or the tailing peak fit on the fits stepper and applies; the peak nearest the compound's "
             "expected retention time is reported to begin with, and a click picks another. The "
             "peaks are fitted together by iterative least squares over the span, on one straight "
             "baseline. The card previews the fit in the browser, each peak dashed, the reported "
             "one filled, the leftover under the chart, with an approximate 95 % interval; a span "
             "of more than 400 samples is not previewed and is checked when the run is processed. "
             "The worker's fit is the reported value: it fits again about 200 times with the "
             "fit's own leftovers shuffled back onto it and reports the middle 95 % of the areas. "
             "A fit is refused when it does not converge, a fitted peak collapses, too few of the "
             "refits converge, the interval is wider than the area, or the leftover's RMS over "
             "the span is more than the method's Largest fit residual, times the baseline noise, "
             "a setting on its Integration tab with no default: until it is set the card says to "
             "set it and nothing is fitted. A reported peak under the method's detection S/N "
             "reads not detected. An isotope standard's peak is never fitted. A fit on one "
             "injection is a manual change, amber and commented; a fit applied to all injections "
             "is a major processing change, placed from each injection's expected time and "
             "countersigned at release. A result whose quantifier was fitted carries the Fitted "
             "estimate qualifier, a draft code CF in QC Qualifiers for the QA officer to approve, "
             "on the certificate legend and in the EDD; a qualifier alone fitted is named in the "
             "value's record, not on the certificate. The fit's peaks, interval and leftover are "
             "kept in the edit's record, so the value can be reproduced.",
     "where": [("Data Review", "@@pfas-data-review"), ("Integration tab", "@@pfas-method-profiles")],
     "who": "bench",
     "effects": [
         ('The menu entry', P + 'browser/static/raw_data.js', 'Fit overlapping peaks'),
         ("The card's preview is approximate", P + 'browser/static/raw_data.js', 'approximate 95 % interval'),
         ('A long span is checked when the run is processed', P + 'browser/static/raw_data.js', 'Too long to preview. The fit is checked when the run is processed.'),
         ('The reported interval is resampled', W + 'raw_integrate.py', 'FIT_RESAMPLES = 200'),
         ('The limit is a multiple of the noise', P + 'raw_review.py', 'FIT_RESIDUAL = '),
         ('No default: the lab sets the limit', P + 'method_profile_sections.py', 'Largest fit residual, times the baseline noise'),
         ('The Fitted estimate qualifier', P + 'qc_qualification.py', 'u"Fitted estimate",                     QUALIFY, u"CF"'),
     ]},
    {"id": "adaptive-integration", "term": "Adaptive integration and the raw peak card",
     "text": "The Adaptive engine follows the peak-finding method published by Nagura Lab "
             "(naguralab.com/integration), re-implemented from its description. The noise is "
             "read from the trace's point-to-point differences with every peak, and every "
             "neighbouring isomer, left out; a peak starts where the smoothed slope rises above "
             "the method's sensitivity times the slope's spread and ends where it settles; a flat "
             "stretch above the shoulder split is a shoulder; touching peaks share one straight "
             "baseline split by drop lines. Each peak is measured for its width at half height, "
             "its tailing and its plates. Every peak, under either engine, is measured for its "
             "asymmetry factor at 10 % of its height above its baseline, the back half's width "
             "over the front half's (EPA 537.1 §9.3.9). On Data Review's Integration Review tab each "
             "analyte's card names its Engine, Classic when the peak says none, and shows, where "
             "the peak has them, the Qualifier S/N, FWHM in seconds, Tailing, Asymmetry, or why it "
             "was not measured, Plates, Smoothing as the number "
             "of points the filter ran over, twice the half-width plus one, with the calibrator "
             "it was learnt from, and the File transition where the file's "
             "differs from the method's. The peak's note says anchor not found, a baseline dip, "
             "or how many peaks a summed row adds. A symmetric or tailing peak fit refused for the "
             "trapezoid reads Fit refused with the reason; a pair fit that failed while the area "
             "kept its own fit reads Pair fit failed; either marks the card for review.",
     "where": [("Data Review", "@@pfas-data-review"), ("Run & reporting tab", "@@pfas-method-profiles")],
     "who": "bench",
     "effects": [
         ("The method, re-implemented", W + "raw_adaptive.py", "re-implemented from its description"),
         ("The noise leaves out the peaks and excluded spans", W + "raw_adaptive.py", "def robust_sigma(y, keep=None):"),
         ("The peak's measures recorded", W + "raw_run.py",
          "for key in (\"fwhm_s\", \"tailing\", \"plates\", \"smoothing\", \"smoothing_from\", \"engine\", \"fit_note\"):"),
         ("The card's values", P + "raw_review.py", "def _measures(peak, row):"),
         ("The asymmetry factor at 10 % of the height", W + "peak_asymmetry.py", "FRACTION = 0.10"),
         ("Every peak's asymmetry, on its quantifier trace", W + "raw_run.py", "def _with_asymmetry(peak, xy, a):"),
         ("Classic when the peak names no engine", P + "raw_review.py", "ENGINES.get(peak.get(\"engine\") or u\"classic\""),
         ("Fit refused, with its reason; Pair fit failed", P + "raw_review.py", "def _fit_text(peak):"),
         ("Smoothing shown as the points filtered over", P + "raw_review.py", "2 * int(m) + 1"),
         ("A refused or failed fit marks the card for review", P + "raw_review.py",
          "a refused or failed fit is for review"),
         ("Anchor not found", W + "raw_run.py", "ANCHOR_NOT_FOUND = \"anchor not found\""),
     ]},
    {"id": "identity-confirmation", "term": "Identity confirmation (single transition)",
     "text": "FDA C-010.04 §10.2(4): PFBA and PFPeA have one usable MS/MS transition, "
             "so a positive must be confirmed by a second, independent technique "
             "agreeing within the method's % difference. The reviewer is asked; an "
             "unconfirmed result is released with the CONF qualifier.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Prompted for a detected PFBA / PFPeA", W + "qc_engine.py", "def single_transition_confirm_needed"),
     ]},
    {"id": "holding-time", "term": "Holding time",
     "text": "There are three clocks, and each one is set per method and matrix on Storage and holding. "
             "The sample clock runs from collection to extraction. The processed sample clock runs from "
             "the end of homogenisation to extraction, and only a homogenised sample has it. The extract "
             "clock runs from extraction to analysis. A sample that's past its clock fails the Chain of "
             "Custody gate of Data Review, whatever the checkbox says. Each kept item also has the "
             "temperature it's stored at, and a fridge or freezer is judged against the range for what it "
             "holds. Nothing is preset, so the lab enters each temperature and time. When a matrix has no "
             "sample holding time, its Sample holding is set to None, which shows as a dash. A None "
             "holding never stops the matrix from being removed. Each matrix also has these settings. "
             "Accepted is the range the sample amount must fall in, in the nominal's unit. Without it, the"
             " amount is only checked for slips and for its unit. Volume measured by, for a nominal in mL,"
             " is either a weighed bottle or a graduated cylinder. A weighed bottle needs a balance on the"
             " stage that records the amount. Water added is the volume the bench adds to each portion. "
             "When the box is empty, it shows Not used. pH range is the range the bench's readings are judged against. "
             "Without one, no reading is judged. When Chlorine check is on, each sample records a primary "
             "check, Negative or Positive. A Positive primary needs a secondary check, and when both are "
             "Positive, the results are marked matrix not acceptable.",
     "where": [("Matrices tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Computed for the Chain of Custody gate", P + "browser/data_review.py", "def holding_time_summary"),
         ("No holding time for a matrix", P + "profile_grids.py", "\"No holding time for {0}\""),
         ("Read per matrix by the bench checks", P + "method_profile_sections.py", "def bench_checks"),
         ("A weighed bottle needs a balance", P + "method_profile_sections.py", "def check_nominal_profile"),
     ]},
    {"id": "specifications", "term": "Specifications",
     "text": "The recovery windows each method (or a project's batches) is judged "
             "against. They are part of the method profile (its recovery tiers); a project's "
             "Specs change them for its batches. SENAITE's own Analysis Specifications "
             "are not used, because they would judge a concentration against a recovery "
             "window.",
     "where": [("QC criteria tab", "@@pfas-method-profiles"), ("Projects", "@@pfas-projects")],
     "who": "system",
     "effects": [
         ("A project's batches run to its effective profile", P + "project_specs.py", "def effective_for_project("),
     ]},
    {"id": "analyte-matrix", "term": "Analyte \u00d7 matrix",
     "text": "This says which of the method's analytes are reported in which matrix. Each cell under "
             "Reported in, with RL shows \u2713 when the analyte is reported, or its RL instead when one "
             "is set. A cell shows \u2717 when the analyte is left out, drawn muted. An analyte that's "
             "left out for a matrix is left out everywhere for it: in QC checks, certificates and the EDD."
             " Click a cell to set Reported and the RL together. Escape discards the change, and a click "
             "elsewhere keeps it. \u2713 all under a matrix reports every analyte in it. Until the analyte"
             " set has been checked against the published method, a banner asks for that check. Confirm "
             "analyte set records who checked it and when, and Confirm again asks for the check again "
             "after the set changes. When you tick rows, the bulk bar opens. You can use Edit selected, or"
             " one of the one-column actions: setting Quantified by, setting the panel for a matrix, copying "
             "a column or resetting to inherited. A one-column action applies at once, and you can undo it"
             " until the next action or Save.",
     "where": [("Analytes tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Read by the pipeline per matrix", W + "method_profiles.py", "inclusion = data.get(\"analyte_matrix_inclusion\")"),
         ("A flag and the RL in one cell", P + "profile_grids.py", "PANEL_GROUP = \"Reported in, with RL\""),
         ("The one-column actions", P + "profile_grids.py", "ANALYTE_ACTIONS = ["),
         ("Confirm again asks for the check again", P + "browser/templates/method_profile_edit.pt", "form=\"analytes-verify\">Confirm again</button>"),
     ]},
    {"id": "labelled-standards", "term": "Isotope standards",
     "text": "This lists every isotope standard the method uses, with its role and the native analytes "
             "linked to it. The role is SUR, an extracted standard, or IS, an injection standard. When an "
             "analyte is linked to the isotope analogue of its own compound, it has its own isotope "
             "standard. The others fall in the \"no isotope standard\" tier. Add and Remove sit above the "
             "grid, and a standard that quantifies a native can't be removed. The row menu, at the row's "
             "end, sets the role and edits the link and limits. It can also copy the Aqueous limits to "
             "every class, reset the classes to Aqueous, or remove the standard. + Combine surrogates, on "
             "the Surrogates card, makes a composite standard. That's two or more of the method's "
             "surrogates, linked to one standard. Their areas are averaged in each injection, and the "
             "analyte's area is divided by that mean, as EPA 1633A \u00a715.2 does for PFTrDA. Its name is"
             " built from its members. Each member is judged on its own, a failed member flags the "
             "analytes on it, and a missing member gives that injection no reading. What it corrects is "
             "set by Quantified by on the Analytes tab, which lists the composites after the surrogates. A"
             " composite can't be removed while it corrects an analyte, and a member can't be removed "
             "while a composite holds it. When a calibrator lot states the members at different "
             "concentrations, the raw run is refused.",
     "where": [("Isotope standards tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("The row menu", P + "browser/static/pfas-components.js", "label: \"Copy Aqueous to every class\""),
         ("A composite's members and checks", P + "composite_standards.py", "def check(profile, keywords=None)"),
         ("The raw run divides by the members' mean", W + "raw_run.py", "def std_area(inj, n)"),
         ("Decides the \"no isotope standard\" analytes", P + "method_profile_sections.py", "def no_std_set"),
         ("Surrogate versus internal-standard checks", W + "qc_engine.py", "get_labelled_roles(method_id)"),
     ]},
    {"id": "isomers", "term": "Isomers (linear and branched)",
     "text": "An analyte measured as separate linear and branched peaks is reported as one summed result "
             "under its reported name. The peaks are summed before the salt and matrix factors. The "
             "individual peaks stay visible only for the laboratory's own review, in control charts, "
             "retention time and calibration.",
     "where": [("Analytes tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Peaks summed by the pipeline", W + "pipeline.py", "def _sum_isomer_pair"),
         ("Reported name on every page and the certificate", P + "isomers.py", "def label(profile, keyword, titles)"),
     ]},
    {"id": "integration", "term": "Integration (raw data)",
     "text": "This is how the LIMS integrates a run imported from the instrument's raw data. It covers the"
             " smoothing that finds each peak, the baseline, how the area is measured and the smallest "
             "signal-to-noise reported, then each compound's transitions, retention time and window. An "
             "analyte with isomers is integrated as lr and br rows. The linear peak is its lr row, and "
             "each br row covers the peaks in its own window, less the linear peak. The two are quantified"
             " apart and only summed at reporting. A linear peak is a single peak. A co-eluting pair, "
             "fitted with its partner, is Classic only, and Adaptive refuses it. FOSA is integrated whole."
             " You can change where results come from at any time. They can come from the instrument "
             "software. They can come from Validation, which reports the software's results and keeps the "
             "LIMS's for comparison. Or they can come from LIMS integration, which reports the LIMS's own."
             " The engine is Classic or Adaptive. In Classic, a fixed smoothing finds each peak. In "
             "Adaptive, the slope of the signal finds each peak and splits its shoulders. Adaptive's "
             "sensitivity, shoulder split and qualifier apex tolerance are only shown for Adaptive, and "
             "Classic's baseline only for Classic. Adaptive's smoothing can be auto. The half-width is "
             "then learnt for each compound from its median-concentration calibrator whose quantifier "
             "holds a peak. Where the calibrators state no concentration for it, the middle level is used,"
             " and each peak names that calibrator. Adaptive's expected time is Fixed or Isotope standard."
             " With Fixed, each peak is sought at its own retention time. With Isotope standard, a "
             "native's time moves with its quantitation standard's found time in each injection. When the "
             "standard isn't found, the native stays at its own time with the note anchor not found. The "
             "transition tolerance is how far a file's transition may lie from the method's, on both Q1 "
             "and Q3. The nearest one within it is read, and the peak names the file's transition where it"
             " differs. If two are equally near, the run is refused. Each qualifier is integrated at the "
             "quantifier's apex, and the first qualifier's signal-to-noise is the row's qualifier S/N. On "
             "a summed row, a br cluster or FOSA, the qualifier is summed the same way as the quantifier, "
             "over the same group or window, unless an edit splits it. A compound's Qualifier detection "
             "S/N only decides whether its qualifier is found. When it's blank, the method's confirmation "
             "value is used. The method's confirmation S/N alone decides whether the identity is "
             "confirmed. The largest fit deviation is shown for a symmetric or tailing peak fit under "
             "either engine. When a fitted area is further than that from the trapezoid over the same "
             "edges, or a fit fails, the peak falls back to that trapezoid and says why. An analyst's "
             "re-integration or choice of another apex, on a quantifier or a qualifier, can be refused. "
             "It's refused when its area is closer to the automatic area than the smallest manual change, "
             "which is 5 % when blank. It's also refused when its S/N is under the smallest S/N for a "
             "manual peak, judged against the noise the automatic peak was read against. When that's "
             "blank, the S/N isn't judged. A deleted peak is never refused. But a calibrator whose peak, "
             "or whose isotope standard's peak, was deleted comes off its curve. When more such "
             "calibrators come off one analyte's curve than the method's Most calibrators dropped allows, "
             "on the Calibration tab, its calibration check fails. Undetected calibrators aren't counted. "
             "Edge points, beside Smoothing under Classic, is the number of raw points averaged at each "
             "end of the baseline, and it's 6 when blank. It sets every automatic Classic baseline, so it "
             "changes the automatic peaks. The Peak review group holds the rules for a dropped baseline "
             "and for the candidates offered: Fewest points in a peak, Edges past the tail, Valley limit "
             "for a perpendicular drop, Tangent skim ratio, the Peak search slope, amplitude and smoothing"
             " that Add peak at cursor searches with, Fewest points in a candidate, and Smallest candidate"
             " width. A blank uses the default, drawn in the box: 5 points, 2 sigma, 25 %, 25 %, 0.7, the "
             "smallest S/N for a manual peak when set or else 3, 50 %, 3 points and 40 %. A compound's "
             "column overrides each of these except the search slope and smoothing, and it has its own "
             "Edge points. Raising a candidate setting can leave a saved apex choice unapplied until it's "
             "undone. A compound's Smoothing, Area, Smallest S/N, Sensitivity, Expected time and "
             "manual-peak columns override the method defaults for its transitions, and a blank uses the "
             "default. The change log under the section lists every change to where results come from, the"
             " defaults and each compound's settings, with who made it and when. When Instrument software "
             "is chosen, only the choice and the log are shown.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("A compound's own smallest S/N", P + "method_profile_sections.py", "cf.Field(\"min_sn\", u\"Smallest S/N\""),
         ("The engine and its settings", P + "method_profile_sections.py", "cf.Field(\"engine\", u\"Engine\""),
         ("Expected time", P + "method_profile_sections.py", "cf.Field(\"rt_anchor\", u\"Expected time\""),
         ("Smoothing learnt per compound", W + "raw_run.py", "def learn_smoothing("),
         ("The rules for a dropped baseline", P + "raw_preview.py", "def review_limits("),
         ("Edge points", W + "raw_integrate.py", "def _edge_level(y, i, step, points=EDGE_POINTS)"),
         ("The change log", P + "method_profile_sections.py", "def integration_log("),
         ("Settings read for a raw run", W + "method_profiles.py", "def get_integration(method_id: str) -> dict"),
         ("Peaks integrated", W + "raw_integrate.py", "def integrate(t, y, rt, window, settings)"),
         ("A fitted area falls back to the trapezoid", W + "raw_integrate.py", "def gated_fit("),
         ("The transition tolerance", P + "method_profile_sections.py", "cf.Field(\"mz_tolerance\", u\"Transition tolerance\""),
         ("The nearest file transition, two equally near refused", P + "raw_mzml.py", "def match_transition(wanted, available, tol):"),
         ("A compound's qualifier detection S/N", P + "method_profile_sections.py",
          "cf.Field(\"min_qual_sn\", u\"Qualifier detection S/N\""),
         ("The row's qualifier S/N", W + "raw_run.py", "def _qual_sn("),
         ("A manual change refused under the method's limits", P + "raw_preview.py", "def edit_problem("),
         ("The limits, the compound's over the method's", P + "raw_preview.py", "def manual_limits("),
         ("Calibrators dropped by hand, counted", W + "qc_engine.py", "def manual_cal_drops("),
         ("A qualifier's floor", W + "raw_run.py", "def _qual_floor("),
         ("Isomer peaks summed only at reporting", W + "raw_run.py", "keep their names on the rows; they are summed only at reporting"),
     ]},
    {"id": "salt-factor", "term": "Salt factor",
     "text": "The salt factor is the molar-mass correction for a standard supplied as a salt. It's the "
             "molar mass of the free acid divided by the molar mass of the salt, and 1.0 means no "
             "correction. Each factor is tied to the reference-standard lot (CoA) it comes from. It isn't "
             "applied to an analyte whose calibration lots, as loaded for the run, were all made from "
             "certificate values stated as the acid, with concentrations calculated from their recipe. "
             "Those are already on the acid basis. A lot with typed concentrations keeps the factor.",
     "where": [("Analytes tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Applied by the pipeline per analyte", W + "pipeline.py", "salt_factors = _get_salt_factors(method_id)"),
         ("Analytes on an acid basis, from the run's calibration lots", P + "run_lots.py", "def acid_analytes("),
     ]},
    {"id": "sample-subtypes", "term": "Sample sub-types",
     "text": "Optional sub-types of a sample type (Meat / Muscle: Beef, Pork, Venison). A CoC "
             "sample of the type picks one. A regulatory limit that names sub-types applies only "
             "to samples of those sub-types, and for them replaces the type-wide limit of the same "
             "program on the same analytes; a limit that names none applies to every sample of the "
             "type. A sub-type is offered for the method profiles that analyse its type and uses "
             "their settings for the type; turn a profile off on a sub-type's row if it does not "
             "analyse that sub-type. A sub-type a limit or a sample names is not removed.",
     "where": [("Configuration, Sample Sub-types", "@@pfas-sample-subtypes")],
     "who": "config",
     "effects": [
         ("The sub-types of a type", P + "sample_subtypes.py", "def from_form("),
         ("Which limits apply", P + "regulatory_limits.py", "def applicable("),
     ]},
    {"id": "recipes", "term": "Recipes",
     "text": "A recipe is the preparation logbook, and Make fills it in. Each preparation is a numbered "
             "record under its recipe code. Each recipe says how the lab prepares one standard or reagent:"
             " what it's made from, its kind and code, its steps, shelf life and storage, and what's made "
             "from it. Its preparations are listed on its card, and each one is reviewed by another "
             "person. Purchased materials aren't recipes. They appear as the parents. A calibration recipe"
             " can make a series in one sitting, serially or with each level made from the stock. It makes"
             " one lot per level, named from the method's code and the level, and numbered by the prep "
             "date. Change the volume prepared to make a larger batch, and the parent amounts scale with "
             "it. A lot's expiry is the prep date plus the recipe's shelf life, but no later than the "
             "earliest parent lot's expiry. So a lot made from another lot inherits that lot's expiry, "
             "rather than adding its own shelf life on top. A lot made before recipes keeps its typed "
             "concentrations, marked typed. Concentrations are calculated, never typed. Each level = the "
             "parent lot's concentration \u00d7 volume taken \u00f7 final volume. A purchased parent's "
             "concentration comes from its lot's certificate values as the acid, and an in-house parent's "
             "from its own recipe. Amounts are the lab's own. Saving issues a new revision, and preps "
             "already made keep the revision they followed. Every recipe states its shelf life.",
     "where": [("Reagents & Standards, Recipes", "@@pfas-recipes")],
     "who": "config",
     "effects": [
         ("Revisions", P + "recipes.py", "def new_revision("),
         ("Calculated concentrations", P + "recipe_calc.py", "def resolve("),
         ("The lots a preparation makes", P + "prep_sitting.py", "def build("),
         ("The preparation record", P + "prep_entries.py", "def make("),
     ]},
    {"id": "report-tiers", "term": "Certificate tiers",
     "text": "A certificate tier is a named list of the parts a report holds, from the certificate "
             "alone to the full data package. A sample takes the tier its client is set to, "
             "and can be changed until it is published. A tier beyond the certificate alone is "
             "built into one PDF once the certificate is generated, and Send waits until it "
             "is ready; a failed certificate build is retried from Certificates. A tier "
             "cannot be removed while a client or an unpublished sample names it.",
     "where": [("Reporting Setup \u00b7 Certificate tiers", "@@pfas-report-tiers")],
     "who": "config",
     "effects": [
         ("The catalogue", P + "report_tiers.py", "def save_catalogue("),
         ("Send waits for the certificate", P + "browser/edd_email.py", "def package_refusal("),
     ]},
    {"id": "certificate-values", "term": "Certificate values",
     "text": "These are a purchased standard lot's analytes, typed exactly as its certificate states them."
             " The value already allows for purity. Each analyte is one of the methods' compounds, and its"
             " CAS is the compound's. It's shown, never typed. Most certificates state every analyte as "
             "the acid, even when the neat material was a salt. When a value is stated as a salt, it's "
             "converted to the acid with the molecular weights the lab enters: Acid = Salt \u00d7 MW(acid)"
             " \u00f7 MW(salt), as EPA 537.1 \u00a77.2.3 sets out. Recipes calculate from the acid. "
             "Whoever enters certificate values can correct them. Each correction needs a reason and keeps"
             " the value it replaced. Saving one flags every lot made from the lot, and every run that "
             "used them, for review. Nothing is recalculated until a reviewer does it.",
     "where": [("Reagent Inventory", "@@pfas-reagents")],
     "who": "bench",
     "effects": [
         ("Converted to the acid", P + "recipe_calc.py", "def as_acid("),
         ("A correction flags the lots made from it", P + "browser/reagents.py", "def _handle_save_certificate("),
     ]},
    {"id": "matrix-factor", "term": "Matrix factor and sample correction",
     "text": "This is how a concentration in the extract becomes a concentration in the sample. The "
             "reported value is the instrument value \u00d7 the factor, with one factor per matrix. Or "
             "it's back-calculated from each sample's logged amount and extract volume. The RL derived "
             "from the calibration levels uses the same factor.",
     "where": [("Matrices tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Read by the pipeline per matrix", W + "method_profiles.py", "def get_matrix_factor"),
         ("The derived RL", P + "calibration_levels.py", "matrix_factors"),
     ]},
    {"id": "qc-types", "term": "QC types",
     "text": "These are the QC samples a method runs on each worksheet: the method blank, LFB / LCS, LFSM,"
             " LFSMD and duplicate. A type runs while its row on the rules table is Enforced or Evaluate. "
             "The row of a type the method holds counts the analytes that don't have a window yet.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Which QC types the pipeline judges", P + "qc/qc_types.py", "def enabled_qc_types"),
     ]},
    {"id": "ccv-bracketing", "term": "CCV bracketing",
     "text": "A continuing calibration verification is run after every N counting injections, and a "
             "closing CCV ends the run. Counting injections are field samples and extraction QC, not "
             "calibrators or the ICV. N is the method's CCV frequency, and the Run Builder inserts the "
             "CCVs. In the method's run template, the calibrator line expands to the calibration standards"
             " when the curve is included. The field samples line can be moved, but it can't be removed.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles"), ("Run Builder", "@@pfas-run-builder")],
     "who": "config",
     "effects": [
         ("Spacing checked by the pipeline", W + "qc_engine.py", "def ccv_frequency_check"),
     ]},
    {"id": "dilution", "term": "Dilutions",
     "text": "A dilution can be planned when the run is built. It never replaces the undiluted injection. "
             "It runs with this run or separately, and it's prepared and recorded in step 4. A sample that"
             " read above the calibration range is re-injected diluted. The dilution is logged as a total "
             "fold, such as 10. The diluted result is reported as a retest of the analysis, with its own "
             "time and an RL multiplied by the fold. Each method says which routes it allows, under Lab "
             "Workflow, Dilutions. You can dilute the extract. You can take a smaller aliquot, diluted to "
             "volume before the EIS and extracted again on the next worksheet. Or you can re-spike the EIS"
             " into the diluted extract, which is a method modification, so its result is qualified. A "
             "dilution's surrogate, the EIS, is only judged when it was added to the dilution. It's judged"
             " against the method's window, with the lowest EIS recovery in a diluted extract as the low "
             "end when that's set. A dilution that didn't have it added isn't judged. The method chooses "
             "whether a diluted reading is always multiplied by the fold, or only when the standard that "
             "quantifies the analyte was added to the dilution. A re-spiked result is qualified when the "
             "method says so, with the code and wording the QAO sets in QC Qualifiers. The largest "
             "dilution, that lowest recovery, the smallest aliquot and the client's approval are the lab's"
             " own settings, from its SOP. Nothing is preset, and a project can override any of them.",
     "where": [("Extraction Guide", "@@pfas-extraction-guide"), ("Run & reporting tab", "@@pfas-method-profiles")],
     "who": "bench",
     "effects": [
         ("Reported as a SENAITE retest", P + "browser/dilution_retests.py", "from bika.lims.utils.analysis import create_retest"),
         ("RL scaled by the fold", P + "report_limits.py", "def scaled_rl"),
     ]},
    {"id": "data-review", "term": "Data Review gates",
     "text": "This is the technical review before release, as ISO/IEC 17025 7.8.4 sets out. The chain of "
             "custody, reagent and standard traceability, QC summary, final data and instrument report "
             "must all pass before the analyst submits and a manager verifies.",
     "where": [("Data Review", "@@pfas-data-review")],
     "who": "bench",
     "effects": [
         ("Review checks raised by the pipeline", W + "review_checks.py", "REVIEW_CHECKS"),
     ]},
    {"id": "raw-review",
     "term": "Editing raw traces",
     "text": "Data Review's Integration Review tab shows every chromatogram of the run as a bare card: "
             "the thumbnail, the compound's name and its state icon, and nothing else. The cards are in "
             "three sections, Analytes, Surrogates and Internal standards, each heading counting its "
             "failed, warning, manual and not detected cards, with a jump button to each section above "
             "them. A labelled compound is a surrogate or an internal standard by its role in the method "
             "profile's isotope standards list; a labelled compound the grid does not list goes under "
             "Surrogates, and every other compound is an analyte. By compound shows one analyte across "
             "every injection; by injection shows every analyte of one injection. The Sort and filter "
             "menu sorts A to Z or Action required first, and shows All, Action required only, Detected, "
             "Not detected or Integrated by hand. The tabs a worksheet shows follow its results mode: "
             "Validation shows Integration Review, Instrument Report and Comparison; Instrument software "
             "shows Instrument Report only; LIMS integration shows Integration Review only. While the "
             "worker processes the run, the tab stays and a band under the strip shows a looping ring, "
             "Processing run, the start time and an estimate; the page updates itself when the run is "
             "done, and the Overview carries one line with a button to the tab. Click a card to open its "
             "peak window, nearly the full screen. The chart is on the left, with one label box by the "
             "apex giving its retention time and area. The pane on the right is in groups: Result, Peak, "
             "Integration, Smoothing, Signal and Source. The Details button hides the pane and the label "
             "so the chart takes the width; under 900 px the pane drops below the chart. The values the "
             "method judges, retention time, asymmetry, S/N, qualifier S/N and ion ratio, are tinted "
             "pass, warning or fail where the method sets a limit, and read aloud as words; a value with "
             "no limit is plain. The Quantifier and Qualifier switch chooses the trace, the flags are "
             "chips, and Details also holds the engine and the file's transition. Previous and Next, or "
             "PageUp and PageDown, walk the grid without closing the dialog and ask first when a change "
             "is not applied. A peak is edited on the chart. Drag on empty chart to draw a dashed box and "
             "zoom to it; a click under 4 px does not zoom but sets an apex while the fit tool is on. "
             "Double-click empty chart for the whole window. The wheel zooms the time axis, and the axes "
             "are titled Intensity (counts) and Retention time (min). The baseline is drawn as a line "
             "with a hollow handle at each end. Each handle moves freely in time and in level together "
             "and snaps to the trace within a few pixels, with a tall grab band to catch it; hold Shift, "
             "or double-click the handle, to put the level back on the signal. With a perpendicular drop, "
             "the drop line is a vertical line to drag: it moves the edge the two peaks share, for both "
             "peaks at once, each listed as its own manual change; where the partner is not known on the "
             "card, it moves this peak only and the hint says so. The Start RT and End RT boxes, the "
             "handles and the drop line stay in step whichever is moved. Drag the line itself to move "
             "both edges together. A right-click on the chart, the Actions button and the menu key open "
             "the same menu: Set start here, Set end here, Drop baseline here, Baseline, Peaks found, Add "
             "peak at cursor, Split at cursor, Delete peak, Undo edit, Restore automatic, Set as expected "
             "retention time, Zoom to peak, Zoom to window and Copy values. The dashed line is the "
             "compound's expected retention time on the method: drag it to the peak and release, and the "
             "method takes the new time at once, the card says what was set and Next takes the focus; the "
             "menu entry takes the quantifier's own apex. The time must lie in every trace of the "
             "compound. An entry that cannot act is shown with the reason, and each entry's key is shown "
             "beside it. Dragging the axis pans it. Above the chart, the magnifiers zoom in and out and "
             "the corners go back to the whole window; zoomed, the counts fit what is shown. The "
             "Integration group starts with the score, 0 to 100, a judgement of the fit alone: both edges "
             "back to the baseline within the noise, no rise or shoulder inside the window, asymmetry in "
             "range, S/N above the method's floor, a small baseline slope, an apex that is not jagged, "
             "and for the symmetric and tailing peak fits the residual against the noise. It reads no QC outcome. "
             "The badge is passing at or above the method's Score to accept a fit, blank meaning the "
             "lab's default, and warning below it; its arrow opens the breakdown by check, each with its "
             "points against the total. The score only colours the badge: it feeds no count, no gate and "
             "no QC rule. The worker scores the fitting methods when it processes a run, so a run "
             "processed before the scores existed shows a dash until it is processed again. The fits "
             "stepper, left and right arrows beside the fitting method's name, goes through valley to "
             "valley, perpendicular drop, flat, tangent skim, the symmetric peak fit and the tailing peak fit, "
             "with the score following the fit shown; a step with no stored score shows the turning ring "
             "while it is asked for, then its score or Score not available. The symmetric peak fit is a "
             "Gaussian model of 3 parameters: height, centre and width. The tailing peak fit is an "
             "exponentially modified Gaussian, a Gaussian with an exponential tail, of 4 parameters. "
             "The stepper alone chooses the fit, also in the fit tool. The line the peak's area is read "
             "on is the solid one: the raw signal, which both engines sum between the edges, or the fitted "
             "curve when a fit is the integration (the raw signal then thin beside it); Show smoothed "
             "guide draws the smoothing the apex and edges were found on as a thin dashed line. A fit shown is a preview; it becomes the peak's integration only through "
             "Apply to this injection or Apply to all, and a symmetric or tailing peak fit only inside the method's "
             "fit limit. The Smoothing group is Off, Low, Mid or High. Off is no smoothing: it previews the "
             "signal itself, and is applied like any step. Mid is the compound's own setting, Low "
             "is one step narrower and High about double; Low is off when Mid is already 5 points, and no "
             "step is offered for a compound with no learned width under Adaptive auto. Changing it "
             "previews it on this peak and shows no score. Apply to this injection with another smoothing "
             "asks Change the smoothing for this compound: smoothing cannot be kept for one injection, so "
             "applying it refits every peak of the compound in the run, and the question says how many "
             "peaks integrated by hand keep their edges. Apply to all applies at once with no question. A "
             "pair or summed compound cannot take it. The change is listed under Processing changes, "
             "countersigned at release, and can be saved to the method as a new revision. Back to "
             "automatic, left of Apply to this injection, returns the peak to the system's default. The "
             "baseline has four modes. Valley to valley joins the two edge levels, the line for a peak "
             "that stands clear. Perpendicular drop draws one line under a pair of touching peaks, from "
             "the outer edge of the pair, and measures each peak above it; it applies where a "
             "neighbouring peak shares the valley. Tangent skim is for a small rider on the tail of a "
             "tall peak: the line runs from the signal at the rider's start to the signal at its end, so "
             "the tall peak's tail is not counted in the rider. Flat at the lower edge is a horizontal "
             "line at the lower of the two edge levels. Where no neighbour is found a drop is the valley "
             "line, and the menu says so. A level set by hand replaces the level its mode reads: the line "
             "between the two levels for valley and skim, flat at the lower of them for flat, and the "
             "line's value at the pair's outer edges for a drop. Whatever the method's area setting, a "
             "manual edit's area is the trapezoid of the signal above the line the analyst chose. Peaks "
             "found lists the other peaks the worker found in the window, each with its time, area and "
             "S/N, and a click chooses one. Another apex is chosen only on a single peak, and it names "
             "the peak whose own apex it is. A candidate is offered only when at least the method's "
             "Fewest points in a candidate of its raw samples stand at or above half its height, 3 by "
             "default, and its width is at least Smallest candidate width of the automatic peak's, 40 % "
             "by default, so a fragment on a tall peak's tail is not offered. At coarse sampling a narrow "
             "real peak can fall under it: lower the value for that compound or set the edges by hand. "
             "The choice is judged on the candidate's own area against the automatic peak's stored area. "
             "Add peak at cursor searches from the cursor for a peak above the compound's Peak search "
             "amplitude and fills in its edges; Split at cursor cuts the automatic peak at the cursor "
             "with a perpendicular drop, where a neighbour lies across it. Both are re-integrations. The "
             "card previews the new peak with the worker's own arithmetic and refuses an edit in the "
             "worker's words when its area is less than Smallest manual change from the automatic area, "
             "when its S/N is under Smallest S/N for a manual peak, when it holds fewer points between "
             "its edges than the method's Fewest points in a peak, when a level set by hand lies outside "
             "the trace's range, or when a perpendicular drop or tangent skim reads past the part of the "
             "trace kept at full resolution. Two of these are judged on the same edit in that order: the "
             "levels, then the fewest points. A valley above the method's Valley limit for a "
             "perpendicular drop, a skim above its Tangent skim ratio, and an edge nearer its apex than "
             "the method's Edges past the tail are noted as chips, never refused. A deleted peak is "
             "exempt from the first rule. A trace stored before the run was last processed may ask for "
             "the run to be processed again before a drop or skim can be measured on it. A deleted "
             "quantifier makes the analyte N.D.; a deleted qualifier makes the result N.C. on every run, "
             "a dilution too, whatever the S/N rule; and the ion ratio is taken from the qualifiers left. "
             "A qualifier is read only beside a quantifier peak, so a qualifier edit is refused while the "
             "quantifier has none, and one made before reads No effect, saying why; it keeps the reason "
             "and comment it was applied with and asks no initials or countersign. An edit the run cannot "
             "make, such as levels off the trace or a span too short to measure, is kept the same way. "
             "Deleting an isotope standard's peak asks for a confirmation that names the natives that "
             "lose their concentration, which then read N.Q., not quantified, and takes that injection's "
             "calibrators off the curve. A change to one injection is applied with Apply to this "
             "injection, Ctrl+S or Enter, which opens a box beside the buttons: the reason from the lab's "
             "list and a comment, both required. The card stays open, says Saved. Processing the run "
             "again and updates itself, with the grid behind it, once the run has been processed; submit "
             "and release wait until it has been. A peak changed by hand for one injection is filled "
             "amber, with the automatic peak's edges and line as a dashed grey outline, on the card, its "
             "thumbnail and the Manual changes list. At the end of review the Manual changes panel lists "
             "every edit with the line, levels, reason and comment it was given: the analyst initials "
             "once, and the verifier's Verify countersigns them, saved only once the worksheet is "
             "verified. Initials need the preparer sign right in People & Roles and the countersign the "
             "reviewer sign right, and both a signature on file. The verifier cannot be the analyst who "
             "initialled, or anyone who edited the peak since its last undo. An edit in the run's file "
             "that no change lists holds submit and release until it is undone. A method can also set "
             "Most calibrators dropped: more manual deletions than that on one analyte's curve fails its "
             "calibration check, and the Calibration tab names the levels and holds Approve. By injection "
             "lists the run's injections beside the grid in the order they were acquired, each with its "
             "place in the sequence, time, name, sample type and the most serious state of its cards: "
             "failed, the diamond with the number of failed checks named on hover or focus; manual; "
             "waiting; then passed. Where the clock order disagrees with the sequence the list says so. "
             "Each card carries its state icon at its top right. The card opens on the peak and a peak "
             "width either side. Under Signal, the Ion ratio row is tinted by the method's tolerance, "
             "each qualifier has an Expected ion ratio row under it, and the ratio follows a handle while "
             "it is dragged. Before a change to a calibrator whose ratio feeds the expected ion ratio, "
             "the card says how many samples will be checked again, and after the run is processed the "
             "Manual changes list names the samples whose verdict changed. Ctrl+Z and Ctrl+Y step back "
             "and forward through the drawing; U still undoes the saved edit. Ctrl+Left and Right walk "
             "the injections, Ctrl+Up and Down the compounds, + and - zoom, 0 shows the whole window, and "
             "? lists every key; Cmd works for Ctrl on a Mac, and no key acts while a text box has the "
             "focus. Apply to all and the fit tool have their own entries. ",
     "where": [("Data Review", "@@pfas-data-review")],
     "who": "bench",
     "effects": [
         ('A change to one injection takes a reason and a comment', P + 'browser/data_review.py', 'COMMENT_TEXT'),
         ('The card applies without leaving the page', P + 'browser/static/raw_data.js', 'Saved. Processing the run again'),
         ("The tab's sections and the jump buttons", P + "browser/static/raw_data.js", "raw-jumps"),
         ("Sort and filter", P + "browser/static/raw_data.js", "Sort and filter"),
         ("Sort by action first", P + "browser/static/raw_data.js", "Action required first"),
         ("Show integrated by hand", P + "browser/static/raw_data.js", "Integrated by hand"),
         ("The tabs follow the results mode", P + "browser/data_review.py", "Validation lists Integration Review, Instrument"),
         ("The processing band", P + "browser/templates/data_review.pt", "pfas-busy-line"),
         ("Double-click shows the whole window", P + "browser/static/raw_data.js", "Double-click for the whole window."),
         ("The axis titles", P + "browser/static/raw_data.js", "Intensity (counts)"),
         ("The drop line moves both peaks", P + "browser/static/raw_data.js", "The drop line moves the shared edge of both peaks."),
         ("The score breakdown", P + "browser/static/raw_data.js", "Score breakdown"),
         ("Score to accept a fit", P + "method_profile_sections.py", "Score to accept a fit"),
         ("The drop-line RT row", P + "browser/static/raw_data.js", "Drop-line RT"),
         ("The smoothing question", P + "browser/static/raw_data.js", "Change the smoothing for "),
         ("Smoothing is kept for the whole compound", P + "browser/static/raw_data.js", "Smoothing cannot be kept for one injection."),
         ("Peaks integrated by hand keep their edges", P + "browser/static/raw_data.js", "keep their edges."),
         ("Back to automatic", P + "browser/static/raw_data.js", "Back to automatic"),
         ("Expected ion ratio", P + "browser/static/raw_data.js", "Expected ion ratio"),
         ('The injections in the order they were acquired', P + 'raw_review.py', 'OUT_OF_ORDER = u"Acquired out of sequence order"'),
         ('The ion-ratio line under the readout', P + 'browser/static/raw_data.js', 'expected from'),
         ("A calibrator's ratio feeds the expected ion ratio", P + 'browser/static/raw_data.js', "This calibrator's ratio feeds"),
         ('Every key, listed', P + 'browser/static/raw_data.js', 'Show these keys'),
         ('The overview is by compound or by injection', P + 'browser/static/raw_data.js', 'By compound'),
         ('The baseline handles and the menu', P + 'browser/static/raw_data.js', 'Drop baseline here'),
         ('The four baselines', P + 'browser/static/raw_data.js', 'Flat at the lower edge'),
         ('Peaks found', P + 'browser/static/raw_data.js', 'Peaks found'),
         ('Add a peak at the cursor', P + 'browser/static/raw_data.js', 'Add peak at cursor'),
         ('Split at the cursor', P + 'browser/static/raw_data.js', 'Split at cursor'),
         ('A peak is deleted from its card', P + 'browser/static/raw_data.js', 'Delete peak'),
         ('Restore automatic', P + 'browser/static/raw_data.js', 'Restore automatic'),
         ('The Actions button', P + 'browser/static/raw_data.js', '"Actions"'),
         ('The baseline is one of four', P + 'browser/static/raw_data.js', 'The baseline is Valley, Drop, Flat or Skim.'),
         ('Another apex only on a single peak', P + 'browser/static/raw_data.js', 'Another apex is chosen only on a single peak.'),
         ('Another apex is the peak whose own apex it is', P + 'raw_review.py', 'Two peaks share the apex at'),
         ("An isotope standard's deletion is confirmed", P + 'raw_edit.py', 'Confirm to delete its peak in'),
         ("The tab's edits are one form", P + 'browser/templates/data_review.pt', 'form id="raw-edit"'),
         ('Smallest manual change', P + 'method_profile_sections.py', 'Smallest manual change'),
         ('Smallest S/N for a manual peak', P + 'method_profile_sections.py', 'Smallest S/N for a manual peak'),
         ('Fewest points in a peak', P + 'raw_review.py', 'a manual peak needs at least'),
         ('Levels outside the trace', P + 'raw_review.py', "lie outside the trace's range"),
         ('A drop or skim must stay inside full resolution', P + 'raw_edit.py', "reads past the trace's full-resolution region"),
         ('The valley note', P + 'raw_edit.py', 'The valley stands at'),
         ('The edge note', P + 'raw_edit.py', "sigma from the apex, under the method's"),
         ('Most calibrators dropped', P + 'method_profile_sections.py', 'Most calibrators dropped'),
         ('Submit and release wait for the run to be processed', P + 'raw_edit.py', 'Edits are waiting for the run to be processed again.'),
         ('The Manual changes panel', P + 'browser/templates/data_review.pt', 'Manual changes'),
         ('The verifier is never the analyst or an editor', P + 'manual_integration.py', 'a different person countersigns these manual changes'),
         ('A deleted qualifier is N.C. whatever the S/N rule', W + 'run_queue.py', 'for flag in qualifier_deleted_check(all_rows, analyte):'),
         ('A qualifier edit beside no quantifier peak is refused', P + 'raw_edit.py', 'a qualifier edit would have no effect.'),
         ('An edit with no effect asks nothing', P + 'manual_integration.py', 'less those the run could not apply'),
         ('Sign rights from People & Roles', P + 'manual_integration.py', 'sign right in People & Roles, so does not'),
         ('The countersign is saved once verified', P + 'browser/data_review.py', 'self._countersign_raw_changes(ws, save=True)'),
         ('An edit with no record holds the release', P + 'manual_integration.py', 'has no record. Undo it on the Integration Review tab'),
     ]},
    {"id": "spike-levels", "term": "Spike levels",
     "text": "The concentration a spiked QC sample is fortified at, per level (Low, "
             "Mid, High) and matrix, in that matrix's reporting unit (soil in ng/g, "
             "water in ng/L). Each spike on a worksheet is given a level; its "
             "amount is the level's unless the bench records what was added. LFSMD "
             "uses its LFSM's. Without a level, recovery is not judged and the release "
             "is held.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("Read for each spiked injection", W + "method_profiles.py", "def resolve_spike"),
     ]},
    {"id": "sequence-export", "term": "Injection list",
     "text": "The injection list is the built run as the file the instrument software imports, such as "
             "Waters MassLynx. It's kept per instrument in Import Studio, beside its import mapping. Each "
             "column is filled with the injection name, description, vial, injection type or level, or "
             "with a fixed text such as the MS or inlet method file. The injection type is written in the "
             "LIMS's words or in MassLynx's (Analyte / Standard / QC / Blank), chosen on its row. Until an"
             " instrument has one saved, the MassLynx starter is used, and it's named as such. The "
             "worksheet's Export button gives the same file.",
     "where": [("Import Studio", "@@pfas-import-studio"), ("Run Builder", "@@pfas-run-builder")],
     "who": "config",
     "effects": [
         ("Written to the injection list", P + "run_plan.py", "def export_rows"),
         ("Kept per instrument", P + "instrument_export.py", "def columns_for"),
     ]},
    {"id": "calibration-decision", "term": "New calibration curve",
     "text": "This says whether a run carries a new calibration curve. The method profile says when one is"
             " needed: every run, or when the last curve is too old or not approved. Otherwise the Run "
             "Builder asks the bench chemist. A run on a reused curve opens with a CCV, or with an ICV if "
             "the method says so. A new curve is followed by an ICV unless the method says not to. The "
             "answer, and who gave it, are recorded on the run.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles"), ("Run Builder", "@@pfas-run-builder")],
     "who": "bench",
     "effects": [
         ("Decided", P + "run_plan.py", "def curve_decision"),
         ("Opening checks", P + "run_plan.py", "def opening"),
     ]},
    {"id": "calibration-curve", "term": "Calibration curve",
     "text": "Each analyte's peak area over its internal standard's is fitted against each level's "
             "expected concentration, as the method's Curve fit, Weighting and Origin say.",
     "where": [("Calibration Archive", "@@pfas-calibrations"), ("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("The curve drawn and judged on the Calibration Archive", P + "browser/static/calibration_fit.js",
          "function fit(pts, opts)"),
         ("A raw run's curve, fitted as the method says", P + "quant_fit.py",
          "def fit(points, kind, weighting, origin, why=None):"),
         ("A manager's choice of fit, weighting and origin for one curve", P + "browser/calibrations.py",
          "def _handle_override(self):"),
     ]},
    {"id": "curve-origin", "term": "Curve origin and range",
     "text": "Origin means the same for every fit, in the curve card and the worker. Exclude fits a "
             "constant term. Force passes the curve through the origin and adds no point. Include "
             "adds the origin as a point weighted as the lowest calibrator, so the curve does not "
             "change with the unit. An average RF always passes through the origin and is not "
             "weighted. EPA 537.1 and EPA 533 require Force; EPA 1633A does not force a weighted "
             "curve; SW-846 8000D advises against Include. A quadratic must rise across its whole "
             "calibration range, or the run is refused, naming the analyte. In a sample, below "
             "a quadratic's lowest calibrator, the reading is taken on the curve between zero "
             "and that calibrator and kept only where, on the sample basis, it is at or above "
             "the MDL, so it can print with J; below the MDL, or with no MDL set for the analyte "
             "and matrix, it reads BLoQ with no number, and its record says which. A straight "
             "line keeps its number there. Standards and blanks keep their readings. A "
             "calibrator, ICV or CCV with no reading fails its check.",
     "where": [("Calibration Archive", "@@pfas-calibrations"), ("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("The origin weighted as the lowest calibrator", P + "quant_fit.py", "def origin_weight("),
         ("A quadratic refused when it turns within its range", P + "quant_fit.py", "def rises_across("),
         ("A sample read between the curve's ends", P + "quant_fit.py", "def sample_reading("),
         ("Below the lowest calibrator, a number only at or above the MDL",
          W + "pipeline.py", "def raw_below_mdl("),
         ("The card reads and refuses the same way", P + "browser/static/calibration_fit.js",
          "function sampleReading(m, y, bottom, top)"),
     ]},
    {"id": "extraction-batch", "term": "Extraction worksheet",
     "text": "The worksheet is the method's extraction batch. It holds its samples, then the QC the method"
             " profile or the project plan asks for, then each QC's parent sample and spike level, and "
             "each spike's lot and volume, before the labels are printed. Every member is injected under "
             "the name the LIMS gives it. A sample uses its SENAITE id, and a QC uses "
             "'<worksheet>-<QC><n>'. Once the guided extraction is finalised, the members are read only. "
             "The QC, parents, levels, amounts, spike lots and volumes show as text, and a save that would"
             " change one is refused. Only the subtraction blank can still be chosen, until a run is in. "
             "Rotate the blank's port is a Worksheet size setting. When it's on, the blank moves one port "
             "along on each worksheet on the same manifold.",
     "where": [("Worksheets", "worksheets")],
     "who": "bench",
     "effects": [
         ("QC populated from the method", P + "extraction_batch.py", "def plan_qc"),
         ("Read by the pipeline as the spike record", P + "dilution_ref.py", "extraction_batch.spike_map"),
         ("Each spike's lot and volume printed on the batch record", P + "extraction_logbook.py",
          "def spike_table"),
     ]},
    {"id": "chart-overlay", "term": "Control chart overlay",
     "text": "This plots a room's humidity or temperature, or a fridge's or freezer's temperature, on a "
             "second axis against the chart's runs. Each run takes the mean of that day's readings from "
             "the unit's sensor. When a drift in the QC results follows the room, it points to the "
             "environment rather than the method. Days without readings are left blank.",
     "where": [("Control Charts", "@@pfas-control-chart")],
     "who": "bench",
     "effects": [
         ("Each run's reading", P + "browser/controlchart.py", "def overlay_series"),
         ("The day's mean", P + "facility_qc.py", "def daily_means"),
     ]},
    {"id": "peak-asymmetry", "term": "Peak asymmetry",
     "text": "Every peak integrated from raw data is measured for its asymmetry factor: the "
             "width of its back half over its front half at 10 % of its height above its "
             "baseline (EPA 537.1 v2.0 §9.3.9). Control Charts, the QC kind Peak asymmetry, follows "
             "each analyte's factor at every run's mid-level calibrator, with the average and the "
             "2 and 3 SD limits of every control chart. It is tracked, not reviewed: no run is "
             "held for it. An initial demonstration of capability takes the factors of the "
             "first two eluting analytes from a reviewed run's mid-level calibrator, or typed "
             "values with the PDF of their calculation.",
     "where": [("Control Charts", "@@pfas-control-chart"), ("Method Studies", "@@pfas-method-studies")],
     "who": "bench",
     "effects": [
         ("Each run's mid-level calibrator", P + "asymmetry_track.py", "def mid_level(rows):"),
         ("The limits, from the plotted runs", P + "browser/controlchart.py", "def _asymmetry_chart_dict"),
         ("A point beyond a limit is marked, never held", P + "control_chart.py", "def lj_warnings"),
         ("The IDC's first two eluting analytes", P + "asymmetry_track.py", "def first_eluting(run, n=2):"),
     ]},
    {"id": "project-qapp", "term": "Project QAPP",
     "text": "The quality assurance project plan a project's work follows. A QAPP belongs to "
             "one client but can be reused by other projects, so the list is not filtered by "
             "the client chosen. None means the work follows the laboratory's internal "
             "quality system.",
     "where": [("Projects", "@@pfas-projects")],
     "who": "config",
     "effects": [
         ("The QAPP list", P + "browser/projects.py", "def _list_qapp_docs"),
     ]},
    {"id": "calibration-levels", "term": "Calibration levels",
     "text": "The method's calibration ladder, in ng/mL in the extract or ppt in the "
             "sample. Its lowest level gives each analyte's RL unless one is typed (an "
             "ng/mL level is multiplied by the matrix factor), and it suggests the spike "
             "levels. An analyte calibrated over another range has a multiple of the "
             "ladder up to its highest standard.",
     "where": [("Analytes tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("The derived RL", P + "calibration_levels.py", "def derived_rl"),
     ]},
    {"id": "eis-limits", "term": "Surrogate (EIS) recovery limits",
     "text": "These appear for a method whose Engine turns them on, such as EPA 1633A. Each SUR standard "
             "has a recovery window for aqueous samples and one per matrix class. A class limit overrides "
             "the aqueous one for that class, and a blank class cell uses the aqueous limit. A class set "
             "to None isn't assessed. Its cell shows \u2717, and the certificate says Not assessed. That's"
             " different from No criterion set, which means there's no window at all.",
     "where": [("Isotope standards tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("One grid, stored per isotope standard", P + "method_profile_sections.py", "def read_eis_grid"),
         ("A class set to None", P + "profile_grids.py", "NOT_ASSESSED_WORDS = \"Not assessed for {0}\""),
         ("The certificate says Not assessed", P + "coa_qc_standards.py", "\"not assessed\": \"Not assessed\""),
     ]},
    # ── Publishing and documents ──────────────────────────────────────────
    {"id": "reporting-template", "term": "Reporting template revision",
     "text": "The reporting template is the controlled version of the certificate. Its settings, the "
             "per-method certificate formats and its certificate layout (Document Templates) are issued "
             "together by a manager. No certificate is published until a revision with a certificate "
             "layout is issued, and a draft layout doesn't count. A later change shows as an unissued "
             "change until the next revision is issued.",
     "where": [("Reporting Template", "@@pfas-report-template")],
     "who": "config",
     "effects": [
         ("Publishing waits for the first revision", P + "browser/guards.py", "class ReportTemplateGuard"),
         ("And for an issued certificate layout", P + "browser/guards.py", "class CertificateLayoutGuard"),
         ("No certificate stored without one", P + "browser/coa_storage.py", "raise DesignedCertificateError(LAYOUT_NEEDED)"),
         ("No sample's report in another template", P + "browser/coa_storage.py", "raise DesignedCertificateError(OTHER_TEMPLATE"),
         ("A designed certificate must be complete to issue", P + "browser/report_template.py", "dt.validate(\"coa\", designed)"),
     ]},
    {"id": "document-designs", "term": "Designed documents",
     "text": "Layouts drawn in the document designer for the certificate, the batch "
             "record, the preparation record, QC Review, the settings report and labels. A design is a "
             "draft until issued; an issued design is that document from then on, and "
             "it must show every required part.",
     "where": [("Document Templates", "@@pfas-document-templates")],
     "who": "config",
     "lists": ["doc_categories"],
     "effects": [
         ("Required parts checked when issuing", P + "document_templates.py", "def validate(kind, template)"),
     ]},
    {"id": "extraction-forms", "term": "Extraction forms",
     "text": "Each method has one extraction form. To change what the bench fills in, issue a revision. "
             "Each revision is signed and kept as it was issued, with its PDF. The list shows each form's "
             "status, the revision in force and who signed it. A method with no form isn't held at "
             "release.",
     "where": [("Extraction Forms", "@@pfas-extraction-forms")],
     "who": "config",
     "effects": [
         ("A form is made from the method's stages", P + "extraction_forms.py", "def new(portal, method_id, profile, who, when)"),
         ("The revision in force is the newest issued one", P + "extraction_forms.py", "def in_force(portal, method_id)"),
     ]},
    {"id": "extraction-form", "term": "Designing an extraction form",
     "text": "Design the stages as the analyst sees them. Select a question, block or column to set its "
             "words, width and text size. Locked values are needed for the results, so they can be moved "
             "but not removed. Save the draft, then issue it with a note and your signature.",
     "where": [("Extraction Forms", "@@pfas-extraction-forms")],
     "who": "config",
     "effects": [
         ("The draft is saved with the problems it has", P + "extraction_forms.py", "def save_draft(portal, method_id, definition, stamp, who, when, profile=None)"),
         ("What the results need is locked", P + "result_inputs.py", "def needed(profile, matrix=None)"),
     ]},
    {"id": "expiry-defaults", "term": "Expiry defaults",
     "text": "This is the shelf life given to a lot whose label states no expiry. A reagent's runs from "
             "its receipt, a mobile phase's and any other container's from its opening, and a prepared "
             "standard's from its preparation. An in-house preparation also takes a parent lot's expiry "
             "when that's earlier than its own.",
     "where": [("Reagent Inventory", "@@pfas-reagents")],
     "who": "config",
     "effects": [
         ("A lot without a stated expiry", P + "browser/reagents.py", "reagent_default_days"),
         ("A preparation inherits an earlier parent expiry", P + "browser/prepared_standards.py",
          "expiry_inherited_from"),
     ]},
    {"id": "batch-records", "term": "Batch records",
     "text": "Each worksheet's record from receipt to release: the samples' chain of custody, "
             "the extraction worksheet, every stage of the guided extraction, the lots the run was "
             "loaded with, the injection list and the review. The record is kept under the method "
             "revision its extraction started with, so a later change to the method never moves "
             "it. A record is not started, open, finalised, run built or released; the list "
             "opens on In progress, every worksheet not yet released, the 50 oldest first, "
             "or shows every one.",
     "where": [("Batch records", "@@pfas-batch-records")],
     "who": "bench",
     "effects": [
         ("Where a record is", P + "batch_record.py", "def state(session, manifest, checklist, review_state"),
         ("The record from each store", P + "batch_record.py",
          "def assemble(ws_id, method_title, revision, receipt, members, stages_review, loaded, run, review,"),
         ("The chain of custody Data Review checks", P + "coc_records.py", "def summary(records, numbers)"),
     ]},
    {"id": "extraction-corrections", "term": "Extraction corrections",
     "text": "A finalised extraction record is corrected, never edited. Amend changes one fact to a value "
             "the method defines. The original stays on the record with the reason, and the run is judged "
             "again. A wrong or unknown amount added means a re-extraction. Nothing from those samples and"
             " QC is reported, their analyses leave the worksheet for the next extraction, and a "
             "re-extraction can't be undone. Send back reopens the samples and QC, a stage, the run build "
             "or the data import. Undo puts the recorded value back in force. Final Data and Instrument "
             "Report are signed off again once the run is judged. A different person with the reviewer "
             "sign right confirms each correction before release.",
     "where": [("Batch records", "@@pfas-batch-records")],
     "who": "bench",
     "effects": [
         ("The log and its rules", P + "extraction_amendments.py",
          "def amend(state, members, member_id, field, to, reason, who, when, ws_state, can_act,"),
         ("The record in force", P + "extraction_amendments.py", "def members_in_force(members, state)"),
     ]},
    {"id": "settings-report", "term": "Settings report",
     "text": "Every quality-control setting and whether the pipeline actually judges it, "
             "printable for an assessor. A blank setting is unset (the method default "
             "applies). The configuration id changes whenever any setting changes, so "
             "two reports with the same id describe the same configuration.",
     "where": [("Print on Method Profiles", "@@pfas-method-profiles")],
     "who": "system",
     "effects": [
         ("Configuration id over every store", P + "settings_report.py", "def fingerprint(*stores)"),
     ]},
    {"id": "value-sources", "term": "Where the values come from",
     "text": "Every value the system ships with comes from a published source, listed below by "
             "document and section, or is the laboratory's own setting, entered on the method's "
             "pages. The values carry no citation of their own: an assessor finds the basis of "
             "each here. A regulatory limit is the exception: it keeps its source, which a "
             "certificate prints beside it. Test material, such as working spreadsheets, "
             "instrument files supplied for testing and demonstration data, is never a source.",
     "where": [("Settings Report", "@@pfas-settings-report"), ("Regulatory Limits", "@@pfas-regulatory-limits")],
     "who": "system",
     "lists": ["value_sources"],
     "effects": [
         ("No method profile stores a citation beside a value", P + "value_sources.py", "def strip_citations"),
         ("The Settings Report points here", P + "browser/templates/settings_report_body.pt",
          "hid string:value-sources"),
         ("The designed Settings Report prints this entry's address", P + "report_documents.py",
          "(\"value_sources\", \"Where the values come from\","),
         ("A regulatory limit keeps its source on the certificate", P + "coa_document.py",
          "text += \" (%s)\" % f[\"citation\"]"),
     ]},
    {"id": "publishing-holds", "term": "Why a sample cannot be published",
     "text": "Publishing, and publishing again, is held until the cause is fixed. The causes are no "
             "identified method, no issued reporting template, no issued certificate layout, no laboratory"
             " address, or a run whose surrogate / internal-standard verdicts are missing, unrounded or "
             "judged under another rule. A sample with no run at all isn't held. Issue also asks the QC "
             "Summary again at that moment. If a hold applies then, such as a qualifier set to block after"
             " release, the issue is refused with its reason, as Approve Release would refuse it.",
     "where": [("Data Review", "@@pfas-data-review"), ("Reporting Template", "@@pfas-report-template")],
     "who": "system",
     "lists": ["publish_holds"],
     "effects": [
         ("Method identified", P + "browser/guards.py", "class SampleMethodGuard"),
         ("Reporting template issued", P + "browser/guards.py", "class ReportTemplateGuard"),
         ("Certificate layout issued", P + "browser/guards.py", "class CertificateLayoutGuard"),
         ("Laboratory address set", P + "browser/guards.py", "class LabAddressGuard"),
         ("Surrogate / internal-standard verdicts", P + "browser/guards.py", "class QCStandardsGuard"),
         ("A QC hold at the moment of issue", P + "browser/controlled_publications.py", "def qc_hold_refusal("),
     ]},
    {"id": "reprocess", "term": "Reprocess a run",
     "text": "Import the run's instrument file again, so the pipeline judges it again with today's method "
             "profile and issued rounding rule. You need this for runs stored before verdicts were kept, "
             "or before checks used the rounded value.",
     "where": [("Run Builder", "@@pfas-run-builder")],
     "who": "bench",
     "effects": [
         ("A re-import replaces the run's stored rows", W + "injection_store.py", "DELETE FROM injection_results WHERE batch_id=?"),
         ("The earlier import's rows are kept as superseded", W + "injection_store.py", "def begin_import("),
     ]},
    {"id": "method-identified", "term": "Identified method",
     "text": "A certificate needs one method: the one every reported analysis carries "
             "(set when it goes on a worksheet with a method). An analyte a project "
             "adds to the method is accepted without it.",
     "where": [("Worksheets", "worksheets")],
     "who": "bench",
     "effects": [
         ("One answer for the certificate and the publish check", P + "sample_method.py", "def identify_from"),
         ("A project's added analytes accepted", P + "sample_method.py", "def project_added"),
     ]},
    # ── Signatures and access ─────────────────────────────────────────────
    {"id": "sign-rights", "term": "Sign rights",
     "text": "Three sign rights, switched on per person on People & Roles with their "
             "title, credentials and signature. Preparer signs a preparation record as "
             "its maker and a batch record as its finaliser; Reviewer signs the review "
             "of either; Authoriser signs certificates. A designed document that places "
             "a signature its signer may not give is refused.",
     "where": [("People & Roles", "@@pfas-people"), ("My profile", "@@pfas-my-profile")],
     "who": "config",
     "effects": [
         ("Certificate signatories checked", P + "browser/coa_document.py", "may not sign as"),
         ("Batch record, preparation record and QC Review signatories", P + "browser/doc_people.py", "class SignatoryError"),
     ]},
    {"id": "lab-director", "term": "Laboratory Director",
     "text": "The one person named on the Laboratory page whose name and signature appear as "
             "Director on designed documents.",
     "where": [("Laboratory", "@@pfas-laboratory")],
     "who": "config",
     "effects": [
         ("Read for every designed document", P + "browser/staff.py", "def director_userid"),
     ]},
    {"id": "laboratory-page", "term": "Laboratory",
     "text": "The laboratory's name, addresses, accreditation, logo and Director, kept as "
             "SENAITE's own Laboratory record so SENAITE and the add-on never disagree. The name "
             "is the browser tab title and the sign-in page heading; the logo, uploaded here, is the site logo. "
             "Only a Lab Manager or a site administrator saves it; a Lab Clerk "
             "cannot edit the Laboratory. A certificate already issued keeps the identity it "
             "was issued with.",
     "where": [("Laboratory", "@@pfas-laboratory")],
     "who": "config",
     "effects": [
         ("The Director is SENAITE's Laboratory Supervisor", P + "lab_identity.py", "def set_supervisor"),
         ("Every change recorded in Configuration History", P + "lab_identity.py", "def save(portal, values"),
     ]},
    {"id": "people-roles", "term": "People and roles",
     "text": "Each person's sign-in, Lab Contact, roles, badge and e-mail. A Lab Manager changes "
             "another person's roles with a reason, never their own, and never on an "
             "administrator's account; only a site administrator takes the Lab Manager role away "
             "or changes a Lab Manager's e-mail or password reset. Deactivating a person needs a "
             "reason: their account leaves every role group, their badge is revoked, and the "
             "account stays for the audit trail. "
             "Pickers list only active people with a sign-in. Every change is recorded in "
             "Configuration History.",
     "where": [("People & Roles", "@@pfas-people"), ("Configuration History", "@@pfas-config-history")],
     "who": "config",
     "effects": [
         ("Only a Site Administrator removes the Lab Manager role", P + "role_guard.py",
          "Only a Site Administrator takes the Lab Manager role away."),
         ("Accounts managed only within these limits", P + "role_guard.py", "def may_manage_account"),
         ("The reset e-mail sent under a narrow elevation", P + "role_guard.py", "def send_reset"),
     ]},
    {"id": "read-only-accounts", "term": "What you may do, and read-only accounts",
     "text": "My profile lists what your roles let you do. It reads the same rules the pages apply. "
             "Bench work is open to every signed-in lab user: logbooks, extractions and inventory. "
             "A read-only account can open and read every page it's allowed to, but it can't change "
             "anything. A shared guest account is read-only, and so is an account whose only lab role "
             "is the inspector's. When someone holds the inspector's role beside a lab role, they keep "
             "that lab role's powers. A shared guest account also can't change its own password, PIN "
             "or picture, and it can't sign anything.",
     "where": [("My profile", "@@pfas-my-profile"), ("People & Roles", "@@pfas-people")],
     "who": "config",
     "effects": [
         ("A read-only account can't change anything", P + "browser/perms.py", "def reads_only"),
         ("The permissions table read from the pages' own gates", P + "browser/lab_staff.py",
          "def permissions(self)"),
         ("A guest account's profile is drawn without a form", P + "browser/lab_staff.py", "def guest(self)"),
     ]},
    {"id": "time-language", "term": "Time and language",
     "text": "The site language and the laboratory time zone, which is Plone's own setting. Every "
             "time the system shows, prints or reads follows that one zone: a time you type is "
             "read in it, and a date with no time is never moved. Printed documents say once "
             "which zone their times are in. Stored records are not changed. Both settings are "
             "checked before either is saved, so a refusal changes neither.",
     "where": [("Time & Language", "@@pfas-time-language")],
     "who": "config",
     "effects": [
         ("A zone not on the list is refused", P + "browser/time_language.py", "def _zone_ok"),
         ("The change is recorded", P + "browser/time_language.py", "Laboratory time zone"),
     ]},
    {"id": "system-page", "term": "System",
     "text": "Notice reminders and the raw-data share, with links to Plone's own mail, security "
             "and site panels, which only a site administrator sees. The raw-data share is "
             "saved by a site administrator only.",
     "where": [("System", "@@pfas-system")],
     "who": "site_admin",
     "effects": [
         ("The share saved with its change recorded", P + "browser/system_settings.py", "def _save_raw"),
     ]},
    {"id": "backups", "term": "Backups",
     "text": "Every backup is encrypted to the Director's and the QAO's keys, which are kept offline. So "
             "the server can make backups, but it can't read them. A full install backup can rebuild the "
             "whole system. A full backup each quarter, with a daily increment in between, keeps any day "
             "of the last 90 and every quarter for 5 years. Once a quarter, a key holder restores a backup"
             " into a test system. One method's configuration can be restored on its own. Its changes are "
             "shown first, and they're recorded in Configuration History with the reason. Status is the "
             "backup tool's own report after each run. A site administrator changes the backup settings "
             "here, with a reason. The settings are the destination, when backups run, when old ones are "
             "removed, the public keys, and the folders the system snapshots and the store backups are "
             "kept in. Each change waits for the tool's next run, which applies it or refuses it and says "
             "so under Settings changes. A destination must be mounted and writable, and there must be at "
             "least two public keys and no private key. You can withdraw a change that's still waiting. "
             "Backups already made can only be read with the keys they were made with.",
     "where": [("Backups", "@@pfas-backups"), ("Configuration History", "@@pfas-config-history")],
     "who": "config",
     "effects": [
         ("A failed backup or a restore test due on the Manager's landing", P + "attention.py", "Restore test due"),
         ("A method restore through each store's tracked saver", P + "method_restore.py", "def apply"),
         ("Settings changes, applied by the tool at its next run", P + "backup_settings.py", "def request("),
     ]},
    {"id": "signatures", "term": "Signatures page",
     "text": "This page lists every electronic signature the system has recorded, for Managers. You can "
             "filter by kind, signer, meaning, the days it was signed and its state. Sealed and Unsealed "
             "say whether the seal worker has sealed the row. Superseded and Withdrawn say a later row "
             "replaced it or took it back. Orphan is a signature whose record no longer exists or no "
             "longer lists it. Check signature log checks that no signature row has been changed or "
             "removed since it was written, and it says where the log holds or where it breaks. Export CSV"
             " downloads the rows the filters show, and Open goes to the signed record. Only the signer "
             "can withdraw a signature, and always with a reason. It then stops counting, and the record "
             "needs it to be given again. The seal worker block says whether the seal key is usable, how "
             "many rows have waited more than 10 minutes for their seal, and when the worker last "
             "reported.",
     "where": [("Signatures", "@@pfas-signatures")],
     "who": "config",
     "effects": [
         ("A withdrawal needs a reason", P + "browser/signatures_page.py",
          "Give the reason for withdrawing the signature."),
         ("Only the signer withdraws", P + "browser/signatures_page.py", "def may_withdraw("),
         ("The chain check names the first broken row", P + "browser/signatures_page.py",
          'CHAIN_BROKEN = "Chain broken at row %d"'),
         ("Orphans found from each record's own list", P + "browser/signatures_page.py", "def orphans("),
     ]},
    {"id": "signature-ledger", "term": "Signature ledger",
     "text": "The one record of who signed what: each signature is a row naming the record, "
             "the content it signed by its hash, the meaning, the signer and the time, chained "
             "to the row before it so that a changed or removed row breaks the chain. Rows are "
             "never changed or deleted; the seal worker adds the laboratory's seal to each row "
             "once. A record shows its signatures from here. Signing the same content again is "
             "the same row; signing after a withdrawal, or after another person's signature "
             "replaced yours, is a new row that names the one it replaces.",
     "where": [("Signatures", "@@pfas-signatures")],
     "who": "system",
     "effects": [
         ("Rows are never deleted", P + "esig/ledger.py", "signatures_no_delete"),
         ("Each row chained to the one before", P + "esig/ledger.py", "def verify_chain("),
         ("A re-sign after a withdrawal is a new row", P + "esig/signing.py", "def _resolve_supersedes("),
         ("The worker reports its seal key and the last row", "pfas_pipeline/esig_seal.py", "def write_head("),
     ]},
    {"id": "badges", "term": "Badges and lab terminals",
     "text": "At a registered lab terminal a badge scan signs its holder in (and "
             "switches user); the terminal signs out after 10 minutes without "
             "activity. Administrators always use their password.",
     "where": [("Lab terminals", "@@pfas-terminals"), ("People & Roles", "@@pfas-people")],
     "who": "config",
     "effects": [
         ("Idle sign-out enforced by the server", P + "browser/badges.py", "IDLE_SECONDS = 600"),
         ("No badge sign-in for administrators", P + "browser/badges.py", "NO_BADGE_ROLES"),
     ]},
    # ── EDD ───────────────────────────────────────────────────────────────
    {"id": "edd-values", "term": "EDD values and precision",
     "text": "The EDD reports exactly what the certificate reports: the rounded "
             "result, RL and MDL at the laboratory's precision, and the same "
             "non-detect decision. A sample the certificate cannot assemble blocks the "
             "EDD.",
     "where": [("EDD settings", "@@pfas-edd-config")],
     "who": "system",
     "effects": [
         ("Rows from the certificate's assembly", P + "edd_builder.py", "def _certificate_rows"),
     ]},
    {"id": "edd-qualifiers", "term": "EDD qualifier codes",
     "text": "Each internal qualifier on a result is issued as the state's code, from the state profile's "
             "qualifier map, with distinct codes joined. When an internal code has no state code, or the "
             "state doesn't accept a joined code, the EDD is blocked until it's mapped.",
     "where": [("EDD settings", "@@pfas-edd-config")],
     "who": "config",
     "effects": [
         ("Mapped, joined, unmapped refused", P + "edd_builder.py", "def _issue_qualifiers"),
     ]},
    {"id": "edd-profiles", "term": "EDD state profiles",
     "text": "Each state programme's EDD format and vocabulary: its columns and headings, sample-type "
             "codes, qualifier and QC-type codes, and the state's analyte codes. The seeded format is the "
             "base, and a client is given a profile on its Client reporting page. The state's lookup "
             "tables keep the valid codes current.",
     "where": [("EDD settings", "@@pfas-edd-config")],
     "who": "config",
     "effects": [
         ("A client's profile (the default profile otherwise)", P + "edd_store.py", "def get_edd_profile_for_client"),
     ]},
    {"id": "client-reporting", "term": "Client reporting",
     "text": "A client's reporting on one page, saved together: its default report tier, then "
             "its EDD on or off, its profile and the fields that profile asks for. A new sample "
             "takes its client's tier when it is registered, and keeps it if the client's "
             "default later changes; a Lab Manager can change a sample's own tier until the "
             "sample is published. A sample registered before tiers existed reports at its "
             "client's tier, T1 until it is set. Open it from the client's Client reporting tab.",
     "where": [("Clients", "clients")],
     "who": "config",
     "effects": [
         ("A client's default report tier, T1 until set", P + "edd_store.py", "\"report_tier\": \"T1\""),
         ("Only a tier the page offers is saved", P + "browser/edd_config.py", "TIER_NOT_OFFERED"),
         ("A new sample takes its client's tier", P + "report_tiers.py", "def on_sample_initialized"),
         ("A sample's own tier, else its client's", P + "report_tiers.py", "def tier_id_of"),
         ("Read-only once published", P + "extenders/sample.py", "class _ReportTierField"),
     ]},
    {"id": "edd-column-mapped", "term": "Column-mapped EDD profiles",
     "text": "A delivery format is described on the EDD pages, never in code. Each file has its name, with"
             " the SDG, batch and date inserted as chips. It has its rows, which can be one per sample, "
             "one per result, or one per test and lab batch. It also has its delimiter, its header row and"
             " its line ending. The header row can be plain, a comment row with its prefix, or left out. "
             "Several files are delivered as one zip. Each column has its heading and the platform fact it"
             " carries, or a constant, or nothing. It can have a fact to use when that one is blank, a "
             "code map, and one of the formats: date:%m/%d/%Y %H:%M, cas:dashed, cas:digits, upper or lower."
             " It can say when it's written: when a fact is present or absent, or when a fact = a value, "
             "!= a value, is in a,b or is not in a,b. It also says how a list of codes is joined, and "
             "whether it's required, taken from a value list, or limited to a maximum length. Each code "
             "map turns our value into the format's code. A map keyed by a second fact looks up "
             "\"value|second\" first, for example Drinking Water|FB. A value a map lacks, a blank required"
             " field, a code outside its list and a problem with the profile itself all block the "
             "delivery. A value list is one column of a sheet of the agency's workbook, or pasted codes. "
             "Lab values are the lab's identity, named for the columns, and the sample delivery group "
             "follows the prefix and format values. Client fields are what a client gives, on its Client "
             "reporting page, for any profile. The profile is chosen for each export on EDD downloads. A "
             "profile that no client uses can be deleted.",
     "where": [("EDD settings", "@@pfas-edd-config")],
     "who": "config",
     "effects": [
         ("A value a map lacks is refused", P + "edd_delimited.py", "def lookup"),
         ("A profile's own problems block the delivery", P + "edd_delimited.py", "def problems"),
         ("The profile chosen for an export", P + "edd_store.py", "def get_edd_profile_for_client"),
         ("Deleted only when no client uses it", P + "edd_store.py", "def delete_edd_profile"),
     ]},
    {"id": "import-profiles", "term": "Import layouts",
     "text": "An import layout says how an instrument export is laid out and what its columns mean. It's "
             "saved by name in Import Studio. The reader options are form controls: the delimiter, "
             "encoding, header row, missing-value markers and rows to skip, and whether the file is a long"
             " table, has column groups per compound on two header rows, or has one block per compound. "
             "The studio and the worker read a file with them in the same way. A file is matched to the "
             "active layout it fits best. By default, the columns of the fields the layout needs must be "
             "found: the injection, the compound, a result and any it marks required. They're compared "
             "without case, spacing, punctuation or a unit in brackets, and other columns may be added or "
             "left out. A layout set to \"exactly these columns\" asks for the same columns. The run's "
             "instrument ranks first, then the most columns matched. A tie is refused, and the refusal "
             "names both layouts. A file that no layout fits is refused, and the refusal names each "
             "missing column and the nearest headers. The file is then mapped in Import Studio from what "
             "was found, never guessed. A layout bound to an instrument is only used for its runs. A "
             "retired layout is never used, and a deleted one is kept in Configuration History. The "
             "export's words for the platform's are mapped one per line (field: export's word = "
             "platform's), and scales one per line (field = factor, or percent). A row named for a "
             "compound plus the qualifier suffix is that compound's qualifier transition.",
     "where": [("Import Studio", "@@pfas-import-studio")],
     "who": "config",
     "effects": [
         ("The pipeline reads only saved mappings", W + "importer.py", "column mapping saved in Import Studio"),
         ("A file is matched to one layout, else refused", P + "import_layouts.py", "def match"),
         ("An export no row of which can be read is refused", W + "pipeline.py", "def refuse_unreadable"),
     ]},
    # ── Projects ──────────────────────────────────────────────────────────
    {"id": "project-specs", "term": "Project specs",
     "text": "A project's differences from its method (added analytes, reporting "
             "limits, recovery windows, RPD limits, isotope standards). Batches linked "
             "to the project are judged and reported by the method with these applied "
             "(the effective profile). Anything looser than the method is listed as a "
             "departure on the certificate.",
     "where": [("Projects", "@@pfas-projects")],
     "who": "config",
     "effects": [
         ("Certificate and Data Review read the effective profile", P + "project_specs.py", "def profile_for_batch"),
         ("Departures from the method", P + "project_specs.py", "def departures"),
     ]},
    # ── Equipment and traceability ────────────────────────────────────────
    {"id": "equipment-types", "term": "Equipment type obligations",
     "text": "This is what every instrument of a type owes: how often it's checked, whether its readings "
             "are corrected, whether it needs an external certificate, and its unit and tolerance. It's "
             "set on the type, never per page. Each item names the units it reads in, chosen from the "
             "lab's measurement units on its Equipment settings. A reading taken with it is recorded in "
             "one of them.",
     "where": [("Equipment Types", "@@pfas-equipment-types")],
     "who": "config",
     "effects": [
         ("Due dates per type", P + "equipment_types.py", "def due(req,"),
         ("Balance tolerance as a percentage of nominal", P + "equipment_types.py", "def within(nominal, actual, pct)"),
         ("The units an item reads in", P + "equipment_types.py", "def measures_in(raw)"),
     ]},
    {"id": "pipette-quarter", "term": "Pipette calibration due",
     "text": "One calibration in each calendar quarter: a calibration in Q4 2026 makes the "
             "next due in Q1 2027, by its last day. An external calibration is due when its "
             "certificate says.",
     "where": [("Pipettes", "@@pfas-pipette-calibration")],
     "who": "bench",
     "effects": [
         ("The quarter's last day", P + "facility_qc.py", "def quarter_due(cal_date)"),
     ]},
    {"id": "sensor-key", "term": "Sensor key",
     "text": "One key for the whole laboratory. Each Raspberry Pi sends it with every "
             "reading, together with its sensor ID, the time, the temperature and the "
             "humidity. The sensor ID is matched to the instrument whose Equipment settings "
             "hold it, and the reading goes into that instrument's temperature log, judged "
             "against its own range. Equipment Checks shows it.",
     "where": [("Equipment Types", "@@pfas-equipment-types")],
     "who": "config",
     "effects": [
         ("The key is checked", P + "browser/facility_qc.py", "expected_key = db.get_api_key("),
         ("The sensor finds its instrument", P + "browser/equipment.py", "def get_unit_by_sensor(sensor_id)"),
     ]},
    {"id": "coc", "term": "Chain of custody",
     "text": "Each shipment gets one CoC, and the LIMS numbers it. The sampler enters each sample and "
             "submits the CoC. The laboratory then records the receipt and whether the shipment complies. "
             "Temperatures and on ice are asked when a sample's method sets a receipt range, and they're "
             "judged against that range. Within holding time is asked when the method sets a holding time."
             " A paper kit CoC is transcribed here, and its scan is attached before receipt. A signed "
             "correction changes the receipt date and keeps the original.",
     "where": [("Chain of Custody", "@@pfas-coc")],
     "who": "bench",
     "effects": [
         ("What blocks receipt, and what is flagged", P + "coc_records.py", "def receipt_problems(record, receipt, extra_flags=(), asked=None)"),
         ("What a receipt asks", P + "coc_records.py", "def asked_checks(samples)"),
         ("Receipt temperatures judged against the method's range", P + "coc_records.py", "def judge_temperatures(readings, on_ice)"),
         ("The receipt date in force", P + "coc_records.py", "def received_in_force(record)"),
         ("Who may edit a CoC", P + "coc_records.py", "def may_edit(record, staff, own_client)"),
         ("What a CoC row must give", P + "coc_entry.py", "def row_problems(rows, field_qc_types)"),
     ]},
    {"id": "homogenisation", "term": "Homogenisation and composites",
     "text": "Each sample says how it's homogenised. This is filled in from its matrix's default when the "
             "sample is made. A composite says how many items were combined into it. These are separate "
             "items, such as eggs, fish or portions, ground together into this one sample. The bench "
             "records each homogenisation, and anything that differs from the request needs a note.",
     "where": [("Homogenisation", "@@pfas-homogenisation"),
               ("Homogenisation Techniques", "@@pfas-homogenisation-setup")],
     "who": "bench",
     "effects": [
         ("The matrix default is frozen on the new sample", P + "homogenisation.py", "def on_sample_initialized(sample, event)"),
         ("What a composite must state", P + "homogenisation.py", "def composite_problems(composite, units, description)"),
         ("What a homogenisation record must explain in a note", P + "homogenisation.py", "def record_warnings(req, method, unit_name, cleaned, units_combined, methods)"),
     ]},
    {"id": "balance-before-weighing", "term": "Balance checked before weighing",
     "text": "A stage that lists a balance cannot be completed until the balance chosen "
             "has passed its check that day. A deviation note does not unlock it. "
             "A correction is judged on the day the stage was first done.",
     "where": [("Balance", "@@pfas-balance-log"), ("Extraction Guide", "@@pfas-extraction-guide")],
     "who": "bench",
     "effects": [
         ("Blank, unregistered, failed and unchecked balances block", P + "bench_queue.py", "def balance_blocks(balances)"),
         ("The stage refuses whatever note is written", P + "browser/extraction_guide.py", "if blocks or (warnings and not deviations):"),
     ]},
    {"id": "guided-extraction", "term": "Guided extraction",
     "text": "The guided extraction walks through the method's extraction stages step by step on a "
             "worksheet. Every reagent, standard and consumable lot is picked from the inventory, and "
             "sample amounts and dilutions are recorded. The finished record is the worksheet's Extraction"
             " Log, which is handed to the pipeline with the run. The stage that takes the test portion is"
             " the Sample Processing Log. An extraction keeps the stages and method revision it started "
             "with, so a later change to the method's stages never moves its records. A stage that creates"
             " a solution records a new in-house Prepared Standard lot. Its parents are the stage's "
             "reagents, and its expiry is the tightest of theirs. A stage that captures the standard "
             "pedigree records which prepared-standard lots were spiked. That's the link Data Review's "
             "traceability check reads.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles"), ("Extraction Guide", "@@pfas-extraction-guide")],
     "who": "bench",
     "effects": [
         ("Stages from the plan the extraction started with, else the method profile", P + "stage_plan.py", "def stages_for(session, profile)"),
         ("The sample processing stage", P + "sample_table.py", "def processing_stage(stages)"),
         ("Checks a stage asks to be ticked", P + "extraction_review.py", "def unconfirmed(stage_def, ticked)"),
     ]},
    {"id": "temperature-study", "term": "Temperature correction study",
     "text": "Take four paired readings over two days, with the probe next to the NIST-traceable reference"
             " thermometer, every quarter and at installation. The correction is the reference average "
             "minus the probe average. It's applied to the probe's readings until the next study, "
             "including the receipt temperatures on the chain of custody. The reference thermometer itself"
             " is certified externally.",
     "where": [("Temperature Log", "@@pfas-temperature-log"), ("Equipment", "@@pfas-equipment")],
     "who": "bench",
     "effects": [
         ("Frozen onto the chain of custody at receipt", P + "receipt_temperature.py", "freeze(unit, correction, as_of)"),
         ("Quarterly study set on the type", P + "equipment_types.py", "NIST reference by a study every quarter"),
     ]},
    {"id": "config-history", "term": "Configuration history",
     "text": "Every save of laboratory configuration is listed here, with who made it, when, and each "
             "value before and after. A revert puts one change back through its own page, and the revert "
             "is recorded too. A revert is refused if a later change touched the same settings.",
     "where": [("Configuration History", "@@pfas-config-history")],
     "who": "config",
     "effects": [
         ("Recorded on every tracked save", P + "config_history.py", "def track("),
     ]},
    {"id": "traceability", "term": "Reagent and standard traceability",
     "text": "Every result traces back to the prepared standards used, through the calibration and "
             "extraction logs. Each prepared standard traces to the reagent lots it was made from, and "
             "each reagent to its certificate. When a lot is named in a logbook but missing from the "
             "inventory, it fails Data Review's traceability gate.",
     "where": [("Reagent inventory", "@@pfas-reagents"), ("Prepared standards", "@@pfas-prep-standards")],
     "who": "bench",
     "effects": [
         ("Prepared standard parent lots", P + "browser/prepared_standards.py", "prepstd.parent_reagents"),
     ]},
    # ── Pages and grids ───────────────────────────────────────────────────
    {"id": "navigation", "term": "Finding and pinning pages",
     "text": "The dark rail down the left edge has Home and one button for each section of the "
             "laboratory's work. A section's button shows its pages in the panel beside the rail, "
             "as a tree: a row with a small arrow holds the pages beneath it, and the row of the "
             "page you are on is marked. Home shows the Dashboard and the pages you pinned. To "
             "pin a page, open its row's menu and choose Pin; the same menu opens a page in a new tab. "
             "With a mouse, the menu button at the end of the row opens it; from the keyboard, "
             "select the row and press Shift+F10 or the menu key. "
             "You can pin 20 pages. The menu button in the top bar folds the panel away on a "
             "wide screen; on a smaller screen the panel stays folded and a tap on the rail "
             "opens it over the page. On a phone the rail is a bar along the bottom and a tap "
             "opens the section as a sheet. The search box at the top finds every page in the "
             "panel by its name; press / to go to it. You see only the pages your role may open.",
     "where": [("Home", "@@pfas-home")],
     "who": "system",
     "effects": [
         ("The rail and the tree are drawn from one list of pages", P + "page_groups.py", "def nav_model("),
         ("The row menu opens from the keyboard", P + "browser/static/pfas-components.js", "e.shiftKey && e.key === \"F10\""),
         ("The panel folds by the width of the screen", P + "browser/static/pfas-sidebar.js", "nav.mode = function"),
         ("At most 20 pins", P + "browser/sidebar_pins.py", "MAX_PINS = 20"),
     ]},
    {"id": "column-chips", "term": "Column chips and wide grids",
     "text": "A grid wider than its frame scrolls sideways inside its own box: its first "
             "column stays pinned and a chip at the top right counts the columns out of "
             "view (\"3 more \u2192\"); a click on the chip shows the next ones. While a "
             "table's own scrollbar is below the window, a scrollbar pinned to the bottom "
             "of the window scrolls it, and the wheel over that bar scrolls sideways. On a "
             "computer, press the mouse wheel over a table and move the pointer: the table "
             "scrolls that way, faster the further it moves; a click or Esc stops it. "
             "Shift with the wheel also scrolls sideways. The chips above "
             "the grid name the columns shown: remove one with its \u00d7, and the last chip "
             "adds back the hidden ones. On a computer a column widens by dragging the edge "
             "of its heading; this browser remembers the widths for each grid. Nothing "
             "about the columns is saved with the method.",
     "where": [("Method Profiles", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("The chips above a grid", P + "profile_grids.py", "def _tools(sheet)"),
         ("Widths remembered in this browser", P + "browser/static/pfas-components.js",
          "function initColResize(table, key"),
         ("The count of columns out of view", P + "browser/static/pfas-components.js",
          "function initScrollCue(wrap)"),
     ]},
    {"id": "folded-groups", "term": "Folded groups",
     "text": "In a grid whose rows inherit from a group, a group whose members all hold "
             "the group's value folds to one row stating the value and a count (\"20 "
             "analytes \u00b7 all 40 \u2013 130\"). A group with a difference names it on "
             "the row and opens to show its members: a value set on the member in full "
             "weight with the teal edge, the others muted. The grid opens with every "
             "group folded, and this browser remembers which you opened, per method and "
             "QC type shown. A folded member still saves with the tab.",
     "where": [("QC criteria tab", "@@pfas-method-profiles")],
     "who": "config",
     "effects": [
         ("The folded row says what its members hold", P + "profile_grids.py",
          "def group_summary(members, columns, group=None)"),
         ("The open groups, kept per method and tab", P + "browser/static/method_profile_edit.js",
          "\"pfas.mp.grp.\""),
     ]},
    {"id": "help-panel", "term": "The Help panel",
     "text": "Each section header ends in one Help button. It opens that section's entry "
             "in a panel beside the page, which stays open while you work; the entry ends "
             "with buttons to the entries related to it, which open in the same panel, and "
             "Open in Help shows it on its tab of this page. Nothing on a page takes the "
             "focus when it loads, so the first key you press acts where you choose.",
     "where": [("Method Profiles", "@@pfas-method-profiles"), ("Run Builder", "@@pfas-run-builder")],
     "who": "bench",
     "effects": [
         ("A Help button opens its entry beside the page", P + "browser/static/pfas-components.js",
          "function openHelp(btn)"),
         ("The panel, drawn once by the page frame", P + "browser/templates/pfas_macros.pt",
          "<aside class=\"pfas-help-panel\""),
         ("The button every section's header ends in", P + "help_dictionary.py", "def help_button(entry_id)"),
     ]},
    {"id": "system-tour", "term": "The system tour",
     "text": "The tour walks a visitor through the client's side of the lab's work in eleven steps. "
             "It starts with the project and its field plan, then covers bottle kits, the phone in "
             "the field, a sample that wasn't planned, the chain of custody and receipt. It ends "
             "with the client portal, the release checks, the certificate and the client's own EDD "
             "codes. Each step is a picture of a real page of this site with numbered boxes over "
             "what the client fills in or reads, and one sentence for each box. The Left and Right "
             "keys move between steps. A step whose picture hasn't been taken yet says so. Where "
             "your role may open the page itself, the step offers Open the real page. The pictures "
             "are taken by the lab's capture script, which can't save anything on the site. The "
             "tour is for laboratory staff and the read-only inspector, never for clients. Taking "
             "it doesn't change anything.",
     "where": [("System tour", "@@pfas-tour")],
     "who": "bench",
     "effects": [
         ("Who is shown the tour", P + "client_tour.py", "def visible_to(roles)"),
         ("A picture is drawn only when it matches its step", P + "client_tour.py", "def capture(key, folder=None, steps=None)"),
         ("Only a known step's picture is read from the disk", P + "client_tour.py", "def image_path(key, folder=None, steps=None)"),
         ("Open the real page only where you may open it", P + "client_tour.py", "def shown(step, index, total, cap, base, may_open)"),
     ]},
    # ── Review: the warnings ──────────────────────────────────────────────
    {"id": "warnings-strip", "term": "The warnings strip",
     "text": "Data Review's warnings are one strip under the title: the count of items "
             "that block release, in coral, and the count of notes, muted. It is open on "
             "the Overview and folded on the other tabs. Opened, it is a table with a "
             "Severity column, blocks first, and a Fix button on each row that opens the "
             "page where the fix is made. Blocks means the item holds the QC gate or the "
             "release; the QC Summary verdict and the Blanks verdict read the same gate, "
             "so the strip, the card and the tab never disagree. A worksheet with no "
             "imported run shows one blocks row saying so.",
     "where": [("Data Review", "@@pfas-data-review")],
     "who": "bench",
     "effects": [
         ("The rows and their severity", P + "browser/data_review.py", "def warnings(self)"),
         ("One reading of the QC gate", P + "browser/data_review.py", "def _qc_gate(self, summary)"),
         ("A worksheet with no run", P + "browser/data_review.py", "No run imported yet."),
     ]},
    # ── Reporting: the J and D qualifiers ─────────────────────────────────
    {"id": "qualifier-j", "term": "Estimated value (J)",
     "text": "A result at or above the MDL and below the RL prints its value with the qualifier J. That "
             "means it was detected, and the value is an estimate. A result below the MDL prints as a "
             "non-detect with U. Without an MDL, no J is possible, and the MDL cell prints \u2014. The MDL"
             " of a diluted result is scaled by the dilution, as its RL is. Certificate format sets the "
             "rule per method and matrix, either J or \"< RL\" as before, and QC Qualifiers holds its "
             "wording. A certificate prints the way its reporting-template revision was issued. A revision"
             " issued before J existed prints \"< RL\" until a new one is issued. Data Review's Final Data"
             " shows J beside a number in the band. It never shows a J beside a result with no number, "
             "because a quantifier below its S/N limit is only an estimate where there's a number.",
     "where": [("Run & reporting tab", "@@pfas-method-profiles"), ("QC Qualifiers", "@@pfas-qc-qualifiers")],
     "who": "config",
     "effects": [
         ("Printed between the MDL and the RL", P + "coa_format.py", "J_CODE = \"J\""),
         ("The rule on Certificate format", P + "report_format.py", "\"Between MDL and RL\""),
         ("Older revisions keep their rule", P + "report_format.py", "LEGACY_DEFAULTS = {"),
     ]},
    {"id": "above-range", "term": "Above the calibration range (E)",
     "text": "A result above the highest calibrator on the curve, for every fit, is never "
             "reported extrapolated. A dilution reports it, with D. With no dilution it reaches "
             "SENAITE as ALoQ and holds release: Data Review lists it under Final Data until a "
             "dilution is run or the reviewer records, from its row's menu, the reason to report "
             "it with E. The certificate then prints it as above the top of the range on the "
             "sample basis, with E in the QC Qualifiers wording; the reading stays in Data "
             "Review. The EDD issues E through the state's qualifier map.",
     "where": [("Data Review", "@@pfas-data-review"), ("Reporting Template", "@@pfas-report-template")],
     "who": "system",
     "effects": [
         ("Printed above the top of the range", P + "coa_format.py", "E_CODE = \"E\""),
         ("The hold and the reviewer's reason", P + "above_range.py", "def reason_record("),
         ("Issued through the state's map", P + "edd_builder.py", "ABOVE_RANGE_CODE = \"E\""),
     ]},
    {"id": "no-number", "term": "The instrument gave no number",
     "text": "An instrument-processed export may write BLoQ instead of a concentration. A number "
             "the file carries is used: beside the word in the concentration cell, or in the "
             "concentration column with the word in Quantitation Status. Where the cell holds "
             "the word alone, the result is never reported not detected silently: it holds "
             "release, and Data Review lists it under Final Data until the reviewer records, "
             "from its row's menu, the reason to report it. It then prints as before, \"< RL\" "
             "with U, and the reason stays on the worksheet's record. A raw run's BLoQ is the "
             "LIMS's own reading and holds nothing.",
     "where": [("Data Review", "@@pfas-data-review")],
     "who": "system",
     "effects": [
         ("A result the instrument gave no number for", W + "pipeline.py", "def instrument_gave_no_number("),
         ("The hold and the reviewer's reason", P + "no_number.py", "def reason_record("),
     ]},
    {"id": "qualifier-d", "term": "Diluted (D)",
     "text": "A result from a diluted analysis, with a dilution above 1:1, carries D. Its row keeps its "
             "own date of analysis with a footnote mark. The footnote under the table gives the dilution "
             "and the date and time, for example \"Re-analysed at a 1:5 dilution on 2026-10-07 09:12\". "
             "Its RL and MDL are the method's, times the dilution. A re-injection with no dilution keeps "
             "its own date of analysis and doesn't carry D. A revision issued before D existed prints "
             "none. The EDD carries the dilution in its dilution factor, not as D. A D that the lab's own "
             "QC qualifiers give still reaches it.",
     "where": [("Data Review", "@@pfas-data-review"), ("Reporting Template", "@@pfas-report-template")],
     "who": "system",
     "effects": [
         ("Given to a diluted result", P + "coa_format.py", "D_CODE = \"D\""),
         ("The footnote under the table", P + "coa_document.py", "def dilution_notes(rows)"),
         ("Left out of the EDD", P + "edd_builder.py", "DILUTION_CODE = \"D\""),
     ]},
]

WHO = {
    "config": "Lab manager or site administrator",
    "site_admin": "Site administrator",
    "bench": "Bench chemists and reviewers, in their own work",
    "system": "Nobody directly: derived by the system",
}


for _e in ENTRIES:                       # the tab an entry is on is kept in one place
    _e["group"] = TAB_OF.get(_e["id"], u"")


def entry(entry_id):
    for e in ENTRIES:
        if e["id"] == entry_id:
            return e
    return None


def term_of(entry_id):
    """The entry's term, as a Help button names it; an unknown id is itself."""
    e = entry(entry_id)
    return e["term"] if e else entry_id


def related(entry_id):
    """[(id, term)] of the entries RELATED names for this one."""
    return [(r, term_of(r)) for r in RELATED.get(entry_id, ())]


def help_button(entry_id):
    """The Help control for one entry, as the page macro "help" draws it:
    a button that opens the entry in the panel beside the page."""
    return (u'<button type="button" class="btn-help" data-help-entry="{0}" aria-label="Help: {1}" '
            u'aria-haspopup="dialog">?</button>').format(escape(entry_id), escape(term_of(entry_id)))


def escape(text):
    """Text made safe in markup and in an attribute value, either quote."""
    return _escape(u"%s" % text)


def grouped():
    """[(group, [entries])] in GROUPS order, each tab in its listed order."""
    by_id = dict((e["id"], e) for e in ENTRIES)
    return [(g, [by_id[i] for i in _TAB[g] if i in by_id]) for g in GROUPS]

