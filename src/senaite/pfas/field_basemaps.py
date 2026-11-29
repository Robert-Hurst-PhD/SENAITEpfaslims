# -*- coding: utf-8 -*-
"""The basemaps of the field map: a list the lab keeps, a preset or an
address it adds, with who the tiles are credited to, how far they zoom and
whether they may be kept for offline use.

    presets()                      the three the add-on ships
    entry_problems(entry)          why an entry may not be saved
    settings_from(raw)             the stored settings with every key present
    save_problems(posted, stored)  (settings, problems) for a posted change
    choices(settings)              the entries a viewer may draw, no secrets
    pack_basemap(settings)         the phone pack's "basemap" (none unless allowed)
    google_session_request(key)    the Map Tiles API's session request
    google_tile_template(session, key)  the template a viewer draws from

Stored as JSON on the portal (field_contract.BASEMAPS_KEY). The lab's own
Google key is kept here and never in a list a page receives: it reaches a
browser only inside the tile template of a signed-in session. Pure; Python
2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import copy
import re

import six

from senaite.pfas import field_contract as fc

OSM, USGS, GOOGLE = u"osm", u"usgs", u"google"
KINDS = ("xyz", "google")
ENTRIES_MAX = 12
ZOOM_MAX = 22
GOOGLE_HOST = u"tile.googleapis.com"
GOOGLE_TERMS = (u"Google tiles need the lab's own Map Tiles API key. By using it the lab accepts Google's terms of "
                u"service for map tiles. The key stays on the server: Google's tiles are fetched by the server for "
                u"signed-in viewers and are never kept for offline use. Restrict the key to this server's address "
                u"in Google's console.")
_PLACEHOLDERS = (u"{z}", u"{x}", u"{y}")
_KEY = re.compile(r"^[A-Za-z0-9_\-]{20,80}$")

_PRESETS = (
    # the OpenStreetMap Foundation's own tile server: online only, each tile
    # fetched as it is viewed, credited
    {"id": OSM, "name": u"OpenStreetMap", "kind": "xyz", "url": u"https://tile.openstreetmap.org/{z}/{x}/{y}.png",
     "attribution": u"© OpenStreetMap contributors", "max_zoom": 19, "offline": False},
    # public-domain aerial imagery of the United States (a federal work)
    {"id": USGS, "name": u"USGS imagery", "kind": "xyz",
     "url": u"https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}",
     "attribution": u"Imagery: U.S. Geological Survey, The National Map", "max_zoom": 16, "offline": True},
    # Google's official Map Tiles API with the lab's own key
    {"id": GOOGLE, "name": u"Google satellite", "kind": "google", "url": u"",
     "attribution": u"Map data © Google", "max_zoom": 21, "offline": False},
)


def presets():
    return copy.deepcopy(list(_PRESETS))


def entry_problems(entry, check_host=None):
    """Why an entry may not be saved, in words. A tile address is https only,
    holds {z}, {x} and {y}, no user name, and a host the server may reach
    (field_layer.host_problem); Google's entry has no address of its own."""
    if not isinstance(entry, dict):
        return [u"A basemap is not readable"]
    out = []
    name = entry.get("name")
    why = fc.text_problem(name, label=u"The basemap name") if name not in (None, u"") else u"Give the basemap a name"
    if why:
        out.append(why)
    why = fc.text_problem(entry.get("attribution"), limit=200, label=u"The attribution") \
        if entry.get("attribution") not in (None, u"") else u"Say who the tiles are credited to"
    if why:
        out.append(why)
    zoom = entry.get("max_zoom")
    if isinstance(zoom, bool) or not isinstance(zoom, int) or not 1 <= zoom <= ZOOM_MAX:
        out.append(u"The highest zoom is a whole number from 1 to {0}".format(ZOOM_MAX))
    if entry.get("kind") not in KINDS:
        out.append(u"The kind of basemap is not one this site offers")
    elif entry.get("kind") == "xyz":
        out.extend(_url_problems(entry.get("url"), check_host))
    return out


def _url_problems(url, check_host=None):
    from six.moves.urllib.parse import urlsplit
    if not isinstance(url, six.string_types) or not url.strip():
        return [u"Give the tile address"]
    url = url.strip()
    if len(url) > 500:
        return [u"The tile address is too long"]
    probe = url
    for token in _PLACEHOLDERS:
        probe = probe.replace(token, u"0")
    try:
        parts = urlsplit(probe)
    except ValueError:
        return [u"The tile address is not an address"]
    out = []
    if parts.scheme.lower() != "https" or not parts.hostname:
        return [u"The tile address must start with https://"]
    if parts.username or parts.password:
        return [u"The tile address may not hold a user name or password"]
    if any(url.count(t) != 1 for t in _PLACEHOLDERS):
        out.append(u"The tile address needs {z}, {x} and {y} once each")
    if re.search(r"[\s<>\"']", url) or "{" in re.sub(r"\{[zxy]\}", u"", url):
        out.append(u"The tile address may hold only {z}, {x} and {y} between braces, and no spaces or quotes")
    if check_host is None:
        from senaite.pfas import field_layer
        check_host = field_layer.host_problem
    if check_host(parts.hostname):
        out.append(u"The server may not use that host")
    return out


