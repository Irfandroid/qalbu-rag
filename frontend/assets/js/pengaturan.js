// Settings: clear local reflection history after confirmation.

const STORAGE_KEY = "qalbu.chat-history.v1";

const clearButton = document.querySelector("#clear-data-btn");
const modal = document.querySelector("#clear-modal");
const cancelClear = document.querySelector("#cancel-clear");
const confirmClear = document.querySelector("#confirm-clear");
const toast = document.querySelector("#settings-toast");
let clearTrigger = null;

function announce(message) {
  if (!toast) return;
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(announce.timer);
  announce.timer = setTimeout(() => {
    toast.hidden = true;
  }, 2400);
}

function clearHistory() {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    announce("Penyimpanan lokal tidak dapat diakses di browser ini.");
    return;
  }
  window.dispatchEvent(new Event("storage"));
  announce("Seluruh riwayat lokal berhasil dihapus.");
}

clearButton?.addEventListener("click", () => {
  clearTrigger = clearButton;
  if (modal?.showModal) modal.showModal();
  else if (window.confirm("Hapus seluruh riwayat refleksi lokal?")) clearHistory();
});
cancelClear?.addEventListener("click", () => modal?.close());
confirmClear?.addEventListener("click", () => {
  clearHistory();
  modal?.close();
});
modal?.addEventListener("close", () => {
  clearTrigger?.focus();
  clearTrigger = null;
});
