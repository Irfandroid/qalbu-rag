# Qalbu RAG — Personalised RAG Harness (OpenCode)

Harness pribadi untuk Irfan. Tujuannya memberi jawaban yang terpersonalisasi
dengan konteks memori profil (`data/profil_irfan.txt`), bukan saran template
generik. Retrieval memakai embedding OpenCode `qwen3-embedding-8b` (cosine
similarity lokal), generasi memakai chat OpenCode (`deepseek-v4.1-flash`).

Folder ini prototype terisolasi. Project Qalbu utama di root tidak diubah.

## Instalasi

```bash
cd personal_harness
pip install -r requirements.txt
```

Atau pakai environment project root yang sudah punya `httpx`, `numpy`,
`python-dotenv`, dan `streamlit`.

## Setup

Prototype membaca `personal_harness/.env` lebih dulu; kalau tidak ada, ia
memakai `.env` root Qalbu (`OPENCODE_API_KEY` sudah di sana).

Kalau mau `.env` sendiri:

```bash
cp .env.example .env
```

Isi `OPENCODE_API_KEY` (`oc_sk_...`). Opsional: `OPENCODE_BASE_URL`
(default `https://opencode.ai/inference`), `OPENCODE_MODEL`,
`OPENCODE_EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` (default 768),
`OPENCODE_REASONING_EFFORT`. `.env` sudah masuk `.gitignore`.

## Menjalankan

```bash
cd personal_harness
streamlit run app.py
```

Lalu tulis pertanyaan, klik **Dapatkan Jawaban Personal**.

## Menambah memori

Taruh file `.txt` baru di `data/`. Semua `.txt` dimuat ulang saat aplikasi
dijalankan, dipecah per 500 karakter dengan overlap 50, lalu di-embed sekali
per proses (di-cache oleh `@st.cache_resource`).
