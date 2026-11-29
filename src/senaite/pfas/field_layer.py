# -*- coding: utf-8 -*-
"""The regulator's public sample-point layer, as last fetched.

A lab manager names one source (a GeoJSON address, empty until set) and
the property that holds each point's name; the server alone fetches it, on
the manager's request, with a timeout and a size cap, and keeps the points
in SQLite (/data/qc/field/layer.db), reference data shared by every client.
The map editor's "Add from map list" searches it by name. A refresh clears
"needs registration" from a point whose name the layer now lists, and
reports the drift: a listed point whose layer position moved, a regulator
point the layer no longer lists. What the layer holds is data, shown as
text, never markup. A failed fetch or parse keeps the layer already stored.

    source_problems(url), settings_problems(settings)          -> [words]
    fetch(url, open_url=None, timeout, max_bytes)               -> (bytes or None, problem)
    parse_layer(raw, name_field, id_field)                      -> {"features", "skipped", "repeated", "problem"}
    reconcile(points, features)                                 -> {"cleared", "moved", "gone"}
    connect(path), save_settings(con, settings, by, at), store(con, parsed, by, at)
    search(q, limit, path), listed(name, path), status(path)    read without creating the store
    refresh(portal, by, at, open_url=None, path=None)           -> (report, problem) (Plone)

Pure apart from SQLite and the one fetch; Plone is imported lazily.
Python 2.7 and 3.
"""
from __future__ import absolute_import, unicode_literals

import json
import math
import os
import re
import sqlite3

import six

from senaite.pfas import field_contract as fc

DB_PATH = os.environ.get("PFAS_FIELD_LAYER_DB", "/data/qc/field/layer.db")
TIMEOUT_S = 20                      # seconds the server waits on the source
MAX_BYTES = 20 * 1024 * 1024        # the largest answer it reads
SEARCH_LIMIT = 25                   # the most matches one search returns
MATCH_M = 100.0                     # a point is the regulator's when its name is listed AND it lies this close
DRIFT_M = 1.0                       # a listed point whose layer position is further off has moved

