// Synchronous pre-paint theme resolver (prevents flash of wrong theme / FOUC)
(function () {
  try {
    var saved = localStorage.getItem("fryday_theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.dataset.theme = saved;
    } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
      document.documentElement.dataset.theme = "light";
    } else {
      document.documentElement.dataset.theme = "dark";
    }
  } catch (e) {
    document.documentElement.dataset.theme = "dark";
  }
})();
