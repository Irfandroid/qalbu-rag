# Redline Report 001

Date: 2026-12-26
Target: `qalbu-vercel` frontend
Mode: After, all 11 findings approved with `semua`
Audit: `redline/audit-001-2026-12-26.md`

## Method

Rendered all routes with the mock API and production CSP in headless Chrome at 1440, 390 and 320 px, in light and dark themes. Measured visible-text contrast, horizontal overflow, form labels, control cursors, focus movement, modal return focus, theme persistence, local history, draft handoff, dataset filtering and request output.

The model cannot inspect image pixels. Visual judgment is based on rendered DOM, computed styles, geometry, contrast measurements and source inspection. A human visual pass remains unverified.

## Direction

- Product: private Quran reflection companion for Indonesian Muslims who want to name what they feel and inspect Quranic evidence with provenance.
- Character: calm, attentive, paper-warm, exact.
- World: study desk with ivory paper, forest ink, warm reading light and a manuscript margin for source notes.
- Moments: Amiri Quran reading block with translation and tafsir, plus the framed evidence unit inside a reflection.
- Signature: source-before-synthesis evidence frame with Arabic, translation, tafsir and source status.
- Dials: `ENERGY 1 / RHYTHM 2 / MOTION 1`.

Reading line: `Reading this as: a quiet Quran reflection workspace for Indonesian Muslims, in a warm manuscript-editorial language, dial ENERGY 1 / RHYTHM 2 / MOTION 1.`

## Fixes by finding

1. **Privacy copy.** `frontend/index.html`, `frontend/ayat.html`, `frontend/riwayat.html`, `frontend/pengaturan.html`, `frontend/dataset-detail.html`, `frontend/chat.html`, `frontend/masuk.html` no longer claim local-only processing. Composer says `Riwayat lokal, teks diproses server`. Privacy chips say `Riwayat lokal`. Chat says `Ruang refleksi`. Login copy no longer says `pribadi`.
2. **Absolute tafsir trust claims.** Home and login copy now say tafsir appears with its source status. No unconditional `terpercaya` or `terverifikasi` claim remains.
3. **Hardcoded Kemenag attribution.** Neutral `Referensi sumber`, `Sumber ayat` and status-led labels replace static Kemenag labels in Ayat, Chat, Settings and Detail HTML. `verse.js` now derives the translation and tafsir labels from `source_status`; official Kemenag wording appears only when the status says official Kemenag and not community data.
4. **Greeting headlines.** Home H1 is now `Apa yang sedang terasa berat hari ini?`. The greeting moved to supporting copy. Login H1 is now `Masuk ke ruang refleksi`.
5. **Trailing periods on chips.** Home prompt buttons and their data values no longer end with a period.
6. **Status label language.** `Safety aktif` changed to `Pemeriksaan keselamatan aktif`.
7. **Legacy 700 weights.** All `font-weight: 700` rules in `dataset.css` changed to 600 or removed with the old topbar styles.
8. **Dataset spacing.** `dataset.css` rewritten on the 4px token rhythm. One-off rem values are gone from layout spacing.
9. **Dataset shell.** `dataset.html` now uses the shared Qalbu app shell with sidebar, mobile topbar, mobile bottom nav, recent history, account footer and active `Ayat Hari Ini` context. Catalog and request form content remain.
10. **Unsourced aphorism card.** `Jeda Sejenak` card removed from `index.html`. Home now gives the daily verse full width.
11. **Icon scale.** Shared icon stroke is 1.5. Role sizes are tokenized as `--icon-size-inline: 16px`, `--icon-size-control: 18px`, `--icon-size-nav: 20px`, `--icon-size-empty: 24px`.

## Nine passes

1. **Spacing.** Dataset spacing moved to token values. Shared shell spacing retained.
2. **Color.** Palette unchanged. Measured contrast audit reports zero failures in light and dark themes.
3. **Icons.** Stroke and size roles normalized. Decorative dots remain absent.
4. **Copy.** Privacy, provenance, greeting, chip punctuation, status language and unsourced aphorism corrected.
5. **Type.** Dataset weights normalized. Display serif stays limited to headings and brand moments.
6. **Layout.** Dataset now shares the app shell. Home composition no longer carries the filler side card.
7. **Details.** Source labels derive from provenance in `verse.js`. Dataset controls, radii and borders use shared tokens.
8. **Visuals.** No decorative illustration added. Only document and product content remain.
9. **Motion.** Message arrival and loading skeleton reasons retained. Reduced-motion support stays global. No new loops added.

## Delivery Gate

Full report. Evidence tags: `measured`, `ran`, `inspected`.

### Hard Gate

