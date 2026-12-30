# Data MVP

`external/indonesian-quran/` menyimpan snapshot lengkap 114 surah / 6.236 ayat dari API resmi
Kemenag (`provenance_status: official_portal`, sumber portal `getAyat` dengan fallback API publik
`quran.kemenag.go.id`) sebagai artefak referensi/seed. Runtime chat tidak membaca file ini langsung;
runtime mengambil corpus `qalbu-kemenag-v1` dari PostgreSQL lokal atau Supabase.

Corpus aktif `qalbu-kemenag-v1` mengambil ayat, terjemahan, dan tafsir dari
[API Al-Qur'an Kemenag](https://quran-api.lpmqkemenag.id/alquran/data), LPMQ Kementerian Agama RI.
Provenance disimpan pada kolom `source` dan `metadata` di `quran_documents`.

Parent corpus baru berisi satu ayat per `quran_documents`. Setiap field yang tersedia dibuat
sebagai child embedding terpisah (`arabic`, `translation`, `tafsir`, atau `themes`) di
`quran_chunks`. Corpus lama `qalbu-seed-v1` dipertahankan sebagai rollback.

Setiap respons tetap menampilkan Arab, terjemahan, tafsir, dan provenance dari row PostgreSQL.
Jangan menaruh credential atau percakapan pengguna di folder data.

## Taxonomy kesehatan mental

`manifests/mental_health_categories.json` memetakan kondisi emosional ke ayat yang sudah
terverifikasi di corpus aktif Kemenag. Sinkronkan label ke corpus PostgreSQL dan re-embed chunk yang
berubah dengan:

```powershell
python -m scripts.sync_mental_health_categories --dry-run
python -m scripts.sync_mental_health_categories
```

Kategori keselamatan (`self_harm`, ide bunuh diri, psikosis, dan krisis berat) hanya dipakai oleh
safety guardrail dan tidak pernah dipakai untuk mencari atau membuat ayat. Kategori yang belum
memiliki ayat pada corpus ditandai `recommended_verse_keys` dan menunggu fetch API Kemenag; ayat
tidak boleh ditambahkan hanya berdasarkan kemiripan kata.

## Manifest ayat dan tafsir Kemenag

Daftar 100 rentang ayat refleksi yang diminta ada di
`manifests/kemenag_reflection_verses.json`. Periksa coverage terhadap corpus:

```powershell
python -m scripts.scrape_kemenag_manifest --dry-run
```

Inventaris kanonik corpus aktif ada di `manifests/kemenag_corpus_verses.json` (282 ayat).
Checklist subset hasil retrieval ada di `manifests/kemenag_retrieved_verses.json`
(`201/201` ayat, `missing_verses: 0`).

Inventaris full Quran ada di `manifests/kemenag_full.json` (114 surah, 6.236 ayat, semua nama
surah). Raw cache-nya di-ignore Git. Ambil ulang dan bangun artefaknya dengan:

```powershell
python -m scripts.kemenag.fetch_full
python -m scripts.kemenag.build_full_artifacts
```

Untuk mengambil ayat yang belum ada, isi `KEMENAG_USERNAME`, `KEMENAG_PASSWORD`, dan
`KEMENAG_TOKEN` di `.env`, lalu jalankan:

```powershell
python -m scripts.scrape_kemenag_manifest --manifest data/manifests/kemenag_corpus_verses.json
```

Script memakai endpoint `getAyat` dan `getAyatTafsir`, menyimpan cache mentah lokal yang di-ignore
Git, memvalidasi provenance Kemenag, membuat embedding sesuai `EMBEDDING_PROVIDER`, lalu
memasukkan parent document dan child chunk ke corpus `qalbu-kemenag-v1`.
