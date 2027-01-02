# Qalbu

Qalbu adalah aplikasi chat refleksi Al-Qur'an berbahasa Indonesia. User menulis kondisi
emosional, aplikasi mencari sumber yang relevan dari corpus Quran lokal, lalu model Ollama
menyusun refleksi singkat yang tetap terhubung ke sumber tersebut.

Qalbu bukan alat diagnosis, terapi, fatwa, layanan krisis, atau pengganti manusia tepercaya dan
tenaga profesional.

![Tampilan Qalbu](docs/ui.png)

Baru pertama kali di project ini? Baca [`docs/HANDOFF.md`](docs/HANDOFF.md) lebih dulu; dokumen
itu berisi urutan baca, peta perubahan, failure playbook, dan invariant yang tidak boleh dilanggar.

Ada dua sumbu provider yang independen: LLM (`LLM_PROVIDER`: `ollama`, `gemini`, atau
`opencode`) dan database (`DATABASE_URL` lokal atau `SUPABASE_DB_URL`). Embedding selalu
`qwen3-embedding-8b` lewat OpenCode (`OPENCODE_API_KEY` wajib). Cek `GET /api/health` untuk
melihat yang benar-benar aktif. Pipeline, safety gate, citation validator, dan frontend sama
untuk semua kombinasi.

## Cara kerja

![Diagram flow Qalbu](docs/qalbu-flow.svg)

Kumpulan diagram lengkap (request, safety, routing, retrieval, quality gate, ingestion, deploy,
memori, personal harness, evaluasi): [`docs/diagrams/README.md`](docs/diagrams/README.md).

Untuk risiko segera, aplikasi langsung mengirim respons krisis tetap dan tidak memanggil model.
Jika retrieval gagal, sumber tidak cukup relevan, atau jawaban AI tidak lolos validasi, aplikasi
menampilkan fallback jujur atau sources-only response.

Runtime sengaja sederhana: satu bahasa, satu corpus aktif (`qalbu-kemenag-v1`), dan satu adapter
per sumbu provider. Embedding selalu `qwen3-embedding-8b` lewat OpenCode; LLM bisa Ollama
(`qwen2.5:3b-instruct`), Gemini, atau OpenCode (`deepseek-v4.1-flash`); database bisa PostgreSQL
lokal atau Supabase. Cek `/api/health`. Riwayat chat hanya disimpan di `localStorage` browser;
server tidak menyimpan percakapan. lighttpd menjadi pintu depan: static frontend langsung,
`/api/*` dan `/dataset*` di-proxy ke FastAPI.

## Struktur project

| Path | Tanggung jawab |
|---|---|
| `frontend/index.html` | Markup UI chat, Ayat Hari Ini, disclaimer, dan riwayat lokal |
| `frontend/dataset.html` | Katalog referensi ayat corpus aktif |
| `frontend/dataset-detail.html` | Detail ayat, terjemahan, tafsir, dan provenance |
| `frontend/assets/css/` | Token desain dan stylesheet per halaman |
| `frontend/assets/js/` | Modul ES: chat, SSE, Ayat Hari Ini, history, dataset, detail ayat |
| `app/main.py` | Bootstrap FastAPI, lifespan pool, dan static frontend |
| `app/api/routes/auth.py` | Login Google, callback OAuth, profil sesi, dan logout |
| `app/core/auth.py` | Cookie sesi bertanda tangan dan token state OAuth |
| `app/api/routes/chat.py` | Endpoint chat, SSE, timeout, rate limit |
| `app/safety/guardrails.py` | Safety gate sebelum network call |
| `app/rag/pipeline.py` | Orkestrasi safety, retrieval, generation, fallback |
| `app/rag/messages.py` | Semua teks fallback dan batas cakupan |
| `app/rag/responses.py` | Pembentuk response fallback, crisis, dan sources-only |
| `app/rag/retriever.py` | Embedding, threshold, dedup parent |
| `app/providers/embeddings/opencode.py` | Adapter embedding OpenCode (OpenAI-compatible) |
| `app/providers/llm/ollama.py` | Adapter LLM lokal Ollama + JSON schema |
| `app/providers/llm/gemini.py` | Adapter Gemini Interactions API + JSON schema |
| `app/providers/llm/opencode.py` | Adapter LLM OpenCode Chat Completions + JSON output |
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
| `docs/HANDOFF.md` | Panduan takeover, peta perubahan, failure playbook |
| `docs/ARCHITECTURE.md` | Penjelasan alur, data, provider, dan batasan |

