# -*- coding: utf-8 -*-
"""
The EDD export's pages. Python 2.7.

    @@pfas-edd-config          the profiles and their settings (?profile=<id>)
    @@pfas-edd-client-config   Client reporting: the client's report tier, its
                               EDD on/off, its profile and the fields that
                               profile asks for
    @@pfas-edd-export          the EDD file of a batch (or ?preview=1: its checks)
    @@pfas-edd-batches         batch EDD dashboard; ?batch_id= the per-sample
                               sample-type code editor

Every setting belongs to a profile: the settings page edits the selected
profile, and its forms (labels, hints, value lists) are the profile's
format's own (edd_profiles). Manager, LabManager, Owner.
"""
from __future__ import absolute_import, print_function, unicode_literals

import json
import logging
import re

from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from senaite.pfas.browser.view_helpers import ViewHelpers
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile

from senaite.pfas import edd_profiles
from senaite.pfas import lab_time
from senaite.pfas import edd_store as store
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.perms import refuse

logger = logging.getLogger("senaite.pfas.browser.edd_config")


def _require_manager(context, request):
    # one gate, resolved at the portal
    from senaite.pfas.browser.perms import require_manager
    return require_manager(context, request)


def _portal(context):
    return context.portal_url.getPortalObject()


def _safe(key):
    return re.sub(r"[^A-Za-z0-9_]", "_", key)


def last_sent(last, times, at):
    """What Delivered EDDs says of a batch's last issued file: an e-mail
    ("Sent to <addresses>") or a download ("Downloaded by <user>"), when,
    and how many times the file was issued."""
    whom = store.delivered_to(last)
    one = (u"%s, %s" % (whom, at)) if last.get("kind") == store.DOWNLOAD else (u"Sent to %s, %s" % (whom, at))
    if last.get("interim"):
        one += u", interim"
    text = (u"Issued %d times, last: %s" % (times, one)) if times > 1 else one
    return {"to": whom, "at": at, "file": last.get("filename") or u"", "times": times, "text": text}


def _method_panels(portal, profile):
    """{method_id: its analyte panel} for the methods the profile exports."""
    from senaite.pfas.method_profile_store import get_profile
    out = {}
    for mid in store.exported_methods(profile):
        try:
            out[mid] = list(get_profile(portal, mid).get("master_analyte_set") or [])
        except Exception as exc:                            # noqa: BLE001
            logger.warning("EDD analytes: %s's panel not read: %s", mid, exc)
            out[mid] = []
    return out


def _methods(portal, codes):
    """The lab's methods (the method profiles), and any the profile codes."""
    out = []
    try:
        from senaite.pfas.method_profile_store import list_method_ids
        out = list(list_method_ids(portal))
    except Exception:                                        # noqa: BLE001
        out = []
    for mid in sorted(codes or {}):
        if mid not in out:
            out.append(mid)
    return out


# ── Profiles and their settings ──────────────────────────────────────────────

def copy_file(f, i):
    """A new file entry, named apart from the others."""
    out = dict(f)
    out["name"] = u"file_%d.csv" % (i + 1)
    out["columns"] = []
    return out


def weight_rows(profile):
    """[{matrix, code, basis}] for every matrix the profile maps: the basis
    the lab reports it on ("" until chosen)."""
    wb = profile.get("weight_basis_map") or {}
    return [{"matrix": m, "code": c, "basis": wb.get(m, u"")}
            for m, c in sorted((profile.get("matrix_map") or {}).items())]


def read_weight_basis(form, allowed):
    """{matrix: basis} from the posted wb_matrix / wb_basis pairs (in
    order), keeping only the format's codes; None when the form had none."""
    def _list(v):
        if v is None:
            return None
        return list(v) if isinstance(v, (list, tuple)) else [v]
    keys, vals = _list(form.get("wb_matrix")), _list(form.get("wb_basis"))
    if keys is None or vals is None or len(keys) != len(vals):
        return None
    return dict((k, v) for k, v in zip(keys, vals) if k and v in allowed)


