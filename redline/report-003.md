# Redline Report 003

Date: 2026-12-28
Target: `Qalbu` (qalbu-rag) frontend `frontend/`
Mode: After audit + polish, audit and existing Direction pre-approved by the request to polish both Qalbu RAG and Vercel.
Audit: `redline/audit-003-2026-12-28.md`

## Direction

- **Product.** Private Quran reflection companion for Indonesian Muslims.
- **Character.** Calm, attentive, paper-warm, exact.
- **World.** Study desk with ivory paper, forest ink, and a manuscript margin for source notes.
- **Moments.** Amiri Quran reading block and the framed evidence unit inside a reflection.
- **Signature.** Source-before-synthesis evidence frame; source status now visible, not only in a tooltip.
- **Dials.** `ENERGY 1 / RHYTHM 2 / MOTION 1`.

Reading line: `Reading this as: a quiet Quran reflection workspace for Indonesian Muslims, in a warm manuscript-editorial language, dial ENERGY 1 / RHYTHM 2 / MOTION 1.`

## Changes

- **A11y focus:** `chat.html` initial disclaimer detail now `inert`; `disclaimer.js` toggles `inert` with `aria-hidden`. Collapsed `/pengaturan#batasan` link is skipped by Tab.
- **Crisis focus:** `chat.js` no longer moves focus back to the composer when the crisis heading holds focus.
- **Chat controls:** Enter ignores IME composition (`event.isComposing`); new-session buttons disable while a response is in flight; busy state is visible instead of a silent no-op.
- **Chat copy/state:** removed static `Referensi sumber` pill; clarified subtitle; removed `aria-live` from per-keystroke char count.
- **Provenance:** `daily-verse.js` visibly renders runtime `source_status`; removed static Kemenag footers from `ayat.html`, `dataset.html`, and login verse attribution in `masuk.html`.
- **Dataset copy:** `Request` labels changed to `Permintaan`; catalog footer no longer claims a fixed Kemenag API; removed live region from the results list while keeping match count live.
- **Verse details:** `verse.js` formats `ayah_start-ayah_end` ranges for title, heading, copy text, and draft handoff. Daily verse error state keeps `daily-card-lg` on `/ayat`.
- **History restore:** `history.js` strips dead error retry buttons that lose listeners on restore.
- **Visual polish:** footer links now use a 44px tap row with primary link color; mobile bottom-nav labels moved from 11px to 12px; chat spacing moved to the 4px rhythm; daily verse shows source and status stacked.
- **Regression guard:** `tests/test_redesign_routes.py` checks provenance, footer row, removed pill, inert, IME guard, crisis focus, and range formatter.
- **Docs:** `DESIGN.md` records visible runtime-derived source status.

## Delivery Gate

Evidence tags: `measured`, `ran`, `inspected`.

### Hard Gate

- H-01 Honest numbers: PASS `ran` Catalog stats still come from `/api/v1/dataset/verses`; no invented numbers added.
- H-02 Honest proof: PASS `inspected` No testimonials, avatars, or invented proof added.
- H-03 Fabricated claims: PASS `ran` `verify_polish.js` shows visible status `Terverifikasi dari Quran Kemenag` from mock runtime data; static Kemenag footers removed.
- H-04 Real content: PASS `ran` Verse, evidence, and status stay runtime-rendered.
- H-05 Assets: PASS `inspected` No new logo, image, or external asset.
- H-06 Working controls: PASS `ran` `check_qalbu.js` `ERRORS: []`; `check_history.js` `ERRORS: []`; busy buttons disable then re-enable; crisis focus lands on `STRONG` heading.
- H-07 Real navigation: PASS `ran` All eight routes load in `check_qalbu.js`.
- H-08 Real FAQ: PASS `inspected` No FAQ exists.
- H-09 States: PASS `ran` `verify_polish.js` shows load/error state on `/ayat` keeps `daily-card-lg`; chat empty/loading/error states still render.
- H-10 Contrast: PASS `measured` `redline_contrast_slow.js` `failures: []`, count 0, light and dark, 1440 and 390.
- H-11 Keyboard: PASS `ran` `check_wcag.js` `AUDIT_ERRORS: []`; disclaimer Tab skips collapsed link; skip link, drawer Escape, modal return focus pass.
- H-12 Semantics & affordances: PASS `ran` `check_wcag.js` clean; no duplicate IDs; labels and pointer cursors unchanged.
- H-13 Motion safety: PASS `inspected` Reduced-motion rule untouched; no new loops.
- H-14 Mobile: PASS `measured` No horizontal overflow at 1440/1024/768/390/320; 44px footer link rows measured.
- H-15 Themes: PASS `measured` Dark and light contrast pass; theme switch verified in `check_wcag.js`.
- H-16 Source, not scripts: PASS `inspected` Edits are HTML/CSS/JS source, no string-replace runtime patches.
- H-17 Verify before delivering: PASS `ran` pytest 328 passed, ruff clean, mypy clean, browser checks recorded below.
- H-18 Performance floor: PASS `inspected` No new dependency, script, or font; media sizes unchanged.
- H-19 Direction before building: PASS `inspected` Reused approved Direction; no direction change.
- H-20 Plain punctuation: PASS `ran` Static route test confirms no em dash in frontend pages.

