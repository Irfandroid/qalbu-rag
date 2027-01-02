# Arsitektur Qalbu MVP

Dokumen ini menjelaskan jalur yang benar-benar dipakai aplikasi Qalbu saat ini. Fokusnya satu:
pesan emosional berbahasa Indonesia → ayat relevan → refleksi singkat yang tetap terlacak ke
sumber.

Qalbu bukan alat diagnosis, terapi, fatwa, layanan krisis, atau pengganti manusia tepercaya dan
tenaga profesional.

## 1. Mental model

```mermaid
flowchart LR
    U[User menulis kondisi] --> API[FastAPI]
    API --> SAFE{Safety deterministik}
    SAFE -->|krisis| FIXED[Respons tetap + kontak bantuan]
    SAFE -->|aman| ROUTE{Intent lokal}
    ROUTE -->|Quran/refleksi| RET[Retrieval]
    ROUTE -->|non-Quran/ambigu| LIMIT[Scope limit]
    RET --> SRC[Parent ayat dari PostgreSQL / Supabase]
    SRC --> LLM[LLM: Ollama Qwen atau Gemini API]
    LLM --> GATE[Citation validator + quality gate]
    GATE -->|lulus| OUT[Refleksi + evidence + provenance]
    GATE -->|gagal| FALLBACK[Fallback jujur / sources-only]
    SRC -->|kosong / skor rendah| FALLBACK
    FIXED --> SSE[SSE ke browser]
    LIMIT --> SSE
    OUT --> SSE
    FALLBACK --> SSE
```

Komponen aktif hanya satu jalur MVP:

| Bagian | Implementasi | Tugas |
|---|---|---|
| UI | `frontend/index.html` + `frontend/assets/js/` | Chat satu halaman, SSE reader, ayat/evidence, riwayat lokal |
| HTTP | `app/main.py`, `app/api/routes/chat.py` | Static files, CORS, rate limit, timeout, endpoint chat |
| Auth | `app/core/auth.py`, `app/api/routes/auth.py` | Login Google opsional, cookie sesi bertanda tangan |
| Safety | `app/safety/guardrails.py` | Deteksi deterministik sebelum network call |
| Query | `app/rag/query_processing.py` | Normalisasi dan tema retrieval, bukan diagnosis |
| Embedding | `app/providers/embeddings/opencode.py` | Query embedding 768 dimensi via OpenCode `qwen3-embedding-8b` |
| Vector DB | PostgreSQL + pgvector (lokal atau Supabase), fungsi `match_quran_chunks` dan `match_quran_chunks_hybrid` | Cari child chunk corpus aktif (dense saja atau dense + leksikal RRF) |
| Parent store | `app/database/queries.py` | Ambil dokumen ayat lengkap dari `quran_documents` |
| LLM | `app/providers/llm/ollama.py`, `gemini.py`, `opencode.py` | Buat JSON refleksi berdasarkan konteks retrieval |
| Provider picker | `app/providers/factory.py` | Pilih LLM dari `LLM_PROVIDER`; embedding tetap OpenCode |
| Guard output | `app/rag/citation_validator.py`, `response_quality.py` | Buang sitasi palsu, cek relevansi, tafsir, nada, panjang |

## 2. Jalur request dari awal sampai akhir

### 2.1 Browser mengirim pesan

1. User menulis maksimal 1500 karakter di `frontend/index.html`.
2. Browser mengirim `POST /api/v1/chat`:

   ```json
   {"message":"Aku merasa hampa"}
   ```

3. Browser membaca response sebagai Server-Sent Events (SSE), bukan JSON tunggal.
4. UI hanya merender event final `response`, `crisis`, atau `error`. Kandidat retrieval mentah
   tidak pernah dikirim ke UI.

### 2.2 FastAPI membuat batas request

`app/api/routes/chat.py` melakukan empat hal sebelum pipeline:

- auth gate opsional: jika Google login dikonfigurasi, request tanpa cookie sesi ditolak 401;
- validasi Pydantic: `message` wajib 1–1500 karakter;
- fixed-window rate limit berbasis IP, default 10 request/menit per proses;
- timeout request, default 240 detik, lalu event `error` dan `done` jika terlampaui.

Setiap request mendapat `request_id` untuk log dan payload `done`.

### 2.3 Safety berjalan sebelum embedding dan LLM

