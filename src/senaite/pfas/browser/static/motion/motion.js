/* motion/motion.js -- every cue of every page, in one place: the waits (a
 * press that leaves the page, a form sent, and a request a page makes after
 * the person did something), the one log of cues, and PFAS.motion, the
 * helpers that make a part arrive, leave, rise and settle (the second part
 * of this file). Loaded by every page (pfas_macros.pt, core_overlay_link.pt,
 * tracker_public.pt, sampling.pt, login.pt, badge_signin.pt) before its own
 * scripts, so before pfas-components.js wherever both load. Plain ES5, no
 * library. How the cues look and move: motion/motion.css.
 *
 * PFAS.progress
 *   A click on a link that leaves this page (or a form sent the browser's
 *   way): at once the pointer turns to the busy cursor and a 2 px line under
 *   the top bar starts at 12 %, stepping on to 95 % while the next page has
 *   not come; the link or button pressed breathes (.pfas-going, aria-busy).
 *   After 1 s the page still shown fades back and a note says Loading; after
 *   6 s that the page can take up to 20 s (a page may say this in its own
 *   words: html[data-pfas-wait-words="first|later"], as the client tracker
 *   does). Everything is put back when the page goes, when it is brought
 *   back from history, when the person goes on using it, or after a minute.
 *   A link the page handles itself, one that opens a new tab, a download and
 *   a jump within the page start nothing.
 * PFAS.progress.work(promise) / the requests a page makes
 *   A request (fetch or XHR) a page starts within 1.5 s of a press, a key or
 *   a change shows the same busy cursor and line after 400 ms, and after
 *   1.5 s a note: Working. The page is not faded: it stays live. Requests
 *   the page makes on its own (a poll, a refresh) show nothing.
 * PFAS.motionMs(token)
 *   A motion token in milliseconds, for a library that takes a number
 *   (a drag-to-reorder list): 0 under reduced motion.
 * PFAS.motionLog(kind, node)
 *   Every cue of every page reports here (a wait started or ended, a part
 *   that arrived, left, rose or settled: PFAS.motion), so one place
 *   answers "why did that move, or not move". It keeps the last LOG_MAX entries
 *   (PFAS.motionLog.entries()); with localStorage pfas-motion-log = 1 it
 *   also writes each one to the console. It never changes the page. */
