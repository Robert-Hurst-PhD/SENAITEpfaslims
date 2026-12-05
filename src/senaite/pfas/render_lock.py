# -*- coding: utf-8 -*-
"""One WeasyPrint layout or drawing at a time in this process.

WeasyPrint lays text out through Pango and HarfBuzz, which are not safe to
use from two threads at once: two documents laid out together in two Zope
threads can kill the whole process (a segmentation fault, every user's
request lost). Every caller in the process reaches WeasyPrint through the
methods listed in METHODS: senaite.impress's publisher (previews, Save,
the PDF download), SENAITE's own createPdf, and the add-on's direct calls.
At start-up each is replaced on its class by a wrapper that holds one
process-wide re-entrant lock for the call, so every caller is serialised at
the one place they share, without changing a byte of what they produce.

senaite.impress keeps ONE publisher for the process (a utility) and each
request resets and fills its list of stylesheets (`css`) before laying
out: two requests at once took each other's list, so a preview could be
laid out with another request's stylesheets, or with none. That list is
made the requesting thread's own (install_thread_css): a Zope request runs
in one thread from start to end, so each request lays out with the
stylesheets it set. A thread that sets none reads the list set last, as
before.

The publisher's own write_pdf, write_png and write_png_pages are held for
the whole call, so the Pango layouts and font maps of the document it made
are released under the lock when it returns. Those of them that sit in a
reference cycle are freed later by the cyclic garbage collector, in
whichever thread runs it, outside the lock.

A call made while another thread holds the lock waits for it; a call made
inside a wrapped call (HTML.write_pdf lays out through HTML.render) takes
the lock again in its own thread. The lock is released when a call raises.
A method that is missing, or a WeasyPrint that cannot be imported, is
skipped with a warning; a method already wrapped is left as it is.
Python 2.7 (and 3).
"""
from __future__ import absolute_import, unicode_literals

import functools
import importlib
import logging
import threading

logger = logging.getLogger("senaite.pfas")

LOCK = threading.RLock()

# (module, class, method): every public entry point that lays out or draws
# a WeasyPrint document
METHODS = (
    ("weasyprint", "HTML", "render"),
    ("weasyprint", "HTML", "write_pdf"),
    ("weasyprint", "HTML", "write_image_surface"),
    ("weasyprint", "HTML", "write_png"),
    ("weasyprint.document", "Document", "write_pdf"),
    ("weasyprint.document", "Document", "write_image_surface"),
    ("weasyprint.document", "Document", "write_png"),
    # senaite.impress's publisher lays out and draws in one call: held for
    # the whole of it, the document it made is freed under the lock too
    ("senaite.impress.publisher", "Publisher", "write_pdf"),
    ("senaite.impress.publisher", "Publisher", "write_png"),
    ("senaite.impress.publisher", "Publisher", "write_png_pages"),
)

# the attribute a wrapper carries: the function it wraps
MARK = "_pfas_render_lock_original"


def serialised(func):
    """`func` run while holding the process-wide render lock."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with LOCK:
            return func(*args, **kwargs)
    setattr(wrapper, MARK, func)
    return wrapper


def _defined(cls, name):
    """The plain function `name` defined on `cls` itself, or None."""
    func = cls.__dict__.get(name)
    return func if callable(func) else None


def install(import_module=importlib.import_module):
    """Wrap every METHODS entry on its class; idempotent. Returns the names
    ("module.Class.method") now wrapped."""
    names = []
    for mod_name, cls_name, meth in METHODS:
        name = "%s.%s.%s" % (mod_name, cls_name, meth)
        try:
            cls = getattr(import_module(mod_name), cls_name)
        except (ImportError, AttributeError) as exc:
            logger.warning("render lock: %s not wrapped (%s)", name, exc)
            continue
        func = _defined(cls, meth)
        if func is None:
            logger.warning("render lock: %s not wrapped (not defined on the class)", name)
            continue
        if getattr(func, MARK, None) is None:
            setattr(cls, meth, serialised(func))
        names.append(name)
    return names


# senaite.impress's one shared publisher and its per-request stylesheet list
PUBLISHER = ("senaite.impress.publisher", "Publisher", "css")


class ThreadCSS(object):
    """A data descriptor: on each publisher, a thread that has set the list
    reads and sets its own. A thread that has set none reads the list set
    last by any thread, or else the one the instance held before the
    install, as every thread did before: a caller that only appends (core's
    sample rejection report) lays out with what it laid out with before."""

    def __init__(self, name="css"):
        self._name = name
        self._local = threading.local()
        self._last = {}

    def _lists(self):
        lists = getattr(self._local, "lists", None)
        if lists is None:
            lists = self._local.lists = {}
        return lists

    def __get__(self, obj, cls=None):
        if obj is None:
            return self
        key = id(obj)
        own = self._lists().get(key)
        if own is not None:
            return own
        last = self._last.get(key)
        if last is not None:
            return last
        return obj.__dict__.setdefault(self._name, [])

    def __set__(self, obj, value):
        self._lists()[id(obj)] = value
        self._last[id(obj)] = value


def install_thread_css(import_module=importlib.import_module):
    """Make the publisher's stylesheet list each thread's own; idempotent.
    True when it is (now or already), False when the publisher is missing."""
    mod_name, cls_name, attr = PUBLISHER
    try:
        cls = getattr(import_module(mod_name), cls_name)
    except (ImportError, AttributeError) as exc:
        logger.warning("render lock: %s.%s.%s not made per thread (%s)", mod_name, cls_name, attr, exc)
        return False
    if not isinstance(cls.__dict__.get(attr), ThreadCSS):
        setattr(cls, attr, ThreadCSS(attr))
    return True
