# Redline Report 002

Date: 2026-12-26
Target: Qalbu disclaimer surfaces
Mode: During, bounded addition
Audit: `redline/audit-002-2026-12-26.md`

## Direction

Reused approved direction: `Reading this as: a quiet Quran reflection workspace for Indonesian Muslims, in a warm manuscript-editorial language, dial ENERGY 1 / RHYTHM 2 / MOTION 1.`

## Changes

- `frontend/assets/css/app.css`: moved shared disclaimer styles from `chat.css`, added `#batasan`-linkable inline variant and link/focus styling.
- `frontend/assets/css/chat.css`: removed duplicate disclaimer rules and mobile overrides.
- `frontend/index.html`: added visible `Batasan Qalbu` notice before the composer; removed duplicate footer sentence.
- `frontend/chat.html`: replaced short summary and legacy detail with fatwa, therapy/crisis, AI error and sensitive-data limits; linked full disclosure.
- `frontend/pengaturan.html`: added `id="batasan"` and five disclosure items: religious authority, mental-health/crisis limits, AI error, local history and server/provider processing, and source provenance.
- `frontend/masuk.html`: replaced local-only implication with local history plus server/provider processing and limit summary.
- `frontend/riwayat.html`: corrected history copy to state that sent reflection text is still processed by server and AI provider.
- `DESIGN.md`: recorded the disclaimer visibility contract.
- `tests/test_redesign_routes.py`: added disclaimer accuracy regression test.

## Delivery Gate (scoped)

Evidence tags: `measured`, `ran`, `inspected`.

### Hard Gate

- H-03 Fabricated claims: PASS `inspected` Copy now distinguishes local history from server/AI processing and does not claim zero retention.
- H-04 Real content or honest placeholder: PASS `inspected` No invented crisis numbers, providers, or claims; source provenance remains runtime-derived.
- H-06 Working controls: PASS `ran` Chat toggle expands and collapses via keyboard; link targets `/pengaturan#batasan`.
- H-09 States: PASS `inspected` New surfaces are static disclosure; existing loading/empty/error states untouched.
- H-10 Contrast: PASS `measured` `verify_disclaimer.js` contrast failures `[]`; `redline_contrast.js` failures `[]`.
- H-11 Keyboard: PASS `ran` Toggle focused and activated with Enter; expanded state and `aria-hidden` updated.
- H-12 Semantics: PASS `inspected` Native `<aside>`, headings, link and button; `check_wcag.js` `AUDIT_ERRORS: []`.
- H-14 Mobile: PASS `measured` No horizontal overflow at 1440, 390 or 320 across home, chat, settings; disclosure wraps at 320.
- H-15 Themes: PASS `measured` Light and dark token contrast verified for home and chat disclaimer text/links.
- H-17 Verification: PASS `ran` `pytest -q` 207 passed, `ruff check .` clean, `mypy app` clean.
- H-20 Plain punctuation: PASS `ran` Static route test confirms no em dash in frontend pages.

### Purpose Gates

- P-03 Typography: PASS `inspected` Reuses existing label, body and link scale; no new family or heavy weight.
- P-06 Badges: PASS `inspected` No decorative pill added.
- P-10 Cards: PASS `inspected` One quiet notice bar; no new card stack.

### Liveliness

- Dials matched: PASS `inspected` ENERGY 1 / RHYTHM 2 / MOTION 1 unchanged.
- One focal point: PASS `inspected` Composer and evidence reading remain primary; disclaimer stays quiet.
- One deliberate accent: PASS `inspected` Existing forest rule and links only.
- Identity motif: PASS `inspected` Manuscript rule treatment reused; source-before-synthesis unchanged.
- Swap test: PASS `inspected` Wording and placement are specific to a Quran reflection companion.

### Craft and quality locks

- Q-04 Specific CTAs: PASS `inspected` `Baca disclaimer lengkap` names the destination and action.
- Q-05 Copy: PASS `inspected` No buzzwords, exclamation marks, or unsupported claims; Indonesian plain register.
- Q-06 Identity: PASS `inspected` Shared paper/forest surface and rule; no slop pattern introduced.
- Q-11 Craftsmanship: PASS `ran` Disclaimer rendered, expanded by keyboard, anchor reached, no console errors in `verify_disclaimer.js`.
- Q-12 Swap test: PASS `inspected` Fatwa, Quran source provenance and reflection vocabulary are product-specific.

Untouched blocks (outside this edit): visual moments, illustration and motion passes beyond the reused disclosure transition.

## Verification run

- `pytest -q`: 207 passed.
- `ruff check .`: clean.
- `mypy app`: clean.
- `check_qalbu.js`: `ERRORS: []`.
- `check_wcag.js`: `AUDIT_ERRORS: []`.
- `redline_contrast.js`: `failures: []`, count 0.
- `check_history.js`: `ERRORS: []`.
- `verify_disclaimer.js`: `errors: []`, `contrast: []` across 1440/390/320 and light/dark.

## Not verified

- Pixel-level visual review by a human was not performed; the model has no image inspection.
- Full screen-reader pass with NVDA, VoiceOver or TalkBack was not performed.
- Automated axe or Lighthouse scan was not run.
- Legacy `frontend/assets/css/disclaimer.css` remains unused; no external consumer check was possible.