(function () {
  var PFAS = window.PFAS = window.PFAS || {};
  if (PFAS.progress && PFAS.progress.__motion) { return; }
  var doc = document, root = doc.documentElement;
  var line = null, note = null, timers = [], going = null, working = 0, workTimers = [];
  var P = PFAS.progress = {
    __motion: true,
    STEPS: [[0, 0.12], [300, 0.3], [1000, 0.6], [2500, 0.8], [6000, 0.88], [12000, 0.93], [20000, 0.95]],
    NOTES: [[1000, 'Loading\u2026'], [6000, 'Still loading. This page can take up to 20 seconds.']],
    WORK: { SHOW: 400, NOTE: 1500, WORDS: 'Working\u2026' },
    GIVE_UP: 60000, ACTED: 1500
  };
  var DOWNLOAD = /([?&](export|download|format)=|\.(pdf|csv|xlsx?|zip|json|txt)(\?|$)|-pdf(\?|$)|\/download)/i;

  /* the one log of cues: read in the console, never shown to the person */
  var LOG_MAX = 50, logged = [];
  function logOn() { try { return window.localStorage.getItem('pfas-motion-log') === '1'; } catch (e) { return false; } }
  function describe(n) {
    if (!n || n.nodeType !== 1) return '';
    var id = n.getAttribute('id'), cls = (n.getAttribute('class') || '').split(/\s+/).filter(Boolean).slice(0, 3);
    return n.localName + (id ? '#' + id : '') + (cls.length ? '.' + cls.join('.') : '');
  }
  PFAS.motionLog = function (kind, node) {
    var e = { at: Date.now(), kind: String(kind), what: describe(node) };
    logged.push(e);
    if (logged.length > LOG_MAX) logged.shift();
    if (logOn() && window.console && window.console.debug) window.console.debug('[pfas-motion]', e.kind, e.what);
    return e;
  };
  PFAS.motionLog.entries = function () { return logged.slice(); };
  var log = PFAS.motionLog;

  /* a motion token in ms, 0 when the person asked for less motion */
  PFAS.motionMs = function (name) {
    try {
      if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return 0;
      var v = window.getComputedStyle(root).getPropertyValue(name || '--t-fast').trim();
      var n = parseFloat(v);
      return isNaN(n) ? 150 : (/ms$/.test(v) ? n : n * 1000);
    } catch (e) { return 150; }
  };

  function words() {
    var own = root.getAttribute('data-pfas-wait-words');
    if (!own) return P.NOTES;
    var w = own.split('|');
    return [[P.NOTES[0][0], w[0]], [P.NOTES[1][0], w[1] || w[0]]];
  }
  function bar() {
    if (!line && doc.body) {
      line = doc.createElement('div');
      line.className = 'pfas-progress';
      line.setAttribute('aria-hidden', 'true');
      doc.body.appendChild(line);
    }
    return line;
  }
  P.step = function (f) { var b = bar(); if (!b) return; b.classList.add('is-on'); b.style.transform = 'scaleX(' + f + ')'; };
  /* the press being answered: one at a time, its own aria-busy kept */
  function unmark() {
    if (!going) return;
    going.n.classList.remove('pfas-going');
    if (going.busy === null) going.n.removeAttribute('aria-busy'); else going.n.setAttribute('aria-busy', going.busy);
    going = null;
  }
  P.mark = function (n) {
    unmark();
    if (!n || !n.classList) return;
    going = { n: n, busy: n.getAttribute('aria-busy') };
    n.classList.add('pfas-going');
    n.setAttribute('aria-busy', 'true');
  };
  /* the words of the wait: one polite status under the bar */
  P.say = function (text, fade) {
    if (!note && doc.body) {
      note = doc.createElement('div');
      note.className = 'pfas-loading';
      note.setAttribute('role', 'status');
      note.setAttribute('aria-live', 'polite');
      doc.body.appendChild(note);
    }
    if (!note) return;
    note.textContent = text;
    note.classList.add('is-on');
    if (fade) root.classList.add('pfas-waiting');   /* the page still shown is the old one */
  };
  function clear(list) { list.forEach(function (t) { clearTimeout(t); }); list.length = 0; }
  function quiet() {
    if (line) { line.classList.remove('is-on'); line.style.transform = ''; }
    if (note) { note.classList.remove('is-on'); note.textContent = ''; }
    root.classList.remove('pfas-waiting', 'pfas-waiting-now');
  }
  P.stop = function () {
    if (timers.length || working) log('wait-end', going && going.n);
    clear(timers);
    clear(workTimers);
    working = 0;
    unmark();
    quiet();
  };
  P.start = function (from) {
    P.stop();
    P.since = Date.now();
    P.mark(from);
    log('wait-page', from);
    root.classList.add('pfas-waiting-now');   /* the busy cursor, at once */
    P.STEPS.forEach(function (s) { timers.push(setTimeout(function () { P.step(s[1]); }, s[0])); });
    words().forEach(function (s) { timers.push(setTimeout(function () { P.say(s[1], true); }, s[0])); });
    timers.push(setTimeout(P.stop, P.GIVE_UP));
  };
  /* a request the page makes for the person: shown after WORK.SHOW, gone
     when the last one answers (a page load under way keeps its own cue) */
  function workBegin() {
    working += 1;
    if (working > 1 || timers.length) return;
    log('wait-work', null);
    workTimers.push(setTimeout(function () {
      root.classList.add('pfas-waiting-now');
      P.STEPS.forEach(function (s) { workTimers.push(setTimeout(function () { P.step(s[1]); }, s[0])); });
    }, P.WORK.SHOW));
    workTimers.push(setTimeout(function () { P.say(P.WORK.WORDS, false); }, P.WORK.NOTE));
  }
  function workEnd() {
    working = Math.max(0, working - 1);
    if (working || timers.length) return;
    clear(workTimers);
    quiet();
  }
  P.work = function (promise) {
    workBegin();
    var done = function () { workEnd(); };
    if (promise && promise.then) promise.then(done, done); else done();
    return promise;
  };
  /* does this link take the window to another page? */
  P.leaves = function (a) {
    var href = a.getAttribute('href') || '';
    if (!href || href.charAt(0) === '#' || /^(javascript|mailto|tel):/i.test(href)) return false;
    if (a.hasAttribute('download') || (a.getAttribute('target') && a.getAttribute('target') !== '_self')) return false;
    var u;
    try { u = new URL(href, location.href); } catch (e) { return false; }
    if (u.origin !== location.origin || DOWNLOAD.test(u.pathname + u.search)) return false;
    return !(u.pathname === location.pathname && u.search === location.search && u.hash);
  };

  /* the person acted just now: what the page asks of the server next is for them */
  var acted = 0;
  P.acted = function () { return Date.now() - acted < P.ACTED; };
  ['pointerdown', 'change', 'submit'].forEach(function (t) {
    doc.addEventListener(t, function () { acted = Date.now(); }, true);
  });
  doc.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') acted = Date.now(); }, true);
  if (window.fetch && !window.fetch.__pfas) {
    var rawFetch = window.fetch;
    var fetched = function () {
      var p = rawFetch.apply(this, arguments);
      if (P.acted()) P.work(p);
      return p;
    };
    fetched.__pfas = true;
    window.fetch = fetched;
  }
  /* a stand-in without a send of its own to wrap is left as it is */
  if (window.XMLHttpRequest && window.XMLHttpRequest.prototype && window.XMLHttpRequest.prototype.send &&
      !window.XMLHttpRequest.prototype.send.__pfas) {
    var rawSend = window.XMLHttpRequest.prototype.send;
    var sent = function () {
      if (P.acted()) {
        workBegin();
        this.addEventListener('loadend', workEnd);
      }
      return rawSend.apply(this, arguments);
    };
    sent.__pfas = true;
    window.XMLHttpRequest.prototype.send = sent;
  }

  /* on the window, so every handler on the page has had its say first */
  window.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button > 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    var a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
    if (a && P.leaves(a)) P.start(a);
  });
  window.addEventListener('submit', function (e) {
    var f = e.target;
    if (e.defaultPrevented || (f && f.getAttribute && f.getAttribute('target') && f.getAttribute('target') !== '_self')) return;
    if (f && f.action && DOWNLOAD.test(f.action)) return;
    /* the button that sent it; a form sent by Enter marks its first submit button */
    var by = e.submitter || (f && f.querySelector ? f.querySelector('button[type=submit], button:not([type]), input[type=submit]') : null);
    P.start(by);
  });
  /* the person goes on using this page (a form that answered with a file,
     a link the browser did not follow): the wait is put back at once */
  ['pointerdown', 'keydown'].forEach(function (t) {
    window.addEventListener(t, function () { if (timers.length && Date.now() - P.since > 300) P.stop(); }, true);
  });
  window.addEventListener('pagehide', P.stop);
  window.addEventListener('pageshow', P.stop);
})();

