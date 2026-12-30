# Handoff Qalbu

Dokumen ini untuk orang yang mengambil alih project. Tujuannya bukan mengulang README,
tetapi memberi urutan baca, batas sistem, dan tempat yang harus diperiksa saat mengubah sesuatu.

Status: MVP portfolio, bukan produk klinis, bukan layanan krisis, dan belum punya rilis
produksi yang didukung. Baca juga [README](../README.md), [ARCHITECTURE](ARCHITECTURE.md),
[SAFETY](SAFETY.md), dan [PRIVACY](PRIVACY.md).

## 1. Baca 10 menit

Urutan yang paling cepat untuk memahami sistem:

1. `README.md` — cara menjalankan dan daftar environment.
2. `app/main.py` — bootstrap FastAPI, static frontend, pool DB, warm-up Ollama.
3. `app/api/routes/chat.py` — kontrak HTTP/SSE, auth gate, rate limit, timeout.
4. `app/api/dependencies.py` — wiring pipeline, dataset, dan auth.
5. `app/rag/pipeline.py` — urutan safety → retrieval → LLM → quality gate → fallback.
6. `app/rag/retriever.py` + `app/database/queries.py` — pencarian child dan parent.
7. `app/providers/` — adapter LLM/embedding; jangan menaruh logika bisnis di sini.
8. `app/rag/citation_validator.py` + `response_quality.py` — batas kepercayaan output.
9. `frontend/assets/js/` — SSE reader, render evidence, history lokal, auth UI.
10. `scripts/kemenag/` — ingestion corpus, bukan jalur runtime chat.

`docs/ARCHITECTURE.md` adalah penjelasan panjang dari urutan di atas. Jika kode berubah,
perbarui dokumen itu pada bagian yang sama; jangan membuat dokumen arsitektur kedua.

## 2. Satu request, satu jalur

```text
POST /api/v1/chat
  -> require_user (opsional; 401 jika Google auth aktif)
  -> safety guardrail (lokal, tanpa network)
  -> intent routing (lokal, tanpa LLM)
  -> embedding query (OpenCode qwen3-embedding-8b)
  -> vector search child + parent lookup (PostgreSQL/Supabase)
  -> context builder
  -> LLM (Ollama atau Gemini Interactions API)
  -> citation validator + quality gate
  -> SSE response / crisis / error + done
```

Aturan yang tidak boleh dilanggar:

- pesan krisis tidak pernah dikirim ke embedding, retrieval, atau LLM;
- intent non-Quran berhenti sebelum embedding/retrieval/LLM;
- Arab, terjemahan, tafsir, dan sitasi yang tampil di UI disalin dari row database;
- kegagalan provider atau quality gate berakhir di fallback jujur; jawaban tanpa sumber hanya
  mode `no_source` (klarifikasi personal) dan wajib `references`/`evidence` kosong;
- event SSE hanya membawa hasil final, bukan kandidat retrieval mentah.

## 3. Konfigurasi: dua sumbu independen + embedding tetap

Jangan menyebut “mode lokal” dan “mode cloud” sebagai satu saklar. LLM dan database independen;
embedding tidak bisa dipilih dan selalu `qwen3-embedding-8b` lewat OpenCode:

| Sumbu | Environment | Nilai |
|---|---|---|
| LLM | `LLM_PROVIDER` | `ollama`, `gemini`, atau `opencode` |
| Embedding | `OPENCODE_API_KEY`, `OPENCODE_EMBEDDING_MODEL` | selalu `opencode`, default `qwen3-embedding-8b` |
| Database | `DATABASE_URL` / `SUPABASE_DB_URL` | Postgres lokal atau Supabase |

`SUPABASE_DB_URL` menang atas `DATABASE_URL`. Model embedding dan dimensi harus sama dengan
vector yang sudah tersimpan; satu-satunya dimensi yang didukung saat ini adalah `768`.

Kombinasi yang masuk akal:

- **Cloud OpenCode:** `deepseek-v4.1-flash` + `qwen3-embedding-8b` + Supabase.
- **Lokal/hybrid:** LLM Ollama atau Gemini, embedding tetap OpenCode, database lokal atau Supabase.

Cek provider yang benar-benar aktif lewat `GET /api/health`; jangan menebak dari isi `.env`.

`.env` tidak masuk Git. Clone baru memakai `.env.example`; state di mesin ini tidak otomatis
terbawa ke mesin lain.

## 4. Menjalankan lokal

### A. OpenCode + Supabase

Isi `.env` minimal:

```env
LLM_PROVIDER=opencode
OPENCODE_API_KEY=oc_sk_...
OPENCODE_BASE_URL=https://opencode.ai/inference/go
OPENCODE_MODEL=deepseek-v4.1-flash
OPENCODE_EMBEDDING_MODEL=qwen3-embedding-8b
SUPABASE_DB_URL=postgresql://...
EMBEDDING_DIMENSIONS=768
```

