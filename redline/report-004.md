# Redline Report 004

Date: 2027-01-01
Target: `Lepas Rasa` (Qalbu frontend) `frontend/`
Mode: redesign, owner request pre-approved the direction and edits.
Audit: `redline/audit-004-2027-01-01.md`

## Direction

- **Product.** A quiet writing place for anyone carrying something heavy;
  the verse appears only after the arrow is pressed.
- **Character.** Hening, hangat, lapang.
- **World.** An early writing desk with warm paper and forest ink.
- **Moments.** The home writing field and the first result block.
- **Signature.** `Lepas Rasa.` wordmark with one muted gold period.
- **Dials.** `ENERGY 1 / RHYTHM 1 / MOTION 1`.

Reading line: `Reading this as: a quiet writing place for anyone carrying
something heavy, in a warm paper-and-ink editorial language, dial
ENERGY 1 / RHYTHM 1 / MOTION 1.`

## System Design

Written to `DESIGN.md` before the UI edits:

- Shell tokens: topbar `64px` desktop / `56px` mobile, gutter
  `clamp(16px, 4vw, 32px)`, home measure `680px`, reading measure `720px`,
  wide measure `1120px`.
- Breakpoints: `320-479`, `480-767`, `768-1023`, `1024+`.
- Component sizes: greeting `12px`, home question
  `clamp(26px, 3.4vw, 34px)`, textarea `17px` desktop / `16px` mobile,
  arrow `44x44px`, sidebar `min(320px, 88vw)`, evidence Arabic
  `clamp(22px, 2.4vw, 26px)`, tafsir `13px / 21px` collapsed, chat textarea
  `16px`.
- Sidebar is off-canvas at every width, inert when closed, focus-trapped when
  open. Content is limited to `Rasa terakhir` and `Pengaturan`.

## Changes

- **Identity:** visible brand changed to `Lepas Rasa` across all templates,
  CSS comments, JS captions, auth copy, share cards, source status, assistant
  history labels, guardrail copy, and fallback messages. Internal `qalbu`
  storage keys, routes, and class names unchanged.
- **Home:** replaced date, paragraph, prompt chips, daily verse, and long
  footer with one small `Assalamu'alaikum`, one question, one large writing
  field, a 44px arrow-only submit, and two quiet safety links. Added
  `home.css` and simplified `home.js`.
- **Home handoff:** arrow and Enter both store the draft and open a new result
  session with immediate autosend. Added a lifecycle-safe autosend handshake
  between `history.js` and `chat.js` so the URL cleanup cannot drop the flag.
- **Sidebar:** hidden drawer on desktop and mobile; removed persistent rail,
  privacy badges, account block, nav links, and mobile bottom navigation from
  all shell pages. Only recent sessions and `Pengaturan` remain.
- **Result view:** removed chat header controls, safety status pill, intro
  bubble, avatars, bubble cards, suggestions, and verbose composer hints.
  Added compact open result column, visible `Tulis lagi` composer label, and
  arrow-only composer send. Tafsir collapses by default at `13px`.
- **Evidence:** Arabic reduced to `22-26px` with `1.95` line height,
  translation `14px / 24px`, compact header and status rows; daily verse and
  verse detail Arabic/tafsir reduced on `/ayat` and detail routes.
- **Listening-first prompt:** system prompt now requires acknowledgment and
  listening first, forbids unsolicited advice/steps, and keeps grounding and
  safety rules. Listening prompt also forbids advice and steps.
- **Hero/UI input boundaries:** interactive field and composer borders now use
  `--outline` (3.37:1 light, 5.03:1 dark) instead of low-contrast hairlines.
- **Other routes:** updated shared shell and labels on ayat, riwayat,
  pengaturan, dataset, dataset detail, hadis, and masuk; updated history
  labels, empty states, and copy to `Rasa`.
- **Tests/docs:** updated route, history, dataset, and memory tests; added
  guards for the quiet home and sidebar contents; rewrote `DESIGN.md`.

## Delivery Gate

Evidence tags: `measured`, `ran`, `inspected`.

### Hard Gate

