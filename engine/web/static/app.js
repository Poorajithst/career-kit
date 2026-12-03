// Career Campaign: small progressive enhancements. Everything works without JS except reveal/copy and swaps.
(function () {
  "use strict";
  var csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

  // Phone navigation toggle.
  var menu = document.querySelector(".menu-btn"), rail = document.getElementById("rail");
  if (menu && rail) {
    menu.addEventListener("click", function () {
      var open = rail.classList.toggle("open");
      menu.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && rail.classList.contains("open")) {
        rail.classList.remove("open"); menu.setAttribute("aria-expanded", "false"); menu.focus();
      }
    });
  }

  // Theme: auto -> light -> dark -> auto.
  var themeBtn = document.querySelector("[data-theme-toggle]");
  function currentTheme() { return document.documentElement.getAttribute("data-theme") || "auto"; }
  function showTheme() { if (themeBtn) themeBtn.textContent = "Theme: " + currentTheme(); }
  if (themeBtn) {
    showTheme();
    themeBtn.addEventListener("click", function () {
      var next = { auto: "light", light: "dark", dark: "auto" }[currentTheme()];
      if (next === "auto") document.documentElement.removeAttribute("data-theme");
      else document.documentElement.setAttribute("data-theme", next);
      try { if (next === "auto") localStorage.removeItem("cc-theme"); else localStorage.setItem("cc-theme", next); }
      catch (e) { /* not saved; still applied for this page */ }
      showTheme();
    });
  }

  // Show/hide a secret field, and copy a field's value.
  document.addEventListener("click", function (e) {
    var reveal = e.target.closest("[data-reveal]");
    if (reveal) {
      var field = document.querySelector(reveal.getAttribute("data-reveal"));
      var shown = field.type === "text";
      field.type = shown ? "password" : "text";
      reveal.textContent = shown ? "Show" : "Hide";
      reveal.setAttribute("aria-pressed", String(!shown));
    }
    var copy = e.target.closest("[data-copy]");
    if (copy) {
      var src = document.querySelector(copy.getAttribute("data-copy"));
      var done = function () { copy.textContent = "Copied"; setTimeout(function () { copy.textContent = "Copy"; }, 1500); };
      if (navigator.clipboard) navigator.clipboard.writeText(src.value).then(done, function () {});
    }
  });

  // Message templates: typed values replace the matching [bracket]; other brackets stay. textContent only.
  var FILL = {
    name: /^(dso )?name$/i, company: /^company$/i, title: /^(exact )?title$/i, link: /^link$/i
  };
  function fillTemplates() {
    var vals = {};
    document.querySelectorAll("[data-fill]").forEach(function (i) { vals[i.getAttribute("data-fill")] = i.value.trim(); });
    document.querySelectorAll("[data-template]").forEach(function (pre) {
      if (pre.dataset.src === undefined) pre.dataset.src = pre.textContent;
      pre.textContent = pre.dataset.src.replace(/\[([^\]\n]{1,40})\]/g, function (all, inner) {
        for (var k in FILL) if (vals[k] && FILL[k].test(inner.trim())) return vals[k];
        return all;
      });
    });
  }
  document.addEventListener("input", function (e) { if (e.target.closest("[data-fill]")) fillTemplates(); });

  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-copy-template]");
    if (!btn) return;
    var pre = document.querySelector(btn.getAttribute("data-copy-template"));
    if (!pre) return;
    var done = function (msg) { btn.textContent = msg; setTimeout(function () { btn.textContent = "Copy"; }, 1500); };
    var select = function () {
      var range = document.createRange(); range.selectNodeContents(pre);
      var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
      done("Selected: press Ctrl+C");
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(pre.textContent).then(function () { done("Copied"); }, select);
    } else select();
  });

  // Ask before destructive forms.
  document.addEventListener("submit", function (e) {
    var msg = e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Live region for short confirmations ("Saved.") that screen readers announce.
  var live = document.getElementById("live");
  function announce(msg) { if (live) { live.textContent = ""; setTimeout(function () { live.textContent = msg; }, 30); } }

  function showFormError(form, html, fallback) {
    var old = form.querySelector(".form-error");
    if (old) old.remove();
    var holder = document.createElement("div");
    holder.innerHTML = html || "";
    var msg = holder.querySelector(".form-error");
    if (!msg) {
      msg = document.createElement("p");
      msg.className = "form-error"; msg.setAttribute("role", "alert");
      msg.textContent = fallback;
    }
    form.appendChild(msg);
  }

  // Fragment swap: <form data-swap="#target"> posts with fetch and replaces #target with the response HTML.
  // Errors are shown inside the form and nothing is replaced. Without JS the same form posts and redirects.
  document.addEventListener("submit", function (e) {
    var form = e.target, sel = form.getAttribute("data-swap");
    if (!sel || e.defaultPrevented || !document.querySelector(sel)) return;
    e.preventDefault();
    var btn = form.querySelector('[type="submit"]');
    if (btn) { if (btn.getAttribute("aria-busy") === "true") return; btn.setAttribute("aria-busy", "true"); }
    fetch(form.action, {
      method: (form.getAttribute("method") || "post").toUpperCase(),
      body: new FormData(form),
      headers: { "X-CSRF-Token": csrf, "X-Fragment": "1" },
      credentials: "same-origin"
    }).then(function (r) {
      return r.text().then(function (html) { return { ok: r.ok, status: r.status, html: html, fragment: r.headers.get("X-Fragment") === "1" }; });
    }).then(function (res) {
      if (!res.ok || !res.fragment) {
        showFormError(form, res.fragment ? res.html : "", "Not saved (error " + res.status + "). Reload the page and try again.");
        return;
      }
      var target = document.querySelector(sel);
      if (!target) return;
      target.outerHTML = res.html;
      var fresh = document.querySelector(sel);
      var focus = fresh && fresh.querySelector("[data-swap-focus]");
      if (focus) focus.focus();
      announce("Saved.");
    }).catch(function () {
      showFormError(form, "", "The request failed. Is engine/web.py still running?");
    }).finally(function () { if (btn && document.body.contains(btn)) btn.removeAttribute("aria-busy"); });
  });

  // Long actions (build, sweep): <form data-busy="Building…" data-busy-status="…"> inside a [data-busy-group].
  // On submit every button in the group is disabled (one build or sweep at a time), the pressed button shows the busy
  // text, and the panel's status line (and the live region) says what is happening. Without JS the form posts as usual.
  var BUSY_LIMIT = 130000;  // the server gives up after 120 s; after that the buttons come back
  document.addEventListener("submit", function (e) {
    var form = e.target, text = form.getAttribute("data-busy");
    if (!text || e.defaultPrevented) return;
    var group = form.closest("[data-busy-group]") || form;
    if (group.getAttribute("data-busy-on") === "true") { e.preventDefault(); return; }
    group.setAttribute("data-busy-on", "true");
    var btn = form.querySelector('[type="submit"]');
    if (btn) { btn.setAttribute("aria-busy", "true"); btn.dataset.idle = btn.innerHTML; btn.textContent = text; }
    var buttons = group.querySelectorAll("button");
    var panel = group.closest("section, .panel");
    var line = panel && panel.querySelector("[data-busy-status-line]");
    var status = form.getAttribute("data-busy-status") || text;
    if (line) { line.textContent = status; line.hidden = false; }
    announce(status);
    setTimeout(function () { buttons.forEach(function (b) { b.disabled = true; }); }, 0);  // after the form data is read
    setTimeout(function () {
      buttons.forEach(function (b) { b.disabled = false; });
      if (btn) { btn.removeAttribute("aria-busy"); btn.innerHTML = btn.dataset.idle; }
      group.removeAttribute("data-busy-on");
      if (line) line.textContent = "No answer yet. Reload the page to see whether it finished.";
    }, BUSY_LIMIT);
  });
  window.addEventListener("pageshow", function (ev) { if (ev.persisted && document.querySelector("[data-busy-on]")) location.reload(); });

  // Score form: the reason is required only when the decision is "Skip with reason".
  document.addEventListener("change", function (e) {
    var radio = e.target.closest('input[name="decision"]');
    if (!radio) return;
    var reason = radio.form && radio.form.querySelector('input[name="reason"]');
    if (reason) reason.required = radio.value === "skip" && radio.checked;
  });

  // Show/hide a panel: <a|button data-toggle="#id" aria-controls="id">. Links keep their href as the no-JS path.
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-toggle]");
    if (!t) return;
    var panel = document.querySelector(t.getAttribute("data-toggle"));
    if (!panel) return;
    e.preventDefault();
    var open = panel.hasAttribute("hidden");
    if (open) panel.removeAttribute("hidden"); else panel.setAttribute("hidden", "");
    document.querySelectorAll('[data-toggle="' + t.getAttribute("data-toggle") + '"][aria-expanded]').forEach(function (b) {
      b.setAttribute("aria-expanded", String(open));
    });
    if (open) {
      var first = panel.querySelector("input:checked, input:not([type=hidden]), select, textarea");
      if (first) first.focus();
    } else {
      var opener = document.querySelector('[data-toggle="' + t.getAttribute("data-toggle") + '"][aria-expanded]');
      if (opener) opener.focus();
    }
  });

  // Top-bar Links panel: the button toggles it; Escape or a click outside closes it; Copy puts one value on the clipboard.
  var linksBtn = document.querySelector("[data-links-toggle]");
  var linksPanel = linksBtn && document.getElementById(linksBtn.getAttribute("aria-controls"));
  function setLinks(open, refocus) {
    if (!linksPanel) return;
    if (open) linksPanel.removeAttribute("hidden"); else linksPanel.setAttribute("hidden", "");
    linksBtn.setAttribute("aria-expanded", String(open));
    if (open) { var first = linksPanel.querySelector("a, button"); if (first) first.focus(); }
    else if (refocus) linksBtn.focus();
  }
  if (linksPanel) {
    linksBtn.addEventListener("click", function () { setLinks(linksPanel.hasAttribute("hidden"), true); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !linksPanel.hasAttribute("hidden")) setLinks(false, true);
    });
    document.addEventListener("click", function (e) {
      if (!linksPanel.hasAttribute("hidden") && !e.target.closest(".links-menu")) setLinks(false, false);
    });
    linksPanel.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-link-copy]");
      if (!btn) return;
      var label = btn.getAttribute("data-link-label") || "link";
      var value = btn.getAttribute("data-link-copy");
      var shown = function (msg) { btn.textContent = msg; setTimeout(function () { btn.textContent = "Copy"; }, 1500); };
      var fallback = function () {
        var a = btn.parentNode.querySelector(".links-value");
        var range = document.createRange(); range.selectNodeContents(a);
        var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
        shown("Press Ctrl+C"); announce(label + " selected. Press Ctrl+C to copy.");
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(value).then(function () { shown("Copied"); announce("Copied " + label); }, fallback);
      } else fallback();
    });
  }

  // Bulk selection: a header checkbox ticks every box of that name; the bar shows how many are ticked.
  function bulkUpdate() {
    var bar = document.querySelector("[data-bulk-count]");
    var btn = document.querySelector("[data-bulk-submit]");
    if (!bar || !btn) return;
    var n = document.querySelectorAll('input[name="ids"][form="bulk"]:checked').length;
    if (!bar.dataset.initial) bar.dataset.initial = bar.textContent;
    bar.textContent = n ? n + " selected." : bar.dataset.initial;
    btn.disabled = n === 0;
  }
  document.addEventListener("change", function (e) {
    var all = e.target.closest("[data-select-all]");
    if (all) {
      document.querySelectorAll('input[name="' + all.getAttribute("data-select-all") + '"][form="bulk"]').forEach(function (c) {
        c.checked = all.checked;
      });
    }
    if (all || (e.target.name === "ids" && e.target.getAttribute("form") === "bulk")) bulkUpdate();
  });
  bulkUpdate();

  window.cc = { csrf: csrf };
})();