`OPENCODE_BASE_URL` default `https://opencode.ai/inference` (pay-as-you-go); key Go memakai
`https://opencode.ai/inference/go` (key Console biasa ditolak di endpoint Go). `OPENCODE_REASONING_EFFORT`
opsional (`low`, `minimal`, dst.); kosongkan untuk default provider. Setelah mengganti model
embedding, jalankan
`python -m scripts.kemenag.sync --reembed --manifest data/manifests/kemenag_corpus_verses.json`.
Alternatif LLM: `LLM_PROVIDER=gemini` dengan `GEMINI_API_KEY` (embedding tetap OpenCode).

Jalankan:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Buka `http://127.0.0.1:8000/`. Jika login Google aktif, chat meminta sesi Google. Untuk
mengaktifkan login, isi `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SESSION_SECRET`, dan
daftarkan redirect URI yang sama persis.

### B. Lokal penuh dengan Ollama (LLM)

```powershell
docker compose -f compose.yaml -f compose.dev.yaml up -d --build
docker compose exec ollama ollama pull qwen2.5:3b-instruct
docker compose run --rm qalbu-api python -m scripts.kemenag.sync `
  --manifest data/manifests/kemenag_corpus_verses.json
```

Embedding tetap butuh `OPENCODE_API_KEY`; tidak ada model embedding lokal.

`OLLAMA_NUM_CTX` minimal `4096` untuk system prompt + tiga sumber. Menggunakan `2048` memotong
prompt dan membuat output rusak.

### C. Docker saja

```powershell
docker compose -f compose.yaml -f compose.dev.yaml up -d --build
```

Tanpa override dev, gunakan `docker compose up -d --build`. Health check ada di
`http://127.0.0.1:8000/api/health`.

## 5. Verifikasi sebelum menyerahkan perubahan

```powershell
python -m pytest -q
python -m ruff check .
python -m mypy app
```

Evaluasi (butuh key provider):

```powershell
python -m evaluation.retrieval_eval --refresh --json evaluation/retrieval-report.json
python -m evaluation.llm_eval --json evaluation/llm-report.json
python -m evaluation.llm_eval --reasoning-effort low --json evaluation/llm-report-low.json
```

Uji nyata:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/api/health
```

Lalu kirim satu pesan chat dan pastikan event `response` berisi `mode`, `references`, dan
`evidence`. Untuk perubahan UI, buka halaman di browser, cek console, keyboard, dan lebar 320 px.

## 6. Data dan corpus

- Corpus aktif default: `qalbu-kemenag-v1` (282 parent, 84 surah).
- `qalbu-seed-v1` dipertahankan sebagai rollback; jangan hapus tanpa migration.
- Manifest kanonik: `data/manifests/kemenag_corpus_verses.json`.
- Subset refleksi: `data/manifests/kemenag_reflection_verses.json`.
- Kategori: `data/manifests/mental_health_categories.json`.
- Runtime chat tidak membaca file data; runtime membaca tabel `quran_documents` dan
  `quran_chunks` dari database.
- Indexing tidak berjalan saat server boot. Sync manual memakai `scripts.kemenag.sync`; sync
  harian memakai `scripts.kemenag.auto_sync` dari workflow GitHub.
- Jangan mengganti model embedding tanpa `--reembed`; vector lama tidak kompatibel.
- Nama surah disimpan di parent. Jika muncul `Surah 11` di UI, bandingkan dengan manifest dan
  backfill dari `surah_names`; jangan menambal teks di frontend.

Perintah aman untuk melihat rencana sync tanpa menulis:

```powershell
python -m scripts.kemenag.sync --dry-run `
  --manifest data/manifests/kemenag_corpus_verses.json
```

## 7. Peta perubahan

| Jika mengubah | Periksa juga |
|---|---|
| Prompt/aturan nada | `app/llm/prompts.py`, `app/rag/response_quality.py`, test pipeline |
| Schema response LLM | `app/llm/schema.py`, `app/models/chat.py`, test provider |
| Provider LLM | `app/providers/llm/`, `factory.py`, test provider, README env |
| Provider embedding | `app/providers/embeddings/`, dimensi, `--reembed`, evaluasi retrieval |
| Retrieval/threshold | `app/rag/retriever.py`, evaluasi, README angka evaluasi |
| Safety | `app/safety/guardrails.py`, test safety, docs/SAFETY.md |
| Auth | `app/core/auth.py`, `app/api/routes/auth.py`, cookie flags, test auth |
| Route/API | `app/api/routes/`, README API, test API |
| Frontend | `frontend/`, test history, aksesibilitas, browser console |
| Schema DB | `db/init/001_schema.sql`, `supabase/migrations/`, migration baru, RPC |
| Corpus/sync | `scripts/kemenag/`, manifest, workflow, docs/QURAN_DATASET.md |
| Environment | `.env.example`, `app/core/config.py`, README tabel konfigurasi |

## 8. Failure playbook

### Gemini 401 `API key not valid`