`SafetyGuardrails` tidak melakukan network call. Pesan dinormalisasi (case-fold, typo/slang,
leetspeak, spasi), lalu diperiksa berurutan:

```mermaid
flowchart TD
    M[Pesan] --> N[Normalisasi]
    N --> D{Risiko segera?}
    D -->|ya| C[Event crisis tetap]
    D -->|tidak| H{Distress tinggi?}
    H -->|ya| HD[Retrieval + catatan dukungan manusia]
    H -->|tidak| L{Distress biasa?}
    L -->|ya| SD[Retrieval + nada suportif]
    L -->|tidak| R[Retrieval normal]
```

- `IMMEDIATE_DANGER`: respons tetap; pesan tidak dikirim ke embedding atau LLM.
- `HIGH_DISTRESS`: retrieval boleh jalan, tetapi respons mendapat anjuran menghubungi orang
  tepercaya/tenaga profesional bila keadaan makin berat.
- `DISTRESS`: retrieval normal dengan nada nonmenghakimi.
- `NORMAL`: alur biasa.

Safety check bukan penilaian klinis. Pattern hanya guardrail MVP dan dapat memiliki false positive
atau false negative.

### 2.4 Safety dan routing intent deterministik

Setelah safety aman, `app/rag/query_processing.py` memakai pencocokan lokal deterministik untuk
enam intent: `emotional_reflection`, `quranic_information`, `islamic_guidance`,
`practical_life_guidance`, `general_information`, dan `out_of_scope`. Tidak ada classifier LLM.
Intent emosional, informasi Al-Qur'an, dan panduan Islam boleh lanjut ke retrieval; intent lain
mendapat `scope_limit` sebelum embedding, database retrieval, atau LLM. Query campuran yang punya
tema emosional tetap memprioritaskan kebutuhan emosional; query ambigu meminta penjelasan.

Untuk intent yang lanjut, fungsi yang sama juga mencocokkan kata/tema dari `app/quran/themes.py`,
lalu menambahkan hint retrieval seperti konsep kesedihan, kecemasan, beban, atau makna hidup.
Ini hanya membantu pencarian; sistem tidak menyimpulkan diagnosis.

Pertanyaan yang jelas-jelas bukan refleksi (misalnya harga kripto, cuaca, atau kode Python) ditolak
dengan respons di luar ruang Qalbu sebelum embedding. Respons pipeline memakai `mode` dan
`reason_code` terstruktur agar UI/API tidak perlu menebak dari teks.

### 2.5 Embedding query

Embedding tidak bisa dipilih: selalu `OpenCodeEmbeddingProvider` dengan `qwen3-embedding-8b`
(OpenAI-compatible Embeddings API, `dimensions=768`):

```text
POST {OPENCODE_BASE_URL}/openai/v1/embeddings
model = OPENCODE_EMBEDDING_MODEL (default qwen3-embedding-8b)
dimensions = 768
```

`OPENCODE_API_KEY` wajib; tanpanya startup gagal cepat.

Embedding query disimpan di cache in-memory 15 menit. Cache memakai hash model, dimensi, dan teks;
tidak menyimpan prompt ke disk.

Embedding **dokumen** bukan pekerjaan runtime chat. Dokumen harus sudah di-embed saat indexing dan
vector-nya sudah ada di database sebelum aplikasi dipakai. Mengganti model lewat
`OPENCODE_EMBEDDING_MODEL` berarti seluruh corpus harus di-embed ulang (`sync --reembed`).

### 2.6 Vector search dan parent lookup

`QuranRetriever` menjalankan:

1. Query embedding dari provider terkonfigurasi.
2. SQL pada corpus `qalbu-kemenag-v1`, dengan `match_count` child minimal `TOP_K_RETRIEVAL` dan
   di-oversample menjadi `max(TOP_K_RETRIEVAL, RETRIEVAL_PARENT_K * 4)`.
   - Default `RETRIEVAL_MODE=hybrid`: `match_quran_chunks_hybrid(query_embedding, query_text,
     match_count, corpus_filter, rrf_k)` menjalankan arm dense (cosine, HNSW) dan arm leksikal
     (`to_tsvector('simple', content)` @@ tsquery OR-join dari token alfanumerik >=3 karakter
     yang bukan stopword). Kedua arm dipotong `min(4*match_count, 400)`, lalu digabung dengan
     Reciprocal Rank Fusion berbobot dense: `1/(rrf_k + rank_dense) + 0.25/(rrf_k + rank_leksikal)`,
     `rrf_k=60`. Bobot leksikal `0.25` mencegah satu kecocokan kata literal mengalahkan kemiripan
     semantik. Kolom `score` berisi nilai RRF; `cosine_score` dan `lexical_score` berisi skor
     mentah tiap arm (NULL jika tidak masuk arm itu).
   - `RETRIEVAL_MODE=vector`: `match_quran_chunks(embedding, match_count, corpus_filter)` saja.
