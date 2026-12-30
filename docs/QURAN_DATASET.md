# Dataset Quran Qalbu

Inventaris ini adalah daftar referensi ayat pada corpus aktif `qalbu-kemenag-v1`. Rentang bersifat inklusif; setiap ayat menjadi satu parent document.

## Ringkasan

| Item | Nilai |
|---|---:|
| Parent ayat | 282 |
| Child `arabic` | 282 |
| Child `translation` | 282 |
| Child `tafsir` | 282 |
| Child `themes` | 225 |
| Subset manifest refleksi | 201 |
| Surah tercakup | 84 |

Jumlah child `themes` lebih kecil dari parent karena child hanya dibuat saat field tema sumber
memiliki isi. Endpoint katalog dataset menghitung jumlah aktual dari `quran_chunks`; angka di atas
adalah snapshot manifest corpus yang diverifikasi pada 2026-10-13.

## Ayat Hari Ini

Homepage menyediakan bar **Ayat Hari Ini** untuk kunjungan ringan tanpa harus mengirim curhat.
Pemilihan bersifat deterministik dari seluruh 282 verse key aktif:

- daftar ayat diurutkan berdasarkan nomor surah dan ayat;
- tanggal memakai `Asia/Jakarta`;
- satu ayat berlaku dari 00:00 sampai 23:59 WIB;
- pengguna melihat ayat yang sama pada tanggal yang sama;
- teks dan terjemahan diambil dari parent aktif PostgreSQL, bukan hardcoded di frontend;
- jika source atau provenance tidak tersedia, UI menampilkan error dan retry.

Endpoint: `GET /api/v1/dataset/verse-of-day`.

Detail ayat: `/dataset/verse/{surah}/{ayah}`. Halaman detail menampilkan teks Arab, terjemahan,
tafsir bila tersedia, dan provenance dari record aktif.

## Daftar ayat

