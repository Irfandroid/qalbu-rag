# Desain: Embedding Model Milik Sendiri untuk Qalbu

Tanggal: 2026-12-26
Status: disetujui

## 1. Intent dan alasan

Qalbu saat ini memakai `qwen3-embedding-8b` lewat OpenCode. Eval lama pada corpus
`qalbu-kemenag-v1` tercatat dari EmbeddingGemma/Ollama (`recall@4=0.601`, `MRR=0.583`,
`NDCG@4=0.519` pada 23 kasus yang di-route ke retrieval), tetapi baseline OpenCode saat
ini harus diukur ulang dengan kasus yang sama sebelum dibandingkan. Korpus hanya 282
dokumen / 1.071 chunk, dan kueri pengguna adalah bahasa Indonesia emosional yang harus
memetakan ke terjemahan/tafsir Quran.

Tujuan proyek ini: memproduksi satu embedding bi-encoder fine-tune yang dimiliki Qalbu
sendiri, bisa dijalankan tanpa API embedding cloud, dan terbukti lebih baik pada eval
retrieval Qalbu dibanding baseline sebelum dipakai produksi.

Pendekatan yang dipilih: **fine-tune penuh `intfloat/multilingual-e5-base` (768 dimensi)**.
Alternatif yang ditolak:

- LoRA pada EmbeddingGemma: lebih hemat VRAM, tetapi rantai merge adapter ke format
  serving lebih rapuh.
- From scratch / Word2Vec: data 1.071 chunk terlalu kecil untuk retrieval modern.
- Tetap memakai OpenCode `qwen3-embedding-8b`: tidak memenuhi tujuan memiliki model
  sendiri dan butuh API cloud.

## 2. Goals

1. Model fine-tune 768 dimensi yang dilatih dari pasangan query–passage Qalbu.
2. Pipeline data yang reproducible: query sintetis bahasa Indonesia, positive chunk,
   hard negative, deduplikasi, dan pemisahan eval yang bersih.
3. Eval yang membandingkan tiga model pada kasus yang sama: `qwen3-embedding-8b` OpenCode
   (baseline saat ini), E5 base, dan E5 fine-tune.
4. Model bisa disajikan lokal di Qalbu lewat provider embedding baru, lalu seluruh corpus
   di-re-embed dengan mekanisme `sync --reembed` yang sudah ada.
5. Rollback mudah: kembali ke OpenCode `qwen3-embedding-8b` tanpa migrasi schema.

## 3. Non-goals

- Tidak mengganti LLM, pipeline RAG, safety gate, routing intent, atau frontend.
- Tidak mengubah dimensi vector atau schema pgvector; tetap `vector(768)`.
- Tidak melakukan training from scratch.
- Tidak mengubah chunking/ingestion corpus pada versi ini.
- Tidak mengganti default provider di `.env` sebelum model lulus gate evaluasi.
- Tidak menambah penilaian klinis atau mengubah cakupan produk.

## 4. Anti-goals

- Model tidak lolos gate eval tetapi tetap dijadikan default.
- Data eval/sintetis bocor ke training, atau hasil dilaporkan pada set yang sama untuk
  memilih hyperparameter dan mengklaim skor akhir.
- Prefix query/passage berbeda antara training dan inference.
- Vektor OpenCode lama dibiarkan berlabel model baru setelah pindah provider.
- Menerapkan model yang membuat latency produksi tak dapat diterima.

## 5. Constraints

- **Dimensi wajib 768.** `Settings.embedding_dimension_matches_vector_schema` menolak
  nilai lain, dan schema/RPC memakai `vector(768)`.
- **Corpus kecil.** 282 dokumen, 1.071 chunk; training pair harus sintetis dan
  hard-negative mining wajib untuk memberi sinyal cukup.
- **Panjang konteks E5 base 512 token.** Chunk `tafsir` bisa sangat panjang (median
  ~234 kata, p95 ~865 kata); konten di luar 512 token terpotong. Training dan inference
  harus memotong dengan aturan yang sama. Ini risiko yang harus diukur di eval.
- **Hardware lokal:** mesin pengembangan tidak punya GPU NVIDIA dan hanya ~8 GB RAM.
  Full fine-tune dijalankan di GPU sewa (target kelas T4/L4/16 GB VRAM); inference akhir
  harus CPU-friendly.
