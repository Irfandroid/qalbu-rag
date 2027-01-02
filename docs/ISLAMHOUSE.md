# Sumber Konten IslamHouse (QuranEnc & HadeethEnc)

Qalbu memakai konten dari [QuranEnc.com](https://quranenc.com) dan
[HadeethEnc.com](https://hadeethenc.com) berdasarkan izin tertulis tim IslamHouse
(27 Desember 2026). Aturan ini wajib dipatuhi saat menambah, menampilkan, atau mengubah
sumber tersebut.

## Aturan wajib

1. **Atribusi saat teks ditampilkan.**
   - Ayat: tampilkan nama terjemahan, nomor versi, dan `Sumber: QuranEnc.com`.
   - Hadis: tampilkan `Sumber: HadeethEnc.com`.
   - Atribusi muncul di setiap evidence/hasil pencarian, bukan hanya di halaman about.
2. **Teks persis.** Teks terjemahan/tafsir/penjelasan ditampilkan apa adanya dari API.
   Jangan merapikan, memotong, menerjemahkan ulang, atau mengubah ejaan.
3. **AI hanya mengutip kata demi kata.** AI tidak boleh menerjemahkan, meringkas, atau
   menjelaskan teks QuranEnc/HadeethEnc. Jawaban AI adalah tulisan aplikasi Qalbu dan
   diberi label "Ditulis oleh AI Qalbu".
4. **Tidak ada teks mereka di repo.** Jangan commit teks QuranEnc/HadeethEnc sebagai file
   data. Ambil dari API saat sync; simpan/indeks hanya di database (PostgreSQL/Supabase).
5. **Gratis untuk semua pengguna.** Jangan menaruh konten di balik paywall.
6. **Versi terbaru sebelum rilis.** Jalankan sync API sebelum rilis; metadata versi
   terjemahan disimpan di dokumen dan ditampilkan.
7. **Laporkan kesalahan.** Catatan kesalahan terjemahan/tafsir dapat dikirim ke tim
   IslamHouse (`admin@islamhouse.com`) atau lewat endpoint catatan QuranEnc.

## Implementasi di Qalbu

| Bagian | Peran |
|---|---|
| `scripts/islamhouse/quranenc.py` | Ambil terjemahan + nama surah dari API QuranEnc, bangun dokumen/chunk, embed, upsert ke database korpus `qalbu-quranenc-id-v1` |
| `scripts/islamhouse/hadeethenc.py` | Ambil kategori, daftar, dan detail hadis dari API HadeethEnc, simpan ke tabel `islamhouse_hadiths` (database, bukan repo) |
| `app/rag/citation_validator.py` | `source_status()` menampilkan `Sumber: QuranEnc.com` / `Sumber: HadeethEnc.com`; nama terjemahan QuranEnc menyertakan versi |
| `app/rag/context_builder.py` | Instruksi eksplisit ke LLM: kutip kata demi kata, jangan ringkas/jelaskan teks IslamHouse |
| `app/llm/prompts.py` | Aturan yang sama di system prompt |

## Menjalankan sync (sebelum rilis)

```bash
# QuranEnc: hanya ke database. Tidak menulis file teks ke repo.
python -m scripts.islamhouse.quranenc --translation indonesian_affairs --sura 1 --dry-run
python -m scripts.islamhouse.quranenc --translation indonesian_affairs

# HadeethEnc: simpan ke tabel islamhouse_hadiths.
python -m scripts.islamhouse.hadeethenc --language id --limit 20 --dry-run
python -m scripts.islamhouse.hadeethenc --language id
```

Aktifkan korpus QuranEnc dengan `QALBU_CORPUS=qalbu-quranenc-id-v1` setelah sync selesai.
Untuk hadis, jalankan migrasi `supabase/migrations/20261230100000_islamhouse_hadeethenc.sql`
dan migrasi lokal `db/init/001_schema.sql`.

## Endpoint & dokumentasi

- QuranEnc API: https://quranenc.com/en/home/api (OpenAPI: https://quranenc.com/openapi.json)
- HadeethEnc API: https://hadeethenc.com/en/api-docs
  (OpenAPI: https://hadeethenc.com/openapi.json)
- Terjemahan Indonesia QuranEnc: key `indonesian_affairs` dan `indonesian_sabiq`
- Kategori hadis Indonesia: `GET /api/v1/categories/list/?language=id`

## Tambahan adaptasi

- Chat dengan kata `hadis`/`hadits` mengambil maksimal 3 hadis dari tabel `islamhouse_hadiths` (embedding 768) dan menampilkan teks persis tanpa memanggil LLM untuk meringkas. Label sumber `Sumber: HadeethEnc.com` tampil di tiap kartu hadis.
- Hadis pendamping/query hadis hanya ditampilkan bila skor cosine mencapai `MIN_HADITH_SCORE` (default `0.55`), agar hadis tidak relevan tidak ikut tampil di konteks sensitif.
- `assess_contextual_response` menolak frasa parafrase/ringkasan pada jawaban yang memakai sumber IslamHouse (`islamhouse_rewrite`).
- `/api/v1/dataset/*` membaca corpus aktif: manifest Kemenag atau baris DB untuk corpus `qalbu-quranenc-*` (katalog dinamis, ayat harian, detail ayat).
- Lapor kesalahan terjemahan: `python -m scripts.islamhouse.quranenc --translation indonesian_affairs --sura 1 --aya 1 --report-note "catatan"`.
- Cek versi terbaru sebelum rilis: `python -m scripts.islamhouse.quranenc --check-version`.
- Update rutin (manual/scheduler): `python -m scripts.islamhouse.update_all`; step yang sama sudah
  ditambahkan ke workflow `supabase-sync.yml` (perlu push dengan token scope `workflow`).
- Halaman `/hadis`: hadis harian, pencarian, topik, Arab berdampingan, daftar versi QuranEnc,
  dan form lapor kesalahan lewat `POST /api/v1/islamhouse/report`.