_SCHEMA = """
CREATE TABLE IF NOT EXISTS features (
    feature_id TEXT, name TEXT, name_key TEXT, lat REAL, lon REAL);
CREATE INDEX IF NOT EXISTS features_name ON features (name_key);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""
SETTING_KEYS = ("source_url", "name_field", "id_field")


# ── the source and its settings ──────────────────────────────────────────

def _split(url):
    from six.moves.urllib.parse import urlsplit
    try:
        return urlsplit(url or u"")
    except ValueError:
        return None


# What the server may never fetch from, whatever a name resolves to: itself,
# its own network and every address that is not another site's.
_V4_BLOCKED = (
    (0x00000000, 8),    # this network, unspecified
    (0x0A000000, 8),    # private
    (0x64400000, 10),   # carrier-grade NAT
    (0x7F000000, 8),    # loopback
    (0xA9FE0000, 16),   # link-local, cloud metadata
    (0xAC100000, 12),   # private
    (0xC0000000, 24),   # protocol assignments
    (0xC0000200, 24),   # documentation
    (0xC0A80000, 16),   # private
    (0xC6120000, 15),   # benchmarking
    (0xC6336400, 24),   # documentation
    (0xCB007100, 24),   # documentation
    (0xE0000000, 4),    # multicast
    (0xF0000000, 4),    # reserved, broadcast
)
_NAME_BLOCKED = ("localhost", ".localhost", ".local", ".internal", ".localdomain", ".lan", ".home.arpa",
                 ".intranet", ".corp")
_NUMERIC_LABEL = re.compile(r"^(0[xX][0-9a-fA-F]+|\d+)$")


def _v4_blocked(n):
    return any((n >> (32 - bits)) == (net >> (32 - bits)) for net, bits in _V4_BLOCKED)


def _v4_int(text):
    """The integer of a canonical dotted-decimal address, or None."""
    parts = text.split(u".")
    if len(parts) != 4 or not all(p.isdigit() and (p == u"0" or not p.startswith(u"0")) and int(p) < 256
                                  for p in parts):
        return None
    out = 0
    for p in parts:
        out = out * 256 + int(p)
    return out


def ip_blocked(ip):
    """True when `ip` (text) is an address the server may not fetch from:
    loopback, private, link-local, unique-local, multicast, unspecified,
    reserved, or an IPv6 form that wraps one of those (IPv4-mapped,
    IPv4-compatible, NAT64, 6to4). Anything it cannot read is blocked."""
    import socket
    ip = ip or u""
    if u"%" in ip:
        return True
    if u":" not in ip:
        n = _v4_int(ip)
        return True if n is None else _v4_blocked(n)
    try:
        raw = bytearray(socket.inet_pton(socket.AF_INET6, ip))
    except (socket.error, ValueError, OSError, TypeError):
        return True
    words = [raw[i] * 256 + raw[i + 1] for i in range(0, 16, 2)]
    embedded = lambda i: (raw[i] << 24) | (raw[i + 1] << 16) | (raw[i + 2] << 8) | raw[i + 3]  # noqa: E731
    if all(w == 0 for w in words[:5]) and words[5] in (0, 0xFFFF):
        return True if words[5] == 0 and words[6] == 0 and words[7] in (0, 1) else _v4_blocked(embedded(12))
    if raw[0] == 0xFF or (raw[0] & 0xFE) == 0xFC or (raw[0] == 0xFE and (raw[1] & 0xC0) in (0x80, 0xC0)):
        return True                      # multicast, unique-local, link-local, site-local
    if words[0] == 0x2001 and words[1] == 0x0DB8:
        return True                      # documentation
    if words[:6] == [0x64, 0xFF9B, 0, 0, 0, 0]:
        return _v4_blocked(embedded(12))  # NAT64
    if words[0] == 0x2002:
        return _v4_blocked(embedded(2))   # 6to4
    return False


def host_problem(host):
    """Why the server may not connect to this host by name or address, or
    u"": a single-label or internal name, an address in any of the odd
    numeric forms (hex, octal, decimal, short), or an address in a blocked
    range. A name is resolved later, on every hop (resolved_problem)."""
    host = (host or u"").strip().lower().rstrip(u".")
    if not host or u"%" in host:
        return REFUSED
    if u":" in host:
        return REFUSED if ip_blocked(host) else u""
    labels = host.split(u".")
    if all(_NUMERIC_LABEL.match(x) for x in labels):
        n = _v4_int(host)
        return REFUSED if n is None or _v4_blocked(n) else u""
    if len(labels) < 2 or any(host == n or (n.startswith(u".") and host.endswith(n)) for n in _NAME_BLOCKED):
        return REFUSED
    return u""


def resolve(host):
    """The addresses a name resolves to (text); [] when it does not."""
    import socket
    try:
        infos = socket.getaddrinfo(host, 443, 0, socket.SOCK_STREAM)
    except (socket.error, UnicodeError, ValueError):
        return []
    return sorted(set(i[4][0] for i in infos))


RESOLVER = resolve                  # replaced by the tests


def resolved_problem(host):
    """(addresses, problem): the host's addresses, every one of which must be
    allowed; an IP literal is its own. Checked on every hop of a fetch."""
    host = (host or u"").strip().lower().rstrip(u".")
    problem = host_problem(host)
    if problem:
        return [], problem
    if u":" in host or _v4_int(host) is not None:
        return [host], u""
    ips = RESOLVER(host)
    if not ips:
        return [], UNREACHABLE
    if any(ip_blocked(ip) for ip in ips):
        return [], REFUSED
    return ips, u""


REFUSED = u"The server may not fetch from that address."
UNREACHABLE = u"The source could not be reached."
NOT_A_LAYER = u"The source did not give a point list."
TOO_SLOW = u"The source took too long to answer."
TOO_MANY_HOPS = u"The source sent the server on too many times."
MAX_HOPS = 3                        # redirects followed, each one checked as the source is
TOTAL_S = 30                        # seconds the whole fetch may take, all hops and reads together


def source_problems(url):
    """Why the server may not fetch from `url`: only an https address with a
    host the server may reach (host_problem) and no user name or password in
    it. Whatever the host resolves to is checked again on every fetch."""
    url = (url or u"").strip()
    if not url:
        return [u"Give the address of the regulator's point list"]
    parts = _split(url)
    if parts is None or parts.scheme.lower() != "https" or not parts.hostname:
        return [u"The address must start with https://"]
    if parts.username or parts.password:
        return [u"The address may not hold a user name or password"]
    try:
        parts.port
    except ValueError:
        return [REFUSED]
    if host_problem(parts.hostname):
        return [REFUSED]
    return []


def settings_problems(settings):
    """What must be fixed before the source settings are saved."""
    settings = settings or {}
    out = source_problems(settings.get("source_url"))
    if not (settings.get("name_field") or u"").strip():
        out.append(u"Say which property holds each point's name")
    return out


# ── the fetch ────────────────────────────────────────────────────────────

class _Answer(object):
    """An http answer: status, one header, the body in pieces, closed once."""

    def __init__(self, conn, resp):
        self._conn, self._resp = conn, resp
        self.status = resp.status

    def getcode(self):
        return self.status

    def getheader(self, name, default=None):
        return self._resp.getheader(name, default)

    def read(self, n=-1):
        return self._resp.read(n) if n and n > 0 else self._resp.read()

    def close(self):
        try:
            self._conn.close()
        except Exception:                                    # noqa: BLE001
            pass


def _open(url, ips, timeout):
    """GET `url` over https to one of `ips`, the addresses just checked (so a
    name that changes between the check and the connection is not followed),
    the certificate checked against the name in the address. No redirect is
    followed here."""
    import socket
    import ssl
    from six.moves import http_client
    parts = _split(url)
    host, port = parts.hostname, parts.port or 443
    path = (parts.path or u"/") + (u"?" + parts.query if parts.query else u"")
    last = None
    for ip in ips:
        try:
            sock = socket.create_connection((ip, port), timeout)
            break
        except (socket.error, OSError) as exc:
            last = exc
    else:
        raise last or IOError("no address")
    sock.settimeout(timeout)
    ctx = ssl.create_default_context()
    conn = http_client.HTTPSConnection(host, port, timeout=timeout, context=ctx)
    conn.sock = ctx.wrap_socket(sock, server_hostname=host)
    conn.request("GET", path, headers={"Host": parts.netloc, "Accept": "application/geo+json, application/json",
                                       "User-Agent": "senaite.pfas field layer", "Connection": "close"})
    return _Answer(conn, conn.getresponse())


REDIRECTS = (301, 302, 303, 307, 308)


def fetch(url, open_url=None, timeout=TIMEOUT_S, max_bytes=MAX_BYTES, total_s=TOTAL_S, clock=None):
    """(body, problem): the source's answer as bytes, or None and why not
    (always a plain sentence: nothing of a connection's detail reaches the
    user). Every hop, the first included, is checked as the source is, its
    host resolved and every address allowed, and redirects are followed by
    hand, at most MAX_HOPS of them. The whole fetch, hops and reading
    together, is held to `total_s`; the answer to `max_bytes`, read in
    pieces whatever its Content-Length said. `open_url(url, ips, timeout)`
    opens one hop (the tests', or _open)."""
    import time
    from six.moves.urllib.parse import urljoin
    clock = clock or time.time
    deadline = clock() + total_s
    opener = open_url or _open
    current = (url or u"").strip()
    for _hop in range(MAX_HOPS + 1):
        problems = source_problems(current)
        if problems:
            return None, problems[0] if _hop == 0 else REFUSED
        ips, problem = resolved_problem(_split(current).hostname)
        if problem:
            return None, problem
        left = deadline - clock()
        if left <= 0:
            return None, TOO_SLOW
        try:
            resp = opener(current, ips, min(timeout, left))
        except Exception:                                    # noqa: BLE001
            return None, UNREACHABLE
        try:
            code = resp.getcode() if hasattr(resp, "getcode") else 200
            if code in REDIRECTS:
                where = resp.getheader("Location") if hasattr(resp, "getheader") else None
                if not where:
                    return None, NOT_A_LAYER
                current = urljoin(current, where)
                continue
            if code != 200:
                return None, NOT_A_LAYER
            chunks, size = [], 0
            while True:
                if clock() > deadline:
                    return None, TOO_SLOW
                piece = resp.read(64 * 1024)
                if not piece:
                    break
                size += len(piece)
                if size > max_bytes:
                    return None, u"The source's answer is larger than {0} MB".format(max_bytes // (1024 * 1024) or 1)
                chunks.append(piece)
            return b"".join(chunks), u""
        except Exception:                                    # noqa: BLE001
            return None, UNREACHABLE
        finally:
            close = getattr(resp, "close", None)
            if close:
                close()
    return None, TOO_MANY_HOPS


# ── the layer ────────────────────────────────────────────────────────────

def _text(value):
    if value is None or isinstance(value, bool):
        return u""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = value if isinstance(value, six.text_type) else six.text_type(value)
    text = re.sub(r"\s+", u" ", text).strip()
    return text[:fc.NAME_MAX]


def _coord(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if low <= value <= high else None


def parse_layer(raw, name_field, id_field=u""):
    """The layer's points from a GeoJSON FeatureCollection: [{"feature_id",
    "name", "lat", "lon"}], a feature that is not a named point with a valid
    position skipped and counted, a name met again counted and its first
    point kept. "problem" is set, and "features" empty, when the answer is
    not such a collection or no point in it has a name."""
    out = {"features": [], "skipped": 0, "repeated": 0, "problem": u""}
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8-sig")
        doc = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RuntimeError):
        out["problem"] = u"The source did not answer with GeoJSON"
        return out
    if not isinstance(doc, dict) or doc.get("type") != "FeatureCollection" \
            or not isinstance(doc.get("features"), list):
        out["problem"] = u"The source did not answer with a GeoJSON FeatureCollection"
        return out
    seen = set()
    for f in doc["features"]:
        f = f if isinstance(f, dict) else {}
        geom = f.get("geometry") if isinstance(f.get("geometry"), dict) else {}
        props = f.get("properties") if isinstance(f.get("properties"), dict) else {}
        coords = geom.get("coordinates") if geom.get("type") == "Point" else None
        lon = lat = None
        if isinstance(coords, list) and len(coords) >= 2:
            lon, lat = _coord(coords[0], -180, 180), _coord(coords[1], -90, 90)
        name = _text(props.get(name_field))
        if lat is None or lon is None or not name:
            out["skipped"] += 1
            continue
        if name in seen:
            out["repeated"] += 1
            continue
        seen.add(name)
        fid = _text(props.get(id_field)) if id_field else _text(f.get("id"))
        out["features"].append({"feature_id": fid or name, "name": name, "lat": lat, "lon": lon})
    if not out["features"]:
        out["problem"] = u"No point in the answer has a name in the property {0}".format(name_field)
    return out


def _distance_m(a_lat, a_lon, b_lat, b_lon):
    r = 6371008.8
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(h)))


