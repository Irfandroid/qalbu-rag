// Home: one writing field that hands the text to a fresh result session.

const DRAFT_KEY = "qalbu.reflection-draft.v1";

const form = document.querySelector("#home-form");
const input = document.querySelector("#reflection-input");
const error = document.querySelector("#reflection-error");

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

function startReflection() {
  if (!input) return;
  const text = input.value.trim();
  if (!text) {
    showError("Tulis dulu apa yang terasa.");
    return;
  }
  try {
    sessionStorage.setItem(DRAFT_KEY, text);
  } catch {
    // If session storage is unavailable, the result page still opens without a draft.
  }
  window.location.assign("/chat?new=1&draft=1&autosend=1");
}

if (form && input) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    startReflection();
  });
  input.addEventListener("input", clearError);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      startReflection();
    }
  });
}
