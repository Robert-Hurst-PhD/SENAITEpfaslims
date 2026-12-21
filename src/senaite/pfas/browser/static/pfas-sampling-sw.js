/* pfas-sampling-sw.js -- the phone page's service worker, served by
 * @@pfas-sampling-sw (browser/field_sampling.py) and registered by
 * pfas-sampling.js with the scope <portal>/@@pfas-sampling, a prefix the
 * desktop field pages (@@pfas-field-map, @@pfas-client-project) do not
 * share.
 *
 * It keeps the shell only: the page, which holds no one's data, its script,
 * styles and icons, all of this site. It never answers or keeps the sync,
 * the start or the trip pack (the pack lives in the phone's IndexedDB,
 * which sign-out clears), never keeps a redirect or a failed answer (a
 * signed-out install would otherwise keep the sign-in page as the shell),
 * and never touches a request to another host. Where the browser offers
 * background sync it sends the queue while the page is closed, with the
 * page's own rules (pfas-sampling.js, PFAS.sampling.queue). */
(function (sw) {
  "use strict";
  var PREFIX = "pfas-sampling-shell-v";
  var here = new URL(sw.location.href);
  var BASE = here.href.replace(/\/@@pfas-sampling-sw(\?.*)?$/, "");
  var ASSET = here.searchParams.get("v") || "0";
  var CACHE = PREFIX + ASSET;
  var PAGE = BASE + "/@@pfas-sampling";
  var RES = BASE + "/++resource++senaite.pfas/";
  var SYNC_TAG = "pfas-sampling-send";

  /* the shell, exactly as templates/sampling.pt names it */
  function shell(base, v) {
    var res = base + "/++resource++senaite.pfas/";
    return [base + "/@@pfas-sampling", base + "/@@pfas-sampling-manifest",
            res + "favicon.ico", res + "favicon-180.png",
            res + "pfas-tokens.css?v=" + v, res + "pfas-components.css?v=" + v, res + "pfas-shell.css?v=" + v,
            res + "vendor/leaflet-1.9.4.css", res + "pfas-sampling.css?v=" + v, res + "motion/motion.css?v=" + v, res + "motion/motion.js?v=" + v, res + "pfas-components.js?v=" + v,
            res + "vendor/leaflet-1.9.4.js", res + "vendor/turf-modules-7.4.0.min.js", res + "pfas-field-geo.js?v=" + v,
            res + "pfas-sampling.js?v=" + v, res + "pfas-sampling-map.js?v=" + v];
  }
  /* what the worker does with a request: "page" (network first, the kept
     shell with no signal), "static" (the add-on's own files: kept first),
     or null (not answered: the browser fetches it as if no worker were here) */
  function route(method, url) {
    if (method !== "GET") { return null; }
    var u;
    try { u = new URL(url); } catch (e) { return null; }
    /* the whole URL up to the path is compared, so another host never matches */
    var path = u.origin + u.pathname;
    if (path === PAGE) { return "page"; }
    if (path === BASE + "/@@pfas-sampling-manifest") { return "static"; }
    if (path.indexOf(RES) === 0) { return "static"; }
    return null;
  }
  /* only a whole, direct answer is kept */
  function keepable(r) { return !!r && r.ok && !r.redirected && r.type !== "opaque" && r.type !== "opaqueredirect"; }
  function inScope(url) { return String(url).split("?")[0].split("#")[0].indexOf(PAGE) === 0; }

  function keep(cache, url) {
    return sw.fetch(url, { credentials: "same-origin", cache: "no-cache" }).then(function (r) {
      return keepable(r) ? cache.put(url === PAGE ? PAGE : url, r).then(function () { return true; }) : false;
    }, function () { return false; });
  }
  function install() {
    return sw.caches.open(CACHE).then(function (cache) {
      return Promise.all(shell(BASE, ASSET).map(function (u) { return keep(cache, u); }));
    }).then(function (kept) {
      /* a shell kept in part is no shell: the install fails and the old
         worker, with its whole shell, stays */
      if (kept.indexOf(false) >= 0) { return sw.caches["delete"](CACHE).then(function () { throw new Error("shell incomplete"); }); }
    });
  }
  function activate() {
    return sw.caches.keys().then(function (names) {
      return Promise.all(names.filter(function (n) { return n.indexOf(PREFIX) === 0 && n !== CACHE; })
        .map(function (n) { return sw.caches["delete"](n); }));
    }).then(function () { return sw.clients && sw.clients.claim ? sw.clients.claim() : null; });
  }
  function answer(request) {
    var kind = route(request.method, request.url);
    if (!kind) { return null; }
    if (kind === "page") {
      return sw.fetch(request).then(function (r) {
        if (keepable(r)) { var copy = r.clone(); sw.caches.open(CACHE).then(function (c) { return c.put(PAGE, copy); }); }
        return r;
      }, function () {
        return sw.caches.open(CACHE).then(function (c) { return c.match(PAGE); }).then(function (hit) { return hit || Response.error(); });
      });
    }
    return sw.caches.open(CACHE).then(function (c) {
      return c.match(request.url).then(function (hit) {
        if (hit) { return hit; }
        return sw.fetch(request).then(function (r) {
          if (keepable(r)) { c.put(request.url, r.clone()); }
          return r;
        });
      });
    });
  }

  /* background sync: an open page sends for itself; with none open the
     worker sends, under the user a live start answer names */
  function sendQueue() {
    return sw.clients.matchAll({ type: "window" }).then(function (wins) {
      if (wins.length) { wins.forEach(function (w) { w.postMessage({ pfas: "send" }); }); return null; }
      var S = sw.PFAS && sw.PFAS.sampling;
      if (!S) { return null; }
      var fetchFn = function (u, o) { return sw.fetch(u, o); };
      return S.store.open(sw.indexedDB).then(function (store) {
        return S.net.request(fetchFn, BASE + "/@@pfas-sampling-start").then(function (r) {
          if (r.kind !== "ok") { throw new Error(r.kind); }
          var q = S.queue.create({ store: store, fetch: fetchFn, base: BASE, user: function () { return r.body.sampler.userid; } });
          return q.recover().then(function () { return q.run(); }).then(function (status) {
            /* not all sent: the browser tries the sync again later */
            if (status !== "idle") { throw new Error(status); }
          });
        });
      });
    });
  }

  if (sw.addEventListener) {
    /* the page's own rules, kept with the shell, for the background send */
    try { if (sw.importScripts) { sw.importScripts(RES + "pfas-sampling.js?v=" + ASSET); } } catch (e) { /* the page sends instead */ }
    sw.addEventListener("install", function (e) { e.waitUntil(install().then(function () { return sw.skipWaiting ? sw.skipWaiting() : null; })); });
    sw.addEventListener("activate", function (e) { e.waitUntil(activate()); });
    sw.addEventListener("fetch", function (e) {
      var p = answer(e.request);
      if (p) { e.respondWith(p); }
    });
    sw.addEventListener("sync", function (e) { if (e.tag === SYNC_TAG) { e.waitUntil(sendQueue()); } });
  }
  sw.PFAS_SAMPLING_SW = { route: route, shell: shell, keepable: keepable, inScope: inScope, CACHE: CACHE, PREFIX: PREFIX,
                          BASE: BASE, PAGE: PAGE, SYNC_TAG: SYNC_TAG };
})(self);