class PFASEDDConfigView(ViewHelpers, BrowserView):
    """The selected profile's tabs: Defaults, Methods, Analytes, Qualifiers,
    QC types, Value lists, Test export, Profiles."""

    template = ViewPageTemplateFile("templates/edd_config.pt")

    def __call__(self):
        from senaite.pfas.browser.perms import refuse_reader_post
        # a reader (perms.reads_only) posts nothing, before any handler
        refused = refuse_reader_post(self.context, self.request)
        if refused is not None:
            return refused
        flatten_form(self.request)
        # a manager reads and writes; the read-only inspector reads by GET,
        # the page drawn view-only (read_only)
        if not self.may_open():
            return refuse(self.request, "Forbidden: Manager, LabManager, or Owner role required")
        if self.request.method == "POST":
            if self.read_only():
                return refuse(self.request, "Forbidden: Manager, LabManager, or Owner role required")
            return self._handle_post()
        return self.template()

    def may_open(self):
        """Who opens the page: a manager, and the read-only inspector by GET
        (perms.may_read_config). Help draws its link only when this holds."""
        from senaite.pfas.browser.perms import may_read_config
        return may_read_config(self.context, self.request)

    def read_only(self):
        """The page drawn view-only: no save, upload or import. A reader
        (perms.reads_only) holding a manager's role beside it too."""
        from senaite.pfas.browser.perms import reads_only
        return not _require_manager(self.context, self.request) or reads_only(self.context)

    # selection
    def profiles(self):
        return store.get_edd_profiles(_portal(self.context))

    def profile_id(self):
        pid = self.request.get("profile") or store.DEFAULT_PROFILE_ID
        return pid if pid in self.profiles() else store.DEFAULT_PROFILE_ID

    def profile(self):
        return self.profiles()[self.profile_id()]

    def fmt(self):
        return edd_profiles.format_of(self.profile())

    def active_tab(self):
        return self.request.get("tab", "defaults")

    def profile_options(self):
        return [{"id": k, "name": v.get("name", k)} for k, v in sorted(self.profiles().items())]

    def _list(self, name):
        return sorted((store.section(self.profile(), "value_lists") or {}).get(name) or [])

    def _field(self, spec, current):
        options = list(spec.get("options") or [])
        if spec.get("list"):
            options = self._list(spec["list"])
        if current and options and current not in options:
            options = [current] + options      # never hide what is stored
        return {"key": spec["key"], "name": _safe(spec["key"]), "label": spec.get("label", spec["key"]),
                "hint": spec.get("hint", u""), "value": current or u"", "options": options,
                "suffix": spec.get("suffix", u"")}

    # tabs
    def default_fields(self):
        values = dict(store.section(self.profile(), "defaults") or {})
        values["sdg_prefix"] = store.sdg_prefix(values)
        return [self._field(s, values.get(s["key"], u"")) for s in getattr(self.fmt(), "DEFAULT_FIELDS", [])]

    def example_batch_id(self):
        """A batch ID to show what an ID built from it looks like: the newest
        Batch's (a B number), since an EDD is built from a Batch, never from
        a worksheet."""
        try:
            from bika.lims import api
            from senaite.pfas.batch_ref import list_batches
            batches = list_batches(_portal(self.context))
            if batches:
                return api.safe_unicode(api.get_id(batches[0]))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("example batch id: %s", exc)
        return u"B-001"

    def method_rows(self):
        codes = store.section(self.profile(), "method_codes") or {}
        out = []
        for mid in _methods(_portal(self.context), codes):
            c = codes.get(mid) or {}
            out.append({"method_id": mid,
                        "fields": [dict(self._field(s, c.get(s["key"], u"")),
                                        name="%s__%s" % (_safe(mid), _safe(s["key"])))
                                   for s in getattr(self.fmt(), "METHOD_FIELDS", [])]})
        return out

    def analyte_labels(self):
        return getattr(self.fmt(), "ANALYTE_LABELS", {"code": u"Code", "name": u"Name"})

    def analyte_rows(self):
        prof = self.profile()
        # every analyte of the methods this profile exports, so a missing
        # name can be entered here
        cas = store.listed_analytes(prof, _method_panels(_portal(self.context), prof))
        naming = store.section(prof, "analyte_naming") or {}
        guidance = getattr(self.fmt(), "analyte_guidance", lambda k, c: u"")
        rows = []
        for kw in sorted(cas):
            entry = cas[kw]
            code = entry.get("cas_no") or u""
            blocking = not code or code.upper() == "PLACEHOLDER"
            rows.append({"keyword": kw, "safe": _safe(kw), "code": code,
                         "override": (naming.get(kw) or {}).get("code_override", u""),
                         "name": entry.get("parameter_name") or u"",
                         "note": entry.get("override_note") or u"",
                         "tic": bool((naming.get(kw) or {}).get("tic")),
                         "blocking": blocking, "guidance": guidance(kw, code)})
        return rows

    def blocking_count(self):
        return sum(1 for r in self.analyte_rows() if r["blocking"])

    def qualifier_rows(self):
        return store.section(self.profile(), "qualifier_map") or []

    def qc_type_rows(self):
        return store.section(self.profile(), "qc_type_map") or []

    def qualifier_codes(self):
        return self._list(getattr(self.fmt(), "QUALIFIER_LIST", ""))

    def qc_type_codes(self):
        return self._list(getattr(self.fmt(), "QC_TYPE_LIST", ""))

    def value_list_counts(self):
        lists = store.section(self.profile(), "value_lists") or {}
        return [{"name": k.replace("_", " "), "n": len(v)} for k, v in sorted(lists.items())
                if isinstance(v, list)]

    def value_list_refreshed(self):
        lists = store.section(self.profile(), "value_lists") or {}
        return lists.get("last_refresh") or u""

    def value_list_source(self):
        return getattr(self.fmt(), "VALUE_LIST_SOURCE", None)

    def profile_rows(self):
        out = []
        for k, v in sorted(self.profiles().items()):
            out.append({
                "id": k, "name": v.get("name", k), "base": v.get("base", ""),
                "state": v.get("state", ""),
                "n_columns": len(v.get("columns") or []),
                "columns_text": "\n".join(v.get("columns") or []),
                "matrix_map_json": json.dumps(v.get("matrix_map") or {}, indent=1, sort_keys=True),
                "aliases_json": json.dumps(v.get("aliases") or {}, indent=1, sort_keys=True),
                "weight_rows": weight_rows(v),
            })
        return out

    def weight_bases(self):
        return list(getattr(self.fmt(), "WEIGHT_BASES", ()))

    # ── a column-mapped profile: its format is its own data ─────────────────

    DEFAULT_TABS = (("defaults", u"Defaults"), ("methods", u"Methods"), ("analytes", u"Analytes"),
                    ("qualifiers", u"Qualifiers"), ("qc_types", u"QC types"), ("value_lists", u"Value lists"),
                    ("test", u"Test export"), ("profiles", u"Profiles"))

    def mapped(self):
        """True when the profile's format is its own data (the format's
        module names its own tabs)."""
        return bool(getattr(self.fmt(), "TABS", None))

    def tabs(self):
        # the test export runs the export, which is the manager's
        return [{"id": t, "label": l} for t, l in (getattr(self.fmt(), "TABS", None) or self.DEFAULT_TABS)
                if not (t == "test" and self.read_only())]

    def new_types(self):
        """The formats a new profile can be made of from nothing (a
        column-mapped one); every other profile is a clone."""
        return [{"id": fid, "name": getattr(mod, "NAME", fid)} for fid, mod in sorted(edd_profiles.FORMATS.items())
                if getattr(mod, "TABS", None)]

    def problems(self):
        if not self.mapped():
            return []
        from senaite.pfas import edd_delimited
        return edd_delimited.problems(self.profile())

    def _mapped_section(self, name):
        return store.section(self.profile(), name)

    @staticmethod
    def _choices(pairs):
        return [{"value": v, "label": l} for v, l in pairs]

    def grains(self):
        from senaite.pfas import edd_delimited
        return self._choices(edd_delimited.GRAINS)

    def delimiters(self):
        from senaite.pfas import edd_delimited
        return self._choices(edd_delimited.DELIMITERS)

    def headers(self):
        from senaite.pfas import edd_delimited
        return self._choices(edd_delimited.HEADERS)

    def newlines(self):
        from senaite.pfas import edd_delimited
        return self._choices(edd_delimited.NEWLINES)

    def name_tokens_json(self):
        """A file or package name's fill-in parts, for its chip editor."""
        import json
        from senaite.pfas import edd_delimited
        return json.dumps([list(t) for t in edd_delimited.NAME_TOKENS])

    def package(self):
        return self.profile().get("package") or u""

    def file_rows(self):
        out = []
        for i, f in enumerate(self._mapped_section("files") or []):
            out.append({"i": i, "name": f.get("name") or u"", "grain": f.get("grain") or u"",
                        "delimiter": u"tab" if f.get("delimiter") == u"\t" else (f.get("delimiter") or u","),
                        "header": f.get("header") or u"names", "header_prefix": f.get("header_prefix") or u"",
                        "newline": f.get("newline") or u"crlf", "n_columns": len(f.get("columns") or [])})
        return out

    def file_index(self):
        """The file whose columns the tab shows and saves; None when the
        request names no file the profile has (never another file)."""
        n = len(self._mapped_section("files") or [])
        raw = u"%s" % (self.request.get("file") if self.request.get("file") is not None else u"0")
        return int(raw) if raw.isdigit() and int(raw) < n else None

    def column_rows(self):
        files = self._mapped_section("files") or []
        if not files or self.file_index() is None:
            return []
        out = []
        for j, c in enumerate(files[self.file_index()].get("columns") or []):
            row = dict((k, (u"%s" % (c.get(k) if c.get(k) is not None else u""))) for k in (
                "heading", "source", "fallback", "constant", "map", "format", "when", "join", "list",
                "max_length"))
            row.update({"j": j, "order": j + 1, "required": bool(c.get("required"))})
            out.append(row)
        return out

    def source_options(self):
        from senaite.pfas import edd_delimited
        prof = self.profile()
        out = [{"value": u"", "label": u"(none)"}]
        out += self._choices(edd_delimited.SOURCES)
        out += [{"value": u"client." + f.get("key"), "label": u"Client: %s" % (f.get("label") or f.get("key"))}
                for f in (store.section(prof, "client_fields") or []) if f.get("key")]
        out += [{"value": u"profile." + n, "label": u"Lab value: %s" % n}
                for n in sorted(store.section(prof, "defaults") or {})]
        return out

    def map_names(self):
        return sorted(self._mapped_section("maps") or {})

    def list_names(self):
        return sorted(k for k, v in (self._mapped_section("lists") or {}).items() if isinstance(v, list))

    def map_blocks(self):
        from senaite.pfas.edd_forms import BLANK_ROWS
        out = []
        for k, (name, m) in enumerate(sorted((self._mapped_section("maps") or {}).items())):
            rows = [dict(r, n=n) for n, r in enumerate(m.get("rows") or [])]
            rows += [{"n": len(rows) + b, "ours": u"", "code": u"", "description": u""} for b in range(BLANK_ROWS)]
            out.append({"k": k, "name": name, "by": m.get("by") or u"", "list": m.get("list") or u"",
                        "rows": rows})
        return out

    def list_rows(self):
        return [{"n": n, "name": k, "count": len(v), "sample": u", ".join(v[:6])}
                for n, (k, v) in enumerate(sorted((self._mapped_section("lists") or {}).items()))
                if isinstance(v, list)]

    def named_rows(self):
        from senaite.pfas.edd_forms import BLANK_ROWS
        rows = [{"n": n, "name": k, "value": v} for n, (k, v) in enumerate(sorted(
            (self._mapped_section("defaults") or {}).items()))]
        return rows + [{"n": len(rows) + b, "name": u"", "value": u""} for b in range(BLANK_ROWS)]

    def client_field_rows(self):
        from senaite.pfas.edd_forms import BLANK_ROWS
        rows = [dict(f, n=n) for n, f in enumerate(self._mapped_section("client_fields") or [])]
        return rows + [{"n": len(rows) + b, "key": u"", "label": u"", "list": u""} for b in range(BLANK_ROWS)]

    def _post_mapped(self, portal, section, pid, prof, form):
        """Save one of a column-mapped profile's sections (None when the
        section is not one of them)."""
        from senaite.pfas import edd_delimited, edd_forms
        act = form.get("edd_action", "")
        if section == "files":
            files, package = edd_forms.read_files(form, prof)
            if act == "add_file":
                files.append(copy_file(edd_delimited.skeleton(u"")["files"][0], len(files)))
            prof["files"], prof["package"] = files, package
        elif section == "columns":
            i = self.file_index()
            files = prof.get("files") or []
            if not files:
                return self._back("files", error=u"Add a file first.")
            if i is None:
                return self._back("files", error=u"There's no such file, so nothing was saved.")
            cols = edd_forms.read_columns(form, prof, i)
            if act == "add_columns":
                cols = edd_forms.add_columns(cols, form.get("n_columns") or 1)
            files[i]["columns"] = cols
            prof["files"] = files
            store.save_edd_profile(portal, pid, prof)
            return self._back("columns", ok=u"Saved.", extra={"file": i})
        elif section == "maps":
            prof["maps"] = edd_forms.read_maps(form, prof)
        elif section == "lists":
            lists = dict(prof.get("lists") or {})
            for key in list(form.keys()):
                if key.startswith("l") and key.endswith("__remove") and form.get(key):
                    name = form.get(key[:-len("__remove")] + "__name")
                    lists.pop(name, None)
            name = (form.get("list_name") or u"").strip()
            if act == "import":
                upload = self.request.get("upload")
                if upload and hasattr(upload, "read") and getattr(upload, "filename", None):
                    sheet = (form.get("sheet") or u"").strip()
                    column = (form.get("column") or u"").strip()
                    values, error = edd_delimited.read_list(upload.read(), sheet, column)
                    if error:
                        return self._back("lists", error=error)
                    name = name or u"%s.%s" % (sheet, column)
                else:
                    values = edd_forms.parse_pasted(form.get("pasted") or u"")
                if not name or not values:
                    return self._back("lists", error=u"Name the list and give its values (a workbook sheet "
                                                     u"and column, or one code per line).")
                lists = edd_forms.new_list(lists, name, values)
            prof["lists"] = lists
        elif section == "named_defaults":
            prof["defaults"] = edd_forms.read_named(form)
        elif section == "client_fields":
            prof["client_fields"] = edd_forms.read_client_fields(form)
        else:
            return None
        store.save_edd_profile(portal, pid, prof)
        return self._back(section, ok=u"Saved.")

    # saving: every section is the selected profile's
    def _handle_post(self):
        form = self.request.form
        portal = _portal(self.context)
        section = form.get("section", "")
        pid = self.profile_id()
        prof = self.profile()

        if section == "profiles":
            act = form.get("edd_action", "")
            # the New profile dialog: start from an agency's lookup tables, a
            # copy of a profile, or empty
            start = form.get("start", "")
            if start == "copy":
                act = "clone"
            elif start in ("lookup", "empty"):
                act = "new"
            if act == "new":
                name = (form.get("new_name") or "").strip() or "New EDD profile"
                uploaded = self.request.get("upload") if start == "lookup" else None
                if start == "lookup" and not (uploaded and hasattr(uploaded, "read") and uploaded.filename):
                    return self._back("profiles", error=u"Choose the agency's lookup tables file.")
                new_id = store.new_edd_profile(portal, name, form.get("new_type") or "")
                if new_id is None:
                    return self._back("profiles", error=u"Choose the type of the new profile.")
                tab = "files"
                if uploaded is not None:
                    # created with the file's value lists, then opened for editing
                    store.refresh_value_lists(portal, new_id, uploaded.read())
                    tab = "value_lists"
                self.request.response.redirect("%s/@@pfas-edd-config?profile=%s&tab=%s"
                                               % (portal.absolute_url(), new_id, tab))
                return u""
            if act == "delete":
                target = form.get("profile_id", "")
                why = store.delete_edd_profile(portal, target)
                if why:
                    return self._back("profiles", error=why)
                self.request.response.redirect("%s/@@pfas-edd-config?tab=profiles&ok=%s" % (
                    portal.absolute_url(), "Deleted."))
                return u""
            if act == "clone":
                src = form.get("source_id") or store.DEFAULT_PROFILE_ID
                name = (form.get("new_name") or "").strip() or "New EDD profile"
                new_id = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")
                store.clone_edd_profile(portal, src, new_id, name)
                pid = new_id
            elif act == "save":
                target = form.get("profile_id", "")
                p = self.profiles().get(target)
                if p is not None:
                    p["name"] = form.get("name") or p.get("name") or target
                    p["state"] = (form.get("state") or p.get("state") or "").strip()
                    cols = [c.strip() for c in (form.get("columns") or "").splitlines() if c.strip()]
                    if cols:
                        p["columns"] = cols
                    wb = read_weight_basis(form, self.weight_bases())
                    if wb is not None:
                        p["weight_basis_map"] = wb
                    for field, key in (("matrix_map_json", "matrix_map"), ("aliases_json", "aliases")):
                        raw = form.get(field)
                        if raw and raw.strip():
                            try:
                                p[key] = json.loads(raw)
                            except (ValueError, TypeError):
                                pass          # bad JSON keeps the prior value
                    store.save_edd_profile(portal, target, p)
                    pid = target
            self.request.response.redirect("%s/@@pfas-edd-config?profile=%s&tab=profiles"
                                           % (portal.absolute_url(), pid))
            return u""

        if self.mapped():
            done = self._post_mapped(portal, section, pid, prof, form)
            if done is not None:
                return done

        if section == "defaults":
            values = store.section(prof, "defaults") or {}
            for s in getattr(self.fmt(), "DEFAULT_FIELDS", []):
                if _safe(s["key"]) in form:
                    values[s["key"]] = (form.get(_safe(s["key"])) or u"").strip()
            if _safe("sdg_prefix") in form:
                values.pop("sdg_format", None)     # the ID is the prefix + the batch ID
            store.save_profile_section(portal, pid, "defaults", values)
        elif section == "methods":
            codes = store.section(prof, "method_codes") or {}
            for mid in _methods(portal, codes):
                c = dict(codes.get(mid) or {}, method_id=mid)
                for s in getattr(self.fmt(), "METHOD_FIELDS", []):
                    name = "%s__%s" % (_safe(mid), _safe(s["key"]))
                    if name in form:
                        c[s["key"]] = (form.get(name) or u"").strip()
                codes[mid] = c
            store.save_profile_section(portal, pid, "method_codes", codes)
        elif section == "analytes":
            naming = store.section(prof, "analyte_naming") or {}
            for kw in store.listed_analytes(prof, _method_panels(portal, prof)):
                s = _safe(kw)
                if ("name_" + s) not in form:
                    continue
                entry = {"code_override": (form.get("code_" + s) or u"").strip(),
                         "parameter_name": (form.get("name_" + s) or u"").strip(),
                         "note": (form.get("note_" + s) or u"").strip()}
                if kw not in naming and not any(entry.values()) and not form.get("tic_" + s):
                    continue                 # listed for its method, still not named
                naming[kw] = entry
                if form.get("tic_" + s):
                    naming[kw]["tic"] = True
            store.save_profile_section(portal, pid, "analyte_naming", naming)
        elif section in ("qualifiers", "qc_types"):
            key = "qualifier_map" if section == "qualifiers" else "qc_type_map"
            try:
                ours = "our_qualifier" if key == "qualifier_map" else "our_qc_type"
                rows = [r for r in json.loads(form.get("rows_json") or "[]") if (r.get(ours) or u"").strip()]
            except ValueError:
                return self._back(section, error=u"The rows couldn't be read, so nothing was saved.")
            store.save_profile_section(portal, pid, key, rows)
        elif section == "value_lists":
            uploaded = self.request.get("upload")
            if not (uploaded and hasattr(uploaded, "read") and uploaded.filename):
                return self._back(section, error=u"Choose the file first.")
            result = store.refresh_value_lists(portal, pid, uploaded.read())
            if result.get("errors") and not result.get("updated"):
                return self._back(section, error=u"; ".join(result["errors"]))
            return self._back(section, ok=u"Refreshed: " + u", ".join(result.get("updated") or []))
        else:
            return self._back("defaults", error=u"Unknown section.")
        return self._back(section, ok=u"Saved.")

    def _back(self, tab, ok=u"", error=u"", extra=None):
        from six.moves.urllib.parse import urlencode
        q = {"profile": self.profile_id(), "tab": tab}
        q.update(extra or {})
        if ok:
            q["ok"] = ok.encode("utf-8")
        if error:
            q["error"] = error.encode("utf-8")
        self.request.response.redirect("%s/@@pfas-edd-config?%s" % (self.portal_url(), urlencode(q)))
        return u""

    def message(self):
        return {"ok": self.request.get("ok", u""), "error": self.request.get("error", u"")}


