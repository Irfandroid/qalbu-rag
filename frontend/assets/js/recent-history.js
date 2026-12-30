// Read-only recent sessions for sidebars outside the chat page.

const STORAGE_KEY = "qalbu.chat-history.v1";
const MAX_RECENT = 2;

const list = document.querySelector("#history-list");

function safeText(value, fallback) {
  const text = (value || "").replace(/\s+/g, " ").trim();
  return text || fallback;
}

function parseSession(item) {
  const template = document.createElement("template");
  template.innerHTML = item.html || "";
  const firstUser = template.content.querySelector(".message-row.user .bubble p");
  const reference = template.content.querySelector(
    ".evidence-head span, .reference span",
  );
  const title = safeText(item.title || firstUser?.textContent, "Sesi refleksi");
  const referenceLabel = safeText(reference?.textContent, "");
  return { ...item, title, referenceLabel };
}

function render() {
  if (!list) return;
  let sessions = [];
  try {
    sessions = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]")
      .filter((item) => item && item.id && typeof item.html === "string")
      .sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0))
      .slice(0, MAX_RECENT)
      .map(parseSession);
  } catch {
    sessions = [];
  }

  list.replaceChildren();
  if (!sessions.length) {
    const empty = document.createElement("p");
    empty.className = "sidebar-empty";
    empty.textContent = "Belum ada refleksi tersimpan.";
    list.append(empty);
    return;
  }

  for (const item of sessions) {
    const link = document.createElement("a");
    link.className = "sidebar-recent-link";
    link.href = "/chat?session=" + encodeURIComponent(item.id);

    const title = document.createElement("span");
    title.className = "sidebar-recent-title";
    title.textContent = item.title;

    const meta = document.createElement("span");
    meta.className = "sidebar-recent-meta";
    const date = item.updatedAt
      ? new Intl.DateTimeFormat("id-ID", {
          day: "numeric",
          month: "short",
          timeZone: "Asia/Jakarta",
        }).format(new Date(item.updatedAt))
      : "";
    meta.textContent = [date, item.referenceLabel].filter(Boolean).join(" · ");

    link.append(title, meta);
    list.append(link);
  }
}

render();
window.addEventListener("storage", render);
window.addEventListener("pageshow", render);
