# -*- coding: utf-8 -*-
"""The client tour (@@pfas-tour): eleven steps of the client's journey, each
a page of the site photographed with numbered boxes over what the client
fills in or reads.

The steps are data, data/client_tour_steps.json, in generic words: no lab,
client, state or institution is named there. A step's page is a path under
the site; {demo:<key>} in it is filled at capture time from the tour's demo
register (REGISTER_KEYS), never in the step file.

    load_steps()             the steps, in order
    validate_steps(steps)    [problems], empty when the steps are valid
    placeholders(pattern)    the register keys a page pattern names
    fill(pattern, register)  (path, []) or (None, [the keys missing])
    signature(step)          what a capture of the step was taken from
    capture(key)             the step's picture and boxes, or None
    image_path(key)          the step's picture on disk, or None
    real_page(step, capture) the page "Open the real page" opens, or None
    shown(...)               what the player draws of one step
    image_answer(resp, key)  @@pfas-tour-image's answer: the picture or a 404
    visible_to(roles)        whether a person is shown the tour

The pictures live in the site's data folder (capture_dir(), PFAS_TOUR_DIR,
by default /data/qc/tour), never in the repository: each step's
<key>.png and <key>.json, written by tools/tour/capture.py. A picture is
drawn only when its JSON is whole and was taken from the step as it now
stands (signature); otherwise the step says its picture isn't available yet.

Pure: Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import hashlib
import io
import json
import os
import re

STEPS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "client_tour_steps.json")

ACCOUNTS = ("client", "field", "staff")
VIEWPORTS = ("desktop", "phone")
BOXES_MIN, BOXES_MAX = 1, 6
ALSO_MAX = 2
HEIGHT_MIN, HEIGHT_MAX = 600, 4000

# what the tour's demo register holds (tools/demo/tour_data.py writes it)
REGISTER_KEYS = ("project", "client", "client_path", "field_plan", "sample_point", "kit", "coc_draft",
                 "coc_received", "worksheet", "certificate", "edd_profile", "field_login")

_KEY = re.compile(r"^[a-z][a-z0-9-]*$")
_PLACEHOLDER = re.compile(r"\{demo:([a-z_]+)\}")
# the first step of a page: a view of the site (@@name) or a folder or object
_FIRST = re.compile(r"^(@@[a-z][a-z0-9-]*|[A-Za-z0-9][A-Za-z0-9_.-]*)(/|\?|$)")
_STEP_KEYS = frozenset(("key", "title", "lead", "account", "viewport", "page", "height", "click", "type",
                        "boxes", "also", "real_page", "blocked", "show", "below"))
# a view the capture is known to see called by a request other than GET
# (the phone page's queue): still aborted, but named so the run may pass
_BLOCKED = re.compile(r"^@@[a-z][a-z0-9-]*$")
_FRAME_KEYS = frozenset(("page", "height", "click", "type", "boxes", "show", "below"))
BELOW_MAX = 200


def load_steps(path=None):
    """The steps of the tour, in order, as the step file holds them."""
    with io.open(path or STEPS_PATH, encoding="utf-8") as fh:
        return json.load(fh)["steps"]


def placeholders(pattern):
    return _PLACEHOLDER.findall(pattern or "")


def fill(pattern, register):
    """(the path with every {demo:key} filled, []) or (None, [the keys the
    register lacks]). A filled value never brings a scheme, a host or a
    step up the tree: such a value counts as missing."""
    missing = []

    def one(m):
        value = (register or {}).get(m.group(1))
        if not value or not isinstance(value, ("".__class__, type(u""))) or "://" in value \
                or ".." in value or value.startswith("/") or "{" in value:
            missing.append(m.group(1))
            return ""
        return value
    out = _PLACEHOLDER.sub(one, pattern or "")
    return (None, missing) if missing else (out, [])


def _page_problems(where, pattern):
    out = []
    if not isinstance(pattern, ("".__class__, type(u""))) or not pattern.strip():
        return ["%s has no page." % where]
    for key in placeholders(pattern):
        if key not in REGISTER_KEYS:
            out.append("In %s, {demo:%s} is not a register key." % (where, key))
    # a placeholder stands for a site path: judge the pattern as it would read
    first = _PLACEHOLDER.sub("x", pattern)
    if "://" in first or first.startswith("/") or "\\" in first or ".." in first or " " in first \
            or not _FIRST.match(first):
        out.append("The page of %s must be a path under the site that starts with @@ or a folder." % where)
    return out


def _text_problems(where, text):
    if not isinstance(text, ("".__class__, type(u""))) or not text.strip():
        return ["The text of %s is empty." % where]
    if "<" in text or ">" in text or "(" in text:
        return ["The text of %s must be plain words with no markup or bracketed aside." % where]
    return []


def _frame_problems(where, frame, keys):
    out = []
    for k in sorted(set(frame) - keys):
        out.append("%s has an unknown key %s." % (where, k))
    out += _page_problems(where, frame.get("page"))
    height = frame.get("height")
    if height is not None and (not isinstance(height, int) or not HEIGHT_MIN <= height <= HEIGHT_MAX):
        out.append("The height of %s must be a whole number from %d to %d." % (where, HEIGHT_MIN, HEIGHT_MAX))
    show = frame.get("show")
    if show is not None and (not isinstance(show, _TEXT) or not show.strip()):
        out.append("The show of %s must name a selector." % where)
    below = frame.get("below")
    if below is not None and (not isinstance(below, int) or not 0 <= below <= BELOW_MAX):
        out.append("The below of %s must be a whole number from 0 to %d." % (where, BELOW_MAX))
    for sel in frame.get("click") or []:
        if not isinstance(sel, ("".__class__, type(u""))) or not sel.strip():
            out.append("Each click of %s must name a selector." % where)
    for t in frame.get("type") or []:
        if not isinstance(t, dict) or not t.get("selector") or t.get("value") is None:
            out.append("Each typed value of %s must name a selector and a value." % where)
    for i, b in enumerate(frame.get("boxes") or []):
        if not isinstance(b, dict) or not (b.get("selector") or "").strip():
            out.append("Box %d of %s names no selector." % (i + 1, where))
            continue
        out += _text_problems("box %d of %s" % (i + 1, where), b.get("text"))
    return out


def validate_steps(steps):
    """What is wrong with the steps, one sentence each; [] when they are
    valid. Each step has a slug key of its own, a title, a lead of one or two
    sentences, an account and a viewport the capture knows, a page under the
    site and from one to six boxes over all its pages."""
    out = []
    if not isinstance(steps, list) or not steps:
        return ["The tour has no steps."]
    seen = set()
    for n, s in enumerate(steps):
        if not isinstance(s, dict):
            out.append("Step %d is not a record." % (n + 1))
            continue
        key = s.get("key") or ""
        where = "step %s" % (key or n + 1)
        if not _KEY.match(key):
            out.append("The key of %s must be a lowercase slug." % where)
        if key in seen:
            out.append("The key of %s is used twice." % where)
        seen.add(key)
        out += _text_problems(where + " title", s.get("title"))
        out += _text_problems(where + " lead", s.get("lead"))
        lead = s.get("lead") or ""
        if len(re.findall(r"[.!?](\s|$)", lead)) not in (1, 2):
            out.append("The lead of %s must be one or two sentences." % where)
        if s.get("account") not in ACCOUNTS:
            out.append("The account of %s must be one of %s." % (where, ", ".join(ACCOUNTS)))
        if s.get("viewport") not in VIEWPORTS:
            out.append("The viewport of %s must be one of %s." % (where, ", ".join(VIEWPORTS)))
        out += _frame_problems(where, s, _STEP_KEYS)
        also = s.get("also") or []
        if not isinstance(also, list) or len(also) > ALSO_MAX:
            out.append("%s may have at most %d more pages." % (where, ALSO_MAX))
            also = []
        boxes = len(s.get("boxes") or [])
        for i, frame in enumerate(also):
            if not isinstance(frame, dict):
                out.append("Page %d of %s is not a record." % (i + 2, where))
                continue
            out += _frame_problems("page %d of %s" % (i + 2, where), frame, _FRAME_KEYS)
            boxes += len(frame.get("boxes") or [])
        if not BOXES_MIN <= boxes <= BOXES_MAX:
            out.append("%s has %d boxes, but a step has from %d to %d." % (where, boxes, BOXES_MIN, BOXES_MAX))
        for view in s.get("blocked") or []:
            if not isinstance(view, _TEXT) or not _BLOCKED.match(view):
                out.append("Each blocked entry of %s must be a view name that starts with @@." % where)
        if s.get("real_page") is not None:
            out += _page_problems(where + " real page", s.get("real_page"))
    return out


# ── who sees the tour ───────────────────────────────────────────────────

# the lab's staff and the read-only inspector (and so the shared guest
# reviewer); a client is not shown the tour
TOUR_ROLES = frozenset(("Manager", "LabManager", "Analyst", "Verifier", "LabClerk", "RegulatoryInspector"))


def visible_to(roles):
    """True when a person holding these roles is shown the tour."""
    return bool(set(roles or ()) & TOUR_ROLES)


# ── the captures ────────────────────────────────────────────────────────

DEFAULT_DIR = "/data/qc/tour"
# text under Python 2 and 3 (unicode_literals makes "" unicode under 2)
_TEXT = ("".__class__, type(u""))


def capture_dir():
    return os.environ.get("PFAS_TOUR_DIR") or DEFAULT_DIR


def frames(step):
    """The step's pages in order: the step itself, then its 'also' pages."""
    return [step] + list(step.get("also") or [])