### Purpose Gates

- P-01 Gradient/glow default: PASS `inspected` No new gradient or glow.
- P-02 Icons: PASS `inspected` Existing SVG sprite unchanged, one stroke 1.5.
- P-03 Typography: PASS `inspected` Existing display/body/scale; mobile nav now uses 12px label scale.
- P-06 Badges: PASS `inspected` Removed decorative `Referensi sumber` pill; remaining pills mark real categories/status.
- P-08 Shadow: PASS `inspected` No new shadow.
- P-10 Cards: PASS `inspected` Existing card roles; no filler card added.
- P-11 Motion: PASS `ran` Existing transitions only; reduced motion preserved.

### Liveliness

- Dials matched: PASS `inspected` `ENERGY 1 / RHYTHM 2 / MOTION 1` unchanged.
- One focal point: PASS `inspected` Home composer, chat evidence, daily verse heading, settings groups, dataset catalog remain focal.
- Whitespace structural: PASS `inspected` 4px scale token used in touched chat/footer rules.
- One deliberate accent: PASS `inspected` Forest primary and gold source labels only.
- Identity motif: PASS `inspected` Source-before-synthesis evidence frame and Arabic reading block.
- Swap test: PASS `inspected` Runtime source status, Quran verse labels, and reflection lexicon remain product-specific.

### Craft and quality locks

- Q-04 Specific CTAs: PASS `ran` `Minta tambah ayat atau surat`, `Salin Permintaan`, `Baca ayat dan tafsir`; no generic CTA added.
- Q-05 Copy: PASS `ran` `Request`, `Warm Ivory`, static Kemenag attribution absent from user-facing strings; Indonesian plain register.
- Q-06 Identity: PASS `inspected` Paper/forest/gold manuscript system unchanged.
- Q-07 Theme: PASS `measured` Light/dark contrast 0 failures; toggle works.
- Q-09 Reasons written: PASS `inspected` Decisions recorded in audit and this report.
- Q-11 Craftsmanship: PASS `ran` Click-through, keyboard, and error-state checks pass.
- Q-12 Swap test: PASS `inspected` Product-specific Quran provenance and reflection language cannot be swapped to another product unchanged.

Untouched blocks (outside this edit): generated illustration/visual scenes, full screen-reader and human visual review.

## Verification run

- `pytest -q --basetemp=...`: 328 passed.
- `ruff check .`: clean.
- `mypy app`: clean.
- `check_wcag.js`: `AUDIT_ERRORS: []`.
- `check_qalbu.js`: `ERRORS: []`.
- `check_history.js`: `ERRORS: []`.
- `redline_contrast_slow.js` (500ms settle for 150ms theme transitions): `failures: []`, count 0.
- `verify_polish.js`: visible runtime status, 44px footer targets, busy buttons disable/re-enable, daily error variant, `5-6` range formatting.
- `crisis_focus.js`: active element `STRONG` with crisis heading.
- `disclaimer_tab.js`: Tab after toggle goes to next visible control; expanded link focusable.

## Not verified

- Pixel-level human visual review: model cannot inspect image pixels; no human visual pass performed.
- Full screen-reader pass (NVDA/VoiceOver/TalkBack) not performed.
- Automated axe or Lighthouse scan not run.
- Field Web Vitals not measured.
- Original 150ms-settle contrast script briefly reported in-flight theme transition colors; rerun after 500ms settle reports zero failures.
