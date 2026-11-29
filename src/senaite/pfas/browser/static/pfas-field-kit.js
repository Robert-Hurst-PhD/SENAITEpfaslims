/* pfas-field-kit.js -- the bottle-kit page: a form that makes samples is
 * sent once. On submit the chosen button's name and value go into a hidden
 * field (a disabled button posts nothing) and the buttons are disabled, so a
 * second click cannot send the form again; the page the answer draws is new.
 * Plain ES5; also loads under Node for its test. */
(function (global) {
  "use strict";
  function lockOnce(form, doc) {
    if (form.__once) { return; }
    form.__once = true;
    form.addEventListener("submit", function (e) {
      if (form.__sent) { e.preventDefault(); return; }
      form.__sent = true;
      var pressed = e.submitter || (doc.activeElement && doc.activeElement.form === form ? doc.activeElement : null);
      if (pressed && pressed.name) {
        var hidden = doc.createElement("input");
        hidden.type = "hidden"; hidden.name = pressed.name; hidden.value = pressed.value;
        form.appendChild(hidden);
      }
      var buttons = form.querySelectorAll("button[type=submit], input[type=submit]");
      for (var i = 0; i < buttons.length; i++) { buttons[i].disabled = true; }
    });
  }
  function init(doc) {
    var forms = doc.querySelectorAll("form[data-once]");
    for (var i = 0; i < forms.length; i++) { lockOnce(forms[i], doc); }
  }
  var API = { lockOnce: lockOnce, init: init };
  global.PFAS = global.PFAS || {};
  global.PFAS.fieldKit = API;
  if (typeof module !== "undefined" && module.exports) { module.exports = API; }
  if (typeof document !== "undefined" && typeof module === "undefined") {
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", function () { init(document); }); } else { init(document); }
  }
})(typeof window !== "undefined" ? window : globalThis);