# ── A client's EDD settings ─────────────────────────────────────────────────

TIER_NOT_OFFERED = u"Choose a report tier from the list."


class PFASEDDClientConfigView(ViewHelpers, BrowserView):
    """Client reporting: the client's default report tier and how its
    certificates print, then its EDD on/off, profile and the fields that
    profile asks for, in one save."""

    template = ViewPageTemplateFile("templates/edd_client_config.pt")

    def may_open(self):
        """A manager's page (page_access asks it before a link is drawn)."""
        return bool(_require_manager(self.context, self.request))

    def __call__(self):
        flatten_form(self.request)
        if not self.may_open():
            return refuse(self.request, "Forbidden")
        if self.request.method == "POST":
            return self._handle_post()
        return self.template()

    def settings(self):
        return store.get_client_settings(self.context)

    def shown_profile_id(self):
        """The profile whose client fields the page shows: the one asked for
        (?fields_of=, so a client can give the fields of a profile chosen at
        export without changing its own), else the client's."""
        portal = _portal(self.context)
        asked = self.request.get("fields_of") or ""
        if asked and asked in store.get_edd_profiles(portal):
            return asked
        return store.get_edd_profile_for_client(portal, self.settings())[0]

    def profile(self):
        return store.get_edd_profiles(_portal(self.context))[self.shown_profile_id()]

    def profile_options(self):
        profs = store.get_edd_profiles(_portal(self.context))
        return [{"id": k, "name": v.get("name", k)} for k, v in sorted(profs.items())]

    def tier_choices(self):
        """[(id, label)] of the issued report tiers; the client's saved tier
        stays offered when the issued catalogue no longer has it, so a save
        never moves the client to another tier."""
        from senaite.pfas import report_tiers as rt
        from senaite.pfas.report_templates import issued_tiers
        catalogue, _rev = issued_tiers(_portal(self.context))
        out = [(t["id"], rt.label(catalogue, t["id"])) for t in catalogue]
        current = self.settings().get("report_tier") or u""
        if current and current not in [i for i, _l in out]:
            out.insert(0, (current, current))
        return out

    def client_fields(self):
        prof = self.profile()
        lists = store.section(prof, "value_lists") or {}
        values = self.settings().get("fields") or {}
        out = []
        for spec in store.section(prof, "client_fields") or []:
            current = values.get(spec["key"], u"") or u""
            options = sorted(lists.get(spec.get("list")) or []) if spec.get("list") else []
            if current and options and current not in options:
                options = [current] + options
            out.append({"key": spec["key"], "name": "field_" + _safe(spec["key"]),
                        "label": spec.get("label", spec["key"]), "hint": spec.get("hint", u""),
                        "value": current, "options": options})
        return out

    def _handle_post(self):
        form = self.request.form
        cfg = self.settings()
        # a tier is one the page offers; nothing chosen is T1
        tier_id = (form.get("report_tier") or u"").strip() or store.DEFAULT_CLIENT["report_tier"]
        if tier_id not in [i for i, _l in self.tier_choices()]:
            from Products.statusmessages.interfaces import IStatusMessage
            # the refusal is the page's own message, never text carried in the address
            IStatusMessage(self.request).add(TIER_NOT_OFFERED, type="error")
            self.request.response.redirect(self.context.absolute_url() + "/@@pfas-edd-client-config")
            return u""
        cfg["report_tier"] = tier_id
        # an unchecked switch is not submitted: off
        cfg["certificate_mono"] = bool(form.get("certificate_mono"))
        cfg["interim_certificates"] = bool(form.get("interim_certificates"))
        cfg["edd_enabled"] = bool(form.get("edd_enabled"))
        # an unchecked box is not submitted
        cfg["per_report_override_default"] = bool(form.get("per_report_override_default"))
        cfg["edd_profile"] = (form.get("edd_profile") or store.DEFAULT_PROFILE_ID).strip()
        fields = dict(cfg.get("fields") or {})
        for f in self.client_fields():
            if f["name"] in form:
                fields[f["key"]] = (form.get(f["name"]) or u"").strip()
        cfg["fields"] = fields
        store.save_client_settings(self.context, cfg)
        self.request.response.redirect(self.context.absolute_url() + "/@@pfas-edd-client-config?saved=1"
                                       + ("&fields_of=%s" % form.get("fields_of") if form.get("fields_of") else ""))
        return u""

    def saved(self):
        return bool(self.request.get("saved"))

    def status_messages(self):
        """The messages left for the page (why a save was refused), each
        shown once, whatever their type."""
        from Products.statusmessages.interfaces import IStatusMessage
        cls = {"error": "bench-bad", "warning": "bench-warn"}
        return [{"text": m.message, "cls": cls.get(m.type, "bench-ok")}
                for m in IStatusMessage(self.request).show()]