/* PFAS.motion -- the parts of a page that arrive, leave, rise and settle.
 * Every helper the shared components (pfas-components.js) and the pages'
 * own scripts move a part with lives here; they call it through this
 * namespace (PFAS.components.motion is the same object). Plain ES5, strict.
 * Nothing starts on its own: pfas-components.js starts the page-level cues
 * as it loads (wire: the page rise and a link tab's view transition) and
 * when it sets the page up (watch: the observer below), so a page that
 * loads this file alone (the sign-in pages) only waits. Two calls go back
 * to the components, both made only once they are set up: a link tab's
 * strip is drawn before it is named (PFAS.components.seg), and a segment
 * whose state a page's script set has its pill follow
 * (PFAS.components.placePill).
 *   leave(node, cls, done) / stay(node, cls)  a part closed at once that
 *       fades out (class cls) before done hides it; stay() cancels it
 *   arrive(node, cls)  a part drawn plays its arriving animation again
 *   settleList(tbody)  a core list's first fill rises row by row
 *       (STAGGER), a later change fades its body once
 *   nameTabs(url) / unnameTabs()  a link tab's view transition
 *   pageAsked() / namePage() / unnamePage()  the content area rises on
 *       the next page after a click to it, within PAGE_TTL
 *   noticed(n) / revealable(n) / pop(n) / ghost(n)  what a page's script
 *       shows, hides or toggles just after a press rises, steps out or
 *       settles
 *   ring(field) / hint(node, words) / refused(field)  a refused value
 *   stillGif(img)  a looping GIF still under reduced motion
 *   reduced()  the person asked for less motion
 * Each reports to PFAS.motionLog ("arrive <cls>", "leave <cls>", "ghost",
 * "page-rise"). */
