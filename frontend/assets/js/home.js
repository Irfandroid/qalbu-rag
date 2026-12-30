// Home reflection composer: date label, character count, prompt chips, and draft handoff.

const MAX_CHARS = 1500;
const DRAFT_KEY = "qalbu.reflection-draft.v1";

const input = document.querySelector("#reflection-input");
const count = document.querySelector("#char-count");
const error = document.querySelector("#reflection-error");
const startButton = document.querySelector("#start-reflection-btn");
const dateLabel = document.querySelector("#today-label");

function updateCount() {
  if (input && count) {
    count.textContent = input.value.length + " / " + MAX_CHARS + " karakter";
  }
}

function clearError() {
  if (!error || !input) return;
  error.hidden = true;
  input.removeAttribute("aria-invalid");
}

function showError(message) {
  if (!error || !input) return;
  error.textContent = message;
  error.hidden = false;
  input.setAttribute("aria-invalid", "true");
  input.focus();
}

function startReflection(autosend = false) {
  const text = input.value.trim();
  if (!text) {
    showError("Tuliskan dulu apa yang sedang kamu rasakan.");
    return;
  }
  try {
    sessionStorage.setItem(DRAFT_KEY, text);
  } catch {
    // If session storage is unavailable, chat still opens with an empty composer.
  }
  window.location.assign(
    "/chat?new=1&draft=1" + (autosend ? "&autosend=1" : ""),
  );
}

if (dateLabel) {
  dateLabel.textContent = new Intl.DateTimeFormat("id-ID", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "Asia/Jakarta",
  }).format(new Date());
}

if (input && count && startButton) {
  input.addEventListener("input", () => {
    updateCount();
    clearError();
  });
  document.querySelectorAll(".prompt-chip").forEach((button) => {
    button.addEventListener("click", () => {
      input.value = button.dataset.prompt || button.textContent.trim();
      updateCount();
      clearError();
      startReflection(true);
    });
  });
  startButton.addEventListener("click", (event) => {
    event.preventDefault();
    startReflection();
  });
  updateCount();
}
