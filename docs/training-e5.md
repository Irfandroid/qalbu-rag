# Fine-tune E5 untuk Retrieval Qalbu

Plan: [`docs/superpowers/plans/2026-12-26-finetuned-e5-embedding.md`](superpowers/plans/2026-12-26-finetuned-e5-embedding.md)
Spec: [`docs/superpowers/specs/2026-12-26-finetuned-e5-embedding-design.md`](superpowers/specs/2026-12-26-finetuned-e5-embedding-design.md)

Status: pipeline kode selesai dan teruji; dataset sintetis dan hard negative dibuat di mesin lokal;
training final belum dijalankan (mesin lokal CPU-only 2 core / 8 GB RAM, GPU host diperlukan).

## Baseline (kasus terkunci, vector-only, threshold sweep 0.1-0.8)

| model | split | recall@1 | recall@4 | MRR | ndcg@4 | ceiling recall@10 |
|---|---|---|---|---|---|---|
| OpenCode `qwen3-embedding-8b` | dev (32) | 0.094 | 0.297 | 0.294 | 0.248 | 0.422 |
| OpenCode `qwen3-embedding-8b` | test (69) | 0.244 | 0.449 | 0.553 | 0.433 | 0.643 |
| E5 base `intfloat/multilingual-e5-base` | dev (32) | 0.031 | 0.156 | 0.133 | 0.121 | 0.266 |
| E5 base `intfloat/multilingual-e5-base` | test (69) | 0.104 | 0.271 | 0.261 | 0.230 | 0.391 |

Report: `evaluation/dev-baseline.json`, `evaluation/test-baseline.json`, `evaluation/dev-e5base.json`,
`evaluation/test-e5base.json`.

Gate lulus untuk model fine-tune bila pada test: `wide_recall_at_10` > 0.643 (qwen) dan > 0.391 (E5 base),
`wide_mrr` > 0.576, `recall@4` >= 0.449, empty rate <= baseline + 0.02.

## Dataset

- `data/training/query_pairs.jsonl`: 1157 query sintetis dari 332 chunk (translation/tafsir, parent
  yang ada di kasus test/dev dikecualikan). Generator OpenCode `qwen3.8-flash`, estimasi biaya US$0.1916,
  cache `data/training/query_cache.json`.
- `data/training/review_report.json`: review row (0 gagal validasi, 0 sitasi ayat, 0 copy chunk;
  54 query bentuk pertanyaan tanpa kata ganti orang pertama diterima).
- `data/training/triplets.jsonl`: 2314 triplet dari E5 base (2 negatif per query, 1157 query).
  Validasi: 0 gagal `validate_triplet`, 0 negatif berbagi parent/chunk dengan positif.

Bundel siap unggah: `dist/qalbu-e5-gpu-bundle.zip` (9,2 MB, 159 file; tanpa `.env`, tanpa cache).
Isinya: kode `app/`, `evaluation/`, `training/`, `scripts/`, data manifest/raw corpus, dataset training,
kasus eval terkunci, `requirements*.txt`, dokumen ini. `dist/`, `models/`, `data/training/` ada di
`.gitignore`.

## Status percobaan lokal

Training CPU lokal dicoba lalu dihentikan: terukur 58-70 detik/step (2 triplet/step) setelah
throttling, sehingga 1 epoch = 1157 step ≈ 21-30 jam, 3 epoch ≈ 60-90 jam. Mesin 2 core / 8 GB
tidak layak. Benchmark dingin sempat 28,6 detik/step, tidak bertahan di beban penuh.

Staging Kaggle siap di `dist/kaggle-run/` (dataset berisi bundel + kernel `qalbu-e5-train.ipynb`
yang menjalankan train 3 epoch batch 16, export ONNX, dev report, select-threshold, test report,
dan `model_gate compare`). Butuh kredensial: token API Kaggle di `~/.kaggle/access_token` atau
`~/.kaggle/kaggle.json`, lalu `python dist/kaggle-run/push.py`. Lihat `dist/kaggle-run/RUN.md`.

## Training di GPU host (Kaggle / Colab, >= 16 GB VRAM)

```bash
pip install -r requirements-train.txt
python -m training.train_e5 \
  --train-file data/training/triplets.jsonl \
  --dev-cases evaluation/retrieval_dev_cases.json \
  --output-dir training_artifacts/e5-finetuned \
  --epochs 3
python -m training.export_onnx \
  --model-dir training_artifacts/e5-finetuned/best \
  --output-dir models/qalbu-e5-base-v1
```

## Hasil run 1 (`mirfana/qalbu-e5-finetune` v6 di Kaggle T4)

Training: 2314 triplet, batch 16, 3 epoch, lr 1.5e-5, max_seq 512, satu T4 (CUDA_VISIBLE_DEVICES=0).
Dev per epoch (ceiling recall@10 / ceiling MRR): ep1 0.547/0.419, ep2 0.547/0.424 (best), ep3 0.531/0.411.
Threshold terpilih dari dev: 0.2.

