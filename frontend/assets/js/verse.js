// Dataset verse detail: read surah/ayah from the path and render the verse card.

const statusNode = document.querySelector("#status");
const card = document.querySelector("#verse-card");
const title = document.querySelector("#title");
const toast = document.querySelector("#verse-toast");
const DRAFT_KEY = "qalbu.reflection-draft.v1";

const pathParts = location.pathname.split("/").filter(Boolean);
const endpoint =
  "/api/v1/dataset/verses/" +
  encodeURIComponent(pathParts.at(-2)) +
  "/" +
  encodeURIComponent(pathParts.at(-1));

function element(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value !== undefined) node.textContent = value;
  return node;
}

function icon(id) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "/assets/icons.svg#" + id);
  svg.append(use);
  return svg;
}

function ayahRange(data) {
  return data.ayah_end && data.ayah_end !== data.ayah_start
    ? data.ayah_start + "-" + data.ayah_end
    : String(data.ayah_start);
}

function announce(message) {
  if (!toast) return;
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(announce.timer);
  announce.timer = setTimeout(() => {
    toast.hidden = true;
  }, 2200);
}

function showError(message, retry = true) {
  card.setAttribute("aria-busy", "false");
  statusNode.hidden = false;
  statusNode.className = "status error";
  statusNode.replaceChildren(element("span", "", message));
  if (retry) {
    const button = element("button", "btn btn-secondary btn-sm retry", "Coba lagi");
    button.type = "button";
    button.onclick = load;
    statusNode.append(button);
  }
}

function copyVerse(data) {
  const text =
    "QS. " +
    data.surah_name +
    " (" +
    data.surah_number +
    "): " +
    ayahRange(data) +
    "\n" +
    (data.arabic_text || "") +
    "\n\n\"" +
    (data.translation || "") +
    "\"";
  if (
    !window.isSecureContext ||
    typeof navigator.clipboard?.writeText !== "function"
  ) {
    announce("Clipboard tidak tersedia di browser ini.");
    return;
  }
  navigator.clipboard
    .writeText(text)
    .then(() => announce("Ayat dan terjemahan disalin."))
    .catch(() => announce("Ayat belum dapat disalin. Coba lagi."));
}

function isOfficialKemenag(data) {
  const status = (data.source_status || "").toLowerCase();
  return (
    (status.includes("kemenag") || status.includes("kementerian agama")) &&
    !status.includes("bukan") &&
    !status.includes("komunitas")
  );
}

function render(data) {
  const range = ayahRange(data);
  const headingText = "QS. " + data.surah_name + ": " + range;
  title.textContent = headingText;
  document.title = headingText + " · Qalbu";
  card.setAttribute("aria-busy", "false");
  statusNode.hidden = true;
  card.replaceChildren();

  const head = element("header", "verse-detail-head");
  const heading = document.createElement("div");
  const eyebrow = element("p", "eyebrow");
  eyebrow.append(
    element(
      "span",
      "",
      "Surah ke-" + data.surah_number + " • Ayat " + range,
    ),
  );
  const headingNode = element("h2", "", headingText);
  headingNode.id = "verse-title";
  heading.append(eyebrow, headingNode);
  card.setAttribute("aria-labelledby", "verse-title");
  const ref = element("small", "", data.surah_number + ":" + range);
  head.append(heading, ref);

  const arabicWrap = element("div", "verse-arabic-wrap");
  if (data.arabic_text) {
    const arabic = element("p", "arabic", data.arabic_text);
    arabic.lang = "ar";
    arabic.dir = "rtl";
    arabicWrap.append(arabic);
  } else {
    arabicWrap.append(element("p", "body-md muted", "Teks Arab belum tersedia pada sumber ini."));
  }

  const official = isOfficialKemenag(data);
  const translationSection = element("section", "verse-section");
  translationSection.append(
    element(
      "h3",
      "",
      official ? "Terjemahan Indonesia (Kemenag RI)" : "Terjemahan Indonesia",
    ),
    element("p", "", data.translation || "Terjemahan belum tersedia pada sumber ini."),
  );

  const tafsirSection = element("section", "verse-section");
  tafsirSection.append(
    element("h3", "", official ? "Tafsir Ringkas Kemenag RI" : "Tafsir sumber"),
  );
  tafsirSection.append(
    element(
      "p",
      "tafsir-copy",
      data.tafsir || "Tafsir belum tersedia pada sumber ini.",
    ),
  );

  const foot = element("footer", "verse-foot");
  const source = element("p", "verse-source");
  source.append(
    icon(official ? "i-verified" : "i-info"),
    element("span", "", data.source_status || "Status sumber belum tersedia."),
  );

  const actions = element("div", "verse-actions");
  const copyButton = element("button", "btn btn-secondary btn-sm", "Salin Ayat");
  copyButton.type = "button";
  copyButton.prepend(icon("i-copy"));
  copyButton.addEventListener("click", () => copyVerse(data));

  const reflectLink = element("a", "btn btn-primary btn-sm", "Refleksikan Ayat Ini");
  reflectLink.href = "/chat?new=1&draft=1";
  reflectLink.append(icon("i-arrow-right"));
  reflectLink.addEventListener("click", () => {
    try {
      sessionStorage.setItem(
        DRAFT_KEY,
        "Aku ingin merenungkan QS. " +
          data.surah_name +
          ": " +
          range +
          ". ",
      );
    } catch {
      // Fallback: open a fresh chat without a prefilled draft.
    }
  });

  actions.append(copyButton, reflectLink);
  foot.append(source, actions);
  card.append(head, arabicWrap, translationSection, tafsirSection, foot);
  card.hidden = false;
}

async function load() {
  statusNode.hidden = false;
  statusNode.className = "status";
  statusNode.textContent = "Memuat detail ayat…";
  card.setAttribute("aria-busy", "true");
  card.replaceChildren();
  card.hidden = true;

  try {
    const response = await fetch(endpoint);
    let body = {};
    try {
      body = await response.json();
    } catch {
      body = {};
    }
    if (!response.ok) {
      throw new Error(
        body.detail?.message || "Detail ayat belum dapat dimuat.",
      );
    }
    render(body);
  } catch (error) {
    showError(error.message);
  }
}

load();
