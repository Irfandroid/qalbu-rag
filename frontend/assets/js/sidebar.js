// Hidden sidebar drawer: focus handling, Escape/backdrop close, inert when closed.

const app = document.querySelector(".app-shell");
const contentShell = document.querySelector(".content-shell");
const sidebar = document.querySelector("#sidebar");
const toggle = document.querySelector("#sidebar-toggle");
const closeButton = document.querySelector("#sidebar-close");
const backdrop = document.querySelector("#sidebar-backdrop");

if (app && sidebar && toggle && closeButton && backdrop) {
  const focusableSelector =
    'a[href], button:not([disabled]):not([hidden]), summary, input, select, textarea';
  let lastFocused = null;

  function isOpen() {
    return app.classList.contains("sidebar-open");
  }

  function syncInert(open) {
    sidebar.inert = !open;
    sidebar.setAttribute("aria-hidden", String(!open));
  }

  function setOpen(open) {
    if (open) lastFocused = document.activeElement;
    app.classList.toggle("sidebar-open", open);
    document.body.classList.toggle("drawer-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Tutup menu" : "Buka menu");
    backdrop.hidden = !open;
    syncInert(open);
    if (contentShell) contentShell.inert = open;
    if (open) {
      closeButton.focus();
    } else if (lastFocused instanceof HTMLElement && lastFocused.isConnected) {
      lastFocused.focus();
    }
  }

  syncInert(false);

  function trapTab(event) {
    if (!isOpen() || event.key !== "Tab") return;
    const focusable = [...sidebar.querySelectorAll(focusableSelector)].filter(
      (node) => node.getClientRects().length > 0,
    );
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  toggle.addEventListener("click", () => setOpen(!isOpen()));
  closeButton.addEventListener("click", () => setOpen(false));
  backdrop.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && isOpen()) {
      event.preventDefault();
      setOpen(false);
      return;
    }
    trapTab(event);
  });
  sidebar.addEventListener("click", (event) => {
    const target = event.target.closest("a, button");
    if (!target || target === closeButton) return;
    setTimeout(() => {
      if (isOpen()) setOpen(false);
    }, 0);
  });
}