def reconcile(points, features):
    """What a refresh changes and reports, over the sample points
    ([{"uid", "title", "lat", "lon", "facts"}], facts as
    field_contract.point_from) and the layer's points, matched by name
    exactly as the regulator gives it:
      cleared: a point needing registration that the layer lists by name AND
               at a position within MATCH_M of its own (a name alone is not
               enough: a client may name its own point anything), with the
               layer's feature id; it becomes a regulator point;
      moved:   a regulator point whose layer position is more than DRIFT_M
               from its own (reported, never changed);
      gone:    a regulator point the layer no longer lists."""
    by_name = dict((f["name"], f) for f in features or [])
    out = {"cleared": [], "moved": [], "gone": []}
    for p in points or []:
        title = (p.get("title") or u"").strip()
        facts = p.get("facts") or {}
        hit = by_name.get(title)
        if facts.get("needs_registration"):
            if hit is not None and p.get("lat") is not None and p.get("lon") is not None \
                    and _distance_m(p["lat"], p["lon"], hit["lat"], hit["lon"]) <= MATCH_M:
                out["cleared"].append({"uid": p.get("uid"), "title": title, "feature_id": hit["feature_id"]})
            continue
        if facts.get("origin") != "regulator":
            continue
        if hit is None:
            out["gone"].append(title)
        elif p.get("lat") is not None and p.get("lon") is not None:
            d = _distance_m(p["lat"], p["lon"], hit["lat"], hit["lon"])
            if d > DRIFT_M:
                out["moved"].append({"title": title, "distance_m": round(d, 1)})
    out["moved"].sort(key=lambda x: x["title"])
    out["gone"].sort()
    return out