- **Runtime Qalbu sederhana:** deployment lokal memakai Docker Compose; deployment cloud
  Render tidak membawa GPU. Serving model harus ringan dan tidak menambah torch di
  runtime aplikasi.
- Dependensi training tidak boleh masuk runtime produksi.

## 6. Desain

### 6.1 Model dan kontrak inference

- Base model: `intfloat/multilingual-e5-base`, output 768 dimensi.
- Prefix mengikuti kontrak E5 dan identik saat training/inference:
  - query: `query: <teks>`
  - passage/dokumen: `passage: <teks>`
- `max_seq_length = 512` token; passage yang lebih panjang dipotong.
- Pooling: mean pooling memakai attention mask, lalu L2 normalization.
- Format serving: ONNX Runtime di dalam proses `qalbu-api`; bukan Ollama/GGUF, untuk
  menghindari konversi BERT ke GGUF dan menjaga deployment ringan.
- File artefak model di direktori model (contoh `models/qalbu-e5-base-v1/`):
  - `model.onnx` (fp32; varian int8 hanya dipakai jika tidak menurunkan eval)
  - file tokenizer Hugging Face yang dibutuhkan `tokenizers` (`tokenizer.json`,
    `tokenizer_config.json`, `special_tokens_map.json`)
- Runtime hanya butuh `onnxruntime` dan `tokenizers` (dan numpy yang sudah tersedia jika
  diperlukan). `torch`/`sentence-transformers` hanya untuk training/export.
- Inference dijalankan di thread terpisah (`asyncio.to_thread`) agar tidak memblokir event
  loop FastAPI.
- Provider menolak output yang dimensinya bukan 768.

### 6.2 Data training

Bangun dataset dari corpus yang sama dengan ingestion (`scripts.kemenag.documents`), bukan
dari salinan teks terpisah.

- **Holdout by parent verse.** Semua `expected` verse key di set dev dan test dikeluarkan
  dari sumber pembuatan training query. Model dievaluasi pada ayat yang tidak menjadi
  target training query; chunk-nya tetap ada di corpus retrieval sebagai kandidat negatif.
- **Sumber query sintetis:** OpenCode API (model dikonfigurasi lewat env, misalnya model
  chat murah yang sudah dipakai Qalbu) membuat kueri pendek bahasa Indonesia, sudut
  pandang orang pertama, bergaya keluhan/refleksi pengguna. Prompt melarang menyebut
  surah/nomor ayat, menyalin kalimat panjang, atau memakai istilah diagnosis. Yang dikirim
  hanya teks publik corpus Kemenag, bukan riwayat chat, `.env`, atau data user. Semua
  respons di-cache ke disk bersama ID model, versi prompt, dan waktu pembuatan agar bisa
  direproduksi tanpa memanggil ulang API; tulis batas biaya aman (misalnya berhenti saat
  estimasi mencapai US$5) dan laporkan pemakaian aktual.
- **Positive pair:** query dibuat dari satu chunk `translation` atau `tafsir`, dan
  positive-nya adalah chunk itu sendiri. `arabic` dan `themes` tidak dijadikan sumber
  query utama pada v1. Untuk chunk yang terpotong 512 token, query dibuat dari bagian
  awal yang akan di-embed agar pasangan tidak mustahil dipelajari.
- **Input query harus sama dengan produksi.** `QuranRetriever.search` memanggil
  `enrich_query(query)` sebelum embedding. Karena itu, sebelum dipasangkan dengan positive,
  query sintetis mentah diproses dulu dengan `enrich_query(raw)[0]`; hasil enriched itulah
  yang di-encode untuk training dan hard-negative mining. `raw_query` dan
  `processed_query` sama-sama disimpan di JSONL. Eval yang sudah ada sudah memakai
  `enrich_query`, jadi training dan inference memakai distribusi input yang sama.
- **Jumlah target:** sekitar 3–5 query valid per chunk `translation`/`tafsir` pada dokumen
  training, setelah deduplikasi.
- **Hard negative:** encode query dan seluruh chunk dengan E5 base; ambil 2–4 chunk
  berbeda-parent dengan skor tinggi sebagai kandidat negatif, buang chunk dari parent yang
  sama dengan positive. Boleh tambah negatif leksikal (BM25) sebagai pelengkap. Simpan
  sebagai triplet eksplisit query–positive–negative.
