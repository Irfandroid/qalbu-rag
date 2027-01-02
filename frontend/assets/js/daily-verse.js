// Daily verse card: load verse of the day, enrich with Arabic text, rotate at Jakarta midnight.

import { openShareCard } from "./share-card.js";

const ENDPOINT = "/api/v1/dataset/verse-of-day";
const DETAIL_ENDPOINT = "/api/v1/dataset/verses/";
const JAKARTA_OFFSET_MS = 7 * 60 * 60 * 1000;
const MIN_ROTATION_DELAY_MS = 1000;
const MISSING_SURAH_NAME = /^Surah\s+\d+$/i;

const state = document.querySelector("#daily-verse");
let rotationTimer;

function icon(id) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "/assets/icons.svg#" + id);
  svg.append(use);
  return svg;
}

function text(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = value;
  return node;
}

function scheduleRotation() {
  clearTimeout(rotationTimer);
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Jakarta",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  })
    .formatToParts(new Date())
    .reduce((result, item) => {
      result[item.type] = item.value;
      return result;
    }, {});
  const tomorrow =
    Date.UTC(
      Number(parts.year),
      Number(parts.month) - 1,
      Number(parts.day) + 1,
    ) - JAKARTA_OFFSET_MS;
  rotationTimer = setTimeout(
    load,
    Math.max(
      MIN_ROTATION_DELAY_MS,
      tomorrow - Date.now() + MIN_ROTATION_DELAY_MS,
    ),
  );
}

function referenceLabel(data) {
  const name =
    data.surah_name && !MISSING_SURAH_NAME.test(data.surah_name)
      ? data.surah_name
      : "";
  return (
    "QS. " +
    (name ? name + " " : "") +
    "(" +
    data.surah_number +
    "): " +
    data.ayah_number
  );
}

function sourceLabel(data, detail) {
  const status = (
    data.source_status ||
    detail?.source_status ||
    ""
  ).toLowerCase();
  const official =
    (status.includes("kemenag") || status.includes("kementerian agama")) &&
    !status.includes("bukan") &&
    !status.includes("komunitas");
  return official ? "Terjemahan Kemenag RI" : "Terjemahan sumber";
}

function resetCard() {
  state.className = "card daily-card";
  if (document.body.dataset.page === "ayat") {
    state.classList.add("daily-card-lg");
  }
}

function render(data, detail) {
  resetCard();
  state.setAttribute("aria-busy", "false");
  state.replaceChildren();

  const head = document.createElement("header");
  head.className = "daily-head";
  const label = document.createElement("div");
  label.className = "daily-label";
  const heading = text("h2", "", "Ayat Hari Ini");
  heading.id = "daily-verse-title";
  label.append(heading);
  head.append(label, text("span", "daily-reference", referenceLabel(data)));

  const arabic = text(
    "p",
    "arabic daily-arabic",
    detail?.arabic_text || "Teks Arab belum tersedia pada sumber ini.",
  );
  arabic.lang = "ar";
  arabic.dir = "rtl";

  const translation = text(
    "p",
    "daily-translation",
    data.translation || "Terjemahan belum tersedia.",
  );

  const footer = document.createElement("footer");
  footer.className = "daily-foot";
  const meta = document.createElement("div");
  meta.className = "daily-foot-meta";
  const translationLabel = sourceLabel(data, detail);
  const sourceStatus =
    data.source_status || detail?.source_status || "Status sumber belum tersedia";
  meta.append(
    text("span", "label-sm muted", translationLabel),
    text("span", "daily-status", sourceStatus),
  );

  const link = document.createElement("a");
  link.className = "daily-link";
  link.href = data.detail_url;
  link.append(
    text("span", "", "Baca ayat dan tafsir"),
    icon("i-arrow-right"),
  );
  const metadata = detail?.metadata || {};
  const version = metadata.translation_version
    ? ` (versi ${metadata.translation_version})`
    : "";
  const attribution =
    sourceStatus +
    (metadata.translation_name
      ? ` · ${metadata.translation_name}${version}`
      : "");
  const sourceUrl =
    metadata.source_url || metadata.source_provider === "quranenc"
      ? metadata.source_url || "https://quranenc.com"
      : window.location.origin + (data.detail_url || "/ayat");
  const share = document.createElement("button");
  share.type = "button";
  share.className = "btn btn-secondary btn-sm";
  share.textContent = "Bagikan";
  share.setAttribute("aria-label", "Bagikan " + referenceLabel(data));
  share.addEventListener("click", () =>
    openShareCard(
      {
        kind: "quran",
        filename: `ayat-${data.surah_number}-${data.ayah_number}`,
        label: referenceLabel(data),
        arabic: detail?.arabic_text || "",
        text: data.translation || "",
        attribution,
        sourceUrl,
        caption:
          `${referenceLabel(data)}\n\n${data.translation || ""}\n\n` +
          `${attribution}\nSumber: ${sourceUrl}\n\nQalbu: ${window.location.origin}`,
      },
      share,
    ),
  );
  footer.append(meta, share, link);

  state.append(head, arabic, translation);

  if (document.body.dataset.page === "ayat" && detail?.tafsir) {
    const tafsir = document.createElement("details");
    tafsir.className = "daily-tafsir";
    tafsir.append(text("summary", "", "Baca tafsir sumber"));
    tafsir.append(text("p", "", detail.tafsir));
    state.append(tafsir);
  }

  state.append(footer);
  scheduleRotation();
}

function renderError() {
  resetCard();
  state.setAttribute("aria-busy", "false");
  state.replaceChildren();

  const head = document.createElement("header");
  head.className = "daily-head";
  const label = document.createElement("div");
  label.className = "daily-label";
  const heading = text("h2", "", "Ayat Hari Ini");
  heading.id = "daily-verse-title";
  label.append(heading);
  head.append(label);

  const row = document.createElement("p");
  row.className = "daily-state";
  row.append(document.createTextNode("Ayat hari ini belum dapat dimuat."));
  const retry = document.createElement("button");
  retry.type = "button";
  retry.className = "btn btn-secondary btn-sm daily-retry";
  retry.textContent = "Coba lagi";
  retry.onclick = load;
  row.append(retry);

  state.append(head, row);
}

async function loadDetail(data) {
  try {
    const response = await fetch(
      DETAIL_ENDPOINT + data.surah_number + "/" + data.ayah_number,
    );
    if (!response.ok) return null;
    return await response.json();
  } catch {
    return null;
  }
}

async function load() {
  if (!state) return;
  resetCard();
  state.setAttribute("aria-busy", "true");
  state.replaceChildren();
  const head = document.createElement("header");
  head.className = "daily-head";
  const label = document.createElement("div");
  label.className = "daily-label";
  const heading = text("h2", "", "Ayat Hari Ini");
  heading.id = "daily-verse-title";
  label.append(heading);
  head.append(label);
  state.append(head, text("p", "daily-state", "Memuat ayat…"));

  try {
    const response = await fetch(ENDPOINT);
    if (!response.ok) throw Error("daily verse unavailable");
    const data = await response.json();
    const detail = await loadDetail(data);
    render(data, detail);
  } catch {
    renderError();
  }
}

load();