- H-01 Honest numbers: PASS `ran` Existing dataset stats come from API; no numbers invented.
- H-02 Honest proof: PASS `inspected` No testimonials, avatars, names, or proof claims added.
- H-03 Fabricated claims: PASS `ran` Source status comes from mock runtime response; no static Kemenag footer added.
- H-04 Real content: PASS `ran` Evidence and verse render from response data; no fake content.
- H-05 Assets: PASS `inspected` No new logo, image, or external asset; wordmark is text.
- H-06 Working controls: PASS `ran` Browser script clicked menu, palette, theme, tafsir, arrow submit, and empty submit; console errors 0, page errors 0.
- H-07 Real navigation: PASS `ran` All nine routes served and loaded; sidebar links `/riwayat` and `/pengaturan` exist.
- H-08 Real FAQ: PASS `inspected` No FAQ exists.
- H-09 UI states: PASS `ran` Home validation error, chat loading/response/error/crisis code, empty history, dataset/verse/ayat loading and error states intact; home is static so loading/error N/A.
- H-10 Contrast: PASS `measured` Text pairs verified by WCAG formula: light text 12.79, muted 5.99, gold 6.00, white on primary 11.98; dark text 14.41, muted 9.09, primary text 10.04. Interactive border `--outline` 3.37:1 light, 5.03:1 dark.
- H-11 Keyboard: PASS `ran` Arrow focused after drawer close, Escape closes drawer, focus returns to trigger, tafsir summary toggles, skip link first.
- H-12 Semantics: PASS `inspected` One `h1`, one `main`, unique IDs on all templates, visible/accessible labels, icon button names, `sr-only` hints, no clickable div.
- H-13 Motion: PASS `inspected` Reduced-motion rule covers transitions and button press; no entrance/loop animation added.
- H-14 Mobile: PASS `measured` 0 horizontal overflow at 320/390/768/1024/1440 on all routes; 44px arrow and menu targets; 16px inputs; drawer 320px wide.
- H-15 Themes: PASS `ran` Light default and dark toggle measured (`theme=dark`, `aria-pressed=true`); token contrast checked in both.
- H-16 Source, not scripts: PASS `inspected` Edits are HTML/CSS/JS/Python source; no runtime string-replacement patches.
- H-17 Verify before delivering: PASS `ran` 370 tests passed, `ruff check app tests`, `mypy app`, browser script checks passed.
- H-18 Performance floor: PASS `inspected` No new dependency, script, font, or image; all media/fonts self-hosted.
- H-19 Direction before building: PASS `inspected` Direction block recorded in `DESIGN.md` and audit 004 before edits.
- H-20 Plain punctuation: PASS `ran` No em dash in HTML templates or newly written UI copy.

### Purpose Gates

- P-01 Gradient/glow: PASS `inspected` No gradients, glow, washes, or orbs added.
- P-02 Icons: PASS `inspected` Existing line icon sprite plus one matching `i-arrow-up`; menu, send, settings, close are content-relevant.
- P-03 Typography: PASS `inspected` Playfair display, Plus Jakarta Sans UI, Amiri Arabic; no uppercase tracking/italic/mono decoration.
- P-05 Arrows: PASS `inspected` Arrow appears only on send controls and directional source link.
- P-06 Badges: PASS `inspected` Removed safety status pill and decorative chips from result/header.
- P-08 Shadow: PASS `inspected` Shadow only on composer and drawer elevation.
- P-10 Cards: PASS `inspected` Result page removes chat bubble cards; evidence is one functional source frame.
- P-11 Motion: PASS `inspected` Only 150ms color/border transitions and 90ms press scale; dials MOTION 1.

### Liveliness

- Dials matched: PASS `ran` ENERGY 1 / RHYTHM 1 / MOTION 1, single centered stage and one reading column.
- One focal point: PASS `measured` Home stage centered with delta `0px`; composer is only rich object.
- Whitespace structural: PASS `measured` 680px stage on 1440px viewport; reading column capped 720px.
- One deliberate accent: PASS `inspected` Forest for action/focus, gold only for wordmark point and sources.
- Identity motif: PASS `inspected` `Lepas Rasa.` wordmark and quiet paper field repeat across pages.
- Swap test: PASS `inspected` Single free-writing prompt, hidden `Rasa terakhir` drawer, and source-after-arrow flow are specific to this product.