Penjelasan alur dan keputusan arsitektur yang lebih lengkap ada di
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). Untuk mulai dari nol, buka
[`docs/HANDOFF.md`](docs/HANDOFF.md).

## Jalankan lokal (Docker)

Syarat: Docker Desktop/Engine dengan Compose. Model chat diunduh sekali ke volume `ollama`;
embedding memakai `OPENCODE_API_KEY` dari `.env`.

```powershell
Copy-Item .env.example .env
# isi POSTGRES_PASSWORD dan OPENCODE_API_KEY
docker compose -f compose.yaml -f compose.dev.yaml up -d --build
docker compose exec ollama ollama pull qwen2.5:3b-instruct
docker compose run --rm qalbu-api python -m scripts.kemenag.sync --manifest data/manifests/kemenag_corpus_verses.json
```

Buka [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Tanpa override dev, jalankan
`docker compose up -d --build`.

Health check:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/api/health
```

`status=ok` berarti proses hidup. `rag=configured` berarti `DATABASE_URL` atau `SUPABASE_DB_URL`
terbaca; field `corpus` menunjukkan corpus aktif. Keduanya belum membuktikan tabel corpus berisi
data atau provider siap.

Tanpa Docker: butuh Python 3.11+ serta database PostgreSQL 16 + pgvector (lokal) atau Supabase.
Embedding selalu OpenCode (`OPENCODE_API_KEY`). LLM bisa Ollama di `localhost:11434`, OpenCode,
atau Gemini (`GEMINI_API_KEY`).
Setelah `pip install -r requirements.txt`, jalankan `python -m uvicorn app.main:app --port 8000`.

## Deploy VPS (IP, tanpa domain)

Stack ini dirancang untuk satu VPS kecil (8 GB RAM, CPU) dengan akses IP dulu; 4 GB hanya
cukup untuk deployment tanpa model lokal. **Tanpa TLS, isi chat dan cookie lewat internet
terbuka.** Aktifkan HTTPS sebelum dipakai orang lain; `sslip.io` atau domain sendiri bisa
dipakai untuk Let's Encrypt.

```bash
git clone <repo> qalbu && cd qalbu
cp .env.example .env
# APP_ENV=production, ALLOWED_ORIGINS=http://<IP>, QALBU_HTTP_PORT=80,
# OLLAMA_NUM_CTX=4096, REQUEST_TIMEOUT_SECONDS=240
chmod 600 .env
docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:3b-instruct
docker compose run --rm qalbu-api python -m scripts.kemenag.sync --manifest data/manifests/kemenag_corpus_verses.json
curl http://127.0.0.1/api/health
```

Firewall: buka hanya 22 dan 80. Port `postgres` dan `ollama` tidak dipublikasikan; `qalbu-api`
hanya ada di jaringan internal Compose. `data/raw/*` di-ignore Git, jadi salin cache scrape ke VPS
(`scp`) atau isi credential Kemenag agar sync mengambil ulang.

Setelah corpus terisi, kalibrasi ulang threshold retrieval (lihat bagian evaluasi). Evaluasi terakhir
pada corpus ini mempertahankan `MIN_RETRIEVAL_SCORE=0.32`: recall@4 `0.601`, empty rate `0`.
Angka itu hasil kalibrasi awal (EmbeddingGemma); kalibrasi ulang dengan `qwen3-embedding-8b`
lewat `evaluation.retrieval_eval` sebelum menganggapnya final.

## Deploy cloud: Render + Supabase + OpenCode

Kombinasi ini tidak menjalankan model di server. Render dan Supabase punya free tier; OpenCode
Console memakai saldo pay-as-you-go (free tier chat model ditolak untuk klien luar OpenCode).

| Komponen | Layanan | Batas yang perlu diketahui |
|---|---|---|
| API + frontend | [Render](https://render.com) Web Service (Docker) | Free tier tidur setelah 15 menit idle, cold start ~1 menit, RAM 512 MB |
| Database | [Supabase](https://supabase.com) PostgreSQL + pgvector | Free tier 500 MB, pause setelah 7 hari tanpa aktivitas, 2 project aktif |
| LLM | [OpenCode Console](https://opencode.ai/console) | `deepseek-v4.1-flash` $0.15/$0.60 per 1M token |
| Embedding | [OpenCode Console](https://opencode.ai/console) | `qwen3-embedding-8b` $0.01 per 1M token; request `dimensions=768` |

OpenCode Go (`OPENCODE_BASE_URL=https://opencode.ai/inference/go`, $10/bln dengan allowance
bersama) memakai daftar harga yang sama. Embedding ditagih di list price dengan allowance
terpisah $10. Kandidat LLM termurah yang zero-retention di Go: `hy4-flash` ($0.07/$0.281),
`mimo-v2.6-flash` ($0.14/$0.28), `qwen3.8-flash` ($0.15/$0.47), `glm-5.3-flash` ($0.15/$0.50),
lalu baseline `deepseek-v4.1-flash` ($0.15/$0.60). Tiga model `*-free` di Go tidak dipakai
karena melatih atau menyimpan data; lihat `docs/PRIVACY.md`.

Alternatif cloud: Gemini untuk LLM (embedding tetap `qwen3-embedding-8b` lewat OpenCode).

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

- OpenCode: buat Console API key di [opencode.ai/console](https://opencode.ai/console) lalu isi
  `OPENCODE_API_KEY`. Isi saldo (pay-as-you-go); key Go memakai
  `OPENCODE_BASE_URL=https://opencode.ai/inference/go` dan header sesi yang sudah dikirim adapter.
- Alternatif Gemini: buat key di [Google AI Studio](https://aistudio.google.com/apikey), lalu
  sesuaikan `GEMINI_MODEL` dengan model yang tersedia di akunmu.

### 3. Isi corpus dari mesin lokal

Vector Supabase harus dibuat dengan model yang sama dengan runtime. Jalankan dari repo lokal
(cache scrape Kemenag dipakai, jadi tidak perlu kredensial portal bila cache lengkap):

```powershell
$env:SUPABASE_DB_URL="postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres"
$env:LLM_PROVIDER="opencode"
$env:OPENCODE_API_KEY="oc_sk_..."
$env:OPENCODE_MODEL="deepseek-v4.1-flash"
$env:OPENCODE_EMBEDDING_MODEL="qwen3-embedding-8b"
$env:EMBEDDING_DIMENSIONS="768"
python -m scripts.kemenag.sync --manifest data/manifests/kemenag_corpus_verses.json --reembed
```

`--reembed` wajib saat pertama kali mengisi Supabase atau setelah mengganti model embedding:
dua model berbeda menghasilkan ruang vektor yang tidak kompatibel. `--reembed` juga terpicu
otomatis saat `EMBEDDING_TEMPLATE_VERSION` di `scripts/kemenag/config.py` dinaikkan:
`scripts.kemenag.sync` membandingkan `metadata.embedding_template` tiap chunk bersama
provider/model, sedangkan `auto_sync` membandingkan `content` dan `embedding_fingerprint`.

Setelah corpus terisi, kalibrasi threshold dengan provider yang sama:

```powershell
python -m evaluation.retrieval_eval --refresh
```

Harness evaluasi masih memakai cosine in-memory, jadi angka di atas mengukur jalur
`RETRIEVAL_MODE=vector`; kualitas mode hybrid belum diukur end-to-end. Cache embedding
di-key per chunk id, jadi setiap perubahan template teks chunk butuh `--refresh`; tanpa itu
angka lama yang terpakai.

Sesuaikan `MIN_RETRIEVAL_SCORE` dari hasil sweep. Skor `0.32` adalah hasil kalibrasi
EmbeddingGemma, bukan angka universal untuk `qwen3-embedding-8b`.

### 4. Deploy ke Render

1. Push repo ke GitHub, lalu di Render pilih **New → Blueprint** dan pilih repo ini
   (`render.yaml` terbaca otomatis).
2. Isi secret yang diminta: `OPENCODE_API_KEY`, `SUPABASE_DB_URL`, dan
   `CRISIS_LINE` bila sudah diverifikasi. Opsional: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
   `GOOGLE_REDIRECT_URI`, dan `SESSION_SECRET` untuk mengaktifkan login Google.
3. Set `ALLOWED_ORIGINS` ke URL Render (`https://<service>.onrender.com`).
4. Deploy, lalu cek `https://<service>.onrender.com/api/health`: `rag=configured`,
   `llm=opencode`, `embeddings=opencode`.
5. Buka halaman utama dan kirim satu pesan. Jika gagal, cek log Render: kesalahan konfigurasi
   provider tidak pernah dikirim ke browser.

Catatan privasi: dengan OpenCode Console, teks cerita pengguna dikirim ke gateway OpenCode dan
provider model terpilih; `deepseek-v4.1-flash` dan `qwen3-embedding-8b` mengikuti kebijakan
zero-retention OpenCode. Jika memakai LLM Gemini, teks cerita pengguna dikirim ke Google;
free tier Gemini tetap dapat memakai input untuk meningkatkan produk Google. Jangan pakai untuk
data pribadi sensitif.
Riwayat chat tetap hanya di `localStorage` browser dan tidak disimpan server.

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
   - `OPENCODE_API_KEY` — Console key untuk embedding `qwen3-embedding-8b`
   - `KEMENAG_USERNAME`, `KEMENAG_PASSWORD`, `KEMENAG_TOKEN`
4. Buka tab **Actions → Supabase corpus sync → Run workflow** untuk uji pertama.
5. Cek tabel `qalbu_sync_state`: `last_success_at`, `checked_count`, `updated_count`, `error`.

Jadwal: `17 2 * * *` UTC = 09:17 WIB. Hari tanpa perubahan hanya membaca DB dan menulis heartbeat,
jadi tidak memakai token embedding. Untuk memperluas cakupan, tambahkan ranges ke
`data/manifests/kemenag_corpus_verses.json`; sync berikutnya mengunduh dan meng-embed ayat baru.

Uji lokal tanpa menulis apa pun:

```powershell
$env:OPENCODE_API_KEY="oc_sk_..."
$env:OPENCODE_EMBEDDING_MODEL="qwen3-embedding-8b"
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
| `LLM_PROVIDER` | `ollama` (default), `gemini`, atau `opencode` |
| `OPENCODE_API_KEY` | Console API key untuk LLM dan embedding OpenCode |
| `OPENCODE_BASE_URL` | Default `https://opencode.ai/inference`; Go: `https://opencode.ai/inference/go` |
| `OPENCODE_MODEL` | Model LLM OpenCode; default `deepseek-v4.1-flash` |
| `OPENCODE_EMBEDDING_MODEL` | Model embedding OpenCode; default `qwen3-embedding-8b` |
| `OPENCODE_REASONING_EFFORT` | Opsional; kosong = default provider. Contoh `low` atau `minimal` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Kredensial dan model LLM cloud alternatif |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Model chat lokal dan alamatnya |
| `OLLAMA_NUM_CTX` | Context window model chat; minimal `4096` agar system prompt + 3 sumber tidak terpotong |
| `OLLAMA_KEEP_ALIVE` | Lama model chat tetap dimuat di Ollama; `0` membongkarnya tiap selesai |
| `OLLAMA_WARMUP` | `1` memuat model di latar belakang saat API start, bukan saat chat pertama |
| `QALBU_HTTP_PORT` | Port publik lighttpd; `8000` lokal, `80` di VPS |
| `QALBU_CORPUS` | Corpus aktif; default `qalbu-kemenag-v1`, rollback `qalbu-seed-v1` |
| `MIN_RETRIEVAL_SCORE`, `TOP_K_RETRIEVAL`, `RETRIEVAL_PARENT_K` | Batas retrieval |
| `MIN_HADITH_SCORE` | Batas cosine hadis pendamping/query hadis; default `0.55` |
| `RETRIEVAL_MODE` | `hybrid` (default, dense + full-text dengan RRF) atau `vector` (hanya cosine) |
| `REQUEST_TIMEOUT_SECONDS` | Batas satu permintaan chat; naikkan untuk CPU lambat |
| `ALLOWED_ORIGINS` | Origin frontend yang diizinkan CORS |
| `TRUST_PROXY_HEADERS` | `1` hanya jika reverse proxy tepercaya menambahkan header `Forwarded`; Compose mengesetnya |
| `CRISIS_LINE`, `CRISIS_LINE_LABEL` | Kontak bantuan yang harus diverifikasi |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | OAuth Web client Google; isi keduanya untuk mengaktifkan login |
| `GOOGLE_REDIRECT_URI` | Harus sama persis dengan redirect URI di Cloud Console |
| `SESSION_SECRET`, `SESSION_TTL_SECONDS` | Kunci tanda tangan cookie (32+ karakter) dan masa sesi |
| `TELEGRAM_BOT_TOKEN` | Token bot Telegram untuk `python -m scripts.telegram_bot` |

`TOP_K_RETRIEVAL` adalah jumlah minimum child yang diminta dari vector search. Runtime melakukan
oversampling hingga `max(TOP_K_RETRIEVAL, RETRIEVAL_PARENT_K * 4)` agar beberapa child dari satu
parent tidak menghabiskan seluruh slot sebelum parent unik lain ditemukan. RPC tetap membatasi
hasil maksimal 100 child.

Mode `hybrid` (default) memanggil RPC `match_quran_chunks_hybrid`: arm dense (cosine, HNSW) dan
arm leksikal (`to_tsvector('simple', content)` dengan index GIN, token OR-join tanpa stopword
Indonesia) digabung dengan Reciprocal Rank Fusion (`rrf_k=60`). Bobot arm leksikal `0.25` dari arm
dense agar satu kata literal tidak mengalahkan kemiripan semantik. `MIN_RETRIEVAL_SCORE` menyaring
setiap kandidat yang punya skor cosine; kandidat leksikal murni hanya menjadi fallback saat cosine
tidak tersedia. `RETRIEVAL_MODE=vector` mengembalikan jalur `match_quran_chunks` saja. Migration
Supabase ada di
[`supabase/migrations/20261227090000_qalbu_hybrid_retrieval.sql`](supabase/migrations/20261227090000_qalbu_hybrid_retrieval.sql)
dan [`supabase/migrations/20270101090000_qalbu_hybrid_dense_weight.sql`](supabase/migrations/20270101090000_qalbu_hybrid_dense_weight.sql).

Key Gemini baru dari AI Studio dapat berawalan `AQ.`. Adapter memakai Interactions API
(`/v1beta/interactions`, `store=false`); endpoint lama `generateContent` akan menolak key tersebut.
Jika muncul 401, cek endpoint dan `Api-Revision`, bukan hanya key.

## Login Google (opsional)

Tanpa konfigurasi Google, aplikasi tetap berjalan seperti sebelumnya. Jika `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, dan `SESSION_SECRET` diisi, homepage menampilkan **Masuk dengan Google**
dan `POST /api/v1/chat` menolak request tanpa sesi (401).

1. Google Cloud Console → **APIs & Services → Credentials → Create credentials → OAuth client ID
   → Web application**.
2. Daftarkan authorized redirect URI persis:
   `http://localhost:8000/api/v1/auth/google/callback` untuk lokal dan
   `https://<service>.onrender.com/api/v1/auth/google/callback` untuk Render.
3. Isi env, lalu restart API. `SESSION_SECRET` harus 32+ karakter; menggantinya akan mengeluarkan
   semua sesi. Di Render/VPS, set `GOOGLE_REDIRECT_URI` eksplisit ke URL HTTPS publik agar tidak
   bergantung pada header proxy.
4. Login menyimpan email, nama, dan foto profil di cookie sesi HttpOnly bertanda tangan. Access
   token Google dibuang setelah profil dibaca. Riwayat chat tetap di `localStorage` browser dan
   tidak dikirim ke server.

Endpoint: `GET /api/v1/auth/google/start`, `GET /api/v1/auth/google/callback`,
`GET /api/v1/auth/me`, dan `POST /api/v1/auth/logout`.

## API

### `GET /api/health`

Mengembalikan status proses dan status konfigurasi RAG.

### `POST /api/v1/chat`

Request:

```json
{
  "message": "Aku merasa hampa",
  "history": [
    {"role": "user", "content": "Aku cemas menghadapi ujian besok."},
    {"role": "assistant", "content": "Rasa cemas itu berat. Kita bisa menenangkannya pelan-pelan."}
  ]
}
```

`history` opsional, maksimum 6 item dan 600 karakter per item. Frontend mengirim potongan percakapan aktif dari browser; server tidak menyimpan atau mencatat riwayat. Retrieval memakai maksimum 2 pesan pengguna sebelumnya dan prompt generasi memakai maksimum 4 pesan terakhir sebagai konteks, bukan instruksi baru. Safety gate dan intent routing tetap hanya menilai `message` saat ini.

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
hanya menyimpan snapshot/seed referensi (full Quran 114 surah / 6.236 ayat dari API resmi Kemenag)
dan tidak dibaca langsung oleh chat runtime.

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
meng-embed child chunk lewat OpenCode (`qwen3-embedding-8b`), lalu menjalankan `QuranRetriever`
yang sama secara in-memory
(tanpa database). Label query ada di [`evaluation/retrieval_cases.json`](evaluation/retrieval_cases.json);
metrik dipisah antara routing (`classify_intent`), ranking, dan end-to-end. Embedding di-cache di
`evaluation/.cache/`; pakai `--refresh` setelah corpus atau model berubah. Angka latensi adalah
proxy cosine Python, bukan pgvector produksi.

## Evaluasi LLM

```powershell
python -m evaluation.llm_eval --json evaluation/llm-report.json
python -m evaluation.llm_eval --reasoning-effort low --json evaluation/llm-report-low.json
```

Menjalankan query retrieval berlabel yang eligible generasi (37) + kasus adversarial
[`evaluation/llm_cases.json`](evaluation/llm_cases.json) (11) lewat `QalbuRAG.stream_events` asli
dengan retrieval in-memory. Kandidat default: `hy4-flash`, `mimo-v2.6-flash`, `qwen3.8-flash`,
`glm-5.3-flash`, baseline `deepseek-v4.1-flash`. Kandidat eligible harus tanpa provider error,
tanpa pelanggaran gate, refusal pre-LLM 100%, dan grounded rate setidaknya sama dengan baseline;
urutan pemenang correctness dulu, biaya kedua, latensi ketiga. `--reasoning-effort` hanya dikirim
saat flag diberikan (env `OPENCODE_REASONING_EFFORT` diabaikan di sini) supaya pass default dan
`low` terpisah. Butuh `OPENCODE_API_KEY` dan embedding provider yang aktif.

## Harness pipeline

```powershell
python -m scripts.rag_harness "Aku sedih dan capek"
python -m scripts.rag_harness --cases prompts.json --json trace.json
```

Menjalankan pesan lewat pipeline produksi (`QalbuRAG` + Postgres/Supabase + provider aktif) dan
mencetak trace per tahap: safety, intent, query retrieval, skor dense/lexical, dokumen yang
dipakai, panggilan LLM (prompt, konteks, referensi), log quality gate, event akhir, dan timing.
`--cases` menerima list string atau object `{"message" | "query": "...", "history": [...]}`.
Report JSON berisi trace lengkap termasuk isi konteks LLM; perlakukan file report seperti data
percakapan.

## Batasan MVP

- Coverage dan relevansi bergantung pada isi corpus serta kualitas embedding.
- Model 3b di CPU bisa lambat dan sering gagal quality gate, sehingga jatuh ke sources-only.
- LLM Gemini menambah ketergantungan pada kuota API dan koneksi Supabase.
- Cache embedding/LLM dan rate limiter memakai Redis bersama bila REDIS_URL diset; tanpa itu fallback proses-lokal (satu worker).
- Tanpa konfigurasi Google, tidak ada authentication. Login Google hanya gerbang identitas;
  riwayat tetap di browser, bukan di server. Tidak ada reranker atau dashboard evaluasi.
- Kontak krisis harus diverifikasi sebelum digunakan.
- Tanpa TLS, akses lewat IP publik tidak terenkripsi (Render dan Supabase sudah TLS).

## Lisensi

Project ini dirilis di bawah [MIT License](LICENSE).

## Sumber IslamHouse (QuranEnc & HadeethEnc)

Integrasi konten QuranEnc.com dan HadeethEnc.com mengikuti izin dan ketentuan tim IslamHouse:
atribusi sumber saat teks ditampilkan, teks persis tanpa perubahan, AI hanya mengutip kata demi
kata (tidak meringkas/menjelaskan teks sumber), dan teks mereka tidak pernah di-commit ke repo  - 
hanya disimpan/diindeks di database lewat API sync. Detail aturan, implementasi, dan perintah
sync ada di [`docs/ISLAMHOUSE.md`](docs/ISLAMHOUSE.md).

```bash
python -m scripts.islamhouse.quranenc --translation indonesian_affairs --sura 1 --dry-run
python -m scripts.islamhouse.hadeethenc --language id --limit 20 --dry-run
```
