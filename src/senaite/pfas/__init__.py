# -*- coding: utf-8 -*-
"""senaite.pfas -- PFAS LIMS extension for SENAITE."""
import logging
from zope.i18nmessageid import MessageFactory

PRODUCT_NAME = "senaite.pfas"
PROFILE_ID = "profile-senaite.pfas:default"
logger = logging.getLogger(PRODUCT_NAME)
messageFactory = MessageFactory(PRODUCT_NAME)


def initialize(context):
    logger.info("*** Initializing senaite.pfas ***")
    from senaite.pfas import log_filters
    log_filters.install()
    # one WeasyPrint layout at a time: two at once can kill the process; and
    # the publisher's stylesheets per request. A failure in either leaves
    # that one as it was, is logged by name, and the add-on still loads
    try:
        from senaite.pfas import render_lock
        logger.info("WeasyPrint serialised: %s", ", ".join(render_lock.install()) or "nothing found")
    except Exception:
        logger.error("could not serialise WeasyPrint layout", exc_info=True)
    try:
        from senaite.pfas import render_lock
        logger.info("publisher stylesheets per thread: %s",
                    "yes" if render_lock.install_thread_css() else "no")
    except Exception:
        logger.error("could not make the publisher's stylesheets per thread", exc_info=True)
    # a failure here leaves SENAITE's dates in UTC; the add-on still loads
    try:
        from senaite.pfas import core_dates
        core_dates.install()
    except Exception:
        logger.error("could not show SENAITE's dates in the laboratory's time zone",
                     exc_info=True)
