# Qalbu

Qalbu adalah aplikasi chat refleksi Al-Qur'an berbahasa Indonesia. User menulis kondisi
emosional, aplikasi mencari sumber yang relevan dari corpus Quran lokal, lalu model Ollama
menyusun refleksi singkat yang tetap terhubung ke sumber tersebut.

Qalbu bukan alat diagnosis, terapi, fatwa, layanan krisis, atau pengganti manusia tepercaya dan
tenaga profesional.

![Tampilan Qalbu](docs/ui.png)

Ada dua mode runtime: **lokal** (Ollama + PostgreSQL di mesin sendiri) dan **cloud** (Gemini API
untuk LLM, Jina API untuk embedding, Supabase untuk PostgreSQL + pgvector). Pilih lewat
`LLM_PROVIDER`, `EMBEDDING_PROVIDER`, dan `SUPABASE_DB_URL`. Kedua mode memakai pipeline, safety
gate, citation validator, dan frontend yang sama.

## Cara kerja

![Diagram flow Qalbu](docs/qalbu-flow.svg)

Untuk risiko segera, aplikasi langsung mengirim respons krisis tetap dan tidak memanggil model.
Jika retrieval gagal, sumber tidak cukup relevan, atau jawaban AI tidak lolos validasi, aplikasi
menampilkan fallback jujur atau sources-only response.

Runtime sengaja sederhana: satu bahasa, satu corpus aktif (`qalbu-kemenag-v1`), satu pasang provider
yang dipilih lewat environment. Mode lokal memakai embedding (EmbeddingGemma via Ollama) dan LLM
(Qwen via Ollama) dengan PostgreSQL + pgvector di mesin yang sama. Mode cloud memakai Jina untuk
embedding, Gemini untuk LLM, dan Supabase untuk database, sehingga API bisa berjalan di platform
gratis tanpa GPU. Riwayat chat hanya disimpan di `localStorage` browser; server tidak menyimpan
percakapan. lighttpd menjadi pintu depan: static frontend langsung, `/api/*` dan `/dataset*`
di-proxy ke FastAPI.

## Struktur project

| Path | Tanggung jawab |
|---|---|
| `frontend/index.html` | Markup UI chat, Ayat Hari Ini, disclaimer, dan riwayat lokal |
| `frontend/dataset.html` | Katalog referensi ayat corpus aktif |
| `frontend/dataset-detail.html` | Detail ayat, terjemahan, tafsir, dan provenance |
| `frontend/assets/css/` | Token desain dan stylesheet per halaman |
| `frontend/assets/js/` | Modul ES: chat, SSE, Ayat Hari Ini, history, dataset, detail ayat |
| `app/main.py` | Bootstrap FastAPI, lifespan pool, dan static frontend |
| `app/api/routes/chat.py` | Endpoint chat, SSE, timeout, rate limit |
| `app/safety/guardrails.py` | Safety gate sebelum network call |
| `app/rag/pipeline.py` | Orkestrasi safety, retrieval, generation, fallback |
| `app/rag/messages.py` | Semua teks fallback dan batas cakupan |
| `app/rag/responses.py` | Pembentuk response fallback, crisis, dan sources-only |
| `app/rag/retriever.py` | Embedding, threshold, dedup parent |
| `app/providers/embeddings/ollama.py` | Adapter embedding lokal Ollama |
| `app/providers/embeddings/jina.py` | Adapter embedding Jina API (mode cloud) |
| `app/providers/llm/ollama.py` | Adapter LLM lokal Ollama + JSON schema |
| `app/providers/llm/gemini.py` | Adapter LLM Gemini API (mode cloud) |
| `app/providers/factory.py` | Pemilih provider dari environment |
| `app/database/postgres.py` | Pool asyncpg dan codec jsonb |
| `app/database/queries.py` | Vector search dan pembacaan dokumen |
| `app/rag/citation_validator.py` | Validasi provenance dan evidence |
| `app/rag/response_quality.py` | Quality gate dan repair prompt |
| `scripts/kemenag/` | Parser portal, dokumen, cache, DB, dan sinkronisasi Kemenag |
| `scripts/kemenag/auto_sync.py` | Sync harian langsung dari API Kemenag + diff update |
| `.github/workflows/supabase-sync.yml` | Jadwal harian sync + heartbeat anti-pause |
| `db/init/001_schema.sql` | Schema PostgreSQL lokal, pgvector index, dan RPC |
| `supabase/migrations/` | Schema yang sama untuk project Supabase |
| `deploy/lighttpd/` | Image dan konfigurasi reverse proxy |
| `compose.yaml`, `compose.dev.yaml` | Stack produksi dan override development |
| `tests/` | Test safety, retrieval, provider, API, citation, dan frontend |

