// Apply the saved display theme and wire the settings toggles.

const STORAGE_KEY = "qalbu.theme.v1";

function preferredTheme() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // Storage can be unavailable in private browsing; keep the light default.
  }
  return "light";
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // The theme still applies for this page view.
  }
  syncControls(theme);
}

function syncControls(theme) {
  const light = document.querySelector("#theme-light-btn");
  const dark = document.querySelector("#theme-dark-btn");
  if (!light || !dark) return;
  light.setAttribute("aria-pressed", String(theme === "light"));
  dark.setAttribute("aria-pressed", String(theme === "dark"));
  light.classList.toggle("active", theme === "light");
  dark.classList.toggle("active", theme === "dark");
}

function init() {
  const theme = preferredTheme();
  document.documentElement.dataset.theme = theme;
  syncControls(theme);

  const light = document.querySelector("#theme-light-btn");
  const dark = document.querySelector("#theme-dark-btn");
  const toast = document.querySelector("#settings-toast");

  function announce(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.hidden = false;
    clearTimeout(announce.timer);
    announce.timer = setTimeout(() => {
      toast.hidden = true;
    }, 2200);
  }

  light?.addEventListener("click", () => {
    applyTheme("light");
    announce("Mode terang diaktifkan.");
  });

  dark?.addEventListener("click", () => {
    applyTheme("dark");
    announce("Mode gelap diaktifkan.");
  });
}

init();
