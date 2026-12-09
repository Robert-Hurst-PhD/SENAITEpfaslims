# -*- coding: utf-8 -*-
"""Role-aware workspace launcher."""
from __future__ import absolute_import, print_function, unicode_literals

import logging

from AccessControl import getSecurityManager
from bika.lims.interfaces import IFrontPageAdapter
from Products.CMFCore.utils import getToolByName
from Products.Five.browser import BrowserView
from senaite.pfas.browser.view_helpers import ViewHelpers
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.pfas.browser.formutil import flatten_form
from senaite.pfas.browser.queue_list import QueueList
from zope.interface import implementer

logger = logging.getLogger("senaite.pfas.browser.workspace_home")


def _portal(context):
    return getToolByName(context, 'portal_url').getPortalObject()


# Role -> landing, in precedence order: the ONE place that decides where a
# role lands. The launcher redirects with it, so a role always lands on
# its own workspace. The Bench Chemist is the LabClerk role. `group` is the
# navigation section (page_groups.SECTIONS) the panel shows on a page that
# is in none of the person's sections.
LANDINGS = (
    (("LabManager", "Manager"), u"QC Management", "@@pfas-qc-management", "qc"),
    (("Analyst", "Verifier"),   u"Data Review",   "@@pfas-data-review-home", "qc"),
    (("LabClerk",),             u"Bench",         "@@pfas-bench", "bench"),
    (("Client",),               u"Client Tracker", "@@pfas-track", ""),
)
# anyone else (no lab role): the public tracker, never a staff board
DEFAULT_LANDING = (u"Client Tracker", "@@pfas-track", "")


def _my_notices(context):
    """The signed-in person's open notices (notices.py), newest first."""
    from AccessControl import getSecurityManager
    from senaite.pfas import notices as nt
    try:
        mine = nt.open_for(nt.load(_portal(context)), getSecurityManager().getUser().getId())
    except Exception as exc:                                # noqa: BLE001
        logger.warning("notices: %s", exc)
        return []
    base = _portal(context).absolute_url()
    return [dict(n, title=nt.KINDS.get(n.get("kind"), u""),
                 url=u"%s/@@pfas-data-review?batch_id=%s" % (base, n.get("ws_id")))
            for n in sorted(mine, key=lambda n: n.get("raised_at") or u"", reverse=True)]


def landing_for(roles):
    """{'label', 'view', 'group'} of the landing for a set of roles."""
    roles = set(roles or ())
    for wanted, label, view, group in LANDINGS:
        if roles.intersection(wanted):
            return {"label": label, "view": view, "group": group}
    label, view, group = DEFAULT_LANDING
    return {"label": label, "view": view, "group": group}


def front_page_for(roles, staff_roles, field_flags=None):
    """Where core's front page sends a signed-in user ("" = core decides).

    Core sends a client contact to their client's sample list (its
    client landing page) whenever they open the site root -- the logo, a
    bookmark, a link to the portal. A signed-in user without a lab role goes
    to their landing (the tracker) instead; staff keep core's dashboard. A
    client contact marked field staff (`field_flags`, the contact's field
    roles) lands on the phone page."""
    roles = set(roles or ())
    if "Authenticated" not in roles or roles.intersection(staff_roles):
        return ""
    if (field_flags or {}).get("field_staff"):
        from senaite.pfas import field_people
        return "/" + field_people.landing(field_flags)
    return "/" + landing_for(roles)["view"]


def guest_landing(roles, guest):
    """Where a shared guest account starts: the guest's Home, three figures
    and two buttons, when it holds a staff role (the inspector's) and not a
    client's. None for every other account, which keeps its role's landing:
    a guest client, or a guest left with neither role, the tracker."""
    from senaite.pfas.browser.perms import STAFF_ROLES
    roles = set(roles or ())
    return u"@@pfas-guest-home" if guest and roles & STAFF_ROLES and "Client" not in roles else None