- **Deduplikasi dan leakage guard:** buang query identik/near-duplicate (normalisasi
  lowercase dan kemiripan n-gram karakter) serta query yang mirip dengan kasus eval.
- **Format data:** JSONL dengan field minimal:
  `raw_query`, `processed_query`, `positive_chunk_id`, `positive_text`,
  `negative_chunk_id`, `negative_text`, `target_parent_id`, `source_chunk_type`, `split`.
  `processed_query` wajib hasil `enrich_query(raw_query)[0]`.
  Teks disimpan atau dapat direkonstruksi deterministik dari corpus; ID chunk wajib
  mengikuti ID corpus.
- **Artefak:** dataset generated dan checkpoint model tidak di-commit ke git; hanya skrip,
  prompt, konfigurasi, dan laporan ringkas yang masuk repo. Dataset disimpan di folder
  kerja/artefak yang di-ignore.
- **Review triplet:** minimal 10% triplet diperiksa agent dengan checklist terstruktur:
  positive benar-benar menjawab query, negative bukan jawaban valid, tidak ada nomor
  ayat/klaim di query, dan panjang/format sesuai. Hasil review dicatat di artefak dataset;
  triplet yang gagal dibuang. Karena penulis dan pemeriksa sama-sama agent, risiko bias
  diterima dan dimitigasi dengan checklist eksplisit serta laporan sampel.

### 6.3 Training

- Library: `sentence-transformers` dan `datasets`/`accelerate` di requirements training
  terpisah; versi di-pin saat implementasi.
- Loss: contrastive multiple-negatives/InfoNCE dengan in-batch negatives dan hard negative
  eksplisit. Jika API loss tidak mendukung triplet campuran dengan stabil, pakai pasangan
  query–positive dan masukkan hard negative lewat mekanisme loss yang setara; yang penting
  hard negative benar-benar ikut dihitung sebagai negatif.
- Hyperparameter awal:
  - base `intfloat/multilingual-e5-base`
  - `max_seq_length=512`
  - effective batch 64 (micro-batch 16/32 + gradient accumulation sesuai VRAM)
  - learning rate sekitar `1e-5`–`2e-5`, warmup ~10%, weight decay 0.01
  - 2–3 epoch; checkpoint dipilih berdasarkan dev recall, bukan test
  - mixed precision fp16/bf16 sesuai GPU; gradient checkpointing bila VRAM mepet
- Evaluasi tiap epoch pada dev set (threshold-free dulu). Simpan checkpoint terbaik.
- Export: checkpoint terbaik diekspor ke ONNX fp32. Quantization int8 dinamis boleh
  dibuat sebagai kandidat terpisah, tetapi hanya dipakai jika eval tidak turun material.
- Reproducibility: seed tetap, simpan commit hash, versi library, config training, dan
  checksum artefak di laporan.

### 6.4 Eval dan gate rilis

- Perluas set kasus eval sebelum training final:
  - test terkunci: minimal 60 kasus grounded + 10 refusal; mulai dari 33 grounded + 4
    refusal yang sudah ada, tambah kasus baru yang diverifikasi.
  - dev: minimal 30 kasus grounded + 5 refusal, terpisah dari test, untuk memilih
    checkpoint dan threshold.
  - setiap kasus tetap berisi 1–3 verse key yang dapat diterima; kasus refusal expected
    kosong.
- Penyusunan dan verifikasi kasus eval baru dikerjakan agent tanpa gate anotasi manusia.
  Setiap kasus baru harus bisa dilacak ke verse key target dan chunk yang mendukung,
  lolos validasi schema, tidak menduplikasi query training, dan diperiksa terhadap teks
  corpus. Test dikunci sebelum training final agar tidak ikut berubah setelah melihat skor.
  Keterbatasan: label dan verifikasi berasal dari agent yang sama, jadi klaim evaluasi
  dilaporkan sebagai bukti internal, bukan anotasi ahli independen.
- Tambah argumen `--cases` pada `evaluation/retrieval_eval.py` agar dev dan test bisa
  dijalankan terpisah tanpa mengubah default path.
- Model yang dibandingkan pada test yang sama:
  1. OpenCode `qwen3-embedding-8b` (baseline produksi saat ini)
  2. E5 base tanpa fine-tune
  3. E5 fine-tune