### Craft and quality locks

- Q-01 Color discipline: PASS `inspected` Warm neutral ramp, forest, one gold accent; no hue gradient.
- Q-02 Layout from content: PASS `inspected` Home is one field, result is one reading column; no template sections/cards.
- Q-03 Radius: PASS `inspected` 20-24px composer, 12-16px evidence/cards, non-pill icon button.
- Q-04 Specific CTAs: PASS `ran` `Kirim`, `Tulis lagi`, `Tulis rasa baru`, and existing specific labels; no generic marketing CTA.
- Q-05 Copy: PASS `ran` Indonesian plain register, no hype, no invented proof, strings checked by tests.
- Q-06 Identity: PASS `inspected` Paper/ink editorial world, hidden drawer, gold point, source frame.
- Q-07 Theme choice: PASS `ran` Light default with designed dark token set and working settings toggle.
- Q-09 Reasons written: PASS `inspected` Direction and component reasons recorded in `DESIGN.md`.
- Q-11 Craftsmanship: PASS `ran` Browser click-through plus pytest/ruff/mypy; no dead controls found.
- Q-12 Swap test: PASS `inspected` Product-specific prompt, `Rasa terakhir`, and listening-first reflection flow.
- Q-13 Density/rhythm: PASS `measured` Quiet header/greeting, medium question, large field, compact evidence; not equal-card grid.

## Verification Run

- `pytest -q --basetemp=...`: 380 passed in 24.83s (with Redis access disabled for test determinism).
- `ruff check app tests`: clean.
- `mypy app`: clean.
- Browser verification with Edge/Playwright against mock server + production CSP:
  - Console errors 0, page errors 0.
  - 1440 home: question 34px, textarea 678x148, arrow 44x44, stage center delta 0, sidebar hidden and inert, no date/chips/daily verse/bottom nav, overflow 0.
  - 1024/768/390/320 home: overflow 0, arrow 44x44, sidebar hidden.
  - Empty submit: inline error `Tulis dulu apa yang terasa.`
  - Drawer: open/close at 1440 and 390, focus lands on `sidebar-close`, Escape returns to `sidebar-toggle`, backdrop toggles.
  - Home Enter flow and arrow click flow: 1 user row, 1 assistant answer, draft cleared after send, posted body contains user text.
  - Result: 1 evidence, tafsir closed by default, tafsir font 13px, evidence Arabic 26px desktop, send text empty with `aria-label="Kirim"`, no suggestions/intro/avatar, overflow 0 desktop and 390.
  - Routes `/ayat`, `/riwayat`, `/pengaturan`, `/masuk`, `/dataset`, `/dataset/verse/39/53`, `/hadis`: all load, one h1, overflow 0 at 1440 and 390; theme toggle works.

## Not Verified / Risks

- Pixel-level human visual review not performed; model cannot view image pixels. Geometry, computed styles, contrast, keyboard and flows were measured instead.
- Full screen-reader pass (NVDA/VoiceOver/TalkBack) not performed.
- Lighthouse/axe and field Web Vitals not run.
- `ruff check .` still reports one pre-existing import-order spacing finding in `personal_harness/app.py`, untouched by this change; `ruff check app tests` is clean.
- Corpus/model has no separate `asbabun nuzul` field; the oversized source area compacted is the existing `tafsir`/evidence block.

## Addendum 2027-01-01

- Brand correction per owner request: visible name and leaf logo mark restored
  to `Qalbu` across all pages, assistant prompts, fallback copy, and share
  captions. `frontend/assets/css/app.css` restores the `.brand` / `.brand-mark`
  lockup and auth-hero logo colors; logo PNG assets stayed untouched. The
  layout revamp and listening-first behavior remain. Rerun after correction:
  380 tests passed, `ruff check app tests` clean, `mypy app` clean, browser
  check console/page errors 0, Qalbu brand plus `i-leaf` mark present on all 9
  templates, overflow 0, arrow flow still one user row and one answer row.