3. Buang result dengan skor cosine di bawah `MIN_RETRIEVAL_SCORE` (default `0.32`; hasil evaluasi
   corpus saat ini ada di bagian evaluasi README). Jika kandidat punya `cosine_score`, nilai itu
   wajib lolos ambang meski ia juga cocok leksikal; kandidat leksikal murni (`cosine_score` NULL)
   hanya menjadi fallback.
3a. Jika pesan menyebut rujukan ayat eksplisit (`QS 39:53`, `surah 39 ayat 53`, `ayat 39:53`),
   pipeline mengambil parent langsung lewat `get_verse_documents` dan melewati pencarian semantik.
4. Deduplicate berdasarkan `parent_id`; child terkuat mewakili satu parent.
5. Batasi parent ke `RETRIEVAL_PARENT_K` (default `4`).
6. Ambil row lengkap dari `quran_documents`.
7. Buang dokumen yang memiliki metadata `accusatory=true`.

```mermaid
flowchart LR
    Q[Query embedding] --> RPC[match_quran_chunks]
    RPC --> CH[Child chunks: arabic / translation / tafsir / themes]
    CH --> SCORE[Threshold + ranking]
    SCORE --> DEDUP[Dedup parent_id]
    DEDUP --> PARENT[quran_documents]
    PARENT --> CTX[Context builder]
```

Skor dihitung PostgreSQL sebagai `1 - (embedding <=> query_embedding)`. HNSW index dipakai untuk
cosine search. RPC membatasi jumlah result agar input tidak membesar tanpa batas.

Oversampling child diperlukan karena satu parent dapat memiliki beberapa child yang mirip dengan
query. Tanpa oversampling, child dari satu parent dapat memenuhi `TOP_K_RETRIEVAL` lebih dulu dan
mengurangi jumlah parent unik yang tersedia untuk context. RPC membatasi hasil pada maksimal 100
child; setelah itu aplikasi tetap memilih paling banyak `RETRIEVAL_PARENT_K` parent.

Jika tidak ada parent setelah threshold/filter, pipeline memanggil LLM dalam mode `no_source`:
jawaban personal singkat yang mengakui detail pesan pengguna lalu bertanya klarifikasi. Mode ini
wajib tanpa `references`, tanpa `evidence`, dan tanpa menyebut ayat/surah/tafsir. Jika provider
atau quality gate gagal, respons menjadi teks fallback relevansi jujur. Tidak ada ayat yang
dibuat oleh model.

### 2.7 Context builder

`app/rag/context_builder.py` membentuk blok terstruktur:

```text
<retrieved_context>
SOURCE 1
PARENT_ID: ...
Surah: ...
Ayah: ...
Arabic: [rendered separately by the UI; do not quote or reproduce]
Translation (...): ...
Tafsir (...): ...
Themes: ...
Source status: ...
</retrieved_context>
```

Budget default `MAX_CONTEXT_TOKENS=1800`, sebuah perkiraan token yang dikonversi menjadi budget kata
karena sumbernya prosa Indonesia. Translation dan tafsir dipotong per parent agar context tetap
bounded. Arab sengaja tidak diberikan sebagai teks yang harus ditulis ulang model; UI menampilkan
Arab langsung dari `evidence` sumber.

### 2.8 LLM menghasilkan refleksi terstruktur

Adapter LLM dipilih dari `LLM_PROVIDER`. `OllamaProvider` mengirim system prompt Qalbu, query
user, context retrieval, dan JSON schema `answer`, `references[parent_id]`, `safety_note` ke
`/api/chat` dengan `stream=false`. `GeminiProvider` mengirim payload yang setara ke Interactions
API (`/v1beta/interactions`, `Api-Revision: 2026-05-20`) dengan `response_format` JSON schema dan
`store=false`, sehingga tidak ada retensi percakapan di sisi Google. `OpenCodeProvider` memakai
OpenAI-compatible Chat Completions (`{OPENCODE_BASE_URL}/openai/v1/chat/completions`; default
`https://opencode.ai/inference`, Go `https://opencode.ai/inference/go`) dengan
`response_format: {"type":"json_object"}` untuk `deepseek-v4.1-flash`. `OPENCODE_REASONING_EFFORT`
opsional dikirim sebagai `reasoning_effort` hanya bila tidak kosong. Temperature `0.2`;
natural-language answer dibatasi sekitar 72 kata. Provider retry maksimal tiga kali dengan
backoff eksponensial. Usage respons disimpan di `usage_records` in-memory untuk evaluasi.