| Surah | Ayat yang tersedia | Jumlah |
|---|---|---:|
| 1. Al-Fātiḥah | 1–7 | 7 |
| 2. Al-Baqarah | 2, 38–39, 45, 152–153, 155–157, 186, 201, 214, 216, 250, 255, 268, 286 | 17 |
| 3. Āli 'Imrān | 8, 14, 31, 123, 139–141, 147, 159, 170, 173, 191 | 12 |
| 4. An-Nisā' | 59, 100, 130, 142 | 4 |
| 5. Al-Mā'idah | 11 | 1 |
| 6. Al-An'ām | 44, 59 | 2 |
| 7. Al-A‘rāf | 16–17, 55–56 | 4 |
| 8. Al-Anfāl | 2, 10, 28 | 3 |
| 9. At-Taubah | 38, 40, 51 | 3 |
| 10. Yūnus | 44, 57, 61–62 | 4 |
| 11. Hūd | 114 | 1 |
| 12. Yūsuf | 86–87 | 2 |
| 13. Ar-Ra‘d | 11, 28 | 2 |
| 14. Ibrāhīm | 7 | 1 |
| 15. Al-Ḥijr | 55–56 | 2 |
| 16. An-Naḥl | 99–100, 125–127 | 5 |
| 17. Al-Isrā' | 7–8, 59, 82 | 4 |
| 18. Al-Kahf | 28, 46, 59 | 3 |
| 19. Maryam | 69–70 | 2 |
| 20. Ṭāhā | 2–3, 130, 132 | 4 |
| 21. Al-Anbiyā' | 35, 83–84, 87 | 4 |
| 22. Al-Ḥajj | 10, 77–78 | 3 |
| 23. Al-Mu'minūn | 1–11, 75, 97–98, 115 | 15 |
| 24. An-Nūr | 35 | 1 |
| 25. Al-Furqān | 47, 63 | 2 |
| 26. Asy-Syu‘arā' | 78–82 | 5 |
| 27. An-Naml | 62, 68 | 2 |
| 28. Al-Qaṣaṣ | 56, 73, 77 | 3 |
| 29. Al-'Ankabūt | 2–3, 40, 64 | 4 |
| 30. Ar-Rūm | 21, 41, 47, 60 | 4 |
| 31. Luqmān | 17 | 1 |
| 33. Al-Aḥzāb | 41–43, 70–72 | 6 |
| 34. Saba' | 28 | 1 |
| 35. Fāṭir | 2–3 | 2 |
| 36. Yāsīn | 58 | 1 |
| 37. Aṣ-Ṣāffāt | 143–145 | 3 |
| 38. Ṣād | 24, 42–44 | 4 |
| 39. Az-Zumar | 10, 38, 53 | 3 |
| 40. Gāfir | 60 | 1 |
| 41. Fuṣṣilat | 30–32, 34, 44 | 5 |
| 42. Asy-Syūrā | 43 | 1 |
| 46. Al-Aḥqāf | 13–14 | 2 |
| 47. Muḥammad | 7 | 1 |
| 49. Al-Ḥujurāt | 13 | 1 |
| 50. Qāf | 16 | 1 |
| 51. Aż-Żāriyāt | 50, 55–58 | 5 |
| 52. Aṭ-Ṭūr | 48 | 1 |
| 53. An-Najm | 31 | 1 |
| 57. Al-Ḥadīd | 20, 22–23 | 3 |
| 58. Al-Mujādalah | 9 | 1 |
| 59. Al-Ḥasyr | 16, 22–24 | 4 |
| 60. Al-Mumtaḥanah | 8–9 | 2 |
| 62. Al-Jumu‘ah | 10 | 1 |
| 64. At-Tagābun | 11 | 1 |
| 65. At-Talāq | 2–4 | 3 |
| 66. At-Taḥrīm | 8, 10 | 2 |
| 67. Al-Mulk | 1–2 | 2 |
| 68. Al-Qalam | 48–50 | 3 |
| 70. Al-Ma‘ārij | 19–23 | 5 |
| 71. Nūḥ | 10–12 | 3 |
| 72. Al-Jinn | 3–4 | 2 |
| 73. Al-Muzzammil | 20 | 1 |
| 74. Al-Muddaṡṡir | 7 | 1 |
| 75. Al-Qiyāmah | 22–23 | 2 |
| 76. Al-Insān | 24–26 | 3 |
| 78. An-Naba' | 9 | 1 |
| 86. Aṭ-Ṭāriq | 15–16 | 2 |
| 90. Al-Balad | 4, 10–18 | 10 |
| 91. Asy-Syams | 9–10 | 2 |
| 92. Al-Lail | 5–7 | 3 |
| 93. Aḍ-Ḍuḥā | 1–5 | 5 |
| 94. Asy-Syarḥ | 1–8 | 8 |
| 95. At-Tīn | 4–6 | 3 |
| 96. Al-'Alaq | 1–5 | 5 |
| 97. Al-Qadr | 1–5 | 5 |
| 98. Al-Bayyinah | 8 | 1 |
| 99. Az-Zalzalah | 7–8 | 2 |
| 103. Al-‘Aṣr | 1–3 | 3 |
| 108. Al-Kawthar | 1–3 | 3 |
| 109. Al-Kafirun | 1–6 | 6 |
| 110. An-Naṣr | 1–3 | 3 |
| 112. Al-Ikhlas | 1–4 | 4 |
| 113. Al-Falaq | 1–5 | 5 |
| 114. An-Nās | 1–6 | 6 |

## Parent–child

```text
quran_documents (1 row per ayat)
└── quran_chunks
    ├── arabic
    ├── translation
    ├── tafsir
    └── themes
```

Child hanya dibuat jika field sumber tidak kosong. Setiap child menyimpan `parent_id`, `verse_key`, `corpus`, provenance Kemenag, dan metadata embedding. Retrieval mencari child, lalu mengembalikan parent unik.

Heading child memuat nama surah dan nomor ayat (`Surah Az-Zumar (39), ayat 53`) agar embedding tiap child berdiri sendiri; daftar kategori kesehatan mental tetap di body chunk `themes`, bukan di heading.

## Sumber dan batasan

- Provider: Quran Kemenag API.
- Otoritas: LPMQ Kementerian Agama RI.
- Terjemahan: Terjemahan Kemenag 2019.
- Tafsir: Tafsir Kemenag Ringkas dan Tahlili.
- Katalog web hanya menampilkan metadata referensi; teks lengkap tidak dipublikasikan di halaman inventaris.
- `qalbu-seed-v1` dipertahankan sebagai corpus rollback.