def client_landing(roles, field_flags):
    """The landing view of a user with no lab role: a field staff contact's
    phone page, else the role's landing."""
    from senaite.pfas import field_people
    return field_people.landing(field_flags) or landing_for(roles)["view"]


def _field_flags():
    """The signed-in user's client contact's field roles ({} for anyone
    without a client contact). Never raises."""
    try:
        from bika.lims import api
        from senaite.pfas import field_contract
        contact = api.get_user_contact(api.get_current_user(), ["Contact"])
        return field_contract.read_roles(contact) if contact is not None else {}
    except Exception:                                       # noqa: BLE001
        return {}


@implementer(IFrontPageAdapter)
class PFASFrontPage(object):
    """Core's front-page hook (bika.lims.interfaces.IFrontPageAdapter):
    asked for a URL before core applies its own landing rules."""

    def __init__(self, context):
        self.context = context

    def get_front_page_url(self):
        from senaite.pfas.browser.perms import STAFF_ROLES
        try:
            portal = _portal(self.context)
            user = getSecurityManager().getUser()
            roles = list(user.getRolesInContext(portal))
        except Exception:                                   # noqa: BLE001
            return ""
        # a shared guest account opening the site root goes to its Home too
        from senaite.pfas.browser.perms import is_guest_account
        home = guest_landing(roles, is_guest_account())
        if home:
            return "/" + home
        return front_page_for(roles, STAFF_ROLES, _field_flags())

class PFASWorkspaceHomeView(BrowserView):
    """Role-aware launcher — redirects to the user's default workspace."""

    def __call__(self):
        flatten_form(self.request)
        portal = _portal(self.context)
        base = portal.absolute_url()

        user = getSecurityManager().getUser()
        try:
            roles = list(user.getRolesInContext(portal))
        except Exception:
            roles = list(user.getRoles())

        from senaite.pfas.browser.perms import STAFF_ROLES
        view = landing_for(roles)['view']
        if not set(roles).intersection(STAFF_ROLES):
            view = client_landing(roles, _field_flags())
        from senaite.pfas.browser.perms import is_guest_account
        view = guest_landing(roles, is_guest_account()) or view
        target = '{0}/{1}'.format(base, view)

        return self.request.response.redirect(target)


