// Offline share card: verbatim source text + attribution rendered to 1080x1350 PNG.

const CARD_WIDTH = 1080;
const CARD_HEIGHT = 1350;
const PAPER = "#f8f6ef";
const INK = "#292e2a";
const MUTED = "#5d5f58";
const FOREST = "#183d32";
const GOLD = "#c6a66b";

let dialog;
let canvas;
let captionBox;
let status;
let activeTrigger;
let activeData;
let activeUrl;

function ensureDialog() {
  if (dialog) return;
  dialog = document.createElement("dialog");
  dialog.className = "share-dialog";
  dialog.setAttribute("aria-labelledby", "share-dialog-title");
  const title = document.createElement("h2");
  title.id = "share-dialog-title";
  title.className = "headline-sm";
  title.textContent = "Bagikan kartu";
  canvas = document.createElement("canvas");
  canvas.className = "share-preview";
  canvas.width = CARD_WIDTH;
  canvas.height = CARD_HEIGHT;
  canvas.setAttribute("role", "img");
  captionBox = document.createElement("textarea");
  captionBox.className = "input share-caption";
  captionBox.readOnly = true;
  captionBox.hidden = true;
  captionBox.setAttribute("aria-label", "Caption kartu untuk disalin manual");
  const actions = document.createElement("div");
  actions.className = "modal-actions";
  const download = document.createElement("button");
  download.type = "button";
  download.className = "btn btn-primary";
  download.textContent = "Unduh PNG";
  download.addEventListener("click", downloadPng);
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "btn btn-secondary";
  copy.textContent = "Salin caption";
  copy.addEventListener("click", copyCaption);
  const close = document.createElement("button");
  close.type = "button";
  close.className = "btn btn-ghost";
  close.textContent = "Tutup";
  close.addEventListener("click", () => dialog.close());
  actions.append(download, copy, close);
  status = document.createElement("p");
  status.className = "body-sm muted";
  status.setAttribute("role", "status");
  dialog.append(title, canvas, captionBox, status, actions);
  dialog.addEventListener("close", () => {
    status.textContent = "";
    captionBox.hidden = true;
    captionBox.value = "";
    activeTrigger?.focus?.();
  });
  document.body.append(dialog);
}

function wrapLines(ctx, text, maxWidth) {
  const lines = [];
  for (const paragraph of String(text || "").split(/\n+/)) {
    const words = paragraph.trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    let line = "";
    for (const word of words) {
      const test = line ? line + " " + word : word;
      if (ctx.measureText(test).width <= maxWidth || !line) {
        line = test;
      } else {
        lines.push(line);
        line = word;
      }
    }
    if (line) lines.push(line);
  }
  return lines;
}

function fitBlock(ctx, text, { x, y, maxWidth, maxHeight, lines: maxLines, sizes, family, weight, lineRatio = 1.55, align = "left", color = INK }) {
  for (const size of sizes) {
    ctx.font = `${weight || 400} ${size}px ${family}`;
    const lines = wrapLines(ctx, text, maxWidth);
    const lineHeight = Math.round(size * lineRatio);
    if (lines.length <= maxLines && lines.length * lineHeight <= maxHeight) {
      ctx.fillStyle = color;
      ctx.textAlign = align;
      let cursor = y;
      for (const line of lines) {
        ctx.fillText(line, x, cursor);
        cursor += lineHeight;
      }
      return size;
    }
  }
  const size = sizes[sizes.length - 1];
  ctx.font = `${weight || 400} ${size}px ${family}`;
  const lineHeight = Math.round(size * lineRatio);
  const lines = wrapLines(ctx, text, maxWidth).slice(0, maxLines);
  if (lines.length) {
    const last = lines[lines.length - 1];
    let trimmed = last;
    while (trimmed && ctx.measureText(trimmed + " …").width > maxWidth) {
      trimmed = trimmed.split(" ").slice(0, -1).join(" ");
    }
    lines[lines.length - 1] = (trimmed || last) + " …";
  }
  ctx.fillStyle = color;
  ctx.textAlign = align;
  let cursor = y;
  for (const line of lines) {
    ctx.fillText(line, x, cursor);
    cursor += lineHeight;
  }
  return size;
}

