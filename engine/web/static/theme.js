// Runs before first paint: apply a saved light/dark choice (default follows the system).
(function () {
  try {
    var t = localStorage.getItem("cc-theme");
    if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
  } catch (e) { /* storage blocked: follow the system theme */ }
})();