Penjelasan alur dan keputusan arsitektur yang lebih lengkap ada di
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Jalankan lokal (Docker)

Syarat: Docker Desktop/Engine dengan Compose. Model diunduh sekali ke volume `ollama`.

```powershell
Copy-Item .env.example .env
# isi POSTGRES_PASSWORD; DATABASE_URL boleh mengikuti nilai yang sama
docker compose -f compose.yaml -f compose.dev.yaml up -d --build
docker compose exec ollama ollama pull embeddinggemma
docker compose exec ollama ollama pull qwen2.5:3b-instruct
docker compose run --rm qalbu-api python -m scripts.kemenag.sync --manifest data/manifests/kemenag_corpus_verses.json
```

Buka [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Tanpa override dev, jalankan
`docker compose up -d --build`.

Health check:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/api/health
```

`status=ok` berarti proses hidup. `rag=configured` berarti `DATABASE_URL` terbaca; field `corpus`
menunjukkan corpus aktif. Keduanya belum membuktikan tabel corpus berisi data.

Tanpa Docker: butuh Python 3.11+ dan salah satu jalur: PostgreSQL 16 + pgvector + Ollama di
`localhost:11434`, atau Supabase + `GEMINI_API_KEY` + `JINA_API_KEY`. Setelah
`pip install -r requirements.txt`, jalankan `python -m uvicorn app.main:app --port 8000`.

## Deploy VPS (IP, tanpa domain)

Stack ini dirancang untuk satu VPS kecil (4 GB RAM, CPU) dengan akses IP dulu. **Tanpa TLS, isi
chat dan cookie lewat internet terbuka.** Aktifkan HTTPS sebelum dipakai orang lain; `sslip.io`
atau domain sendiri bisa dipakai untuk Let's Encrypt.

```bash
git clone <repo> qalbu && cd qalbu
cp .env.example .env
# APP_ENV=production, ALLOWED_ORIGINS=http://<IP>, QALBU_HTTP_PORT=80,
# OLLAMA_NUM_CTX=2048, REQUEST_TIMEOUT_SECONDS=240
chmod 600 .env
docker compose up -d --build
docker compose exec ollama ollama pull embeddinggemma
docker compose exec ollama ollama pull qwen2.5:3b-instruct
docker compose run --rm qalbu-api python -m scripts.kemenag.sync --manifest data/manifests/kemenag_corpus_verses.json
curl http://127.0.0.1/api/health
```

Firewall: buka hanya 22 dan 80. Port `postgres` dan `ollama` tidak dipublikasikan; `qalbu-api`
hanya ada di jaringan internal Compose. `data/raw/*` di-ignore Git, jadi salin cache scrape ke VPS
(`scp`) atau isi credential Kemenag agar sync mengambil ulang.

Setelah corpus terisi, kalibrasi ulang threshold retrieval (lihat bagian evaluasi). Evaluasi terakhir
pada corpus ini mempertahankan `MIN_RETRIEVAL_SCORE=0.32` untuk EmbeddingGemma: recall@4 `0.601`,
empty rate `0`.

## Deploy gratis: Render + Supabase + Gemini + Jina

Kombinasi ini tidak menjalankan model di server dan umumnya tidak butuh kartu kredit (cek
kebijakan terbaru tiap layanan).

| Komponen | Layanan | Batas gratis yang perlu diketahui |
|---|---|---|
| API + frontend | [Render](https://render.com) Web Service (Docker) | Tidur setelah 15 menit idle, cold start ~1 menit, RAM 512 MB |
| Database | [Supabase](https://supabase.com) PostgreSQL + pgvector | 500 MB, pause setelah 7 hari tanpa aktivitas, 2 project aktif |
| LLM | Google AI Studio (Gemini API) | `gemini-3.5-flash-lite` gratis; sekitar 15 RPM / 500 request per hari |
| Embedding | [Jina AI](https://jina.ai/embeddings) | Free key ~10 juta token, 100 RPM / 100K TPM; model harus 768 dimensi |

Alternatif platform: **Google Cloud Run** (free tier, scale-to-zero, butuh setup GCP),
**Koyeb** free web service, atau **Hugging Face Spaces** Docker. Vercel/Netlify tidak cocok untuk
FastAPI + SSE + connection pool seperti ini. Render dipilih karena `render.yaml` sudah disiapkan.

### 1. Siapkan Supabase

1. Buat project Supabase, lalu buka **SQL Editor**.
2. Jalankan [`supabase/migrations/20261203090000_qalbu_cloud_corpus.sql`](supabase/migrations/20261203090000_qalbu_cloud_corpus.sql), lalu [`20261203120000_qalbu_sync_state.sql`](supabase/migrations/20261203120000_qalbu_sync_state.sql).
3. Buka **Connect** dan salin **Session pooler** DSN (port `5432`). Transaction pooler
   (port `6543`) juga didukung, tetapi session pooler lebih sederhana untuk asyncpg.
4. URL-encode karakter khusus di password (`@` menjadi `%40`, dan seterusnya).

### 2. Ambil API key

- Gemini: buat key di [Google AI Studio](https://aistudio.google.com/apikey), lalu sesuaikan
  `GEMINI_MODEL` dengan model yang tersedia di akunmu.
- Jina: buat key di [jina.ai](https://jina.ai/embeddings). Model default
  `jina-embeddings-v5-text-small`; ganti lewat `JINA_EMBEDDING_MODEL` bila akun belum punya akses.

### 3. Isi corpus dari mesin lokal

Vector Supabase harus dibuat dengan model yang sama dengan runtime. Jalankan dari repo lokal
(cache scrape Kemenag dipakai, jadi tidak perlu kredensial portal bila cache lengkap):

```powershell
$env:SUPABASE_DB_URL="postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres"
$env:LLM_PROVIDER="gemini"
$env:EMBEDDING_PROVIDER="jina"
$env:JINA_API_KEY="<key>"
$env:EMBEDDING_DIMENSIONS="768"
python -m scripts.kemenag.sync --manifest data/manifests/kemenag_corpus_verses.json --reembed
```

`--reembed` wajib saat pertama kali mengisi Supabase atau setelah mengganti model embedding:
dua model berbeda menghasilkan ruang vektor yang tidak kompatibel.

Setelah corpus terisi, kalibrasi threshold dengan provider yang sama:

```powershell
python -m evaluation.retrieval_eval --refresh
```

Sesuaikan `MIN_RETRIEVAL_SCORE` dari hasil sweep. Skor `0.32` adalah hasil kalibrasi
EmbeddingGemma, bukan angka universal untuk Jina.

### 4. Deploy ke Render

1. Push repo ke GitHub, lalu di Render pilih **New → Blueprint** dan pilih repo ini
   (`render.yaml` terbaca otomatis).
2. Isi secret yang diminta: `GEMINI_API_KEY`, `JINA_API_KEY`, `SUPABASE_DB_URL`, dan
   `CRISIS_LINE` bila sudah diverifikasi.
3. Set `ALLOWED_ORIGINS` ke URL Render (`https://<service>.onrender.com`).
4. Deploy, lalu cek `https://<service>.onrender.com/api/health`: `rag=configured`,
   `llm=gemini`, `embeddings=jina`.
5. Buka halaman utama dan kirim satu pesan. Jika gagal, cek log Render: kesalahan konfigurasi
   provider tidak pernah dikirim ke browser.

Catatan privasi: mode cloud mengirim teks cerita pengguna ke Google (Gemini) dan Jina
(embedding query). Free tier Gemini memakai input untuk meningkatkan produk Google; jangan pakai
untuk data pribadi sensitif. Riwayat chat tetap hanya di `localStorage` browser dan tidak disimpan
server.

## Update otomatis dari API Kemenag + anti-pause Supabase

Chat runtime tetap membaca Supabase, bukan memanggil API Kemenag per request: retrieval butuh
embedding yang sudah tersimpan. API Kemenag dipakai untuk mengisi dan memperbarui corpus.

Alur harian di [`.github/workflows/supabase-sync.yml`](.github/workflows/supabase-sync.yml):

1. Login ke API Kemenag dengan kredensial akun yang sudah disetujui LPMQ.
2. Ambil seluruh ayat di manifest langsung dari API (bukan cache lokal).
3. Bandingkan teks parent dan fingerprint child dengan row Supabase.
4. Embed ulang hanya ayat yang berubah, lalu upsert ke Supabase.
5. Tulis hasilnya ke `qalbu_sync_state`.

Step `Supabase heartbeat` memakai `if: always()`, jadi tetap menulis SQL walau sync Kemenag gagal.
Tulisan SQL langsung ke Postgres inilah yang mencegah project Supabase dianggap idle — bukan ping
ke endpoint health gateway.

### Setup

1. Jalankan migration `20261203120000_qalbu_sync_state.sql` di Supabase SQL Editor.
2. Push repo ke GitHub.
3. Buka **Settings → Secrets and variables → Actions**, tambahkan:
   - `SUPABASE_DB_URL` — session pooler DSN
   - `JINA_API_KEY`
   - `KEMENAG_USERNAME`, `KEMENAG_PASSWORD`, `KEMENAG_TOKEN`
4. Buka tab **Actions → Supabase corpus sync → Run workflow** untuk uji pertama.
5. Cek tabel `qalbu_sync_state`: `last_success_at`, `checked_count`, `updated_count`, `error`.

Jadwal: `17 2 * * *` UTC = 09:17 WIB. Hari tanpa perubahan hanya membaca DB dan menulis heartbeat,
jadi tidak memakai token Jina. Untuk memperluas cakupan, tambahkan ranges ke
`data/manifests/kemenag_corpus_verses.json`; sync berikutnya mengunduh dan meng-embed ayat baru.

Uji lokal tanpa menulis apa pun:

```powershell
$env:EMBEDDING_PROVIDER="jina"
$env:JINA_API_KEY="jina_..."
$env:KEMENAG_USERNAME="..."
$env:KEMENAG_PASSWORD="..."
$env:KEMENAG_TOKEN="..."
python -m scripts.kemenag.auto_sync --dry-run
```

### Supaya tidak pause

- Heartbeat harian adalah query SQL nyata ke database, jadi masuk hitungan aktivitas.
- Opsional: jalankan `20261203120100_qalbu_pg_cron_heartbeat.sql` untuk lapisan kedua dari dalam
  Postgres. pg_cron hanya jalan selama database hidup; kalau `create extension pg_cron` ditolak,
  aktifkan dulu dari **Dashboard → Database → Extensions**.
- GitHub menonaktifkan workflow terjadwal setelah repo tidak punya aktivitas selama 60 hari. Push
  commit atau jalankan workflow manual untuk mengaktifkan lagi; pg_cron tetap menjadi cadangan.
- Supabase tidak menjamin aktivitas mencegah pause di free plan. Jaminan satu-satunya adalah plan
  berbayar. Kredensial Kemenag terikat ke akun yang disetujui; jangan commit ke repo.
- Kalau IP GitHub diblokir portal Kemenag, jalankan script yang sama dari PC lewat Task Scheduler:
  `schtasks /create /tn "QalbuSupabaseSync" /tr "cmd /c cd /d C:\Users\SEKOM\Documents\Qalbu && python -m scripts.kemenag.auto_sync" /sc daily /st 09:00`.

## Konfigurasi

Salin [`.env.example`](.env.example) menjadi `.env`. Isi secret hanya di `.env` atau secret
manager, jangan commit ke Git. Compose meng-override host `postgres`/`ollama` secara internal.

| Variabel | Fungsi |
|---|---|
| `DATABASE_URL` | DSN PostgreSQL lokal untuk runtime non-Docker |
| `SUPABASE_DB_URL` | DSN Supabase (session pooler); menang atas `DATABASE_URL` |
| `DATABASE_SSL` | `1` untuk memaksa TLS pada Postgres non-Supabase; host Supabase otomatis TLS |
| `POSTGRES_PASSWORD` | Password user `qalbu`; dipakai Compose untuk `DATABASE_URL` |
| `LLM_PROVIDER` | `ollama` (default) atau `gemini` |
| `EMBEDDING_PROVIDER` | `ollama` (default) atau `jina` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Kredensial dan model LLM cloud |
| `JINA_API_KEY`, `JINA_EMBEDDING_MODEL` | Kredensial dan model embedding cloud |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Model chat lokal dan alamatnya |
| `OLLAMA_EMBEDDING_MODEL` | Model embedding lokal (default `embeddinggemma`) |
| `OLLAMA_NUM_CTX` | Context window model chat; kecilkan di RAM 4 GB |
| `QALBU_HTTP_PORT` | Port publik lighttpd; `8000` lokal, `80` di VPS |
| `QALBU_CORPUS` | Corpus aktif; default `qalbu-kemenag-v1`, rollback `qalbu-seed-v1` |
| `MIN_RETRIEVAL_SCORE`, `TOP_K_RETRIEVAL`, `RETRIEVAL_PARENT_K` | Batas retrieval |
| `REQUEST_TIMEOUT_SECONDS` | Batas satu permintaan chat; naikkan untuk CPU lambat |
| `ALLOWED_ORIGINS` | Origin frontend yang diizinkan CORS |
| `TRUST_PROXY_HEADERS` | `1` hanya jika reverse proxy tepercaya menambahkan header `Forwarded`; Compose mengesetnya |
| `CRISIS_LINE`, `CRISIS_LINE_LABEL` | Kontak bantuan yang harus diverifikasi |

`TOP_K_RETRIEVAL` adalah jumlah minimum child yang diminta dari vector search. Runtime melakukan
oversampling hingga `max(TOP_K_RETRIEVAL, RETRIEVAL_PARENT_K * 4)` agar beberapa child dari satu
parent tidak menghabiskan seluruh slot sebelum parent unik lain ditemukan. RPC tetap membatasi
hasil maksimal 100 child.

## API

### `GET /api/health`

Mengembalikan status proses dan status konfigurasi RAG.

### `POST /api/v1/chat`

Request:

```json
{"message":"Aku merasa hampa"}
```

Response berupa Server-Sent Events dengan event `response`, `crisis`, `error`, dan `done`.
Routing intent deterministik membedakan refleksi emosional, informasi Al-Qur'an, panduan Islam,
panduan praktis, informasi umum, dan out-of-scope. Safety selalu dijalankan lebih dulu; intent
non-Quran berhenti sebelum embedding, retrieval, atau LLM. Event `response` membawa `mode`
(`grounded_reflection`, `sources_only`, `scope_limit`, atau `crisis`) dan `reason_code` bila jalur
tidak normal.

### `GET /api/v1/dataset/verse-of-day`

Mengembalikan satu ayat deterministik dari seluruh corpus aktif. Pemilihan memakai tanggal
`Asia/Jakarta`, sehingga ayat berganti pukul 00:00 WIB dan sama untuk semua pengguna pada hari
yang sama. Endpoint ini hanya membaca PostgreSQL; tidak memanggil embedding, LLM, atau retrieval.

Homepage menampilkan hasilnya sebagai bar ringkas **Ayat Hari Ini**. Link `Buka ayat` menuju
`/dataset/verse/{surah}/{ayah}` dan halaman detail mengambil teks dari corpus aktif.

Jika database atau provenance sumber tidak tersedia, UI menampilkan error kecil dengan tombol
retry. Tidak ada ayat hardcoded sebagai fallback.

## Data dan provenance

Runtime membaca corpus yang dipilih `QALBU_CORPUS` dari tabel `quran_documents` dan `quran_chunks`
di PostgreSQL lokal atau Supabase. Folder [`data/external/indonesian-quran/`](data/external/indonesian-quran/)
hanya menyimpan snapshot/seed referensi dan tidak dibaca langsung oleh chat runtime.

Sumber aktif corpus `qalbu-kemenag-v1` adalah [API Al-Qur'an Kemenag](https://quran-api.lpmqkemenag.id/alquran/data)
dari LPMQ Kementerian Agama RI. Metadata `source_provider=official_portal` dan
`source_authority=LPMQ Kementerian Agama RI` dipakai untuk menampilkan provenance ini di UI.
Evidence Arab, terjemahan, tafsir, dan provenance yang dikirim ke UI berasal dari row database,
bukan dibuat oleh model. Snapshot di folder data tetap diperlakukan terpisah dan tidak otomatis
dianggap sebagai sumber resmi.

Inventaris referensi lengkap tersedia di [`docs/QURAN_DATASET.md`](docs/QURAN_DATASET.md) dan
halaman web [`/dataset`](http://127.0.0.1:8000/dataset). Setiap ayat adalah satu parent; field
Arab, terjemahan, tafsir, dan tema dibuat sebagai child embedding terpisah.

Indexing corpus dilakukan lewat `scripts.kemenag.sync` (manual/cache) atau
`scripts.kemenag.auto_sync` (langsung API, dipakai GitHub Actions) dan tidak dijalankan otomatis saat
server boot. Endpoint katalog menghitung child dari row database aktual; tanpa koneksi database,
nilai manifest hanya fallback offline. Model serta dimensi embedding saat indexing harus sama
dengan runtime (`768` dimensi).

Taxonomy kondisi emosional ada di
[`data/manifests/mental_health_categories.json`](data/manifests/mental_health_categories.json).
Label yang sudah memiliki ayat dapat disinkronkan dengan
`python -m scripts.sync_mental_health_categories`; jalankan `--dry-run` untuk memeriksa snapshot
lebih dulu. Kategori keselamatan hanya melewati safety guardrail.

## Verifikasi

```powershell
python -m pytest -q
python -m ruff check .
python -m mypy app
```

## Evaluasi retrieval

```powershell
python -m evaluation.retrieval_eval --json evaluation/retrieval-report.json
```

Membangun ulang 282 ayat Kemenag dari `data/raw/kemenag_corpus_verses_scrape.json`,
meng-embed child chunk dengan Ollama, lalu menjalankan `QuranRetriever` yang sama secara in-memory
(tanpa database). Label query ada di [`evaluation/retrieval_cases.json`](evaluation/retrieval_cases.json);
metrik dipisah antara routing (`classify_intent`), ranking, dan end-to-end. Embedding di-cache di
`evaluation/.cache/`; pakai `--refresh` setelah corpus atau model berubah. Angka latensi adalah
proxy cosine Python, bukan pgvector produksi.

## Batasan MVP

- Coverage dan relevansi bergantung pada isi corpus serta kualitas embedding.
- Model 3b di CPU bisa lambat dan sering gagal quality gate, sehingga jatuh ke sources-only.
- Mode cloud menambah ketergantungan pada kuota API Gemini/Jina dan koneksi Supabase.
- Cache dan rate limiter hanya berlaku dalam satu proses; jalankan satu worker.
- Tidak ada authentication, server-side history, reranker, atau dashboard evaluasi.
- Kontak krisis harus diverifikasi sebelum digunakan.
- Tanpa TLS, akses lewat IP publik tidak terenkripsi (Render dan Supabase sudah TLS).

## Lisensi

Project ini dirilis di bawah [MIT License](LICENSE).