class PFASQCManagementView(ViewHelpers, BrowserView):
    """QC Management workspace landing page — tile grid for the Manager/QAO role."""

    template = ViewPageTemplateFile("templates/pfas_qc_management.pt")

    def __call__(self):
        flatten_form(self.request)
        return self.template()

    def attention(self):
        """What needs a manager's action (attention.items): the downstream
        effects of configuration, gathered here. A source that cannot be read
        is reported, never silently dropped."""
        from senaite.pfas import attention
        facts = {}
        portal = _portal(self.context)
        try:
            from senaite.pfas import report_templates as rt
            from senaite.pfas.browser.report_template import draft_snapshot
            facts["template"] = rt.status(rt.records(portal), rt.fingerprint(draft_snapshot(portal)))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("attention: reporting template: %s", exc)
        held = {}
        try:
            from bika.lims import api
            from senaite.pfas.browser.coa_sections import qc_standards_state
            from senaite.pfas.coa_qc_standards import BLOCKS_PUBLISHING
            # verified only: a published sample can no longer be held, and
            # re-checking every one made the Manager's landing slower with
            # each certificate issued
            for b in api.search({"portal_type": "AnalysisRequest",
                                 "review_state": "verified"}, "senaite_catalog_sample"):
                sample = api.get_object(b)
                try:
                    state = qc_standards_state(sample)
                except ValueError:
                    state = "method"
                except Exception:                           # noqa: BLE001
                    state = "error"
                if state in BLOCKS_PUBLISHING or state in ("method", "error"):
                    held.setdefault(state, []).append(api.get_id(sample))
                try:
                    from senaite.pfas.browser.guards import receipt_hold
                    if receipt_hold(sample):
                        held.setdefault("resample", []).append(api.get_id(sample))
                except Exception:                           # noqa: BLE001
                    logger.warning("attention: receipt hold of %s", api.get_id(sample), exc_info=True)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("attention: held samples: %s", exc)
            held["error"] = [u"(the sample list could not be read)"]
        facts["held"] = held
        try:
            from senaite.pfas.edd_store import get_edd_profiles
            from senaite.pfas.edd_store import profile_qualifier_dict as get_profile_qualifier_dict
            from senaite.pfas.coa_format import D_CODE
            from senaite.pfas.qc_qualification import FAILURE_TYPES
            # D never reaches an EDD (its dilution factor says it)
            codes = [u"N.D."] + sorted(set(c for _k, _l, _d, c in FAILURE_TYPES if c and c != D_CODE))
            missing = {}
            for pid, prof in sorted(get_edd_profiles(portal).items()):
                mapped = get_profile_qualifier_dict(prof)
                gap = [c for c in codes if not mapped.get(c)]
                if gap:
                    missing[prof.get("name") or prof.get("title") or pid] = gap
            facts["edd_missing"] = missing
        except Exception as exc:                            # noqa: BLE001
            logger.warning("attention: EDD profiles: %s", exc)
        try:
            from senaite.pfas import regulatory_limits
            facts["unverified"] = len([l for l in regulatory_limits.get_store(portal).get("limits") or []
                                       if not l.get("verified") and regulatory_limits.is_active(l)])
        except Exception as exc:                            # noqa: BLE001
            logger.warning("attention: regulatory limits: %s", exc)
        try:
            from senaite.pfas import method_revisions as mr
            from senaite.pfas.method_profile_store import list_method_ids, raw_profile
            from senaite.pfas.qc.rules import method_toggles
            changed = []
            for mid in sorted(list_method_ids(portal)):
                recs = mr.records(portal, mid)
                prof = raw_profile(portal, mid) or {}
                if recs and mr.status(recs, mr.fingerprints(prof, method_toggles(prof, mid)))["unissued"]:
                    changed.append(prof.get("display_name") or mid)
            facts["methods_changed"] = changed
        except Exception as exc:                            # noqa: BLE001
            logger.warning("attention: method revisions: %s", exc)
        try:
            from senaite.pfas import settings_adapters
            from senaite.pfas import settings_registry as reg
            settings_adapters.declare_all(portal)
            facts["unconfigured"] = [(r.get("label") or r.get("key"),
                                      (u"@@%s" % r["owner_view"].lstrip("@")) if r.get("owner_view") else u"")
                                     for r in reg.unconfigured(portal)]
        except Exception as exc:                            # noqa: BLE001
            logger.warning("attention: unconfigured settings: %s", exc)
        base = portal.absolute_url()
        out = attention.items(facts)
        for it in out:
            it["actions"] = [{"label": l, "url": "%s/%s" % (base, p)} for l, p in it["actions"]]
        return out

    def sections(self):
        base = _portal(self.context).absolute_url()
        return [
            {
                "url":   u"{0}/@@pfas-method-profiles".format(base),
                "icon":  u"ico-method-profiles",
                "title": u"Method Profiles",
                "desc":  u"QC rules, recovery tiers, analyte factors per method",
            },
            {
                "url":   u"{0}/@@pfas-control-chart".format(base),
                "icon":  u"ico-control-charts",
                "title": u"Control Charts",
                "desc":  u"QC control charts across all methods",
            },
            {
                "url":   u"{0}/@@pfas-calibrations".format(base),
                "icon":  u"ico-calibrations",
                "title": u"Calibration Archive",
                "desc":  u"Every run's curves, each approved in Data Review",
            },
            {
                "url":   u"{0}/@@pfas-data-review".format(base),
                "icon":  u"ico-data-review",
                "title": u"Data Review",
                "desc":  u"Worksheets awaiting analyst sign-off or manager verification",
            },
            {
                "url":   u"{0}/@@pfas-deviations".format(base),
                "icon":  u"ico-deviation",
                "title": u"CARs",
                "desc":  u"Deviations, root cause and corrective actions",
            },
            {
                "url":   u"{0}/@@pfas-facility-qc".format(base),
                "icon":  u"ico-daily-checklist",
                "title": u"Equipment & daily checks",
                "desc":  u"Temperatures, balances, pipettes, water and eye wash, and what is due",
            },
            {
                "url":   u"{0}/@@pfas-sop".format(base),
                "icon":  u"ico-regulatory",
                "title": u"Controlled Documents",
                "desc":  u"QAM, SOPs, job aids and supplemental documents, with their revisions and sign-off",
            },
        ]