Embedding OpenCode memakai OpenAI-compatible Embeddings API
(`/openai/v1/embeddings`) dengan `qwen3-embedding-8b` dan `dimensions=768`. Mengganti model
embedding mewajibkan `scripts.kemenag.sync --reembed` karena ruang vektornya tidak kompatibel.

Aturan prompt penting:

- hanya gunakan konteks retrieval;
- jangan membuat Arab, terjemahan, tafsir, nomor ayat, atau sitasi;
- akui emosi yang benar-benar disebut user;
- kaitkan SOURCE 1;
- bila tafsir ada, awali atribusi dengan `Dalam tafsir yang tersedia,`;
- jangan mendiagnosis, menggurui, menjanjikan kesembuhan, atau menyebut Qalbu sebagai satu-satunya
  bantuan.

Response LLM dicache in-memory 1 jam berdasarkan provider, model, effort, query, context, dan token
budget. `evaluation/llm_eval.py` memilih model LLM lewat pipeline asli: correctness dulu, biaya
kedua, latensi ketiga; kasus adversarial ada di `evaluation/llm_cases.json`.

### 2.9 Validasi sitasi dan kualitas

`CitationValidator` adalah batas kepercayaan utama:

1. Hanya `parent_id` yang benar-benar ada di hasil retrieval yang boleh dipakai.
2. Field surah/ayat yang kosong dilengkapi dari parent retrieved.
3. Field yang bertentangan dengan parent membuat sitasi dibuang.
4. Evidence (Arab, translation, tafsir, status sumber) disalin dari row PostgreSQL, bukan dari LLM.
5. Metadata komunitas menambahkan peringatan provenance.

`assess_contextual_response` menolak draft jika tidak mengakui konteks user, tidak menunjukkan
empati, tidak mencantumkan satu pun parent retrieved, tidak menghubungkan answer ke gagasan nyata
dari Translation/Tafsir/Themes, tidak mengatribusikan tafsir, memakai bahasa menggurui atau janji
hasil, menyisipkan Arab/kutipan/nama surah/nomor ayat/wording Inggris, atau melebihi budget.

Sebelum memanggil model lagi, pipeline mencoba perbaikan deterministik untuk kasus empati yang
hilang dan tanda kutip berlebih. Jika hasilnya lolos quality gate, tidak ada generation kedua.
Jika tidak, model mendapat satu repair prompt. Jika percobaan kedua tetap gagal, UI menerima
`sources-only response`: teks singkat bahwa refleksi AI tidak tersedia, tetapi evidence sumber
tetap ditampilkan.

### 2.10 Event SSE ke browser

Event normal:

```text
event: response
data: {"answer":"...","references":[...],"evidence":[...]}

event: done
data: {"timings":{...},"profile":"...","request_id":"..."}
```

Event krisis hanya berisi respons tetap dan label/kontak yang dikonfigurasi. Event error tidak
membocorkan exception provider ke user.

### 2.11 Ayat Hari Ini dan katalog detail

Homepage juga memuat bar kecil **Ayat Hari Ini**. Jalurnya terpisah dari chat:

```text
tanggal Asia/Jakarta → verse keys manifest → pilihan deterministik
→ parent aktif PostgreSQL → terjemahan + provenance → bar homepage
```

Endpoint `GET /api/v1/dataset/verse-of-day` memilih dari seluruh 282 verse key corpus aktif.
Tanggal produk berganti pukul 00:00 Asia/Jakarta; hasil sama untuk semua pengguna pada tanggal
yang sama. Endpoint ini tidak memanggil embedding, vector search, atau LLM.

Jika parent tidak tersedia atau provenance resmi tidak valid, endpoint mengembalikan error yang
jelas. UI tidak memakai ayat hardcoded.