function drawCard(data) {
  const ctx = canvas.getContext("2d");
  canvas.setAttribute(
    "aria-label",
    `Kartu bagikan ${data.kind === "hadith" ? "hadis" : "ayat"} ${data.label || ""}. ${data.attribution || ""}`,
  );
  ctx.fillStyle = PAPER;
  ctx.fillRect(0, 0, CARD_WIDTH, CARD_HEIGHT);
  ctx.strokeStyle = "#ddd8c8";
  ctx.lineWidth = 2;
  ctx.strokeRect(54, 54, CARD_WIDTH - 108, CARD_HEIGHT - 108);

  ctx.fillStyle = FOREST;
  ctx.textAlign = "left";
  ctx.font = '600 38px "Playfair Display", serif';
  ctx.fillText("Qalbu", 100, 140);
  ctx.fillStyle = MUTED;
  ctx.font = '500 22px "Plus Jakarta Sans", sans-serif';
  ctx.textAlign = "right";
  ctx.fillText(data.kind === "hadith" ? "HADIS" : "AYAT", CARD_WIDTH - 100, 138);
  ctx.fillStyle = GOLD;
  ctx.fillRect(100, 170, CARD_WIDTH - 200, 2);

  ctx.textAlign = "left";
  ctx.fillStyle = MUTED;
  ctx.font = '600 26px "Plus Jakarta Sans", sans-serif';
  fitBlock(ctx, data.label || "", {
    x: 100,
    y: 230,
    maxWidth: CARD_WIDTH - 200,
    maxHeight: 110,
    lines: 2,
    sizes: [30, 26, 23],
    family: '"Plus Jakarta Sans", sans-serif',
    weight: 600,
    color: MUTED,
    lineRatio: 1.35,
  });

  let cursor = 390;
  if (data.arabic) {
    ctx.direction = "rtl";
    const arabicHeight = fitBlock(ctx, data.arabic, {
      x: CARD_WIDTH - 100,
      y: cursor,
      maxWidth: CARD_WIDTH - 200,
      maxHeight: 380,
      lines: 7,
      sizes: [58, 52, 46, 40, 34],
      family: '"Amiri", serif',
      weight: 400,
      lineRatio: 1.7,
      align: "right",
      color: INK,
    });
    cursor += arabicHeight + 90;
    ctx.direction = "ltr";
  }
  ctx.fillStyle = "#ddd8c8";
  ctx.fillRect(100, cursor - 40, 90, 3);
  cursor += 22;
  const bodySize = fitBlock(ctx, data.text || "", {
    x: 100,
    y: cursor,
    maxWidth: CARD_WIDTH - 200,
    maxHeight: 360,
    lines: 9,
    sizes: [40, 36, 32, 28, 24],
    family: '"Plus Jakarta Sans", sans-serif',
    weight: 400,
    lineRatio: 1.5,
    color: INK,
  });
  cursor += bodySize * 1.5 * 2;

  ctx.fillStyle = MUTED;
  ctx.font = '500 22px "Plus Jakarta Sans", sans-serif';
  ctx.textAlign = "left";
  const attribution = data.attribution || "";
  const attributionLines = wrapLines(ctx, attribution, CARD_WIDTH - 200).slice(0, 2);
  let footerY = CARD_HEIGHT - 230;
  for (const line of attributionLines) {
    ctx.fillText(line, 100, footerY);
    footerY += 32;
  }
  ctx.fillStyle = GOLD;
  ctx.fillRect(100, CARD_HEIGHT - 140, CARD_WIDTH - 200, 2);
  ctx.fillStyle = FOREST;
  ctx.font = '500 22px "Plus Jakarta Sans", sans-serif';
  ctx.fillText("qalbu-vercel.vercel.app", 100, CARD_HEIGHT - 96);
  ctx.textAlign = "right";
  ctx.fillStyle = MUTED;
  ctx.fillText("Refleksi yang menjaga jejak sumber", CARD_WIDTH - 100, CARD_HEIGHT - 96);
}

function filenameFor(data) {
  const slug = (data.filename || "kartu")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  return `qalbu-${slug || "kartu"}.png`;
}

function downloadPng() {
  canvas.toBlob((blob) => {
    if (!blob) {
      status.textContent = "Gagal membuat PNG.";
      return;
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filenameFor(activeData);
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status.textContent = "PNG diunduh.";
  }, "image/png");
}

async function copyCaption() {
  const caption = activeData.caption || "";
  try {
    await navigator.clipboard.writeText(caption);
    status.textContent = "Caption tersalin.";
  } catch {
    captionBox.value = caption;
    captionBox.hidden = false;
    captionBox.focus();
    captionBox.select();
    status.textContent =
      "Caption tidak dapat disalin otomatis. Teks tersedia di bawah untuk disalin manual.";
  }
}

export async function openShareCard(data, trigger) {
  ensureDialog();
  activeData = data;
  activeTrigger = trigger;
  activeUrl = window.location.href;
  try {
    await Promise.all([
      document.fonts?.load('600 38px "Playfair Display"'),
      document.fonts?.load('400 36px "Plus Jakarta Sans"'),
      document.fonts?.load('400 40px "Amiri"'),
    ]);
    await document.fonts?.ready;
  } catch {
    // Font fallback still draws readable card.
  }
  drawCard(data);
  status.textContent = "";
  captionBox.hidden = true;
  captionBox.value = "";
  if (!dialog.open) dialog.showModal();
  dialog.querySelector(".btn-ghost")?.focus();
}