- H-01 Honest numbers: PASS `inspected` Catalog stats come from `/api/v1/dataset/verses`. No invented stats in source.
- H-02 Honest proof: PASS `inspected` No testimonials, invented avatars or customer logos. Account UI uses real auth or Tamu.
- H-03 Fabricated claims: PASS `inspected` Privacy and source claims now match runtime behavior and provenance.
- H-04 Real content or honest placeholder: PASS `inspected` Verse content comes from API rows; labels disclose status.
- H-05 Ask before assets: PASS `inspected` No new logo, avatar, photo or proof asset created.
- H-06 Working controls: PASS `ran` `check_qalbu.js` `ERRORS: []`, `check_history.js` `ERRORS: []`, dataset filter check `errors: []`.
- H-07 Real navigation: PASS `ran` All 8 routes return 200; dataset uses shared shell links.
- H-08 Real FAQ: PASS `inspected` No FAQ section exists.
- H-09 Three UI states: PASS `inspected` Daily verse, chat, history, dataset and auth each have loading, empty and error or disabled states.
- H-10 Contrast: PASS `measured` `redline_contrast.js` returned `failures: []`, count 0 across 8 routes, 2 themes, 2 widths.
- H-11 Keyboard: PASS `ran` Skip link focuses main, modal opens by Enter and closes by Escape returning focus to trigger. Drawer opens, closes and restores focus.
- H-12 Semantics and affordances: PASS `ran` `check_wcag.js` `AUDIT_ERRORS: []`; labels, cursor, landmarks, alt and 16px fields verified.
- H-13 Motion safety: PASS `inspected` Reduced motion global rule remains. No new looping motion added.
- H-14 Mobile: PASS `measured` No horizontal overflow at 1440, 390 or 320. Form fields measure 16px or more.
- H-15 Every theme works: PASS `measured` Theme toggle test reached dark mode. Contrast audit passed both themes.
- H-16 Source, not scripts: PASS `inspected` Changes written in HTML, CSS and JS source.
- H-17 Verify before delivering: PASS `ran` Browser checks, contrast, pytest, ruff and mypy recorded below.
- H-18 Performance floor: PASS `inspected` Images have width and height. Fonts are self-hosted with `font-display: swap`. No third-party render-blocking script.
- H-19 Direction before building: PASS `inspected` Direction block preceded edits and no direction changed.
- H-20 Plain punctuation: PASS `inspected` No em dash in user-facing HTML, CSS or JS strings. Static regression test passes.

### Purpose Gates

- P-01 Gradient or glow default: PASS `inspected` No surface gradient or glow. Loading shimmer is the only animation gradient.
- P-02 Icons: PASS `inspected` Custom relevant icon set, one stroke 1.5, role sizes tokenized.
- P-03 Typography: PASS `inspected` Display serif only on headings and brand. 700 removed from dataset CSS.
- P-04 Background grid: PASS `inspected` No grid or dot background.
- P-05 Button arrows: PASS `inspected` Arrows stay on directional actions, not every button.
- P-06 Badges: PASS `inspected` No decorative eyebrow pill above H1. Status pills are functional.
- P-07 Glass: PASS `inspected` No glassmorphism.
- P-08 Shadow: PASS `inspected` Shadow limited to composer, dialog and toast.
- P-09 Glow: PASS `inspected` No glow.
- P-10 Cards: PASS `inspected` Cards follow content roles. Filler side card removed.
- P-11 Motion: PASS `ran` Arrival and loading states work. Drawer, modal and theme interactions work under reduced-motion global rule.
- P-12 Illustrations: PASS `inspected` No generic illustration.

### Liveliness

- Dials declared and matched: PASS `inspected` ENERGY 1 / RHYTHM 2 / MOTION 1.
- One focal point per screen: PASS `inspected` Primary input, conversation evidence, verse reading, history list, settings groups.
- Whitespace structural: PASS `inspected` Reading measure and section gaps use token scale.
- One deliberate accent: PASS `inspected` Forest primary and muted gold/tertiary labels only.
- One identity motif: PASS `inspected` Source-before-synthesis evidence frame.
- Reading line declared: PASS `inspected` Present in audit and this report.
- Swap test: PASS `inspected` Quran evidence frame, Amiri reading block and provenance language make the screen product-specific.

### Craft and quality locks

- Q-01 Color discipline: PASS `inspected` Forest primary, sage and muted gold family plus neutral surfaces.
- Q-02 Layout from content: PASS `inspected` No template order added. Dataset moved into existing shell.
- Q-03 Radius system: PASS `inspected` Controls 12, cards 16, composer and panels 24, pills only for chips/status.
- Q-04 Specific CTAs: PASS `inspected` Mulai Refleksi, Kirim, Baca renungan, Salin Ayat, Hapus Semua Riwayat.
- Q-05 Copy: PASS `ran` Static regression test checks removed claims and greeting; no banned terms found.
- Q-06 Identity: PASS `inspected` Manuscript editorial direction remains consistent across routes.
- Q-07 Theme: PASS `measured` Working light and dark toggle with measured contrast.
- Q-08 No cloning: PASS `inspected` No popular product shell or brand copied.
- Q-09 Reasons written: PASS `inspected` Audit and report record reasons for privacy, provenance, type, icon, layout and dataset changes.
- Q-10 Liveliness: PASS `inspected` Dials, accent, focal points and motif present.
- Q-11 Craftsmanship: PASS `ran` Controls tested, states present, diff reviewed, copy truthful.
- Q-12 Swap test: PASS `inspected` Replacing product name would break provenance and Quran reading language.
- Q-13 Density and rhythm: PASS `inspected` Reading screens use 768px measure. Dataset uses wider catalog measure in shell.

## Verification run

- `pytest -q`: 209 passed, 2 skipped.
- `ruff check .`: clean.
- `mypy app`: clean.
- `check_qalbu.js`: `ERRORS: []`, routes at 1440/390/320, fonts loaded, drawer open/close, dark theme, draft handoff, chat SSE render, history filter.
- `check_wcag.js`: `AUDIT_ERRORS: []`, labels, focus, cursor, overflow, form flow.
- `check_history.js`: `ERRORS: []`, chat save, history delete, dialog cancel, clear data, Ayat and Detail draft handoff.
- `redline_contrast.js`: `failures: []`, count 0.
- Dataset inline check: `verses: 1`, empty state visible on no match, filtered verses 1, `errors: []`.

## Not verified

- Human visual pixel review of screenshots was not performed because the model has no image vision.
- Full screen reader pass with NVDA, VoiceOver or TalkBack was not performed.
- Automated axe or Lighthouse scan was not run.
- Field Web Vitals were not measured. No performance score is claimed.
