# Qalbu Diagrams

Semua diagram alur project Qalbu. Sumber Mermaid ada di `.mmd`, render SVG dibuat lewat platform
[Mermaid Ink](https://mermaid.ink/) (API publik) dari source yang sama. Untuk mengedit interaktif,
tempel isi `.mmd` ke [Mermaid Live Editor](https://mermaid.live/).

| # | Diagram | Cakupan |
|---|---|---|
| 01 | [Alur request chat](01-request-flow.svg) | End-to-end dari klien sampai SSE: safety, routing, retrieval, LLM, validasi, fallback `no_source` |
| 02 | [Safety guardrails](02-safety-guardrails.svg) | Normalisasi, hard negative, level `IMMEDIATE_DANGER`, `HIGH_DISTRESS`, `DISTRESS`, `NORMAL` |
| 03 | [Intent routing](03-intent-routing.svg) | Skor 6 intent lokal dan pemisahan grounded vs non-grounded |
| 04 | [Retrieval](04-retrieval.svg) | Enrichment query, embedding, dense/hybrid RRF, threshold, parent dedup, context builder |
| 05 | [Generation & quality gate](05-generation-quality-gate.svg) | Prompt grounded, JSON schema, citation validator, repair, retry, `sources_only` |
| 06 | [No-source listening](06-no-source-listening.svg) | Fallback personalisasi tanpa sumber, validator listening, retry, fallback template |
| 07 | [Ingestion & sinkronisasi](07-data-ingestion-sync.svg) | Scrape Kemenag, chunking, embedding, upsert, index, sync GitHub Actions, heartbeat |
| 08 | [Topologi deployment](08-deployment-topology.svg) | Klien, backend bersama, database/provider, target deploy lokal/cloud/Vercel |
| 09 | [Memori & riwayat](09-memory-history.svg) | localStorage, batas riwayat, framing tidak tepercaya, cache proses |
| 10 | [Personal harness](10-personal-harness.svg) | Alur `personal_harness`: profil, chunk, OpenCode embedding/chat, Streamlit |
| 11 | [Evaluasi](11-evaluation.svg) | Routing eval, retrieval eval, verse map, LLM eval, model gate |
| 12 | [Sequence request](12-request-sequence.svg) | Urutan pesan antar komponen untuk satu request chat |
| 13 | [State mode respons](13-response-state.svg) | Transisi mode: crisis, scope_limit, grounded, sources_only, no_source |
| 14 | [Data model](14-data-model.svg) | ER `quran_documents`, `quran_chunks`, `qalbu_sync_state` |

Overview project tetap tersedia di [`../qalbu-flow.svg`](../qalbu-flow.svg).