Gate test (69 kasus) — **FAILED**:

| model | wide_recall_at_10 | wide_mrr | recall@4 | empty |
|---|---|---|---|---|
| qwen3-embedding-8b | 0.643 | 0.576 | 0.449 | 0.000 |
| E5 base | 0.391 | 0.285 | 0.271 | 0.000 |
| E5 fine-tuned run 1 | 0.568 | 0.427 | 0.411 | 0.000 |

Bootstrap finetuned vs qwen: wide_recall@10 -0.075 [-0.203, 0.060], wide_mrr -0.149 [-0.284, -0.015].
Finetuned vs E5 base: +0.176 [0.036, 0.316] recall, +0.143 [0.011, 0.268] MRR.
Report: `evaluation/dev-e5ft.json`, `evaluation/test-e5ft.json`, `evaluation/model-comparison.json`.
Default produksi tetap qwen; `LOCAL_EMBEDDING_DIR` tidak diset.

## Iterasi lanjutan (semua di Kaggle free T4, tanpa API berbayar)

Perubahan kumulatif: prefix `query: `/`passage: ` di training, dataset v2 (2148 query, termasuk chunk
`themes`), filter triplet dengan margin guru qwen > 0 (2126 baris, 1348 anchor), multi-negatif per
anchor, `train_distill` (MarginMSE + MNRL), `model_soup`.

Hasil test 69 kasus (gate butuh: recall@10 > 0.6425, MRR > 0.5761, recall@4 >= 0.4493, empty <= 0.02):

| run | perubahan | wide_recall@10 | wide_mrr | recall@4 | gate |
|---|---|---|---|---|---|
| v11 | MNRL, triplet terfilter, multi-neg | 0.6256 | 0.5107 | 0.4130 | fail |
| v14 | soup 3 seed MNRL | 0.6256 | 0.5246 | 0.4348 | fail |
| **v16** | distill MarginMSE+MNRL, lr 1.5e-5, batch 8, 4 epoch | **0.6256** | **0.5523** | **0.4710** | fail 2/4 (recall@4, empty PASS) |
| v17/v18 | distill soup 2/4 epoch | 0.5676 | 0.4273 | 0.4106 | fail |
| v19 | distill lr 1e-5 / margin 0.05 | 0.5676 | 0.4165 | 0.4058 | fail |
| v20 | distill batch 16 | 0.5459 | 0.4425 | 0.4106 | fail |
| v21 | soup lintas LR (1.5e-5 + 1e-5) | 0.5966 | 0.4037 | 0.3913 | fail |

Model terbaik: v16 single distill (slot recall@4 sudah lulus gate; sisa recall@10 -0.0169 = ~1,2 kasus,
MRR -0.0238). Varians antar seed besar; soup dan perubahan LR/batch menurunkan hasil.

| v21 | soup lintas LR (1.5e-5 + 1e-5) | 0.5966 | 0.4037 | 0.3913 | fail |
| v22 | distill 4 seed, pilih single terbaik dev | 0.5700 | 0.4982 | 0.3816 | fail |

v22 mengukur ulang varians: config seed 42 yang identik dengan v16 memberi dev MRR 0.488 (v16: 0.561).
Artinya keunggulan v16 sebagian besar noise run; dev MRR per seed 0.488-0.516, test 0.57-0.60.
Plateau: tanpa data tambahan berbayar atau model lebih besar (tidak kompatibel `vector(768)`), gate
tidak tercapai. Keputusan: default tetap qwen3-embedding-8b; `LOCAL_EMBEDDING_DIR` tidak diset.

Data free tambahan: `training/generate_local_queries.py` (Ollama `qwen2.5:3b`) menghasilkan 293 query
(`data/training/query_pairs_ollama.jsonl`, $0), kualitas di bawah prompt v2; belum dipakai training.

## Setelah training

```bash
# dev report model fine-tune (butuh LocalOnnxEmbeddingProvider)
LOCAL_EMBEDDING_DIR=models/qalbu-e5-base-v1 LOCAL_EMBEDDING_MODEL=qalbu-e5-base-v1 \
  python -m evaluation.retrieval_eval --cases evaluation/retrieval_dev_cases.json \
  --thresholds "0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8" --json evaluation/dev-e5ft.json
python -m evaluation.model_gate select-threshold \
  --report evaluation/dev-e5ft.json --baseline-report evaluation/dev-baseline.json
python -m evaluation.model_gate compare \
  --baseline evaluation/test-baseline.json \
  --e5-base evaluation/test-e5base.json \
  --finetune evaluation/test-e5ft.json \
  --out evaluation/model-comparison.json
```

Default produksi tetap OpenCode `qwen3-embedding-8b` sampai gate lulus. Rollback: kosongkan
`LOCAL_EMBEDDING_DIR`.

## Belum dilakukan

- Training dan export ONNX belum dijalankan.
- `evaluation/model-comparison.json` belum ada.
- Re-embed corpus Supabase belum dilakukan (perlu konfirmasi operator karena menulis ulang vektor).