def box_count(step):
    return sum(len(f.get("boxes") or []) for f in frames(step))


def signature(step):
    """A short fingerprint of what the step's picture is taken from: its
    account, viewport, pages, taps, typed values and box selectors. A
    capture whose signature differs is stale and is not drawn."""
    parts = [step.get("account"), step.get("viewport")]
    for f in frames(step):
        parts.append([f.get("page"), f.get("height"), f.get("show"), f.get("below"), list(f.get("click") or []),
                      [[t.get("selector"), t.get("value")] for t in f.get("type") or []],
                      [b.get("selector") for b in f.get("boxes") or []]])
    raw = json.dumps(parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _step(key, steps):
    for s in steps if steps is not None else load_steps():
        if s.get("key") == key:
            return s
    return None


def image_path(key, folder=None, steps=None):
    """The step's picture on disk, or None. Only a key the step file names
    reaches the disk, and only as <folder>/<key>.png: nothing else from a
    request is joined to a path."""
    if isinstance(key, bytes):
        # a request value under Python 2 is a byte string
        try:
            key = key.decode("ascii")
        except UnicodeDecodeError:
            return None
    if not isinstance(key, _TEXT) or _step(key, steps) is None or not _KEY.match(key):
        return None
    path = os.path.join(folder or capture_dir(), key + ".png")
    return path if os.path.isfile(path) else None


def _fraction(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0.0 <= v <= 1.0


def capture(key, folder=None, steps=None):
    """{"width", "height", "boxes": [{"x", "y", "w", "h"}], "real_page",
    "taken"} of the step's picture, or None when there is none, it is not
    whole, or it was taken from another version of the step."""
    step = _step(key, steps)
    if step is None or image_path(key, folder, [step]) is None:
        return None
    try:
        with io.open(os.path.join(folder or capture_dir(), key + ".json"), encoding="utf-8") as fh:
            data = json.load(fh)
    except (IOError, OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("image") != key + ".png" or data.get("signature") != signature(step):
        return None
    width, height, boxes = data.get("width"), data.get("height"), data.get("boxes")
    if not (isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0):
        return None
    if not isinstance(boxes, list) or len(boxes) != box_count(step):
        return None
    out = []
    for b in boxes:
        if not isinstance(b, dict) or not all(_fraction(b.get(k)) for k in ("x", "y", "w", "h")):
            return None
        if b["x"] + b["w"] > 1.0001 or b["y"] + b["h"] > 1.0001:
            return None
        out.append({"x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"]})
    real = data.get("real_page")
    return {"width": width, "height": height, "boxes": out,
            "real_page": real if isinstance(real, _TEXT) else None,
            "taken": data.get("taken") if isinstance(data.get("taken"), _TEXT) else u""}


def _overlaps(a, b):
    """Whether two rectangles (x0, y0, x1, y1) share any area."""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def marker_centre(x, y, w, h, r, width, height, boxes=(), taken=()):
    """Where a box's number sits: above its top left corner, inside the
    picture, so it never covers the text the box marks. A spot that would
    lie in any box (`boxes`, as (x0, y0, x1, y1)) or on a number already
    placed (`taken`) is passed over for the next: above the top right
    corner, left of the top edge, right of it, below the bottom left corner.
    Inside the box's own top left corner is the last resort."""
    gap = 3
    spots = ((x + r, y - r - gap), (x + w - r, y - r - gap), (x - r - gap, y + r),
             (x + w + r + gap, y + r), (x + r, y + h + r + gap))
    for cx, cy in spots:
        sq = (cx - r, cy - r, cx + r, cy + r)
        if sq[0] < 0 or sq[1] < 0 or sq[2] > width or sq[3] > height:
            continue
        if any(_overlaps(sq, b) for b in boxes) or any(_overlaps(sq, t) for t in taken):
            continue
        return round(cx, 1), round(cy, 1)
    cx = min(max(x + r + gap, r), width - r)
    cy = min(max(y + r + gap, r), height - r)
    return round(cx, 1), round(cy, 1)


def reading_order(boxes):
    """True when the boxes, numbered as listed, read top to bottom and then
    left to right (a box starting within a few pixels of another's top
    counts as level with it)."""
    keys = [(round(b["y"] * 50), b["x"]) for b in boxes]
    return keys == sorted(keys)


def drawn_boxes(cap):
    """The boxes in the picture's own units (its viewBox), each with its
    number's marker, a rounded square, above its top left corner and clear
    of every box and every other number (marker_centre)."""
    width, height = cap["width"], cap["height"]
    r = max(12, int(round(width / 60.0)))
    rects = [(b["x"] * width, b["y"] * height, (b["x"] + b["w"]) * width, (b["y"] + b["h"]) * height)
             for b in cap["boxes"]]
    out, taken = [], []
    for n, b in enumerate(cap["boxes"]):
        x, y = b["x"] * width, b["y"] * height
        w, h = b["w"] * width, b["h"] * height
        cx, cy = marker_centre(x, y, w, h, r, width, height, rects, taken)
        taken.append((cx - r, cy - r, cx + r, cy + r))
        # the number in a rounded square, as the shared stepper draws its steps
        out.append({"n": n + 1, "x": round(x, 1), "y": round(y, 1), "w": round(w, 1), "h": round(h, 1),
                    "cx": cx, "cy": cy, "r": r, "mx": round(cx - r, 1), "my": round(cy - r, 1), "ms": 2 * r,
                    "mrx": max(3, int(round(r * 0.3))), "ty": round(cy + r * 0.36, 1), "fs": int(r * 1.05)})
    return out


_SEGMENT = re.compile(r"^[A-Za-z0-9@][A-Za-z0-9@_.%+~-]*$")
_QUERY = re.compile(r"^[A-Za-z0-9_=&.%+,-]*$")


def clean_path(text):
    """(path, "") for a path under the site, else (None, why). Refused: an
    address with a scheme or a host, a leading slash, a backslash, a step up
    ("..") or along ("."), a fragment, a space, a brace or any control
    character."""
    raw = ("%s" % (text if text is not None else "")).strip()
    if not raw:
        return None, "A path is needed."
    if "\\" in raw or any(ord(c) < 33 or ord(c) == 127 for c in raw):
        return None, "A path can't contain a space, a backslash or a control character."
    if "://" in raw or raw.startswith("//") or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", raw):
        return None, "Only a path under this site is allowed, never a full address."
    if raw.startswith("/"):
        return None, "Give the path from the site root, without a leading slash."
    if "#" in raw:
        return None, "A path can't contain a fragment."
    path, _sep, query = raw.partition("?")
    for step in path.split("/"):
        if step in ("", ".", ".."):
            return None, "A path can't contain an empty, . or .. step."
        if not _SEGMENT.match(step):
            return None, "Each step of a path can only use letters, digits and - _ . @."
    if query and not _QUERY.match(query):
        return None, "The query can only use letters, digits and = & . , - _."
    return raw, ""


def real_page(step, cap):
    """The path "Open the real page" opens, or None: the step's own when it
    names no DEMO record, else the one its capture filled in. A path that
    clean_path refuses, or a placeholder never filled, is never a link."""
    pattern = step.get("real_page")
    if not pattern:
        return None
    path = (cap or {}).get("real_page") if placeholders(pattern) else pattern
    return clean_path(path)[0] if path else None


# ── the player ─────────────────────────────────────────────────────────

def _url_text(value):
    from six.moves.urllib.parse import quote
    return quote(value.encode("utf-8") if not isinstance(value, bytes) else value, safe=b"")


def shown(step, index, total, cap, base, may_open):
    """What the page draws of one step. Pure: the capture and the access
    check are handed in."""
    texts = [b["text"] for f in frames(step) for b in f.get("boxes") or []]
    out = {"key": step["key"], "title": step["title"], "lead": step["lead"], "n": index + 1, "of": total,
           "texts": [{"n": i + 1, "text": t} for i, t in enumerate(texts)],
           "phone": step.get("viewport") == "phone", "shot": None, "real_url": None}
    if cap is not None:
        out["shot"] = {"width": cap["width"], "height": cap["height"],
                       "viewbox": u"0 0 %d %d" % (cap["width"], cap["height"]),
                       "src": u"%s/@@pfas-tour-image?step=%s&v=%s" % (base, step["key"],
                                                                     _url_text(cap.get("taken") or u"")),
                       "alt": u"A picture of the page for the step %s" % step["title"],
                       "boxes": drawn_boxes(cap)}
    path = real_page(step, cap)
    if path:
        try:
            ok = bool(may_open(path))
        except Exception as exc:                            # noqa: BLE001
            if exc.__class__.__name__ == "ConflictError":
                raise                       # the publisher retries the request
            import logging
            logging.getLogger("senaite.pfas.tour").warning("tour: could not ask whether %s opens", path,
                                                            exc_info=True)
            ok = False
        if ok:
            out["real_url"] = u"%s/%s" % (base, path)
    return out


def image_answer(response, key, folder=None):
    """The picture's bytes with its headers, or a 404 with nothing."""
    path = image_path(key, folder)
    if path is None:
        response.setStatus(404)
        response.setHeader("Content-Type", "text/plain; charset=utf-8")
        return b""
    with open(path, "rb") as fh:
        data = fh.read()
    response.setHeader("Content-Type", "image/png")
    response.setHeader("Cache-Control", "private, max-age=300")
    response.setHeader("X-Content-Type-Options", "nosniff")
    return data