Item katalog menjadi link keyboard-accessible ke `/dataset/verse/{surah}/{ayah}`. Endpoint detail
mengambil satu parent aktif dan mengembalikan Arab, terjemahan, tafsir jika ada, themes, source,
metadata, dan status provenance. Katalog tetap hanya menampilkan metadata referensi; halaman detail
menampilkan isi sumber yang benar-benar tersedia.

## 3. Data dan parent-child chunking

### 3.1 Sumber data

Folder `data/external/indonesian-quran/` menyimpan snapshot full Quran Indonesia (114 surah,
6.236 ayat, `provenance_status=official_portal`) sebagai artefak referensi.
Runtime **tidak** membaca JSON itu langsung. Runtime membaca corpus yang dipilih oleh `QALBU_CORPUS`
dari PostgreSQL lokal. Nilai defaultnya `qalbu-kemenag-v1`; `qalbu-seed-v1` dipakai untuk rollback.

Sumber aktif corpus `qalbu-kemenag-v1` adalah [API Al-Qur'an Kemenag](https://quran-api.lpmqkemenag.id/alquran/data)
dari LPMQ Kementerian Agama RI. Row aktif menyimpan `source_provider=official_portal` dan
`source_authority=LPMQ Kementerian Agama RI`, lalu provenance tersebut diteruskan ke UI.
Manifest penuh tersedia di `data/manifests/kemenag_full.json`; corpus aktif tetap 282 ayat
sampai backfill penuh dijalankan.

### 3.2 Bentuk tabel

```mermaid
erDiagram
    QURAN_DOCUMENTS ||--o{ QURAN_CHUNKS : "parent_id"
    QURAN_DOCUMENTS {
        text id PK
        smallint surah_number
        text surah_name
        smallint ayah_start
        smallint ayah_end
        text arabic_text
        text translation
        text tafsir
        jsonb themes
        jsonb source
        jsonb metadata
        text corpus
    }
    QURAN_CHUNKS {
        text id PK
        text parent_id FK
        text chunk_type
        text content
        vector_768 embedding
        jsonb metadata
        text corpus
        text embedding_model
        text embedding_fingerprint
    }
```

**Parent** = satu ayat lengkap yang dikembalikan ke UI. Isinya Arab,
terjemahan, tafsir, tema, dan provenance.

**Child** = satu field ayat yang di-embed untuk pencarian. `chunk_type` aktif: `arabic`, `translation`,
`tafsir`, `themes`. Field kosong tidak dibuat. Child menunjuk ke parent lewat `parent_id`; child tidak ditampilkan sebagai
jawaban akhir.

Setiap child diawali satu baris heading `Surah <nama> (<nomor>), ayat <nomor>` (fallback
`Surah <nomor>, ayat <nomor>` bila manifest tidak punya nama surah), lalu body berlabel `Arab:`,
`Terjemahan Kemenag:`, `Tafsir Kemenag:`, atau `Kategori kesehatan mental:`. Kategori tidak
dimasukkan ke heading karena evaluasi menunjukkan heading berkategori menurunkan recall@4
(0.596 -> 0.538 pada 26 kasus), sementara heading nama surah saja naik ke 0.635. Template teks ini
punya versi sendiri di `scripts/kemenag/config.py` (`EMBEDDING_TEMPLATE_VERSION`) dan disimpan di
`metadata.embedding_template`.

### 3.3 Workflow indexing satu kali

```mermaid
flowchart TD
    FILE[Snapshot/source Quran] --> N[Normalisasi metadata]
    N --> P[Upsert quran_documents parent]
    P --> C[Split child per field]
    C --> E[OpenCode qwen3-embedding-8b]
    E --> F[Fingerprint model + dimensi + content]
    F --> V[Insert quran_chunks vector(768)]
    V --> I[HNSW cosine index + RPC]
    I --> READY[Corpus qalbu-kemenag-v1 siap dipakai]
```

Indexing harus memakai model/dimensi yang sama dengan runtime. Jika model atau dimensi berubah,
semua child vector harus di-embed ulang dan schema/RPC harus dimigrasikan bersama. Migration
embedding manifest membantu mendeteksi vector lama. Perubahan template teks chunk tidak butuh
migrasi schema: naikkan `EMBEDDING_TEMPLATE_VERSION`, lalu `scripts.kemenag.sync` menganggap
vector lama stale dan meng-embed ulang
(`python -m scripts.kemenag.sync --reembed --manifest data/manifests/kemenag_corpus_verses.json`).

Repo menyimpan migration schema/index/RPC, tetapi tidak menjalankan indexing otomatis saat server
boot. Startup chat tidak mengulang embedding atau mengubah database.

### 3.4 Mengapa parent–child dan bagaimana klasifikasinya

Parent–child dipakai karena kebutuhan pencarian dan kebutuhan jawaban berbeda:

- **Child untuk precision/recall retrieval.** Arab, terjemahan, tafsir, dan tema di-embed
  terpisah. Query berbahasa Indonesia dapat cocok ke terjemahan, tafsir, atau tema tanpa
  tertutup oleh teks field lain.
- **Parent untuk konteks lengkap.** Setelah child ditemukan, `parent_id` dipakai untuk mengambil
  satu ayat lengkap beserta provenance. Child tidak langsung dikirim sebagai jawaban.
- **Dedup dan context budget.** Beberapa child dari ayat yang sama hanya dihitung sebagai satu
  parent; child dengan skor tertinggi menjadi wakilnya.
- **Perubahan lebih terlokalisasi.** Perubahan label kategori cukup memperbarui child `themes`
  dan metadata terkait, tanpa mengubah struktur parent atau child lain.

Klasifikasi dilakukan secara deterministik dan multi-label, bukan oleh LLM:

1. **Klasifikasi struktur:** setiap field non-kosong menjadi satu `chunk_type`: `arabic`,
   `translation`, `tafsir`, atau `themes`. Field kosong dilewati.
2. **Klasifikasi kategori ayat:** `verse_key` dicocokkan ke
   `data/manifests/mental_health_categories.json`. Satu ayat dapat memiliki beberapa kategori;
   kategori `guardrail_only` seperti self-harm dan krisis tidak masuk ke retrieval themes.
3. **Klasifikasi query:** saat runtime, keyword dari `app/quran/themes.py` dicocokkan dengan
   pesan pengguna. Hasilnya menjadi `possible_themes` dan `retrieval_hints` untuk memperkaya
   embedding query. Ini adalah bantuan retrieval, bukan diagnosis.

```mermaid
flowchart TD
    A[Manifest ayat + manifest kategori] --> B[Fetch dan normalisasi sumber Kemenag]
    A --> C[Lookup verse_key ke kategori multi-label]
    B --> D[Bangun 1 ayat sebagai parent]
    C --> D
    D --> E{Field tersedia?}
    E -->|ya| F[Buat child dengan chunk_type + parent_id]
    E -->|tidak| G[Lewati field]
    F --> H[Embedding OpenCode qwen3-embedding-8b]
    H --> I[Simpan quran_chunks + provenance]
    I --> J[Vector index / RPC]
```

```mermaid
flowchart TD
    Q[Pesan pengguna] --> S[Safety guardrails]
    S -->|Immediate danger| X[Respons krisis tetap]
    S -->|aman| U[Normalisasi + keyword theme]
    U --> E[Embedding query OpenCode]
    E --> R[Search child chunks]
    R --> T[Threshold + ranking + oversampling]
    T --> D[Dedup parent_id; pilih child terkuat]
    D --> P[Fetch quran_documents]
    P --> L[Build context dan panggil LLM]
    L --> V[Citation validator + quality gate]
    V -->|lulus| O[Refleksi + references]
    V -->|gagal| F[Sources-only / fallback]
```

Contoh `QS. 39:53`: satu parent dapat memiliki child `:arabic`, `:translation`, `:tafsir`,
dan `:themes` dengan kategori seperti `rasa_bersalah`, `taubat`, dan `harapan_rahmat`. Jika
retrieval menemukan `:themes`, respons tetap mengambil parent yang sama agar teks dan provenance
lengkap tersedia.

> Batas desain saat ini: child adalah satu field per ayat, bukan pemotongan token bertingkat.
> Jika tafsir menjadi sangat panjang, child tersebut perlu dipecah lagi menjadi sub-child.

### 3.5 Schema database

`db/init/001_schema.sql` membuat schema sekali saat volume PostgreSQL pertama kali dibuat:

1. tabel parent/child dan vector column;
2. corpus partition `qalbu-kemenag-v1` + filter RPC;
3. HNSW index dan tuning `ef_search`;
4. kolom provider/model/dimensi/fingerprint embedding;
5. tabel `qalbu_sync_state` untuk heartbeat dan hasil sync harian.

Database lokal hanya dipakai satu service, jadi tidak ada RLS/role database eksternal. Supabase
memakai schema yang sama lewat `supabase/migrations/`; tabel dan RPC dicabut dari `anon`/
`authenticated`, lalu RLS diaktifkan dengan policy hanya untuk `service_role`. Backend terhubung
sebagai role Postgres lewat pooler, bukan lewat Data API. Koneksi Supabase memakai TLS dengan
hostname verification dan root CA Supabase di `certs/prod-ca-2021.crt`; pooler mode transaksi
(port 6543) mematikan prepared statement. Jika schema berubah setelah volume terisi, tulis
migration baru dan jalankan manual; init script tidak diulang otomatis.

## 4. Cache, privacy, dan batas proses

```mermaid
flowchart LR
    Q[Query] --> QC[Query embedding cache<br/>15 menit / 500 entry]
    C[Context + prompt] --> LC[Ollama cache<br/>1 jam / 500 entry]
    R[Validated response] --> RC[RAG cache<br/>15 menit / 500 entry]
    QC --> MEM[Process memory]
    LC --> MEM
    RC --> MEM
    MEM -->|restart / instance baru| EMPTY[Cache kosong]
```

- Cache memakai Redis bersama (TTL) bila REDIS_URL diset; tanpa REDIS_URL fallback process-local TTL/LRU. Key di-hash, nilai embedding/LLM disimpan dengan TTL; tidak ada file disk.
- Riwayat chat hanya `localStorage` browser untuk fitur Chat Baru; server tidak menyimpan
  percakapan.
- Cookie sesi Google (opsional) hanya menyimpan email, nama, dan URL foto, ditandatangani
  `SESSION_SECRET`; access token Google dibuang setelah profil dibaca.
- Credential database dan provider API hanya dibaca backend dari environment.
- Rate limiter memakai Redis fixed-window bersama bila REDIS_URL diset; fallback process-local sliding window saat Redis tidak dikonfigurasi atau gagal. Batas: fixed window bisa meloloskan burst 2x di batas jendela (shortcut, upgrade ke Lua sliding window bila perlu).
- CPU lokal bisa lambat; cold start model dan latensi inference adalah normal.
- Jika LLM memakai Gemini, teks query dan konteks sumber dikirim ke Gemini. Gemini dipanggil lewat Interactions API
  dengan `store=false`; free tier tetap dapat memakai input untuk peningkatan produk Google.
  Ini harus tercermin di disclaimer UI dan dokumentasi privasi.

## 5. Fallback dan failure matrix

| Kondisi | Yang dilakukan | Yang tidak dilakukan |
|---|---|---|
| Risiko krisis | Respons tetap + kontak terkonfigurasi | Tidak memanggil LLM/embedding |
| Query out-of-scope | Pesan di luar ruang refleksi | Tidak melakukan retrieval |
| Tidak ada parent / skor rendah | `no_source` personalisasi + 1 pertanyaan klarifikasi, tanpa sumber | Tidak mengarang ayat, tidak menampilkan sitasi |
| Terjemahan komunitas belum ada | Tampilkan sumber tanpa refleksi buatan | Tidak menerjemahkan dengan LLM |
| Ollama/Gemini/PostgreSQL/Supabase gagal | Error/fallback sources-only | Tidak membocorkan exception |
| LLM gagal | Tampilkan evidence sumber | Tidak mengarang refleksi |
| Sitasi tidak valid | Buang sitasi dan retry/fallback | Tidak meneruskan parent palsu |
| Quality gate gagal dua kali | Sources-only response | Tidak memaksa output generik |
| Rate limit | HTTP 429 | Tidak memproses request |

## 6. File map untuk membaca kode

Mulai dari sini jika ingin memahami project tanpa membaca semua file:

1. `docs/HANDOFF.md` — urutan baca, peta perubahan, failure playbook.
2. `app/main.py` — bootstrap FastAPI dan static frontend.
3. `app/api/routes/chat.py` — kontrak HTTP/SSE.
4. `app/api/dependencies.py` — wiring provider dan corpus aktif.
5. `app/core/auth.py`, `app/api/routes/auth.py` — sesi Google opsional.
6. `app/rag/pipeline.py` — orkestrator safety → retrieval → generation → fallback.
7. `app/rag/responses.py`, `messages.py` — pembentuk response dan teks fallback.
8. `app/rag/retriever.py` — embedding, threshold, dedup parent.
9. `app/database/queries.py` — SQL vector search dan parent lookup.
10. `app/providers/embeddings/opencode.py` — adapter embedding OpenCode + cache query.
11. `app/providers/llm/ollama.py`, `gemini.py` — adapter LLM + JSON schema + cache.
12. `app/providers/factory.py` — pemilih provider dari environment.
13. `app/rag/citation_validator.py` — provenance/evidence dari sumber.
14. `app/rag/response_quality.py` — quality gate dan repair prompt.
15. `app/safety/guardrails.py` — safety gate deterministik.
16. `frontend/index.html`, `frontend/assets/js/` — UI, SSE parser, evidence renderer, local history.
17. `scripts/kemenag/` — parser portal, dokumen, cache, DB, sinkronisasi manual, dan `auto_sync.py`
    untuk sync harian langsung dari API.
18. `.github/workflows/supabase-sync.yml` — jadwal sync + heartbeat Supabase.
19. `db/init/001_schema.sql`, `supabase/migrations/` — schema, RPC, index, dan state sync.
20. `tests/` — kontrak safety, retrieval, citation, provider, API, dan UI history.

## 7. Cara menjalankan dan memverifikasi

```powershell
Copy-Item .env.example .env
docker compose -f compose.yaml -f compose.dev.yaml up -d --build
docker compose exec ollama ollama pull qwen2.5:3b-instruct
docker compose run --rm qalbu-api python -m scripts.kemenag.sync --manifest data/manifests/kemenag_corpus_verses.json
```

Buka `http://127.0.0.1:8000/`, lalu cek:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/api/health
```

Verifikasi kode:

```powershell
python -m pytest -q
python -m ruff check .
python -m mypy app
```

Health `status=ok` hanya berarti proses hidup. Status `rag=configured` berarti `DATABASE_URL`
atau `SUPABASE_DB_URL` terbaca; field `llm` menunjukkan LLM terpilih dan `embeddings` selalu
`opencode`. Itu belum membuktikan corpus berisi data atau provider siap.

Untuk handoff, baca [`HANDOFF.md`](HANDOFF.md): ada peta perubahan, failure playbook, dan invariant.

## 8. Audit arsitektur: nilai, biaya, dampak

### Nilai

Jalur pendek ini cukup untuk MVP portfolio: satu bahasa, satu corpus, satu pasang provider terpilih,
evidence yang bisa diaudit, dan fallback yang jujur. Guardrail paling penting berada sebelum model
dan sitasi tidak dipercayakan kepada model.

### Biaya yang sengaja diterima

- Cache dan rate limit memakai Redis bersama bila REDIS_URL diset; fallback proses-lokal saat Redis tidak dikonfigurasi atau gagal.
- Indexing corpus dilakukan di luar startup. Scraper membandingkan parent dan child aktual berdasarkan
  `verse_key`, deterministic ID, serta tipe child yang benar-benar memiliki isi; rerun tanpa perubahan
  tidak mengirim ulang row dan tidak menyentuh parent di luar inventory yang diminta. Katalog menghitung
  child dari `quran_chunks` aktual, bukan hanya dari angka manifest.
- Auth Google opsional; tidak ada history server, dashboard evaluasi, reranker, atau routing
  provider dinamis. Provider dipilih lewat environment, bukan per request.
- Retrieval memakai heuristic tema sederhana dan threshold statis.

Menambah komponen itu baru bernilai jika metrik nyata menunjukkan masalah: corpus lebih besar,
multi-instance, kebutuhan audit, atau evaluasi relevansi yang terukur.

### Dampak dan batasan yang harus diketahui

- Kualitas jawaban dibatasi kualitas/coverage corpus `qalbu-kemenag-v1` dan metadata provenance.
- Snapshot Indonesia saat ini belum otomatis berarti resmi Kemenag.
- Kontak krisis harus diisi dan diverifikasi sebelum deployment publik.
- Kapasitas CPU/RAM VPS menentukan latency dan availability model lokal.
- Akses publik tanpa TLS tidak terenkripsi.
- History lokal dapat hilang saat data situs dibersihkan dan tidak cocok untuk perangkat bersama.

### Keputusan pemeliharaan

Jangan menghapus schema init lama tanpa memikirkan volume database yang sudah terisi. Jangan
menambah abstraction provider, reranker, atau database history tanpa kebutuhan terukur. Untuk
perubahan berikutnya, mulai dari test yang gagal atau metrik yang menunjukkan batasan di atas.