(function () {
  "use strict";
  if (typeof document === "undefined") { return; }
  var PFAS = window.PFAS = window.PFAS || {};
  if (PFAS.motion && PFAS.motion.__motion) { return; }
  var doc = document;
  /* the two calls back to the components (pfas-components.js), made only
     once they are set up */
  function initSeg(seg) { window.PFAS.components.seg(seg); }
  function placePill(seg) { window.PFAS.components.placePill(seg); }
  /* Something that leaves (a menu, a popover, the help panel, an old
     placard) is closed at once in every way that counts; then it plays its
     leaving animation (class cls) and only then does done remove or hide
     it. With no animation to play (reduced motion zeroes the tokens; a
     browser without getAnimations) done runs at once, so whatever reads the
     page straight after a close finds it closed. While it leaves it takes
     no pointer and is hidden from assistive technology; stay() cancels it. */
  /* every cue reports to the one log of motion (PFAS.motionLog, above) */
  function mlog(kind, node) { if (window.PFAS && window.PFAS.motionLog) { window.PFAS.motionLog(kind, node); } }
  function leave(node, cls, done) {
    stay(node, cls);
    var anims = [];
    if (node.getAnimations && node.isConnected !== false) {
      node.classList.add(cls);
      anims = node.getAnimations().filter(function (a) {
        var t = a.effect && a.effect.getComputedTiming ? a.effect.getComputedTiming() : null;
        return a.animationName && t && t.endTime > 0;
      });
    }
    if (!anims.length) { done(); node.classList.remove(cls); return; }
    mlog("leave " + cls, node);
    var token = {};
    node.__pfasLeave = token;
    if (!node.hasAttribute("aria-hidden")) { node.setAttribute("aria-hidden", "true"); node.__pfasLeaveAria = true; }
    function end() {
      if (node.__pfasLeave !== token) { return; }
      stay(node, cls);
      done();
    }
    anims[0].finished.then(end, end);
  }
  function stay(node, cls) {
    node.__pfasLeave = null;
    if (node.__pfasLeaveAria) { node.removeAttribute("aria-hidden"); node.__pfasLeaveAria = false; }
    if (node.classList) { node.classList.remove(cls); }
  }
  /* something arriving plays its arriving animation (class cls) again from
     the start; the class goes once it has played */
  function arrive(node, cls) {
    if (!node.getAnimations || !node.getClientRects().length) { return; }   /* not drawn: nothing to see */
    node.classList.remove(cls);
    void node.offsetWidth;                  /* a style read: the animation starts again */
    node.classList.add(cls);
    mlog("arrive " + cls, node);
    if (node.__pfasArrive) { return; }
    node.__pfasArrive = true;
    node.addEventListener("animationend", function (e) { if (e.target === node) { node.classList.remove(cls); } });
  }

  /* ── Motion across the app: rows, tabs, notices, refusals, loops ──────────
     Each movement runs on the motion tokens, moves only transform and
     opacity, and is at once with reduced motion (the tokens read 0, so
     arrive() and leave() find nothing to play). */
  function reduced() { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); }
  /* A core list (table.contentstable) fills after the page is drawn. Its
     first fill: the first STAGGER rows rise one after the other, --t-step
     apart, and the rest come with the last of them, up to FILL_MAX (a row
     further down is below the window and comes at once). Every later change
     of its rows (a sort, a filter, a state, a page): its body fades in once,
     with no stagger. The same rows again (a tick, a redraw): nothing. */
  var STAGGER = 12, FILL_MAX = 40;
  function rowKeys(tbody) {
    var keys = [];
    for (var i = 0; i < tbody.childNodes.length; i++) {
      var tr = tbody.childNodes[i];
      if (tr.nodeType === 1 && tr.localName === "tr") { keys.push(tr.getAttribute("uid") || tr.getAttribute("id") || String(i)); }
    }
    return keys.join("|");
  }
  function settleList(tbody) {
    var keys = rowKeys(tbody), was = tbody.__pfasRows;
    tbody.__pfasRows = keys;
    if (!keys || keys === was) { return null; }
    if (!tbody.__pfasFilled) {
      tbody.__pfasFilled = true;
      var rows = tbody.querySelectorAll("tr");
      for (var i = 0; i < rows.length && i < FILL_MAX; i++) {
        rows[i].style.setProperty("--pfas-i", String(Math.min(i, STAGGER - 1)));
        rows[i].classList.add("is-filling");
        if (!rows[i].__pfasFill) {
          rows[i].__pfasFill = true;
          rows[i].addEventListener("animationend", function (e) { if (e.target === this) { this.classList.remove("is-filling"); } });
        }
      }
      return "fill";
    }
    arrive(tbody, "is-refreshing");
    return "refresh";
  }
  /* a link tab (a.pfas-seg-item: the server draws the page) changes page:
     between two loads of the one page the browser may play a view
     transition (pfas-components.css): the pill glides from the old tab to
     the new, the tabs' words cross-fade, the panel under the strip rises,
     the rest changes at once. Only a link tab's own click asks for it; every
     other page change, and reduced motion, skips it at both ends. */
  var VT_KEY = "pfas_vt_tab", vtNamed = [];
  function sameUrl(a, b) {
    try {
      var x = new URL(a, location.href), y = new URL(b, location.href);
      return x.origin === y.origin && x.pathname === y.pathname && x.search === y.search;
    } catch (e) { return false; }
  }
  function nameTabs(url) {
    unnameTabs();
    var segs = doc.querySelectorAll(".pfas-seg");
    for (var i = 0; i < segs.length; i++) {
      var items = segs[i].querySelectorAll("a.pfas-seg-item"), hit = false;
      for (var k = 0; k < items.length; k++) { if (sameUrl(items[k].getAttribute("href"), url)) { hit = true; } }
      if (!hit) { continue; }
      /* the new page is named before its own init has run: its strip is
         drawn now, the pill at its tab, so the pill has an end to glide to */
      initSeg(segs[i]);
      var pill = segs[i].querySelector(".pfas-seg-pill"), panel = segs[i].nextElementSibling;
      while (panel && (/^(script|style|template)$/.test(panel.localName) || panel.offsetParent === null)) { panel = panel.nextElementSibling; }
      var name = function (n, v, cls) {
        n.style.viewTransitionName = v;
        if (cls) { n.style.viewTransitionClass = cls; }
        vtNamed.push(n);
      };
      if (pill) { name(pill, "pfas-tab-pill"); }
      for (var j = 0; j < items.length; j++) { name(items[j], "pfas-tab-" + j, "pfas-tab-item"); }
      if (panel) { name(panel, "pfas-tab-panel"); }
      return vtNamed.length;
    }
    return 0;
  }
  function unnameTabs() {
    vtNamed.forEach(function (n) { n.style.viewTransitionName = ""; n.style.viewTransitionClass = ""; });
    vtNamed = [];
  }
  function vtGet() { try { return window.sessionStorage.getItem(VT_KEY); } catch (e) { return null; } }
  function vtSet(v) { try { if (v) { window.sessionStorage.setItem(VT_KEY, v); } else { window.sessionStorage.removeItem(VT_KEY); } } catch (e) {} }
  /* Any other link the person clicks to another page of the lab (a panel
     row, a tile, a link button): on the next page the content area rises as
     a tab's panel does, while the rail and the top bar stay still. Only a
     click asks for it (never a form sent, a back or forward, a reload), it
     must arrive within PAGE_TTL, and reduced motion skips it. */
  var PAGE = "page|", PAGE_TTL = 6000, pageNamed = [];
  function pageAsked() {
    var v = vtGet();
    if (!v || v.indexOf(PAGE) !== 0) { return false; }
    var at = Number(v.slice(PAGE.length));
    return !!at && Date.now() - at < PAGE_TTL;
  }
  function contentArea() { return doc.getElementById("pfas-content-area") || doc.getElementById("content"); }
  function namePage() {
    unnamePage();
    var c = contentArea();
    if (!c || !c.getClientRects().length) { return 0; }
    c.style.viewTransitionName = "pfas-page";
    pageNamed.push(c);
    mlog("page-rise", c);
    return 1;
  }
  function unnamePage() {
    pageNamed.forEach(function (n) { n.style.viewTransitionName = ""; });
    pageNamed = [];
  }
  function leavesTo(a) {
    if (a.hasAttribute("download") || (a.getAttribute("target") && a.getAttribute("target") !== "_self")) { return false; }
    var href = a.getAttribute("href") || "";
    if (!href || href.charAt(0) === "#" || /^(javascript|mailto|tel):/i.test(href)) { return false; }
    try {
      var u = new URL(href, location.href);
      if (u.origin !== location.origin || /([?&](export|download|format)=|\.(pdf|csv|xlsx?|zip|json|txt)$|-pdf$|\/download)/i.test(u.pathname + u.search)) { return false; }
      return u.pathname !== location.pathname || u.search !== location.search;
    } catch (err) { return false; }
  }
  /* the page-level cues: started once, by pfas-components.js as it loads */
  var wired = false;
  function wire() {
    if (wired) { return; }
    wired = true;
    window.addEventListener("click", function (e) {
      var a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
      if (!a || e.defaultPrevented || e.button > 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) { return; }
      if (a.matches("a.pfas-seg-item") || !leavesTo(a)) { return; }
      vtSet(PAGE + Date.now());
    });
    /* a form sent after such a click is no click to another page */
    window.addEventListener("submit", function () { if (pageAsked()) { vtSet(null); } });
    doc.addEventListener("click", function (e) {
      var a = e.target && e.target.closest ? e.target.closest("a.pfas-seg-item[href]") : null;
      if (!a || e.defaultPrevented || e.button > 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) { return; }
      try {
        var u = new URL(a.getAttribute("href"), location.href);
        if (u.origin === location.origin && u.pathname === location.pathname) { vtSet(u.pathname + u.search); }
      } catch (err) {}
    });
    /* a transition that is skipped (or that the browser cannot start) rejects
       its promises; nobody reads them, so each gets a handler that does nothing
       and the console stays clean */
    function quiet(vt) {
      if (vt.ready) { vt.ready.catch(function () {}); }
      if (vt.finished) { vt.finished.catch(function () {}); }
      if (vt.updateCallbackDone) { vt.updateCallbackDone.catch(function () {}); }
    }
    function skipQuietly(vt) {
      quiet(vt);
      vt.skipTransition();
    }
    function pushed(e) {
      var t = e.activation && e.activation.navigationType;
      return !t || t === "push" || t === "replace";
    }
    window.addEventListener("pageswap", function (e) {
      if (!e.viewTransition) { return; }
      quiet(e.viewTransition);
      if (pageAsked()) {
        if (reduced() || !pushed(e) || !namePage()) { skipQuietly(e.viewTransition); }
        return;
      }
      var to = e.activation && e.activation.entry ? e.activation.entry.url : "", want = vtGet();
      if (reduced() || !want || !to || !sameUrl(to, want) || !nameTabs(to)) { skipQuietly(e.viewTransition); }
    });
    window.addEventListener("pagereveal", function (e) {
      var want = vtGet(), page = pageAsked();
      vtSet(null);
      if (!e.viewTransition) { return; }
      quiet(e.viewTransition);
      if (page) {
        if (reduced() || !namePage()) { skipQuietly(e.viewTransition); return; }
        e.viewTransition.finished.then(unnamePage, unnamePage);
        return;
      }
      if (reduced() || !want || !sameUrl(location.href, want) || !nameTabs(location.href)) { skipQuietly(e.viewTransition); return; }
      e.viewTransition.finished.then(unnameTabs, unnameTabs);
    });
    /* the page a link tab opens holds its first paint until its content is
       parsed (the help panel follows the content area), so the strip and its
       panel are there to be named; any other page paints as soon as it can */
    (function () {
      var want = vtGet();
      if (doc.body || !doc.head || !want || !(pageAsked() || sameUrl(location.href, want)) || reduced()) { return; }
      var l = doc.createElement("link");
      l.setAttribute("rel", "expect");
      l.setAttribute("href", "#pfas-help-panel");
      l.setAttribute("blocking", "render");
      doc.head.appendChild(l);
    })();
  }
  /* A notice that appears after the person did something (a banner shown,
     a message added) rises in as a card does; one the page draws as it
     loads, or one shown while nobody acted, is simply there. */
  var NOTICE = ".pfas-banner, .alert, .portalMessage", acted = 0;
  function noticeReady() { return Date.now() - acted < 1500; }
  function noticed(n) {
    if (n && n.nodeType === 1 && n.matches && n.matches(NOTICE) && !n.hidden && noticeReady()) { arrive(n, "is-arriving"); return true; }
    return false;
  }
  /* A part a page's own script shows (its hidden attribute taken off) just
     after the person did something rises in as a card does: a panel, a
     section of a form, a row. One the page shows as it loads, one inside a
     part that has its own motion (a tab's pane, a card, a menu), one that
     plays its own animation already, and more than REVEAL_MAX at once (a
     list filtered) are simply there. Hiding stays at once. */
  var REVEAL_MAX = 12, OWN_MOTION = ".pfas-pane, [data-view-of], .pfas-hier-card, .pfas-menu, .pfas-sheet-pop, " +
    ".pfas-help-panel, .pfas-drawer, .pfas-modal, .pfas-toast, .dropdown-menu, .pfas-search-results, .pfas-fab, .pfas-nav-mark";
  function revealable(n) {
    if (!n || n.nodeType !== 1 || n.hidden || !noticeReady() || !n.closest) { return false; }
    if (!n.closest("#pfas-content-area, #content") || n.closest(OWN_MOTION)) { return false; }
    if (/^(option|optgroup|script|style|template|input|select|textarea|br)$/.test(n.localName)) { return false; }
    if (!n.getAnimations || n.getAnimations().length) { return false; }
    return true;
  }
  /* a pick that toggles in place (a chip, a tick box, a radio, a key) gives a
     small settle as its state changes, transform only */
  var POPS = ".pfas-chip-toggle, .mp-chip, .pfas-keypad-key, button.pfas-flag";
  function pop(n) {
    if (n && n.nodeType === 1 && noticeReady() && n.getAnimations && !n.getAnimations().length) { arrive(n, "pfas-pop"); }
  }
  /* A part a page's script hides just after a press leaves as a card does:
     the part itself is hidden at once (the page's script and the layout see
     it gone), and a still copy laid over the page where it stood steps out
     and is removed. Not with reduced motion, not for a part larger than
     most of the window or with many parts inside it, and not for one the
     rules above would not raise. */
  var GHOST_MAX_NODES = 300;
  function ghost(n) {
    if (reduced() || !n || !n.closest || !doc.body || !noticeReady()) { return null; }
    if (!n.closest("#pfas-content-area, #content") || n.closest(OWN_MOTION)) { return null; }
    if (/^(option|optgroup|script|style|template|input|select|textarea|br|tr|td|th|tbody|li)$/.test(n.localName)) { return null; }
    if (n.getElementsByTagName && n.getElementsByTagName("*").length > GHOST_MAX_NODES) { return null; }
    if (!n.parentNode || (n.getClientRects && n.getClientRects().length)) { return null; }   /* still drawn while hidden: it folds by its own rule */
    /* measured where it stood: shown for the measure only, before the
       browser draws again, so nothing flickers */
    n.hidden = false;
    var r = n.getBoundingClientRect ? n.getBoundingClientRect() : null;
    var copy = r && r.width && r.height && r.height < (window.innerHeight || 800) * 0.8 ? n.cloneNode(true) : null;
    n.hidden = true;
    if (!copy) { return null; }
    copy.removeAttribute("id");
    if (copy.querySelectorAll) { Array.prototype.forEach.call(copy.querySelectorAll("[id], [name]"), function (c) { ["id", "name"].forEach(function (a) { c.removeAttribute(a); }); }); }
    copy.setAttribute("aria-hidden", "true");
    copy.setAttribute("inert", "");
    copy.classList.add("pfas-ghost");
    copy.style.left = r.left + "px"; copy.style.top = r.top + "px"; copy.style.margin = "0";
    copy.style.width = r.width + "px"; copy.style.height = r.height + "px";
    n.parentNode.insertBefore(copy, n.nextSibling);   /* beside it: the rules that draw it still apply */
    /* an ancestor that holds fixed boxes (a transform, a filter) moves it:
       it is set back over the place it stood */
    var c = copy.getBoundingClientRect ? copy.getBoundingClientRect() : null;
    if (c && (Math.abs(c.left - r.left) > 0.5 || Math.abs(c.top - r.top) > 0.5)) {
      copy.style.left = (2 * r.left - c.left) + "px"; copy.style.top = (2 * r.top - c.top) + "px";
    }
    var anims = copy.getAnimations ? copy.getAnimations() : [];
    function gone() { if (copy.parentNode) { copy.parentNode.removeChild(copy); } }
    if (!anims.length) { gone(); return null; }
    mlog("ghost", n);
    anims[0].finished.then(gone, gone);
    return copy;
  }
  /* A refused value: a soft ring shows once around the field (in and out,
     opacity only, laid over the page so nothing moves), and its hint fades
     in. Never a shake; never while typing (the hint fades only when its
     words change). */
  function ring(field) {
    if (!field || !field.getBoundingClientRect || reduced()) { return null; }
    var r = field.getBoundingClientRect();
    if (!r.width && !r.height) { return null; }
    var n = doc.createElement("div");
    n.className = "pfas-ring";
    n.setAttribute("aria-hidden", "true");
    n.style.left = (r.left - 4) + "px"; n.style.top = (r.top - 4) + "px";
    n.style.width = (r.width + 8) + "px"; n.style.height = (r.height + 8) + "px";
    doc.body.appendChild(n);
    var anims = n.getAnimations ? n.getAnimations().filter(function (a) {
      var t = a.effect && a.effect.getComputedTiming ? a.effect.getComputedTiming() : null;
      return t && t.endTime > 0;
    }) : [];
    function gone() { if (n.parentNode) { n.parentNode.removeChild(n); } }
    if (!anims.length) { gone(); return null; }
    anims[0].finished.then(gone, gone);
    return n;
  }
  function hint(node, words) {
    var box = node && node.parentNode;
    if (!box || box.__pfasHint === words) { return; }
    box.__pfasHint = words;
    arrive(node, "pfas-hint-in");
  }
  function refused(field) {
    if (!field || field.__pfasRung && Date.now() - field.__pfasRung < 1000) { return; }
    field.__pfasRung = Date.now();
    ring(field);
    var ids = (field.getAttribute("aria-describedby") || "").split(/\s+/);
    for (var i = 0; i < ids.length; i++) {
      var h = ids[i] ? doc.getElementById(ids[i]) : null;
      if (h && !h.hidden) { hint(h, h.textContent); }
    }
  }
  /* A lab step's GIF loops for ever: with reduced motion it shows one still
     frame (drawn once onto a canvas: the lab's own uploads too). */
  function stillGif(img) {
    if (!img || img.__pfasStill || !reduced()) { return; }
    var src = img.currentSrc || img.src || "";
    if (!/\.gif(\?|&|#|$)/i.test(src) || !img.complete || !img.naturalWidth) { return; }
    try {
      var c = doc.createElement("canvas");
      c.width = img.naturalWidth; c.height = img.naturalHeight;
      c.getContext("2d").drawImage(img, 0, 0);
      img.__pfasStill = true;
      img.src = c.toDataURL("image/png");
    } catch (e) { /* a picture from elsewhere cannot be read: it stays */ }
  }
  function watchMotion() {
    if (doc.__pfasMotion) { return; }
    doc.__pfasMotion = true;
    ["pointerdown", "change", "submit"].forEach(function (t) { doc.addEventListener(t, function () { acted = Date.now(); }, true); });
    doc.addEventListener("change", function (e) {
      var t = e.target;
      if (t && t.localName === "input" && /^(checkbox|radio)$/.test(t.type) && !(t.closest && t.closest(".pfas-switch"))) { pop(t); }
    });
    doc.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { acted = Date.now(); } }, true);
    /* a field the browser refuses on a submit */
    doc.addEventListener("invalid", function (e) { refused(e.target); }, true);
    doc.addEventListener("load", function (e) { if (e.target && e.target.localName === "img") { stillGif(e.target); } }, true);
    var imgs = doc.querySelectorAll("img");
    for (var g = 0; g < imgs.length; g++) { stillGif(imgs[g]); }
    if (!window.MutationObserver || !doc.body) { return; }
    var tables = doc.querySelectorAll("table.contentstable > tbody");
    for (var t = 0; t < tables.length; t++) { settleList(tables[t]); }
    /* in the observer's own turn, before the page is painted, so a row
       never shows before it rises */
    var obs = new window.MutationObserver(function (ms) {
      var lists = [], shownNow = [], goneNow = [], segs = [];
      ms.forEach(function (m) {
        var n = m.target;
        if (m.type === "attributes") {
          if (m.attributeName === "aria-invalid") { if (n.getAttribute("aria-invalid") === "true") { refused(n); } }
          else if (m.attributeName === "aria-pressed" || m.attributeName === "aria-selected") {
            if (n.matches && n.matches(POPS)) { pop(n); }
            /* a page's own script that sets a segment's state: the pill follows */
            var sg = n.getAttribute(m.attributeName) === "true" && n.matches && n.matches(".pfas-seg-item") ? n.closest(".pfas-seg") : null;
            if (sg && sg.__pfasReady && segs.indexOf(sg) < 0) { segs.push(sg); }
          }
          else if (m.attributeName === "hidden" && n.hidden && m.oldValue === null) {
            if (goneNow.length <= REVEAL_MAX && goneNow.indexOf(n) < 0) { goneNow.push(n); }
          }
          else if (!noticed(n) && m.oldValue !== null && shownNow.length <= REVEAL_MAX && revealable(n) && shownNow.indexOf(n) < 0) { shownNow.push(n); }
          return;
        }
        if (n.localName === "tbody" && n.parentNode && n.parentNode.classList && n.parentNode.classList.contains("contentstable")) {
          if (lists.indexOf(n) < 0) { lists.push(n); }
          return;
        }
        Array.prototype.forEach.call(m.addedNodes || [], function (a) {
          noticed(a);
          if (a.nodeType === 1 && a.localName === "table" && a.classList.contains("contentstable") && a.tBodies && a.tBodies[0]) { lists.push(a.tBodies[0]); }
        });
      });
      lists.forEach(settleList);
      if (shownNow.length <= REVEAL_MAX) {
        /* a part shown inside another shown at the same time rises with it */
        shownNow.forEach(function (n) {
          for (var p = n.parentNode; p && p !== doc.body; p = p.parentNode) { if (shownNow.indexOf(p) >= 0) { return; } }
          arrive(n, "pfas-revealed");
        });
      }
      if (goneNow.length && goneNow.length <= REVEAL_MAX) {
        goneNow.forEach(function (n) {
          for (var p = n.parentNode; p && p !== doc.body; p = p.parentNode) { if (goneNow.indexOf(p) >= 0) { return; } }
          ghost(n);
        });
        obs.takeRecords();   /* a ghost's own measuring is no change of the page */
      }
      segs.forEach(function (sg) { placePill(sg); });
    });
    obs.observe(doc.body, { childList: true, subtree: true, attributes: true, attributeOldValue: true,
                            attributeFilter: ["hidden", "aria-invalid", "aria-pressed", "aria-selected"] });
  }
  PFAS.motion = { __motion: true, STAGGER: STAGGER, reduced: reduced, leave: leave, stay: stay, arrive: arrive,
                  settleList: settleList, nameTabs: nameTabs, unnameTabs: unnameTabs,
                  ring: ring, hint: hint, refused: refused, stillGif: stillGif, noticed: noticed,
                  revealable: revealable, pop: pop, ghost: ghost,
                  namePage: namePage, unnamePage: unnamePage, pageAsked: pageAsked,
                  wire: wire, watch: watchMotion };
})();
