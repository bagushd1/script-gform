---
title: War GForm Timer
emoji: ⏱️
colorFrom: teal
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# War GForm Timer

Tool penjadwalan submit Google Form dengan presisi milidetik (WIB / UTC+7), dilengkapi Server Turbo Engine berbasis Python stdlib dan mode cadangan langsung dari browser.

## Fitur Utama

- **Server Turbo Engine (`server.py`)**: Sinkronisasi jam Google TrueTime (3-sample median edge-sync ke `docs.google.com`), pre-warming koneksi TCP+TLS paralel (`TCP_NODELAY`), dan spin-lock `perf_counter` sub-milidetik.
- **Zero Dependencies**: Server hanya memakai standard library Python 3 tanpa package tambahan.
- **Ekstraksi Link Otomatis**: Mendukung link `docs.google.com/forms/...` maupun shortlink `forms.gle/...` lewat proxy lokal `/api/fetch-form` (dengan fallback CORS proxy publik jika dibuka tanpa `server.py`).
- **Mode Single Shot & Burst (1-10x)**: Mendukung penjadwalan 1 sampai 10 tembakan paralel dengan rentang offset `Mulai (ms)` dan `Akhir (ms)`, serta pemisah `|` untuk variasi nama/email per tembakan.
- **UI Utilitarian (Dark Mode Cozy + Light Mode)**: Tampilan matte-charcoal yang nyaman di mata dengan toggle mode terang/gelap, fokus jam WIB, tombol cepat `+1 Menit`, status live real-time, indikator ping Google, dan Wake Lock + silent audio keep-alive.

## Cara Menjalankan

### 1. Mode Pro (Direkomendasikan)

1. Jalankan server lokal Python:
   ```bash
   python3 server.py
   ```
   *(Port default `5500`; ganti port dengan `python3 server.py 5501`)*
2. Buka `http://127.0.0.1:5500` di browser.
3. Masukkan link Google Form (`docs.google.com/forms/...` atau `forms.gle/...`) lalu klik **Ekstrak Link**.
4. Isi jawaban form yang muncul.
5. Atur jam target (WIB) serta pengaturan Burst (`Jumlah`, `Mulai`, `Akhir`).
6. Klik **Pasang Timer** dan biarkan tab tetap terbuka sampai selesai.

### 2. Mode Browser (Tanpa `server.py`)

Anda juga bisa membuka `index.html` secara langsung atau melalui static hosting. Aplikasi akan otomatis memakai fallback CORS proxy untuk membaca form dan menjadwalkan submit via `fetch(..., { mode: "no-cors" })`.

## Unit Test

Jalankan test bawaan dengan:

```bash
python3 -m unittest test_server.py -v
```

## Batasan

- **Form Login & CAPTCHA**: Form yang mewajibkan login Google Account atau memiliki reCAPTCHA tidak dapat diekstrak atau dikirim otomatis via HTTP POST.
- **Browser Mode di HP**: Pada mode tanpa `server.py`, sistem operasi HP dapat menidurkan tab background, sehingga tab harus tetap aktif di layar.
