// Hadith explorer, daily hadith, source versions, and QuranEnc error report.
import { openShareCard } from "./share-card.js";

const API = "/api/v1";
const results = document.querySelector("#hadith-results");
const statusNode = document.querySelector("#search-status");
const searchForm = document.querySelector("#hadith-search");
const queryInput = document.querySelector("#hadith-q");
const topicChips = document.querySelector("#topic-chips");
const dailyNode = document.querySelector("#daily-hadith");
const sourceInfo = document.querySelector("#source-info");
const translationsList = document.querySelector("#translations-list");
const reportForm = document.querySelector("#report-form");
const reportStatus = document.querySelector("#report-status");

let activeTopic = "";

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function hadithCard(item) {
  const card = make("article", "stack-sm");
  if (item.title) card.append(make("h3", "title-md", item.title));
  if (item.arabic_text) {
    const ar = make("p", "arabic", item.arabic_text);
    ar.lang = "ar";
    ar.dir = "rtl";
    card.append(ar);
  }
  card.append(make("p", "body-md", item.text || ""));
  if (item.arabic_explanation) {
    const details = document.createElement("details");
    const arabicExplanation = make("p", "", item.arabic_explanation);
    arabicExplanation.lang = "ar";
    arabicExplanation.dir = "rtl";
    details.append(make("summary", "", "Penjelasan Arab"), arabicExplanation);
    card.append(details);
  }
  if (item.explanation) {
    const details = document.createElement("details");
    details.append(make("summary", "", "Penjelasan HadeethEnc"), make("p", "", item.explanation));
    card.append(details);
  }
  const meta = [];
  if (item.grade) meta.push(item.grade);
  if (item.attribution) meta.push(item.attribution);
  meta.push(item.source_status || "Sumber: HadeethEnc.com");
  card.append(make("small", "meta", meta.join(" · ")));
  if (item.source_url) {
    const link = make("a", "meta", "Buka di HadeethEnc.com");
    link.href = item.source_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute(
      "aria-label",
      "Buka di HadeethEnc.com: " + (item.title || "hadis ini"),
    );
    card.append(link);
  }
  const attribution = [item.source_status || "Sumber: HadeethEnc.com", item.grade]
    .filter(Boolean)
    .join(" · ");
  const share = make("button", "btn btn-secondary btn-sm", "Bagikan");
  share.type = "button";
  share.setAttribute("aria-label", "Bagikan " + (item.title || "hadis ini"));
  share.addEventListener("click", () =>
    openShareCard(
      {
        kind: "hadith",
        filename: `hadis-${item.hadith_id}`,
        label: item.title || "Hadis",
        arabic: item.arabic_text || "",
        text: item.text || "",
        attribution,
        sourceUrl: item.source_url || "https://hadeethenc.com",
        caption:
          `${item.title ? item.title + "\n\n" : ""}${item.text || ""}\n\n` +
          `${attribution}\nSumber: ${item.source_url || "https://hadeethenc.com"}\n\n` +
          `Qalbu: ${window.location.origin}`,
      },
      share,
    ),
  );
  card.append(share);
  return card;
}

function showDailyError(message) {
  const wrap = make("div", "stack-sm");
  wrap.append(make("p", "body-sm muted", message));
  const retry = make("button", "btn btn-secondary btn-sm", "Coba lagi");
  retry.type = "button";
  retry.addEventListener("click", loadDaily);
  wrap.append(retry);
  dailyNode.replaceChildren(wrap);
}

async function loadDaily() {
  dailyNode.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(`${API}/hadith/daily`);
    if (!response.ok) throw new Error("Hadis harian belum tersedia.");
    const data = await response.json();
    dailyNode.replaceChildren(hadithCard(data.hadith));
  } catch (error) {
    showDailyError(error.message);
  } finally {
    dailyNode.setAttribute("aria-busy", "false");
  }
}

async function searchHadith() {
  const params = new URLSearchParams();
  const query = queryInput.value.trim();
  if (query) params.set("q", query);
  if (activeTopic) params.set("topic", activeTopic);
  statusNode.textContent = "Mencari hadis…";
  results.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(`${API}/hadith?${params}`);
    if (!response.ok) throw new Error("Pencarian gagal. Coba lagi.");
    const data = await response.json();
    if (!activeTopic && !data.topics.length) return;
    results.replaceChildren(...data.hadiths.map(hadithCard));
    statusNode.textContent =
      data.hadiths.length +
      " hadis ditemukan · Sumber: HadeethEnc.com";
    if (!data.hadiths.length) {
      results.append(
        make(
          "p",
          "body-sm muted",
          "Belum ada hadis yang cocok. Coba kata kunci lain.",
        ),
      );
    }
  } catch (error) {
    statusNode.textContent = error.message;
    results.replaceChildren();
  } finally {
    results.setAttribute("aria-busy", "false");
  }
}

async function loadVersions() {
  try {
    const response = await fetch(`${API}/islamhouse/versions`);
    if (!response.ok) throw new Error("Informasi sumber belum tersedia.");
    const data = await response.json();
    const active = data.active || {};
    sourceInfo.textContent =
      `${active.source_status || "Sumber aktif"} · korpus ${active.corpus || "-"}` +
      (active.translation_name
        ? ` · ${active.translation_name} (versi ${active.translation_version || "-"})`
        : "") +
      ` · hadis tersimpan: ${data.hadeethenc.hadith_count}`;
    translationsList.replaceChildren(
      make("p", "body-sm", "Terjemahan QuranEnc bahasa Indonesia:"),
      ...data.quranenc_translations.map((item) =>
        make("p", "body-sm muted", `${item.title} (versi ${item.version}) · key ${item.key}`),
      ),
    );
  } catch (error) {
    sourceInfo.textContent = error.message;
  }
}

topicChips.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-topic]");
  if (!button) return;
  activeTopic = activeTopic === button.dataset.topic ? "" : button.dataset.topic;
  topicChips.querySelectorAll("button").forEach((item) => {
    item.setAttribute("aria-pressed", String(item.dataset.topic === activeTopic));
  });
  searchHadith();
});

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  searchHadith();
});

reportForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  reportStatus.textContent = "Mengirim laporan…";
  try {
    const payload = {
      sura: Number(document.querySelector("#report-sura").value),
      aya: Number(document.querySelector("#report-aya").value),
      note: document.querySelector("#report-note").value.trim(),
    };
    const response = await fetch(`${API}/islamhouse/report`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) throw new Error("Laporan gagal dikirim.");
    reportStatus.textContent = "Laporan terkirim ke QuranEnc.com.";
    reportForm.reset();
  } catch (error) {
    reportStatus.textContent = error.message;
  }
});

async function init() {
  loadDaily();
  loadVersions();
  try {
    const response = await fetch(`${API}/hadith?limit=1`);
    if (response.ok) {
      const data = await response.json();
      data.topics.forEach((topic) => {
        const button = make("button", "chip", topic);
        button.type = "button";
        button.dataset.topic = topic;
        button.setAttribute("aria-pressed", "false");
        topicChips.append(button);
      });
    }
  } catch {
    // Topic chips are optional; search still works.
  }
  searchHadith();
}

init();