# ── EDD export ────────────────────────────────────────────────────────────────

def _batch_samples(batch_obj):
    """The samples of a batch, from the sample catalogue."""
    from bika.lims import api
    brains = api.search({"portal_type": "AnalysisRequest", "getBatchUID": api.get_uid(batch_obj)},
                        "senaite_catalog_sample")
    return [b.getObject() for b in brains]


def extraction_blocking(samples, refusal_of=None):
    """One blocking error of the validation report for each sample the
    extraction hold refuses (controlled_publications.extraction_hold_refusal);
    a sample whose hold cannot be read is blocked too."""
    from senaite.pfas.doc_fields import utext
    if refusal_of is None:
        from senaite.pfas.browser.controlled_publications import extraction_hold_refusal as refusal_of
    out = []
    for sample in samples or []:
        why = refusal_of(sample)
        if why:
            out.append({"row": 0, "field": "EXTRACTION", "type": "BLOCKING",
                        "message": u"%s: %s" % (utext(sample.getId()), utext(why))})
    return out


def batch_clients(batch_obj):
    """[(uid, title)] of the clients with a sample in the batch."""
    from senaite.pfas.edd_builder import batch_clients as clients_of
    return clients_of(_batch_samples(batch_obj), lambda s: s.getClientUID(),
                      lambda s: s.getClient().Title())


