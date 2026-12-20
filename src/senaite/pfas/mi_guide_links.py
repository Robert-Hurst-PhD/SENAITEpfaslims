# -*- coding: utf-8 -*-
"""The Integration Guide as a chart: the steps of senaite.pfas.mi_guide for
one method and analyte, each limit a link that opens the method profile
editor where that limit is set.

    target(setting, analyte=None)
        {"pane", "sec", "row", "name", "where"} for a dotted profile setting
        of a guide step, or None for a setting no editor place is known for
    href(portal_url, method_id, tgt)
        the editor's URL for that place: ?method_id=..&go_sec=..&go_row=..
        &go_name=..#pane (an empty value is left out)
    link(portal_url, method_id, text, setting, analyte=None)
        {"text", "href", "label"} or None
    chart(profile, method_id, method_label, asked_analyte, reasons,
          default_change_pct, portal_url)
        {"method", "method_label", "analyte", "analyte_note", "start",
         "phases", "steps"}: each step and option with its "link"
    json_href(portal_url, method_id)
        where the chart is answered as JSON
    guide_url(portal_url, method_id, profile)
        json_href where the chart can be answered (a method, and its
        profile), else "": the Integration Review card offers the guide
        only then

Every place named here is read from the editor's own maps (RULE_CRITERIA
and RULE_LIBRARY for the rules, site_search for the tabs,
profile_cards.REPORTING_KEYS for Integration); none is a copy of them.
"""
from __future__ import absolute_import, unicode_literals

import string

import six

from senaite.pfas import mi_guide

# the editor's section titles the links name (method_profile_edit.pt)
SECTION_LABEL = {"rules": u"Rules", "intg": u"Integration"}
# the Rules section sits on the QC criteria tab
RULES_PANE = "pane-qc"
EDITOR = u"@@pfas-method-profile-edit"
WHERE = u"the method profile"
# the bytes a URL value carries as they are (RFC 3986 unreserved)
_UNRESERVED = frozenset(string.ascii_letters + string.digits + "-._~")


def _q(value):
    """`value` percent-encoded as UTF-8: every byte outside the unreserved
    set (ASCII letters, digits, "-._~") as %XX. Python 2's urllib.quote is
    not used: it caches its `safe` argument per process, and a unicode one
    cached by any earlier caller breaks it on UTF-8 bytes."""
    data = six.ensure_text(value).encode("utf-8")
    return u"".join(chr(b) if chr(b) in _UNRESERVED else u"%{0:02X}".format(b) for b in bytearray(data))


def _where(*parts):
    return u", ".join((WHERE,) + tuple(p for p in parts if p))


def _rule_target(group, field):
    from senaite.pfas import profile_grids
    from senaite.pfas.qc import rules
    from senaite.pfas.site_search import PANE_LABEL
    key = next((k for k, (g, fields) in sorted(profile_grids.RULE_CRITERIA.items())
                if g == group and field in fields), None)
    if key is None:
        return None
    rule = next((r for r in rules.RULE_LIBRARY if r["key"] == key), None)
    if rule is None:
        return None
    # one editor card holds the rules that share its editor: the link names
    # them all, in the library's order
    editor = rule.get("editor")
    names = [r["label"] for r in rules.RULE_LIBRARY
             if r["key"] == key or (editor and r.get("editor") == editor)]
    return {"pane": RULES_PANE, "sec": "rules", "row": key, "name": rule["label"],
            "where": _where(PANE_LABEL[RULES_PANE], SECTION_LABEL["rules"], u", ".join(names))}


def target(setting, analyte=None):
    """Where the method profile editor sets `setting` (a dotted profile path
    as a guide step names it), or None."""
    from senaite.pfas import profile_cards
    from senaite.pfas.site_search import PANE_LABEL, pane_for
    if setting == "integration.min_manual_change_pct":
        pane = pane_for("intg")
        return {"pane": pane, "sec": "intg", "row": profile_cards.REPORTING_KEYS["intg"],
                "name": SECTION_LABEL["intg"],
                "where": _where(PANE_LABEL[pane], SECTION_LABEL["intg"])}
    if setting == "isomers":
        pane = pane_for("iso")
        return {"pane": pane, "sec": "", "row": analyte or "", "name": analyte or "",
                "where": _where(PANE_LABEL[pane], analyte or "")}
    group, _dot, field = (setting or "").partition(".")
    if group and field:
        return _rule_target(group, field)
    return None


def href(portal_url, method_id, tgt):
    url = u"{0}/{1}?method_id={2}".format(portal_url, EDITOR, _q(method_id))
    for param, key in (("go_sec", "sec"), ("go_row", "row"), ("go_name", "name")):
        if tgt.get(key):
            url += u"&{0}={1}".format(param, _q(tgt[key]))
    return url + u"#" + tgt["pane"]


def link(portal_url, method_id, text, setting, analyte=None):
    tgt = target(setting, analyte)
    if tgt is None:
        return None
    return {"text": text, "href": href(portal_url, method_id, tgt),
            "label": u"{0}: opens {1} in a new tab".format(text, tgt["where"])}


def json_href(portal_url, method_id):
    return u"{0}/@@pfas-mi-guide?format=json&method={1}".format(portal_url, _q(method_id))


def guide_url(portal_url, method_id, profile):
    """The chart's JSON address for a batch running `method_id` under
    `profile`; "" without a method, or for a method the profile store does
    not know (an empty profile), which the chart would refuse."""
    if not method_id or not profile:
        return u""
    return json_href(portal_url, method_id)


def chart(profile, method_id, method_label, asked_analyte, reasons, default_change_pct, portal_url):
    """The guide for `asked_analyte` under `profile`. An analyte the method's
    analyte set does not hold is not guessed at: the guide shows the steps
    for any analyte (asked as None, so the isomer problem stays offered) and
    says why."""
    held = list((profile or {}).get("master_analyte_set") or [])
    analyte = asked_analyte if asked_analyte and asked_analyte in held else None
    steps = mi_guide.steps(profile, analyte, reasons, default_change_pct)

    def linked(item):
        item["link"] = (link(portal_url, method_id, item.get("limit") or item.get("check"),
                             item["setting"], analyte) if item.get("setting") else None)

    for step in steps:
        linked(step)
        for option in step["options"]:
            linked(option)
    note = u""
    if asked_analyte and analyte is None:
        note = (u"{0} is not in this method's analyte set, so the guide shows the steps "
                u"for any analyte.".format(asked_analyte))
    return {"method": method_id, "method_label": method_label, "analyte": analyte or u"",
            "analyte_note": note, "start": steps[0]["id"],
            "phases": [[pid, label] for pid, label in mi_guide.PHASES], "steps": steps}