class PFASBenchHomeView(QueueList, ViewHelpers, BrowserView):
    """Bench landing: what needs attention, the extraction queue one page at
    a time (what is not finished first), then the Bench tiles."""

    template = ViewPageTemplateFile("templates/pfas_bench.pt")
    QUEUE_VIEW = u"@@pfas-bench"

    def __call__(self):
        flatten_form(self.request)
        return self.template()

    def read_only(self):
        """The Bench drawn view-only (the inspector reading it): its queue
        offers no Start extraction or Add samples."""
        from senaite.pfas.browser.perms import reads_only
        return reads_only(self.context)

    def notices(self):
        return _my_notices(self.context)

    def run_requests(self):
        """Open dilution / re-injection requests from review, on the open
        extraction batches: the bench is told here."""
        from bika.lims import api
        from senaite.pfas import extraction_batch, retired
        out = []
        try:
            for brain in api.search({"portal_type": "Worksheet", "review_state": "open"},
                                    "senaite_catalog_worksheet"):
                ws = api.get_object(brain)
                if retired.is_retired(ws):
                    continue
                for r in extraction_batch.load_requests(ws):
                    if r.get("status") == u"open":
                        out.append(dict(r, worksheet=ws.getId(),
                                        url=u"%s/@@pfas-extraction-batch" % ws.absolute_url()))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("bench run requests: %s", exc)
        return out

    def alerts(self):
        """Reagents and prepared standards that are expired, expiring within
        30 days, quarantined or low on stock."""
        from senaite.pfas import lab_time
        from senaite.pfas.bench_queue import inventory_alerts
        from senaite.pfas.browser.bench_inventory import inventory_items
        items = inventory_items(_portal(self.context))
        return inventory_alerts(items, lab_time.today())

    def awaiting_homogenisation(self):
        """Received samples with a method requested and no record (H-P3)."""
        from bika.lims import api
        from senaite.pfas import homogenisation as hg
        n = 0
        try:
            for brain in api.search({"portal_type": "AnalysisRequest",
                                     "review_state": "sample_received"},
                                    "senaite_catalog_sample"):
                s = api.get_object(brain)
                if hg.awaiting(hg.sample_request(s), hg.load_records(s)):
                    n += 1
        except Exception as exc:                            # noqa: BLE001
            logger.warning("homogenisation count: %s", exc)
        return n

    def ready_to_build(self):
        """Extraction batches finalized with no run built yet."""
        try:
            from senaite.pfas.browser.run_builder import ready_batches
            return len(ready_batches(_portal(self.context), self.request))
        except Exception as exc:                            # noqa: BLE001
            logger.warning("ready to build: %s", exc)
            return 0

    def balances_today(self):
        """[{name, serial, verified}] for each registered balance: was it
        verified today? None when no balance is registered."""
        from senaite.pfas import lab_time
        try:
            from senaite.pfas import facility_qc as fq
            # balance_analytical / balance_prep (facility_qc.UNIT_TYPES): an
            # equality test against "balance" never matched a registered unit
            units = [u for u in fq.list_units()
                     if (u.get("unit_type") or "").startswith("balance")]
        except Exception as exc:                            # noqa: BLE001
            logger.warning("bench balances: %s", exc)
            return None
        if not units:
            return None
        today = lab_time.today().isoformat()
        return [{"name": u.get("name"), "serial": u.get("serial_number"),
                 "verified": fq.balance_verified_on(u["id"], today)[0]}
                for u in units]

    def sections(self):
        base = _portal(self.context).absolute_url()
        return [
            {
                "url":   u"{0}/@@pfas-reagents".format(base),
                "icon":  u"ico-reagents",
                "title": u"Reagent Inventory",
                "desc":  u"Create reagent lots, track CoA, expiry, and storage location",
            },
            {
                "url":   u"{0}/@@pfas-prep-standards".format(base),
                "icon":  u"ico-prep-standards",
                "title": u"Prepared Standards",
                "desc":  u"Prepared standards with parent-reagent traceability",
            },
            {
                "url":   u"{0}/@@pfas-homogenisation".format(base),
                "icon":  u"ico-homogenise",
                "title": u"Homogenisation",
                "desc":  u"{0} sample(s) awaiting homogenisation".format(self.awaiting_homogenisation()),
            },
            {
                "url":   u"{0}/@@pfas-run-builder".format(base),
                "icon":  u"ico-sequence",
                "title": u"Run Builder",
                "desc":  u"{0} worksheet(s) ready to build".format(self.ready_to_build()),
            },
            {
                "url":   u"{0}/@@pfas-batch-records".format(base),
                "icon":  u"ico-batch-record",
                "title": u"Batch records",
                "desc":  u"Each worksheet\u2019s record from receipt to release",
            },
            {
                "url":   u"{0}/@@pfas-sop".format(base),
                "icon":  u"ico-regulatory",
                "title": u"Controlled Documents",
                "desc":  u"QAM, SOPs, job aids and supplemental documents, with their revisions and sign-off",
            },
            {
                "url":   u"{0}/@@pfas-deviations".format(base),
                "icon":  u"ico-deviation",
                "title": u"CARs",
                "desc":  u"Deviations, root cause and corrective actions",
            },
        ]


