// Chat form: submit reflections, stream events, and render the result.

import { createChatRenderer } from "./chat-render.js";
import { consumeSSE } from "./sse.js";

const MIN_COMPOSER_HEIGHT = 44;
const MAX_COMPOSER_HEIGHT = 150;
const NETWORK_ERROR_MESSAGE =
  "Koneksi ke Qalbu terputus. Periksa jaringan lalu coba lagi.";
const GENERIC_ERROR_MESSAGE = "Terjadi kendala. Coba lagi.";
const EMPTY_RESULT_MESSAGE = "Refleksi belum tersedia. Coba lagi.";
const MAX_CHARS = 1500;
const MAX_HISTORY_MESSAGES = 6;
const MAX_HISTORY_CHARS = 1500;
const DRAFT_KEY = "qalbu.reflection-draft.v1";

const form = document.querySelector("#chat-form");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const result = document.querySelector("#result");
const conversation = document.querySelector("#conversation");
const charCount = document.querySelector("#char-count");
const newChatButtons = document.querySelectorAll("#new-chat, #new-chat-sidebar");

let lastMessage = "";
let submitting = false;

const renderer = createChatRenderer({
  result,
  conversation,
  onRetry: () => submit(lastMessage),
});

function resizeComposer() {
  message.style.height = "auto";
  message.style.height =
    Math.min(
      MAX_COMPOSER_HEIGHT,
      Math.max(MIN_COMPOSER_HEIGHT, message.scrollHeight),
    ) + "px";
}

function updateComposerState() {
  if (charCount) charCount.textContent = message.value.length + "/" + MAX_CHARS;
  send.disabled = submitting || message.disabled || !message.value.trim();
}

function conversationHistory() {
  const items = [];
  conversation
    .querySelectorAll(".message-row.user, .message-row.assistant")
    .forEach((row) => {
      const isUser = row.classList.contains("user");
      const node = isUser
        ? row.querySelector(".bubble p")
        : row.querySelector(".reflection-text");
      const content = (node?.textContent || "").trim();
      if (!content) return;
      items.push({
        role: isUser ? "user" : "assistant",
        content: content.slice(0, MAX_HISTORY_CHARS),
      });
    });
  return items.slice(-MAX_HISTORY_MESSAGES);
}

function handleStreamEvent(event, data, markSettled) {
  if (event === "response") {
    renderer.renderResponse(data);
    markSettled();
  } else if (event === "crisis") {
    renderer.renderCrisis(data);
    markSettled();
  } else if (event === "error") {
    renderer.renderError(data.message || GENERIC_ERROR_MESSAGE);
    markSettled();
  } else if (event === "done") {
    renderer.renderError(EMPTY_RESULT_MESSAGE);
    markSettled();
  }
}

async function submit(value) {
  const text = (value || message.value).trim();
  if (!text) return;
  try {
    sessionStorage.removeItem(DRAFT_KEY);
  } catch {
    // Draft handoff is optional.
  }

  let settled = false;
  const markSettled = () => {
    settled = true;
  };
  lastMessage = text;
  const history = conversationHistory();
  message.value = "";
  resizeComposer();
  submitting = true;
  form.dataset.busy = "true";
  newChatButtons.forEach((button) => (button.disabled = true));
  updateComposerState();
  renderer.addUser(text);
  renderer.showLoading();

  try {
    const response = await fetch("/api/v1/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify({ message: text, history }),
    });
    if (response.status === 401) {
      const next = window.location.pathname + window.location.search;
      window.location.assign(
        `/api/v1/auth/google/start?next=${encodeURIComponent(next)}`,
      );
      return;
    }
    await consumeSSE(response, (event, data) => {
      if (event === "done" && settled) return;
      handleStreamEvent(event, data, markSettled);
    });
    if (!settled) renderer.renderError(GENERIC_ERROR_MESSAGE);
  } catch (error) {
    renderer.renderError(
      error instanceof TypeError
        ? NETWORK_ERROR_MESSAGE
        : error.message || GENERIC_ERROR_MESSAGE,
    );
  } finally {
    submitting = false;
    delete form.dataset.busy;
    newChatButtons.forEach((button) => (button.disabled = false));
    updateComposerState();
    if (!document.activeElement?.closest?.(".bubble.crisis")) message.focus();
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  submit();
});

message.addEventListener("input", () => {
  resizeComposer();
  updateComposerState();
});
message.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!send.disabled) submit();
  }
});

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    const text = button.textContent.trim();
    message.value = text;
    resizeComposer();
    updateComposerState();
    submit(text);
  });
});

try {
  const draft = sessionStorage.getItem(DRAFT_KEY);
  if (draft) message.value = draft;
} catch {
  // Draft handoff is optional; the composer still works without storage.
}

resizeComposer();
updateComposerState();
function autosendDraft() {
  if (!submitting && document.body.dataset.autosend === "1" && message.value.trim()) {
    submit(message.value);
  }
}
if (document.readyState === "complete") autosendDraft();
else window.addEventListener("load", autosendDraft, { once: true });