- Metrik utama: ceiling Recall@10 dan MRR (bebas threshold), lalu Recall@4 produksi, NDCG@4,
  empty rate, dan latency p50/p95.
- Threshold `MIN_RETRIEVAL_SCORE` dikalibrasi pada dev untuk tiap model, bukan pada test.
  Distribusi skor E5 berbeda dari baseline OpenCode, jadi threshold lama tidak otomatis
  berlaku. Kebijakan pemilihan threshold (dipilih penulis desain): untuk tiap model,
  pilih threshold di kandidat sweep yang memaksimalkan Recall@4 pada dev dengan syarat
  empty rate dev tidak lebih buruk dari baseline OpenCode; jika ada seri, pilih threshold
  lebih tinggi. Threshold hasil dev dibekukan sebelum test dijalankan.
- Gate lulus bila (dipilih penulis desain):
  - pada test terkunci, fine-tune mengalahkan baseline OpenCode dan E5 base pada kedua
    metrik utama threshold-free: ceiling Recall@10 dan MRR (minimal kedua point estimate
    lebih tinggi);
  - setelah threshold dev dibekukan, Recall@4 produksi test >= baseline OpenCode dan empty
    rate <= baseline OpenCode + 0.02;
  - tidak ada regression pada test refusal akibat perubahan provider (routing tetap
    deterministik dan tidak diubah);
  - latency retrieval p95 pada environment target yang disepakati tetap dalam budget
    (target awal: <= 500 ms untuk query embedding + retrieval; ukur juga varian int8).
- Laporkan paired comparison per kasus dan confidence interval bootstrap. Karena test
  set kecil, CI bisa saja memuat nol walau point estimate menang; hasil harus dilaporkan
  apa adanya dan tidak boleh diklaim signifikan bila CI memuat nol.
- Test terkunci dipakai sekali untuk kandidat final. Jika gate gagal, perbaikan data,
  hyperparameter, atau threshold hanya boleh memakai dev; evaluasi ulang pada test yang
  sama dicatat sebagai "second look". Jika perlu lebih dari dua kali melihat test,
  buat test baru dari pool kasus yang belum pernah dipakai.
- Jika gate gagal: jangan ganti default. Simpan laporan dan coba perbaikan data/hyperparam
  pada dev, atau hentikan proyek.

### 6.5 Integrasi ke Qalbu

- Tambah `EmbeddingProvider` lokal: `app/providers/embeddings/local.py`.
- Kode saat ini selalu memakai OpenCode dan tidak punya sumbu `EMBEDDING_PROVIDER`. Agar
  perubahan minimal dan default aman, tambahkan setting opsional:
  - `LOCAL_EMBEDDING_MODEL` (identitas model, default `qalbu-e5-base-v1`)
  - `LOCAL_EMBEDDING_DIR` (path direktori artefak ONNX + tokenizer; default kosong)
- `app/providers/factory.py`:
  - `build_embedding_provider`: jika `LOCAL_EMBEDDING_DIR` diisi, buat provider lokal;
    selain itu tetap OpenCode seperti sekarang.
  - `embedding_identity`: `("local", settings.local_embedding_model)` jika
    `LOCAL_EMBEDDING_DIR` diisi; selain itu `("opencode", settings.opencode_embedding_model)`.
- `app/api/routes/health.py`: laporkan `"local"` bila provider lokal aktif, selain itu
  `"opencode"` seperti sekarang.
- Provider lokal mengimplementasikan kontrak yang sama dengan provider lain:
  - `embed_query` memakai prefix query
  - `embed_documents` memakai prefix passage
  - cache query in-memory seperti provider lain
  - `fingerprint(content)` memasukkan versi manifest, model, dimensi, prefix, dan konten
  - `manifest_version` unik untuk provider/model ini
- `embedding_provider/model/version/fingerprint` tersimpan per chunk lewat sync yang
  sudah ada; `vector_source_changed` memaksa re-embed saat identitas berubah.
- Setelah gate lulus, deploy model + isi `LOCAL_EMBEDDING_DIR`, jalankan
  `python -m scripts.kemenag.sync --reembed`, lalu verifikasi `/api/health` dan eval ulang.
- Rollback: kosongkan `LOCAL_EMBEDDING_DIR` agar kembali ke OpenCode
  `qwen3-embedding-8b`, lalu `sync --reembed`. Tidak ada migrasi schema.