def _entry(raw):
    raw = raw if isinstance(raw, dict) else {}
    zoom = raw.get("max_zoom")
    return {"id": raw.get("id") if isinstance(raw.get("id"), six.string_types) else u"",
            "name": raw.get("name") if isinstance(raw.get("name"), six.string_types) else u"",
            "kind": raw.get("kind") if raw.get("kind") in KINDS else "xyz",
            "url": raw.get("url") if isinstance(raw.get("url"), six.string_types) else u"",
            "attribution": raw.get("attribution") if isinstance(raw.get("attribution"), six.string_types) else u"",
            "max_zoom": zoom if isinstance(zoom, int) and not isinstance(zoom, bool) else 18,
            "offline": raw.get("offline") is True}


def settings_from(raw):
    """The stored settings with every key present: the lab's own entries, the
    presets it has switched off, the default basemap, whether the phone may
    show one online, and the Google key (a secret: see choices)."""
    raw = raw if isinstance(raw, dict) else {}
    entries = [_entry(e) for e in raw.get("entries") or [] if isinstance(e, dict)][:ENTRIES_MAX]
    disabled = [d for d in raw.get("disabled") or [] if d in (OSM, USGS, GOOGLE)]
    key = raw.get("google_key") if isinstance(raw.get("google_key"), six.string_types) else u""
    default = raw.get("default") if isinstance(raw.get("default"), six.string_types) else OSM
    rev = raw.get("key_rev")
    return {"entries": entries, "disabled": disabled, "default": default, "phone_online": raw.get("phone_online") is True,
            "google_key": key, "key_rev": rev if isinstance(rev, int) and not isinstance(rev, bool) else 0}


def all_entries(settings):
    """Every basemap the lab has switched on: the presets that are not
    disabled (Google only with a key), then its own, each with an id and
    whether it is built in. Google's offline flag is always off."""
    s = settings_from(settings)
    out = []
    for p in presets():
        if p["id"] in s["disabled"] or (p["id"] == GOOGLE and not s["google_key"]):
            continue
        out.append(dict(p, builtin=True))
    for i, e in enumerate(s["entries"]):
        out.append(dict(e, id=e["id"] or u"c%d" % (i + 1), builtin=False,
                        offline=e["offline"] and e["kind"] != "google"))
    return out


def default_id(settings):
    entries = all_entries(settings)
    ids = [e["id"] for e in entries]
    want = settings_from(settings)["default"]
    return want if want in ids else (ids[0] if ids else OSM)


def choices(settings):
    """What a viewer's page receives: each entry without secrets. A Google
    entry carries no address: its tiles come from a session the server makes
    (google_session_request) for a signed-in viewer."""
    out = []
    for e in all_entries(settings):
        out.append({"id": e["id"], "name": e["name"], "kind": e["kind"],
                    "url": e["url"] if e["kind"] == "xyz" else u"", "attribution": e["attribution"],
                    "max_zoom": e["max_zoom"], "offline": bool(e["offline"]) and e["kind"] != "google",
                    "builtin": e["builtin"]})
    return out


def admin_view(settings):
    """What the site administrator edits: every preset (switched on or not),
    the lab's entries, the default, the phone switch and whether a Google key
    is held, never the key."""
    s = settings_from(settings)
    return {"presets": [dict(p, on=p["id"] not in s["disabled"]) for p in presets()],
            "entries": [dict(e, id=e["id"] or u"c%d" % (i + 1)) for i, e in enumerate(s["entries"])],
            "default": default_id(settings), "phone_online": s["phone_online"],
            "google_key_set": bool(s["google_key"]), "terms": GOOGLE_TERMS}


def history_view(raw):
    """The settings as Configuration History shows them: never the Google
    key, only whether one is held and how many times it has been changed."""
    s = settings_from(raw)
    return {"presets": dict((p["id"], p["id"] not in s["disabled"]) for p in _PRESETS),
            "entries": [dict((k, e[k]) for k in ("name", "url", "attribution", "max_zoom", "offline")) for e in s["entries"]],
            "default": s["default"], "phone_online": s["phone_online"],
            "google_key": u"set" if s["google_key"] else u"not set", "key changed": s["key_rev"]}


