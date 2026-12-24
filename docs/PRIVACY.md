# Privasi

Qalbu punya dua jalur data yang harus dibedakan: data yang tetap di browser dan data yang dikirim
ke provider eksternal jika konfigurasinya cloud/hybrid.

## Riwayat chat

- Riwayat disimpan di `localStorage` browser untuk fitur chat baru; server tidak menyimpan
  percakapan.
- Hapus data situs/browser untuk menghapus riwayat lokal. Jangan gunakan browser bersama untuk
  percakapan pribadi.
- Server hanya menyimpan log operasional (`request_id`, timing, status error). Jangan menambahkan
  isi pesan ke log.

## Provider AI

- Kombinasi provider independen: `LLM_PROVIDER=ollama|gemini|opencode` dan
  `EMBEDDING_PROVIDER=ollama|jina|opencode`.
- Ollama + PostgreSQL lokal: prompt, konteks retrieval, dan embedding tetap di mesin sendiri.
- OpenCode Console: teks cerita dikirim ke gateway `opencode.ai` dan provider model. Model default
  `deepseek-v4.1-flash` dan `qwen3-embedding-8b` mengikuti kebijakan zero-retention OpenCode;
  konfigurasi region/training tetap diatur di workspace Console. Key Go memakai
  `OPENCODE_BASE_URL=https://opencode.ai/inference/go`; `deepseek-v4.1-flash` butuh region
  **Global** dan ZDR DeepSeek diperbarui bulanan. Model `*-free` (Beam Contributor, Iceman
  Contributor Free, SubQ Savant 1.4 Free) tidak dipakai karena melatih atau menyimpan data.
- Gemini + Jina: teks cerita pengguna dikirim ke Google dan Jina. Jina menerima query untuk
  embedding; Gemini menerima query dan konteks sumber untuk menyusun refleksi.
- Gemini dipanggil lewat Interactions API dengan `store=false`, sehingga Interactions API tidak
  menyimpan percakapan. Free tier Gemini tetap dapat memakai input untuk meningkatkan produk
  Google; API OpenAI (misalnya `text-embedding-3-small`) menahan request hingga 30 hari. Jangan
  kirim data pribadi sensitif.
- Cache provider hanya in-memory per proses dan punya TTL; restart service menghapusnya.
- Memory percakapan tidak disimpan server. Web chat mengirim `history` singkat (maks 6 item) dari localStorage per request; bot Telegram menyimpan maks 6 item per chat hanya di memori proses dan hilang saat restart.

## Database

- PostgreSQL lokal atau Supabase menerima teks ayat, metadata provenance, dan query embedding.
- Supabase memakai TLS dengan verifikasi root CA; kredensial hanya dibaca backend dari environment.
- Jangan menaruh percakapan pengguna, credential, atau data pribadi di tabel selain yang sudah
  dirancang.

## Login Google (opsional)

- Jika aktif, server menyimpan email, nama, dan URL foto di cookie sesi HttpOnly bertanda tangan.
  Access token Google dibuang setelah profil dibaca.
- Cookie tidak menyimpan percakapan. Mengganti `SESSION_SECRET` mengeluarkan semua sesi.
- Tanpa konfigurasi Google, chat tidak meminta login.

## Akses publik

- Akses lewat IP tanpa TLS membuat isi chat dan cookie bisa dibaca operator jaringan.
- Aktifkan HTTPS sebelum dipakai orang lain. Render/Supabase sudah TLS; VPS dengan IP langsung
  belum.
- Kontak krisis harus diverifikasi sebelum deployment publik.