def _batch_client(batch_obj, uid):
    """The Client object with this uid when it has a sample in the batch."""
    for sample in _batch_samples(batch_obj):
        if sample.getClientUID() == uid:
            return sample.getClient()
    return None


class PFASEDDExportView(BrowserView):
    """
    GET @@pfas-edd-export?batch_id=B-001   the file (JSON report if blocked)
    GET ...&preview=1                      the checks only (JSON)
    """

    def __call__(self):
        flatten_form(self.request)
        if not _require_manager(self.context, self.request):
            return refuse(self.request, "Forbidden")
        batch_id = self.request.get("batch_id", "")
        preview = bool(self.request.get("preview"))
        if not batch_id:
            return json.dumps({"error": "batch_id is required"})
        portal = _portal(self.context)
        batch_obj = None
        try:
            from senaite.pfas.batch_ref import get_batch
            batch_obj = get_batch(portal, batch_id)
        except Exception as exc:                            # noqa: BLE001
            logger.error("Cannot look up batch %s: %s", batch_id, exc)
        if batch_obj is None:
            return json.dumps({"error": "Batch not found: " + batch_id})

        client_obj = None
        try:
            client_obj = batch_obj.getClient()
        except AttributeError:
            pass
        if client_obj is None:
            # a batch is not always client-linked: its first sample's client
            try:
                cat = getToolByName(portal, "senaite_catalog_sample")
                brains = cat(portal_type="AnalysisRequest", getBatchUID=batch_obj.UID())
                if brains:
                    client_obj = brains[0].getObject().getClient()
            except Exception:                                # noqa: BLE001
                client_obj = None

        # a batch of several clients' samples: the one chosen on the batch
        # EDD page; the file holds that client's samples only
        wanted = (self.request.get("client") or "").strip()
        if wanted:
            client_obj = _batch_client(batch_obj, wanted)
            if client_obj is None:
                return json.dumps({"error": "That client has no sample in batch " + batch_id})

        from senaite.pfas.edd_builder import EDDBuilder
        builder = EDDBuilder(portal)
        per_report = not bool(self.request.get("suppress"))
        # the profile chosen for this export (the batch EDD page offers it;
        # blank: the client's)
        chosen = (self.request.get("profile") or "").strip() or None
        csv_str, errors, filename = builder.generate_from_batch(
            batch_obj, client_obj=client_obj, per_report_override=per_report, profile_id=chosen)
        # a sample whose extraction record lacks a value the results need
        # is held here as it is at Issue
        errors = list(errors or []) + extraction_blocking(
            [s for s in _batch_samples(batch_obj)
             if client_obj is None or s.getClientUID() == client_obj.UID()])
        blocking = [e for e in errors if e.get("type") == "BLOCKING"]
        report_text = builder.format_validation_report(errors)

        if preview:
            rows = getattr(builder, "_last_rows", None)
            return json.dumps({
                "batch_id": batch_id, "filename": filename, "profile": builder._edd_profile_id,
                "row_count": rows if rows is not None else (csv_str.count("\r\n") - 1 if csv_str else 0),
                "blocking_count": len(blocking), "error_count": len(errors),
                "validation_report": report_text, "has_csv": bool(csv_str)})
        if blocking:
            self.request.response.setHeader("Content-Type", "application/json")
            return json.dumps({
                "error": "BLOCKING validation errors — cannot generate EDD",
                "blocking_errors": [e["message"] for e in blocking],
                "validation_report": report_text})
        # a batch whose current issue is an interim certificate gives an EDD
        # marked interim in its name; its columns are its format's
        interim = self._batch_interim(batch_obj)
        if interim and filename:
            from senaite.pfas.certificate_delivery import interim_filename
            filename = interim_filename(filename)
        if (filename or "").lower().endswith(".zip"):
            # a delivery of several files: one archive
            self.request.response.setHeader("Content-Type", "application/zip")
            self.request.response.setHeader(
                "Content-Disposition", "attachment; filename=\"{0}\"".format(filename))
            self._record_download(batch_obj, filename, csv_str, interim)
            return csv_str
        self.request.response.setHeader("Content-Type", "text/csv; charset=utf-8")
        filename = filename or (batch_id + "_EDD.csv")
        self.request.response.setHeader(
            "Content-Disposition", "attachment; filename=\"{0}\"".format(filename))
        data = csv_str.encode("utf-8") if isinstance(csv_str, unicode) else csv_str  # noqa: F821
        self._record_download(batch_obj, filename, data, interim)
        return data

    def _batch_interim(self, batch_obj):
        """True when a sample of the batch has an interim certificate as
        its current issue."""
        try:
            from bika.lims import api
            from senaite.pfas.browser.controlled_publications import current_is_interim
            brains = api.search({"portal_type": "AnalysisRequest", "getBatchUID": api.get_uid(batch_obj)},
                                "senaite_catalog_sample")
            return any(current_is_interim(api.get_object(b)) for b in brains)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("EDD export: interim not read for %s: %s", batch_obj.getId(), exc)
            return False

    def _record_download(self, batch_obj, filename, data, interim=False):
        """A file served is issued, as an e-mailed one is: the download is
        appended to the batch's EDD deliveries with who took it, when, the
        file's name and the checksum of the bytes served. The record is
        this request's only write, after the manager gate; one that cannot
        be written is logged and the file is still served."""
        from datetime import datetime
        from senaite.pfas.browser.edd_publish import record_delivery
        from senaite.pfas.browser.perms import disable_csrf
        try:
            from bika.lims import api
            by = api.get_current_user().getId()
            disable_csrf(self.request)
            record_delivery(batch_obj, store.delivery_entry(
                [], datetime.utcnow().replace(microsecond=0).isoformat(), filename, data,
                kind=store.DOWNLOAD, by=by, interim=interim))
        except Exception as exc:                            # noqa: BLE001
            logger.error("EDD download not recorded for %s: %s", batch_obj.getId(), exc)


