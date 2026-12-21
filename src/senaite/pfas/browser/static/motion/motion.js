/* motion/motion.js -- the waits of every page, in one place: a press that
 * leaves the page, a form sent, and a request a page makes after the person
 * did something. Loaded by every page (pfas_macros.pt, core_overlay_link.pt,
 * tracker_public.pt, sampling.pt) before its own scripts. Plain ES5, no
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
 *   that arrived, left, rose or settled), so one place answers "why did
 *   that move, or not move". It keeps the last LOG_MAX entries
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
  if (window.XMLHttpRequest && window.XMLHttpRequest.prototype && !window.XMLHttpRequest.prototype.send.__pfas) {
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