def waiting_for_review(rows, store):
    """The queue's rows waiting for review: submitted for review, or open
    with the run's QC results on record (`store`, the QC store, None when it
    cannot be read: then only the submitted ones)."""
    out = []
    for r in rows or []:
        if r.get("under_review"):
            out.append(r)
            continue
        try:
            if store is not None and store.has_qc_results(r.get("id")):
                out.append(r)
        except Exception as exc:                            # noqa: BLE001
            logger.warning("review landing: %s: %s", r.get("id"), exc)
    return out


class PFASDataReviewHomeView(ViewHelpers, BrowserView):
    """Data Review workspace landing page — tile grid for the Analyst/Verifier role."""

    template = ViewPageTemplateFile("templates/pfas_data_review_home.pt")

    def __call__(self):
        flatten_form(self.request)
        return self.template()

    def notices(self):
        return _my_notices(self.context)

    def waiting(self):
        """The worksheets waiting for review, from Data Review's own queue
        (recent_worksheets): one submitted for review, or one still open
        whose run is imported (its QC results on record). None when the
        queue cannot be read."""
        try:
            from senaite.pfas.browser.data_review import PFASDataReviewView
            review = PFASDataReviewView(self.context, self.request)
            rows = review.recent_worksheets()
            store = review._store() if review.db_available else None
        except Exception as exc:                            # noqa: BLE001
            logger.warning("review landing: %s", exc)
            return None
        return waiting_for_review(rows, store)

    def queue_url(self):
        return u"{0}/@@pfas-data-review".format(_portal(self.context).absolute_url())

    def sections(self):
        base = _portal(self.context).absolute_url()
        return [
            {
                "url":   u"{0}/@@pfas-deviations".format(base),
                "icon":  u"ico-deviation",
                "title": u"CARs",
                "desc":  u"Deviations, root cause and corrective actions",
            },
            {
                "url":   u"{0}/@@pfas-control-chart".format(base),
                "icon":  u"ico-control-charts",
                "title": u"Control Charts",
                "desc":  u"QC control charts across all methods",
            },
            {
                "url":   u"{0}/@@pfas-calibrations".format(base),
                "icon":  u"ico-calibrations",
                "title": u"Calibration Archive",
                "desc":  u"Every run's curves, each approved in Data Review",
            },
        ]