- Target runtime yang disepakati: **lokal/VPS CPU dengan RAM 8 GB saja**. Render free
  tier 512 MB bukan target; deployment cloud tetap memakai OpenCode `qwen3-embedding-8b`
  dan tidak memuat model ini.
- Pengiriman artefak model ke runtime lokal/VPS: mount direktori
  `models/qalbu-e5-base-v1/` sebagai volume read-only atau taruh di path yang dikonfigurasi
  lewat `LOCAL_EMBEDDING_DIR`; jangan commit bobot besar ke git. Checksum artefak dicatat
  di dokumentasi rilis. UKUR memori total bersama Ollama chat model dan PostgreSQL di VPS
  8 GB sebelum deploy; fp32 default, int8 hanya jika lolos eval dan dibutuhkan untuk ruang
  atau latency.

### 6.6 Perubahan file yang diharapkan

- `app/core/config.py`: setting `local_embedding_model` dan `local_embedding_dir`;
  validasi 768 tetap.
- `app/providers/embeddings/local.py`: provider ONNX baru.
- `app/providers/factory.py`: wiring provider dan identity.
- `app/api/routes/health.py`: label embeddings dinamis (`local`/`opencode`).
- `requirements.txt`: dependensi runtime ringan (`onnxruntime`, `tokenizers`).
- `requirements-train.txt` (baru): dependensi training/export.
- `training/` (baru): builder dataset, validator, training script, export ONNX, prompt.
- `evaluation/retrieval_eval.py`: argumen `--cases`; tetap kompatibel dengan pemanggilan
  lama.
- `evaluation/retrieval_cases.json`: test terkunci diperluas.
- `evaluation/retrieval_dev_cases.json` (baru): dev set.
- laporan eval model di `evaluation/` (JSON ringkas, tanpa data sensitif).
- `tests/`: unit test provider lokal (dengan session/tokenizer tiruan), config/factory,
  `--cases`, dan logika split/deduplikasi dataset.
- `Docker/Compose docs`: mount atau cara menyediakan artefak model di lokal/VPS.
- Dokumentasi training dan cara rollback.

## 7. Hal yang diserahkan ke builder

- Struktur skrip training yang rapi dan prompt generator query.
- Pemilihan versi library, API loss yang tepat, dan detail optimizer/scheduler.
- Implementasi pooling/ONNX dan penanganan batch/padding.
- Detail argumen CLI training/export/eval.
- Cara paling praktis mengemas artefak model ke Docker lokal/VPS tanpa membocorkan
  rahasia atau meng-commit bobot besar.
- Penulisan test unit yang memadai untuk kode baru.

## 8. Keputusan yang diambil penulis desain

- Input training dan mining adalah output `enrich_query(raw)[0]`, sama seperti produksi.
- Gate utama memakai point estimate ceiling Recall@10 dan MRR; paired bootstrap tetap
  dilaporkan dan signifikansi tidak diklaim jika CI memuat nol.
- Threshold dipilih di dev dengan aturan: maksimalkan Recall@4 selama empty rate dev
  tidak lebih buruk dari baseline OpenCode `qwen3-embedding-8b`.
- Test terkunci dipakai maksimal dua "look"; setelah itu harus ada test baru.
- Agent menyusun, memverifikasi, dan mereview kasus eval serta 10% triplet; tidak ada gate
  anotasi manusia. Hasil dilaporkan sebagai bukti internal.
- Target runtime hanya lokal/VPS CPU 8 GB; Render tetap memakai provider cloud.
- Generator query sintetis memakai OpenCode API; hanya teks publik corpus yang dikirim,
  output di-cache, dan biaya dibatasi.

## 9. Risiko utama

- Fine-tune pada data sintetis bisa belajar pola generator, bukan relevansi Quran; eval
  manusia dan hard-negative review harus ketat.
- Chunk `tafsir` panjang terpotong 512 token; bisa menurunkan retrieval tafsir.
- Hard negative bisa salah label karena ada ayat lain yang juga relevan secara semantik.
- Dataset eval kecil membuat skor noisy; butuh bootstrap dan set terkunci yang cukup.
- Menjalankan ONNX di CPU VPS bisa menambah latency/memori; ukur sebelum deploy.
- Kualitas model bergantung pada akses GPU sewa dan bobot/base model Hugging Face yang
  belum diverifikasi pada mesin ini.
