// Mobile sidebar drawer with focus handling and Escape/backdrop close.

const app = document.querySelector(".app-shell");
const sidebar = document.querySelector("#sidebar");
const toggle = document.querySelector("#sidebar-toggle");
const closeButton = document.querySelector("#sidebar-close");
const backdrop = document.querySelector("#sidebar-backdrop");
const mobileQuery = window.matchMedia("(max-width: 767px)");

if (app && sidebar && toggle && closeButton && backdrop) {
  const focusableSelector =
    'a[href], button:not([disabled]):not([hidden]), summary, input, select, textarea';
  let lastFocused = null;

  function isOpen() {
    return app.classList.contains("sidebar-open");
  }

  function syncInert(open) {
    const hiddenOnMobile = mobileQuery.matches && !open;
    sidebar.inert = hiddenOnMobile;
    if (hiddenOnMobile) sidebar.setAttribute("aria-hidden", "true");
    else sidebar.removeAttribute("aria-hidden");
  }

  function setOpen(open) {
    app.classList.toggle("sidebar-open", open);
    document.body.classList.toggle("drawer-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Tutup navigasi" : "Buka navigasi");
    backdrop.hidden = !open;
    syncInert(open);
    if (open) {
      lastFocused = document.activeElement;
      closeButton.focus();
    } else if (
      lastFocused instanceof HTMLElement &&
      app.contains(lastFocused)
    ) {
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
  mobileQuery.addEventListener("change", (event) => {
    if (!event.matches && isOpen()) setOpen(false);
    syncInert(isOpen());
  });
}
