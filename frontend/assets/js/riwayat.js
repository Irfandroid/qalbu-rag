// Riwayat Refleksi: search, open, and delete local browser sessions.

const STORAGE_KEY = "qalbu.chat-history.v1";
const MAX_SESSIONS = 12;

const list = document.querySelector("#history-page-list");
const empty = document.querySelector("#empty-state");
const emptyTitle = document.querySelector("#empty-title");
const emptyCopy = document.querySelector("#empty-copy");
const search = document.querySelector("#history-search");
const count = document.querySelector("#history-count");
const modal = document.querySelector("#delete-modal");
const cancelDelete = document.querySelector("#cancel-delete");
const confirmDelete = document.querySelector("#confirm-delete");
const toast = document.querySelector("#riwayat-toast");

let pendingId = "";
let deleteTrigger = null;

function announce(message) {
  if (!toast) return;
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(announce.timer);
  announce.timer = setTimeout(() => {
    toast.hidden = true;
  }, 2200);
}

function readSessions() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]")
      .filter((item) => item && item.id && typeof item.html === "string")
      .slice(0, MAX_SESSIONS)
      .sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
  } catch {
    return [];
  }
}

function saveSessions(items) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(0, MAX_SESSIONS)));
    window.dispatchEvent(new Event("storage"));
  } catch {
    announce("Riwayat lokal tidak dapat diperbarui di browser ini.");
  }
}

function describe(item) {
  const template = document.createElement("template");
  template.innerHTML = item.html || "";
  const user = template.content.querySelector(".message-row.user .bubble p");
  const source = template.content.querySelector(
    ".message-row.assistant .evidence-head span, .message-row.assistant .reference span",
  );
  const title = (item.title || user?.textContent || "Sesi refleksi")
    .replace(/\s+/g, " ")
    .trim();
  const snippet = (user?.textContent || "")
    .replace(/\s+/g, " ")
    .trim();
  const reference = (item.referenceLabel || source?.textContent || "").trim();
  const date = item.updatedAt
    ? new Intl.DateTimeFormat("id-ID", {
        day: "numeric",
        month: "long",
        year: "numeric",
        timeZone: "Asia/Jakarta",
      }).format(new Date(item.updatedAt))
    : "";
  return { ...item, title, snippet, reference, date };
}

function buildCard(entry) {
  const card = document.createElement("article");
  card.className = "history-card";

  const link = document.createElement("a");
  link.className = "history-card-link";
  link.href = "/chat?session=" + encodeURIComponent(entry.id);

  const title = document.createElement("h2");
  title.className = "history-card-title";
  title.textContent = entry.title || "Sesi refleksi";

  const snippet = document.createElement("p");
  snippet.className = "history-card-snippet";
  snippet.textContent = entry.snippet || "Buka sesi untuk melihat percakapan.";

  const meta = document.createElement("div");
  meta.className = "history-card-meta";
  if (entry.date) {
    const date = document.createElement("span");
    date.textContent = entry.date;
    meta.append(date);
  }
  if (entry.reference) {
    if (entry.date) {
      const dot = document.createElement("span");
      dot.setAttribute("aria-hidden", "true");
      dot.textContent = "•";
      meta.append(dot);
    }
    const reference = document.createElement("span");
    reference.className = "reference-pill";
    reference.textContent = entry.reference;
    meta.append(reference);
  }
  link.append(title, snippet, meta);

  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "history-delete";
  remove.setAttribute("aria-label", "Hapus sesi " + (entry.title || "refleksi"));
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "/assets/icons.svg#i-trash");
  svg.append(use);
  remove.append(svg);
  remove.addEventListener("click", () => askDelete(entry.id, remove));

  card.append(link, remove);
  return card;
}

function render() {
  const all = readSessions();
  const query = (search?.value || "").trim().toLowerCase();
  const entries = all
    .map(describe)
    .filter((entry) => {
      if (!query) return true;
      return [entry.title, entry.snippet, entry.reference, entry.date]
        .join(" ")
        .toLowerCase()
        .includes(query);
    });

  list.replaceChildren(...entries.map(buildCard));
  if (count) {
    count.textContent = entries.length + " dari " + all.length + " sesi";
  }

  empty.hidden = entries.length > 0;
  if (!entries.length) {
    if (all.length) {
      emptyTitle.textContent = "Tidak ada riwayat yang cocok";
      emptyCopy.textContent = "Coba kata kunci lain, atau mulai refleksi baru untuk menuliskan pikiranmu.";
    } else {
      emptyTitle.textContent = "Belum ada catatan refleksi";
      emptyCopy.textContent = "Ruang ini siap menemanimu kapan pun kamu ingin menuliskan pikiran dan mencari ketenangan.";
    }
  }
}

function askDelete(id, trigger) {
  pendingId = id;
  deleteTrigger = trigger;
  if (modal?.showModal) modal.showModal();
  else if (window.confirm("Hapus sesi refleksi ini?")) removePending();
}

function removePending() {
  if (!pendingId) return;
  saveSessions(readSessions().filter((item) => item.id !== pendingId));
  pendingId = "";
  render();
  announce("Sesi refleksi dihapus.");
}

if (modal) {
  cancelDelete?.addEventListener("click", () => modal.close());
  confirmDelete?.addEventListener("click", () => {
    removePending();
    modal.close();
  });
  modal?.addEventListener("close", () => {
    const trigger = deleteTrigger;
    pendingId = "";
    deleteTrigger = null;
    if (trigger?.isConnected) trigger.focus();
    else search?.focus();
  });
}

search?.addEventListener("input", render);
render();