# ── Batch EDD dashboard ───────────────────────────────────────────────────────

class PFASEDDBatchesView(ViewHelpers, BrowserView):
    """Recent batches with their EDD state and downloads. A sample's
    sample-type code is its matrix through the profile's matrix map; a wrong
    one is fixed on the CoC or in the map, not per batch."""

    template = ViewPageTemplateFile("templates/edd_batches.pt")

    def __call__(self):
        flatten_form(self.request)
        if not _require_manager(self.context, self.request):
            return refuse(self.request, "Forbidden")
        return self.template()

    def profile_options(self):
        """Every profile, for choosing the one an export uses (the batch's
        client's is preselected)."""
        profs = store.get_edd_profiles(_portal(self.context))
        return [{"id": k, "name": v.get("name", k)} for k, v in sorted(profs.items())]

    def show(self):
        v = (self.request.form.get("show") or u"").strip()
        return v if v in [k for k, _l in store.EDD_SHOW] else u""

    def q(self):
        return (self.request.form.get("q") or u"").strip()

    def url(self, show=None, page=None):
        from senaite.pfas.browser.list_paging import list_url
        return list_url(u"%s/@@pfas-edd-batches" % self.portal_url(),
                        [("show", self.show() if show is None else show), ("q", self.q()),
                         ("page", page if page and page > 1 else None)])

    def shows(self):
        return [{"label": l, "url": self.url(show=k), "on": k == self.show()} for k, l in store.EDD_SHOW]

    def _all_batches(self):
        """Every batch, newest first, with its EDD's state (its record and
        its client's switch): what the filter needs and no more."""
        from senaite.pfas.browser.edd_publish import get_batch_edd
        from bika.lims import api
        out = []
        # every batch, wherever it lives (a client's batch is in its folder)
        for batch_obj in sorted((b.getObject() for b in api.search({"portal_type": str("Batch")})),
                                key=lambda b: b.created(), reverse=True):
            try:
                client_obj = None
                try:
                    client_obj = batch_obj.getClient()
                except AttributeError:
                    pass
                cfg = store.get_client_settings(client_obj) if client_obj else {}
                stored = get_batch_edd(batch_obj)
                key, text = store.edd_state(stored, bool(cfg.get("edd_enabled")))
                out.append({"obj": batch_obj, "client": client_obj, "cfg": cfg, "stored": stored,
                            "batch_id": batch_obj.getId(), "edd_key": key, "edd_text": text,
                            "client_title": client_obj.Title() if client_obj else u""})
            except Exception as exc:                         # noqa: BLE001
                logger.warning("EDD batch dashboard: %s", exc)
        return out

    def paging(self):
        if not hasattr(self, "_pg"):
            from senaite.pfas.browser.list_paging import page_number, paging
            self._all = self._all_batches()
            self._kept = store.edd_filter(self._all, self.show(), self.q())
            self._pg = paging(len(self._kept), page_number(self.request.form),
                              lambda p: self.url(page=p))
        return self._pg

    def empty_text(self):
        self.paging()
        if not self._all:
            return u"No batch yet."
        if self.q():
            return u"No batch matches this search."
        return {u"": u"No EDD has been made yet. A batch's EDD is made when one of its samples is "
                     u"published, if its client takes EDDs.",
                u"none": u"Every batch has its EDD."}.get(self.show(), u"No batch yet.")

    def recent_batches(self):
        """The page of batches shown, each with its EDD's state and the
        step that state asks for."""
        if hasattr(self, "_rows"):
            return self._rows
        portal = _portal(self.context)
        base = self.portal_url()
        pg = self.paging()
        rows = []
        for r in self._kept[pg["start"]:pg["end"]]:
            batch_obj, client_obj, cfg, stored = r["obj"], r["client"], r["cfg"], r["stored"]
            bid = r["batch_id"]
            try:
                clients = batch_clients(batch_obj)
            except Exception as exc:                         # noqa: BLE001
                logger.warning("EDD batch dashboard: clients of %s: %s", bid, exc)
                clients = []
            # the last report e-mail that attached it: to whom and when
            last = store.last_delivery(stored)
            rows.append({
                "batch_id": bid, "title": batch_obj.Title() or bid,
                "edd_profile": store.get_edd_profile_for_client(portal, cfg)[0],
                "created": lab_time.show(batch_obj.created(), "utc", "%Y-%m-%d"),
                "client_title": r["client_title"],
                "clients": clients if len(clients) > 1 else [],
                "client_url": (u"%s/@@pfas-edd-client-config" % client_obj.absolute_url()) if client_obj else u"",
                "edd_enabled": bool(cfg.get("edd_enabled")),
                "edd_key": r["edd_key"], "edd_text": r["edd_text"],
                "has_edd": stored is not None,
                "edd_generated": lab_time.show((stored or {}).get("generated", ""), "utc", "%Y-%m-%d"),
                "last_sent": last_sent(last, len((stored or {}).get(store.DELIVERIES) or []),
                                       lab_time.show(last.get("sent_at") or u"", "utc")) if last else None,
                "download_url": "{0}/@@pfas-edd-export?batch_id={1}".format(base, bid),
                "preview_url": "{0}/@@pfas-edd-export?batch_id={1}&preview=1".format(base, bid),
            })
        self._rows = rows
        return rows