# ── the store ────────────────────────────────────────────────────────────

def connect(path=None):
    path = path or DB_PATH
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    con = sqlite3.connect(path, timeout=10)
    con.executescript(_SCHEMA)
    return con


def _reader(path):
    """A connection to an existing store, or None: a read never creates it."""
    path = path or DB_PATH
    if not os.path.isfile(path):
        return None
    return sqlite3.connect(path, timeout=10)


def _meta(con):
    try:
        return dict((k, v) for k, v in con.execute("SELECT key, value FROM meta"))
    except sqlite3.Error:
        return {}


def _put(con, values):
    con.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    [(k, v if v is None else six.text_type(v)) for k, v in values.items()])


def save_settings(con, settings, by, at):
    """[problems]; the source settings saved when there are none."""
    settings = settings or {}
    problems = settings_problems(settings)
    if problems:
        return problems
    with con:
        _put(con, {"source_url": settings["source_url"].strip(),
                   "name_field": settings["name_field"].strip(),
                   "id_field": (settings.get("id_field") or u"").strip(),
                   "settings_by": by, "settings_at": at})
    return []


def store(con, parsed, by, at, report=None):
    """Replace the stored layer with `parsed` (parse_layer's answer) in one
    transaction; a parse with a problem stores nothing."""
    if parsed.get("problem") or not parsed.get("features"):
        return False
    with con:
        con.execute("DELETE FROM features")
        con.executemany("INSERT INTO features (feature_id, name, name_key, lat, lon) VALUES (?, ?, ?, ?, ?)",
                        [(f["feature_id"], f["name"], f["name"].lower(), f["lat"], f["lon"])
                         for f in parsed["features"]])
        _put(con, {"fetched_at": at, "fetched_by": by, "count": len(parsed["features"]),
                   "skipped": parsed.get("skipped", 0), "repeated": parsed.get("repeated", 0),
                   "report": json.dumps(report or {})})
    return True