def pack_basemap(settings):
    """The phone pack's "basemap": None unless the lab allowed an online
    basemap on the phone; then the choices and the default. The phone shows
    one only while online and falls back to its plain ground otherwise."""
    s = settings_from(settings)
    if not s["phone_online"]:
        return None
    options = choices(settings)
    if not options:
        return None
    return {"default": default_id(settings), "options": options}


def save_problems(posted, stored, check_host=None):
    """(settings, problems): the posted change laid over `stored`. A posted
    Google key replaces the stored one; an absent key keeps it; an empty one
    clears it. Nothing is saved when there is a problem."""
    posted = posted if isinstance(posted, dict) else {}
    old = settings_from(stored)
    problems = []
    entries = []
    for e in posted.get("entries") or []:
        entry = _entry(e)
        entry["id"] = u"c%d" % (len(entries) + 1)
        why = entry_problems(entry, check_host)
        if entry["kind"] == "google":
            why.append(u"Google is a preset: switch it on and give the key")
        problems.extend(u"{0}: {1}".format(entry["name"] or entry["id"], w) for w in why)
        entries.append(entry)
    if len(entries) > ENTRIES_MAX:
        problems.append(u"At most {0} basemaps of your own".format(ENTRIES_MAX))
    disabled = [p["id"] for p in _PRESETS if (posted.get("presets") or {}).get(p["id"]) is False]
    key = old["google_key"]
    if "google_key" in posted:
        value = posted["google_key"]
        if value in (None, u""):
            key = u""
        elif isinstance(value, six.string_types) and _KEY.match(value.strip()):
            key = value.strip()
        else:
            problems.append(u"The Google key is not one Google issues (letters, digits, - and _)")
    new = {"entries": entries[:ENTRIES_MAX], "disabled": disabled, "google_key": key,
           "key_rev": old["key_rev"] + (1 if key != old["google_key"] else 0),
           "default": posted.get("default") if isinstance(posted.get("default"), six.string_types) else old["default"],
           "phone_online": posted.get("phone_online") is True}
    if GOOGLE not in disabled and not key and GOOGLE in (posted.get("presets") or {}) \
            and (posted.get("presets") or {}).get(GOOGLE) is True:
        problems.append(u"Give the Google key to switch Google on")
    if problems:
        return old, problems
    if new["default"] not in [e["id"] for e in all_entries(new)]:
        new["default"] = OSM if OSM not in disabled else (all_entries(new) or [{"id": OSM}])[0]["id"]
    return new, []


# ── Google's Map Tiles API ───────────────────────────────────────────────

def google_session_request(key):
    """(url, body): the official createSession call, made by the server."""
    return (u"https://{0}/v1/createSession?key={1}".format(GOOGLE_HOST, key),
            {"mapType": "satellite", "language": "en-GB", "region": "US"})


def tile_params(z, x, y, max_zoom=ZOOM_MAX):
    """(z, x, y) as integers when they name a tile (zoom 0 to `max_zoom`, x and
    y inside that zoom's grid), else None: a tile request is never trusted
    into a path."""
    try:
        z, x, y = int(z), int(x), int(y)
    except (TypeError, ValueError):
        return None
    if not 0 <= z <= min(max_zoom, ZOOM_MAX) or not (0 <= x < 2 ** z and 0 <= y < 2 ** z):
        return None
    return z, x, y


def google_tile_url(session, key, z, x, y):
    """The Map Tiles API address of one tile, which only the server opens:
    the key is in it, so it is never sent to a browser. The path is fixed;
    z, x and y are integers (tile_params) and the session a token
    (read_session)."""
    return u"https://{0}/v1/2dtiles/{1:d}/{2:d}/{3:d}?session={4}&key={5}".format(GOOGLE_HOST, z, x, y, session, key)


TILE_BYTES_MAX = 1024 * 1024
TILES_PER_MINUTE = 600          # one person's tiles from Google through this server
TILE_TYPES = ("image/png", "image/jpeg", "image/webp")


def tile_answer_ok(status, content_type, size):
    """True when Google's answer is a tile this server will pass on: a 200,
    an image type it knows, of a sane size."""
    return status == 200 and (content_type or u"").split(u";")[0].strip().lower() in TILE_TYPES \
        and 0 < size <= TILE_BYTES_MAX


def read_session(body):
    """(session token, expiry seconds) from createSession's JSON answer, or
    ("", 0)."""
    if not isinstance(body, dict) or not isinstance(body.get("session"), six.string_types):
        return u"", 0
    session = body["session"]
    if not re.match(r"^[A-Za-z0-9_\-]{8,400}$", session):
        return u"", 0
    try:
        expiry = int(body.get("expiry") or 0)
    except (TypeError, ValueError):
        expiry = 0
    return session, expiry
