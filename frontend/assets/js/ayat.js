// Ayat page: date label and handoff from the daily verse into a new reflection draft.

const DRAFT_KEY = "qalbu.reflection-draft.v1";
const dateLabel = document.querySelector("#ayat-date");
const reflectLink = document.querySelector("#reflect-daily");

if (dateLabel) {
  dateLabel.textContent = new Intl.DateTimeFormat("id-ID", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "Asia/Jakarta",
  }).format(new Date());
}

reflectLink?.addEventListener("click", (event) => {
  const reference = document
    .querySelector("#daily-verse .daily-reference")
    ?.textContent?.trim();
  if (!reference) return;
  event.preventDefault();
  try {
    sessionStorage.setItem(
      DRAFT_KEY,
      "Aku ingin merenungkan ayat " + reference + ". ",
    );
  } catch {
    // Fallback: open a fresh chat without a prefilled draft.
  }
  window.location.assign("/chat?new=1&draft=1");
});