def _row(r):
    """A stored point, read by position: under Python 2 a sqlite3.Row
    refuses the unicode column names this module writes."""
    return {"feature_id": r[0], "name": r[1], "lat": r[2], "lon": r[3]}


def search(q, limit=SEARCH_LIMIT, path=None):
    """The layer's points whose name holds `q` (any case), names starting
    with it first, at most `limit` (never more than SEARCH_LIMIT)."""
    q = (q or u"").strip().lower()
    con = _reader(path)
    if con is None or not q:
        return []
    limit = max(1, min(int(limit or SEARCH_LIMIT), SEARCH_LIMIT))
    like = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    try:
        rows = con.execute(
            "SELECT feature_id, name, lat, lon FROM features WHERE name_key LIKE ? ESCAPE '\\' "
            "ORDER BY CASE WHEN name_key LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END, name_key LIMIT ?",
            ("%" + like + "%", like + "%", limit)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    return [_row(r) for r in rows]


def listed(name, path=None):
    """The layer's point named exactly `name`, or None: a point saved under a
    name the layer lists is the regulator's, not one needing registration."""
    name = _text(name)
    con = _reader(path)
    if con is None or not name:
        return None
    try:
        r = con.execute("SELECT feature_id, name, lat, lon FROM features WHERE name = ? LIMIT 1",
                        (name,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    return _row(r) if r is not None else None


def status(path=None):
    """{"settings", "fetched_at", "fetched_by", "count", "skipped",
    "repeated", "report"}: what is set and what was last fetched."""
    con = _reader(path)
    meta = _meta(con) if con is not None else {}
    if con is not None:
        con.close()
    try:
        report = json.loads(meta.get("report") or u"{}")
    except ValueError:
        report = {}
    return {"settings": dict((k, meta.get(k) or u"") for k in SETTING_KEYS),
            "fetched_at": meta.get("fetched_at") or u"", "fetched_by": meta.get("fetched_by") or u"",
            "count": int(meta.get("count") or 0), "skipped": int(meta.get("skipped") or 0),
            "repeated": int(meta.get("repeated") or 0), "report": report}


# ── the refresh (Plone) ──────────────────────────────────────────────────

def _all_points():
    """Every core SamplePoint as reconcile reads it, with its object."""
    from bika.lims import api
    from senaite.pfas import field_contract as fc
    out = []
    for brain in api.search({"portal_type": "SamplePoint"}, "senaite_catalog_setup"):
        obj = api.get_object(brain)
        loc = obj.getLocation() or {}
        lat, lon = loc.get("latitude"), loc.get("longitude")
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            lat = lon = None
        out.append({"uid": api.get_uid(obj), "title": api.get_title(obj), "lat": lat, "lon": lon,
                    "facts": fc.read_point(obj), "obj": obj})
    return out


def _write_point(point, changes):
    """Mark one sample point as the regulator's: its stored field facts with
    `changes` laid over them, every other key kept."""
    from zope.annotation.interfaces import IAnnotations
    from senaite.pfas import annotation_store
    from senaite.pfas import field_contract as fc
    raw = annotation_store.read_json(point["obj"], fc.POINT_KEY, None)
    facts = dict(raw) if isinstance(raw, dict) else {}
    from senaite.pfas import config_history
    config_history.track(None, "field_point", point["obj"].UID(), lambda: fc.read_point(point["obj"]),
                         label=u"Sample point registered by the regulator's list: %s" % point.get("title"))
    facts.update(changes)
    IAnnotations(point["obj"])[fc.POINT_KEY] = json.dumps(facts)
    point["obj"].reindexObject()


def refresh(portal, by, at, open_url=None, path=None, points=None, write_point=None):
    """Fetch the configured source, store it, clear needs registration where
    the layer now lists the name, and keep the report. (report, problem):
    a problem leaves the stored layer and every point as they were.
    `points` and `write_point` stand in for the site's sample points in
    the tests."""
    con = connect(path)
    try:
        settings = dict((k, _meta(con).get(k) or u"") for k in SETTING_KEYS)
        problems = settings_problems(settings)
        if problems:
            return None, problems[0]
        raw, problem = fetch(settings["source_url"], open_url=open_url)
        if problem:
            return None, problem
        parsed = parse_layer(raw, settings["name_field"], settings["id_field"])
        if parsed["problem"]:
            return None, parsed["problem"]
        points = _all_points() if points is None else points
        found = reconcile(points, parsed["features"])
        by_uid = dict((p["uid"], p) for p in points)
        for hit in found["cleared"]:
            (write_point or _write_point)(by_uid[hit["uid"]], {
                "origin": "regulator", "feature_id": hit["feature_id"], "needs_registration": False})
        report = {"cleared": [h["title"] for h in found["cleared"]],
                  "moved": found["moved"], "gone": found["gone"],
                  "count": len(parsed["features"]), "skipped": parsed["skipped"],
                  "repeated": parsed["repeated"]}
        store(con, parsed, by, at, report)
        return report, u""
    finally:
        con.close()