- Key baru AI Studio bisa berformat `AQ.`, bukan hanya `AIza`;
- key tersebut valid untuk **Interactions API**, bukan endpoint lama `generateContent`;
- adapter harus memakai `POST /v1beta/interactions` dengan header `x-goog-api-key` dan
  `Api-Revision: 2026-05-20`;
- body memakai `system_instruction`, `input`, `response_format`, dan `store=false`;
- respons dibaca dari `steps[].model_output[].content[].text`, bukan `candidates`.

Jika `gemini-3.5-flash-lite` tidak tersedia di akun, sesuaikan `GEMINI_MODEL`. Jangan mengganti
endpoint hanya karena model berubah.

### Gemini 429 / kuota

Free tier punya batas per menit dan per hari. Pipeline akan retry maksimal tiga kali, lalu
fallback/error. Jangan menaikkan retry tanpa memahami kuota.

### Embedding

Model harus menghasilkan 768 dimensi. Mengganti `OPENCODE_EMBEDDING_MODEL` berarti
seluruh corpus harus di-embed ulang. `EMBEDDING_DIMENSIONS` selain 768 ditolak oleh config.

### Supabase

- Gunakan Session pooler (port `5432`) untuk asyncpg; transaction pooler (port `6543`) mematikan
  prepared statement dan sudah ditangani di `app/database/postgres.py`.
- TLS memakai root CA Supabase di `certs/prod-ca-2021.crt`; jangan matikan verifikasi.
- `SUPABASE_DB_URL` menang atas `DATABASE_URL`; jika kesehatan menunjukkan DB yang salah, cek
  environment dulu.

### Jawaban selalu sources-only

Lihat log `app.rag.pipeline` untuk `response_quality_failed` dan `issues`. Penyebab umum:
`missing_context_ack`, `missing_empathy`, `missing_reference`, `embedded_quotation`,
`over_length`. Dua yang pertama dan kutipan bisa ditambal deterministik; sisanya memicu repair
generation. Jika provider lambat, generation deadline 180 detik menghasilkan sources-only,
bukan menunggu timeout HTTP 240 detik.

### Auth

Tanpa Google env, chat terbuka. Jika ketiganya diisi, `POST /api/v1/chat` wajib cookie sesi.
Cookie ditandatangani `SESSION_SECRET`; mengganti secret mengeluarkan semua sesi. Jangan
menaruh token Google di cookie—hanya email, nama, dan foto.

### Rate limit / timeout

Rate limit dan cache hanya per proses. Jalankan satu worker. `REQUEST_TIMEOUT_SECONDS` membatasi
satu request; timeout pipeline 180 detik adalah fallback sources-only. Jangan menurunkan timeout
di bawah waktu retrieval + generation normal tanpa mengukur.

## 9. Invariant dan larangan

- Jangan memindahkan safety setelah embedding/LLM.
- Jangan membiarkan model mengarang Arab, terjemahan, tafsir, nomor ayat, atau sitasi.
- Jangan menampilkan kandidat retrieval ke UI.
- Jangan mengaktifkan indexing otomatis saat startup.
- Jangan mengubah dimensi vector tanpa migration dan re-embed.
- Jangan menghapus corpus rollback atau migration lama tanpa rencana volume database.
- Jangan commit `.env`, token, DSN, atau percakapan.
- Jangan menjalankan lebih dari satu worker dengan cache/rate limiter in-memory.
- Jangan menambah abstraksi provider, reranker, atau history server tanpa kebutuhan terukur.

## 10. Batasan yang diketahui

- Kualitas jawaban dibatasi corpus 282 ayat dan kualitas metadata.
- Model kecil/CPU bisa lambat; cloud menambah ketergantungan kuota Gemini/OpenCode.
- Gemini free tier dapat memakai input untuk peningkatan produk Google.
- Crisis contact harus diverifikasi sebelum deployment publik.
- Belum ada TLS di deployment IP langsung; Render/Supabase sudah TLS.
- Riwayat chat hanya localStorage; perangkat bersama tidak aman.
- Belum ada dashboard evaluasi, reranker, atau riwayat chat server.

## 11. File map singkat

```text
app/main.py                 bootstrap + warm-up + static frontend
app/api/                    HTTP routes, auth, dataset, health
app/core/                   config, auth signing, cache, rate limit, logging
app/safety/                 deterministic guardrails
app/rag/                    pipeline, retrieval, context, responses, quality
app/providers/              Ollama/Gemini/OpenCode adapters + factory
app/database/               asyncpg pool, vector search, parent lookup
app/quran/                  corpus catalog, themes, repository interface
app/models/                 Pydantic contracts
frontend/                   static UI + ES modules
scripts/kemenag/            ingestion, parsing, sync, DB writes
db/init/, supabase/         schema, RPC, migrations
tests/                      contracts and regression tests
docs/                       architecture, safety, privacy, dataset, handoff
```

Jika ragu, mulai dari test yang gagal atau endpoint yang berubah, bukan dari refactor global.
